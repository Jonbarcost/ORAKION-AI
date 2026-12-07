import socket

import pytest

from orakion.errors import EgressBlocked
from orakion.guardian import network


@pytest.fixture
def guard():
    seen = []
    network.install_offline_guard(seen.append)
    yield seen
    network.uninstall_offline_guard()


def test_external_tcp_blocked_and_reported(guard):
    with pytest.raises(EgressBlocked):
        socket.create_connection(("93.184.216.34", 443), timeout=1)
    assert any("93.184.216.34" in d for d in guard)


def test_dns_resolution_of_external_names_blocked(guard):
    with pytest.raises(EgressBlocked):
        socket.getaddrinfo("example.com", 443)


def test_udp_sendto_blocked(guard):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        with pytest.raises(EgressBlocked):
            s.sendto(b"x", ("8.8.8.8", 53))
    finally:
        s.close()


def test_httpx_blocked(guard):
    import httpx

    with pytest.raises((EgressBlocked, httpx.HTTPError)):
        httpx.get("https://pypi.org", timeout=2)
    assert guard


def test_loopback_allowed(guard):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)  # no Windows a fila cheia faz a 2ª conexão expirar: aceitar cada uma
    port = srv.getsockname()[1]
    for host in ("127.0.0.1", "localhost"):
        c = socket.create_connection((host, port), timeout=3)
        srv.accept()[0].close()
        c.close()
    srv.close()


@pytest.mark.parametrize("host,ok", [("127.0.0.1", True), ("127.8.8.8", True), ("::1", True), ("localhost", True),
                                     ("10.0.0.1", False), ("192.168.0.10", False), ("8.8.8.8", False),
                                     ("evil.localhost.com", False), ("0.0.0.0", False)])
def test_is_local_address(host, ok):
    assert network.is_local_address(host) is ok


def test_offline_status_reports_policy(guard):
    st = network.offline_status()
    assert st["policy_blocks_egress"] is True and "egress bloqueado" in st["label"]
