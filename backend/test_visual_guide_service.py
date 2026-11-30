import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import visual_guide_service
import visual_transport


class VisualGuideServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        patches = [
            patch.object(
                visual_guide_service,
                "STATE_FILE",
                root / "visual_guide_sessions.json",
            ),
            patch.object(
                visual_transport,
                "STATE_FILE",
                root / "visual_transport.json",
            ),
            # Run against the default site settings, never the operator's
            # live data/site_settings.json (e.g. Assistant identity toggled on).
            patch.object(
                visual_guide_service.settings_store,
                "SETTINGS_FILE",
                root / "site_settings.json",
            ),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def open_quest(self):
        return visual_transport.open_session(
            "quest-1", "2.0.0", "usb-reverse"
        )

    def start_guide(self, fault_id="fault_001"):
        visual = self.open_quest()
        status, message, guide_session = visual_guide_service.start_session(
            fault_id,
            "The FSU is dead",
            "technician",
            "quest-1",
            visual["session_id"],
        )
        self.assertEqual(status, "ok", message)
        return visual, guide_session

    def test_fixed_fault_catalog_parses_uppercase_dot_steps(self):
        guide = visual_guide_service.get_guide("fault_001")
        self.assertEqual(guide["guide_id"], "vg_fault_001")
        self.assertEqual(guide["total_steps"], 3)
        self.assertIn("SCG", guide["steps"][0]["instruction"])
        self.assertEqual(guide["steps"][0]["machine"], "PCR")
        self.assertEqual(guide["steps"][0]["part"], "SCG")
        self.assertEqual(guide["steps"][2]["animation_id"], "fault_1_step_3")

    def test_all_fixed_fault_rows_have_a_visual_guide(self):
        faults = visual_guide_service._load_faults()
        missing = [
            item.get("fault_id") for item in faults
            if visual_guide_service.get_guide(item.get("fault_id")) is None
        ]
        self.assertEqual(missing, [])

    def test_all_fixed_fault_steps_have_aligned_hindi_instructions(self):
        for fault in visual_guide_service._load_faults():
            guide = visual_guide_service.get_guide(fault.get("fault_id"))
            self.assertTrue(
                all(step.get("instruction_hi") for step in guide["steps"]),
                fault.get("fault_id"),
            )

    def test_duplicate_hindi_blocks_use_translated_final_actions(self):
        guide = visual_guide_service.get_guide("ups_006")
        self.assertEqual(guide["total_steps"], 2)
        self.assertIn("karein", guide["steps"][0]["instruction_hi"].lower())

    def test_start_queues_only_first_step(self):
        expected_audio = {
            "audio_id": "fault_001:1:en",
            "audio_available": True,
            "audio_format": "mp3",
            "audio_mime_type": "audio/mpeg",
            "audio_encoding": "base64",
            "audio_base64": "cached-step-audio",
        }
        with patch.object(
            visual_guide_service.visual_guide_audio,
            "get_step_audio_payload",
            return_value=expected_audio,
        ):
            visual, session = self.start_guide()
        events = visual_transport.get_events(
            "quest-1", visual["session_id"], "0"
        )["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["type"], "visual_guide_step")
        self.assertEqual(events[0]["step_number"], 1)
        self.assertEqual(events[0]["machine"], "PCR")
        self.assertEqual(events[0]["part"], "SCG")
        self.assertEqual(events[0]["action"], "")
        self.assertEqual(events[0]["catalog_match"], "machine_part")
        self.assertEqual(events[0]["audio_base64"], "cached-step-audio")
        self.assertTrue(events[0]["audio_available"])
        self.assertEqual(session["current_step"], 1)

    def test_start_logs_lifecycle_without_dumping_full_guide(self):
        with patch.object(
            visual_guide_service.visual_guide_audio,
            "get_step_audio_payload",
            return_value={
                "audio_available": True,
                "audio_base64": "private-audio-content",
            },
        ), self.assertLogs("visual_guide_service", level="INFO") as captured:
            _, session = self.start_guide()

        output = "\n".join(captured.output)
        self.assertIn("Visual Guide start requested", output)
        self.assertIn("Visual Guide started", output)
        self.assertIn(session["visual_guide_session_id"], output)
        self.assertNotIn("definition_json", output)
        self.assertNotIn('"steps":', output)
        self.assertNotIn("private-audio-content", output)

    def test_browser_answer_language_selects_guide_instruction_language(self):
        visual = self.open_quest()
        status, message, session = visual_guide_service.start_session(
            "fault_001",
            "FSU kaam nahi kar raha hai",
            "technician",
            "quest-1",
            visual["session_id"],
            "hi",
        )
        self.assertEqual(status, "ok", message)
        self.assertEqual(session["language"], "hi")
        event = visual_transport.get_events(
            "quest-1", visual["session_id"], "0"
        )["events"][0]
        self.assertEqual(event["language"], "hi")
        self.assertIn("nirikshan karein", event["instruction"].lower())
        self.assertNotIn("instruction_hi", event)

    def test_selected_assistant_steps_highlight_named_parts_without_animation(self):
        visual = self.open_quest()
        status, message, session = visual_guide_service.start_ad_hoc_session(
            "Clean ECBU",
            [
                {"instruction": "Check the SCG/PCR cabinet."},
                {"instruction": "Remove and re-insert the ECBU after cleaning."},
            ],
            "How to clean ECBU?",
            "technician",
            "quest-1",
            visual["session_id"],
        )

        self.assertEqual(status, "ok", message)
        self.assertEqual(session["guide_title"], "Clean ECBU")
        self.assertEqual(session["total_steps"], 2)
        event = visual_transport.get_events(
            "quest-1", visual["session_id"], "0"
        )["events"][0]
        self.assertEqual(event["type"], "visual_guide_step")
        self.assertEqual(event["guide_mode"], "assistant_instruction")
        self.assertEqual(event["instruction"], "Check the SCG/PCR cabinet.")
        self.assertEqual(event["animation_id"], "")
        self.assertEqual((event["machine"], event["part"], event["action"]), ("PCR", "SCG", ""))
        self.assertEqual(event["catalog_match"], "machine_part")
        self.assertEqual([item["part"] for item in event["parts"]], ["SCG"])
        self.assertTrue(event["audio_runtime_fallback"])

        status, _, advanced = visual_guide_service.advance(
            session["visual_guide_session_id"], "quest-1", 1, "next-1"
        )
        self.assertEqual(status, "ok")
        self.assertEqual(advanced["current_step"], 2)

    def test_next_is_ordered_and_duplicate_request_is_idempotent(self):
        visual, session = self.start_guide()
        guide_id = session["visual_guide_session_id"]
        status, _, advanced = visual_guide_service.advance(
            guide_id, "quest-1", 1, "next-1"
        )
        self.assertEqual(status, "ok")
        self.assertEqual(advanced["current_step"], 2)
        status, _, duplicate = visual_guide_service.advance(
            guide_id, "quest-1", 1, "next-1"
        )
        self.assertEqual(status, "ok")
        self.assertEqual(duplicate["current_step"], 2)
        status, _, _ = visual_guide_service.advance(
            guide_id, "quest-1", 1, "different-request"
        )
        self.assertEqual(status, "stale_step")
        events = visual_transport.get_events(
            "quest-1", visual["session_id"], "0"
        )["events"]
        self.assertEqual([event["step_number"] for event in events], [1, 2])

    def test_query_after_step_two_resumes_at_step_three_only_after_completion(self):
        visual, session = self.start_guide()
        guide_id = session["visual_guide_session_id"]
        visual_guide_service.advance(guide_id, "quest-1", 1, "next-1")
        status, _, paused, duplicate = visual_guide_service.begin_query(
            guide_id,
            "quest-1",
            2,
            "query-1",
            "Which connector should I inspect?",
        )
        self.assertEqual(status, "ok")
        self.assertFalse(duplicate)
        self.assertEqual(paused["status"], "answering_query")
        self.assertEqual(paused["pending_query"]["resume_step"], 3)
        before_complete = visual_transport.get_events(
            "quest-1", visual["session_id"], "0"
        )["events"]
        self.assertEqual([item["step_number"] for item in before_complete], [1, 2])

        query_id = paused["pending_query"]["query_id"]
        visual_guide_service.record_query_answer(
            guide_id, query_id, {"response": "Inspect CN1", "audio_job_id": "job-1"}
        )
        status, _, resumed = visual_guide_service.complete_query(
            guide_id, "quest-1", query_id, "query-complete-1"
        )
        self.assertEqual(status, "ok")
        self.assertEqual(resumed["status"], "active")
        self.assertEqual(resumed["current_step"], 3)
        after_complete = visual_transport.get_events(
            "quest-1", visual["session_id"], "0"
        )["events"]
        self.assertEqual([item["step_number"] for item in after_complete], [1, 2, 3])

    def test_reconnect_rebinds_and_replays_only_current_step(self):
        first, session = self.start_guide()
        guide_id = session["visual_guide_session_id"]
        visual_guide_service.advance(guide_id, "quest-1", 1, "next-1")
        replacement = visual_transport.open_session(
            "quest-1", "2.0.1", "usb-reverse"
        )
        rebound = visual_guide_service.rebind_device_session(
            "quest-1", replacement["session_id"]
        )
        self.assertEqual(rebound, [guide_id])
        current = visual_guide_service.get_session(guide_id)
        self.assertEqual(current["visual_session_id"], replacement["session_id"])
        events = visual_transport.get_events(
            "quest-1", replacement["session_id"], "0"
        )["events"]
        self.assertEqual(len(events), 1)
        self.assertEqual(events[-1]["step_number"], 2)
        self.assertTrue(events[-1]["recovered"])


if __name__ == "__main__":
    unittest.main()
