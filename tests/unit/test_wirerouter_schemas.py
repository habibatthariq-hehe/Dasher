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


class WireRouterRoutingSchemaTest(unittest.TestCase):
    def test_interface_routing_fields_and_route_validation(self):
        from backend.app.schemas.wirerouter import WireRouterInterfaceCreate, WireRouterInterfaceUpdate

        obj = WireRouterInterfaceCreate(
            name="wg0", address="10.8.0.1/24, fd00:8::1/64",
            routing_enabled=True, nat6=True, boot_persistent=False,
            routes=["192.168.30.0/24"],
        )
        self.assertTrue(obj.routing_enabled)
        self.assertEqual(obj.routes, ["192.168.30.0/24"])
        with self.assertRaises(ValidationError):
            WireRouterInterfaceCreate(name="wg0", routes=["not-a-cidr"])
        with self.assertRaises(ValidationError):
            WireRouterInterfaceUpdate(routes=["not-a-cidr"])
        upd = WireRouterInterfaceUpdate(routing_enabled=False)
        self.assertEqual(upd.model_dump(exclude_unset=True), {"routing_enabled": False})

    def test_client_profile_and_settings_schemas(self):
        from backend.app.schemas.wirerouter import ClientProfileCreate, WireRouterSettingsUpdate

        obj = ClientProfileCreate(interface_id="wg0", name="phone", mode="full")
        self.assertEqual(obj.mode, "full")
        with self.assertRaises(ValidationError):
            ClientProfileCreate(interface_id="wg0", name="phone", mode="disabled")  # type: ignore[arg-type]
        with self.assertRaises(ValidationError):
            ClientProfileCreate(interface_id="wg0", name="bad#name", mode="split")
        with self.assertRaises(ValidationError):
            ClientProfileCreate(interface_id="wg0", name="phone", mode="split", split_networks=["nope"])
        settings = WireRouterSettingsUpdate(endpoint="203.0.113.10:51820", dns_primary="10.8.0.1", dns_forwarders=["1.1.1.1"])
        self.assertEqual(settings.dns_forwarders, ["1.1.1.1"])
        with self.assertRaises(ValidationError):
            WireRouterSettingsUpdate(dns_primary="not-an-ip")
        with self.assertRaises(ValidationError):
            WireRouterSettingsUpdate(dns_forwarders=["999.1.1.1"])
