import unittest

from pydantic import ValidationError

from backend.app.schemas import (
    WireRouterInterfaceCreate,
    WireRouterInterfaceUpdate,
    WireRouterPeerCreate,
    WireRouterPeerUpdate,
)

KEY_B = "B" * 43 + "="


class WireRouterSchemaTest(unittest.TestCase):
    def test_interface_create_defaults_and_validation(self):
        obj = WireRouterInterfaceCreate(name="wg0")
        self.assertEqual(obj.listen_port, 51820)
        self.assertIsNone(obj.address)
        with self.assertRaises(ValidationError):
            WireRouterInterfaceCreate(name="bad/name")
        with self.assertRaises(ValidationError):
            WireRouterInterfaceCreate(name="wg0", listen_port=0)
        with self.assertRaises(ValidationError):
            WireRouterInterfaceCreate(name="wg0", listen_port=65536)
        with self.assertRaises(ValidationError):
            WireRouterInterfaceCreate(name="wg0", address="notanip")
        WireRouterInterfaceCreate(name="wg0", address="10.0.0.1/24", mtu=1420)

    def test_interface_update_optional_no_name_change(self):
        obj = WireRouterInterfaceUpdate(listen_port=51821)
        self.assertEqual(obj.listen_port, 51821)
        self.assertFalse(hasattr(obj, "name") and obj.model_dump(exclude_unset=True).get("name"))
        with self.assertRaises(ValidationError):
            WireRouterInterfaceUpdate(listen_port=0)

    def test_peer_create(self):
        obj = WireRouterPeerCreate(public_key=KEY_B, allowed_ips=["10.0.0.2/32"], interface_id="wg0")
        self.assertEqual(obj.public_key, KEY_B)
        self.assertEqual(obj.allowed_ips, ["10.0.0.2/32"])
        self.assertEqual(WireRouterPeerCreate(public_key=KEY_B).allowed_ips, [])
        with self.assertRaises(ValidationError):
            WireRouterPeerCreate(public_key="nope")
        with self.assertRaises(ValidationError):
            WireRouterPeerCreate(public_key=KEY_B, allowed_ips=["bad"])
        with self.assertRaises(ValidationError):
            WireRouterPeerCreate(public_key=KEY_B, persistent_keepalive=-1)
        with self.assertRaises(ValidationError):
            WireRouterPeerCreate(public_key=KEY_B, preshared_key="nope")
        with self.assertRaises(ValidationError):
            WireRouterPeerCreate(public_key=KEY_B, endpoint="nope")
        WireRouterPeerCreate(public_key=KEY_B, endpoint="h:1", persistent_keepalive=0)

    def test_peer_update_optional_public_key_immutable(self):
        obj = WireRouterPeerUpdate(endpoint="h:2", allowed_ips=["0.0.0.0/0"], persistent_keepalive=0)
        self.assertEqual(obj.endpoint, "h:2")
        self.assertNotIn("public_key", obj.model_dump(exclude_unset=True))

    def test_no_secret_output_fields(self):
        for model in (WireRouterInterfaceCreate, WireRouterInterfaceUpdate, WireRouterPeerCreate, WireRouterPeerUpdate):
            fields = model.model_fields
            for forbidden in ("private_key", "private_key_status", "public_key_out", "preshared_key_out"):
                self.assertNotIn(forbidden, fields)
        # peer preshared key is INPUT only, never echoed by schema name in outputs
        self.assertIn("preshared_key", WireRouterPeerCreate.model_fields)


if __name__ == "__main__":
    unittest.main()


class PublicKeyImmutableTest(unittest.TestCase):
    def test_peer_update_rejects_public_key_422(self):
        with self.assertRaises(ValidationError):
            WireRouterPeerUpdate(public_key=KEY_B, endpoint="h:1")  # type: ignore[call-arg]
    def test_interface_update_rejects_name_422(self):
        with self.assertRaises(ValidationError):
            WireRouterInterfaceUpdate(name="wg1")  # type: ignore[call-arg]
