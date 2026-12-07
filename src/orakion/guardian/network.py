"""Política de egress em processo: bloqueia qualquer conexão que não seja loopback/IPC.

Defesa em profundidade, NÃO substitui isolamento do SO. A prova operacional de offline é
feita executando a suíte dentro de um namespace de rede sem interfaces externas
(scripts/run_offline_tests.sh) e, na homologação, em VM sem NIC.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
from collections.abc import Callable

from orakion.errors import EgressBlocked

_LOCAL_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost", ""}

_lock = threading.Lock()
_installed = False
_orig_connect = socket.socket.connect
_orig_connect_ex = socket.socket.connect_ex
_orig_sendto = socket.socket.sendto
_orig_getaddrinfo = socket.getaddrinfo
_listeners: list[Callable[[str], None]] = []
blocked_attempts: list[str] = []


def is_local_address(host) -> bool:
    if host is None:
        return True
    if isinstance(host, bytes):
        host = host.decode(errors="ignore")
    host = str(host).strip("[]").lower()
    if host in _LOCAL_NAMES:
        return True
    try:
        return ipaddress.ip_address(host.split("%")[0]).is_loopback
    except ValueError:
        return False


def _check(family, address) -> None:
    if family == getattr(socket, "AF_UNIX", object()):
        return
    host = address[0] if isinstance(address, tuple) and address else address
    if not is_local_address(host):
        desc = f"{host}:{address[1] if isinstance(address, tuple) and len(address) > 1 else '?'}"
        blocked_attempts.append(desc)
        for cb in list(_listeners):
            try:
                cb(desc)
            except Exception:  # noqa: BLE001 - listener não pode quebrar a política
                pass
        raise EgressBlocked(f"Comunicação externa bloqueada pela política offline: {desc}",
                            detail={"destination": desc})


def _connect(self, address):
    _check(self.family, address)
    return _orig_connect(self, address)


def _connect_ex(self, address):
    _check(self.family, address)
    return _orig_connect_ex(self, address)


def _sendto(self, data, *args):
    address = args[-1]
    _check(self.family, address)
    return _orig_sendto(self, data, *args)


def _getaddrinfo(host, *args, **kwargs):
    if not is_local_address(host):
        _check(socket.AF_INET, (host, args[0] if args else None))
    return _orig_getaddrinfo(host, *args, **kwargs)


def install_offline_guard(on_block: Callable[[str], None] | None = None) -> None:
    """Instala a política (idempotente)."""
    global _installed
    with _lock:
        if on_block is not None and on_block not in _listeners:
            _listeners.append(on_block)
        if _installed:
            return
        socket.socket.connect = _connect
        socket.socket.connect_ex = _connect_ex
        socket.socket.sendto = _sendto
        socket.getaddrinfo = _getaddrinfo
        _installed = True


def uninstall_offline_guard() -> None:
    global _installed
    with _lock:
        socket.socket.connect = _orig_connect
        socket.socket.connect_ex = _orig_connect_ex
        socket.socket.sendto = _orig_sendto
        socket.getaddrinfo = _orig_getaddrinfo
        _listeners.clear()
        _installed = False


def guard_active() -> bool:
    return _installed


def external_interfaces_up() -> list[str]:
    """Interfaces de rede não-loopback ativas (informativo para o indicador offline)."""
    try:
        import psutil

        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
    except Exception:  # noqa: BLE001
        return []
    out = []
    for name, st in stats.items():
        if not st.isup:
            continue
        ips = [a.address for a in addrs.get(name, []) if a.family in (socket.AF_INET, socket.AF_INET6)]
        if ips and not all(is_local_address(ip) for ip in ips):
            out.append(name)
    return out


def offline_status() -> dict:
    ifaces = external_interfaces_up()
    if guard_active() and not ifaces:
        label = "Offline (sem rede externa; egress bloqueado)"
    elif guard_active():
        label = "Offline por política (rede presente; egress bloqueado)"
    else:
        label = "Rede externa permitida por configuração"
    return {"policy_blocks_egress": guard_active(), "external_interfaces_up": ifaces,
            "blocked_attempts": len(blocked_attempts), "label": label}
