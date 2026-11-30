import json
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import maintenance_schedule


CATALOGUE = [
    {
        "key": "CPR:MONTHLY-001",
        "subsystem": "CPR",
        "subsystem_name": "Central Processing Rack",
        "task_id": "MONTHLY-001",
        "task_name": "Clean filter",
        "description": "",
        "frequency": "monthly",
        "frequency_label": "Monthly",
        "duration_minutes": 15,
        "tools_required": [],
    },
    {
        "key": "AAG:ANNUAL-001",
        "subsystem": "AAG",
        "subsystem_name": "Antenna Assembly Group",
        "task_id": "ANNUAL-001",
        "task_name": "Inspect labels",
        "description": "",
        "frequency": "annual",
        "frequency_label": "Annual",
        "duration_minutes": 30,
        "tools_required": [],
    },
]


class MaintenanceScheduleTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.path_patch = patch.object(
            maintenance_schedule,
            "SCHEDULE_FILE",
            Path(self.temp_dir.name) / "maintenance_schedule.json",
        )
        self.catalogue_patch = patch.object(
            maintenance_schedule, "_task_catalogue", return_value=CATALOGUE
        )
        self.path_patch.start()
        self.catalogue_patch.start()

    def tearDown(self):
        self.catalogue_patch.stop()
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_initialization_is_saved_only_once(self):
        success, _ = maintenance_schedule.initialize("tech", "2026-06-30")
        second_success, second_message = maintenance_schedule.initialize(
            "tech", "2026-07-01"
        )

        self.assertTrue(success)
        self.assertFalse(second_success)
        self.assertIn("already", second_message)
        saved = json.loads(maintenance_schedule.SCHEDULE_FILE.read_text(encoding="utf-8"))
        self.assertEqual(saved["baseline_date"], "2026-06-30")

    def test_due_dates_and_reminders_are_calculated_from_frequency(self):
        maintenance_schedule.initialize("tech", "2026-06-30")

        result = maintenance_schedule.get_schedule(today=date(2026, 7, 23))
        monthly = next(task for task in result["tasks"] if task["frequency"] == "monthly")
        annual = next(task for task in result["tasks"] if task["frequency"] == "annual")
        self.assertEqual(monthly["next_due"], "2026-07-30")
        self.assertEqual(monthly["status"], "due_soon")
        self.assertEqual(annual["next_due"], "2027-06-30")
        self.assertEqual(len(result["reminders"]), 1)

    def test_future_baseline_is_rejected(self):
        success, message = maintenance_schedule.initialize("tech", "2999-01-01")
        self.assertFalse(success)
        self.assertIn("future", message)

    def test_individual_task_date_overrides_common_baseline(self):
        success, _ = maintenance_schedule.initialize(
            "tech",
            "2026-06-30",
            {"CPR:MONTHLY-001": "2026-07-10"},
        )
        self.assertTrue(success)
        result = maintenance_schedule.get_schedule(today=date(2026, 7, 23))
        monthly = next(task for task in result["tasks"] if task["frequency"] == "monthly")
        annual = next(task for task in result["tasks"] if task["frequency"] == "annual")
        self.assertEqual(monthly["last_completed"], "2026-07-10")
        self.assertEqual(monthly["next_due"], "2026-08-10")
        self.assertEqual(annual["last_completed"], "2026-06-30")

    def test_skip_and_remind_later_snoozes_without_closing_the_task(self):
        maintenance_schedule.initialize("tech", "2026-06-30")
        success, message = maintenance_schedule.skip_reminders(
            "tech", ["CPR:MONTHLY-001"], today=date(2026, 7, 23)
        )

        self.assertTrue(success, message)
        skipped = maintenance_schedule.get_schedule(today=date(2026, 7, 23))
        monthly = next(task for task in skipped["tasks"] if task["key"] == "CPR:MONTHLY-001")
        self.assertFalse(monthly["skipped"])
        self.assertEqual(monthly["last_completed"], "2026-06-30")
        self.assertEqual(monthly["next_due"], "2026-07-30")
        self.assertEqual(skipped["critical_reminders"], [])
        self.assertIn("CPR:MONTHLY-001", [task["key"] for task in skipped["reminders"]])

        maintenance_schedule.mark_completed("tech", "CPR:MONTHLY-001")
        completed = maintenance_schedule.get_schedule(today=date.today())
        monthly = next(task for task in completed["tasks"] if task["key"] == "CPR:MONTHLY-001")
        self.assertFalse(monthly["skipped"])

    def test_overdue_occurrence_becomes_missed_and_advances_automatically(self):
        maintenance_schedule.initialize("tech", "2026-06-30")

        result = maintenance_schedule.get_schedule(today=date(2026, 8, 2))
        monthly = next(task for task in result["tasks"] if task["key"] == "CPR:MONTHLY-001")
        missed = next(task for task in result["critical_reminders"] if task["key"] == "CPR:MONTHLY-001")
        self.assertEqual(monthly["next_due"], "2026-08-30")
        self.assertEqual(missed["status"], "missed")
        self.assertEqual(missed["scheduled_due"], "2026-07-30")
        self.assertFalse(missed["completable"])

    def test_completion_is_idempotent_and_marks_the_current_day_complete(self):
        maintenance_schedule.initialize("tech", "2026-06-30")
        first_success, _ = maintenance_schedule.mark_completed(
            "tech", "CPR:MONTHLY-001", "2026-07-15"
        )
        second_success, second_message = maintenance_schedule.mark_completed(
            "tech", "CPR:MONTHLY-001", "2026-07-15"
        )

        self.assertTrue(first_success)
        self.assertTrue(second_success)
        self.assertIn("already", second_message)
        result = maintenance_schedule.get_schedule(today=date(2026, 7, 15))
        task = next(item for item in result["tasks"] if item["key"] == "CPR:MONTHLY-001")
        self.assertTrue(task["completed_today"])
        self.assertEqual(task["action_state"], "completed_today")
        self.assertEqual(len(task["completion_history"]), 1)


if __name__ == "__main__":
    unittest.main()
