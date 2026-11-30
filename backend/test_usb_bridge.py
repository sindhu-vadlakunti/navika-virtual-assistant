import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import usb_bridge


class UsbBridgeTests(unittest.TestCase):
    def setUp(self):
        usb_bridge.reset_for_tests()
        self.addCleanup(usb_bridge.reset_for_tests)

    def test_connected_heartbeat_and_tunnel_count(self):
        status = usb_bridge.report("connected", "quest-123", "Quest 3")
        self.assertTrue(status["connected"])
        self.assertEqual(status["transport"], "webusb-reverse")
        usb_bridge.tunnel_opened()
        self.assertEqual(usb_bridge.get_status()["active_tunnels"], 1)
        usb_bridge.tunnel_closed()
        self.assertEqual(usb_bridge.get_status()["active_tunnels"], 0)

    def test_stale_heartbeat_is_reported_disconnected(self):
        usb_bridge.report("connected", "quest-123", "Quest 3")
        with usb_bridge._lock:
            usb_bridge._state["last_heartbeat_utc"] = (
                datetime.now(timezone.utc)
                - timedelta(seconds=usb_bridge.HEARTBEAT_TTL_SECONDS + 1)
            )
        status = usb_bridge.get_status()
        self.assertFalse(status["connected"])
        self.assertEqual(status["state"], "disconnected")

    def test_disconnect_clears_tunnels(self):
        usb_bridge.report("connected")
        usb_bridge.tunnel_opened()
        status = usb_bridge.report("disconnected")
        self.assertFalse(status["connected"])
        self.assertEqual(status["active_tunnels"], 0)

    def test_invalid_state_is_rejected(self):
        with self.assertRaises(ValueError):
            usb_bridge.report("network")

if __name__ == "__main__":
    unittest.main()
