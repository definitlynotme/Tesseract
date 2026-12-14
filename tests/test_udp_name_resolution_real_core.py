"""Proxied UDP never touches the local link, on the bundled Mihomo.

Two leaks found 12-14 with the field route shape (MATCH -> GENERAL ->
FINAL-EXIT -> EXIT-SELECT -> Gateway with dialer-proxy PROXY-FALLBACK):

* Mihomo resolves a UDP destination itself before handing it to a proxy
  outbound (``Base.ResolveUDP``), with the main ``nameserver`` list -- the
  link-side rung.  The rendered block now sends that list through FINAL-EXIT.
* A rule whose outbound cannot carry UDP (an HTTP Gateway) is skipped, and a
  flow no later rule matches goes DIRECT.  The rendered rules now end with a
  UDP REJECT after MATCH,GENERAL.

A logging DNS server stands in for every link-side resolver, so each test
can tell which names the link saw.  Nothing here needs the internet: the
exit's resolvers are never reached, only asked for through FINAL-EXIT.
"""

from __future__ import annotations

import json
import socket
import socketserver
import struct
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

import pytest
import yaml

from clash_formatter import UNCARRIED_UDP_SYSTEM_RULE, build_full_clash_config
from dns_resolver_policy import EXIT_RESOLVER_GROUP, exit_resolver_urls, resolves_through_exit
from geodata_runtime import runtime_config_text_uses_geodata
from models import Node
from parser import parse_node_uri
from windows_subprocess import hidden_subprocess_kwargs

ROOT = Path(__file__).resolve().parents[1]
BINARY = ROOT / "bin" / "mihomo.exe"
EXIT_RESOLVER_ADDRESSES = {url.split("/")[2] for url in exit_resolver_urls()}
_OPEN = build_opener(ProxyHandler({})).open


@pytest.fixture
def core_binary():
    if not BINARY.is_file():
        pytest.skip("bundled mihomo.exe is unavailable")
    return BINARY


def _free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data += chunk
    return data


def _read_socks_address(sock: socket.socket) -> tuple[str, int]:
    kind = _recv_exact(sock, 1)[0]
    if kind == 1:
        host = socket.inet_ntoa(_recv_exact(sock, 4))
    elif kind == 3:
        host = _recv_exact(sock, _recv_exact(sock, 1)[0]).decode("ascii", "replace")
    else:
        host = socket.inet_ntop(socket.AF_INET6, _recv_exact(sock, 16))
    return host, struct.unpack("!H", _recv_exact(sock, 2))[0]


class _Recorder:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._items: list[str] = []

    def add(self, item: str) -> None:
        with self._lock:
            self._items.append(item)

    def items(self) -> list[str]:
        with self._lock:
            return list(self._items)


class _Servers:
    """Link-side DNS, a first hop, a SOCKS5 Gateway and a UDP echo target."""

    def __init__(self) -> None:
        self.link_dns = _Recorder()
        self.gateway = _Recorder()
        self.echo = _Recorder()
        self._closers: list = []
        self.dns_port = self._dns_server()
        self.echo_port = self._udp_echo()
        self.gateway_port = self._socks5(self.gateway, forward=False)
        self.hop_port = self._socks5(_Recorder(), forward=True)

    def _serve(self, server) -> None:
        server.daemon_threads = True
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self._closers.append(server)

    def _dns_server(self) -> int:
        recorder = self.link_dns

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                data, sock = self.request
                labels, index = [], 12
                while data[index]:
                    length = data[index]
                    labels.append(data[index + 1:index + 1 + length].decode("ascii", "replace"))
                    index += 1 + length
                qtype = struct.unpack("!H", data[index + 1:index + 3])[0]
                end = index + 5
                recorder.add(".".join(labels).lower())
                count = b"\x00\x01" if qtype == 1 else b"\x00\x00"
                answer = (
                    b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" + socket.inet_aton("127.0.0.1")
                    if qtype == 1 else b""
                )
                sock.sendto(data[:2] + b"\x81\x80" + data[4:6] + count + b"\x00\x00\x00\x00"
                            + data[12:end] + answer, self.client_address)

        server = socketserver.ThreadingUDPServer(("127.0.0.1", 0), Handler)
        self._serve(server)
        return int(server.server_address[1])

    def _udp_echo(self) -> int:
        recorder = self.echo

        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                data, sock = self.request
                recorder.add(data.decode("latin-1"))
                sock.sendto(data, self.client_address)

        server = socketserver.ThreadingUDPServer(("127.0.0.1", 0), Handler)
        self._serve(server)
        return int(server.server_address[1])

    def _socks5(self, recorder: _Recorder, *, forward: bool) -> int:
        class Handler(socketserver.BaseRequestHandler):
            def handle(self) -> None:
                client = self.request
                try:
                    _recv_exact(client, 1)
                    _recv_exact(client, _recv_exact(client, 1)[0])
                    client.sendall(b"\x05\x00")
                    _recv_exact(client, 3)
                    host, port = _read_socks_address(client)
                    recorder.add(f"{host}:{port}")
                    reply = b"\x05\x00\x00\x01" + socket.inet_aton("127.0.0.1") + struct.pack("!H", port)
                    if not forward:
                        # The Gateway end: the exit's resolvers stay unreachable.
                        client.sendall(reply)
                        time.sleep(0.2)
                        return
                    upstream = socket.create_connection((host, port), timeout=5)
                    client.sendall(reply)
                    _pipe(client, upstream)
                except OSError:
                    return

        server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self._serve(server)
        return int(server.server_address[1])

    def close(self) -> None:
        for server in self._closers:
            server.shutdown()
            server.server_close()


def _pipe(left: socket.socket, right: socket.socket) -> None:
    def copy(source: socket.socket, target: socket.socket) -> None:
        try:
            while True:
                chunk = source.recv(65536)
                if not chunk:
                    break
                target.sendall(chunk)
        except OSError:
            pass
        finally:
            for sock in (source, target):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

    worker = threading.Thread(target=copy, args=(right, left), daemon=True)
    worker.start()
    copy(left, right)
    worker.join(2)


class _Core:
    def __init__(self, tmp_path: Path, servers: _Servers, *, exit_name: str) -> None:
        self.controller_port = _free_tcp_port()
        self.mixed_port = _free_tcp_port()
        hop = parse_node_uri(f"socks5://127.0.0.1:{servers.hop_port}#Hop", source="test", tier="tier2")
        socks_exit = parse_node_uri(
            f"socks5://127.0.0.1:{servers.gateway_port}#Exit-SOCKS", source="test", tier="exit",
        )
        # Mihomo's HTTP outbound has no UDP; nothing listens behind it.
        http_exit = Node(
            name="Exit-HTTP", protocol="http", uri="http://exit-http", address="127.0.0.1",
            port=_free_tcp_port(), tier="exit",
        )
        assert hop is not None and socks_exit is not None
        payload = yaml.safe_load(build_full_clash_config(
            {"tier1": [], "tier2": [hop], "tier3": [], "exit": [socks_exit, http_exit]},
            active_exit_proxy=exit_name,
            external_controller=f"127.0.0.1:{self.controller_port}",
            mixed_port=self.mixed_port,
            dns_config={"enable": True},
        ))
        assert not any(runtime_config_text_uses_geodata(str(rule)) for rule in payload["rules"])
        assert payload["rules"][-2:] == ["MATCH,GENERAL", UNCARRIED_UDP_SYSTEM_RULE]
        dns = payload["dns"]
        assert dns["nameserver"] == list(exit_resolver_urls())
        # Every link-side resolver becomes the logging server.
        link = [f"127.0.0.1:{servers.dns_port}"]
        for key in ("proxy-server-nameserver", "direct-nameserver"):
            assert dns[key] and not any(resolves_through_exit(entry) for entry in dns[key])
            dns[key] = list(link)
        dns["nameserver-policy"] = {key: list(link) for key in dns["nameserver-policy"]}
        dns.pop("listen", None)
        # Connection lines ("... using DIRECT") are logged at info.
        payload["log-level"] = "info"
        payload.pop("geox-url", None)
        config_path = tmp_path / "config.yaml"
        config_path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")
        self.log_path = tmp_path / "mihomo.log"
        self._log = self.log_path.open("w", encoding="utf-8")
        self.process = subprocess.Popen(
            [str(BINARY), "-d", str(tmp_path), "-f", str(config_path)],
            cwd=str(ROOT),
            stdin=subprocess.DEVNULL,
            stdout=self._log,
            stderr=subprocess.STDOUT,
            **hidden_subprocess_kwargs(),
        )
        deadline = time.monotonic() + 15.0
        while True:
            assert self.process.poll() is None, self.log_path.read_text(encoding="utf-8")
            try:
                self.request("GET", "/version")
                break
            except OSError:
                assert time.monotonic() < deadline, "Mihomo did not start"
                time.sleep(0.05)
        # Gate-before-READY starts FINAL-EXIT on REJECT; the runtime then
        # selects the verified route.
        self.request("PUT", "/proxies/FINAL-EXIT", {"name": "EXIT-SELECT"})

    def request(self, method: str, path: str, body: dict | None = None, query: dict | None = None) -> dict:
        url = f"http://127.0.0.1:{self.controller_port}{path}" + (f"?{urlencode(query)}" if query else "")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        with _OPEN(Request(url, data=data, method=method), timeout=10) as response:
            raw = response.read()
        return json.loads(raw) if raw else {}

    def udp_datagram(self, host: str, port: int, payload: bytes, *, wait: float) -> bytes | None:
        control = socket.create_connection(("127.0.0.1", self.mixed_port), timeout=5)
        try:
            control.sendall(b"\x05\x01\x00")
            _recv_exact(control, 2)
            control.sendall(b"\x05\x03\x00\x01" + socket.inet_aton("0.0.0.0") + struct.pack("!H", 0))
            _recv_exact(control, 3)
            relay_host, relay_port = _read_socks_address(control)
            if relay_host in {"0.0.0.0", "::"}:
                relay_host = "127.0.0.1"
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as udp:
                udp.settimeout(wait)
                name = host.encode("ascii")
                udp.sendto(
                    b"\x00\x00\x00\x03" + bytes([len(name)]) + name + struct.pack("!H", port) + payload,
                    (relay_host, relay_port),
                )
                try:
                    return udp.recvfrom(65535)[0]
                except socket.timeout:
                    return None
        finally:
            control.close()

    def connect(self, host: str, port: int) -> None:
        with socket.create_connection(("127.0.0.1", self.mixed_port), timeout=10) as sock:
            sock.sendall(f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n\r\n".encode("ascii"))
            sock.settimeout(10)
            assert sock.recv(200).startswith(b"HTTP/1.1 200")
            # Hold the tunnel open while the Core dials.
            sock.settimeout(1.0)
            try:
                sock.recv(1)
            except (socket.timeout, OSError):
                pass

    def close(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(timeout=5.0)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait(timeout=5.0)
        self._log.close()


@pytest.fixture
def servers():
    instance = _Servers()
    try:
        yield instance
    finally:
        instance.close()


def _wait_for(predicate, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.05)
    return predicate()


def test_proxied_udp_name_is_resolved_through_the_exit_never_on_the_link(core_binary, tmp_path, servers):
    core = _Core(tmp_path, servers, exit_name="Exit-SOCKS")
    try:
        name = "udp-proxied.example.org"
        assert core.udp_datagram(name, servers.echo_port, b"proxied", wait=3.0) is None
        # The lookup left through FINAL-EXIT: the Gateway was asked for an exit resolver.
        assert _wait_for(
            lambda: any(item.rsplit(":", 1)[0] in EXIT_RESOLVER_ADDRESSES for item in servers.gateway.items()),
            5.0,
        ), (servers.gateway.items(), core.log_path.read_text(encoding="utf-8"))
        assert name not in servers.link_dns.items()
        assert servers.echo.items() == []

        # What the link must answer still goes to the link side.
        core.request("GET", "/dns/query", query={"name": "one.one.one.one", "type": "A"})
        assert "one.one.one.one" in servers.link_dns.items()
        # Mihomo answers CONNECT before it dials, so wait for the dial itself.
        core.connect("printer.local", servers.echo_port)
        assert _wait_for(lambda: "printer.local" in servers.link_dns.items(), 5.0), servers.link_dns.items()
        # A proxied TCP flow hands its name to the Gateway; nothing resolves it here.
        core.connect("tcp-proxied.example.org", 443)
        assert _wait_for(lambda: "tcp-proxied.example.org:443" in servers.gateway.items(), 5.0), (
            servers.gateway.items(), core.log_path.read_text(encoding="utf-8"))
        assert "tcp-proxied.example.org" not in servers.link_dns.items()
    finally:
        core.close()


def test_udp_the_gateway_cannot_carry_fails_closed_instead_of_going_direct(core_binary, tmp_path, servers):
    core = _Core(tmp_path, servers, exit_name="Exit-HTTP")
    try:
        name = "udp-uncarried.example.org"
        assert core.udp_datagram(name, servers.echo_port, b"uncarried", wait=2.5) is None
        time.sleep(0.5)
        # Before the terminal rule Mihomo resolved the name on the link and
        # delivered the datagram DIRECT.
        assert servers.echo.items() == []
        assert name not in servers.link_dns.items()
        log = core.log_path.read_text(encoding="utf-8")
        assert "using DIRECT" not in log, log
    finally:
        core.close()


def test_exit_resolver_group_is_the_route_the_rules_end_in():
    # The exit resolvers ride the same group user traffic ends in; a rename
    # of FINAL-EXIT must move both.
    payload = yaml.safe_load(build_full_clash_config(
        {"tier1": [], "tier2": [], "tier3": [], "exit": []}, dns_config={"enable": True},
    ))
    groups = {group["name"]: group for group in payload["proxy-groups"]}
    assert groups["GENERAL"]["proxies"] == [EXIT_RESOLVER_GROUP]
    assert all(entry.endswith(f"#{EXIT_RESOLVER_GROUP}") for entry in payload["dns"]["nameserver"])
