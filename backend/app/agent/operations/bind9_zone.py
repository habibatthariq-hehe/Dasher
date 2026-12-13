import hashlib
import hmac
import ipaddress
import os
import re
import secrets
import time
from pathlib import Path
from typing import Any

try:
    import fcntl
except ImportError:  # pragma: no cover - non-Unix fallback
    fcntl = None

SUPPORTED_TYPES = {"A", "AAAA", "CNAME", "MX", "TXT", "NS", "PTR"}
NAME_RE = re.compile(r"^(\*|[A-Za-z0-9_](?:[A-Za-z0-9_-]*[A-Za-z0-9_])?)(?:\.[A-Za-z0-9_-]+)*\.?$")
SERIAL_RE = re.compile(r"(\d+)\s*;\s*serial", re.IGNORECASE)
ADOPTION_TOKEN_MAX_AGE_SECONDS = 1800
_TTL_UNITS = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}
_LABEL_RE = re.compile(r"[A-Za-z0-9_-]+")


def valid_dns_name(name: str) -> bool:
    if not name or name == "@":
        return name == "@"
    core = name[:-1] if name.endswith(".") else name
    if not core or len(core) > 253:
        return False
    labels = core.split(".")
    for index, label in enumerate(labels):
        if label == "*":
            if index != 0:
                return False
            continue
        if not 1 <= len(label) <= 63:
            return False
        if label.startswith("-") or label.endswith("-"):
            return False
        if _LABEL_RE.fullmatch(label) is None:
            return False
    return True


def _require_absolute_target(value: str) -> str:
    if value == "@":
        raise ValueError("target must be a fully-qualified domain name, not '@'")
    if not value.endswith(".") or value.endswith(".."):
        raise ValueError("target must be a fully-qualified domain name ending with '.'")
    if not valid_dns_name(value):
        raise ValueError("invalid target name")
    return value


def _normalize_record_name(name: str, zone: str) -> str:
    if not zone:
        return name
    zone_clean = zone.strip().rstrip(".")
    core = name[:-1] if name.endswith(".") else name
    if core.lower() == zone_clean.lower():
        return "@"
    suffix = f".{zone_clean}"
    if core.lower().endswith(suffix.lower()):
        return core[: len(core) - len(suffix)]
    return name


def validate_record(name: str, record_type: str, value: str, zone: str = "") -> dict:
    record_type = record_type.strip().upper()
    if record_type not in SUPPORTED_TYPES:
        raise ValueError(f"unsupported record type: {record_type}")
    if not valid_dns_name(name):
        raise ValueError("invalid DNS name")
    name = _normalize_record_name(name, zone)
    value = value.strip()
    if not value:
        raise ValueError("record value is empty")
    if any(c in value for c in ("\n", "\r")) or any(c in name for c in ("\n", "\r")):
        raise ValueError("record name/value must be a single line")

    if record_type == "A":
        value = str(ipaddress.IPv4Address(value))
    elif record_type == "AAAA":
        value = str(ipaddress.IPv6Address(value))
    elif record_type in ("CNAME", "NS", "PTR"):
        value = _require_absolute_target(value)
        zone_clean = zone.strip().rstrip(".").lower()
        target_clean = value.rstrip(".").lower()
        if record_type == "CNAME" and zone_clean and (target_clean == zone_clean or target_clean.endswith(f".{zone_clean}")):
            raise ValueError("CNAME target must be outside the zone")
    elif record_type == "MX":
        parts = value.split()
        if len(parts) != 2 or not parts[0].isdigit():
            raise ValueError("MX value must be 'priority exchange'")
        priority = int(parts[0])
        if priority > 65535:
            raise ValueError("MX priority must be between 0 and 65535")
        exchange = _require_absolute_target(parts[1])
        value = f"{priority} {exchange}"
    elif record_type == "TXT":
        if len(value.encode("utf-8")) > 4096:
            raise ValueError("TXT value too long")
    return {"name": name, "type": record_type, "value": value}


def _strip_comment(line: str) -> str:
    in_quote = False
    escaped = False
    for index, char in enumerate(line):
        if escaped:
            escaped = False
            continue
        if in_quote and char == "\\":
            escaped = True
        elif char == '"':
            in_quote = not in_quote
        elif char == ";" and not in_quote:
            return line[:index]
    return line


def _paren_depth(text: str) -> int:
    depth = 0
    in_quote = False
    escaped = False
    for char in text:
        if escaped:
            escaped = False
            continue
        if in_quote and char == "\\":
            escaped = True
        elif char == '"':
            in_quote = not in_quote
        elif not in_quote and char == "(":
            depth += 1
        elif not in_quote and char == ")":
            depth -= 1
    return depth


def _logical_lines(content: str) -> list[tuple[str, bool]]:
    lines: list[tuple[str, bool]] = []
    buffer = ""
    indented = False
    for raw in content.splitlines():
        stripped = _strip_comment(raw)
        if not buffer:
            indented = bool(raw[:1] in (" ", "\t"))
        buffer = f"{buffer} {stripped}".strip()
        if _paren_depth(buffer) > 0:
            continue
        lines.append((buffer, indented))
        buffer = ""
    if buffer:
        lines.append((buffer, indented))
    return lines


_TOKEN_RE = re.compile(r'"(?:\\.|[^"\\])*"|\S+')


def _tokens(text: str) -> list[tuple[str, int]]:
    return [(match.group(0), match.start()) for match in _TOKEN_RE.finditer(text)]


def _parse_ttl_value(token: str) -> int | None:
    match = re.fullmatch(r"(\d+)([smhdwSMHDW]?)", token)
    if not match:
        return None
    return int(match.group(1)) * _TTL_UNITS.get(match.group(2).lower(), 1)


def _parse_soa(content: str) -> dict[str, Any] | None:
    plain = "\n".join(_strip_comment(line) for line in content.splitlines())
    match = re.search(r"\bSOA\b", plain, re.IGNORECASE)
    if not match:
        return None
    # Tokenize with parentheses as separate tokens so field collection stops
    # at the closing paren instead of bleeding into the next record.
    raw_tokens = re.findall(r'\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+', plain[match.end():])
    tokens: list[str] = []
    saw_open = False
    for token in raw_tokens:
        if token == "(":
            saw_open = True
            continue
        if token == ")":
            break
        tokens.append(token)
        if not saw_open and len(tokens) >= 7:
            break
    if len(tokens) < 3:
        return None
    defaults = ["604800", "86400", "2419200", "604800"]
    tokens += defaults[len(tokens) - 3 :]
    mname, rname, serial_raw, refresh, retry, expire, minimum = tokens[:7]
    try:
        serial = int(serial_raw)
    except ValueError:
        serial = None
    return {
        "mname": mname,
        "rname": rname,
        "serial": serial,
        "refresh": refresh,
        "retry": retry,
        "expire": expire,
        "minimum": minimum,
    }


def _relative_name(name: str, current_origin: str | None, zone_origin: str | None) -> str:
    if not zone_origin:
        return name
    if name == "@":
        fqdn = current_origin or zone_origin
    elif name.endswith("."):
        fqdn = name[:-1]
    else:
        fqdn = f"{name}.{current_origin}" if current_origin else name
    if fqdn == zone_origin:
        return "@"
    if fqdn.endswith(f".{zone_origin}"):
        return fqdn[: -(len(zone_origin) + 1)]
    return f"{fqdn}."


def _txt_value(rdata: str) -> str:
    parts: list[str] = []
    for token, _pos in _tokens(rdata):
        if len(token) >= 2 and token.startswith('"') and token.endswith('"'):
            inner = token[1:-1]
            parts.append(inner.replace('\\"', '"').replace("\\\\", "\\"))
        else:
            parts.append(token)
    return "".join(parts)


def _escape_txt(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _render_txt_value(value: str) -> str:
    # A DNS character-string holds at most 255 octets; split long values into
    # several quoted strings (queries concatenate them back together).
    chunks: list[str] = []
    current: list[str] = []
    current_bytes = 0
    for char in value:
        char_bytes = len(char.encode("utf-8"))
        if current and current_bytes + char_bytes > 255:
            chunks.append("".join(current))
            current = []
            current_bytes = 0
        current.append(char)
        current_bytes += char_bytes
    chunks.append("".join(current))
    return " ".join(f'"{_escape_txt(chunk)}"' for chunk in chunks)


def _value_key(record_type: str, value: str) -> str:
    rtype = record_type.upper()
    try:
        if rtype == "A":
            return str(ipaddress.IPv4Address(value.strip().rstrip(".")))
        if rtype == "AAAA":
            return str(ipaddress.IPv6Address(value.strip().rstrip(".")))
    except ValueError:
        return value.strip()
    if rtype == "MX":
        parts = value.split()
        if len(parts) == 2 and parts[0].isdigit():
            return f"{int(parts[0])} {parts[1].rstrip('.').lower()}"
    if rtype in ("CNAME", "NS", "PTR"):
        return value.strip().rstrip(".").lower()
    return value.strip()


def _name_key(name: str) -> str:
    return name.strip().rstrip(".").lower()


def parse_zone(content: str) -> dict[str, Any]:
    records: list[dict[str, Any]] = []
    default_ttl = 3600
    zone_origin: str | None = None
    current_origin: str | None = None
    previous_name: str | None = None
    soa = _parse_soa(content)
    serial = soa["serial"] if soa else None
    if serial is None:
        match = SERIAL_RE.search(content)
        serial = int(match.group(1)) if match else None

    for text, indented in _logical_lines(content):
        if not text:
            continue
        tokens = _tokens(text)
        if not tokens:
            continue
        first = tokens[0][0]
        if first.startswith("$"):
            directive = first.upper()
            if directive == "$ORIGIN" and len(tokens) > 1:
                current_origin = tokens[1][0].rstrip(".")
                if zone_origin is None:
                    zone_origin = current_origin
            elif directive == "$TTL" and len(tokens) > 1:
                parsed_ttl = _parse_ttl_value(tokens[1][0])
                if parsed_ttl is not None:
                    default_ttl = parsed_ttl
            continue

        index = 0
        owner_from_previous = indented and previous_name is not None
        if owner_from_previous and (
            first.upper() == "IN" or _parse_ttl_value(first) is not None or first.upper().isalpha()
        ):
            name = previous_name
        else:
            name = first.strip('"')
            index = 1
        ttl = default_ttl
        while index < len(tokens):
            token = tokens[index][0]
            if token.upper() == "IN":
                index += 1
                continue
            parsed_ttl = _parse_ttl_value(token)
            if parsed_ttl is not None and not (owner_from_previous and index == 0 and token.isdigit() and False):
                ttl = parsed_ttl
                index += 1
                continue
            break
        if index >= len(tokens):
            continue
        record_type = tokens[index][0].upper()
        if not record_type.isalpha():
            continue
        rdata_start = tokens[index + 1][1] if index + 1 < len(tokens) else len(text)
        rdata = text[rdata_start:].strip()
        stored_name = _relative_name(name, current_origin, zone_origin)
        if record_type == "SOA":
            previous_name = stored_name
            continue
        if not rdata:
            continue
        value = _txt_value(rdata) if record_type == "TXT" else rdata
        if not value:
            continue
        records.append({"name": stored_name, "ttl": ttl, "type": record_type, "value": value})
        previous_name = stored_name
    return {"origin": zone_origin, "serial": serial, "records": records, "default_ttl": default_ttl, "soa": soa}


def _next_serial(content: str) -> int:
    serial = parse_zone(content)["serial"]
    return serial + 1 if serial is not None else 1


def render_zone(zone: str, records: list[dict], serial: int, previous_content: str = "", ttl: int = 3600) -> str:
    # Only $ORIGIN/$TTL are regenerated below; any other directive lines from
    # previous content (for example $INCLUDE) are dropped, never preserved.
    zone_clean = zone.rstrip(".")
    previous = parse_zone(previous_content) if previous_content else {}
    soa = previous.get("soa") or {}
    lines = [f"$ORIGIN {zone_clean}.", f"$TTL {ttl}"]
    preserved_comments = [line for line in previous_content.splitlines() if line.strip().startswith(";")]
    lines.extend(preserved_comments)
    mname = soa.get("mname") or f"ns1.{zone_clean}."
    rname = soa.get("rname") or f"hostmaster.{zone_clean}."
    lines.append(f"@ IN SOA {mname} {rname} (")
    lines.append(f"    {serial} ; serial")
    lines.append(f"    {soa.get('refresh', '604800')} ; refresh")
    lines.append(f"    {soa.get('retry', '86400')} ; retry")
    lines.append(f"    {soa.get('expire', '2419200')} ; expire")
    lines.append(f"    {soa.get('minimum', '604800')} ; negative cache ttl")
    lines.append(")")
    seen = set()
    for record in records:
        rtype = str(record["type"]).upper()
        key = (_name_key(str(record["name"])), rtype, _value_key(rtype, str(record["value"])))
        if key in seen:
            raise ValueError(f"duplicate record: {record['name']} {record['type']} {record['value']}")
        seen.add(key)
        value = _render_txt_value(str(record["value"])) if rtype == "TXT" else str(record["value"])
        lines.append(f"{record['name']} {record.get('ttl', ttl)} IN {rtype} {value}")
    return "\n".join(lines) + "\n"


def _render_ttl(content: str, ttl: int) -> int:
    if not content.strip():
        return ttl
    parsed = parse_zone(content)
    return int(parsed.get("default_ttl") or ttl)


def add_record(content: str, zone: str, name: str, record_type: str, value: str, ttl: int = 3600) -> str:
    record = validate_record(name, record_type, value, zone)
    parsed = parse_zone(content)
    key_name = _name_key(record["name"])
    rtype = record["type"]
    if key_name == "@" and rtype == "CNAME":
        raise ValueError("conflicting record already exists")
    for existing in parsed["records"]:
        if _name_key(existing["name"]) != key_name:
            continue
        etype = str(existing["type"]).upper()
        if rtype == "CNAME" or etype == "CNAME":
            raise ValueError("conflicting record already exists")
        if etype == rtype:
            if _value_key(rtype, existing["value"]) == _value_key(rtype, record["value"]):
                raise ValueError("conflicting record already exists")
            if rtype in ("PTR",):
                raise ValueError("conflicting record already exists")
    records = parsed["records"] + [{**record, "ttl": ttl}]
    return render_zone(zone, records, _next_serial(content), content, ttl=_render_ttl(content, ttl))


def update_record(content: str, zone: str, name: str, record_type: str, value: str, ttl: int = 3600, old_value: str = "") -> str:
    record = validate_record(name, record_type, value, zone)
    parsed = parse_zone(content)
    matches = [
        idx
        for idx, existing in enumerate(parsed["records"])
        if _name_key(existing["name"]) == _name_key(record["name"])
        and str(existing["type"]).upper() == record["type"]
        and (not old_value or _value_key(record["type"], existing["value"]) == _value_key(record["type"], old_value))
    ]
    if not matches:
        raise ValueError("record not found")
    if len(matches) > 1:
        raise ValueError("multiple records match name and type; specify old_value to update one")
    records = list(parsed["records"])
    records[matches[0]] = {**record, "ttl": ttl}
    return render_zone(zone, records, _next_serial(content), content, ttl=_render_ttl(content, ttl))


def delete_record(content: str, zone: str, name: str, record_type: str, value: str = "") -> str:
    rtype = record_type.strip().upper()
    if rtype not in SUPPORTED_TYPES:
        raise ValueError(f"unsupported record type: {rtype}")
    parsed = parse_zone(content)
    normalized_name = _normalize_record_name(name, zone)
    matches = [
        idx
        for idx, existing in enumerate(parsed["records"])
        if _name_key(existing["name"]) == _name_key(normalized_name)
        and str(existing["type"]).upper() == rtype
        and (not value or _value_key(rtype, existing["value"]) == _value_key(rtype, value))
    ]
    if not matches:
        raise ValueError("record not found")
    if len(matches) > 1 and not value:
        raise ValueError("multiple records match name and type; specify value to delete one")
    doomed = set(matches)
    records = [record for idx, record in enumerate(parsed["records"]) if idx not in doomed]
    return render_zone(zone, records, _next_serial(content), content, ttl=_render_ttl(content, 3600))


def reverse_zone_name(network: str) -> str:
    net = ipaddress.ip_network(network, strict=True)
    if net.prefixlen == 0:
        raise ValueError("reverse zone generation requires a non-empty network")
    if net.version == 4:
        octets = str(net.network_address).split(".")
        if net.prefixlen % 8 != 0:
            # RFC 2317 delegated sub-zone inside the parent octet zone, named
            # with the subnet octet and prefix length (e.g. 128-25.…). The
            # parent zone still needs NS delegation records for it.
            boundary = net.prefixlen // 8
            parent = ".".join(reversed(octets[:boundary]))
            label = f"{octets[boundary]}-{net.prefixlen}"
            return f"{label}.{parent}.in-addr.arpa" if parent else f"{label}.in-addr.arpa"
        return ".".join(reversed(octets[: net.prefixlen // 8])) + ".in-addr.arpa"
    if net.prefixlen % 4 != 0:
        raise ValueError("reverse zone generation supports nibble-aligned IPv6 prefixes only")
    nibbles = net.network_address.exploded.replace(":", "")[: net.prefixlen // 4]
    return ".".join(reversed(nibbles)) + ".ip6.arpa"


def _adoption_secret(settings: Any) -> bytes:
    """Load (creating on first use) the agent-local HMAC secret for adoption tokens."""
    path = Path(settings.backup_dir).parent / "adoption-secret.key"
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if fcntl is not None:
            fcntl.flock(descriptor, fcntl.LOCK_EX)
        size = os.fstat(descriptor).st_size
        if size >= 16:
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
            os.lseek(descriptor, 0, os.SEEK_SET)
            return os.read(descriptor, size)
        # Short/corrupt pre-existing file: regenerate rather than trust weak material.
        secret = secrets.token_bytes(32)
        os.ftruncate(descriptor, 0)
        os.lseek(descriptor, 0, os.SEEK_SET)
        written = 0
        while written < len(secret):
            written += os.write(descriptor, secret[written:])
        os.fsync(descriptor)
        return secret
    finally:
        os.close(descriptor)


def adoption_token(action: str, target: str, secret: bytes, issued_at: int | None = None) -> str:
    """Confirmation token an operator must supply for destructive changes.

    Derived with HMAC from the agent-local secret, so the value cannot be
    computed from public inputs alone. Tokens carry their issue time and
    expire after ``ADOPTION_TOKEN_MAX_AGE_SECONDS``.
    """
    timestamp = int(time.time()) if issued_at is None else int(issued_at)
    payload = f"dasher:bind9:{action}:{target}:{timestamp}".encode("utf-8")
    digest = hmac.new(secret, payload, hashlib.sha256).hexdigest()[:32]
    return f"{timestamp}:{digest}"


def verify_adoption(action: str, target: str, token: str, secret: bytes) -> None:
    if not token or ":" not in token:
        raise ValueError("invalid adoption token; explicit confirmation required")
    timestamp_raw, _digest = token.split(":", 1)
    try:
        timestamp = int(timestamp_raw)
    except ValueError as exc:
        raise ValueError("invalid adoption token; explicit confirmation required") from exc
    now = int(time.time())
    if timestamp > now + 300 or now - timestamp > ADOPTION_TOKEN_MAX_AGE_SECONDS:
        raise ValueError("adoption token expired; fetch a new token and retry")
    expected = adoption_token(action, target, secret, issued_at=timestamp)
    if not hmac.compare_digest(token.encode(), expected.encode()):
        raise ValueError("invalid adoption token; explicit confirmation required")
