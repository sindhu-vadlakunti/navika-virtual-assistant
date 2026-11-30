"""Phases 3/5/6/7: identity contract, generated catalog, Assistant identity, resync."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import parts_catalog
import rag_server
import visual_guide_service
import visual_transport


def _settings(**overrides):
    values = {"visual_guide_identity_fields": True, "visual_guide_assistant_identity": False}
    values.update(overrides)
    return lambda key, default=None: values.get(key, default)


class IdentityHelpersTests(unittest.TestCase):
    def test_component_ids_follow_shared_rule(self):
        self.assertEqual(parts_catalog.derive_component_id("PCR", "FSU"), "PCR.FSU")
        self.assertEqual(parts_catalog.derive_component_id("PCR", "Circuite Breakers"), "PCR.CIRCUITE_BREAKERS")
        self.assertEqual(parts_catalog.derive_component_id("EDR", "EC & VB PWR OUT"), "EDR.EC_VB_PWR_OUT")
        self.assertEqual(parts_catalog.derive_component_id("UPS", "Battery Bank-1"), "UPS.BATTERY_BANK_1")
        self.assertEqual(parts_catalog.derive_component_id("", "FSU"), "")


class AssistantGuideSubsystemContextTests(unittest.TestCase):
    def test_guide_naming_no_subsystem_stays_text_only(self):
        result = parts_catalog.structure_assistant_steps([
            "Wait for five minutes.",
            "Clean the fan and remove the key.",
        ])
        for step in result:
            self.assertEqual((step["machine"], step["catalog_match"], step["subsystem_source"]), ("", "none", ""))

    def test_leading_step_uses_next_subsystem_and_later_steps_carry_forward(self):
        result = parts_catalog.structure_assistant_steps([
            "Put on safety gloves.",            # before any subsystem -> next identified (PCR)
            "Open the RPG in the PCR cabinet.",  # PCR, RPG
            "Wait for two minutes.",            # carries PCR forward
            "Check the TCU interlock.",         # TCU named explicitly
            "Close the cabinet.",               # carries TCU forward
        ])
        self.assertEqual([s["machine"] for s in result], ["PCR", "PCR", "PCR", "TCU", "TCU"])
        self.assertEqual([s["subsystem_source"] for s in result],
                         ["guide_context", "step_text", "guide_context", "step_text", "guide_context"])
        self.assertEqual(result[1]["part"], "RPG")
        for index in (0, 2, 4):
            self.assertEqual((result[index]["part"], result[index]["action"], result[index]["parts"]), ("", "", []))
        for step in result:
            self.assertEqual(step["action"], "")


class FixedFaultIdentityTests(unittest.TestCase):
    def test_fsu_identity_and_provenance(self):
        steps = visual_guide_service.get_guide("fault_001")["steps"]
        self.assertEqual(
            [(s["subsystem_id"], s["component_id"], s["component_source"]) for s in steps],
            [("PCR", "PCR.SCG", "catalog_exact"), ("PCR", "PCR.ECBU", "catalog_exact"),
             ("PCR", "PCR.ECBU", "catalog_exact")],
        )
        # FSU is named only by its alias in the step text.
        self.assertEqual(
            [(p["component_id"], p["component_source"]) for p in steps[1]["parts"]],
            [("PCR.ECBU", "catalog_exact"), ("PCR.LOSU", "catalog_exact"), ("PCR.FSU", "catalog_alias")],
        )

    def test_fault_context_part_is_marked(self):
        step = visual_guide_service.get_guide("pcr_004")["steps"][0]
        self.assertEqual((step["component_id"], step["component_source"]), ("PCR.RXU", "fault_context"))
        self.assertEqual(step["parts"][0]["component_source"], "fault_context")

    def test_machine_only_step_has_no_component(self):
        step = visual_guide_service.get_guide("pcr_002")["steps"][0]
        self.assertEqual(step["catalog_match"], "machine_only")
        self.assertEqual((step["subsystem_id"], step["component_id"], step["component_source"]), ("PCR", "", "none"))

    def test_legacy_structure_is_unchanged_without_identity(self):
        fault = {"fault_id": "fault_001", "subsystem": "PCR", "fault_name": "FSU Global Failure"}
        legacy = parts_catalog.structure_guide_steps(fault, [{"instruction": "Remove the ECBU."}])[0]
        self.assertNotIn("component_id", legacy)
        self.assertNotIn("component_id", legacy["parts"][0])


class PayloadIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        root = Path(self.temp_dir.name)
        for item in (
            patch.object(visual_guide_service, "STATE_FILE", root / "visual_guide_sessions.json"),
            patch.object(visual_transport, "STATE_FILE", root / "visual_transport.json"),
        ):
            item.start()
            self.addCleanup(item.stop)
        self.visual = visual_transport.open_session("quest-1", "2.0.0", "usb-reverse")

    def _first_step(self):
        delivered = visual_transport.get_events("quest-1", self.visual["session_id"], "0")
        return [e for e in delivered["events"] if e["type"] == "visual_guide_step"][-1]

    def _start_fsu(self):
        status, message, session = visual_guide_service.start_session(
            "fault_001", "fsu", "tech", "quest-1", self.visual["session_id"])
        self.assertEqual(status, "ok", message)
        return session

    def test_payload_carries_identity_and_catalog_version(self):
        with patch.object(visual_guide_service.settings_store, "get", _settings()):
            self._start_fsu()
        step = self._first_step()
        self.assertEqual((step["machine"], step["part"], step["catalog_match"]), ("PCR", "SCG", "machine_part"))
        self.assertEqual((step["subsystem_id"], step["component_id"], step["component_source"]),
                         ("PCR", "PCR.SCG", "catalog_exact"))
        self.assertEqual(step["catalog_version"], parts_catalog.catalog_fingerprint())

    def test_identity_toggle_off_restores_legacy_payload(self):
        with patch.object(visual_guide_service.settings_store, "get", _settings(visual_guide_identity_fields=False)):
            self._start_fsu()
        step = self._first_step()
        for key in ("subsystem_id", "component_id", "component_source", "catalog_version"):
            self.assertNotIn(key, step)
        self.assertEqual(step["parts"], [{"part": "SCG", "action": "", "catalog_match": "machine_part"}])

    def test_assistant_identity_flag_off_keeps_text_only(self):
        with patch.object(visual_guide_service.settings_store, "get", _settings()):
            status, _, _ = visual_guide_service.start_ad_hoc_session(
                "t", [{"instruction": "Check the RPG / PCR cabinet."}], "q", "u", "quest-1", self.visual["session_id"])
        self.assertEqual(status, "ok")
        step = self._first_step()
        self.assertEqual((step["machine"], step["part"], step["catalog_match"], step["component_source"]),
                         ("", "", "none", "none"))
        self.assertEqual(step["guide_mode"], "assistant_instruction")

    def test_assistant_identity_is_on_by_default(self):
        with patch.object(visual_guide_service.settings_store, "SETTINGS_FILE", Path(self.temp_dir.name) / "site_settings.json"):
            status, _, _ = visual_guide_service.start_ad_hoc_session(
                "t", [{"instruction": "Check the RPG / PCR cabinet."}], "q", "u", "quest-1", self.visual["session_id"])
        self.assertEqual(status, "ok")
        step = self._first_step()
        self.assertEqual((step["machine"], step["part"], step["catalog_match"]), ("PCR", "RPG", "machine_part"))
        self.assertEqual((step["subsystem_id"], step["component_id"]), ("PCR", "PCR.RPG"))
        self.assertEqual(step["action"], "")

    def test_assistant_identity_flag_on_highlights_only_named_components(self):
        instructions = [
            "Check the RPG / PCR cabinet.",
            "Remove and re-insert the DRC (Digital Receiver Card).",
            "Clean the fan and remove the key.",
            "Remove the ECBU and the Frequency Synthesizer Unit.",
        ]
        with patch.object(visual_guide_service.settings_store, "get", _settings(visual_guide_assistant_identity=True)):
            status, _, _ = visual_guide_service.start_ad_hoc_session(
                "t", [{"instruction": text} for text in instructions], "q", "u", "quest-1", self.visual["session_id"])
        self.assertEqual(status, "ok")
        session = next(iter(visual_guide_service._load_state()["sessions"].values()))
        steps = session["guide"]["steps"]
        self.assertEqual((steps[0]["machine"], steps[0]["part"], steps[0]["catalog_match"]), ("PCR", "RPG", "machine_part"))
        self.assertEqual(steps[0]["subsystem_source"], "step_text")
        # Steps naming no subsystem/component inherit the guide's subsystem as
        # an overview only: no part, no highlight, no action.
        for inherited in (steps[1], steps[2]):
            self.assertEqual(
                (inherited["machine"], inherited["part"], inherited["catalog_match"], inherited["component_id"],
                 inherited["component_source"], inherited["subsystem_source"]),
                ("PCR", "", "machine_only", "", "none", "guide_context"),
            )
            self.assertEqual(inherited["parts"], [])
        self.assertEqual([p["part"] for p in steps[3]["parts"]], ["ECBU", "FSU"])
        for step in steps:
            self.assertEqual(step["action"], "")
            self.assertNotEqual(step["catalog_match"], "full")
            for part in step["parts"]:
                self.assertEqual(part["action"], "")
        self.assertEqual(self._first_step()["guide_mode"], "assistant_instruction")

    def test_resync_resends_current_step_without_advancing(self):
        with patch.object(visual_guide_service.settings_store, "get", _settings()):
            self._start_fsu()
            visual_transport.get_events("quest-1", self.visual["session_id"], "0")
            response = rag_server.visual_guide_resync(
                rag_server.VisualGuideResyncRequest(device_id="quest-1", visual_session_id=self.visual["session_id"]))
        self.assertTrue(response["success"])
        self.assertEqual(len(response["resent_visual_guides"]), 1)
        step = self._first_step()
        self.assertTrue(step["recovered"])
        self.assertEqual(step["step_number"], 1)

    def test_resync_rejects_inactive_session(self):
        with self.assertRaises(rag_server.HTTPException) as raised:
            rag_server.visual_guide_resync(
                rag_server.VisualGuideResyncRequest(device_id="quest-1", visual_session_id="session-unknown"))
        self.assertEqual(raised.exception.status_code, 409)


class GeneratedCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        catalog = {
            "schema_version": 2,
            "catalog_version": "abc123def4567890",
            "subsystems": [{
                "id": "PCR", "legacy_name": "PCR", "display_name": "PCR",
                "components": [
                    {"id": "PCR.FSU", "id_status": "legacy_derived", "legacy_name": "FSU", "display_name": "FSU",
                     "aliases": ["Frequency Synthesizer Unit"], "visual": "exact",
                     "steps": [{"name": "remove", "aliases": []}]},
                    {"id": "PCR.J10", "id_status": "collision", "legacy_name": "j10", "display_name": "j10",
                     "aliases": [], "visual": "exact", "steps": []},
                    {"id": "PCR.TEST_LOGICAL_COMPONENT", "display_name": "Test Logical Component",
                     "aliases": ["TLC"], "visual": "proxy"},
                ],
            }],
        }
        path = Path(self.temp_dir.name) / "navika_component_catalog.json"
        path.write_text(json.dumps(catalog), encoding="utf-8")
        patcher = patch.object(parts_catalog, "CATALOG_FILE", path)
        patcher.start()
        self.addCleanup(patcher.stop)
        parts_catalog._read_catalog.cache_clear()
        self.addCleanup(parts_catalog._read_catalog.cache_clear)

    def test_v2_catalog_converts_and_keeps_ids(self):
        machines = parts_catalog.load_catalog()["machines"]
        self.assertEqual([p["part"] for p in machines[0]["parts"]], ["FSU"])  # collision excluded
        self.assertEqual(machines[0]["logical"][0]["id"], "PCR.TEST_LOGICAL_COMPONENT")
        self.assertEqual(parts_catalog.catalog_fingerprint(), "abc123def456")

    def test_approved_logical_component_identity(self):
        fault = {"fault_id": "pcr_x", "subsystem": "PCR", "fault_name": "Test"}
        result = parts_catalog.structure_guide_steps(
            fault, [{"instruction": "Re-insert the TLC card."}, {"instruction": "Remove the FSU."}],
            include_identity=True)
        self.assertEqual((result[0]["part"], result[0]["catalog_match"]), ("", "machine_only"))
        self.assertEqual((result[0]["component_id"], result[0]["component_source"]),
                         ("PCR.TEST_LOGICAL_COMPONENT", "approved_logical"))
        self.assertEqual((result[1]["component_id"], result[1]["component_source"], result[1]["action"]),
                         ("PCR.FSU", "catalog_exact", "remove"))


if __name__ == "__main__":
    unittest.main()
