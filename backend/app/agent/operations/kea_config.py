import csv
import ipaddress
import json
import zlib
from itertools import islice
from typing import Any

RESERVED_PERCENT = 0.10
MIN_RESERVED = 1


def calculate_subnet(value: str) -> dict[str, Any]:
    network = ipaddress.ip_network(value, strict=False)
    if network.version == 4:
        if network.prefixlen > 30:
            raise ValueError("network is too small (minimum /30)")
    elif network.version == 6:
        if network.prefixlen > 126:
            raise ValueError("network is too small (minimum /126)")
    else:
        raise ValueError("unsupported IP version")
    total = network.num_addresses
    usable_sample = list(islice(network.hosts(), 1_000_000))
    usable_count = total - 2 if network.version == 4 and total >= 2 else (total if network.version == 6 else max(total - 1, 0))
    reserved = max(MIN_RESERVED, int(usable_count * RESERVED_PERCENT)) if usable_count else 0
    reserved = min(reserved, len(usable_sample))
    usable = usable_sample
    pool_start = usable[reserved] if len(usable) > reserved else (usable[0] if usable else (network[1] if network.version == 4 and total > 2 else network.network_address))
    pool_end = (
        usable[-1] if len(usable) < 1_000_000 else (network[-1] if network.version == 4 else network.network_address + (1 << (128 - network.prefixlen)) - 1)
    )
    return {
        "family": f"ipv{network.version}",
        "network": str(network.network_address),
        "netmask": str(network.netmask),
        "broadcast": str(network.broadcast_address) if network.version == 4 else None,
        "prefixlen": network.prefixlen,
        "total_addresses": total,
        "usable_addresses": usable_count,
        "first_host": str(usable[0]) if usable else None,
        "last_host": str(pool_end),
        "suggested_pool": f"{pool_start}-{pool_end}",
        "gateway_suggestion": str(usable[0]) if usable else None,
    }


def parse_pool(pool: str, network: str) -> dict[str, str]:
    net = ipaddress.ip_network(network, strict=False)
    if "-" in pool:
        first, last = (part.strip() for part in pool.split("-", 1))
    else:
        first = last = pool.strip()
    start = ipaddress.ip_address(first)
    end = ipaddress.ip_address(last)
    if start.version != net.version or end.version != net.version:
        raise ValueError("pool address family must match subnet")
    if start not in net or end not in net:
        raise ValueError("pool addresses must be inside the subnet")
    if int(start) > int(end):
        raise ValueError("pool start must not exceed pool end")
    return {"first": str(start), "last": str(end)}


def _strip_comments(content: str) -> str:
    output: list[str] = []
    index = 0
    in_string = False
    escaped = False
    while index < len(content):
        char = content[index]
        if in_string:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue
        if char == '"':
            in_string = True
            output.append(char)
            index += 1
            continue
        if char == "/" and index + 1 < len(content):
            following = content[index + 1]
            if following == "/":
                while index < len(content) and content[index] not in "\r\n":
                    index += 1
                continue
            if following == "*":
                end = content.find("*/", index + 2)
                index = len(content) if end == -1 else end + 2
                continue
        output.append(char)
        index += 1
    return "".join(output)


def _normalize_json(content: str) -> str:
    cleaned = _strip_comments(content)
    output: list[str] = []
    index = 0
    in_string = False
    escaped = False
    while index < len(cleaned):
        char = cleaned[index]
        if in_string:
            output.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            index += 1
            continue
        if char == '"':
            in_string = True
            output.append(char)
            index += 1
            continue
        if char == ",":
            next_index = index + 1
            while next_index < len(cleaned) and cleaned[next_index].isspace():
                next_index += 1
            if next_index < len(cleaned) and cleaned[next_index] in "}]":
                index += 1
                continue
        output.append(char)
        index += 1
    return "".join(output)


def parse_json(content: str) -> dict[str, Any]:
    parsed = json.loads(_normalize_json(content))
    if not isinstance(parsed, dict):
        raise ValueError("Kea configuration must be a JSON object")
    return parsed


def _section(config: dict[str, Any], family: int) -> tuple[dict[str, Any], str]:
    dhcp_key = "Dhcp4" if family == 4 else "Dhcp6"
    subnet_key = "subnet4" if family == 4 else "subnet6"
    return config.setdefault(dhcp_key, {}), subnet_key


def list_subnets(content: str, family: int = 4) -> list[dict[str, Any]]:
    config = parse_json(content)
    _, subnet_key = _section(config, family)
    return [candidate for candidate in config.get("Dhcp4" if family == 4 else "Dhcp6", {}).get(subnet_key, []) if isinstance(candidate, dict)]


def _prefix_pool(prefix_delegation: dict[str, Any]) -> dict[str, Any]:
    network = ipaddress.ip_network(str(prefix_delegation.get("prefix", "")), strict=False)
    if network.version != 6:
        raise ValueError("prefix delegation requires an IPv6 prefix")
    prefix_len = int(prefix_delegation.get("prefix_len", prefix_delegation.get("prefix-len", network.prefixlen)))
    delegated_len = int(prefix_delegation.get("delegated_len", prefix_delegation.get("delegated-len", prefix_len + 8)))
    if not 0 < prefix_len <= 128 or not prefix_len < delegated_len <= 128:
        raise ValueError("invalid prefix delegation lengths")
    return {"prefix": str(network), "prefix-len": prefix_len, "delegated-len": delegated_len}


def _subnet_entry(
    subnet: str,
    pool: str | None,
    options: dict[str, Any] | None,
    family: int = 4,
    prefix_delegation: dict[str, Any] | None = None,
) -> dict[str, Any]:
    entry: dict[str, Any] = {"subnet": subnet}
    if prefix_delegation:
        if family != 6:
            raise ValueError("prefix delegation is only supported for DHCPv6")
        entry["pd-pools"] = [_prefix_pool(prefix_delegation)]
    if pool:
        parsed = parse_pool(pool, subnet)
        entry["pools"] = [{"pool": f"{parsed['first']}-{parsed['last']}"}]
    if options:
        option_data: list[dict[str, str]] = []
        routers = options.get("routers")
        dns_servers = options.get("dns_servers")
        domain = options.get("domain_name")
        if routers:
            if isinstance(routers, str):
                routers = [routers]
            option_data.append({"name": "routers" if family == 4 else "dns-servers", "data": ",".join(str(value) for value in routers)})
        if family == 6 and dns_servers and routers:
            option_data[-1]["name"] = "dns-servers"
            option_data.append({"name": "domain-name-servers", "data": ",".join(str(value) for value in (dns_servers if isinstance(dns_servers, list) else [dns_servers]))})
            dns_servers = None
        if dns_servers:
            if isinstance(dns_servers, str):
                dns_servers = [dns_servers]
            option_data.append({"name": "domain-name-servers" if family == 4 else "dns-servers", "data": ",".join(str(value) for value in dns_servers)})
        if domain:
            option_data.append({"name": "domain-name", "data": str(domain)})
        if option_data:
            entry["option-data"] = option_data
    return entry


def _assign_subnet_id(entry: dict[str, Any], subnets: list[Any], subnet: str, family: int) -> None:
    used = {item.get("id") for item in subnets if isinstance(item, dict)}
    identifier = zlib.crc32(f"{family}:{subnet}".encode("utf-8")) % (2**32 - 2) + 1
    while identifier in used:
        identifier = identifier % (2**32 - 2) + 1
    entry["id"] = identifier


def mutate_config(
    content: str,
    action: str,
    subnet: str | None = None,
    pool: str | None = None,
    options: dict[str, Any] | None = None,
    original_subnet: str | None = None,
    reservation: dict[str, str] | None = None,
    family: int = 4,
    prefix_delegation: dict[str, Any] | None = None,
) -> str:
    config = parse_json(content)
    section, subnet_key = _section(config, family)
    subnets = section.setdefault(subnet_key, [])
    calculation = calculate_subnet(subnet or original_subnet or "")
    if calculation["family"] != f"ipv{family}":
        raise ValueError("subnet address family does not match requested family")

    def find(candidate_subnet: str) -> dict[str, Any] | None:
        return next((c for c in subnets if isinstance(c, dict) and c.get("subnet") == candidate_subnet), None)

    if action == "create":
        if find(subnet or ""):
            raise ValueError("subnet already exists")
        created = _subnet_entry(subnet or "", pool, options, family, prefix_delegation)
        _assign_subnet_id(created, subnets, subnet or "", family)
        subnets.append(created)
    elif action == "update":
        target = find(original_subnet or subnet or "")
        if target is None:
            raise ValueError("subnet not found")
        managed_keys = {"subnet", "pools", "option-data", "pd-pools"}
        updated = _subnet_entry(subnet or original_subnet or "", pool, options, family, prefix_delegation)
        old_subnet = target.get("subnet")
        for key in list(target.keys()):
            if key in managed_keys:
                del target[key]
        target.update(updated)
        if target.get("id") is None:
            _assign_subnet_id(target, subnets, subnet or original_subnet or "", family)
        if old_subnet and old_subnet != target.get("subnet"):
            target["previous-subnet"] = old_subnet
    elif action == "delete":
        target = find(subnet or original_subnet or "")
        if target is None:
            raise ValueError("subnet not found")
        subnets.remove(target)
    elif action == "reservation":
        if not reservation:
            raise ValueError("reservation data is required")
        address = reservation.get("ip_address", "")
        parsed_address = ipaddress.ip_address(address)
        if parsed_address.version != family:
            raise ValueError("reservation address family does not match subnet")
        target = find(subnet or "")
        if target is None:
            raise ValueError("subnet not found")
        reservations = target.setdefault("reservations", [])
        if family == 4:
            hardware = reservation.get("hw_address", "")
            if not _valid_mac(hardware):
                raise ValueError("invalid hardware address")
            if any(item.get("ip-address") == address or item.get("hw-address") == hardware for item in reservations):
                raise ValueError("reservation already exists")
            reservations.append({"hw-address": hardware, "ip-address": address})
        else:
            duid = reservation.get("duid", "")
            if not duid or ":" not in duid:
                raise ValueError("invalid DUID (expected hex pairs separated by colons)")
            if any(item.get("ip-address") == address or item.get("duid") == duid for item in reservations):
                raise ValueError("reservation already exists")
            reservations.append({"duid": duid, "ip-address": address})
    else:
        raise ValueError("unknown mutation action")

    return json.dumps(config, indent=2, sort_keys=False) + "\n"


def _valid_mac(value: str) -> bool:
    parts = value.replace("-", ":").split(":")
    return len(parts) == 6 and all(len(part) == 2 and all(char in "0123456789abcdefABCDEF" for char in part) for part in parts)


def list_leases(lease_file: str) -> list[dict[str, Any]]:
    try:
        with open(lease_file, encoding="utf-8", newline="") as handle:
            text = handle.read()
    except OSError:
        return []
    lines = text.splitlines()
    if lines and lines[0].lstrip().startswith("address,"):
        leases: list[dict[str, Any]] = []
        for row in csv.DictReader(lines):
            address = (row.get("address") or "").strip()
            if not address:
                continue
            entry: dict[str, Any] = {"address": address}
            if row.get("hwaddr"):
                entry["hwaddr"] = row["hwaddr"].strip()
            if row.get("duid"):
                entry["duid"] = row["duid"].strip()
            if row.get("hostname"):
                entry["hostname"] = row["hostname"].strip()
            if row.get("state") is not None and row["state"] != "":
                entry["state"] = row["state"].strip()
            leases.append(entry)
        return leases

    leases = []
    current: dict[str, Any] = {}
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("lease "):
            current = {"address": stripped.split()[1]}
        elif stripped.startswith("hwaddr ") and current:
            current["hwaddr"] = stripped.split(None, 1)[1].rstrip(";")
        elif stripped == "}" and current:
            leases.append(current)
            current = {}
    return leases
