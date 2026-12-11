from __future__ import annotations

from pathlib import Path
from typing import Any

from config import Settings
from database.db import Database
from web.webhook import create_app


def _test_settings(tmp_path: Path, secret: str = "wh_secret_123456") -> Settings:
    return Settings(
        base_dir=tmp_path,
        bot_token="1234567:ABCDEFGHIJKLMNOPQRSTUVWX",
        webhook_url="https://example.com/webhook",
        webhook_secret=secret,
        database_path=tmp_path / "webhook.db",
        log_dir=tmp_path / "logs",
        log_level="INFO",
        http_timeout_seconds=10.0,
        http_max_retries=1,
        lock_dir=tmp_path / "locks",
        rate_limit_requests=20,
        rate_limit_window_seconds=60,
    )


def test_webhook_health_auth_validation_and_deduplication(tmp_path: Path) -> None:
    processed: list[dict[str, Any]] = []
    settings = _test_settings(tmp_path)
    db = Database(settings.database_path)
    app = create_app(settings=settings, db=db, processor=processed.append)
    client = app.test_client()

    # Health check
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.get_json() == {"status": "ok"}

    # Missing / wrong secret -> 403
    assert client.post("/webhook", json={"update_id": 1}).status_code == 403
    assert (
        client.post(
            "/webhook",
            json={"update_id": 1},
            headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"},
        ).status_code
        == 403
    )

    headers = {"X-Telegram-Bot-Api-Secret-Token": "wh_secret_123456"}

    # Malformed payloads -> 400
    assert client.post("/webhook", data="not-json", headers=headers).status_code == 400
    assert client.post("/webhook", json={"foo": "bar"}, headers=headers).status_code == 400

    # Valid update processed once, duplicate update_id ignored cleanly
    r1 = client.post("/webhook", json={"update_id": 4242, "message": {}}, headers=headers)
    assert r1.status_code == 200
    assert r1.get_json() == {"ok": True}

    r2 = client.post("/webhook", json={"update_id": 4242, "message": {}}, headers=headers)
    assert r2.status_code == 200
    assert r2.get_json() == {"ok": True, "duplicate": True}
    assert len(processed) == 1


def test_webhook_unconfigured_secret_and_processor_error(tmp_path: Path) -> None:
    # Empty WEBHOOK_SECRET must refuse requests (503)
    app_unconfigured = create_app(
        settings=_test_settings(tmp_path, secret=""),
        db=Database(tmp_path / "u.db"),
        processor=lambda _: None,
    )
    assert app_unconfigured.test_client().post("/webhook", json={"update_id": 1}).status_code == 503

    def failing_processor(_payload: dict[str, Any]) -> None:
        raise RuntimeError("handler boom")

    app_err = create_app(
        settings=_test_settings(tmp_path),
        db=Database(tmp_path / "e.db"),
        processor=failing_processor,
    )
    r_err = app_err.test_client().post(
        "/webhook",
        json={"update_id": 777},
        headers={"X-Telegram-Bot-Api-Secret-Token": "wh_secret_123456"},
    )
    assert r_err.status_code == 500
    assert r_err.get_json() == {"ok": False, "error": "internal error"}

    # Failed 500 must unmark update_id so Telegram retry can succeed instead of dropping as duplicate
    attempts = {"n": 0}

    def flaky_processor(_payload: dict[str, Any]) -> None:
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise RuntimeError("transient boom")

    app_retry = create_app(
        settings=_test_settings(tmp_path),
        db=Database(tmp_path / "retry.db"),
        processor=flaky_processor,
    )
    c_retry = app_retry.test_client()
    hdrs = {"X-Telegram-Bot-Api-Secret-Token": "wh_secret_123456"}
    assert c_retry.post("/webhook", json={"update_id": 888}, headers=hdrs).status_code == 500
    r_retry = c_retry.post("/webhook", json={"update_id": 888}, headers=hdrs)
    assert r_retry.status_code == 200
    assert r_retry.get_json() == {"ok": True}
    assert attempts["n"] == 2

    # Non-ASCII secret header must cleanly return 403 (never 500 TypeError)
    r_non_ascii = c_retry.post(
        "/webhook",
        json={"update_id": 889},
        headers={"X-Telegram-Bot-Api-Secret-Token": "تست-غیر-اسکی"},
    )
    assert r_non_ascii.status_code == 403

    # Health warm endpoint returns 200
    r_warm = c_retry.get("/health?warm=1")
    assert r_warm.status_code == 200
    assert r_warm.get_json() == {"status": "ok", "warmed": True}
