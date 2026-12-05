import unittest
from unittest.mock import patch

from backend.app.services import monitoring


class GetRoutesTest(unittest.TestCase):
    def test_is_default_checks_destination_not_netmask(self):
        sample = (
            "Iface Destination Gateway Flags RefCnt Use Metric Mask MTU Window IRTT\n"
            "eth0 00000000 0101A8C0 0003 0 0 100 00000000 0 0 0\n"   # default route
            "eth0 0001A8C0 00000000 0001 0 0 0 00FFFFFF 0 0 0\n"     # LAN
        )
        with patch.object(monitoring, "_read_text", return_value=sample):
            routes = monitoring.get_routes()
        defaults = [r for r in routes if r["is_default"]]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0]["destination"], "0.0.0.0")
