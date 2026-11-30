"""Intent classification and "show only relevant sections" rules for Assistant answers.

No live data: every library is a small fixture."""
import unittest
from unittest.mock import patch

import assistant_intents
import assistant_resources
import picture_index


def classify(question):
    return assistant_intents.classify(question)


class IntentTests(unittest.TestCase):
    def test_classification_table(self):
        table = [
            ("Show me the circuit diagram", {"diagram"}, "diagram"),
            ("How do I switch off the system?", {"procedure"}, "procedure"),
            ("What tools do I need to replace the OBS?", {"tool", "procedure"}, "tool"),
            ("Do we have a spare for the 24V power supply?", {"spare"}, "spare"),
            ("What is the safety precaution before cleaning the unit?", {"safety", "procedure"}, "safety"),
            ("What is the TCU?", {"reference"}, "reference"),
            ("Is there a video on OBS replacement?", {"video", "procedure"}, "video"),
            ("FSU ka block diagram dikhao", {"diagram"}, "diagram"),
            ("PAU ki tasveer dikhao", {"diagram"}, "diagram"),
            ("Is it safe to open the PCR cabinet?", {"safety"}, "safety"),
        ]
        for question, intents, primary in table:
            with self.subTest(question=question):
                self.assertEqual(classify(question), (intents, primary))

    def test_first_asked_resource_is_primary(self):
        self.assertEqual(classify("Show me the wiring diagram and the spares for the PAU")[1], "diagram")
        self.assertEqual(classify("Which spares and which diagram for the PAU?")[1], "spare")

    def test_subject_words_leave_out_request_words(self):
        self.assertEqual(assistant_intents.subject_terms("Show me the circuit diagram"), [])
        self.assertEqual(assistant_intents.subject_terms("Do we have a spare for the 24V power supply?"), ["24v", "power", "supply"])
        self.assertEqual(assistant_intents.subject_terms("What tools do I need to replace the OBS?"), ["obs"])
        self.assertEqual(assistant_intents.diagram_types("Show me the circuit diagram"), ["circuit"])

    def test_follow_up_is_scoped_by_the_previous_fault(self):
        fault = {"fault_name": "FSU Global Failure", "subsystem": "PCR"}
        self.assertEqual(assistant_intents.context_subjects([{"question": "FSU global failure"}], fault), ["fsu", "pcr"])
        self.assertEqual(assistant_intents.context_subjects([{"question": "How do I replace the PAU fan?"}]), ["pau", "fan"])
        self.assertEqual(assistant_intents.context_subjects([]), [])


class SectionRuleTests(unittest.TestCase):
    def plan(self, question, **flags):
        intents, primary = classify(question)
        return assistant_resources.section_plan(intents, primary, **flags)

    def test_each_request_gets_only_its_sections(self):
        self.assertEqual(self.plan("Show me the circuit diagram"), ["pictures"])
        self.assertEqual(self.plan("Do we have a spare for the 24V power supply?"), ["spares"])
        self.assertEqual(self.plan("What is the safety precaution before cleaning the unit?", hazard=True), ["safety"])
        self.assertEqual(self.plan("What tools do I need to replace the OBS?", hazard=True), ["tools", "videos"])
        self.assertEqual(self.plan("What is the TCU?", hazard=True), [])

    def test_procedure_shows_safety_only_for_hazards_and_spares_only_when_named(self):
        self.assertEqual(self.plan("How do I switch off the system?", hazard=True), ["safety", "videos"])
        self.assertEqual(self.plan("How do I inspect the cooling fans?"), ["videos"])
        self.assertEqual(self.plan("How do I replace the OBS?", hazard=True, names_part=True), ["safety", "videos", "spares"])
        self.assertEqual(assistant_resources.section_plan({"fault"}, "reference", hazard=False), ["videos"])

    def test_hazard_topics(self):
        self.assertEqual(assistant_resources.hazards("Switch off CB1 in the PDP"), {"electrical"})
        self.assertIn("cleaning", assistant_resources.hazards("Clean the rack with a lint-free cloth"))
        self.assertEqual(assistant_resources.hazards("What is the TCU?"), set())

    def _resources(self, question, found, result=None):
        intents, primary = classify(question)
        jobs_seen = {}

        def run(jobs):
            jobs_seen.update(jobs)
            return {name: found[name] for name in jobs if name in found}

        with patch.object(assistant_resources, "_run", side_effect=run):
            resources = assistant_resources.related_resources(
                question, intents, primary, None, None, result or {"response": "An answer."}, context=[])
        return resources, set(jobs_seen)

    def test_empty_lookups_produce_no_sections(self):
        resources, looked_up = self._resources("How do I switch off the system?", {"videos": [], "safety": []})
        self.assertEqual(looked_up, {"safety", "videos"})
        self.assertEqual(resources["order"], [])
        self.assertEqual(resources["sections"], {})

    def test_sections_are_capped_ordered_and_link_to_the_library(self):
        videos = [{"id": str(n), "name": f"Video {n}"} for n in range(6)]
        safety = [{"id": f"S{n}", "requirement": "Switch off", "warning": "High voltage"} for n in range(5)]
        resources, _ = self._resources("How do I switch off the system?", {"videos": videos, "safety": safety})
        self.assertEqual(resources["order"], ["safety", "videos"])
        self.assertEqual(len(resources["sections"]["videos"]["items"]), 3)
        self.assertEqual(resources["sections"]["videos"]["total"], 6)
        self.assertEqual(len(resources["sections"]["safety"]["items"]), 3)
        self.assertEqual(resources["sections"]["videos"]["view_all"]["screen"], "visual-library")

    def test_unrequested_sections_are_never_looked_up(self):
        _, looked_up = self._resources("Do we have a spare for the 24V power supply?", {})
        self.assertEqual(looked_up, {"spares"})
        _, looked_up = self._resources("What is the TCU?", {})
        self.assertEqual(looked_up, set())

    def test_clarification_gets_no_resources(self):
        resources, looked_up = self._resources("How do I replace the OBS?", {"videos": [{"id": "1"}]},
                                               result={"response": "Which unit?", "clarification_required": True})
        self.assertEqual((resources["order"], looked_up), ([], set()))

    def test_safety_selection_follows_the_hazard(self):
        data = {"critical_warnings": [
            {"warning_id": "E1", "category": "Electrical Hazard", "severity": "CRITICAL", "warning": "High voltage", "requirement": "Switch off power"},
            {"warning_id": "C1", "category": "Cleaning", "severity": "MEDIUM", "warning": "Water damages equipment", "requirement": "Never use a wet cloth"},
            {"warning_id": "R1", "category": "RF Radiation", "severity": "HIGH", "warning": "Radiation", "requirement": "Stop transmission"},
        ]}
        with patch("reference_gallery.get_safety_precautions", return_value=data):
            cleaning = assistant_resources._safety("What is the safety precaution before cleaning the unit?", asked=True)
            switching = assistant_resources._safety("How do I switch off the system?", asked=False)
            nothing = assistant_resources._safety("What is the TCU?", asked=False)
        self.assertEqual([row["id"] for row in cleaning], ["C1"])
        self.assertEqual([row["id"] for row in switching], ["E1"])
        self.assertEqual(nothing, [])

    def test_safety_ranks_the_question_above_severity(self):
        data = {"critical_warnings": [
            {"warning_id": "E1", "category": "Electrical Hazard", "severity": "CRITICAL", "warning": "High voltage", "requirement": "Switch off power"},
            {"warning_id": "C1", "category": "Cleaning", "severity": "MEDIUM", "warning": "Wet cloth or water can damage equipment",
             "requirement": "Never use wet cloth or water for cleaning electrical components"},
        ]}
        question = "What is the safety precaution before cleaning the unit?"
        with patch("reference_gallery.get_safety_precautions", return_value=data):
            rows = assistant_resources._safety(question + "\nSwitch off the unit before cleaning.", True, question=question)
        self.assertEqual([row["id"] for row in rows], ["C1", "E1"])

    def test_spares_match_every_subject_word(self):
        catalogue = [{"id": "1", "name": "24V Power Supply Assembly", "quantity": "6"},
                     {"id": "2", "name": "-65V Power Supply Assembly", "quantity": "6"},
                     {"id": "3", "name": "24\" Rugged Monitor", "quantity": "1"}]
        with patch.object(assistant_resources, "_catalogue", return_value=catalogue), \
                patch("spares_stock._load", return_value={"stock": {"1": 2}}):
            rows = assistant_resources._spares_for_subject(["24v", "power", "supply"], None)
        self.assertEqual([(row["name"], row["on_hand"], row["status"]) for row in rows], [("24V Power Supply Assembly", 2, "low")])


class PictureSearchTests(unittest.TestCase):
    ITEMS = [
        {"category": "3D_ASR_TM_PI_V1_images", "name": "Control Circuit of PAU-I", "url": "/static/Processed_Dataset/a.png"},
        {"category": "3D_ASR_TM_PI_V1_images", "name": "Functional Block Diagram of PAU-I", "url": "/static/Processed_Dataset/b.png"},
        {"category": "3D-ASR_Installation_Manual_images", "name": "Frequency Synthesizer Unit FSU Replacement", "url": "/static/Processed_Dataset/c.png"},
        {"category": "3D_ASR_TM_PI_V1_images", "name": "Block Diagram of Engineering Console", "url": "/static/Processed_Dataset/d.png"},
        {"category": "Manual_X_images", "name": "10-1", "url": "/static/Processed_Dataset/e.png"},
        {"category": "Manual_X_images", "name": "11", "url": "/static/Processed_Dataset/f.png"},
        {"category": "Manual_Y_images", "name": "3", "url": "/static/Processed_Dataset/g.png"},
    ]

    def setUp(self):
        picture_index._index.update(key=None, docs=[], aliases={})
        picture_index._pages.update(source=None, by_manual={}, coverage={})
        documents = ["Figure 10 shows the RFOU wiring schematic.", "Page 11 text.", "Unrelated page 40."]
        metadatas = [{"_raw_source_file": "Manual_X.pdf", "page": 10}, {"_raw_source_file": "Manual_X.pdf", "page": 11},
                     {"_raw_source_file": "Manual_Y.pdf", "page": 40}]
        self.chunks = lambda: (documents, metadatas)

    def search(self, subjects, types, context=()):
        return picture_index.search(subjects, list(context), types, self.ITEMS, chunk_source=self.chunks,
                                    subsystems=[{"code": "EC", "full_name": "Engineering Console"}])

    def test_circuit_diagram_of_a_named_unit(self):
        found = self.search(["pau-i"], ["circuit"])
        self.assertEqual(found["kind"], "exact")
        self.assertEqual(found["items"][0]["name"], "Control Circuit of PAU-I")

    def test_abbreviation_finds_spelled_out_name(self):
        found = self.search(["ec"], [])
        self.assertEqual(found["items"][0]["name"], "Block Diagram of Engineering Console")

    def test_follow_up_without_subject_uses_context_and_says_when_only_nearest_exist(self):
        found = self.search([], ["circuit"], context=["fsu"])
        self.assertEqual(found["kind"], "subject_only")
        self.assertEqual([item["name"] for item in found["items"]], ["Frequency Synthesizer Unit FSU Replacement"])

    def test_no_subject_and_no_context_offers_diagrams_of_that_kind(self):
        found = self.search([], ["circuit"])
        self.assertEqual(found["kind"], "type_only")
        self.assertEqual(found["items"][0]["name"], "Control Circuit of PAU-I")

    def test_unknown_subject_returns_nothing_rather_than_unrelated_pictures(self):
        found = self.search(["gps"], ["circuit"])
        self.assertEqual((found["kind"], found["items"]), ("none", []))

    def test_number_named_pictures_get_page_text_only_from_an_aligned_manual(self):
        found = self.search(["rfou"], ["wiring"])
        self.assertEqual([item["name"] for item in found["items"]], ["10-1"])
        self.assertEqual(found["items"][0]["page"], 10)
        coverage = picture_index.coverage()
        self.assertEqual(coverage["Manual_X_images"]["with_page_text"], 2)
        self.assertFalse(coverage["Manual_Y_images"]["aligned"])  # page 3 has no chunk text: skipped

    def test_thumbnails_use_the_existing_endpoints(self):
        found = self.search(["pau-i"], ["circuit"])
        self.assertTrue(found["items"][0]["thumbnail_url"].startswith("/library/images/thumbnail?url="))


class DirectAnswerTests(unittest.TestCase):
    def test_picture_lead_in_is_honest_about_nearest_matches(self):
        found = {"items": [{"name": "Frequency Synthesizer Unit FSU Replacement"}], "total": 1, "kind": "subject_only", "subjects": ["fsu"]}
        with patch.object(assistant_resources, "_pictures", return_value=found), \
                patch.object(assistant_resources, "_context", return_value=["fsu", "pcr"]):
            result = assistant_resources.direct_answer("Show me the circuit diagram", {"diagram"}, "diagram", "saved:x", None)
        self.assertEqual(result["response"],
                         "No circuit diagram of the FSU was found in the picture library. These are the nearest pictures of the FSU.")

    def test_picture_lead_in_counts_exact_matches(self):
        found = {"items": [{"name": "a"}, {"name": "b"}], "total": 2, "kind": "exact", "subjects": ["pau-i"]}
        with patch.object(assistant_resources, "_pictures", return_value=found), \
                patch.object(assistant_resources, "_context", return_value=[]):
            result = assistant_resources.direct_answer("Show me the PAU-I circuit diagram", {"diagram"}, "diagram", None, None)
        self.assertEqual(result["response"], "2 circuit diagrams found for the PAU-I in the picture library.")

    def test_spare_lead_in_states_stock(self):
        rows = [{"id": "104100002555", "name": "24V Power Supply Assembly", "required": "6", "on_hand": 0, "status": "out"}]
        with patch.object(assistant_resources, "_spares_for_subject", return_value=rows), \
                patch.object(assistant_resources, "_context", return_value=[]):
            result = assistant_resources.direct_answer("Do we have a spare for the 24V power supply?", {"spare"}, "spare", None, None)
        self.assertEqual(result["response"],
                         "The catalogue lists it, but none are in stock — 24V Power Supply Assembly (104100002555): 0 in stock, 6 required.")

    def test_procedures_and_mixed_requests_use_the_normal_answer(self):
        for question in ("How do I replace the OBS?", "What tools do I need to replace the OBS?",
                         "Show me the diagram and the spares for the PAU"):
            intents, primary = classify(question)
            self.assertIsNone(assistant_resources.direct_answer(question, intents, primary, None, None), question)


if __name__ == "__main__":
    unittest.main()
