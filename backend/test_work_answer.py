import unittest

import work_answer


class WorkAnswerTests(unittest.TestCase):
    def test_grounded_procedure_becomes_a_stepwise_work_card(self):
        plan = work_answer.build_work_answer({
            "response": (
                "1. Isolate the cabinet supply.\n"
                "2. Inspect the receiver connector.\n"
                "3. Verify the BITE indication after restoring power.\n"
                "Contact the OEM if the indication remains failed.\n"
                "Tools required: Lint-free cloth, digital multimeter"
            ),
            "question_text": "How do I inspect the receiver connector?",
            "evidence_sources": [{"name": "Receiver Manual", "subsystem": "PCR", "section": "Maintenance"}],
        })

        self.assertEqual(plan["answer_type"], "procedure")
        self.assertEqual([step["number"] for step in plan["steps"]], [1, 2, 3])
        self.assertTrue(plan["work_record"]["eligible"])
        self.assertFalse(plan["work_record"]["auto_created"])
        self.assertTrue(plan["visual_guide"]["eligible"])
        self.assertEqual(plan["visual_guide"]["mode"], "assistant_instruction")
        self.assertIn("digital multimeter", plan["tools"])
        # The verify step is shown once, as a step; it is not repeated as a check.
        self.assertEqual(plan["verification_checks"], [])
        self.assertEqual(plan["steps"][2]["expected_result"], "Record the observed result before continuing.")
        self.assertIn("OEM", plan["escalation_rule"])

    def test_sub_lists_are_numbered_in_reading_order(self):
        plan = work_answer.build_work_answer({
            "response": (
                "Switch off PAU:\n1. Power OFF PAU I.\n2. Power OFF PAU II.\n"
                "Switch off the dryer:\n1. Switch off the drier.\n2. Disconnect the dryer.\n"
                "Close valves:\n1. Close all the ball valves."
            ),
            "question_text": "How do I switch off the system?",
        })

        self.assertEqual([step["number"] for step in plan["steps"]], [1, 2, 3, 4, 5])
        self.assertEqual([step["instruction"] for step in plan["steps"]], [
            "Power OFF PAU I.", "Power OFF PAU II.", "Switch off the drier.",
            "Disconnect the dryer.", "Close all the ball valves.",
        ])
        self.assertTrue(all(step["expected_result"] == "" for step in plan["steps"]))

    def test_closing_blocks_never_repeat_a_step(self):
        last = "Finally, check whether the critical BITE failure is still present. If it persists, contact the OEM."
        plan = work_answer.build_work_answer({
            "response": f"FSU Global Failure\n1. Inspect the SCG / PCR cabinet.\n2. {last}",
            "is_fixed_fault": True,
            "fault_name": "FSU Global Failure",
        })

        self.assertEqual(plan["verification_checks"], [])
        self.assertEqual(plan["escalation_rule"], "")

    def test_a_description_that_mentions_safety_is_not_a_safety_check(self):
        plan = work_answer.build_work_answer({
            "response": "TCU - Turning Control Unit: manages antenna rotation. Key safety feature: an emergency stop.",
            "question_text": "What is the TCU?",
        })
        self.assertEqual(plan["safety_notices"], [])
        self.assertIn("Key safety feature", plan["summary"])

        plan = work_answer.build_work_answer({"response": "The PCR rack.\nWarning: high voltage inside the cabinet."})
        self.assertEqual(plan["safety_notices"], ["Warning: high voltage inside the cabinet."])

    def test_record_work_starts_as_defect_or_maintenance_from_the_question(self):
        steps = "1. Isolate the supply.\n2. Do the work."
        cases = [
            ({"is_fixed_fault": True, "fault_name": "FSU Global Failure"}, "defect"),
            ({"question_text": "The TCU alarm is on and the antenna is not working"}, "defect"),
            ({"question_text": "PAU kharab ho gaya, kya karein?"}, "defect"),
            ({"question_text": "How do I switch off the system?"}, "maintenance"),
            ({"question_text": "How do I clean the EDR rack?"}, "maintenance"),
            ({"question_text": "I need to complete the monthly maintenance task \"Outer Cleaning\" for the EDR."}, "maintenance"),
        ]
        for extra, expected in cases:
            with self.subTest(extra=extra):
                plan = work_answer.build_work_answer({"response": steps, **extra})
                self.assertEqual(plan["work_record"]["record_type"], expected)

    def test_distinct_closing_checks_are_kept_once(self):
        plan = work_answer.build_work_answer({
            "response": (
                "1. Reseat the card.\n"
                "Confirm the status LED is green.\n"
                "Confirm the status LED is green.\n"
                "Contact the supervisor if the LED stays red."
            ),
        })

        self.assertEqual(plan["verification_checks"], ["Confirm the status LED is green."])
        self.assertEqual(plan["escalation_rule"], "Contact the supervisor if the LED stays red.")

    def test_pipe_delimited_tools_become_separate_chips(self):
        plan = work_answer.build_work_answer({
            "response": (
                "1. Install a ladder and get access to the Spine platform.\n"
                "TOOLS REQUIRED: Ladder | Standard Tool Set (FACOM CM.EL33)"
            ),
        })

        self.assertEqual(plan["tools"], ["Ladder", "Standard Tool Set (FACOM CM.EL33)"])

    def test_fixed_fault_keeps_auto_record_and_approved_quest_mapping(self):
        plan = work_answer.build_work_answer({
            "response": "FSU Global Failure\n1. Inspect the cabinet.",
            "is_fixed_fault": True,
            "fault_id": "pcr_fsu_global_failure",
            "fault_name": "FSU Global Failure",
            "logbook_ser": "143",
            "visual_guide_available": True,
        })

        self.assertEqual(plan["answer_type"], "troubleshooting")
        self.assertTrue(plan["work_record"]["auto_created"])
        self.assertEqual(plan["work_record"]["logbook_ser"], "143")
        self.assertTrue(plan["visual_guide"]["eligible"])
        self.assertEqual(plan["visual_guide"]["mode"], "approved_fixed_fault")

    def test_reference_answer_does_not_offer_procedure_actions(self):
        plan = work_answer.build_work_answer({
            "response": "The PCR coordinates processing and control functions.",
            "question_text": "What is the PCR?",
        })

        self.assertEqual(plan["answer_type"], "reference")
        self.assertFalse(plan["steps"])
        self.assertFalse(plan["work_record"]["eligible"])
        self.assertFalse(plan["visual_guide"]["eligible"])

    def test_markdown_tokens_are_removed_from_technician_facing_fields(self):
        plan = work_answer.build_work_answer({
            "response": (
                "**Procedure for Outer Cleaning of EDR:** Verify the rack is clean.\n"
                "**Safety Checks:** Ensure **general safety precautions** are followed.\n"
                "1. **Clean** the rack with a lint-free cloth.\n"
                "* **Completion Verification:** Confirm the rack is clean."
            ),
        })

        rendered_fields = [
            plan["summary"],
            *plan["safety_notices"],
            *(step["instruction"] for step in plan["steps"]),
            *plan["verification_checks"],
        ]
        self.assertTrue(rendered_fields)
        self.assertTrue(all("**" not in value and "*" not in value for value in rendered_fields))


if __name__ == "__main__":
    unittest.main()
