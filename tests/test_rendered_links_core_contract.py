"""The core refuses a whole configuration over one node option it cannot read."""
from __future__ import annotations

import base64
import json
import subprocess
from pathlib import Path
from urllib.parse import quote

import pytest
import yaml

from clash_formatter import node_to_clash_proxy
from parser import SSR_CIPHERS, SSR_OBFS, SSR_PROTOCOLS, VMESS_CIPHERS, parse_node_uri
from windows_subprocess import hidden_subprocess_kwargs


PIN = "0123456789abcdef" * 4
KEY = "aGVsbG93b3JsZGhlbGxvd29ybGRoZWxsb3dvcmxkMDA"
REALITY = f"h.example:443?security=reality&sni=h.example&pbk={KEY}"
UUID = "11111111-1111-4111-8111-111111111111"
WIREGUARD = f"wireguard://{KEY}@h.example:51820?publickey={KEY}&address=10.0.0.2/32"
ENCRYPTED = f"vless://{UUID}@h.example:443?security=tls&encryption=mlkem768x25519plus"


def _text(value: str) -> str:
    return base64.urlsafe_b64encode(value.encode("utf-8")).decode("ascii").rstrip("=")


def _vmess(**values: object) -> str:
    fields = {"add": "h.example", "port": 443, "id": UUID, "net": "ws", "tls": "tls", "host": "h.example", **values}
    return "vmess://" + _text(json.dumps(fields))


def _ssr(cipher: str = "aes-256-cfb", protocol: str = "origin", obfs: str = "plain") -> str:
    return "ssr://" + _text(f"h.example:443:{protocol}:{cipher}:{obfs}:{_text('pw')}")


def _ss(plugin: str) -> str:
    return f"ss://{_text('aes-128-gcm:pw')}@h.example:443?plugin={quote(plugin, safe='')}"


LINKS = (
    "hysteria2://bob:pw@h.example:443?ports=abc",
    "hysteria2://bob:pw@h.example:443?ports=1-2&ports=3-4",
    "hysteria2://bob:pw@h.example:443?ports=443,%2020000-30000",
    "hysteria2://bob:pw@h.example:443?mport=443/20000-30000&hop-interval=15-30",
    "hysteria2://bob:pw@h.example:443,20000-30000?hop-interval=30s",
    f"hysteria2://bob:pw@h.example:443?insecure=1&pinSHA256={PIN}",
    "hysteria2://bob:pw@[2001:db8::1]:20000-30000?pinSHA256="
    + "-".join(PIN[index:index + 2] for index in range(0, 64, 2)),
    "hysteria2://bob:pw@h.example:443?obfs=none",
    "hysteria2://bob:pw@h.example:443?obfs=salamander",
    "hysteria2://bob:pw@h.example:443?obfs=Salamander&obfs-password=o",
    "hysteria2://bob:pw@h.example:443?up=10&up=20&down=30&down=40",
    f"vless://{UUID}@{REALITY}&encryption=none&sid=12e4",
    f"vless://{UUID}@{REALITY}&encryption=none",
    f"trojan://pw@{REALITY}&sid=0123456789abcdef",
    f"trojan://pw@{REALITY}",
    f"vless://{UUID}@h.example:443?encryption=none&security=tls&flow=xtls-rprx-direct",
    f"vless://{UUID}@h.example:443?encryption=none&security=tls&flow=XTLS-RPRX-Vision-udp443",
    f"vless://{UUID}@h.example:443?encryption=none&security=tls&type=xhttp&mode=stream-up&no-grpc-header=1"
    "&x-padding-bytes=1-9&sc-max-each-post-bytes=9",
    f"vless://{UUID}@h.example:443?encryption=none&security=tls&type=xhttp&mode=gun&headers=a&x-padding-bytes=a"
    "&sc-max-each-post-bytes=0",
    f"tuic://{UUID}:pw@h.example:443?disable_sni=1&reduce_rtt=1&fast_open=true&heartbeat_interval=10000",
    f"tuic://{UUID}:pw@h.example:443?request_timeout=8s&max_open_streams=1&max_open_streams=2&udp_relay_mode=a",
    "anytls://pw@h.example:443?idle-session-timeout=30s&min-idle-session=1&client-fingerprint=a&client-fingerprint=b",
    f"naive://u:pw@h.example:443?fingerprint={PIN.upper()}",
    "naive://u:pw@h.example:80?security=none&fingerprint=a&fingerprint=b",
    f"wireguard://{KEY}%3D@h.example:51820?publickey=+{KEY[1:]}%3D&presharedkey={KEY}&address=10.0.0.2/32",
    f"wireguard://{KEY}@h.example:51820?publickey={KEY}&address=10.0.0.300,fd00::2&reserved=1,2,256",
    f"{WIREGUARD}&jc=4&jmin=40&jmax=70&s1=15&s2=20&s3=5&s4=6&h1=1234567890&h2=5-9&h3=4294967295&h4=10",
    f"{WIREGUARD}&jc=1&i1=%3Cb%200x01%3E&i2=%3Cr%2010%3E&i3=%3Cc%3E&i4=%3Ct%3E&i5=%3Crd%205%3E&itime=60",
    f"{WIREGUARD}&jc=1&j1=%3Cwt%201%3E&j2=%3Crc%205%3E&j3=%3Cr%200%3E&s1=0&h1=0",
    f"{WIREGUARD}&s1=12&s2=12&s3=12&s4=12&header-protection-key={KEY}&content-padding-addition=0-32&rekey-after-time=120"
    "&rekey-timeout=4-7&reject-after-time=180&keepalive-timeout=10&max-handshake-attempts=18&random-trailers=on"
    "&disable-cookies=1",
    f"{ENCRYPTED}.native.0rtt.{KEY}&flow=xtls-rprx-vision",
    f"{ENCRYPTED}.xorpub.1rtt.100-111-1111.75-0-111.50-0-3333.{KEY}",
    f"{ENCRYPTED}.random.0rtt.100-35-65553.{KEY}.{'A' * 1579}.0-0-0",
    _vmess(scy="AES-128-GCM", ps="a\ud83c"),
    _vmess(scy="rc4", ps=["a"], host=["h.example"], path=True),
    *(_vmess(scy=cipher) for cipher in VMESS_CIPHERS),
    *(_ssr(cipher=cipher) for cipher in SSR_CIPHERS),
    *(_ssr(protocol=protocol) for protocol in SSR_PROTOCOLS),
    *(_ssr(obfs=obfs) for obfs in SSR_OBFS),
    _ssr("RC4-MD5", "auth_sha1_v4_compatible", "http_simple_compatible"),
    _ss("obfs-local;obfs=http;obfs-host=h.example"),
    _ss("simple-obfs;obfs=tls"),
    _ss("obfs-local;obfs=none"),
    _ss("v2ray-plugin"),
    _ss("v2ray-plugin;mode=websocket;tls;mux=4;host=h.example;path=/a;headers=a"),
    _ss("gost-plugin;mode=websocket;tls=1;mux=0;skip-cert-verify=1;fingerprint=chrome"),
    _ss("shadow-tls;host=h.example;password=p;version=three;alpn=h2,http/1.1"),
    _ss("restls;host=h.example;password=p;version-hint=tls13;restls-script=300?100<1,400~100,350"),
    _ss(f"restls;host=h.example;password=p;version-hint=TLS12;restls-script=a;fingerprint={PIN}"),
    _ss("jls;host=h.example;username=u;password=p;alpn=h2"),
    _ss("kcptun;key=k;crypt=aes;mode=fast2;nocomp;acknodelay=true;mtu=1350;conn=a"),
    _ss("other-plugin;tls;a=b"),
)


def test_rendered_links_load_in_the_bundled_core(tmp_path):
    binary = Path("bin/mihomo.exe").resolve()
    if not binary.is_file():
        pytest.skip("bundled Mihomo is unavailable")
    names: set[str] = set()
    nodes = {link: parse_node_uri(link) for link in LINKS}
    proxies = {link: node and node_to_clash_proxy(node, seen_names=names) for link, node in nodes.items()}
    assert [link for link, proxy in proxies.items() if not proxy] == []
    path = tmp_path / "config.yaml"
    path.write_text(yaml.safe_dump({"proxies": list(proxies.values()), "rules": ["MATCH,DIRECT"]}), encoding="utf-8")
    result = subprocess.run(
        [str(binary), "-t", "-f", str(path), "-d", str(tmp_path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=15, **hidden_subprocess_kwargs(),
    )
    assert result.returncode == 0, result.stdout + result.stderr
