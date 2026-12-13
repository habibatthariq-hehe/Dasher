import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from backend.app.agent.core.config import agent_settings
from backend.app.agent.ipc.protocol import AgentRequest
from backend.app.agent.operations import bind9, bind9_zone

VALID = {"available": True, "valid": True, "message": "ok"}
RICH = (
    "$ORIGIN example.com.\n$TTL 300\n"
    "@ IN SOA ns.custom.example.net. hostmaster.other.example.org. (\n"
    " 2026010101 ; serial\n 7200 ; refresh\n 3600 ; retry\n 1209600 ; expire\n 300 ; minimum\n)\n"
    "@ IN NS ns.custom.example.net.\n"
    "www 300 IN A 192.0.2.10\n"
    "_srv._tcp 300 IN SRV 10 60 5060 sip.example.com.\n"
    "caa 300 IN CAA 0 issue \"letsencrypt.org\"\n"
    "multi 300 IN A 192.0.2.1\n"
    "             AAAA 2001:db8::1\n"
    "classfirst IN 300 A 192.0.2.2\n"
)


def _req(operation, **parameters):
    return AgentRequest(operation=operation, request_id="t", parameters=parameters)


def _settings(base):
    base = Path(base)
    zone_dir = base / "zones"
    zone_dir.mkdir(parents=True, exist_ok=True)
    conf = base / "named.conf"
    conf.write_text('options { directory "/tmp"; };\n')
    settings = replace(
        agent_settings,
        config_paths={"bind9": str(conf)},
        zone_dir=str(zone_dir),
        staging_dir=str(base / "staging"),
        backup_dir=str(base / "backups"),
        service_units=frozenset(),
    )
    return settings, zone_dir, conf


class ZonePreservationTest(unittest.TestCase):
    def test_add_preserves_unsupported_soa_ttl_and_record_forms(self):
        added = bind9_zone.add_record(RICH, "example.com", "new", "A", "192.0.2.99")
        self.assertIn("SRV 10 60 5060 sip.example.com.", added)
        self.assertIn("CAA 0 issue", added)
        self.assertIn("classfirst 300 IN A 192.0.2.2", added)
        self.assertIn("multi 300 IN AAAA 2001:db8::1", added)
        self.assertIn("ns.custom.example.net.", added)  # SOA mname preserved
        self.assertIn("7200 ; refresh", added)
        self.assertIn("$TTL 300", added)
        self.assertIn("2026010102 ; serial", added)

    def test_serial_without_comment(self):
        content = "@ IN SOA ns.example.com. hostmaster.example.com. (\n 2026010101\n)\n"
        self.assertEqual(bind9_zone.parse_zone(content)["serial"], 2026010101)
        added = bind9_zone.add_record(content, "example.com", "www", "A", "192.0.2.1")
        self.assertIn("2026010102", added)

    def test_serial_not_taken_from_unrelated_comment(self):
        content = "; 555 ; serial trick\n@ IN SOA ns h (\n 99 ; refresh\n 7200\n 3600\n 1209600\n 300\n)\n"
        self.assertEqual(bind9_zone.parse_zone(content)["serial"], 99)

    def test_sub_origin_records_not_relocated(self):
        content = (
            "$ORIGIN example.com.\n@ IN SOA ns h (\n 1 ; serial\n)\n@ IN NS ns.example.com.\n"
            "$ORIGIN sub.example.com.\nhost IN A 192.0.2.7\n"
        )
        added = bind9_zone.add_record(content, "example.com", "top", "A", "192.0.2.8")
        self.assertIn("host.sub 3600 IN A 192.0.2.7", added)

    def test_txt_semicolon_quoted_roundtrip(self):
        added = bind9_zone.add_record("", "example.com", "t", "TXT", "hello;world")
        self.assertIn('TXT "hello;world"', added)
        parsed = bind9_zone.parse_zone(added)
        self.assertEqual(parsed["records"][0]["value"], "hello;world")


class RecordSemanticsTest(unittest.TestCase):
    def test_lowercase_type_and_uppercase_name_match(self):
        content = "www 3600 IN A 192.0.2.10\n"
        with self.assertRaises(ValueError):
            bind9_zone.add_record(content, "example.com", "WWW", "a", "192.0.2.10")
        updated = bind9_zone.update_record(content, "example.com", "WWW", "a", "192.0.2.11")
        self.assertIn("192.0.2.11", updated)
        deleted = bind9_zone.delete_record(content, "example.com", "WWW", "a")
        self.assertNotIn("192.0.2.10", deleted)

    def test_cname_conflicts_with_other_types(self):
        with self.assertRaises(ValueError):
            bind9_zone.add_record("www IN A 192.0.2.10\n", "example.com", "www", "CNAME", "target.other.net.")
        with self.assertRaises(ValueError):
            bind9_zone.add_record("www IN CNAME target.other.net.\n", "example.com", "www", "A", "192.0.2.10")

    def test_second_a_allowed_exact_duplicate_rejected(self):
        content = "www IN A 192.0.2.10\n"
        added = bind9_zone.add_record(content, "example.com", "www", "A", "192.0.2.11")
        self.assertIn("192.0.2.11", added)
        with self.assertRaises(ValueError):
            bind9_zone.add_record(content, "example.com", "www", "A", "192.0.2.10")

    def test_aaaa_textual_variants_are_duplicates(self):
        content = "www IN AAAA ::1\n"
        with self.assertRaises(ValueError):
            bind9_zone.add_record(content, "example.com", "www", "AAAA", "0:0:0:0:0:0:0:1")

    def test_update_one_of_many_mx_with_old_value(self):
        content = "@ IN MX 10 mail1.example.com.\n@ IN MX 20 mail2.example.com.\n"
        with self.assertRaises(ValueError):
            bind9_zone.update_record(content, "example.com", "@", "MX", "10 mail.example.com.")
        updated = bind9_zone.update_record(
            content, "example.com", "@", "MX", "10 mail.example.com.", old_value="20 mail2.example.com."
        )
        self.assertIn("mail.example.com.", updated)
        self.assertIn("mail1.example.com.", updated)
        self.assertNotIn("mail2.example.com.", updated)

    def test_validation_rejects_bad_values(self):
        bad = [
            ("@", "MX", "999999999 mail.example.com.", "example.com"),
            ("a" * 64, "A", "192.0.2.1", "example.com"),
            ("www.-bad", "A", "192.0.2.1", "example.com"),
            ("www", "A", "192.0.2.1..", "example.com"),
            ("www", "A", "192.0.2.1.", "example.com"),
            ("www", "CNAME", "target.other.net..", "example.com"),
            ("www", "CNAME", "TARGET.EXAMPLE.COM.", "example.com"),
            ("www", "CNAME", "@", "example.com"),
            ("@", "NS", "ns1.provider.net", "example.com"),  # relative target: no trailing dot
            ("@", "MX", "10 mail.example.com", "example.com"),  # relative exchange
        ]
        for name, rtype, value, zone in bad:
            with self.subTest(name=name, rtype=rtype, value=value), self.assertRaises(ValueError):
                bind9_zone.validate_record(name, rtype, value, zone)


class ReverseZoneTest(unittest.TestCase):
    def test_octet_aligned_ipv4_and_ipv6(self):
        self.assertEqual(bind9_zone.reverse_zone_name("10.20.0.0/24"), "0.20.10.in-addr.arpa")
        self.assertEqual(bind9_zone.reverse_zone_name("2001:db8::/32"), "8.b.d.0.1.0.0.2.ip6.arpa")

    def test_rfc2317_delegated_names_for_sub_octet_prefixes(self):
        self.assertEqual(bind9_zone.reverse_zone_name("10.20.0.128/25"), "128-25.0.20.10.in-addr.arpa")
        self.assertEqual(bind9_zone.reverse_zone_name("10.20.0.0/23"), "0-23.20.10.in-addr.arpa")

    def test_rejects_non_aligned_zero_and_host_bits(self):
        for network in ["0.0.0.0/0", "10.20.0.5/24", "2001:db8::/33"]:
            with self.subTest(network=network), self.assertRaises(ValueError):
                bind9_zone.reverse_zone_name(network)


class AdoptionTokenFixTest(unittest.TestCase):
    def test_expired_token_rejected(self):
        secret = b"test-adoption-secret-material"
        old = bind9_zone.adoption_token("zone", "example.com", secret, issued_at=1700000000)
        with self.assertRaises(ValueError):
            bind9_zone.verify_adoption("zone", "example.com", old, secret)
        fresh = bind9_zone.adoption_token("zone", "example.com", secret)
        bind9_zone.verify_adoption("zone", "example.com", fresh, secret)

    def test_short_secret_file_regenerated(self):
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            (base / "backups").mkdir()
            (base / "adoption-secret.key").write_bytes(b"short")
            settings = replace(agent_settings, backup_dir=str(base / "backups"))
            self.assertGreaterEqual(len(bind9_zone._adoption_secret(settings)), 16)


class DispatchFixTest(unittest.TestCase):
    def test_preview_honours_ttl(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, _conf = _settings(d)
            (zone_dir / "example.com.zone").write_text(
                "$ORIGIN example.com.\n@ IN SOA ns h (\n 1 ; serial\n)\n@ IN NS ns.example.com.\n"
            )
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)):
                preview = bind9.dispatch_bind9(
                    settings, _req("dns.bind9.zone.preview", zone="example.com", name="www", record_type="A", value="192.0.2.5", ttl=300, action="add")
                )
            self.assertIn("www 300 IN A 192.0.2.5", preview["preview"])

    def test_missing_parameters_raise_valueerror_not_keyerror(self):
        with tempfile.TemporaryDirectory() as d:
            settings, _zd, _conf = _settings(d)
            with self.assertRaises(ValueError):
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.preview", zone="example.com"))
            with self.assertRaises(ValueError):
                bind9.dispatch_bind9(settings, _req("dns.bind9.calculate"))

    def test_new_zone_apply_declares_zone_once(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, conf = _settings(d)
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)), patch.object(bind9, "_checkconf", return_value=dict(VALID)):
                preview = bind9.dispatch_bind9(
                    settings, _req("dns.bind9.zone.preview", zone="new.example.com", name="@", record_type="NS", value="ns1.new.example.com.", action="add")
                )
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.apply", zone="new.example.com", candidate_id=preview["candidate_id"]))
                text = conf.read_text()
                self.assertEqual(text.lower().count('zone "new.example.com"'), 1)
                self.assertIn(str(zone_dir / "new.example.com.zone"), text)
                preview2 = bind9.dispatch_bind9(
                    settings, _req("dns.bind9.zone.preview", zone="new.example.com", name="www", record_type="A", value="192.0.2.5", action="add")
                )
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.apply", zone="new.example.com", candidate_id=preview2["candidate_id"]))
            self.assertEqual(conf.read_text().lower().count('zone "new.example.com"'), 1)

    def test_stale_and_cross_zone_candidates_rejected_and_cleaned(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, _conf = _settings(d)
            (zone_dir / "example.com.zone").write_text(
                "$ORIGIN example.com.\n@ IN SOA ns h (\n 41 ; serial\n)\n@ IN NS ns.example.com.\nns IN A 192.0.2.1\n"
            )
            (zone_dir / "other.com.zone").write_text(
                "$ORIGIN other.com.\n@ IN SOA ns h (\n 1 ; serial\n)\n@ IN NS ns.other.com.\n"
            )
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)), patch.object(bind9, "_checkconf", return_value=dict(VALID)):
                p1 = bind9.dispatch_bind9(settings, _req("dns.bind9.zone.preview", zone="example.com", name="one", record_type="A", value="192.0.2.1", action="add"))
                p2 = bind9.dispatch_bind9(settings, _req("dns.bind9.zone.preview", zone="example.com", name="two", record_type="A", value="192.0.2.2", action="add"))
                with self.assertRaises(ValueError):
                    bind9.dispatch_bind9(settings, _req("dns.bind9.zone.apply", zone="other.com", candidate_id=p1["candidate_id"]))
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.apply", zone="example.com", candidate_id=p1["candidate_id"]))
                with self.assertRaises(ValueError):
                    bind9.dispatch_bind9(settings, _req("dns.bind9.zone.apply", zone="example.com", candidate_id=p2["candidate_id"]))
            self.assertFalse((Path(settings.staging_dir) / f"{p1['candidate_id']}.conf").exists())

    def test_apply_with_invalid_checkconf_rolls_back(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, _conf = _settings(d)
            original = "$ORIGIN example.com.\n@ IN SOA ns h (\n 1 ; serial\n)\n@ IN NS ns.example.com.\n"
            zone_file = zone_dir / "example.com.zone"
            zone_file.write_text(original)
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)):
                preview = bind9.dispatch_bind9(settings, _req("dns.bind9.zone.preview", zone="example.com", name="w", record_type="A", value="192.0.2.3", action="add"))
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)), patch.object(
                bind9, "_checkconf", return_value={"available": True, "valid": False, "message": "BROKEN"}
            ), self.assertRaises(ValueError):
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.apply", zone="example.com", candidate_id=preview["candidate_id"]))
            self.assertEqual(zone_file.read_text(), original)

    def test_validators_fail_closed_when_tools_missing(self):
        with tempfile.TemporaryDirectory() as d:
            settings, _zd, _conf = _settings(d)
            with patch.object(bind9.shutil, "which", return_value=None):
                self.assertFalse(bind9._checkconf(settings)["valid"])
                self.assertFalse(bind9._checkzone(settings, "example.com", "garbage")["valid"])


class ZoneBlockAndDeleteTest(unittest.TestCase):
    def test_remove_zone_block_handles_braces_in_comments_and_case(self):
        conf = 'zone "example.com" {\n  type master; // } brace in comment\n  file "x.zone";\n};\nzone "keep.com" { type master; };\n'
        updated, removed = bind9._remove_zone_block(conf, "Example.COM")
        self.assertTrue(removed)
        self.assertEqual(updated, 'zone "keep.com" { type master; };\n')

    def test_zone_delete_invalid_checkconf_leaves_everything(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, conf = _settings(d)
            (zone_dir / "example.com.zone").write_text("$ORIGIN example.com.\n@ IN SOA ns h (\n 1 ; serial\n)\n@ IN NS ns.example.com.\n")
            conf.write_text('zone "example.com" { type master; file "example.com.zone"; };\n')
            token = bind9_zone.adoption_token("zone", "example.com", bind9_zone._adoption_secret(settings))
            with patch.object(bind9, "_checkconf", return_value={"available": True, "valid": False, "message": "BROKEN"}), self.assertRaises(ValueError):
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.delete", zone="example.com", adoption_token=token))
            self.assertTrue((zone_dir / "example.com.zone").is_file())
            self.assertIn("example.com", conf.read_text())

    def test_list_zones_skips_comments_dedupes_and_follows_includes(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, conf = _settings(d)
            included = Path(d) / "zones.conf"
            included.write_text('zone "inc.com" { type master; };\n')
            conf.write_text(
                f'// zone "ghost.com" {{ type master; }};\n/* zone "ghost2.com" {{ }}; */\n'
                f'zone "dup.com" {{ type master; }};\nzone "dup.com" {{ type master; }};\ninclude "{included}";\n'
            )
            names = [z["name"] for z in bind9._list_zones(settings)]
            self.assertEqual(sorted(names), ["dup.com", "inc.com"])

    def test_zone_records_reads_declared_external_file(self):
        with tempfile.TemporaryDirectory() as d:
            settings, _zd, conf = _settings(d)
            external = Path(d) / "custom" / "ext.zone"
            external.parent.mkdir()
            external.write_text("$ORIGIN ext.com.\n@ IN SOA ns h (\n 7 ; serial\n)\n@ IN NS ns.ext.com.\nhost IN A 192.0.2.4\n")
            conf.write_text(f'zone "ext.com" {{ type master; file "{external}"; }};\n')
            data = bind9._zone_records(settings, "ext.com")
            self.assertEqual(data["serial"], 7)
            self.assertEqual(data["records"][0]["value"], "ns.ext.com.")


class ForwardersRenderFixTest(unittest.TestCase):
    def test_options_brace_on_next_line(self):
        rendered = bind9._render_forwarders("options\n{\n};\n", ["1.1.1.1"])
        self.assertIn("forwarders {", rendered)
        self.assertEqual(bind9._render_forwarders(rendered, []), "options\n{\n};\n")

    def test_options_in_comment_not_used(self):
        content = "// options {\nrecursion yes;\noptions {\n};\n"
        rendered = bind9._render_forwarders(content, ["1.1.1.1"])
        self.assertGreater(rendered.index("forwarders {"), rendered.index("\noptions"))

    def test_begin_without_end_raises(self):
        with self.assertRaises(ValueError):
            bind9._render_forwarders("// dasher-forwarders-begin\nforwarders { 1.1.1.1; };\ndirectory \"/x\";\n", [])


class SchemaFixTest(unittest.TestCase):
    def test_record_schema_rejects(self):
        from backend.app.schemas.dns import RecordCreate, ZoneCreate

        for kwargs in [
            {"name": "www", "record_type": "srv", "value": "x"},
            {"name": "www", "record_type": "A", "value": ""},
            {"name": "www", "record_type": "A", "value": "192.0.2.1", "ttl": -5},
        ]:
            with self.subTest(kwargs=kwargs), self.assertRaises(Exception):
                RecordCreate(**kwargs)
        with self.assertRaises(Exception):
            ZoneCreate(zone_name="../../etc/passwd")
        self.assertEqual(RecordCreate(name="www", record_type="a", value="192.0.2.1").record_type, "A")


class ZoneRenameTest(unittest.TestCase):
    def _setup(self, base):
        settings, zone_dir, conf = _settings(base)
        (zone_dir / "example.com.zone").write_text(
            "$ORIGIN example.com.\n@ IN SOA ns1.example.com. hostmaster.example.com. (\n 5 ; serial\n)\n"
            "@ IN NS ns1.example.com.\nns1 IN A 192.0.2.1\nwww IN A 192.0.2.10\n"
        )
        conf.write_text('zone "example.com" { type master; file "/etc/bind/zones/example.com.zone"; };\n')
        return settings, zone_dir, conf

    def test_rename_moves_file_updates_conf_and_bumps_serial(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, conf = self._setup(d)
            with patch.object(bind9, "_checkconf", return_value=dict(VALID)), patch.object(bind9, "_checkzone", return_value=dict(VALID)):
                result = bind9.dispatch_bind9(
                    settings, _req("dns.bind9.zone.rename", zone="example.com", new_zone="renamed.example.com")
                )
            self.assertTrue(result["renamed"])
            self.assertFalse((zone_dir / "example.com.zone").exists())
            renamed = (zone_dir / "renamed.example.com.zone").read_text()
            self.assertIn("$ORIGIN renamed.example.com.", renamed)
            self.assertIn("ns1.renamed.example.com.", renamed)
            self.assertIn("www 3600 IN A 192.0.2.10", renamed)
            self.assertIn("6 ; serial", renamed)
            text = conf.read_text()
            self.assertNotIn('"example.com"', text)
            self.assertIn('zone "renamed.example.com"', text)

    def test_rename_to_existing_and_missing_zone_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, conf = self._setup(d)
            (zone_dir / "taken.example.com.zone").write_text("$ORIGIN taken.example.com.\n")
            with patch.object(bind9, "_checkconf", return_value=dict(VALID)), patch.object(bind9, "_checkzone", return_value=dict(VALID)):
                with self.assertRaises(Exception) as caught:
                    bind9.dispatch_bind9(settings, _req("dns.bind9.zone.rename", zone="example.com", new_zone="taken.example.com"))
                self.assertEqual(getattr(caught.exception, "code", None), "conflict")
                with self.assertRaises(Exception) as caught:
                    bind9.dispatch_bind9(settings, _req("dns.bind9.zone.rename", zone="missing.example.com", new_zone="other.example.com"))
                self.assertEqual(getattr(caught.exception, "code", None), "not_found")
            self.assertTrue((zone_dir / "example.com.zone").is_file())


class AdoptionSingleUseTest(unittest.TestCase):
    def test_record_delete_token_cannot_be_reused(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, _conf = _settings(d)
            (zone_dir / "example.com.zone").write_text(
                "$ORIGIN example.com.\n@ IN SOA ns h (\n 1 ; serial\n)\n@ IN NS ns.example.com.\nwww IN A 192.0.2.10\n"
            )
            secret = bind9_zone._adoption_secret(settings)
            token = bind9_zone.adoption_token("record", "example.com:www:A", secret)
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)):
                preview = bind9.dispatch_bind9(
                    settings,
                    _req("dns.bind9.zone.preview", zone="example.com", name="www", record_type="A", action="delete", adoption_token=token),
                )
                self.assertIn("candidate_id", preview)
                with self.assertRaises(ValueError):
                    bind9.dispatch_bind9(
                        settings,
                        _req("dns.bind9.zone.preview", zone="example.com", name="www", record_type="A", action="delete", adoption_token=token),
                    )


class HealthRollbackTest(unittest.TestCase):
    def test_apply_rolls_back_when_service_stops_after_reload(self):
        with tempfile.TemporaryDirectory() as d:
            settings, zone_dir, _conf = _settings(d)
            original = "$ORIGIN example.com.\n@ IN SOA ns h (\n 1 ; serial\n)\n@ IN NS ns.example.com.\n"
            zone_file = zone_dir / "example.com.zone"
            zone_file.write_text(original)
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)):
                preview = bind9.dispatch_bind9(settings, _req("dns.bind9.zone.preview", zone="example.com", name="w", record_type="A", value="192.0.2.3", action="add"))
            health_seq = [
                {"unit": "named.service", "active": True, "detail": "active"},
                {"unit": "named.service", "active": False, "detail": "inactive"},
            ]
            with patch.object(bind9, "_checkzone", return_value=dict(VALID)), patch.object(
                bind9, "_checkconf", return_value=dict(VALID)
            ), patch.object(bind9, "_reload_named", return_value="reloaded"), patch.object(
                bind9, "service_health", side_effect=health_seq
            ), self.assertRaises(ValueError):
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.apply", zone="example.com", candidate_id=preview["candidate_id"]))
            self.assertEqual(zone_file.read_text(), original)


class LongTxtTest(unittest.TestCase):
    def test_long_txt_split_into_multiple_strings_and_roundtrips(self):
        value = "x" * 300
        bind9_zone.validate_record("t", "TXT", value)
        rendered = bind9_zone.add_record("", "example.com", "t", "TXT", value)
        txt_line = [line for line in rendered.splitlines() if " TXT " in line][0]
        segments = txt_line.split("TXT ", 1)[1].split('" "')
        self.assertGreater(len(segments), 1)
        self.assertEqual(bind9_zone.parse_zone(rendered)["records"][0]["value"], value)
        with self.assertRaises(ValueError):
            bind9_zone.validate_record("t", "TXT", "x" * 5000)


class CheckzoneRobustnessTest(unittest.TestCase):
    def test_initial_zone_ok_ignores_loading_failed_line(self):
        validation = {
            "available": True,
            "valid": False,
            "message": (
                "zone test.local/IN: NS 'ns1.test.local' has no address records (A or AAAA)\n"
                "zone test.local/IN: loading from master file /tmp/x.conf failed: not found\n"
                "zone test.local/IN: not loaded due to errors."
            ),
        }
        self.assertTrue(bind9._initial_zone_validation_ok(validation))
        validation["message"] = (
            "dns_rdata_fromtext: /tmp/x.conf:5: near '@': syntax error\n"
            "zone test.local/IN: loading from master file /tmp/x.conf failed: syntax error\n"
            "zone test.local/IN: not loaded due to errors."
        )
        self.assertFalse(bind9._initial_zone_validation_ok(validation))

    def test_checkzone_message_not_truncated_at_1000(self):
        import subprocess as sp

        with tempfile.TemporaryDirectory() as d:
            settings, _zd, _conf = _settings(d)
            long_stderr = "e" * 5000
            completed = sp.CompletedProcess([], 1, "", long_stderr)
            with patch.object(bind9.shutil, "which", return_value="/usr/sbin/named-checkzone"), patch.object(
                bind9.subprocess, "run", return_value=completed
            ):
                result = bind9._checkzone(settings, "example.com", "garbage")
            self.assertGreater(len(result["message"]), 1000)


class TransactionBindValidationTest(unittest.TestCase):
    def test_bind9_content_validation_ignores_braces_in_comments(self):
        from backend.app.agent.operations import transaction

        with tempfile.TemporaryDirectory() as d:
            settings, _zd, _conf = _settings(d)
            transaction.validate_content(settings, "bind9", 'zone "a.com" { // } in comment\n type master; };\n')
            with self.assertRaises(ValueError):
                transaction.validate_content(settings, "bind9", 'zone "a.com" {\n type master;\n')


class FqdnRecordNameTest(unittest.TestCase):
    def test_validate_normalizes_in_zone_fqdn_to_relative(self):
        self.assertEqual(bind9_zone.validate_record("ns1.lab.com", "A", "192.0.2.53", "lab.com")["name"], "ns1")
        self.assertEqual(bind9_zone.validate_record("ns1.lab.com.", "A", "192.0.2.53", "lab.com")["name"], "ns1")
        self.assertEqual(bind9_zone.validate_record("lab.com", "A", "192.0.2.53", "lab.com")["name"], "@")
        self.assertEqual(bind9_zone.validate_record("other.net.", "A", "192.0.2.53", "lab.com")["name"], "other.net.")

    def test_add_glue_by_fqdn_name(self):
        content = "@ IN NS ns1.lab.com.\n"
        added = bind9_zone.add_record(content, "lab.com", "ns1.lab.com", "A", "192.0.2.53")
        self.assertIn("ns1 3600 IN A 192.0.2.53", added)

    def test_delete_by_fqdn_name(self):
        content = "@ IN NS ns1.lab.com.\nns1 IN A 192.0.2.53\n"
        deleted = bind9_zone.delete_record(content, "lab.com", "ns1.lab.com", "A")
        self.assertNotIn("192.0.2.53", deleted)


class InitialZoneTrapTest(unittest.TestCase):
    GLUE_ERROR = {
        "available": True, "valid": False,
        "message": "zone lab.com/IN: NS 'ns1.lab.com' has no address records (A or AAAA)\nzone lab.com/IN: not loaded due to errors.",
    }

    def _setup(self, base, with_glue=False):
        settings, zone_dir, _conf = _settings(base)
        glue = "ns1 IN A 192.0.2.53\n" if with_glue else ""
        (zone_dir / "lab.com.zone").write_text(
            f"$ORIGIN lab.com.\n@ IN SOA ns1.lab.com. hostmaster.lab.com. (\n 1 ; serial\n)\n@ IN NS ns1.lab.com.\n{glue}"
        )
        return settings

    def test_add_other_record_to_fresh_ns_only_zone_relaxed(self):
        with tempfile.TemporaryDirectory() as d:
            settings = self._setup(d)
            with patch.object(bind9, "_checkzone", return_value=dict(self.GLUE_ERROR)):
                preview = bind9.dispatch_bind9(
                    settings, _req("dns.bind9.zone.preview", zone="lab.com", name="www", record_type="A", value="192.0.2.10", action="add")
                )
            self.assertIn("www 3600 IN A 192.0.2.10", preview["preview"])

    def test_established_zone_not_relaxed(self):
        with tempfile.TemporaryDirectory() as d:
            settings = self._setup(d, with_glue=True)
            with patch.object(bind9, "_checkzone", return_value=dict(self.GLUE_ERROR)):
                with self.assertRaises(ValueError):
                    bind9.dispatch_bind9(
                        settings, _req("dns.bind9.zone.preview", zone="lab.com", name="www", record_type="A", value="192.0.2.10", action="add")
                    )


class RootHintZoneTest(unittest.TestCase):
    def _setup(self, base):
        settings, zone_dir, conf = _settings(base)
        hint = Path(base) / "root.hint"
        hint.write_text("; root hints\n. IN NS a.root-servers.net.\n")
        conf.write_text(
            f'zone "." {{ type hint; file "{hint}"; }};\n'
            'zone "lab.com" { type master; file "/etc/bind/zones/lab.com.zone"; };\n'
        )
        return settings, zone_dir, conf, hint

    def test_root_and_hint_zones_not_listed(self):
        with tempfile.TemporaryDirectory() as d:
            settings, _zd, _conf, _hint = self._setup(d)
            names = [z["name"] for z in bind9._list_zones(settings)]
            self.assertNotIn(".", names)
            self.assertIn("lab.com", names)

    def test_root_zone_records_and_delete_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            settings, _zd, conf, hint = self._setup(d)
            with self.assertRaises(ValueError):
                bind9._zone_records(settings, ".")
            token = bind9_zone.adoption_token("zone", ".", bind9_zone._adoption_secret(settings))
            with self.assertRaises(ValueError):
                bind9.dispatch_bind9(settings, _req("dns.bind9.zone.delete", zone=".", adoption_token=token))
            self.assertTrue(hint.is_file())
            self.assertIn('zone "."', conf.read_text())


if __name__ == "__main__":
    unittest.main()
