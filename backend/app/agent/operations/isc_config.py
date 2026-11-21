import ipaddress
import re
from typing import Any

SUBNET_RE = re.compile(r"^\s*subnet\s+(\S+)\s+netmask\s+(\S+)\s*\{", re.MULTILINE)
SUBNET6_RE = re.compile(r"^\s*subnet6\s+(\S+)\s*\{", re.MULTILINE)
POOL_RE = re.compile(r"^\s*pool\s*\{", re.MULTILINE)
RANGE_RE = re.compile(r"^\s*range\s+(.+?);", re.MULTILINE)


def _calculate(value: str, family: int) -> dict[str, Any]:
    network = ipaddress.ip_network(value, strict=False)
    if network.version != family:
        raise ValueError("subnet address family does not match requested family")
    if family == 4 and network.prefixlen > 30:
        raise ValueError("network is too small (minimum /30)")
    if family == 6 and network.prefixlen > 126:
        raise ValueError("network is too small (minimum /126)")
    total = network.num_addresses
    usable_count = total - 2 if family == 4 and total >= 2 else total
    usable = list(network.hosts())[:1] if family == 4 and total > 2 else []
    first = str(usable[0]) if usable else (str(network.network_address) if family == 6 else None)
    last = str(network.broadcast_address - 1) if family == 4 else str(network.network_address + (1 << (128 - network.prefixlen)) - 1)
    reserved = max(1, int(usable_count * 0.1))
    pool_start = str(network.network_address + reserved) if family == 4 else str(network.network_address + reserved)
    return {
        "family": f"ipv{family}",
        "network": str(network.network_address),
        "netmask": str(network.netmask) if family == 4 else None,
        "prefixlen": network.prefixlen,
        "total_addresses": total,
        "usable_addresses": usable_count,
        "first_host": first,
        "last_host": last,
        "suggested_pool": f"{pool_start}-{last}",
        "gateway_suggestion": first,
    }


def calculate_subnet(value: str, family: int = 4) -> dict[str, Any]:
    return _calculate(value, family)


def list_subnets(content: str, family: int = 4) -> list[dict[str, Any]]:
    pattern = SUBNET_RE if family == 4 else SUBNET6_RE
    result = []
    for match in pattern.finditer(content):
        subnet = match.group(1)
        if family == 4 and not _valid_v4_subnet(subnet, match.group(2)):
            continue
        if family == 6:
            try:
                if ipaddress.ip_network(subnet, strict=False).version != 6:
                    continue
            except ValueError:
                continue
        result.append({"subnet": subnet, "netmask": match.group(2) if family == 4 else None, "line": content[:match.start()].count("\n") + 1})
    return result


def _valid_v4_subnet(subnet: str, netmask: str) -> bool:
    try:
        network = ipaddress.ip_network(f"{subnet}/{netmask}", strict=False)
        return network.version == 4
    except ValueError:
        return False


def _find_block(content: str, subnet: str, family: int) -> tuple[int, int] | None:
    if family == 4:
        pattern = re.compile(rf"^\s*subnet\s+{re.escape(subnet)}\s+netmask\s+\S+\s*\{{", re.MULTILINE)
    else:
        pattern = re.compile(rf"^\s*subnet6\s+{re.escape(subnet)}\s*\{{", re.MULTILINE)
    match = pattern.search(content)
    if not match:
        return None
    start = match.start()
    depth = 0
    for index in range(match.end() - 1, len(content)):
        if content[index] == "{":
            depth += 1
        elif content[index] == "}":
            depth -= 1
            if depth == 0:
                return start, index + 1
    return None


def add_subnet(content: str, subnet: str, pool: str | None, family: int, options: dict[str, Any] | None = None) -> str:
    calculation = calculate_subnet(subnet, family)
    if _find_block(content, subnet, family):
        raise ValueError("subnet already exists")
    header = f"subnet {calculation['network']} netmask {calculation['netmask']} {{" if family == 4 else f"subnet6 {calculation['network']}/{calculation['prefixlen']} {{"
    lines = [header]
    if pool:
        first, last = _parse_pool_bounds(pool, subnet, family)
        lines.append(f"  range {first} {last};")
    if options:
        routers = options.get("routers")
        dns = options.get("dns_servers")
        domain = options.get("domain_name")
        if routers:
            values = routers if isinstance(routers, list) else [routers]
            lines.append(f"  option routers {', '.join(str(v) for v in values)};" if family == 4 else f"  option dhcp6.name-servers {', '.join(str(v) for v in values)};")
        if dns:
            values = dns if isinstance(dns, list) else [dns]
            lines.append(f"  option domain-name-servers {', '.join(str(v) for v in values)};")
        if domain:
            lines.append(f'  option domain-name "{domain}";')
    lines.append("}")
    block = "\n".join(lines) + "\n"
    return content.rstrip() + "\n\n" + block


def delete_subnet(content: str, subnet: str, family: int) -> str:
    block = _find_block(content, subnet, family)
    if block is None:
        raise ValueError("subnet not found")
    start, end = block
    return content[:start].rstrip() + "\n" + content[end:].lstrip("\n")


def _parse_pool_bounds(pool: str, subnet: str, family: int) -> tuple[str, str]:
    if "-" in pool:
        first, last = (part.strip() for part in pool.split("-", 1))
    else:
        first = last = pool.strip()
    lo = ipaddress.ip_address(first)
    hi = ipaddress.ip_address(last)
    network = ipaddress.ip_network(subnet, strict=False)
    if lo.version != family or hi.version != family:
        raise ValueError("pool address family does not match subnet")
    if lo not in network or hi not in network:
        raise ValueError("pool addresses must be inside the subnet")
    if int(lo) > int(hi):
        raise ValueError("pool start must not exceed pool end")
    return str(lo), str(hi)


def validate_content(content: str, family: int = 4) -> bool:
    keyword = "subnet " if family == 4 else "subnet6 "
    if keyword not in content:
        raise ValueError("configuration must contain at least one subnet declaration")
    if content.count("{") != content.count("}"):
        raise ValueError("unbalanced braces in configuration")
    return True
