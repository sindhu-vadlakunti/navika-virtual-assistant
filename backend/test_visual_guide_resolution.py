import unittest
from unittest.mock import patch

import rag_server


class VisualGuideResolutionTests(unittest.TestCase):
    def test_fsu_pcr_wording_resolves_to_the_existing_approved_guide(self):
        response = rag_server.resolve_visual_guide(
            rag_server.VisualGuideResolveRequest(
                question="We are facing some issues in FSU in PCR. How to fix it?"
            )
        )

        self.assertTrue(response["success"])
        self.assertTrue(response["available"])
        self.assertEqual(response["fault_id"], "fault_001")
        self.assertEqual(response["guide_id"], "vg_fault_001")

    def test_assistant_steps_start_an_instruction_only_quest_guide(self):
        request = rag_server.VisualGuideAssistantStartRequest(
            title="Clean ECBU",
            steps=[
                {"instruction": "Check the SCG/PCR cabinet."},
                {"instruction": "Clean and re-insert the ECBU."},
            ],
            device_id="quest-1",
            visual_session_id="session-1",
        )
        expected_session = {
            "visual_guide_session_id": "visual-guide-1",
            "current_step": 1,
            "total_steps": 2,
        }
        with patch.object(
            rag_server.visual_transport,
            "list_active_sessions",
            return_value=[{"device_id": "quest-1", "session_id": "session-1"}],
        ), patch.object(
            rag_server.visual_guide_service,
            "start_ad_hoc_session",
            return_value=("ok", "Assistant Visual Guide started", expected_session),
        ) as start:
            response = rag_server.visual_guide_assistant_start(request)

        self.assertTrue(response["success"])
        self.assertEqual(response["session"], expected_session)
        self.assertEqual(start.call_args.args[0], "Clean ECBU")
        self.assertEqual(start.call_args.args[1][1]["instruction"], "Clean and re-insert the ECBU.")


if __name__ == "__main__":
    unittest.main()
