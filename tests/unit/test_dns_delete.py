import unittest
from pathlib import Path
from unittest.mock import patch

from backend.app.agent.operations import bind9, bind9_zone
from tests.helpers import FIXTURES, IsolatedAgent


class AdoptionTokenTest(unittest.TestCase):
    SECRET = b"test-adoption-secret-material"

    def test_token_is_deterministic_and_scoped(self):
        a = bind9_zone.adoption_token('zone', 'example.com', self.SECRET, issued_at=1700000000)
        self.assertEqual(a, bind9_zone.adoption_token('zone', 'example.com', self.SECRET, issued_at=1700000000))
        self.assertNotEqual(a, bind9_zone.adoption_token('zone', 'other.com', self.SECRET, issued_at=1700000000))
        self.assertNotEqual(a, bind9_zone.adoption_token('record', 'example.com', self.SECRET, issued_at=1700000000))

    def test_wrong_token_rejected(self):
        with self.assertRaises(ValueError):
            bind9_zone.verify_adoption('zone', 'example.com', 'wrong', self.SECRET)
        bind9_zone.verify_adoption(
            'zone', 'example.com', bind9_zone.adoption_token('zone', 'example.com', self.SECRET), self.SECRET
        )

    def test_legacy_public_formula_token_rejected(self):
        import hashlib

        legacy = hashlib.sha256(b"dasher:bind9:zone:example.com").hexdigest()[:16]
        with self.assertRaises(ValueError):
            bind9_zone.verify_adoption('zone', 'example.com', legacy, self.SECRET)

    def test_different_secret_produces_different_token(self):
        a = bind9_zone.adoption_token('zone', 'example.com', self.SECRET)
        b = bind9_zone.adoption_token('zone', 'example.com', b"another-secret-material")
        self.assertNotEqual(a, b)


class _DnsDeleteBase(unittest.TestCase):
    def setUp(self):
        zone_content = (FIXTURES / 'bind9_zone.txt').read_text()
        self.agent = IsolatedAgent({'bind9': 'zone "example.com" { type master; };\n'})
        self.agent.__enter__()
        valid = {"available": True, "valid": True, "message": "ok"}
        self._validators = patch.object(bind9, "_checkzone", return_value=dict(valid))
        self._validators.start()
        self._checkconf = patch.object(bind9, "_checkconf", return_value=dict(valid))
        self._checkconf.start()
        zone_dir = Path(self.agent.settings.zone_dir)
        zone_dir.mkdir(parents=True, exist_ok=True)
        self.zone_file = zone_dir / 'example.com.zone'
        self.zone_file.write_text(zone_content)
        self.conf = Path(self.agent.settings.config_paths['bind9'])

    def tearDown(self):
        self._checkconf.stop()
        self._validators.stop()
        self.agent.__exit__(None, None, None)

    def token(self, action, target):
        return self.agent.call('dns.bind9.adoption.token', {'action': action, 'target': target})['token']


class DnsDeleteAgentTest(_DnsDeleteBase):
    def test_record_delete_requires_token(self):
        with self.assertRaises(Exception):
            self.agent.call('dns.bind9.zone.preview', {
                'zone': 'example.com', 'name': 'www', 'record_type': 'A',
                'action': 'delete', 'adoption_token': 'wrong',
            })

    def test_record_delete_with_token(self):
        token = self.token('record', 'example.com:www:A')
        preview = self.agent.call('dns.bind9.zone.preview', {
            'zone': 'example.com', 'name': 'www', 'record_type': 'A',
            'action': 'delete', 'adoption_token': token,
        })
        self.assertNotIn('192.0.2.10', preview['preview'])
        applied = self.agent.call('dns.bind9.zone.apply', {'zone': 'example.com', 'candidate_id': preview['candidate_id']})
        self.assertEqual(applied['zone'], 'example.com')
        self.assertNotIn('192.0.2.10', self.zone_file.read_text())

    def test_zone_delete_with_token(self):
        token = self.token('zone', 'example.com')
        result = self.agent.call('dns.bind9.zone.delete', {'zone': 'example.com', 'adoption_token': token})
        self.assertTrue(result['deleted'])
        self.assertFalse(self.zone_file.exists())
        self.assertIn('backup_id', result)
        self.assertIn('example.com', result['zone'])
        self.assertNotIn('example.com', self.conf.read_text())

    def test_zone_delete_without_token_fails(self):
        with self.assertRaises(Exception):
            self.agent.call('dns.bind9.zone.delete', {'zone': 'example.com', 'adoption_token': 'wrong'})
        self.assertTrue(self.zone_file.exists())
