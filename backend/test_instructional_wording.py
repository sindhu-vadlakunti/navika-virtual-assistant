import unittest

from instructional_wording import make_instructional


class InstructionalWordingTests(unittest.TestCase):
    def test_rewrites_steps_without_changing_technical_content(self):
        source = (
            "Example Fault:\n"
            "Step 1: Check CB3 at 24 V.\n"
            "Step 2: Replace ECBU if the failure persists.\n"
            "TOOLS REQUIRED: Digital Multimeter"
        )
        result = make_instructional(source)
        self.assertIn("STEP 1. First, check CB3 at 24 V.", result)
        self.assertIn(
            "STEP 2. Finally, replace ECBU if the failure persists.", result
        )
        self.assertIn("TOOLS REQUIRED: Digital Multimeter", result)

    def test_single_action_becomes_a_direct_instruction(self):
        result = make_instructional("Fault:\nAction: Contact OEM.")
        self.assertEqual(
            result, "Fault:\nSTEP 1. To address the fault, contact OEM."
        )

    def test_hinglish_kam_label_becomes_a_direct_instruction(self):
        result = make_instructional("Fault:\nKam: OEM se contact karein.", "hi")
        self.assertEqual(
            result,
            "Fault:\nSTEP 1. Fault ko address karne ke liye, OEM se contact karein.",
        )

    def test_begin_by_is_not_given_a_duplicate_first_prefix(self):
        result = make_instructional(
            "Fault:\nSTEP 1. First, begin by inspecting the cabinet.\n"
            "STEP 2. Finally, verify operation."
        )
        self.assertIn("STEP 1. Begin by inspecting the cabinet.", result)
        self.assertNotIn("First, begin by", result)

    def test_rewrite_is_idempotent(self):
        source = "Fault:\nAction 1: Check CB3.\nAction 2: Restore power."
        once = make_instructional(source)
        self.assertEqual(make_instructional(once), once)

    def test_existing_hindi_sequence_is_not_duplicated(self):
        source = (
            "Fault:\n"
            "STEP 1. Sabse pehle, sabse pehle cabinet check karein.\n"
            "STEP 2. Iske baad, iske baad unit replace karein."
        )
        result = make_instructional(source, "hi")
        self.assertIn("STEP 1. Sabse pehle, cabinet check karein.", result)
        self.assertIn("STEP 2. Ant mein, unit replace karein.", result)


if __name__ == "__main__":
    unittest.main()
