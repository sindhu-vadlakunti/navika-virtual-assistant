"""Phase 2B: fault-context identity keeps its highlight but never animates."""

import unittest

import visual_guide_service


FAULT_CONTEXT_STEPS = {
    # fault_id: {step_number: fallback part inherited from the fault title}
    "pcr_004": {1: "RXU", 5: "RXU"},
    "pcr_005": {1: "SICU", 6: "SICU"},
    "pcr_026": {1: "RXU", 5: "RXU"},
    "pcr_027": {1: "SICU", 6: "SICU"},
}


class FaultContextAnimationSafetyTests(unittest.TestCase):
    def test_fault_context_parts_keep_highlight_without_animation(self):
        for fault_id, steps in FAULT_CONTEXT_STEPS.items():
            guide = visual_guide_service.get_guide(fault_id)
            for number, part in steps.items():
                with self.subTest(fault_id=fault_id, step=number):
                    step = guide["steps"][number - 1]
                    self.assertEqual(step["part"], part)
                    self.assertEqual(step["action"], "")
                    self.assertEqual(step["catalog_match"], "machine_part")
                    # Legacy keys only; later phases add identity keys per entry.
                    self.assertEqual(
                        [{key: item[key] for key in ("part", "action", "catalog_match")} for item in step["parts"]],
                        [{"part": part, "action": "", "catalog_match": "machine_part"}],
                    )
                    self.assertEqual(step["component_source"], "fault_context")

    def test_known_unsafe_remove_key_step_no_longer_animates(self):
        step = visual_guide_service.get_guide("pcr_004")["steps"][0]
        self.assertIn("Remove Key", step["instruction"])
        self.assertNotEqual(step["catalog_match"], "full")
        self.assertEqual(step["action"], "")

    def test_fsu_named_parts_still_animate(self):
        steps = visual_guide_service.get_guide("fault_001")["steps"]
        self.assertEqual(
            [(s["part"], s["action"], s["catalog_match"]) for s in steps],
            [("SCG", "", "machine_part"), ("ECBU", "remove", "full"), ("ECBU", "reinsert", "full")],
        )
        self.assertEqual(
            [(p["part"], p["action"]) for p in steps[1]["parts"]],
            [("ECBU", "remove"), ("LOSU", "remove"), ("FSU", "remove")],
        )
        self.assertEqual(
            [(p["part"], p["action"]) for p in steps[2]["parts"]],
            [("ECBU", "reinsert"), ("LOSU", "reinsert"), ("FSU", "reinsert")],
        )

    def test_no_approved_guide_animates_a_fault_context_part(self):
        # Steps whose part is named in the step itself may animate; no step
        # may emit an action for a part it does not name.
        import parts_catalog

        for fault in visual_guide_service._load_faults():
            fault_id = str(fault.get("fault_id", "")).strip()
            guide = visual_guide_service.get_guide(fault_id)
            if not guide:
                continue
            for step in guide["steps"]:
                if not step["action"]:
                    continue
                machine = parts_catalog._machine_map().get(parts_catalog._normalize(step["machine"]))
                named = parts_catalog._matching_part(machine, step["instruction"]) if machine else None
                with self.subTest(fault_id=fault_id, step=step["step_number"]):
                    self.assertIsNotNone(named, "action emitted for a part the step does not name")


if __name__ == "__main__":
    unittest.main()
