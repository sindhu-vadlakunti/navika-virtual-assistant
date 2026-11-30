import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import quest_gateway


class QuestGatewaySupervisorTests(unittest.TestCase):
    def test_matching_gateway_requires_authenticated_status_before_reuse(self):
        def request(method, path, **kwargs):
            if path == "/health":
                return {"ok": True, "build_id": quest_gateway.GATEWAY_BUILD_ID}
            return {"state": "disconnected", "connected": False}

        with patch.object(quest_gateway, "_request", side_effect=request), \
                patch.object(quest_gateway, "_kill_stale_gateways") as kill, \
                patch.object(quest_gateway.subprocess, "Popen") as spawn:
            status = quest_gateway.ensure_started()
        self.assertTrue(status["gateway_running"])
        kill.assert_not_called()
        spawn.assert_not_called()

    def test_matching_orphan_with_wrong_credential_is_replaced_without_recursion(self):
        child = Mock()
        child.poll.return_value = None

        def request(method, path, **kwargs):
            if path == "/health":
                return {"ok": True, "build_id": quest_gateway.GATEWAY_BUILD_ID}
            # Old gateway rejects the new credential; replacement accepts it.
            if spawn.called:
                return {"state": "disconnected", "connected": False}
            return None

        with tempfile.TemporaryDirectory() as directory, \
                patch.object(quest_gateway, "PROJECT_ROOT", Path(directory)), \
                patch.object(quest_gateway, "_process", None), \
                patch.object(quest_gateway, "_log_handle", None), \
                patch.object(quest_gateway, "_adb_executable", return_value=(None, "missing")), \
                patch.object(quest_gateway, "_kill_stale_gateways") as kill, \
                patch.object(quest_gateway.time, "sleep"), \
                patch.object(quest_gateway.subprocess, "Popen", return_value=child) as spawn, \
                patch.object(quest_gateway, "_request", side_effect=request):
            try:
                status = quest_gateway.ensure_started()
                self.assertTrue(status["gateway_running"])
                kill.assert_called_once()
                spawn.assert_called_once()
                self.assertIs(quest_gateway._process, child)
            finally:
                quest_gateway.stop()

    @patch("quest_gateway._adb_executable", return_value=(None, "missing"))
    def test_missing_offline_bundle_is_actionable(self, _adb):
        status = quest_gateway._base_status()
        self.assertFalse(status["connected"])
        self.assertEqual("adb_bundle_missing", status["diagnostic_code"])
        self.assertIn("Tools/quest-gateway/bin", status["diagnostic_message"])

    @patch("quest_gateway._request", side_effect=[
        {"ok": True, "build_id": quest_gateway.GATEWAY_BUILD_ID},
        {"state": "connected", "connected": True},
    ])
    @patch("quest_gateway.subprocess.Popen")
    def test_gateway_status_is_returned_without_spawning_duplicate_process(self, spawn, request):
        status = quest_gateway.ensure_started()
        self.assertTrue(status["connected"])
        request.assert_called()
        spawn.assert_not_called()

    @patch("quest_gateway._request", return_value={"state": "disconnected", "connected": False})
    def test_disconnect_uses_private_loopback_control_api(self, request):
        status = quest_gateway.disconnect()
        self.assertFalse(status["connected"])
        self.assertEqual(("POST", "/v1/disconnect"), request.call_args.args[:2])


if __name__ == "__main__":
    unittest.main()
