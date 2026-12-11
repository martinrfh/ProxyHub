from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import re
from typing import Any
from urllib.parse import parse_qs, unquote, urlencode, urlsplit

from providers.base import MTProtoRecord, V2RayRecord

ALLOWED_V2RAY_SCHEMES: dict[str, str] = {
    "vless": "vless",
    "vmess": "vmess",
    "trojan": "trojan",
    "ss": "shadowsocks",
    "hy2": "hysteria2",
    "hysteria2": "hysteria2",
    "tuic": "tuic",
}

BLOCKED_V2RAY_SCHEMES: frozenset[str] = frozenset(
    {"socks", "socks4", "socks4a", "socks5", "socks5h", "happ", "slipnet-enc", "ssr"}
)

_HOSTNAME_LABEL_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?$")
_HEX_RE = re.compile(r"^[0-9a-fA-F]+$")
_BASE64URL_RE = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")
_COUNTRY_TOKEN_RE = re.compile(r"(?:^|[\s\[\(\|,-])([A-Z]{2})(?:$|[\s\]\)\|,-])")
_SCHEME_RE = re.compile(r"^([A-Za-z][A-Za-z0-9+.-]*)://(.*)$")


def _decode_base64_flexible(payload: str) -> bytes | None:
    cleaned = payload.strip()
    if not cleaned:
        return None
    normalized = cleaned.replace("-", "+").replace("_", "/")
    pad = "=" * (-len(normalized) % 4)
    try:
        return base64.b64decode(normalized + pad, validate=True)
    except Exception:
        return None


def validate_server(server: Any) -> str | None:
    """Validate an IPv4, IPv6, or DNS hostname; return stripped value or None."""
    if not isinstance(server, str):
        return None
    candidate = server.strip()
    if not candidate or len(candidate) > 253:
        return None
    if any(ch.isspace() or ord(ch) < 32 for ch in candidate):
        return None
    if candidate.startswith("[") and candidate.endswith("]"):
        candidate = candidate[1:-1]
    try:
        ipaddress.ip_address(candidate)
        return candidate
    except ValueError:
        pass
    host = candidate.rstrip(".")
    if not host or "/" in host or ":" in host or "@" in host:
        return None
    labels = host.split(".")
    if all(_HOSTNAME_LABEL_RE.match(label) for label in labels):
        return host
    return None


def validate_port(port: Any) -> int | None:
    """Validate TCP/UDP port integer in range 1..65535."""
    if isinstance(port, bool):
        return None
    try:
        value = int(str(port).strip()) if isinstance(port, str) else int(port)
    except (TypeError, ValueError):
        return None
    if 1 <= value <= 65535:
        return value
    return None


def validate_mtproto_secret(secret: Any) -> str | None:
    """Validate classic, dd-secure, FakeTLS (ee...), or base64url MTProto secrets."""
    if not isinstance(secret, str):
        return None
    candidate = secret.strip()
    if not candidate or any(ch.isspace() or ord(ch) < 32 for ch in candidate):
        return None

    lowered = candidate.lower()
    if _HEX_RE.match(lowered):
        length = len(lowered)
        if length == 32:
            return lowered
        if length == 34 and lowered.startswith("dd"):
            return lowered
        if length >= 34 and length % 2 == 0 and lowered.startswith("ee"):
            return lowered
        return None

    if _BASE64URL_RE.match(candidate) and len(candidate) >= 22:
        raw = _decode_base64_flexible(candidate)
        if raw is not None and len(raw) >= 16:
            return candidate
    return None


def infer_mtproto_type(secret: str, explicit_type: Any = None) -> str:
    """Determine MTProto proxy type from explicit metadata or secret prefix."""
    if isinstance(explicit_type, str):
        norm = explicit_type.strip().lower()
        if norm in {"classic", "secure", "faketls"}:
            return norm
    lowered = secret.lower()
    if _HEX_RE.match(lowered):
        if lowered.startswith("ee") and len(lowered) >= 34:
            return "faketls"
        if lowered.startswith("dd") and len(lowered) == 34:
            return "secure"
        if len(lowered) == 32:
            return "classic"
    return "unknown"


def build_tme_proxy_link(server: str, port: int, secret: str) -> str:
    """Build a URL-encoded clickable https://t.me/proxy link."""
    query = urlencode({"server": server, "port": str(port), "secret": secret})
    return f"https://t.me/proxy?{query}"


def _clean_country(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    code = value.strip().upper()
    if len(code) == 2 and code.isalpha():
        return code
    return None


def _safe_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_mtproto_json(
    data: Any, category: str
) -> tuple[list[MTProtoRecord], int]:
    """Parse and deduplicate MTProto JSON array into MTProtoRecord objects."""
    if isinstance(data, dict) and isinstance(data.get("proxies"), list):
        items = data["proxies"]
    elif isinstance(data, list):
        items = data
    else:
        return [], 1

    records: list[MTProtoRecord] = []
    seen: set[tuple[str, int, str]] = set()
    skipped = 0

    for item in items:
        if not isinstance(item, dict):
            skipped += 1
            continue
        server = validate_server(item.get("server"))
        port = validate_port(item.get("port"))
        secret = validate_mtproto_secret(item.get("secret"))
        if server is None or port is None or secret is None:
            skipped += 1
            continue

        dedup_key = (server.lower(), port, secret)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        records.append(
            MTProtoRecord(
                server=server,
                port=port,
                secret=secret,
                proxy_type=infer_mtproto_type(secret, item.get("type")),
                category=category,
                rank=None,
                country=_clean_country(item.get("country")),
                rtt_ms=_safe_int(item.get("rtt_ms")),
                uptime=_safe_float(item.get("uptime")),
                checks=_safe_int(item.get("checks")),
            )
        )

    return records, skipped


def parse_mtproto_link_lines(
    text: str,
    category: str,
    enrichment_map: dict[tuple[str, int, str], MTProtoRecord] | None = None,
) -> tuple[list[MTProtoRecord], int]:
    """Parse tg://proxy and https://t.me/proxy lines, preserving 1-based rank."""
    records: list[MTProtoRecord] = []
    seen: set[tuple[str, int, str]] = set()
    skipped = 0
    rank = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue

        lowered = line.lower()
        if not (
            lowered.startswith("tg://proxy")
            or lowered.startswith("https://t.me/proxy")
            or lowered.startswith("http://t.me/proxy")
        ):
            skipped += 1
            continue

        parsed = urlsplit(line)
        params = parse_qs(parsed.query, keep_blank_values=False)
        server = validate_server(params.get("server", [None])[0])
        port = validate_port(params.get("port", [None])[0])
        secret = validate_mtproto_secret(params.get("secret", [None])[0])
        if server is None or port is None or secret is None:
            skipped += 1
            continue

        dedup_key = (server.lower(), port, secret)
        if dedup_key in seen:
            continue
        seen.add(dedup_key)

        rank += 1
        enriched = enrichment_map.get(dedup_key) if enrichment_map else None
        records.append(
            MTProtoRecord(
                server=server,
                port=port,
                secret=secret,
                proxy_type=(
                    enriched.proxy_type
                    if enriched is not None
                    else infer_mtproto_type(secret)
                ),
                category=category,
                rank=rank,
                country=enriched.country if enriched is not None else None,
                rtt_ms=enriched.rtt_ms if enriched is not None else None,
                uptime=enriched.uptime if enriched is not None else None,
                checks=enriched.checks if enriched is not None else None,
            )
        )

    return records, skipped


def _extract_country_from_text(text: str) -> str | None:
    match = _COUNTRY_TOKEN_RE.search(text)
    if match:
        code = match.group(1)
        if code.isalpha():
            return code
    return None


def extract_country_from_uri(uri: str) -> str | None:
    """Extract a 2-letter country code from URI remark fragment or VMess JSON ps."""
    if "#" in uri:
        fragment = unquote(uri.split("#", 1)[1])
        country = _extract_country_from_text(fragment)
        if country:
            return country

    if uri.lower().startswith("vmess://"):
        body = uri[8:].split("#", 1)[0].strip()
        if "@" not in body:
            raw = _decode_base64_flexible(body)
            if raw is not None:
                try:
                    obj = json.loads(raw.decode("utf-8", errors="replace"))
                    if isinstance(obj, dict) and isinstance(obj.get("ps"), str):
                        return _extract_country_from_text(obj["ps"])
                except json.JSONDecodeError:
                    pass
    return None


def _validate_vmess_body(body: str) -> tuple[bool, str | None]:
    if "@" in body:
        return _validate_standard_authority(f"vmess://{body}"), None
    raw = _decode_base64_flexible(body)
    if raw is None:
        return False, None
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, None
    if not isinstance(obj, dict):
        return False, None
    if validate_server(obj.get("add")) is None:
        return False, None
    if validate_port(obj.get("port")) is None:
        return False, None
    uuid_val = obj.get("id")
    if not (isinstance(uuid_val, str) and bool(uuid_val.strip())):
        return False, None
    ps = obj.get("ps")
    country = _extract_country_from_text(ps) if isinstance(ps, str) else None
    return True, country


def _validate_ss_body(body: str) -> bool:
    authority_part = body.split("?", 1)[0]
    if "@" in authority_part:
        userinfo, hostport = authority_part.rsplit("@", 1)
        if not userinfo.strip():
            return False
        return _validate_hostport(hostport)
    raw = _decode_base64_flexible(authority_part)
    if raw is None:
        return False
    try:
        decoded = raw.decode("utf-8")
    except UnicodeDecodeError:
        return False
    if "@" not in decoded:
        return False
    userinfo, hostport = decoded.rsplit("@", 1)
    return bool(userinfo.strip()) and _validate_hostport(hostport)


def _validate_hostport(hostport: str) -> bool:
    if ":" not in hostport:
        return False
    if hostport.startswith("["):
        end_idx = hostport.find("]")
        if end_idx == -1 or end_idx + 1 >= len(hostport) or hostport[end_idx + 1] != ":":
            return False
        host = hostport[1:end_idx]
        port = hostport[end_idx + 2 :]
    else:
        host, port = hostport.rsplit(":", 1)
    return validate_server(host) is not None and validate_port(port) is not None


def _validate_standard_authority(uri_without_fragment: str) -> bool:
    try:
        parsed = urlsplit(uri_without_fragment)
    except ValueError:
        return False
    if not parsed.netloc or "@" not in parsed.netloc:
        return False
    userinfo, _ = parsed.netloc.rsplit("@", 1)
    if not userinfo.strip():
        return False
    return (
        validate_server(parsed.hostname) is not None
        and validate_port(parsed.port) is not None
    )


def _validate_v2ray_with_country(uri: str) -> tuple[str, str, str, str | None] | None:
    if not isinstance(uri, str):
        return None
    normalized = uri.strip()
    if not normalized:
        return None

    match = _SCHEME_RE.match(normalized)
    if not match:
        return None
    scheme = match.group(1).lower()
    if scheme in BLOCKED_V2RAY_SCHEMES or scheme not in ALLOWED_V2RAY_SCHEMES:
        return None

    pre_fragment = normalized.split("#", 1)[0]
    if any(ch.isspace() or ord(ch) < 32 for ch in pre_fragment):
        return None

    body = pre_fragment.split("://", 1)[1]
    if not body:
        return None

    vmess_country: str | None = None
    if scheme == "vmess":
        valid, vmess_country = _validate_vmess_body(body)
    elif scheme == "ss":
        valid = _validate_ss_body(body)
    else:
        valid = _validate_standard_authority(pre_fragment)

    if not valid:
        return None

    country: str | None = None
    if "#" in normalized:
        fragment = unquote(normalized.split("#", 1)[1])
        country = _extract_country_from_text(fragment)
    if country is None:
        country = vmess_country

    protocol = ALLOWED_V2RAY_SCHEMES[scheme]
    uri_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return normalized, protocol, uri_hash, country


def validate_v2ray_uri(uri: str) -> tuple[str, str, str] | None:
    """Validate a V2Ray URI and return (normalized_uri, protocol, sha256_hash) or None."""
    parsed = _validate_v2ray_with_country(uri)
    if parsed is None:
        return None
    normalized, protocol, uri_hash, _ = parsed
    return normalized, protocol, uri_hash


def parse_v2ray_lines(
    text: str, category: str, ranked: bool = False
) -> tuple[list[V2RayRecord], int]:
    """Parse V2Ray URI lines, skipping headers/comments and blocked schemes."""
    records: list[V2RayRecord] = []
    seen_hashes: set[str] = set()
    skipped = 0
    rank = 0

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("//"):
            continue

        validated = _validate_v2ray_with_country(line)
        if validated is None:
            skipped += 1
            continue

        normalized_uri, protocol, uri_hash, country = validated
        if uri_hash in seen_hashes:
            continue
        seen_hashes.add(uri_hash)

        rank += 1
        records.append(
            V2RayRecord(
                uri_hash=uri_hash,
                configuration_uri=normalized_uri,
                protocol=protocol,
                category=category,
                rank=rank if ranked else None,
                country=country,
            )
        )

    return records, skipped
