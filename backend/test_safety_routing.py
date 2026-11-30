import unittest
from unittest.mock import Mock, patch

from fault_router import FaultRouter
from query_correction import correct_typos, unsupported_explicit_terms


class SafetyRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.router = FaultRouter(embedding_model=None)

    def test_ambiguous_fault_name_requests_subsystem(self):
        result = self.router.match("Cleaning of Air Filters")
        self.assertTrue(result["clarification_required"])
        self.assertEqual(result["clarification_options"], ["EC", "UPS"])

    def test_explicit_subsystem_selects_correct_variant(self):
        result = self.router.match("how to fix UPS air filters")
        self.assertEqual(result["fault_id"], "ups_003")
        self.assertIn("UPS", result["fixed_answer"])

    def test_clarification_choice_selects_ec_variant(self):
        result = self.router.match("Cleaning of Air Filters for EC")
        self.assertFalse(result.get("clarification_required", False))
        self.assertEqual(result["fault_id"], "ec_003")

    def test_clarification_choice_selects_ups_variant(self):
        result = self.router.match("Cleaning of Air Filters for UPS")
        self.assertFalse(result.get("clarification_required", False))
        self.assertEqual(result["fault_id"], "ups_003")

    def test_wrong_subsystem_keyword_candidate_is_rejected(self):
        result = self.router.match("Explain the procedure for cleaning the CPR air filters")
        self.assertIsNone(result)

    def test_information_question_about_exact_fault_goes_to_rag(self):
        self.assertIsNone(self.router.match("What is FSU Global Failure?"))
        self.assertIsNone(self.router.match("Explain FSU Global Failure"))

    def test_corrective_question_about_exact_fault_uses_fixed_procedure(self):
        result = self.router.match("How do I fix FSU Global Failure?")
        self.assertEqual(result["fault_id"], "fault_001")

    def test_bare_exact_fault_name_remains_a_direct_selection(self):
        result = self.router.match("FSU Global Failure")
        self.assertEqual(result["fault_id"], "fault_001")

    def test_abbreviated_replacement_name_selects_fixed_fault(self):
        result = self.router.match("TXPS replacement")
        self.assertEqual(result["fault_id"], "aag_002")

    def test_information_request_for_abbreviated_task_still_goes_to_rag(self):
        self.assertIsNone(self.router.match("What is TXPS replacement?"))

    def test_semantic_candidate_cannot_override_named_subsystem(self):
        ec_fault = next(fault for fault in self.router.faults if fault["fault_id"] == "ec_003")
        with patch("fault_router._entry_matches", return_value=False), patch.object(
            self.router, "_semantic_candidates", return_value=[(ec_fault, 0.91)]
        ), patch("fault_router._llm_select_fault", return_value=ec_fault):
            result = self.router.match("service the CPR ventilation element")
        self.assertIsNone(result)

    def test_natural_corrective_wording_can_use_semantic_shortlist(self):
        fsu_fault = next(
            fault for fault in self.router.faults if fault["fault_id"] == "fault_001"
        )
        with patch("fault_router._entry_matches", return_value=False), patch.object(
            self.router, "_semantic_candidates", return_value=[(fsu_fault, 0.83)]
        ), patch("fault_router._llm_select_fault", return_value=fsu_fault):
            result = self.router.match("The frequency synthesizer keeps going down; help me restore it")
        self.assertEqual(result["fault_id"], "fault_001")

    def test_decisive_semantic_match_is_not_overridden_by_llm(self):
        fsu_fault = next(
            fault for fault in self.router.faults if fault["fault_id"] == "fault_001"
        )
        other_fault = next(
            fault for fault in self.router.faults if fault["fault_id"] == "adpg_007"
        )
        with patch("fault_router._entry_matches", return_value=False), patch.object(
            self.router,
            "_semantic_candidates",
            return_value=[(fsu_fault, 0.84), (other_fault, 0.75)],
        ), patch("fault_router._llm_select_fault") as selector:
            result = self.router.match("The frequency synthesizer keeps going down")
        self.assertEqual(result["fault_id"], "fault_001")
        selector.assert_not_called()

    def test_decisive_semantic_match_can_override_broad_keyword(self):
        dryer_fault = next(
            fault for fault in self.router.faults if fault["fault_id"] == "adpg_006"
        )
        broad_keyword_fault = next(
            fault for fault in self.router.faults if fault["fault_id"] == "adpg_007"
        )
        self.router._semantic_vectors = object()
        self.addCleanup(setattr, self.router, "_semantic_vectors", None)
        with patch.object(
            self.router,
            "_semantic_candidates",
            return_value=[(dryer_fault, 0.86), (broad_keyword_fault, 0.74)],
        ):
            result = self.router.match(
                "The dryer has power but no dry air is coming out; help me troubleshoot it"
            )
        self.assertEqual(result["fault_id"], "adpg_006")

    def test_semantic_match_with_cross_subsystem_siblings_clarifies(self):
        ec_fault = next(
            fault for fault in self.router.faults if fault["fault_id"] == "ec_003"
        )
        self.router._semantic_vectors = object()
        self.addCleanup(setattr, self.router, "_semantic_vectors", None)
        with patch("fault_router._entry_matches", return_value=False), patch.object(
            self.router,
            "_semantic_candidates",
            return_value=[(ec_fault, 0.88)],
        ):
            result = self.router.match("The air filters are dirty and need service")
        self.assertTrue(result["clarification_required"])
        self.assertEqual(result["clarification_options"], ["EC", "UPS"])

    def test_query_correction_rejects_gps_to_rpg_substitution(self):
        response = Mock()
        response.raise_for_status.return_value = None
        response.json.return_value = {"response": "how do I fix the antenna RPG module"}
        with patch("query_correction.requests.post", return_value=response):
            corrected = correct_typos("how do I fix the antenna GPS module")
        self.assertEqual(corrected, "how do I fix the antenna GPS module")

    def test_unsupported_named_module_is_detected(self):
        chunks = [{"text": "Replace the RPG assembly and verify its connector."}]
        self.assertEqual(
            unsupported_explicit_terms("How do I fix the antenna GPS module?", chunks),
            ["GPS"],
        )

    def test_supported_named_module_is_allowed(self):
        chunks = [{"text": "Inspect the GPS module and verify its connector."}]
        self.assertEqual(
            unsupported_explicit_terms("How do I fix the antenna GPS module?", chunks),
            [],
        )

    def test_caps_lock_question_words_are_not_technical_terms(self):
        chunks = [{"text": "PCR is the Process and Control Rack."}]
        self.assertEqual(unsupported_explicit_terms("WHAT IS PCR", chunks), [])

    def test_duplicate_subsystem_keyword_is_not_a_valid_rule(self):
        with patch("fault_router._llm_verify_intent", return_value=False):
            result = self.router.match("EDR")
        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
