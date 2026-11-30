"""Spares stock: Logbook-driven changes, administrator adjustments and the
HTTP permission rules. Uses temporary stock and Logbook files; no AI weights
are loaded."""
import ast
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel

import audit_log
import logbook
import sessions
import spares_stock

PARTS = [
    {"id": "ONB-014", "name": "Contactor, 3 Pole (3NO), 65A, 440VAC", "quantity": 1},
    {"id": "ONB-005", "name": "Digital Synthesizer Card", "quantity": 2},
    {"id": "TL-020", "name": "Spanner 18-inch Heavy Duty", "quantity": "Not recorded"},
]
ROW = {p["id"]: p for p in PARTS}


def record(ser, status="Completed", parts=(), source="live"):
    return {"ser": ser, "work_status": status, "source": source, "parts": [dict(p) for p in parts]}


def used(part_id="ONB-014", qty="1", action="Used", name=""):
    return {"part_id": part_id, "name": name, "quantity": qty, "action": action}


class StockLogicTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        patcher = patch.object(spares_stock, "STOCK_FILE", Path(folder.name) / "spares_stock.json")
        patcher.start()
        self.addCleanup(patcher.stop)

    def stock(self, part_id="ONB-014"):
        return spares_stock.snapshot(PARTS, [])["stock"][part_id]

    def set_count(self, part_id, n):
        spares_stock.adjust(ROW[part_id], "set", n, "Stock-take count", "", "boss", entries=[], parts=PARTS)

    def test_existing_records_are_a_baseline_and_do_not_change_stock(self):
        entries = [record("01", parts=[used(qty="2")])]
        self.assertEqual(spares_stock.snapshot(PARTS, entries)["stock"]["ONB-014"], 0)
        self.assertEqual(spares_stock.sync_logbook(entries, PARTS), [])
        self.assertEqual(spares_stock.snapshot(PARTS, entries)["movements"], [])
        # A later edit only counts the difference.
        self.set_count("ONB-014", 5)
        spares_stock.sync_logbook([record("01", parts=[used(qty="3")])], PARTS)
        self.assertEqual(self.stock(), 4)

    def test_completed_record_takes_stock_and_edits_reopen_delete_correct_it(self):
        spares_stock.snapshot(PARTS, [])  # start tracking with an empty Logbook
        self.set_count("ONB-014", 5)
        self.assertEqual(spares_stock.sync_logbook([record("07", status="Draft", parts=[used(qty="2")])], PARTS), [])
        self.assertEqual(self.stock(), 5, "Drafts take nothing")
        spares_stock.sync_logbook([record("07", parts=[used(qty="2")])], PARTS, "tech")
        self.assertEqual(self.stock(), 3)
        spares_stock.sync_logbook([record("07", parts=[used(qty="2")])], PARTS, "tech")
        self.assertEqual(self.stock(), 3, "Saving again changes nothing")
        spares_stock.sync_logbook([record("07", parts=[used(qty="3")])], PARTS)
        self.assertEqual(self.stock(), 2, "Edit up takes the difference")
        spares_stock.sync_logbook([record("07", parts=[used(qty="1")])], PARTS)
        self.assertEqual(self.stock(), 4, "Edit down returns the difference")
        spares_stock.sync_logbook([record("07", status="Draft", parts=[used(qty="1")])], PARTS)
        self.assertEqual(self.stock(), 5, "Reopening returns it")
        spares_stock.sync_logbook([record("07", parts=[used(qty="1")])], PARTS)
        spares_stock.sync_logbook([], PARTS)
        self.assertEqual(self.stock(), 5, "Deleting returns it")
        history = spares_stock.history("ONB-014")
        self.assertEqual(history[0]["reason"], "Logbook record #07 deleted")
        self.assertEqual(history[0]["delta"], 1)
        taken = [m for m in history if m["delta"] < 0]
        self.assertEqual(taken[-1]["reason"], "Used in Logbook #07")
        self.assertEqual(taken[-1]["logbook_ser"], "07")
        self.assertEqual(taken[-1]["by"], "tech")
        self.assertEqual(taken[-1]["stock_after"], 3)

    def test_stock_never_goes_below_zero_and_warns(self):
        spares_stock.snapshot(PARTS, [])
        self.set_count("ONB-014", 1)
        warnings = spares_stock.sync_logbook([record("09", parts=[used(qty="3")])], PARTS)
        self.assertEqual(self.stock(), 0)
        self.assertEqual(len(warnings), 1)
        self.assertIn("only 1 was in stock", warnings[0])
        self.assertEqual(spares_stock.history("ONB-014")[0]["warning"], warnings[0])
        spares_stock.sync_logbook([], PARTS)
        self.assertEqual(self.stock(), 1, "Deleting returns exactly what was taken")

    def test_only_consuming_live_lines_for_catalogue_parts_count(self):
        spares_stock.snapshot(PARTS, [])
        self.set_count("ONB-014", 5)
        self.set_count("ONB-005", 5)
        spares_stock.sync_logbook([
            record("10", parts=[used(action="Removed"), used("ONB-005", qty="two units", name="")]),
            record("11", parts=[used(part_id="", name="digital synthesizer card", action="Replaced")]),
            record("12", parts=[used(part_id="NOT-IN-CATALOGUE")]),
            record("13", parts=[used(qty="4")], source="historical_import"),
        ], PARTS)
        self.assertEqual(self.stock("ONB-014"), 5, "Removed lines and historical imports take nothing")
        self.assertEqual(self.stock("ONB-005"), 3, "Free-text quantity counts as one; name matches")

    def test_adjust_rules(self):
        spares_stock.snapshot(PARTS, [])
        part = ROW["ONB-014"]
        adjust = lambda mode, qty, reason="Other": spares_stock.adjust(part, mode, qty, reason, "", "boss", entries=[], parts=PARTS)
        self.assertEqual(adjust("add", 3)[0], 3)
        self.assertEqual(adjust("remove", 1)[0], 2)
        for args in [("remove", 5), ("add", 0), ("set", -1), ("set", 2), ("swap", 1), ("add", 1, "")]:
            with self.assertRaises(spares_stock.StockError):
                adjust(*args)
        new, movement = adjust("set", 7, "Stock-take count")
        self.assertEqual((new, movement["delta"], movement["type"], movement["stock_after"]), (7, 5, "set", 7))
        self.assertEqual(self.stock(), 7)


class StockApiTests(unittest.TestCase):
    """The real routes from rag_server.py with their auth dependencies."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patcher in (patch.object(spares_stock, "STOCK_FILE", Path(folder.name) / "spares_stock.json"),
                        patch.object(logbook, "LOGBOOK_FILE", Path(folder.name) / "logbook.json"),
                        patch.object(audit_log, "append")):
            patcher.start()
            self.addCleanup(patcher.stop)
        tree = ast.parse(Path(__file__).with_name("rag_server.py").read_text(encoding="utf-8"))
        names = {"get_current_session", "require_admin_role", "_sync_spares_stock", "SpareStockAdjustRequest",
                 "spares_stock_list", "spares_stock_history", "spares_stock_adjust"}
        nodes = [node for node in tree.body if getattr(node, "name", None) in names]
        app = FastAPI()

        class FakeSpares:
            @staticmethod
            def list_spares():
                return PARTS

        ns = {"app": app, "BaseModel": BaseModel, "Depends": Depends, "Header": Header, "HTTPException": HTTPException,
              "Optional": __import__("typing").Optional, "sessions": sessions, "audit_log": audit_log,
              "spares_stock": spares_stock, "spare_parts": FakeSpares, "logbook": logbook,
              "log": __import__("logging").getLogger("test")}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), "rag_server.py", "exec"), ns)
        self.client = TestClient(app, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.headers = {}
        for user, role in [("boss", "admin"), ("tech", "user")]:
            token, _ = sessions.create_session(user, role, ["logbook.write"])
            self.headers[user] = {"Authorization": "Bearer " + token}
            self.addCleanup(sessions.invalidate_session, token)

    def adjust(self, who, **body):
        payload = {"mode": "add", "quantity": 2, "reason": "Received from store", **body}
        return self.client.post("/spares/stock/ONB-014/adjust", json=payload, headers=self.headers.get(who, {}))

    def test_only_administrators_change_stock(self):
        self.assertEqual(self.adjust("nobody").status_code, 401)
        self.assertEqual(self.adjust("tech").status_code, 403)
        response = self.adjust("boss")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["stock"], 2)
        self.assertEqual(self.adjust("boss", mode="remove", quantity=9).status_code, 400)
        self.assertEqual(self.client.post("/spares/stock/NOPE/adjust", json={"mode": "add", "quantity": 1, "reason": "Other"}, headers=self.headers["boss"]).status_code, 404)

    def test_everyone_signed_in_can_read_stock_and_history(self):
        self.adjust("boss")
        self.assertEqual(self.client.get("/spares/stock").status_code, 401)
        tech = self.client.get("/spares/stock", headers=self.headers["tech"]).json()
        self.assertEqual(tech["stock"]["ONB-014"], 2)
        self.assertFalse(tech["can_adjust"])
        self.assertTrue(self.client.get("/spares/stock", headers=self.headers["boss"]).json()["can_adjust"])
        history = self.client.get("/spares/stock/ONB-014/history", headers=self.headers["tech"]).json()["movements"]
        self.assertEqual(history[0]["reason"], "Received from store")

    def test_logbook_changes_reach_stock_through_the_api(self):
        self.client.get("/spares/stock", headers=self.headers["boss"])  # start tracking
        self.adjust("boss", quantity=4)
        ok, _, entry = logbook.add_entry("tech", {"defect": "Contactor fault", "work_status": "Completed",
                                                  "parts": [used(qty="1")]})
        self.assertTrue(ok)
        self.assertEqual(self.client.get("/spares/stock", headers=self.headers["tech"]).json()["stock"]["ONB-014"], 3)
        logbook.delete_entry("boss", entry["ser"])
        self.assertEqual(self.client.get("/spares/stock", headers=self.headers["tech"]).json()["stock"]["ONB-014"], 4)


if __name__ == "__main__":
    unittest.main()
