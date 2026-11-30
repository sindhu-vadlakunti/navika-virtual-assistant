import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import parts_catalog


class PartsCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.catalog_file = Path(self.temp_dir.name) / "parts.json"
        self.catalog_file.write_text(json.dumps({
            "machines": [{
                "machine": "PCR",
                "parts": [
                    {
                        "part": "SCG",
                        "aliases": [],
                        "steps": [{"name": "open", "aliases": []}],
                    },
                    {
                        "part": "ECBU",
                        "aliases": ["Equipment Control and BITE Unit"],
                        "steps": [
                            {"name": "remove", "aliases": []},
                            {"name": "reinsert", "aliases": []},
                        ],
                    },
                    {
                        "part": "LOSU",
                        "aliases": ["Local Oscillator Unit"],
                        "steps": [
                            {"name": "remove", "aliases": []},
                            {"name": "reinsert", "aliases": []},
                        ],
                    },
                    {
                        "part": "FSU",
                        "aliases": ["Frequency Synthesizer Unit"],
                        "steps": [
                            {"name": "remove", "aliases": []},
                            {"name": "reinsert", "aliases": []},
                        ],
                    },
                    {
                        "part": "GCBU",
                        "aliases": [],
                        "steps": [{"name": "remove", "aliases": []}],
                    },
                ],
            }, {
                "machine": "TCU",
                "parts": [{
                    "part": "Interlock Key",
                    "aliases": ["Turning Interlock Key"],
                    "steps": [{"name": "remove", "aliases": []}],
                }],
            }]
        }), encoding="utf-8")
        patcher = patch.object(parts_catalog, "CATALOG_FILE", self.catalog_file)
        patcher.start()
        self.addCleanup(patcher.stop)
        parts_catalog._read_catalog.cache_clear()
        self.addCleanup(parts_catalog._read_catalog.cache_clear)

    def test_maps_machine_part_and_allowed_action(self):
        fault = {"fault_id": "pcr_001", "fault_name": "SCG access"}
        result = parts_catalog.structure_guide_steps(fault, [
            {"instruction": "Open the SCG."}
        ])[0]
        self.assertEqual(result, {
            "machine": "PCR",
            "part": "SCG",
            "action": "open",
            "catalog_match": "full",
            "parts": [{"part": "SCG", "action": "open", "catalog_match": "full"}],
        })

    def test_uses_first_explicit_part_for_multi_part_instruction(self):
        # The single-valued `part`/`action` fields stay pinned to the most
        # specific/authoritative part for backward compatibility...
        fault = {"fault_id": "pcr_001", "fault_name": "FSU failure"}
        result = parts_catalog.structure_guide_steps(fault, [{
            "instruction": "Remove and re-insert ECBU and Frequency Synthesizer Unit."
        }])[0]
        self.assertEqual(result["part"], "ECBU")
        self.assertEqual(result["action"], "remove")

        # ...but `parts` carries every part this step actually named, each
        # with its own resolved action, in the order they appear in the text.
        self.assertEqual(result["parts"], [
            {"part": "ECBU", "action": "remove", "catalog_match": "full"},
            {"part": "FSU", "action": "remove", "catalog_match": "full"},
        ])

    def test_multi_part_step_highlights_every_named_part(self):
        fault = {"fault_id": "pcr_001", "fault_name": "ECBU failure"}
        result = parts_catalog.structure_guide_steps(fault, [{
            "instruction": (
                "STEP 2. Next, remove the ECBU (Equipment Control and BITE "
                "Unit), LOSU (Local Oscillator Unit), and Frequency "
                "Synthesizer Unit. Clean each unit with a lint-free cloth, "
                "then re-insert it."
            )
        }])[0]
        self.assertEqual(
            [entry["part"] for entry in result["parts"]],
            ["ECBU", "LOSU", "FSU"],
        )
        self.assertTrue(all(entry["action"] == "remove" for entry in result["parts"]))

    def test_never_invents_an_action_missing_from_selected_part(self):
        fault = {"fault_id": "pcr_001", "fault_name": "SCG access"}
        result = parts_catalog.structure_guide_steps(fault, [
            {"instruction": "Inspect the SCG."}
        ])[0]
        self.assertEqual(result["part"], "SCG")
        self.assertEqual(result["action"], "")
        self.assertEqual(result["catalog_match"], "machine_part")

    def test_legacy_fault_id_infers_machine_from_catalog_parts(self):
        fault = {"fault_id": "fault_001", "fault_name": "FSU failure"}
        result = parts_catalog.structure_guide_steps(fault, [
            {"instruction": "Check the SCG cabinet."}
        ])[0]
        self.assertEqual(result["machine"], "PCR")
        self.assertEqual(result["part"], "SCG")

    def test_cross_machine_instruction_uses_that_steps_machine(self):
        fault = {"fault_id": "pcr_001", "fault_name": "SCG access"}
        result = parts_catalog.structure_guide_steps(fault, [{
            "instruction": "Remove the Turning Interlock Key from the TCU."
        }])[0]
        self.assertEqual(result["machine"], "TCU")
        self.assertEqual(result["part"], "Interlock Key")
        self.assertEqual(result["action"], "remove")

    def test_specific_catalog_acronym_beats_generic_part_word(self):
        fault = {"fault_id": "pcr_001", "fault_name": "GCBU failure"}
        result = parts_catalog.structure_guide_steps(fault, [{
            "instruction": "Set the ON switch of the GCBU."
        }])[0]
        self.assertEqual(result["machine"], "PCR")
        self.assertEqual(result["part"], "GCBU")
        self.assertEqual(result["action"], "")


if __name__ == "__main__":
    unittest.main()
