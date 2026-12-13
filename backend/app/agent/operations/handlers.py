import shutil
import subprocess

from ...core.distro import isc_service_unit
from ..core.config import AgentSettings
from ..ipc.operations.adapters.dhcp.kea import KeaDHCPServiceAdapter
from ..ipc.operations.adapters.isc import ISCDHCPServiceAdapter
from ..ipc.operations.systemd.service import SystemdServiceAdapter
from ..ipc.protocol import AgentRequest
from . import bind9, isc, kea, system_bind, system_firewall, transaction, wireguard, wirerouter_crud
from .health import service_health

ADAPTERS = {
    "kea": KeaDHCPServiceAdapter(),
    "isc": ISCDHCPServiceAdapter(),
    # BIND9 has no ServiceAdapter implementation; dns.bind9.* operations are
    # dispatched directly to operations.bind9.dispatch_bind9 below. (A former
    # stub adapter returned fake success without touching any files.)
    "systemd": SystemdServiceAdapter(),
}

COMMAND_ENV = {"PATH": "/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", "LC_ALL": "C"}


def _systemd(args: list[str]) -> str:
    executable = shutil.which("systemctl")
    if executable is None:
        return "unavailable"
    try:
        result = subprocess.run(
            [executable, *args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
            env=COMMAND_ENV,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    return result.stdout.strip() or result.stderr.strip() or "unknown"


def dispatch(settings: AgentSettings, request: AgentRequest) -> dict[str, object]:
    operation = request.operation
    parameters = request.parameters

    if operation == "system.ping":
        return {"pong": True}
    if operation == "system.status":
        return {"status": "online", "configs": len(settings.config_paths)}
    if operation == "operations.list":
        return {"operations": transaction.list_operations(settings)}
    if operation == "operations.get":
        return transaction.get_operation(settings, str(parameters["operation_id"]))
    if operation == "config.list":
        return transaction.list_configs(settings)
    if operation == "config.stage":
        return transaction.stage(settings, parameters)
    if operation == "config.validate":
        return transaction.validate(settings, parameters)
    if operation == "config.apply":
        return transaction.apply(settings, parameters)
    if operation == "config.apply.staged":
        config_key = parameters.get("config", "kea")
        applied = transaction.apply(settings, {**parameters, "config": config_key})
        family = 6 if config_key in ("kea6", "isc6") else 4
        if applied.get("dry_run"):
            return {
                **applied,
                "family": family,
                "reload": "skipped: dry run",
                "health": {"unit": str(config_key), "active": False, "detail": "dry run"},
            }
        if config_key in ("kea", "kea6"):
            reload = kea._reload_kea(settings, family)
            health = service_health(settings, f"kea-dhcp{family}.service")
        elif config_key in ("isc", "isc6"):
            reload = isc._reload(settings, family)
            health = service_health(settings, isc_service_unit(family, settings))
        else:
            reload = "skipped: unsupported config"
            health = {"unit": str(config_key), "active": False, "detail": "not checked"}
        return {**applied, "family": family, "reload": reload, "health": health}
    if operation == "config.apply.plan":
        steps = parameters.get("steps")
        if not isinstance(steps, list):
            raise ValueError("steps must be a list")
        return transaction.apply_plan(settings, steps)
    if operation == "config.rollback":
        return transaction.rollback(settings, parameters)

    if operation == "dhcp.conflicts":
        return kea.dispatch_kea(settings, request)
    if operation.startswith(("dhcp.kea.", "dhcp.kea6.")):
        if operation.startswith("dhcp.kea6."):
            mapped = operation.replace("dhcp.kea6.", "dhcp.kea.", 1)
            request = request.model_copy(update={"operation": mapped, "parameters": {**request.parameters, "family": 6}})
        return kea.dispatch_kea(settings, request)
    if operation.startswith("dhcp.isc."):
        return isc.dispatch_isc(settings, request)
    if operation.startswith("dns.bind9."):
        return bind9.dispatch_bind9(settings, request)
    if operation == "wirerouter.snapshot":
        return wireguard.snapshot(settings)
    if operation == "wirerouter.interface.create":
        return wirerouter_crud.interface_create(settings, parameters)
    if operation == "wirerouter.interface.update":
        return wirerouter_crud.interface_update(settings, parameters)
    if operation == "wirerouter.interface.delete":
        return wirerouter_crud.interface_delete(settings, parameters)
    if operation == "wirerouter.interface.start":
        return wirerouter_crud.interface_start(settings, parameters)
    if operation == "wirerouter.interface.stop":
        return wirerouter_crud.interface_stop(settings, parameters)
    if operation == "wirerouter.peer.create":
        return wirerouter_crud.peer_create(settings, parameters)
    if operation == "wirerouter.peer.update":
        return wirerouter_crud.peer_update(settings, parameters)
    if operation == "wirerouter.peer.delete":
        return wirerouter_crud.peer_delete(settings, parameters)
    if operation == "wirerouter.client_profile.create":
        return wirerouter_crud.client_profile_create(settings, parameters)
    if operation == "wirerouter.rollback.list":
        return wirerouter_crud.rollback_list(settings)
    if operation == "wirerouter.rollback.apply":
        return wirerouter_crud.rollback_apply(settings, parameters)
    if operation == "system.bind.set":
        return system_bind.set_bind(settings, parameters)
    if operation == "system.firewall.list":
        return system_firewall.firewall_list(settings)
    if operation == "system.firewall.set":
        return system_firewall.firewall_set(settings, parameters)
    if operation == "systemd.status":
        executable = shutil.which("systemctl")
        if executable is None:
            return {"detected": False, "status": {"detected": False, "status": "unavailable"}}
        state = _systemd(["is-system-running"])
        return {"detected": "systemd", "status": {"detected": True, "status": state}}

    if operation == "systemd.restart":
        unit = parameters.get("unit")
        if not isinstance(unit, str) or unit not in settings.service_units:
            raise ValueError("systemd unit is not allowed")
        return {"unit": unit, "result": _systemd(["restart", unit])}

    raise ValueError("operation is not implemented")
