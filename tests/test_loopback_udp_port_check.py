"""Helper ports are free for UDP as well as TCP.

Mihomo's mixed port listens on TCP and UDP, and when the UDP bind fails it
closes the TCP side too ("Start Mixed(http+socks) server error: listen udp
..."): the controller answers but the mixed port never does.  Windows can
refuse a UDP port that a TCP bind just handed out (WinError 10013 on the
release runner, 0.1.11), and a validator helper then failed with "mixed-port
not ready".  Every helper port reservation now skips such a port.
"""
from __future__ import annotations

import socket

import pytest

import node_diagnostic
import tester
import tier3_validator_runtime
import tier3_validator_supervisor

MODULES = (node_diagnostic, tester, tier3_validator_runtime, tier3_validator_supervisor)


@pytest.mark.parametrize("module", MODULES, ids=lambda m: m.__name__)
def test_a_port_held_for_udp_is_not_free(module) -> None:
    holder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            holder.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        holder.bind(("127.0.0.1", 0))
        port = int(holder.getsockname()[1])
        assert module._loopback_udp_port_is_free(port) is False
    finally:
        holder.close()
    assert module._loopback_udp_port_is_free(port) is True


def _refuse_first_ports(monkeypatch, module, count: int) -> list[int]:
    refused: list[int] = []

    def udp_free(port: int) -> bool:
        if len(refused) < count:
            refused.append(int(port))
            return False
        return True

    monkeypatch.setattr(module, "_loopback_udp_port_is_free", udp_free)
    return refused


def test_validator_runtime_skips_ports_without_udp(monkeypatch) -> None:
    refused = _refuse_first_ports(monkeypatch, tier3_validator_runtime, 2)
    port = tier3_validator_runtime._reserve_port()
    assert len(refused) == 2 and port not in refused


def test_validator_supervisor_skips_ports_without_udp(monkeypatch) -> None:
    refused = _refuse_first_ports(monkeypatch, tier3_validator_supervisor, 2)
    port = tier3_validator_supervisor._reserve_unique_loopback_port(set())
    assert len(refused) == 2 and port not in refused


def test_chain_check_reservation_skips_ports_without_udp(monkeypatch) -> None:
    refused = _refuse_first_ports(monkeypatch, tester, 2)
    sock = tester._reserve_free_port()
    try:
        assert len(refused) == 2 and int(sock.getsockname()[1]) not in refused
    finally:
        sock.close()


def test_diagnostic_reservation_skips_ports_without_udp(monkeypatch) -> None:
    refused = _refuse_first_ports(monkeypatch, node_diagnostic, 2)
    mixed_sock, controller_sock, mixed, controller = node_diagnostic._reserve_ephemeral_ports()
    try:
        assert len(refused) == 2
        assert mixed not in refused and controller not in refused
    finally:
        mixed_sock.close()
        controller_sock.close()
