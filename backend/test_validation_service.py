import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

import validation_service
import visual_transport


def evidence_image(rectangles):
    image = Image.new("RGB", (640, 480), "white")
    draw = ImageDraw.Draw(image)
    for rectangle in rectangles:
        draw.rectangle(rectangle, fill=(20, 70, 220))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


class ValidationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        patches = [
            patch.object(validation_service, "STATE_FILE", root / "validation_sessions.json"),
            patch.object(validation_service, "EVIDENCE_DIR", root / "evidence"),
            patch.object(visual_transport, "STATE_FILE", root / "visual_transport.json"),
            patch.object(
                validation_service,
                "_detect_with_yolo_world",
                return_value=[{
                    "label": "blue marker pen",
                    "confidence": 0.93,
                    "box": [0.2, 0.4, 0.8, 0.6],
                }],
            ),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def start_local(self):
        success, message, session = validation_service.start_session(
            "poc_service_marker_unsecured",
            "validation_poc_service_marker_v1",
            "technician",
            "local-browser",
            "",
        )
        self.assertTrue(success, message)
        return session

    def test_poc_question_matching(self):
        workflow = validation_service.match_poc_fault(
            "How do I rectify the unsecured maintenance marker condition?"
        )
        self.assertEqual(workflow["fault_id"], "poc_service_marker_unsecured")
        self.assertIsNone(validation_service.match_poc_fault("Why is FSU failing?"))

    def test_session_starts_at_first_structured_step(self):
        session = self.start_local()
        self.assertEqual(session["current_step"], 1)
        self.assertEqual(session["total_steps"], 4)
        self.assertEqual(
            session["current_step_data"]["animation_id"], "poc_marker_identify"
        )

    def test_failed_step_does_not_advance(self):
        session = self.start_local()
        success, _, result = validation_service.submit_evidence(
            session["validation_session_id"],
            1,
            evidence_image([]),
        )
        self.assertTrue(success)
        self.assertEqual(result["result"]["status"], "inconclusive")
        self.assertEqual(result["session"]["current_step"], 1)
        self.assertEqual(result["session"]["completed_steps"], [])

    def test_yolo_world_detection_is_required(self):
        with patch.object(validation_service, "_detect_with_yolo_world", return_value=[]):
            result = validation_service.validate_marker_image(
                evidence_image([(170, 205, 470, 275)]), 1
            )
        self.assertEqual(result["status"], "inconclusive")
        self.assertIn("YOLO-World", result["message"])

    def test_four_passes_complete_workflow(self):
        session = self.start_local()
        session_id = session["validation_session_id"]
        samples = [
            evidence_image([(170, 205, 470, 275)]),
            evidence_image([(100, 205, 390, 275), (500, 215, 560, 265)]),
            evidence_image([(170, 205, 470, 275)]),
            evidence_image([(190, 210, 450, 270)]),
        ]
        for step, sample in enumerate(samples, start=1):
            success, message, result = validation_service.submit_evidence(
                session_id, step, sample, f"step-{step}.jpg"
            )
            self.assertTrue(success, message)
            self.assertEqual(result["result"]["status"], "passed")
        final = validation_service.get_session(session_id)
        self.assertEqual(final["status"], "completed")
        self.assertEqual(final["completed_steps"], [1, 2, 3, 4])
        self.assertEqual(len(list(validation_service.EVIDENCE_DIR.glob("*.jpg"))), 4)

    def test_pause_and_resume_preserve_step(self):
        session = self.start_local()
        session_id = session["validation_session_id"]
        success, _, paused = validation_service.set_paused(session_id, True)
        self.assertTrue(success)
        self.assertEqual(paused["status"], "paused")
        success, _, resumed = validation_service.set_paused(session_id, False)
        self.assertTrue(success)
        self.assertEqual(resumed["status"], "active")
        self.assertEqual(resumed["current_step"], 1)

    def test_quest_session_receives_step_and_result_events(self):
        visual = visual_transport.open_session("quest-poc", "1.0", "usb-reverse")
        success, message, session = validation_service.start_session(
            "poc_service_marker_unsecured",
            "validation_poc_service_marker_v1",
            "technician",
            "quest-poc",
            visual["session_id"],
        )
        self.assertTrue(success, message)
        initial = visual_transport.get_events(
            "quest-poc", visual["session_id"], "0"
        )
        self.assertEqual(initial["events"][0]["type"], "validation_step")
        success, _, _ = validation_service.submit_evidence(
            session["validation_session_id"],
            1,
            evidence_image([(170, 205, 470, 275)]),
        )
        self.assertTrue(success)
        followup = visual_transport.get_events(
            "quest-poc", visual["session_id"], initial["cursor"]
        )
        self.assertEqual(
            [event["type"] for event in followup["events"]],
            ["validation_result", "validation_step"],
        )


if __name__ == "__main__":
    unittest.main()
