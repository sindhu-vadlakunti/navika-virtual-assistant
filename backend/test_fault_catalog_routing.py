import collections
import unittest

from fault_router import FaultRouter, _generated_name_aliases, _normalize, _query_mode


class FaultCatalogRoutingTests(unittest.TestCase):
    """Catalogue-wide invariants, not tests for individual question strings."""

    @classmethod
    def setUpClass(cls):
        cls.router = FaultRouter(embedding_model=None)

    def test_every_fault_name_has_clear_corrective_and_information_routes(self):
        grouped = collections.defaultdict(list)
        for fault in self.router.faults:
            grouped[_normalize(fault["fault_name"])].append(fault)

        for faults in grouped.values():
            name = faults[0]["fault_name"]
            with self.subTest(name=name, mode="information"):
                self.assertIsNone(self.router.match(f"What is {name}?"))

            with self.subTest(name=name, mode="corrective"):
                result = self.router.match(f"How do I fix {name}?")
                expected_answers = {
                    fault["fixed_answer"].strip() for fault in faults
                }
                if len(expected_answers) > 1:
                    self.assertTrue(result.get("clarification_required"), name)
                else:
                    self.assertIn(result["fixed_answer"].strip(), expected_answers)

    def test_every_generated_acronym_task_alias_routes_without_templates(self):
        grouped = collections.defaultdict(list)
        for fault in self.router.faults:
            for alias in _generated_name_aliases(fault):
                grouped[_normalize(alias)].append(fault)

        for alias, faults in grouped.items():
            with self.subTest(alias=alias, mode="information"):
                self.assertIsNone(self.router.match(f"What is {alias}?"))

            with self.subTest(alias=alias, mode="natural corrective"):
                result = self.router.match(f"Please help me perform {alias}")
                expected_answers = {
                    fault["fixed_answer"].strip() for fault in faults
                }
                if len(expected_answers) > 1:
                    self.assertTrue(result.get("clarification_required"), alias)
                else:
                    self.assertIn(result["fixed_answer"].strip(), expected_answers)

    def test_maintenance_task_nouns_are_globally_corrective(self):
        for noun in (
            "replacement", "inspection", "cleaning", "installation",
            "testing", "calibration", "diagnostic", "servicing",
        ):
            with self.subTest(noun=noun):
                self.assertEqual(_query_mode(f"TXPS {noun}"), "corrective")
                self.assertEqual(
                    _query_mode(f"What is TXPS {noun}?"), "informational"
                )


if __name__ == "__main__":
    unittest.main()
