import unittest

from fault_router import FaultRouter


class FaultRouterTests(unittest.TestCase):
    def test_fsu_plural_issue_phrase_resolves_the_approved_guide(self):
        router = FaultRouter()
        match = router.match("We are facing some issues in FSU in PCR. How to fix it?")

        self.assertIsNotNone(match)
        self.assertEqual(match["fault_id"], "fault_001")
        self.assertEqual(match["fault_name"], "FSU Global Failure")


if __name__ == "__main__":
    unittest.main()
