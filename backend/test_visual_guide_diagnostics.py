"""Phase 1 diagnostics: identity logging must describe, never change, guides."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import parts_catalog
import visual_guide_service
import visual_transport


class VisualGuideDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        for item in (
            patch.object(visual_guide_service, "STATE_FILE", root / "visual_guide_sessions.json"),
            patch.object(visual_transport, "STATE_FILE", root / "visual_transport.json"),
            # Default site settings, independent of the live operator file.
            patch.object(visual_guide_service.settings_store, "SETTINGS_FILE", root / "site_settings.json"),
        ):
            item.start()
            self.addCleanup(item.stop)
        self.visual = visual_transport.open_session("quest-1", "2.0.0", "usb-reverse")

    def _identity_lines(self, records):
        return [record.getMessage() for record in records if "Visual Guide identity:" in record.getMessage()]

    def test_fixed_fault_logs_one_identity_line_per_step_with_catalog(self):
        with self.assertLogs("visual_guide_service", level="INFO") as captured:
            status, message, _ = visual_guide_service.start_session(
                "fault_001", "The FSU is dead", "technician", "quest-1", self.visual["session_id"]
            )
        self.assertEqual(status, "ok", message)

        lines = self._identity_lines(captured.records)
        self.assertEqual(len(lines), 3)
        fingerprint = parts_catalog.catalog_fingerprint()
        self.assertRegex(fingerprint, r"^[0-9a-f]{12}$")
        for line in lines:
            self.assertIn("guide_id=vg_fault_001", line)
            self.assertIn("mode=approved_fixed_fault", line)
            self.assertIn(f"catalog={fingerprint}", line)
        self.assertIn("step=1/3 machine='PCR' part='SCG' action='' catalog_match=machine_part", lines[0])
        self.assertIn("step=2/3 machine='PCR' part='ECBU' action='remove' catalog_match=full", lines[1])
        self.assertIn("'ECBU:remove:full', 'LOSU:remove:full', 'FSU:remove:full'", lines[1])
        self.assertIn("step=3/3 machine='PCR' part='ECBU' action='reinsert' catalog_match=full", lines[2])

    def test_assistant_guide_identity_lines_show_text_only_mode(self):
        flag_off = patch.object(visual_guide_service.settings_store, "get",
                                lambda key, default=None: False if key == "visual_guide_assistant_identity"
                                else {"visual_guide_identity_fields": True}.get(key, default))
        with flag_off, self.assertLogs("visual_guide_service", level="INFO") as captured:
            status, message, _ = visual_guide_service.start_ad_hoc_session(
                "Clean DRC",
                [{"instruction": "Check the RPG / PCR cabinet."}, {"instruction": "Re-insert the DRC."}],
                "drc question",
                "technician",
                "quest-1",
                self.visual["session_id"],
            )
        self.assertEqual(status, "ok", message)

        lines = self._identity_lines(captured.records)
        self.assertEqual(len(lines), 2)
        for line in lines:
            self.assertIn("mode=assistant_instruction", line)
            self.assertIn("machine='' part='' action='' catalog_match=none parts=[]", line)

    def test_identified_assistant_guide_logs_no_warning(self):
        # Step 1 names nothing but inherits PCR from step 2, so no step is identity-less.
        with self.assertNoLogs("visual_guide_service", level="WARNING"):
            status, message, _ = visual_guide_service.start_ad_hoc_session(
                "Wait",
                [{"instruction": "Wait for five minutes."}, {"instruction": "Check the RPG / PCR cabinet."}],
                "wait question",
                "technician",
                "quest-1",
                self.visual["session_id"],
            )
        self.assertEqual(status, "ok", message)

    def test_unidentified_assistant_guide_logs_a_warning_per_step(self):
        with self.assertLogs("visual_guide_service", level="WARNING") as captured:
            status, message, _ = visual_guide_service.start_ad_hoc_session(
                "Wait",
                [{"instruction": "Wait for five minutes."}, {"instruction": "Clean the fan."}],
                "wait question",
                "technician",
                "quest-1",
                self.visual["session_id"],
            )
        self.assertEqual(status, "ok", message)
        warnings = [r.getMessage() for r in captured.records if "Visual Guide step without identity" in r.getMessage()]
        self.assertEqual(len(warnings), 2)
        self.assertIn("step=1/2 instruction='Wait for five minutes.'", warnings[0])
        self.assertIn("mode=assistant_instruction", warnings[1])

    def test_logging_does_not_change_the_step_payload(self):
        status, _, _ = visual_guide_service.start_session(
            "fault_001", "The FSU is dead", "technician", "quest-1", self.visual["session_id"]
        )
        self.assertEqual(status, "ok")
        delivered = visual_transport.get_events("quest-1", self.visual["session_id"], "0")
        step = next(event for event in delivered["events"] if event["type"] == "visual_guide_step")
        self.assertEqual(
            (step["machine"], step["part"], step["action"], step["catalog_match"]),
            ("PCR", "SCG", "", "machine_part"),
        )
        self.assertNotIn("catalog", step)
        self.assertNotIn("fingerprint", step)


if __name__ == "__main__":
    unittest.main()
