import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

import subsystem_detail_api
import subsystem_detail_service
import subsystem_walkthrough


class SubsystemDetailApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.registry_path = Path(self.temp_dir.name) / "oculus_subsystem_names.json"
        source = json.loads(
            subsystem_detail_service.REGISTRY_FILE.read_text(encoding="utf-8")
        )
        self.write_registry(source)
        registry_patch = patch.object(
            subsystem_detail_service, "REGISTRY_FILE", self.registry_path
        )
        registry_patch.start()
        self.addCleanup(registry_patch.stop)
        app = FastAPI()
        app.include_router(subsystem_detail_api.router)
        self.client = TestClient(app)

    def write_registry(self, payload):
        self.registry_path.write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    def test_initial_registry_contains_all_canonical_subsystems(self):
        response = self.client.get("/visual/subsystem-names")
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["success"])
        self.assertEqual(body["schema_version"], 1)
        self.assertEqual(
            {item["code"] for item in body["subsystems"]},
            set(subsystem_walkthrough.SUBSYSTEM_CODES),
        )
        self.assertEqual(len(body["subsystems"]), 11)

    def test_every_saved_name_resolves_to_complete_canonical_record(self):
        names = self.client.get("/visual/subsystem-names").json()["subsystems"]
        for item in names:
            with self.subTest(code=item["code"]):
                response = self.client.post(
                    "/visual/subsystem-details",
                    json={"subsystem_name": item["name"]},
                )
                self.assertEqual(response.status_code, 200)
                body = response.json()
                self.assertEqual(body["subsystem_code"], item["code"])
                data = body["data"]
                self.assertEqual(data["id"], item["code"])
                for key in (
                    "name", "description", "specifications", "rawSpecifications",
                    "maintenanceSchedule", "faults", "startupProcedure",
                    "testProcedures", "images",
                ):
                    self.assertIn(key, data)
                self.assertEqual(
                    set(data["maintenanceSchedule"]),
                    {"daily", "weekly", "monthly", "quarterly", "half_yearly", "annual"},
                )

    def test_matching_trims_whitespace_and_ignores_case_only(self):
        response = self.client.post(
            "/visual/subsystem-details",
            json={"subsystem_name": "  eNgInEeRiNg CoNsOlE  "},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["subsystem_code"], "EC")

    def test_unknown_empty_and_missing_names_are_rejected(self):
        unknown = self.client.post(
            "/visual/subsystem-details", json={"subsystem_name": "Some Other Rack"}
        )
        self.assertEqual(unknown.status_code, 404)
        whitespace = self.client.post(
            "/visual/subsystem-details", json={"subsystem_name": "   "}
        )
        self.assertEqual(whitespace.status_code, 422)
        missing = self.client.post("/visual/subsystem-details", json={})
        self.assertEqual(missing.status_code, 422)

    def test_disabled_name_is_hidden_and_rejected(self):
        payload = json.loads(self.registry_path.read_text(encoding="utf-8"))
        payload["subsystems"][0]["enabled"] = False
        disabled_name = payload["subsystems"][0]["request_name"]
        self.write_registry(payload)
        names = self.client.get("/visual/subsystem-names").json()["subsystems"]
        self.assertNotIn(disabled_name, {item["name"] for item in names})
        response = self.client.post(
            "/visual/subsystem-details", json={"subsystem_name": disabled_name}
        )
        self.assertEqual(response.status_code, 404)

    def test_manual_registry_edit_is_used_by_the_next_request(self):
        first = self.client.post(
            "/visual/subsystem-details",
            json={"subsystem_name": "Engineering Console"},
        )
        self.assertEqual(first.status_code, 200)
        payload = json.loads(self.registry_path.read_text(encoding="utf-8"))
        entry = next(item for item in payload["subsystems"] if item["code"] == "EC")
        entry["request_name"] = "Operator Engineering Console"
        self.write_registry(payload)
        old = self.client.post(
            "/visual/subsystem-details",
            json={"subsystem_name": "Engineering Console"},
        )
        new = self.client.post(
            "/visual/subsystem-details",
            json={"subsystem_name": "Operator Engineering Console"},
        )
        self.assertEqual(old.status_code, 404)
        self.assertEqual(new.status_code, 200)
        self.assertEqual(new.json()["subsystem_code"], "EC")

    def test_invalid_registry_variants_return_service_unavailable(self):
        valid = json.loads(self.registry_path.read_text(encoding="utf-8"))
        invalid_payloads = []

        duplicate_name = json.loads(json.dumps(valid))
        duplicate_name["subsystems"][1]["request_name"] = duplicate_name["subsystems"][0]["request_name"].lower()
        invalid_payloads.append(duplicate_name)

        duplicate_code = json.loads(json.dumps(valid))
        duplicate_code["subsystems"][1]["code"] = duplicate_code["subsystems"][0]["code"]
        invalid_payloads.append(duplicate_code)

        unknown_code = json.loads(json.dumps(valid))
        unknown_code["subsystems"][0]["code"] = "UNKNOWN"
        invalid_payloads.append(unknown_code)

        invalid_payloads.append({"schema_version": 99, "subsystems": []})

        for payload in invalid_payloads:
            with self.subTest(payload=payload):
                self.write_registry(payload)
                response = self.client.get("/visual/subsystem-names")
                self.assertEqual(response.status_code, 503)

        self.registry_path.write_text("{invalid", encoding="utf-8")
        self.assertEqual(
            self.client.get("/visual/subsystem-names").status_code, 503
        )

    def test_display_specifications_preserve_units_and_raw_values(self):
        response = self.client.post(
            "/visual/subsystem-details",
            json={"subsystem_name": "Antenna Array Group (Active Antenna Group)"},
        )
        data = response.json()["data"]
        dimensions = next(
            section for section in data["specifications"]
            if section["name"] == "Dimensions"
        )
        length = next(row for row in dimensions["values"] if row["label"] == "Length")
        self.assertEqual(length, {"label": "Length", "value": "4300", "unit": "mm"})
        weight = next(
            section for section in data["specifications"]
            if section["name"] == "Weight"
        )
        self.assertEqual(
            weight["values"],
            [{"label": "Weight", "value": "4535", "unit": "kg"}],
        )
        canonical = subsystem_walkthrough.get_subsystem("AAG")["specifications"]
        self.assertEqual(data["rawSpecifications"], canonical)
        self.assertEqual(
            data["rawSpecifications"]["rotation"], canonical["rotation"]
        )


if __name__ == "__main__":
    unittest.main()
