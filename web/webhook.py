from __future__ import annotations

import asyncio
import atexit
import hmac
import logging
import threading
from typing import Any, Callable

from flask import Flask, Response, jsonify, request
from telegram import Update
from telegram.ext import Application

from bot.main import build_application
from config import Settings, configure_logging, load_settings
from database.db import Database
from services.user_service import UserService

logger = logging.getLogger("proxy_hub.web")

_MAX_WEBHOOK_BODY_BYTES = 256 * 1024


class WebhookBridge:
    """Thread-safe bridge running PTB async updates on a single worker event loop."""

    def __init__(self, settings: Settings, db: Database) -> None:
        self._settings = settings
        self._db = db
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._app: Application | None = None
        self._closed = False
        self._atexit_registered = False

    def _ensure_started(self) -> tuple[asyncio.AbstractEventLoop, Application]:
        with self._lock:
            if self._loop is not None and self._app is not None and not self._closed:
                return self._loop, self._app

            loop = asyncio.new_event_loop()
            ready_event = threading.Event()

            def _run_loop() -> None:
                asyncio.set_event_loop(loop)
                ready_event.set()
                loop.run_forever()

            thread = threading.Thread(
                target=_run_loop, name="ptb-webhook-loop", daemon=True
            )
            thread.start()
            ready_event.wait(timeout=5.0)

            try:
                app = build_application(settings=self._settings, db=self._db)
                future = asyncio.run_coroutine_threadsafe(app.initialize(), loop)
                try:
                    future.result(timeout=20.0)
                except Exception:
                    future.cancel()
                    raise
            except Exception:
                try:
                    if loop.is_running():
                        loop.call_soon_threadsafe(loop.stop)
                except Exception:
                    pass
                thread.join(timeout=2.0)
                try:
                    if not loop.is_closed():
                        loop.close()
                except Exception:
                    pass
                raise

            self._loop = loop
            self._thread = thread
            self._app = app
            self._closed = False
            if not self._atexit_registered:
                atexit.register(self.shutdown)
                self._atexit_registered = True
            return loop, app

    def warm(self) -> bool:
        """Eagerly initialize the PTB Application and warm the Telegram HTTPX pool."""
        self._ensure_started()
        return True

    def process(self, payload: dict[str, Any]) -> None:
        """Deserialize and process a single Telegram update dict synchronously."""
        loop, app = self._ensure_started()

        async def _handle() -> None:
            update = Update.de_json(payload, app.bot)
            if update is not None:
                await app.process_update(update)

        future = asyncio.run_coroutine_threadsafe(_handle(), loop)
        try:
            future.result(timeout=25.0)
        except Exception:
            future.cancel()
            raise

    def shutdown(self) -> None:
        """Stop the PTB Application and background event loop cleanly."""
        with self._lock:
            if self._closed or self._loop is None or self._app is None:
                return
            self._closed = True
            loop = self._loop
            app = self._app
            thread = self._thread
            self._loop = None
            self._app = None
            self._thread = None

            try:
                if loop.is_running():
                    fut = asyncio.run_coroutine_threadsafe(app.shutdown(), loop)
                    try:
                        fut.result(timeout=10.0)
                    except Exception:
                        fut.cancel()
                        raise
                    finally:
                        loop.call_soon_threadsafe(loop.stop)
            except Exception as exc:
                logger.warning("Webhook bridge shutdown warning: %s", exc)
            finally:
                if thread is not None and thread.is_alive():
                    thread.join(timeout=5.0)
                try:
                    if not loop.is_closed() and not loop.is_running():
                        loop.close()
                except Exception:
                    pass
                if self._atexit_registered:
                    try:
                        atexit.unregister(self.shutdown)
                    except Exception:
                        pass
                    self._atexit_registered = False


def create_app(
    settings: Settings | None = None,
    db: Database | None = None,
    processor: Callable[[dict[str, Any]], None] | None = None,
) -> Flask:
    """Create the Flask WSGI application handling Telegram webhook updates."""
    resolved_settings = settings or load_settings()
    configure_logging(resolved_settings, log_filename="webhook.log")

    resolved_db = db or Database(resolved_settings.database_path)
    resolved_db.initialize()
    user_service = UserService(resolved_db)

    bridge = (
        None if processor is not None else WebhookBridge(resolved_settings, resolved_db)
    )
    dispatch: Callable[[dict[str, Any]], None] = (
        processor if processor is not None else bridge.process  # type: ignore[union-attr]
    )

    flask_app = Flask(__name__)
    flask_app.config["MAX_CONTENT_LENGTH"] = _MAX_WEBHOOK_BODY_BYTES

    @flask_app.get("/health")
    def health() -> tuple[Response, int]:
        if request.args.get("warm") in {"1", "true", "yes"}:
            if bridge is not None:
                try:
                    bridge.warm()
                except Exception as exc:
                    logger.warning("Health warm-up failed: %s", exc)
                    return jsonify({"status": "degraded", "warmed": False}), 503
            return jsonify({"status": "ok", "warmed": True}), 200
        return jsonify({"status": "ok"}), 200

    @flask_app.post("/webhook")
    def webhook() -> tuple[Response, int]:
        expected_secret = resolved_settings.webhook_secret
        if not expected_secret:
            logger.error("Webhook rejected: WEBHOOK_SECRET is not configured")
            return jsonify({"ok": False, "error": "webhook not configured"}), 503

        provided_secret = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not provided_secret or not hmac.compare_digest(
            provided_secret.encode("utf-8"), expected_secret.encode("utf-8")
        ):
            logger.warning("Webhook rejected: invalid secret token header")
            return jsonify({"ok": False, "error": "forbidden"}), 403

        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify({"ok": False, "error": "invalid json payload"}), 400

        update_id = payload.get("update_id")
        if not isinstance(update_id, int) or isinstance(update_id, bool):
            return jsonify({"ok": False, "error": "missing update_id"}), 400

        if not user_service.mark_update_processed(update_id):
            logger.info("Duplicate update ignored: update_id=%d", update_id)
            return jsonify({"ok": True, "duplicate": True}), 200

        try:
            dispatch(payload)
        except Exception as exc:
            logger.error("Error processing update_id=%d: %s", update_id, exc)
            try:
                user_service.unmark_update_processed(update_id)
            except Exception as unmark_exc:
                logger.warning(
                    "Could not unmark failed update_id=%d: %s", update_id, unmark_exc
                )
            return jsonify({"ok": False, "error": "internal error"}), 500

        return jsonify({"ok": True}), 200

    return flask_app
