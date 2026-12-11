from __future__ import annotations

import json

import httpx

from collector.fetcher import FetchError, HttpFetcher
from providers.mtproto import MTProtoProvider
from providers.v2ray import V2RayProvider


class _ScriptedFetcher(HttpFetcher):
    """Helper backed by httpx.MockTransport for offline provider tests."""

    def __init__(self, handler, **kwargs) -> None:
        super().__init__(**kwargs)
        self._handler = handler

    def __enter__(self) -> _ScriptedFetcher:
        self._client = httpx.Client(
            transport=httpx.MockTransport(self._handler),
            timeout=self.timeout,
            follow_redirects=True,
        )
        return self


def test_http_fetcher_304_retry_and_mirror_fallback(monkeypatch) -> None:
    monkeypatch.setattr("collector.fetcher.time.sleep", lambda _: None)
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        if url == "https://primary.test/etag" and request.headers.get("If-None-Match") == '"v1"':
            return httpx.Response(304)
        if url == "https://primary.test/flaky":
            if calls.count(url) == 1:
                return httpx.Response(503)
            return httpx.Response(200, json={"ok": True}, headers={"ETag": '"v2"'})
        if url == "https://primary.test/down":
            return httpx.Response(502)
        if url == "https://mirror.test/down":
            return httpx.Response(200, text="from-mirror")
        if url == "https://primary.test/badjson":
            return httpx.Response(200, text="{not-json")
        return httpx.Response(404)

    with _ScriptedFetcher(handler, max_retries=1) as fetcher:
        r304 = fetcher.get_text("https://primary.test/etag", etag='"v1"')
        assert r304.not_modified is True

        data, r_ok = fetcher.get_json("https://primary.test/flaky")
        assert data == {"ok": True}
        assert r_ok.etag == '"v2"'

        r_mir = fetcher.get_text(
            "https://primary.test/down", mirror_url="https://mirror.test/down"
        )
        assert r_mir.text == "from-mirror"

        try:
            fetcher.get_json("https://primary.test/badjson")
            assert False, "Expected FetchError for invalid JSON"
        except FetchError:
            pass


def test_mtproto_provider_unchanged_and_partial_isolation(monkeypatch) -> None:
    monkeypatch.setattr("collector.fetcher.time.sleep", lambda _: None)
    base = "https://raw.githubusercontent.com/0xRadikal/Free-Telegram-Proxy/main"
    secret = "ee" + "1" * 32 + "63646e2e6578616d706c652e636f6d"
    index_payload = {
        "updated": "2026-12-02T15:49:12Z",
        "updated_unix": 1796226552,
        "mirror_prefix": "https://cdn.jsdelivr.net/gh/0xRadikal/Free-Telegram-Proxy@main",
        "tiers": {
            "resilient": {"files": {"proxies.json": f"{base}/resilient/proxies.json"}},
            "stable": {"files": {"proxies.json": f"{base}/stable/proxies.json"}},
            "fast": {"files": {"proxies.json": f"{base}/fast/proxies.json"}},
            "faketls": {"files": {"proxies.json": f"{base}/faketls/proxies.json"}},
        },
        "top100": f"{base}/top100.txt",
    }
    sample_entry = [
        {
            "server": "172.65.119.133",
            "port": 443,
            "secret": secret,
            "type": "faketls",
            "country": "US",
            "rtt_ms": 140,
            "uptime": 1.0,
            "checks": 96,
        }
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.endswith("/index.json"):
            if request.headers.get("If-None-Match") == '"e1"':
                return httpx.Response(304)
            return httpx.Response(200, json=index_payload, headers={"ETag": '"e1"'})
        if "fast/proxies.json" in url:
            return httpx.Response(500)
        if url.endswith("/proxies.json"):
            return httpx.Response(200, json=sample_entry)
        if url.endswith("/top100.txt"):
            return httpx.Response(
                200, text=f"tg://proxy?server=172.65.119.133&port=443&secret={secret}\n"
            )
        return httpx.Response(404)

    provider = MTProtoProvider()
    with _ScriptedFetcher(handler, max_retries=0) as fetcher:
        assert provider.check_metadata(fetcher, last_etag='"e1"') is None
        meta = provider.check_metadata(fetcher)
        assert meta is not None
        assert provider.check_metadata(fetcher, last_updated_unix=1796226552) is None

        res = provider.fetch_all(fetcher, meta)
        assert len(res.categories["resilient"].records) == 1
        assert len(res.categories["stable"].records) == 1
        assert res.categories["fast"].error is not None
        assert res.categories["fast"].records == []
        assert len(res.categories["faketls"].records) == 1
        assert len(res.categories["top100"].records) == 1
        assert res.categories["top100"].records[0].country == "US"
        assert res.categories["top100"].records[0].rank == 1


def test_v2ray_provider_curated_only_and_subscriptions(monkeypatch) -> None:
    monkeypatch.setattr("collector.fetcher.time.sleep", lambda _: None)
    requested_urls: list[str] = []
    base = "https://raw.githubusercontent.com/0xRadikal/Free-v2ray-Configs/main"
    mirror = "https://cdn.jsdelivr.net/gh/0xRadikal/Free-v2ray-Configs@main"

    index_payload = {
        "updated_at": "2026-12-02T15:49:58+00:00",
        "updated_at_unix": 1796226598,
        "mirror_base": mirror,
        "cascade_categories": {
            "verified": {
                "files": {
                    "configs_txt": f"{base}/verified/configs.txt",
                    "configs_base64": f"{base}/verified/configs_base64.txt",
                    "configs_txt_mirror": f"{mirror}/verified/configs.txt",
                    "configs_base64_mirror": f"{mirror}/verified/configs_base64.txt",
                }
            },
            "fast": {
                "files": {
                    "configs_txt": f"{base}/fast/configs.txt",
                    "configs_base64": f"{base}/fast/configs_base64.txt",
                    "configs_txt_mirror": f"{mirror}/fast/configs.txt",
                    "configs_base64_mirror": f"{mirror}/fast/configs_base64.txt",
                }
            },
            "secure": {
                "files": {
                    "configs_txt": f"{base}/secure/configs.txt",
                    "configs_base64": f"{base}/secure/configs_base64.txt",
                    "configs_txt_mirror": f"{mirror}/secure/configs.txt",
                    "configs_base64_mirror": f"{mirror}/secure/configs_base64.txt",
                }
            },
        },
        "top100": {"url": f"{base}/top100.txt", "url_mirror": f"{mirror}/top100.txt"},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        requested_urls.append(url)
        if url.endswith("/index.json"):
            return httpx.Response(200, json=index_payload, headers={"ETag": '"v-etag"'})
        return httpx.Response(
            200,
            text="\n".join(
                [
                    "#profile-title: @Raydikalx",
                    "vless://uuid-1@1.2.3.4:443?security=tls#DE",
                    "socks5://user:pass@9.9.9.9:1080#US",
                ]
            ),
        )

    provider = V2RayProvider()
    with _ScriptedFetcher(handler, max_retries=0) as fetcher:
        meta = provider.check_metadata(fetcher)
        assert meta is not None
        res = provider.fetch_all(fetcher, meta)

        assert set(res.categories.keys()) == {"verified", "fast", "secure", "top100"}
        assert all(len(c.records) == 1 for c in res.categories.values())
        assert all(c.records[0].protocol == "vless" for c in res.categories.values())
        assert res.categories["top100"].records[0].rank == 1
        assert res.categories["verified"].records[0].rank is None
        assert "subscriptions" in res.extra_metadata
        assert (
            res.extra_metadata["subscriptions"]["verified"]["configs_base64"]
            == f"{base}/verified/configs_base64.txt"
        )
        assert not any("socks" in u or "/all/" in u for u in requested_urls)
