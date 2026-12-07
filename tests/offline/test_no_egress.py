"""Executado DENTRO de um namespace de rede sem rotas externas (scripts/run_offline_tests.sh).

Prova que o ambiente realmente não tem egress (mesmo sem a política em processo) e que o
fluxo completo funciona nessas condições.
"""

import os
import socket

import pytest

pytestmark = pytest.mark.offline

if os.environ.get("ORAKION_OFFLINE_NS") != "1":
    pytest.skip("executar via scripts/run_offline_tests.sh (namespace de rede isolado)", allow_module_level=True)


def test_namespace_has_no_external_route():
    from orakion.guardian.network import uninstall_offline_guard

    uninstall_offline_guard()
    s = socket.socket()
    s.settimeout(3)
    with pytest.raises(OSError):
        s.connect(("1.1.1.1", 443))
    s.close()
    with pytest.raises(OSError):
        socket.getaddrinfo("pypi.org", 443)


def test_loopback_available():
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    c = socket.create_connection(srv.getsockname(), timeout=2)
    c.close()
    srv.close()
