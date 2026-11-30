import unittest
from collections import Counter
import json
import tempfile
from pathlib import Path
from unittest.mock import patch

import spare_parts
import reference_content_store


class SparePartsCatalogueTests(unittest.TestCase):
    def test_every_catalogue_section_is_included(self):
        catalog = spare_parts._load_catalog()
        expected = Counter({
            "Critical onboard": len(catalog["critical_onboard_spares"]["spares"]),
            "Base / depot": sum(
                len(category.get("items", []))
                for category in catalog["base_and_depot_spares"]["categories"].values()
            ),
            "Special maintenance tools": len(catalog["special_maintenance_tools"]["tools"]),
            "Workshop tools": len(catalog["maintenance_installation_and_workshop_tools"]["tools"]),
            "STE / ATE equipment": len(catalog["repair_facility_stes_and_ate"]["test_equipment"]),
            "Consumables & safety": len(catalog["consumables_and_safety_gear"]["items"]),
        })

        rows = spare_parts.list_spares()

        self.assertEqual(Counter(row["location"] for row in rows), expected)
        self.assertEqual(len(rows), sum(expected.values()))

    def test_tool_details_and_names_are_retained(self):
        rows = spare_parts.list_spares()
        tool = next(row for row in rows if row["location"] == "Special maintenance tools")
        workshop_tool = next(row for row in rows if row["location"] == "Workshop tools")
        test_equipment = next(row for row in rows if row["location"] == "STE / ATE equipment")
        consumable = next(row for row in rows if row["location"] == "Consumables & safety")

        self.assertTrue(tool.get("details"))
        self.assertTrue(workshop_tool.get("details"))
        self.assertTrue(test_equipment.get("details"))
        self.assertTrue(consumable.get("details"))
        spare_names = {
            row["name"] for row in rows
            if row["location"] in ("Critical onboard", "Base / depot")
        }
        self.assertTrue(spare_names.issubset(spare_parts._PART_NAMES))
        self.assertNotIn(tool["name"], spare_parts._PART_NAMES)

    def test_quantity_update_changes_only_the_selected_catalogue_item(self):
        catalog = {
            "base_and_depot_spares": {
                "categories": {
                    "antenna_spares": {
                        "items": [
                            {"item_id": "PART-1", "description": "Antenna part", "qty": 2},
                            {"item_id": "PART-2", "description": "Other part", "qty": 4},
                        ]
                    }
                }
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            catalog_path = Path(directory) / "spare_parts_catalog.json"
            backup_path = Path(directory) / "backups"
            catalog_path.write_text(json.dumps(catalog), encoding="utf-8")
            with (
                patch.dict(reference_content_store.CONTENT_PATHS, {"spares": catalog_path}),
                patch.object(reference_content_store, "BACKUP_DIR", backup_path),
                patch("spare_parts.reload"),
            ):
                self.assertEqual(
                    reference_content_store.update_spare_quantity("PART-1", "Base / depot", 7),
                    7,
                )
                updated = json.loads(catalog_path.read_text(encoding="utf-8"))

            items = updated["base_and_depot_spares"]["categories"]["antenna_spares"]["items"]
            self.assertEqual(items[0]["qty"], 7)
            self.assertEqual(items[1]["qty"], 4)
            self.assertEqual(len(list(backup_path.glob("*.bak"))), 1)


if __name__ == "__main__":
    unittest.main()
