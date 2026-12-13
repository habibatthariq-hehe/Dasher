import hashlib
import hmac
import ipaddress
import os
import re
import secrets
from pathlib import Path
from typing import Any

SUPPORTED_TYPES = {"A", "AAAA", "CNAME", "MX", "TXT", "NS", "PTR"}
NAME_RE = re.compile(r"^(\*|[A-Za-z0-9_](?:[A-Za-z0-9_-]*[A-Za-z0-9_])?)(?:\.[A-Za-z0-9_-]+)*\.?$")
SERIAL_RE = re.compile(r"(\d+)\s*;\s*serial", re.IGNORECASE)


def valid_dns_name(name: str) -> bool:
    if not name or len(name) > 253:
        return False
    if name == "@":
        return True
    return NAME_RE.match(name) is not None


def validate_record(name: str, record_type: str, value: str, zone: str = "") -> dict:
    record_type = record_type.upper()
    if record_type not in SUPPORTED_TYPES:
        raise ValueError(f"unsupported record type: {record_type}")
    if not valid_dns_name(name):
        raise ValueError("invalid DNS name")
    value = value.strip()
    if not value:
        raise ValueError("record value is empty")
    if any(c in value for c in ("\n", "\r")) or any(c in name for c in ("\n", "\r")):
        raise ValueError("record name/value must be a single line")

    if record_type == "A":
        ipaddress.IPv4Address(value.rstrip("."))
    elif record_type == "AAAA":
        ipaddress.IPv6Address(value.rstrip("."))
    elif record_type in ("CNAME", "NS", "PTR"):
        target = value.rstrip(".")
        if not valid_dns_name(target):
            raise ValueError("invalid target name")
        zone_clean = zone.rstrip(".")
        if record_type == "CNAME" and zone_clean and (target == zone_clean or target.endswith(f".{zone_clean}")):
            raise ValueError("CNAME target must be outside the zone")
    elif record_type == "MX":
        parts = value.split()
        if len(parts) != 2 or not parts[0].isdigit() or not valid_dns_name(parts[1].rstrip(".")):
            raise ValueError("MX value must be 'priority exchange'")
    elif record_type == "TXT":
        if len(value) > 255:
            raise ValueError("TXT value too long")
        value = value.replace("\\", "\\\\").replace('"', '\\"')
    return {"name": name, "type": record_type, "value": value}


def parse_zone(content: str) -> dict[str, Any]:
    records = []
    serial = None
    origin = None
    for match in SERIAL_RE.finditer(content):
        serial = int(match.group(1))
        break
    origin_match = re.search(r"^\s*\$ORIGIN\s+(\S+)", content, re.MULTILINE)
    if origin_match:
        origin = origin_match.group(1).rstrip(".")
    for line in content.splitlines():
        stripped = line.split(";", 1)[0].strip()
        if not stripped or stripped.startswith(("$", "(", ")")):
            continue
        parts = stripped.split()
        name = parts[0]
        index = 1
        ttl = 3600
        if index < len(parts) and parts[index].isdigit():
            ttl = int(parts[index])
            index += 1
        if index < len(parts) and parts[index].upper() == "IN":
            index += 1
        if index >= len(parts):
            continue
        record_type = parts[index].upper()
        if record_type not in SUPPORTED_TYPES:
            continue
        value = " ".join(parts[index + 1:]).strip('"')
        if not value:
            continue
        records.append({"name": name, "ttl": ttl, "type": record_type, "value": value})
    return {"origin": origin, "serial": serial, "records": records}


def _next_serial(content: str) -> int:
    match = SERIAL_RE.search(content)
    if not match:
        return 1
    return int(match.group(1)) + 1


def render_zone(zone: str, records: list[dict], serial: int, previous_content: str = "", ttl: int = 3600) -> str:
    # Only $ORIGIN/$TTL are regenerated below; any other directive lines from
    # previous content (for example $INCLUDE) are dropped, never preserved.
    lines = [f"$ORIGIN {zone}.", f"$TTL {ttl}"]
    preserved_comments = [line for line in previous_content.splitlines() if line.strip().startswith(";")]
    lines.extend(preserved_comments)
    lines.append(f"@ IN SOA ns1.{zone}. hostmaster.{zone}. (")
    lines.append(f"    {serial} ; serial")
    lines.append("    604800 ; refresh")
    lines.append("    86400 ; retry")
    lines.append("    2419200 ; expire")
    lines.append("    604800 ; negative cache ttl")
    lines.append(")")
    seen = set()
    for record in records:
        key = (record["name"].lower(), record["type"], record["value"])
        if key in seen:
            raise ValueError(f"duplicate record: {record['name']} {record['type']} {record['value']}")
        seen.add(key)
        lines.append(f"{record['name']} {record.get('ttl', ttl)} IN {record['type']} {record['value']}")
    return "\n".join(lines) + "\n"


def add_record(content: str, zone: str, name: str, record_type: str, value: str, ttl: int = 3600) -> str:
    record = validate_record(name, record_type, value, zone)
    parsed = parse_zone(content)
    for existing in parsed["records"]:
        if existing["name"] == record["name"] and existing["type"] == record["type"]:
            if record_type in ("A", "AAAA", "CNAME", "NS", "PTR"):
                raise ValueError("conflicting record already exists")
    records = parsed["records"] + [{**record, "ttl": ttl}]
    return render_zone(zone, records, _next_serial(content), content)


def update_record(content: str, zone: str, name: str, record_type: str, value: str, ttl: int = 3600) -> str:
    record = validate_record(name, record_type, value, zone)
    parsed = parse_zone(content)
    found = False
    records = []
    for existing in parsed["records"]:
        if existing["name"] == name and existing["type"] == record_type:
            records.append({**record, "ttl": ttl})
            found = True
        else:
            records.append(existing)
    if not found:
        raise ValueError("record not found")
    return render_zone(zone, records, _next_serial(content), content)


def delete_record(content: str, zone: str, name: str, record_type: str) -> str:
    parsed = parse_zone(content)
    records = [r for r in parsed["records"] if not (r["name"] == name and r["type"] == record_type)]
    if len(records) == len(parsed["records"]):
        raise ValueError("record not found")
    return render_zone(zone, records, _next_serial(content), content)


def reverse_zone_name(network: str) -> str:
    net = ipaddress.ip_network(network, strict=False)
    if net.version != 4:
        raise ValueError("reverse zone generation supports IPv4 only")
    octets = str(net.network_address).split(".")[: net.prefixlen // 8]
    return ".".join(reversed(octets)) + ".in-addr.arpa"


def _adoption_secret(settings: Any) -> bytes:
    """Load (creating on first use) the agent-local HMAC secret for adoption tokens."""
    path = Path(settings.backup_dir).parent / "adoption-secret.key"
    try:
        existing = path.read_bytes()
        if len(existing) >= 16:
            return existing
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    secret = secrets.token_bytes(32)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_bytes()
    with os.fdopen(descriptor, "wb") as handle:
        handle.write(secret)
    return secret


def adoption_token(action: str, target: str, secret: bytes) -> str:
    """Confirmation token an operator must supply for destructive changes.

    Derived with HMAC from the agent-local secret, so the value cannot be
    computed from public inputs alone.
    """
    payload = f"dasher:bind9:{action}:{target}".encode("utf-8")
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()[:32]


def verify_adoption(action: str, target: str, token: str, secret: bytes) -> None:
    if not token or not hmac.compare_digest(
        token.encode(), adoption_token(action, target, secret).encode()
    ):
        raise ValueError("invalid adoption token; explicit confirmation required")
