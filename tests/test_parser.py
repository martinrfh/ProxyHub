from __future__ import annotations

import base64
import json

from collector.parser import (
    build_tme_proxy_link,
    extract_country_from_uri,
    parse_mtproto_json,
    parse_mtproto_link_lines,
    parse_v2ray_lines,
    validate_mtproto_secret,
    validate_port,
    validate_server,
    validate_v2ray_uri,
)


def _b64(text: str) -> str:
    return base64.b64encode(text.encode("utf-8")).decode("ascii")


def test_validate_server_port_and_secret() -> None:
    assert validate_server("85.133.194.14") == "85.133.194.14"
    assert validate_server("mtproto.tgfast.top") == "mtproto.tgfast.top"
    assert validate_server("[2001:db8::1]") == "2001:db8::1"
    assert validate_server("bad host") is None
    assert validate_server("") is None

    assert validate_port(443) == 443
    assert validate_port("8443") == 8443
    assert validate_port(0) is None
    assert validate_port(65536) is None
    assert validate_port(True) is None

    classic = "a" * 32
    secure = "dd" + "b" * 32
    faketls = "ee" + "c" * 32 + "6578616d706c652e636f6d"
    assert validate_mtproto_secret(classic) == classic
    assert validate_mtproto_secret(secure) == secure
    assert validate_mtproto_secret(faketls) == faketls
    assert validate_mtproto_secret("bad") is None
    assert validate_mtproto_secret("dd" + "a" * 10) is None


def test_build_tme_proxy_link_url_encodes() -> None:
    url = build_tme_proxy_link("mtproto.example.com", 443, "dd" + "a" * 32)
    assert url == (
        "https://t.me/proxy?server=mtproto.example.com&port=443&secret="
        + "dd"
        + "a" * 32
    )
    encoded_b64 = build_tme_proxy_link("1.2.3.4", 443, "abc+def/ghi=")
    assert "secret=abc%2Bdef%2Fghi%3D" in encoded_b64


def test_parse_mtproto_json_dedup_and_invalid() -> None:
    raw = [
        {
            "server": "1.2.3.4",
            "port": 443,
            "secret": "79e344818749bd7ac519130220c25d09",
            "type": "classic",
            "country": "DE",
            "rtt_ms": 120,
            "uptime": 0.99,
            "checks": 96,
        },
        # Duplicate (case-insensitive server)
        {
            "server": "1.2.3.4",
            "port": "443",
            "secret": "79E344818749BD7AC519130220C25D09",
        },
        # Invalid port & secret
        {"server": "5.6.7.8", "port": 99999, "secret": "a" * 32},
        {"server": "5.6.7.8", "port": 443, "secret": "short"},
        "not-a-dict",
    ]
    records, skipped = parse_mtproto_json(raw, category="resilient")
    assert len(records) == 1
    assert skipped == 3
    assert records[0].country == "DE"
    assert records[0].proxy_type == "classic"


def test_parse_mtproto_link_lines_enrichment_and_rank() -> None:
    secret_a = "ee" + "1" * 32 + "63646e2e6578616d706c652e636f6d"
    secret_b = "0" * 32
    resilient, _ = parse_mtproto_json(
        [
            {
                "server": "9.9.9.9",
                "port": 443,
                "secret": secret_a,
                "type": "faketls",
                "country": "NL",
                "rtt_ms": 88,
                "uptime": 1.0,
                "checks": 96,
            }
        ],
        category="resilient",
    )
    enrich = {(r.server.lower(), r.port, r.secret): r for r in resilient}

    lines = "\n".join(
        [
            "# comment",
            f"tg://proxy?server=9.9.9.9&port=443&secret={secret_a}",
            f"https://t.me/proxy?server=proxy.example.org&port=2020&secret={secret_b}",
            f"tg://proxy?server=9.9.9.9&port=443&secret={secret_a}",  # duplicate
            "tg://proxy?server=1.1.1.1&port=0&secret=bad",
        ]
    )
    records, skipped = parse_mtproto_link_lines(
        lines, category="top100", enrichment_map=enrich
    )
    assert len(records) == 2
    assert skipped == 1
    assert records[0].rank == 1
    assert records[0].country == "NL"
    assert records[0].rtt_ms == 88
    assert records[1].rank == 2
    assert records[1].proxy_type == "classic"


def test_v2ray_parsing_protocols_and_socks_exclusion() -> None:
    vmess_json = _b64(
        json.dumps(
            {"v": "2", "ps": "US 🇺🇸 | @Raydikalx", "add": "84.17.41.2", "port": "18000", "id": "f8c8dc3d-0d37-46b0-8b34-a7232882fcfe"}
        )
    )
    ss_legacy = _b64("aes-256-gcm:secretpass@198.51.100.1:8388")
    ss_sip002 = f"ss://{_b64('chacha20-ietf-poly1305:pw')}@198.51.100.2:8388#DE%20%F0%9F%87%A9%F0%9F%87%AA"

    sample_text = "\n".join(
        [
            "#profile-title: @Raydikalx — VERIFIED",
            "// another comment",
            "",
            f"vmess://{vmess_json}",
            "vmess://014f8bf6-9221-4f99-838f-4c16ca90334f@91.107.169.224:80?encryption=auto#FR",
            "vless://uuid-1@185.146.173.59:443?security=tls#NL 🇳🇱",
            "trojan://pass123@203.0.113.5:443#SG",
            ss_sip002,
            f"ss://{ss_legacy}#GB",
            "hy2://uuid-2@203.0.113.9:443?insecure=1#JP",
            "tuic://uuid-3:pw@203.0.113.10:443#FI",
            # Duplicate of vless above:
            "vless://uuid-1@185.146.173.59:443?security=tls#NL 🇳🇱",
            # Blocked schemes (must NEVER pass):
            "socks://Og==@5.255.113.177:1080#NL",
            "socks5://user:pass@5.255.113.178:1080#DE",
            "socks4://5.255.113.179:1080#US",
            "happ://crypt5/abcdef#Global",
            "slipnet-enc://AX3B/tkK#Global",
            "ssr://MTA5LjEwNC4xNTMuNDM6MzMzMzY=#NL",
            # Malformed upstream line:
            "trojan://8r<[9'l6hAO#Global 🌐",
        ]
    )

    records, skipped = parse_v2ray_lines(sample_text, category="verified", ranked=True)
    protocols = [r.protocol for r in records]
    assert protocols == [
        "vmess",
        "vmess",
        "vless",
        "trojan",
        "shadowsocks",
        "shadowsocks",
        "hysteria2",
        "tuic",
    ]
    assert skipped == 7
    assert records[0].country == "US"
    assert records[0].rank == 1
    assert records[2].country == "NL"
    assert extract_country_from_uri(ss_sip002) == "DE"
    assert validate_v2ray_uri("socks5://1.2.3.4:1080") is None
