from __future__ import annotations

import hashlib
from pathlib import Path

from database.db import Database
from database.models import SQLiteUpdateStore
from providers.base import (
    CategoryFetchResult,
    MTProtoRecord,
    ProviderFetchResult,
    SourceMetadata,
    V2RayRecord,
)
from services.config_service import ConfigService
from services.proxy_service import ProxyService
from services.user_service import UserService


def _seed_db(tmp_path: Path) -> Database:
    db = Database(tmp_path / "services.db")
    db.initialize()
    store = SQLiteUpdateStore(db)

    store.apply_provider_result(
        ProviderFetchResult(
            metadata=SourceMetadata("mtproto", '"m1"', "2026-12-02T16:00:00Z", 100),
            categories={
                "resilient": CategoryFetchResult(
                    category="resilient",
                    records=[
                        MTProtoRecord("1.1.1.1", 443, "a" * 32, "classic", "resilient", None, "DE", 120, 0.99, 96),
                        MTProtoRecord("2.2.2.2", 443, "ee" + "b" * 32, "faketls", "resilient", None, "NL", 90, 1.0, 96),
                    ],
                    downloaded_count=2,
                    skipped_invalid_count=0,
                ),
                "top100": CategoryFetchResult(
                    category="top100",
                    records=[
                        MTProtoRecord("2.2.2.2", 443, "ee" + "b" * 32, "faketls", "top100", 1, "NL", 90, 1.0, 96),
                        MTProtoRecord("1.1.1.1", 443, "a" * 32, "classic", "top100", 2, "DE", 120, 0.99, 96),
                    ],
                    downloaded_count=2,
                    skipped_invalid_count=0,
                ),
                "fast": CategoryFetchResult(
                    category="fast",
                    records=[
                        MTProtoRecord("3.3.3.3", 8443, "dd" + "c" * 32, "secure", "fast", None, "FI", 55, 0.95, 48),
                    ],
                    downloaded_count=1,
                    skipped_invalid_count=0,
                ),
            },
        )
    )

    uris = [
        ("vless://u1@1.1.1.1:443#DE", "vless", "verified", None, "DE"),
        ("vless://u2@1.1.1.2:443#NL", "vless", "verified", None, "NL"),
        ("vmess://u3@1.1.1.3:80#US", "vmess", "verified", None, "US"),
        ("trojan://p@1.1.1.4:443#SG", "trojan", "top100", 1, "SG"),
    ]
    v_verified = [
        V2RayRecord(hashlib.sha256(u.encode()).hexdigest(), u, p, cat, r, c)
        for u, p, cat, r, c in uris
        if cat == "verified"
    ]
    v_top100 = [
        V2RayRecord(hashlib.sha256(u.encode()).hexdigest(), u, p, cat, r, c)
        for u, p, cat, r, c in uris
        if cat == "top100"
    ]
    store.apply_provider_result(
        ProviderFetchResult(
            metadata=SourceMetadata("v2ray", '"v1"', "2026-12-02T16:00:00Z", 200),
            categories={
                "verified": CategoryFetchResult("verified", v_verified, 3, 0),
                "top100": CategoryFetchResult("top100", v_top100, 1, 0),
            },
            extra_metadata={
                "subscriptions": {
                    "verified": {
                        "configs_txt": "https://example.test/verified/configs.txt",
                        "configs_base64": "https://example.test/verified/configs_base64.txt",
                    }
                }
            },
        )
    )
    return db


def test_proxy_service_queries(tmp_path: Path) -> None:
    db = _seed_db(tmp_path)
    svc = ProxyService(db)

    rand_p = svc.get_random_proxy("resilient")
    assert rand_p is not None
    assert rand_p.tme_link.startswith("https://t.me/proxy?")

    top = svc.get_top_proxies(limit=10)
    assert [p.rank for p in top] == [1, 2]
    assert top[0].server == "2.2.2.2"

    fast = svc.get_proxies_by_category("fast")
    assert len(fast) == 1 and fast[0].proxy_type == "secure"

    assert svc.count_unique_active() == 3
    assert svc.count_by_category() == {"fast": 1, "resilient": 2, "top100": 2}
    assert svc.get_source_status() is not None
    assert svc.get_source_status().status == "ok"


def test_config_service_protocols_and_subscriptions(tmp_path: Path) -> None:
    db = _seed_db(tmp_path)
    svc = ConfigService(db)

    assert svc.get_available_protocols("verified") == [("vless", 2), ("vmess", 1)]
    assert svc.get_random_config("verified", protocol="vmess").protocol == "vmess"
    assert svc.get_configs_by_category("top100")[0].protocol == "trojan"
    assert svc.count_unique_active() == 4

    subs = svc.get_subscription_urls()
    assert subs["verified"]["configs_base64"] == "https://example.test/verified/configs_base64.txt"
    assert "configs_txt" in subs["fast"]


def test_user_service_menu_rate_limit_and_dedup(tmp_path: Path) -> None:
    db = _seed_db(tmp_path)
    svc = UserService(db)

    u = svc.touch_user(1001, username="alice")
    assert u.telegram_id == 1001
    assert u.username == "alice"
    assert svc.get_menu_message(1001) is None

    svc.set_menu_message(1001, chat_id=1001, message_id=77)
    assert svc.get_menu_message(1001) == (1001, 77)

    assert svc.get_user_language(1001) is None
    svc.set_user_language(1001, "fa")
    assert svc.get_user_language(1001) == "fa"
    svc.set_user_language(1001, "en")
    assert svc.get_user_language(1001) == "en"

    # Rate limiter: 2 requests per 60s
    assert svc.check_and_increment_rate_limit(1001, max_requests=2, window_seconds=60, now_ts=1000) == (True, 0)
    assert svc.check_and_increment_rate_limit(1001, max_requests=2, window_seconds=60, now_ts=1010) == (True, 0)
    allowed, retry_after = svc.check_and_increment_rate_limit(
        1001, max_requests=2, window_seconds=60, now_ts=1020
    )
    assert allowed is False
    assert retry_after == 40

    # Window reset
    assert svc.check_and_increment_rate_limit(1001, max_requests=2, window_seconds=60, now_ts=1060) == (True, 0)

    # Update deduplication
    assert svc.mark_update_processed(55501) is True
    assert svc.mark_update_processed(55501) is False
