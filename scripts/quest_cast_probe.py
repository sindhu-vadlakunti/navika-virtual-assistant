"""Gate G1: measure what MediaProjection really delivers on the attached Quest.

Runs the NAVIKA Cast probe APK (com.navika.cast.probe) over USB/ADB, pulls its results and
verifies them independently on the PC:

  * device-side facts (result.json): consent, encoder, per-surface content box, delivered fps
  * PC-side decode of capture.h264 with PyAV: real width/height, decodability, frame timing
  * operator checks (y/n): things only a person can confirm (passthrough, Unity content, ...)

Nothing is assumed: every number in the summary comes from the device or from decoding the
captured stream. Evidence images/video stay in navika-cast-android/probe-results/ (gitignored,
it shows the real room); only the JSON summary is meant for docs.

Usage (Quest on USB, wearer ready to approve "Entire view"):
    .venv\\Scripts\\python scripts\\quest_cast_probe.py --label quest3
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

PROBE_PACKAGE = "com.navika.cast.probe"
PROBE_ACTIVITY = f"{PROBE_PACKAGE}/com.navika.cast.probe.ProbeActivity"
REMOTE_RUNS = f"/sdcard/Android/data/{PROBE_PACKAGE}/files/runs"
DEFAULT_APK = PROJECT_ROOT / "Tools" / "quest-cast" / "navika-cast-probe.apk"
DEFAULT_OUT = PROJECT_ROOT / "navika-cast-android" / "probe-results"
# Packages that are never "the app the wearer was using": Horizon shell/library/store panels,
# Android/Meta system UI, and our own consent activity.
SYSTEM_PREFIXES = ("com.oculus.", "com.meta.", "com.android.", "android/", PROBE_PACKAGE)
# Horizon OS's MediaProjection consent dialog (seen in logcat on Quest 3S, Horizon OS SDK 34).
CONSENT_DIALOG = "com.meta.systemui/com.meta.systemui.media.MediaProjectionPermissionActivity"
ASPECT_16_9 = 16 / 9


class ProbeError(RuntimeError):
    pass


# ----------------------------------------------------------------------------- adb


def find_adb() -> str:
    try:
        import quest_gateway  # same adb as the gateway, so we never restart a different adb server

        path, _source = quest_gateway._adb_executable()
    except Exception:  # noqa: BLE001 - fall back to a clear error below
        path = None
    if not path:
        raise ProbeError("adb not found. Install Unity Android Build Support or set NAVIKA_ADB_PATH.")
    return path


class Adb:
    def __init__(self, exe: str, serial: str | None = None):
        self.exe = exe
        self.serial = serial

    def run(self, *args: str, timeout: float = 30, check: bool = True) -> str:
        cmd = [self.exe] + (["-s", self.serial] if self.serial else []) + list(args)
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if check and proc.returncode != 0:
            raise ProbeError(f"adb {' '.join(args)} failed: {(proc.stderr or proc.stdout).strip()}")
        return proc.stdout

    def shell(self, command: str, timeout: float = 30, check: bool = True) -> str:
        return self.run("shell", command, timeout=timeout, check=check)


def pick_device(adb: Adb, wanted: str | None) -> str:
    out = adb.run("devices", "-l")
    rows = [line.split() for line in out.splitlines()[1:] if line.strip()]
    if wanted:
        rows = [r for r in rows if r[0] == wanted]
    ready = [r for r in rows if len(r) > 1 and r[1] == "device"]
    if any(len(r) > 1 and r[1] == "unauthorized" for r in rows):
        raise ProbeError("Quest is unauthorized: put the headset on and allow USB debugging for this PC.")
    if not ready:
        raise ProbeError("No Quest found over USB. Check the cable and that Developer Mode is on.")
    if len(ready) > 1:
        raise ProbeError("More than one device attached; pass --serial.")
    return ready[0][0]


def _expand(component: str) -> str:
    pkg, cls = component.rstrip("}").split("/", 1)
    return f"{pkg}/{pkg + cls if cls.startswith('.') else cls}"


def resumed_activities(adb: Adb) -> tuple[str | None, list[str]]:
    """(global resumed activity, per-display top resumed activities) from dumpsys."""
    out = adb.shell("dumpsys activity activities", check=False)
    glob = re.search(r"(?m)^\s*m?ResumedActivity: ActivityRecord\{\S+ u\d+ (\S+/\S+)", out)
    tops = [_expand(c) for c in re.findall(r"topResumedActivity=ActivityRecord\{\S+ u\d+ (\S+/\S+)", out)]
    return (_expand(glob.group(1)) if glob else None), tops


def top_activity(adb: Adb) -> str | None:
    """The activity that currently has focus (what the wearer is looking at)."""
    glob, tops = resumed_activities(adb)
    return glob or (tops[0] if tops else None)


def user_app_in_front(adb: Adb) -> str | None:
    """First non-system app among the resumed activities (e.g. the NAVIKA Unity activity)."""
    glob, tops = resumed_activities(adb)
    for component in ([glob] if glob else []) + tops:
        if not component.startswith(SYSTEM_PREFIXES):
            return component
    return None


# ----------------------------------------------------------------------------- analysis


def load_frame_log(path: Path) -> list[dict]:
    rows = []
    if not path.is_file():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines()[1:]:
        parts = line.split(",")
        if len(parts) == 5:
            rows.append({"index": int(parts[0]), "pts_us": int(parts[1]), "bytes": int(parts[2]),
                         "key": parts[3] == "1", "arrival_ms": int(parts[4])})
    return rows


def frame_timing(rows: list[dict]) -> dict:
    if len(rows) < 2:
        return {"frames": len(rows)}
    pts = [r["pts_us"] for r in rows]
    intervals = sorted((b - a) / 1000.0 for a, b in zip(pts, pts[1:]))
    span_s = (pts[-1] - pts[0]) / 1e6
    return {
        "frames": len(rows),
        "keyFrames": sum(1 for r in rows if r["key"]),
        "spanS": round(span_s, 3),
        "fps": round((len(rows) - 1) / span_s, 2) if span_s > 0 else None,
        "intervalP50Ms": round(intervals[len(intervals) // 2], 2),
        "intervalP95Ms": round(intervals[min(len(intervals) - 1, int(len(intervals) * 0.95))], 2),
        "maxGapMs": round(intervals[-1], 2),
        "bitrate": int(sum(r["bytes"] for r in rows) * 8 / span_s) if span_s > 0 else None,
    }


def decode_capture(h264: Path, rows: list[dict], out_dir: Path) -> dict:
    """Decodes the raw Annex-B capture on the PC; saves frames at ~1 s, ~10 s and the end."""
    import av  # PyAV; installed with faster-whisper

    wanted: dict[int, str] = {}
    if rows:
        first = rows[0]["pts_us"]
        for label, offset in (("1s", 1_000_000), ("10s", 10_000_000)):
            idx = next((r["index"] for r in rows if r["pts_us"] - first >= offset), None)
            if idx is not None:
                wanted[idx] = label
        wanted[rows[-1]["index"]] = "last"

    result: dict = {"decodedFrames": 0, "decodeErrors": 0, "sizes": [], "savedFrames": []}
    sizes: set[tuple[int, int]] = set()
    sar = None
    container = av.open(str(h264), format="h264")
    try:
        stream = container.streams.video[0]
        frame_index = 0
        for packet in container.demux(stream):
            try:
                frames = packet.decode()
            except av.error.FFmpegError:
                result["decodeErrors"] += 1
                continue
            for frame in frames:
                sizes.add((frame.width, frame.height))
                if frame_index in wanted:
                    name = f"frame_{wanted[frame_index]}.png"
                    frame.to_image().save(out_dir / name)
                    result["savedFrames"].append(name)
                frame_index += 1
        result["decodedFrames"] = frame_index
        # Non-square pixels would make the stored size differ from the displayed shape.
        ratio = stream.codec_context.sample_aspect_ratio
        sar = str(ratio) if ratio else None
    finally:
        container.close()
    result["sizes"] = [f"{w}x{h}" for w, h in sorted(sizes)]
    result["sampleAspectRatio"] = sar
    return result


def ask(question: str, enabled: bool) -> bool | None:
    if not enabled:
        return None
    while True:
        answer = input(f"  {question} [y/n/s=skip] ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        if answer in ("s", "skip", ""):
            return None


def expected_model(label: str, explicit: str | None) -> str | None:
    """Model string the run must be on. A label like 'quest3' implies 'Quest 3' (not 'Quest 3S')."""
    if explicit:
        return explicit
    return {"quest3": "Quest 3", "quest3s": "Quest 3S"}.get(re.sub(r"[^a-z0-9]", "", label.lower()))


def foreground_verdict(samples: list[dict], return_to: str) -> bool | None:
    """Measured from `dumpsys` after consent: did return_to come back to the front by itself?

    Only the first samples (~6 s after consent) decide it; later samples legitimately show the
    system menu, which the operator opens on purpose during the capture.
    """
    if not return_to or not samples:
        return None
    if any(s.get("activity") == return_to for s in samples[:3]):
        return True
    if all(s.get("activity") != return_to for s in samples):
        return False
    return None  # came back only later: report the samples, let a person judge


def summarize(device_result: dict, return_info: dict, timing: dict, decoded: dict,
              operator: dict, args: argparse.Namespace, serial: str,
              foreground: list[dict] | None = None) -> dict:
    stage_b = device_result.get("stageB") or {}
    selection = stage_b.get("selection") or {}
    width = height = None
    if len(decoded.get("sizes", [])) == 1:
        width, height = (int(v) for v in decoded["sizes"][0].split("x"))
    aspect = round(width / height, 4) if width and height else None
    target_entry = next((e for e in device_result.get("stageA", [])
                         if e.get("requestedWidth") == args.width and e.get("requestedHeight") == args.height), None)
    square_entry = next((e for e in device_result.get("stageA", [])
                         if e.get("requestedWidth") == e.get("requestedHeight")), None)

    def crit(value):
        return "unknown" if value is None else ("pass" if value else "fail")

    measured_return = foreground_verdict(foreground or [], return_info.get("returnTo", ""))
    returned = measured_return if measured_return is not None else operator.get("returnedToUnity")

    criteria = {
        "consentGranted": crit(device_result.get("consent") == "granted"),
        "probeCompletedWithoutErrors": crit(bool(device_result.get("completed"))),
        "hardwareEncoder": crit(selection.get("hardware")),
        "landscape": crit(width > height if width and height else None),
        "aspect16x9": crit(abs(aspect - ASPECT_16_9) < 0.01 if aspect else None),
        "fillsTargetSurface": crit(None if not target_entry or "contentBox" not in target_entry else
                                   not (target_entry.get("letterboxed") or target_entry.get("pillarboxed")
                                        or target_entry.get("blank"))),
        # Stream quality of what was captured (decodable, no gap >= 1 s) ...
        "streamIntegrity": crit(None if not timing.get("frames") else
                                decoded.get("decodeErrors") == 0 and (timing.get("maxGapMs") or 0) < 1000),
        # ... kept separate from "the projection lasted the whole run": the system ends it when the
        # wearer presses "Stop screenshare", and that is not a capture defect.
        "projectionHeldFullRun": crit(None if device_result.get("consent") != "granted"
                                      else not device_result.get("projectionStoppedEarly")),
        "singleView": crit(operator.get("singleView")),
        "passthroughVisible": crit(operator.get("passthroughVisible")),
        "unityContentVisible": crit(operator.get("unityContentVisible")),
        "unityUiVisible": crit(operator.get("unityUiVisible")),
        "returnedToUnity": crit(returned),
    }
    values = set(criteria.values())
    verdict = "FAIL" if "fail" in values else ("INCOMPLETE" if "unknown" in values else "PASS")

    return {
        "schema": "navika-cast-probe-summary/1",
        "label": args.label,
        "runId": device_result.get("runId"),
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "serial": serial,
        "device": (device_result.get("device") or {}).get("model"),
        "product": (device_result.get("device") or {}).get("product"),
        "androidVersion": (device_result.get("device") or {}).get("androidVersion"),
        "horizonBuild": (device_result.get("device") or {}).get("buildDisplay"),
        "projection": "MediaProjection",
        "consent": device_result.get("consent"),
        "consentVariant": device_result.get("consentVariant"),
        "returnTo": return_info,
        "target": {"width": args.width, "height": args.height, "fps": args.fps, "bitrate": args.bitrate},
        "measured": {
            "width": width,
            "height": height,
            "fps": timing.get("fps"),
            "orientation": None if not (width and height) else ("landscape" if width > height else "portrait"),
            "aspect": aspect,
            # Platform callback value. On Horizon OS it reports the two-eye panel size, not the
            # single-view cast picture, so it is recorded for reference only.
            "capturedContentSize": device_result.get("capturedContentSize"),
            # 1.0 means the compositor rendered a full square view for a square surface (it adapts
            # the view to the surface aspect), i.e. there is no fixed native aspect to discover.
            "squareSurfaceContentAspect": square_entry.get("contentAspect") if square_entry else None,
            "targetSurface": target_entry,
            "resizeSupported": device_result.get("resizeSupported"),
            "defaultDisplay": device_result.get("defaultDisplay"),
        },
        "encoder": {
            "name": selection.get("codec"),
            "hardware": selection.get("hardware"),
            "profile": stage_b.get("profile"),
            "level": stage_b.get("level"),
            "bitrateMode": stage_b.get("bitrateMode"),
            "selected": {k: selection.get(k) for k in ("width", "height", "fps")},
            "adjusted": selection.get("adjusted"),
            "adjustReason": selection.get("reason"),
            "achievedBitrate": timing.get("bitrate"),
            "outputFormat": stage_b.get("outputFormat"),
        },
        "stability": {
            **{k: timing.get(k) for k in ("frames", "keyFrames", "spanS", "intervalP50Ms", "intervalP95Ms", "maxGapMs")},
            "decodedFrames": decoded.get("decodedFrames"),
            "decodeErrors": decoded.get("decodeErrors"),
            "keyframeRequest": stage_b.get("keyframeRequest"),
            "projectionStoppedEarly": device_result.get("projectionStoppedEarly"),
            "deviceErrors": device_result.get("errors"),
        },
        "foregroundDuringCapture": {"samples": foreground or [], "measuredReturnedToUnity": measured_return},
        "operatorChecks": operator,
        "g1": {"criteria": criteria, "verdict": verdict},
    }


# ----------------------------------------------------------------------------- main


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--label", default="quest", help="name for this device/run, e.g. quest3 or quest3s")
    p.add_argument("--expect-model", help="abort unless ro.product.model matches (label quest3/quest3s implies it)")
    p.add_argument("--serial")
    p.add_argument("--apk", type=Path, default=DEFAULT_APK)
    p.add_argument("--no-install", action="store_true")
    p.add_argument("--width", type=int, default=1920)
    p.add_argument("--height", type=int, default=1080)
    p.add_argument("--fps", type=int, default=30)
    p.add_argument("--bitrate", type=int, default=12_000_000)
    p.add_argument("--duration", type=int, default=20, help="stage B encode seconds")
    p.add_argument("--sizes", default="1920x1080,1280x720,2560x1440,1440x1440",
                   help="stage A surfaces; the first is created first, later ones exercise resize")
    p.add_argument("--return-to", default="auto", help="'auto' (current foreground app), 'none', or pkg/Activity")
    p.add_argument("--wait-foreground", type=int, default=180,
                   help="seconds to wait for the wearer's app (e.g. NAVIKA) to be in front before launching; 0 = don't wait")
    p.add_argument("--consent-variant", choices=["default_display", "plain"], default="default_display")
    p.add_argument("--consent-timeout", type=int, default=120,
                   help="seconds allowed for the wearer to put the headset on and answer the prompt")
    p.add_argument("--no-prompt", action="store_true", help="skip operator questions (they stay 'unknown')")
    p.add_argument("--menu-check", action="store_true",
                   help="ask the wearer to open/close the system menu during capture (system-UI check run)")
    p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = p.parse_args()

    try:
        adb = Adb(find_adb())
        serial = pick_device(adb, args.serial)
        adb.serial = serial
        model = adb.shell("getprop ro.product.model").strip()
        product = adb.shell("getprop ro.product.name").strip()
        print(f"Device: {model} / {product} ({serial})")
        expected = expected_model(args.label, args.expect_model)
        if expected and model != expected:
            raise ProbeError(f"Label '{args.label}' expects a '{expected}' but the attached headset reports "
                             f"'{model}' ({product}). Connect the right headset or fix --label/--expect-model.")

        if not args.no_install:
            if not args.apk.is_file():
                raise ProbeError(f"{args.apk} not found. Build it: navika-cast-android\\build.ps1 -Flavor probe")
            print("Installing probe APK ...")
            adb.run("install", "-r", str(args.apk), timeout=120)

        return_to = ""
        if args.return_to != "none":
            wanted = None if args.return_to == "auto" else args.return_to
            deadline_fg = time.time() + max(0, args.wait_foreground)
            announced = False
            while True:
                in_front = top_activity(adb) if wanted else user_app_in_front(adb)
                if in_front and (wanted is None or in_front == wanted) and in_front == top_activity(adb):
                    return_to = in_front
                    break
                if time.time() >= deadline_fg:
                    break
                if not announced:
                    print(">>> Waiting for the NAVIKA app to be in front in the headset "
                          f"(up to {args.wait_foreground} s): put the headset on and open NAVIKA.")
                    announced = True
                time.sleep(2)
            print(f"Foreground app to return to: {return_to or '(none - NAVIKA was not in front; return-to is not tested)'}")

        run_id = datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + re.sub(r"[^A-Za-z0-9]", "", args.label)[:16]
        extras = ["--es", "run_id", run_id, "--ei", "width", str(args.width), "--ei", "height", str(args.height),
                  "--ei", "fps", str(args.fps), "--ei", "bitrate", str(args.bitrate),
                  "--ei", "duration_s", str(args.duration), "--es", "sizes", args.sizes,
                  "--es", "consent_variant", args.consent_variant]
        if return_to:
            extras += ["--es", "return_to", return_to]
        adb.run("shell", "am", "start", "-n", PROBE_ACTIVITY, *extras)
        print("\n>>> In the headset: approve the screen-sharing prompt and choose 'Entire view'.")
        print(">>> Then stay on the NAVIKA MR scene (passthrough, NAVIKA UI; for Quest 3 acceptance also the")
        print(">>> 3D radar with a highlighted part) and move your head slowly until the probe finishes.")
        if args.menu_check:
            print(">>> About 20 s in, press the Meta button to open the system menu, then press it again to close it.")
        else:
            print(">>> Do NOT open the system menu.")
        print(">>> Never use 'Stop screenshare' or the dock's 'Quit': both end the capture.\n")

        remote_dir = f"{REMOTE_RUNS}/{run_id}"
        stage_a = len([s for s in args.sizes.split(",") if s.strip()]) * 6
        deadline = time.time() + args.consent_timeout + stage_a + args.duration + 60
        foreground: list[dict] = []
        before_consent: list[dict] = []
        started = time.time()
        while time.time() < deadline:
            listing = adb.shell(f"ls {remote_dir}", check=False)
            if "result.json" in listing:
                break
            sample = {"tS": round(time.time() - started, 1), "activity": top_activity(adb)}
            if "return.json" in listing:
                # Consent answered: is the wearer's app back in front? (measured, not remembered)
                foreground.append(sample)
                time.sleep(2)
            else:
                # Waiting for consent: record what is in front, which shows whether a system
                # consent dialog took the foreground for this session.
                before_consent.append(sample)
                time.sleep(1)
        else:
            raise ProbeError("No result from the probe in time (consent not answered, or the probe crashed: "
                             f"see `adb logcat -s NavikaCastProbe`).")

        model_slug = re.sub(r"[^a-z0-9]", "", model.lower()) or "unknown"
        local_dir = args.out / f"{model_slug}-{re.sub(r'[^A-Za-z0-9_-]', '', args.label)}-{run_id}"
        local_dir.mkdir(parents=True, exist_ok=True)
        adb.run("pull", f"{remote_dir}/.", str(local_dir), timeout=300)
        device_result = json.loads((local_dir / "result.json").read_text(encoding="utf-8"))
        return_path = local_dir / "return.json"
        return_info = json.loads(return_path.read_text(encoding="utf-8")) if return_path.is_file() else {}

        if device_result.get("consent") != "granted":
            print("Consent was DENIED on the headset. Nothing was captured.")
            timing, decoded = {}, {}
        else:
            rows = load_frame_log(local_dir / "frames.csv")
            timing = frame_timing(rows)
            decoded = decode_capture(local_dir / "capture.h264", rows, local_dir) if (local_dir / "capture.h264").is_file() else {}

        operator: dict = {}
        prompt = not args.no_prompt and device_result.get("consent") == "granted"
        if prompt:
            print(f"\nReview the images in: {local_dir}")
            print("  (stageA_*.png = raw surfaces, frame_*.png = decoded H.264)\n")
        operator["singleView"] = ask("Is the picture ONE single view (not two eye/lens images side by side)?", prompt)
        operator["passthroughVisible"] = ask("Is the real-world passthrough visible?", prompt)
        operator["unityContentVisible"] = ask("Is the NAVIKA Unity MR content (radar/machine model) visible?", prompt)
        operator["radarVisible"] = ask("Is the radar model visible?", prompt)
        operator["highlightVisible"] = ask("Is the highlighted part (e.g. ECBU) visible?", prompt)
        operator["unityUiVisible"] = ask("Is the Unity MR UI visible?", prompt)
        operator["systemUiVisible"] = ask("Did the Quest system menu appear in the capture when opened?", prompt)
        operator["returnedToUnity"] = ask("After approving, did the NAVIKA app come back to the front by itself?", prompt)
        operator["consentPromptShown"] = ask("Was the consent prompt shown for this run?", prompt)

        summary = summarize(device_result, return_info, timing, decoded, operator, args, serial, foreground)
        seen = sorted({s["activity"] or "(none)" for s in before_consent})
        summary["consentPhase"] = {
            "samples": before_consent,
            "activitiesSeen": seen,
            # True: Meta's consent dialog was in front for this session (measured).
            # None: not observed (it may have been answered between 1 s samples); a person confirms.
            "consentDialogSeen": True if CONSENT_DIALOG in seen else None,
            "secondsUntilAnswered": before_consent[-1]["tS"] if before_consent else None,
        }
        (local_dir / "probe-summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

        m = summary["measured"]
        print("\n================ G1 result ================")
        print(f"Device          {summary['device']} / {summary['product']}  Android {summary['androidVersion']}  "
              f"({summary['horizonBuild']})")
        print(f"Target          {args.width}x{args.height} @ {args.fps} fps")
        print(f"Actual          {m['width']}x{m['height']} @ {m['fps']} fps  aspect {m['aspect']}  {m['orientation']}")
        print(f"Returned        measured={summary['foregroundDuringCapture']['measuredReturnedToUnity']} "
              f"({len(foreground)} samples)")
        print(f"Consent phase   activities {summary['consentPhase']['activitiesSeen']}  "
              f"answered after ~{summary['consentPhase']['secondsUntilAnswered']} s")
        print(f"Encoder         {summary['encoder']['name']} hw={summary['encoder']['hardware']} "
              f"profile={summary['encoder']['profile']} bitrate={summary['encoder']['achievedBitrate']}")
        for name, value in summary["g1"]["criteria"].items():
            print(f"  {name:<28} {value.upper()}")
        print(f"VERDICT         {summary['g1']['verdict']}")
        print(f"Summary         {local_dir / 'probe-summary.json'}")
        return 0 if summary["g1"]["verdict"] == "PASS" else 2
    except ProbeError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
