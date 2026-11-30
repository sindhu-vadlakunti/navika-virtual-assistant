"""Regression tests for resilient logbook storage loading."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import logbook


class LogbookStorageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.path = Path(self.temp_dir.name) / "logbook.json"
        self.path_patch = patch.object(logbook, "LOGBOOK_FILE", self.path)
        self.path_patch.start()
        self.addCleanup(self.path_patch.stop)

    def test_empty_json_object_is_treated_as_empty_logbook(self):
        self.path.write_text("{}", encoding="utf-8")

        self.assertEqual(logbook.list_entries(), [])
        self.assertEqual(logbook._load(), {"entries": [], "next_ser": 1, "deleted_maintenance": []})

    def test_missing_next_ser_is_recovered_from_existing_entries(self):
        self.path.write_text(
            json.dumps({"entries": [{"ser": "04", "date_occurred": "2026-07-01"}]}),
            encoding="utf-8",
        )

        loaded = logbook._load()

        self.assertEqual(loaded["next_ser"], 5)

    def test_save_replaces_file_with_complete_json(self):
        data = {"entries": [], "next_ser": 3}

        logbook._save(data)

        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8")), data)
        self.assertEqual(list(self.path.parent.glob("logbook_*.tmp")), [])

    def test_ship_name_is_stored_and_updated_with_logbook_entry(self):
        success, _, entry = logbook.add_entry("admin", {
            "record_type": "maintenance",
            "defect": "Routine inspection",
            "ship_name": "INS Example",
        })

        self.assertTrue(success)
        self.assertEqual(entry["ship_name"], "INS Example")
        self.assertEqual(logbook.list_entries("maintenance")[0]["ship_name"], "INS Example")

        updated, _ = logbook.update_entry("admin", entry["ser"], {"ship_name": "INS Updated"})

        self.assertTrue(updated)
        self.assertEqual(logbook.list_entries("maintenance")[0]["ship_name"], "INS Updated")

    def test_listing_separates_legacy_query_and_answer_without_deleting_operational_data(self):
        entry = {"ser": "01", "record_type": "defect", "defect": "Cooling pressure",
                 "ai_question": "Why is the pressure low?", "cause": "Why is the pressure low?",
                 "action_taken": "Assistant guidance text", "guidance_source": "NAVIKA procedure",
                 "remarks": "Auto-logged from assistant query. NAVIKA guidance is pending technician confirmation."}
        logbook._save({"entries": [entry], "next_ser": 2})
        before = self.path.read_bytes()
        listed = logbook.list_entries("defect")[0]
        self.assertNotIn("ai_question", listed)
        self.assertEqual(listed["cause"], "")
        self.assertEqual(listed["action_taken"], "")
        self.assertNotIn("assistant query", listed["remarks"].lower())
        self.assertEqual(self.path.read_bytes(), before)
        entry["actual_work"] = "Replaced leaking seal and verified pressure."
        logbook._save({"entries": [entry], "next_ser": 2})
        self.assertEqual(logbook.list_entries("defect")[0]["action_taken"], entry["actual_work"])

    def test_maintenance_completion_creates_one_completed_record(self):
        task = {
            "key": "EDR:DAILY-001",
            "subsystem": "EDR",
            "subsystem_name": "Energy Distribution Rack",
            "task_name": "Outer Cleaning",
            "description": "Clean the outside surfaces.",
            "frequency_label": "Daily",
            "next_due": "2026-08-26",
        }

        entry, created = logbook.ensure_maintenance_completion(
            task, "2026-08-25", "admin"
        )
        repeated_entry, repeated_created = logbook.ensure_maintenance_completion(
            task, "2026-08-25", "admin"
        )

        self.assertTrue(created)
        self.assertFalse(repeated_created)
        self.assertEqual(entry["record_type"], "maintenance")
        self.assertEqual(entry["completed_on"], "2026-08-25")
        self.assertEqual(entry["maintenance_task_key"], "EDR:DAILY-001")
        self.assertEqual(repeated_entry["ser"], entry["ser"])
        self.assertEqual(len(logbook.list_entries("maintenance")), 1)

    def test_completion_keeps_traceable_work_parts_and_verification(self):
        task = {
            "key": "EDR:DAILY-001",
            "subsystem": "EDR",
            "subsystem_name": "Energy Distribution Rack",
            "task_name": "Outer Cleaning",
            "description": "Clean the outside surfaces.",
            "frequency_label": "Daily",
            "next_due": "2026-08-26",
        }
        details = {
            "asset_name": "Energy Distribution Rack",
            "asset_id": "EDR-01",
            "asset_serial": "EDR-0007",
            "reported_by": "admin",
            "work_status": "Completed",
            "actual_work": "Removed dust and cleaned the intake grilles.",
            "verification_test": "Visual inspection and power-on check",
            "verification_result": "Passed",
            "verified_by": "supervisor",
            "parts": [{
                "part_id": "CLN-01",
                "name": "Lint-free cloth",
                "quantity": 2,
                "action": "Used",
                "source": "Maintenance kit",
                "old_part_condition": "",
            }],
            "no_parts_used": False,
        }

        entry, created = logbook.ensure_maintenance_completion(
            task, "2026-08-25", "admin", completion_details=details
        )
        refreshed, repeated = logbook.ensure_maintenance_completion(
            task, "2026-08-25", "admin", completion_details=details
        )

        self.assertTrue(created)
        self.assertFalse(repeated)
        self.assertEqual(refreshed["ser"], entry["ser"])
        self.assertEqual(entry["actual_work"], details["actual_work"])
        self.assertEqual(entry["verification_result"], "Passed")
        self.assertEqual(entry["parts"][0]["part_id"], "CLN-01")
        self.assertEqual(entry["parts"][0]["quantity"], "2")
        self.assertIn("Lint-free cloth", entry["spares_used"])
        self.assertFalse(entry["no_parts_used"])

    def test_deleted_maintenance_completion_is_not_recreated_by_schedule_reconciliation(self):
        task = {
            "key": "EDR:DAILY-001",
            "subsystem": "EDR",
            "subsystem_name": "Energy Distribution Rack",
            "task_name": "Outer Cleaning",
            "description": "Clean the outside surfaces.",
            "frequency_label": "Daily",
        }

        entry, created = logbook.ensure_maintenance_completion(task, "2026-08-25", "admin")
        deleted, delete_message = logbook.delete_entry("admin", entry["ser"])
        recreated, recreated_flag = logbook.ensure_maintenance_completion(task, "2026-08-25", "admin")

        self.assertTrue(created)
        self.assertTrue(deleted)
        self.assertIn(entry["ser"], delete_message)
        self.assertIsNone(recreated)
        self.assertFalse(recreated_flag)
        self.assertEqual(logbook.list_entries("maintenance"), [])
        self.assertEqual(
            logbook._load()["deleted_maintenance"],
            ["EDR:DAILY-001|2026-08-25"],
        )

    def test_ai_draft_keeps_guidance_and_recommendations_separate_from_work(self):
        entry = logbook.auto_log_fault(
            "Tx Power Supply (TXPS) Replacement",
            "aag_002",
            "STEP 1. Isolate the equipment. STEP 2. Replace the TXPS.",
            "TXPS replacement procedure",
            [{
                "part_id": "ONB-001",
                "name": "TX Power Supply",
                "recommended_qty": 1,
                "source": "Critical onboard",
                "criticality": "HIGH",
            }],
            "admin",
            asset_id="AAG",
            asset_name="Antenna Array Group (Active Antenna Group)",
            question_text="How do I replace the TXPS?",
        )

        self.assertEqual(entry["record_type"], "defect")
        self.assertEqual(entry["asset_id"], "AAG")
        self.assertEqual(entry["reported_by"], "admin")
        self.assertEqual(entry["diagnosis"], "TXPS replacement procedure")
        self.assertEqual(entry["guidance_source"], "NAVIKA fixed-fault procedure")
        self.assertNotIn("ai_question", entry)
        self.assertEqual(entry["recommended_parts"][0]["part_id"], "ONB-001")
        self.assertEqual(entry["spares_used"], "")
        self.assertEqual(entry["actual_work"], "")
        self.assertEqual(entry["completed_on"], "")

    def test_old_ai_draft_is_enriched_without_claiming_completion(self):
        logbook._save({"entries": [{
            "ser": "01",
            "fault_id": "aag_002",
            "undertaken_by": "admin",
            "completed_on": "2026-08-26",
            "work_status": "Draft — technician confirmation needed",
            "actual_work": "",
        }], "next_ser": 2})
        catalogue = [{
            "fault_id": "aag_002",
            "fault_name": "Tx Power Supply (TXPS) Replacement",
            "subsystem": "AAG",
            "subsystem_full": "Antenna Array Group (Active Antenna Group)",
            "related_alarm": "TXPS replacement procedure",
            "fixed_answer": "Replace the TX Power Supply.",
        }]

        changed = logbook.enrich_ai_drafts(
            catalogue,
            lambda _procedure: [{"part_id": "ONB-001", "name": "TX Power Supply"}],
        )
        entry = logbook.list_entries("defect")[0]

        self.assertTrue(changed)
        self.assertEqual(entry["asset_id"], "AAG")
        self.assertEqual(entry["reported_by"], "admin")
        self.assertEqual(entry["diagnosis"], "TXPS replacement procedure")
        self.assertEqual(entry["recommended_parts"][0]["part_id"], "ONB-001")
        self.assertEqual(entry["completed_on"], "")
        self.assertEqual(entry["work_status"], "Resolution reported — work details required")


if __name__ == "__main__":
    unittest.main()
