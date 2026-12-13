"""Linux distribution detection used for per-distro defaults.

Dasher supports the Debian family (Debian, Ubuntu) and the RHEL family
(Fedora, Rocky Linux, RHEL, AlmaLinux, CentOS). Most runtime behaviour is
shared (systemd, Kea, BIND9 via ``named.service``, ISC DHCP config paths),
but a few defaults differ:

- BIND9 config: ``/etc/bind/named.conf`` (Debian) vs ``/etc/named.conf``
  (RHEL family), and the managed zone directory ``/etc/bind/zones`` vs
  ``/var/named``.
- ISC DHCP units: ``isc-dhcp-server[.service]`` (Debian) vs
  ``dhcpd[.service]`` / ``dhcpd6.service`` (RHEL family).

Detection reads ``/etc/os-release`` (``ID`` / ``ID_LIKE``) so an
administrator can also force the family with ``DASHER_DISTRO_FAMILY``
(``debian`` or ``rhel``) in the agent configuration. Unknown distributions
fall back to the Debian defaults, preserving previous behaviour.
"""

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEBIAN_FAMILY = "debian"
RHEL_FAMILY = "rhel"
UNKNOWN_FAMILY = "unknown"

_DEBIAN_IDS = frozenset({"debian", "ubuntu", "linuxmint", "raspbian", "pop"})
_RHEL_IDS = frozenset({"fedora", "rhel", "centos", "rocky", "almalinux", "ol", "scientific"})
_RHEL_LIKE = frozenset({"rhel", "fedora", "centos"})


def parse_os_release(text: str) -> dict[str, str]:
    """Parse os-release content into a dict, stripping surrounding quotes."""
    fields: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, separator, value = line.partition("=")
        if not separator:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        fields[key.strip()] = value
    return fields


@dataclass(frozen=True)
class DistroInfo:
    id: str = ""
    id_like: tuple[str, ...] = ()
    family: str = UNKNOWN_FAMILY
    pretty_name: str = ""
    version_id: str = ""

    @property
    def is_rhel_family(self) -> bool:
        return self.family == RHEL_FAMILY

    @property
    def is_debian_family(self) -> bool:
        return self.family == DEBIAN_FAMILY


def _family_for(distro_id: str, id_like: tuple[str, ...]) -> str:
    normalized = distro_id.strip().lower()
    if normalized in _DEBIAN_IDS:
        return DEBIAN_FAMILY
    if normalized in _RHEL_IDS:
        return RHEL_FAMILY
    like = {item.strip().lower() for item in id_like}
    if "debian" in like:
        return DEBIAN_FAMILY
    if like & _RHEL_LIKE:
        return RHEL_FAMILY
    return UNKNOWN_FAMILY


def distro_info_from_fields(fields: dict[str, str]) -> DistroInfo:
    distro_id = fields.get("ID", "").strip().lower()
    id_like = tuple(fields.get("ID_LIKE", "").split())
    return DistroInfo(
        id=distro_id,
        id_like=id_like,
        family=_family_for(distro_id, id_like),
        pretty_name=fields.get("PRETTY_NAME", ""),
        version_id=fields.get("VERSION_ID", ""),
    )


def detect_distro(path: str | Path = "/etc/os-release") -> DistroInfo:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return DistroInfo()
    return distro_info_from_fields(parse_os_release(text))


@lru_cache(maxsize=1)
def host_distro() -> DistroInfo:
    return detect_distro()


def resolve_family(distro: "DistroInfo | str | object | None" = None) -> str:
    """Resolve a family name from a DistroInfo, settings object, or string."""
    if distro is None:
        return host_distro().family
    if isinstance(distro, DistroInfo):
        return distro.family
    if isinstance(distro, str):
        return distro.strip().lower()
    for attr in ("distro_family", "family"):
        value = getattr(distro, attr, None)
        if isinstance(value, str) and value:
            return value.strip().lower()
    return UNKNOWN_FAMILY


def default_config_paths(distro: "DistroInfo | str | object | None" = None) -> dict[str, str]:
    if resolve_family(distro) == RHEL_FAMILY:
        bind9 = "/etc/named.conf"
    else:
        bind9 = "/etc/bind/named.conf"
    return {
        "kea": "/etc/kea/kea-dhcp4.conf",
        "kea6": "/etc/kea/kea-dhcp6.conf",
        "isc": "/etc/dhcp/dhcpd.conf",
        "isc6": "/etc/dhcp/dhcpd6.conf",
        "bind9": bind9,
    }


def default_zone_dir(distro: "DistroInfo | str | object | None" = None) -> str:
    if resolve_family(distro) == RHEL_FAMILY:
        # Fedora/Rocky BIND keeps its zones in /var/named (the directory in
        # named.conf); named.service already runs with write access there.
        return "/var/named"
    return "/etc/bind/zones"


def default_service_units(distro: "DistroInfo | str | object | None" = None) -> list[str]:
    units = [
        "dasher-backend.service",
        "dasher-agent.service",
        "kea-dhcp4.service",
        "kea-dhcp6.service",
    ]
    if resolve_family(distro) == RHEL_FAMILY:
        units += ["dhcpd.service", "dhcpd6.service"]
    else:
        units += ["isc-dhcp-server.service", "isc-dhcp-server6.service"]
    units.append("named.service")
    return units


def kea_service_unit(family: int) -> str:
    return "kea-dhcp6.service" if family == 6 else "kea-dhcp4.service"


def isc_service_unit(family: int, distro: "DistroInfo | str | object | None" = None) -> str:
    if resolve_family(distro) == RHEL_FAMILY:
        return "dhcpd6.service" if family == 6 else "dhcpd.service"
    return "isc-dhcp-server6.service" if family == 6 else "isc-dhcp-server.service"


def bind_service_unit(distro: "DistroInfo | str | object | None" = None) -> str:
    # Both the Debian bind9 and Fedora/Rocky bind packages ship named.service.
    return "named.service"


def package_install_command(package: str, distro: "DistroInfo | str | object | None" = None) -> str:
    if resolve_family(distro) == RHEL_FAMILY:
        return f"dnf install {package}"
    return f"apt install {package}"
