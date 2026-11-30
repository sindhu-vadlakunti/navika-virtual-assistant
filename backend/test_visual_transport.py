import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import visual_transport


class VisualTransportTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        state_patch = patch.object(
            visual_transport,
            "STATE_FILE",
            Path(self.temp_dir.name) / "visual_transport.json",
        )
        state_patch.start()
        self.addCleanup(state_patch.stop)

    def test_usb_session_and_empty_poll(self):
        session = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        result = visual_transport.get_events("quest-1", session["session_id"], "0")
        self.assertEqual(result, {"cursor": "0", "events": []})
        self.assertEqual(session["transport"], "usb-reverse")

    def test_usb_reverse_localhost_session(self):
        session = visual_transport.open_session("quest-usb", "1.0.0", "usb-reverse")
        active = visual_transport.list_active_sessions()
        self.assertEqual(active[0]["session_id"], session["session_id"])
        self.assertEqual(active[0]["transport"], "usb-reverse")

    def test_non_usb_transport_is_rejected(self):
        self.assertIsNone(
            visual_transport.open_session("quest-network", "1.0.0", "wireless")
        )
        self.assertIsNone(
            visual_transport.open_session("quest-empty", "1.0.0", "")
        )

    def test_stale_session_is_not_offered_as_connected(self):
        session = visual_transport.open_session("quest-stale", "1.0.0", "usb-reverse")
        data = visual_transport._load()
        data["sessions"][session["session_id"]]["last_seen_utc"] = (
            datetime.now(timezone.utc)
            - timedelta(seconds=visual_transport.ACTIVE_SESSION_TTL_SECONDS + 1)
        ).isoformat()
        visual_transport._save(data)
        self.assertEqual(visual_transport.list_active_sessions(), [])

    def test_invalid_session_is_rejected(self):
        self.assertIsNone(visual_transport.get_events("quest-1", "missing", "0"))
        status, event = visual_transport.scan("quest-1", "missing", "AAG")
        self.assertEqual(status, "invalid_session")
        self.assertIsNone(event)

    def test_unknown_qr_marker_is_rejected(self):
        session = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        status, event = visual_transport.scan(
            "quest-1", session["session_id"], "NOT-A-SUBSYSTEM"
        )
        self.assertEqual(status, "unknown_marker")
        self.assertIsNone(event)

    def test_scan_queues_startup_and_maintenance_report(self):
        session = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        with patch.object(
            visual_transport.maintenance_schedule,
            "get_schedule",
            return_value={
                "initialized": True,
                "tasks": [{
                    "key": "AAG:QUARTERLY-001",
                    "subsystem": "AAG",
                    "task_name": "Inspect seals",
                    "description": "Inspect sealing",
                    "frequency": "quarterly",
                    "status": "due_today",
                    "last_completed": "2026-04-23",
                    "next_due": "2026-07-23",
                    "days_until_due": 0,
                    "duration_minutes": 15,
                    "tools_required": ["Torch"],
                }],
            },
        ):
            status, queued = visual_transport.scan(
                "quest-1", session["session_id"], "aag"
            )
        self.assertEqual(status, "ok")
        polled = visual_transport.get_events("quest-1", session["session_id"], "0")
        event = polled["events"][0]
        self.assertEqual(event["id"], queued["id"])
        self.assertEqual(event["type"], "machine_report")
        self.assertEqual(event["machine_id"], "AAG")
        self.assertTrue(event["has_due_today"])
        self.assertTrue(event["startup_procedure"])
        self.assertTrue(event["maintenance_schedule"])
        self.assertEqual(event["activities"][0]["title"], "Inspect seals")

    def test_duplicate_poll_returns_same_stable_event(self):
        session = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        event = visual_transport.enqueue_event(
            session["session_id"], "ai_response", {"response": "Check connector"}
        )
        first = visual_transport.get_events("quest-1", session["session_id"], "0")
        duplicate = visual_transport.get_events("quest-1", session["session_id"], "0")
        self.assertEqual(first["events"][0]["id"], event["id"])
        self.assertEqual(duplicate["events"][0]["id"], event["id"])
        after = visual_transport.get_events(
            "quest-1", session["session_id"], first["cursor"]
        )
        self.assertEqual(after["events"], [])
        self.assertEqual(after["cursor"], first["cursor"])

    def test_event_delivery_logs_outgoing_json_without_audio_content(self):
        session = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        with self.assertLogs("visual_transport", level="INFO") as captured:
            visual_transport.enqueue_event(
                session["session_id"],
                "visual_guide_step",
                {
                    "step_number": 1,
                    "total_steps": 3,
                    "instruction": "Inspect the cabinet",
                    "machine": "PCR",
                    "part": "SCG",
                    "action": "inspect",
                    "audio_base64": "private-audio-content",
                },
            )
            visual_transport.get_events("quest-1", session["session_id"], "0")

        output = "\n".join(captured.output)
        self.assertIn("Visual Guide step queued", output)
        self.assertIn("Visual Guide step sent to Quest", output)
        self.assertIn('"current_step": 1', output)
        self.assertIn('"total_steps": 3', output)
        self.assertIn('"machine": "PCR"', output)
        self.assertIn('"part": "SCG"', output)
        self.assertIn('"action": "inspect"', output)
        self.assertIn('"instruction": "Inspect the cabinet"', output)
        self.assertNotIn("private-audio-content", output)

    def test_ai_response_delivery_logs_neat_complete_mixed_reality_json(self):
        session = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        with self.assertLogs("visual_transport", level="INFO") as captured:
            visual_transport.enqueue_event(
                session["session_id"],
                "ai_response",
                {
                    "response_text": "Inspect the cabinet",
                    "animation_trigger": "fault_1",
                    "animation_details": {
                        "mode": "fixed_fault_guide",
                        "total_steps": 1,
                        "steps": [{"animation_id": "fault_1_step_1"}],
                    },
                },
            )
            visual_transport.get_events("quest-1", session["session_id"], "0")

        output = "\n".join(captured.output)
        self.assertIn("MIXED REALITY RESPONSE SENT", output)
        self.assertIn("sent_json:", output)
        self.assertIn('"response_text": "Inspect the cabinet"', output)
        self.assertIn('"mode": "fixed_fault_guide"', output)
        self.assertIn('"animation_id": "fault_1_step_1"', output)

    def test_reconnect_preserves_undelivered_events_and_sequence(self):
        first = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        queued = visual_transport.enqueue_event(
            first["session_id"], "ai_response", {"response": "Preserved"}
        )
        replacement = visual_transport.open_session("quest-1", "1.0.1", "usb-reverse")
        polled = visual_transport.get_events(
            "quest-1", replacement["session_id"], "0"
        )
        self.assertEqual(polled["events"][0]["id"], queued["id"])
        next_event = visual_transport.enqueue_event(
            replacement["session_id"], "ai_response", {"response": "Next"}
        )
        self.assertEqual(next_event["sequence"], queued["sequence"] + 1)

    def test_ai_response_routes_only_to_selected_session(self):
        first = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        second = visual_transport.open_session("quest-2", "1.0.0", "webusb-reverse")
        visual_transport.enqueue_event(
            second["session_id"],
            "ai_response",
            {"response_text": "Selected", "response": "Selected"},
        )
        self.assertEqual(
            visual_transport.get_events("quest-1", first["session_id"], "0")["events"],
            [],
        )
        second_events = visual_transport.get_events(
            "quest-2", second["session_id"], "0"
        )["events"]
        self.assertEqual(second_events[0]["response_text"], "Selected")

    def test_discard_events_removes_only_selected_types(self):
        session = visual_transport.open_session("quest-1", "1.0.0", "usb-reverse")
        visual_transport.enqueue_event(
            session["session_id"], "visual_guide_step", {"step_number": 1}
        )
        retained = visual_transport.enqueue_event(
            session["session_id"], "ai_response", {"response": "Keep me"}
        )
        removed = visual_transport.discard_events(
            session["session_id"], {"visual_guide_step"}
        )
        self.assertEqual(removed, 1)
        events = visual_transport.get_events(
            "quest-1", session["session_id"], "0"
        )["events"]
        self.assertEqual([event["id"] for event in events], [retained["id"]])


if __name__ == "__main__":
    unittest.main()
