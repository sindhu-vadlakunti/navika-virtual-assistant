"""POC maintenance-action validation sessions and marker-image validator."""

from file_safety import validate_existing
import io
import json
import os
import tempfile
import threading
import uuid
from datetime import datetime, timezone
from storage_resolver import path as storage_path
from pathlib import Path

import numpy as np
from PIL import Image, UnidentifiedImageError

import settings_store
import visual_transport


PROJECT_ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS_FILE = storage_path('workflows')
STATE_FILE = storage_path('validation')
EVIDENCE_DIR = storage_path('evidence')
YOLO_WORLD_MODEL_PATH = Path(os.getenv(
    "VALIDATION_CV_MODEL",
    str(PROJECT_ROOT / "media" / "cv_models" / "navika-yoloworld-poc-v2.pt"),
))
YOLO_WORLD_CLASSES = [
    "blue marker pen",
    "marker pen",
    "pen",
    "marker pen cap",
    "radar circuit breaker",
    "radar connector",
    "radar indicator light",
]
_lock = threading.RLock()
_model_lock = threading.Lock()
_yolo_world_model = None


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _load_workflows():
    with open(WORKFLOWS_FILE, "r", encoding="utf-8") as handle:
        workflows = json.load(handle)
    return {item["workflow_id"]: item for item in workflows}


def list_workflows():
    return list(_load_workflows().values())


def match_poc_fault(question):
    normalized = " ".join((question or "").lower().split())
    for workflow in list_workflows():
        if any(keyword.lower() in normalized for keyword in workflow.get("trigger_keywords", [])):
            return workflow
    return None


def get_workflow(workflow_id):
    return _load_workflows().get(workflow_id)


def get_workflow_for_fault(fault_id):
    return next((w for w in list_workflows() if w["fault_id"] == fault_id), None)


def procedure_answer(workflow):
    """Return the operator procedure; validation remains an optional UI action."""
    lead = (workflow.get("answer_intro") or workflow.get("fixed_answer") or "").strip()
    if "Start Validation Mode" in lead:
        lead = lead.split("Start Validation Mode", 1)[0].strip()
    steps = workflow.get("steps") or []
    procedure = [
        f"Step {step['step_number']}: {step.get('instruction', '').strip()}"
        for step in steps
        if step.get("instruction")
    ]
    if not procedure:
        return lead
    return f"{lead}\n\nProcedure:\n" + "\n".join(procedure)


def _empty_state():
    return {"sessions": {}}


def _load_state():
    if not STATE_FILE.exists():
        return _empty_state()
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError):
        return _empty_state()
    return data if isinstance(data, dict) and isinstance(data.get("sessions"), dict) else _empty_state()


def _save_state(data):
    validate_existing(STATE_FILE, {"sessions": dict})
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=STATE_FILE.parent,
        prefix="validation_sessions_", suffix=".tmp", delete=False,
    ) as temporary:
        json.dump(data, temporary, indent=2, ensure_ascii=False)
        temporary.write("\n")
        path = Path(temporary.name)
    path.replace(STATE_FILE)


def _public_session(session, workflow=None):
    workflow = workflow or get_workflow(session["workflow_id"])
    current = int(session["current_step"])
    step = next((s for s in workflow["steps"] if s["step_number"] == current), None)
    return {
        **session,
        "total_steps": len(workflow["steps"]),
        "current_step_data": step,
        "workflow_title": workflow["fault_name"],
        "subsystem": workflow["subsystem"],
        "poc": bool(workflow.get("poc")),
    }


def _step_event(session, workflow):
    step = next(s for s in workflow["steps"] if s["step_number"] == session["current_step"])
    return {
        "validation_session_id": session["validation_session_id"],
        "workflow_id": workflow["workflow_id"],
        "fault_id": workflow["fault_id"],
        "step_number": step["step_number"],
        "total_steps": len(workflow["steps"]),
        "title": step["title"],
        "instruction": step["instruction"],
        "animation_id": step["animation_id"],
        "validation_method": step["validation_method"],
        "capture_required": True,
        "safety_critical": False,
        "camera_guidance": step["camera_guidance"],
        "minimum_confidence": step["minimum_confidence"],
    }


def start_session(fault_id, workflow_id, started_by="", device_id="", visual_session_id=""):
    workflow = get_workflow(workflow_id)
    if not workflow or workflow["fault_id"] != fault_id:
        return False, "Validation workflow not found", None
    session_id = "validation-" + uuid.uuid4().hex
    session = {
        "validation_session_id": session_id,
        "workflow_id": workflow_id,
        "fault_id": fault_id,
        "device_id": (device_id or "").strip(),
        "visual_session_id": (visual_session_id or "").strip(),
        "started_by": (started_by or "").strip(),
        "status": "active",
        "current_step": 1,
        "completed_steps": [],
        "attempts": [],
        "created_at_utc": _now(),
        "updated_at_utc": _now(),
    }
    with _lock:
        data = _load_state()
        data["sessions"][session_id] = session
        _save_state(data)
    if visual_session_id:
        event = visual_transport.enqueue_event(
            visual_session_id, "validation_step", _step_event(session, workflow)
        )
        if event is None:
            with _lock:
                data = _load_state()
                data["sessions"].pop(session_id, None)
                _save_state(data)
            return False, "Selected Quest session is not active", None
    return True, "Validation session started", _public_session(session, workflow)


def get_session(validation_session_id):
    with _lock:
        session = _load_state()["sessions"].get(validation_session_id)
    return _public_session(session) if session else None


def set_paused(validation_session_id, paused):
    with _lock:
        data = _load_state()
        session = data["sessions"].get(validation_session_id)
        if not session:
            return False, "Validation session not found", None
        if session["status"] == "completed":
            return False, "Completed validation cannot be paused", _public_session(session)
        session["status"] = "paused" if paused else "active"
        session["updated_at_utc"] = _now()
        _save_state(data)
    if not paused and session.get("visual_session_id"):
        visual_transport.enqueue_event(
            session["visual_session_id"],
            "validation_step",
            _step_event(session, get_workflow(session["workflow_id"])),
        )
    return True, "Validation paused" if paused else "Validation resumed", _public_session(session)


def _components(mask):
    # Work on a smaller binary mask so a dependency-free flood fill stays fast.
    image = Image.fromarray((mask * 255).astype(np.uint8)).resize((160, 120), Image.Resampling.NEAREST)
    small = np.asarray(image) > 0
    visited = np.zeros_like(small, dtype=bool)
    found = []
    height, width = small.shape
    for y in range(height):
        for x in range(width):
            if not small[y, x] or visited[y, x]:
                continue
            stack = [(y, x)]
            visited[y, x] = True
            pixels = []
            while stack:
                cy, cx = stack.pop()
                pixels.append((cy, cx))
                for ny, nx in ((cy - 1, cx), (cy + 1, cx), (cy, cx - 1), (cy, cx + 1)):
                    if 0 <= ny < height and 0 <= nx < width and small[ny, nx] and not visited[ny, nx]:
                        visited[ny, nx] = True
                        stack.append((ny, nx))
            if len(pixels) >= 16:
                ys = [p[0] for p in pixels]
                xs = [p[1] for p in pixels]
                found.append({
                    "pixels": len(pixels),
                    "x_min": min(xs) / width, "x_max": (max(xs) + 1) / width,
                    "y_min": min(ys) / height, "y_max": (max(ys) + 1) / height,
                    "cx": (sum(xs) / len(xs)) / width,
                    "cy": (sum(ys) / len(ys)) / height,
                })
    return sorted(found, key=lambda item: item["pixels"], reverse=True)


def _get_yolo_world_model():
    """Load the locally-cached open-vocabulary detector once."""
    global _yolo_world_model
    if _yolo_world_model is not None:
        return _yolo_world_model
    with _model_lock:
        if _yolo_world_model is not None:
            return _yolo_world_model
        if not YOLO_WORLD_MODEL_PATH.exists():
            raise RuntimeError(
                f"YOLO-World weights are missing: {YOLO_WORLD_MODEL_PATH}"
            )
        from ultralytics import YOLO
        _yolo_world_model = YOLO(str(YOLO_WORLD_MODEL_PATH))
        return _yolo_world_model


def _detect_with_yolo_world(image):
    """Return normalized open-vocabulary detections for one PIL image."""
    import torch

    model = _get_yolo_world_model()
    device = 0 if torch.cuda.is_available() else "cpu"
    with _model_lock:
        prediction = model.predict(
            source=np.asarray(image),
            conf=settings_store.get("validation_confidence_threshold"),
            iou=0.45,
            imgsz=640,
            device=device,
            verbose=False,
        )[0]
    detections = []
    width, height = image.size
    for box, confidence, class_id in zip(
        prediction.boxes.xyxy.cpu().tolist(),
        prediction.boxes.conf.cpu().tolist(),
        prediction.boxes.cls.cpu().tolist(),
    ):
        x1, y1, x2, y2 = box
        detections.append({
            "label": prediction.names[int(class_id)],
            "confidence": round(float(confidence), 4),
            "box": [
                round(x1 / width, 4), round(y1 / height, 4),
                round(x2 / width, 4), round(y2 / height, 4),
            ],
        })
    return detections


def validate_marker_image(image_bytes, step_number):
    try:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except (UnidentifiedImageError, OSError):
        return {"status": "processing_error", "confidence": 0.0, "message": "The uploaded file is not a readable image."}
    image.thumbnail((1280, 960))
    try:
        model_detections = _detect_with_yolo_world(image)
    except Exception as exc:
        return {
            "status": "processing_error",
            "confidence": 0.0,
            "message": f"YOLO-World validation model is unavailable: {exc}",
            "model": "YOLO-World",
            "detections": [],
        }
    marker_labels = {"blue marker pen", "marker pen", "pen"}
    marker_detections = [
        item for item in model_detections if item["label"] in marker_labels
    ]
    if not marker_detections:
        return {
            "status": "inconclusive",
            "confidence": 0.0,
            "message": "YOLO-World could not identify the maintenance marker. Move closer, improve lighting and capture again.",
            "model": "YOLO-World",
            "detections": model_detections,
        }
    model_confidence = max(item["confidence"] for item in marker_detections)
    rgb = np.asarray(image, dtype=np.int16)
    red, green, blue = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    # Deliberately broad blue rule for common blue plastic marker bodies.
    mask = (blue >= 75) & (blue >= red + 25) & (blue >= green + 8)
    blue_fraction = float(mask.mean())
    components = _components(mask)
    metrics = {
        "image_width": image.width,
        "image_height": image.height,
        "blue_fraction": round(blue_fraction, 5),
        "blue_components": len(components),
        "components": components[:4],
        "model": "YOLO-World",
        "model_path": YOLO_WORLD_MODEL_PATH.name,
        "model_confidence": model_confidence,
        "detections": model_detections,
    }
    if blue_fraction < 0.002 or not components:
        return {
            "status": "inconclusive", "confidence": 0.25,
            "message": "Blue maintenance marker not detected. Improve lighting and keep the complete marker inside the guide.",
            "metrics": metrics,
        }
    main = components[0]
    visible_confidence = min(0.98, max(0.70 + blue_fraction * 20, model_confidence))
    if step_number == 1:
        return {
            "status": "passed", "confidence": round(visible_confidence, 2),
            "message": "Blue radar maintenance marker detected.", "metrics": metrics,
        }
    if step_number == 2:
        if len(components) >= 2:
            second = components[1]
            distance = ((main["cx"] - second["cx"]) ** 2 + (main["cy"] - second["cy"]) ** 2) ** 0.5
            if distance >= 0.08:
                return {
                    "status": "passed", "confidence": round(min(0.96, 0.78 + distance), 2),
                    "message": "Marker body and separated cap detected.", "metrics": metrics,
                }
        return {
            "status": "failed", "confidence": 0.78,
            "message": "A separated blue cap was not detected. Leave a clear gap between the marker and cap and capture again.",
            "metrics": metrics,
        }
    if step_number == 3:
        if len(components) == 1:
            return {
                "status": "passed", "confidence": round(visible_confidence, 2),
                "message": "Marker detected as one secured object.", "metrics": metrics,
            }
        return {
            "status": "failed", "confidence": 0.80,
            "message": "The cap still appears separated. Fit the cap completely and capture again.",
            "metrics": metrics,
        }
    if step_number == 4:
        inside = (
            len(components) == 1 and main["x_min"] >= 0.18 and main["x_max"] <= 0.82
            and main["y_min"] >= 0.18 and main["y_max"] <= 0.82
        )
        if inside:
            return {
                "status": "passed", "confidence": round(visible_confidence, 2),
                "message": "Secured marker is inside the designated holder region.", "metrics": metrics,
            }
        return {
            "status": "failed", "confidence": 0.82,
            "message": "Keep the complete secured marker inside the centre holder guide and capture again.",
            "metrics": metrics,
        }
    return {"status": "processing_error", "confidence": 0.0, "message": "Unknown validation step.", "metrics": metrics}


def submit_evidence(validation_session_id, step_number, image_bytes, filename="evidence.jpg", camera_id=""):
    with _lock:
        data = _load_state()
        session = data["sessions"].get(validation_session_id)
        if not session:
            return False, "Validation session not found", None
        if session["status"] != "active":
            return False, f"Validation session is {session['status']}", None
        if int(step_number) != int(session["current_step"]):
            return False, "Evidence step does not match the current step", None
    result = validate_marker_image(image_bytes, int(step_number))
    evidence_id = "evidence-" + uuid.uuid4().hex
    safe_suffix = Path(filename or "evidence.jpg").suffix.lower()
    if safe_suffix not in {".jpg", ".jpeg", ".png"}:
        safe_suffix = ".jpg"
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    evidence_path = EVIDENCE_DIR / f"{evidence_id}{safe_suffix}"
    evidence_path.write_bytes(image_bytes)

    with _lock:
        data = _load_state()
        session = data["sessions"][validation_session_id]
        attempt = {
            "evidence_id": evidence_id,
            "step_number": int(step_number),
            "captured_at_utc": _now(),
            "camera_id": camera_id,
            "evidence_file": evidence_path.name,
            **result,
        }
        session["attempts"].append(attempt)
        workflow = get_workflow(session["workflow_id"])
        completed = result["status"] == "passed"
        if completed:
            session["completed_steps"].append(int(step_number))
            if int(step_number) == len(workflow["steps"]):
                session["status"] = "completed"
                session["completed_at_utc"] = _now()
            else:
                session["current_step"] += 1
        session["updated_at_utc"] = _now()
        _save_state(data)

    payload = {
        "validation_session_id": validation_session_id,
        "evidence_id": evidence_id,
        "step_number": int(step_number),
        "status": result["status"],
        "confidence": result["confidence"],
        "message": result["message"],
        "retry_allowed": result["status"] != "passed",
        "next_step": session["current_step"] if completed and session["status"] != "completed" else None,
    }
    visual_session_id = session.get("visual_session_id")
    if visual_session_id:
        visual_transport.enqueue_event(visual_session_id, "validation_result", payload)
        if completed and session["status"] == "completed":
            visual_transport.enqueue_event(visual_session_id, "validation_completed", {
                "validation_session_id": validation_session_id,
                "workflow_id": workflow["workflow_id"],
                "fault_id": workflow["fault_id"],
                "status": "completed",
                "completed_steps": len(session["completed_steps"]),
                "total_steps": len(workflow["steps"]),
                "completed_at_utc": session["completed_at_utc"],
                "message": "Radar maintenance validation completed successfully. All four actions have been verified.",
            })
        elif completed:
            visual_transport.enqueue_event(
                visual_session_id, "validation_step", _step_event(session, workflow)
            )
    return True, "Evidence processed", {
        "evidence_id": evidence_id,
        "result": result,
        "session": _public_session(session, workflow),
    }
