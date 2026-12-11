from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Iterable

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent

_BOT_TOKEN_RE = re.compile(r"\b\d{6,}:[A-Za-z0-9_-]{20,}\b")
_MTPROTO_SECRET_RE = re.compile(r"(secret=)([^\s&\"']+)", re.IGNORECASE)
_PROXY_URI_RE = re.compile(
    r"(?:vless|vmess|trojan|ss|ssr|hy2|hysteria2|tuic|socks\d?[a-z]?)://\S+",
    re.IGNORECASE,
)


def _resolve_path(raw: str, default: str) -> Path:
    candidate = Path((raw or default).strip() or default)
    if candidate.is_absolute():
        return candidate
    return BASE_DIR / candidate


def _parse_int(raw: str | None, default: int, minimum: int = 0) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        return default
    return max(value, minimum)


def _parse_float(raw: str | None, default: float, minimum: float = 0.1) -> float:
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw.strip())
    except ValueError:
        return default
    return max(value, minimum)


def _normalize_channel(raw: str | None, default: str = "@deadbutterflly") -> str:
    if raw is None:
        return default
    cleaned = raw.strip()
    if not cleaned or cleaned.lower() in {"none", "off", "disabled"}:
        return ""
    if cleaned.startswith("@") or cleaned.startswith("-"):
        return cleaned
    return f"@{cleaned}"


@dataclass(frozen=True)
class Settings:
    """Application configuration loaded from environment variables and `.env`."""

    base_dir: Path
    bot_token: str
    webhook_url: str
    webhook_secret: str
    database_path: Path
    log_dir: Path
    log_level: str
    http_timeout_seconds: float
    http_max_retries: int
    lock_dir: Path
    rate_limit_requests: int
    rate_limit_window_seconds: int
    required_channel: str = "@deadbutterflly"


def load_settings(env_path: Path | str | None = None) -> Settings:
    """Load settings from `.env` (if present) and process environment variables."""
    target_env = Path(env_path) if env_path is not None else BASE_DIR / ".env"
    if target_env.is_file():
        load_dotenv(dotenv_path=target_env, override=False)

    return Settings(
        base_dir=BASE_DIR,
        bot_token=os.environ.get("BOT_TOKEN", "").strip(),
        webhook_url=os.environ.get("WEBHOOK_URL", "").strip(),
        webhook_secret=os.environ.get("WEBHOOK_SECRET", "").strip(),
        database_path=_resolve_path(
            os.environ.get("DATABASE_PATH", ""), "data/proxy_hub.db"
        ),
        log_dir=_resolve_path(os.environ.get("LOG_DIR", ""), "logs"),
        log_level=os.environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        http_timeout_seconds=_parse_float(
            os.environ.get("HTTP_TIMEOUT_SECONDS"), 15.0, minimum=1.0
        ),
        http_max_retries=_parse_int(
            os.environ.get("HTTP_MAX_RETRIES"), 2, minimum=0
        ),
        lock_dir=_resolve_path(os.environ.get("LOCK_DIR", ""), "data/locks"),
        rate_limit_requests=_parse_int(
            os.environ.get("RATE_LIMIT_REQUESTS"), 20, minimum=1
        ),
        rate_limit_window_seconds=_parse_int(
            os.environ.get("RATE_LIMIT_WINDOW_SECONDS"), 60, minimum=1
        ),
        required_channel=_normalize_channel(
            os.environ.get("REQUIRED_CHANNEL"), "@deadbutterflly"
        ),
    )


class RedactingFormatter(logging.Formatter):
    """Log formatter that masks bot tokens, MTProto secrets, V2Ray URIs, and secrets."""

    def __init__(
        self,
        fmt: str | None = None,
        datefmt: str | None = None,
        secrets: Iterable[str] = (),
    ) -> None:
        super().__init__(fmt=fmt, datefmt=datefmt)
        self._secrets: tuple[str, ...] = tuple(
            sorted({s for s in secrets if s and len(s) >= 4}, key=len, reverse=True)
        )

    def redact(self, text: str) -> str:
        """Redact sensitive tokens, secrets, and configuration URIs from text."""
        if not text:
            return text
        masked = _BOT_TOKEN_RE.sub("[REDACTED_TOKEN]", text)
        masked = _MTPROTO_SECRET_RE.sub(r"\1[REDACTED]", masked)
        masked = _PROXY_URI_RE.sub("[REDACTED_URI]", masked)
        for secret in self._secrets:
            if secret in masked:
                masked = masked.replace(secret, "[REDACTED]")
        return masked

    def format(self, record: logging.LogRecord) -> str:
        rendered = super().format(record)
        return self.redact(rendered)


def configure_logging(
    settings: Settings, log_filename: str = "proxy_hub.log"
) -> logging.Logger:
    """Configure the `proxy_hub` logger with redacted stream and rotating file handlers."""
    logger = logging.getLogger("proxy_hub")
    level = getattr(logging, settings.log_level, logging.INFO)
    logger.setLevel(level)
    logger.propagate = False

    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    formatter = RedactingFormatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        secrets=(settings.bot_token, settings.webhook_secret),
    )

    stream_handler = logging.StreamHandler()
    stream_handler.setLevel(level)
    stream_handler.setFormatter(formatter)
    logger.addHandler(stream_handler)

    try:
        settings.log_dir.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            settings.log_dir / log_filename,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        logger.addHandler(file_handler)
    except OSError as exc:
        logger.warning("File logging disabled (%s); continuing with stream logging", exc)

    return logger
