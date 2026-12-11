from __future__ import annotations

import argparse
from typing import Sequence

from collector.fetcher import HttpFetcher
from collector.updater import (
    InMemoryUpdateStore,
    UpdateOutcome,
    UpdateStore,
    run_provider_update,
)
from config import configure_logging, load_settings
from database.db import Database
from database.models import SQLiteUpdateStore
from providers.base import BaseProvider


def _build_parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run fetch/parse/validation in memory without writing to persistent DB.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Bypass ETag/timestamp freshness check and force full download.",
    )
    return parser


def run_cli(
    providers: Sequence[BaseProvider],
    log_filename: str,
    description: str,
    argv: Sequence[str] | None = None,
) -> int:
    """Shared Cron CLI runner for provider update scripts."""
    args = _build_parser(description).parse_args(argv)
    settings = load_settings()
    logger = configure_logging(settings, log_filename=log_filename)

    store: UpdateStore
    if args.dry_run:
        store = InMemoryUpdateStore()
    else:
        db = Database(settings.database_path)
        db.initialize()
        store = SQLiteUpdateStore(db)

    outcomes: list[UpdateOutcome] = []
    with HttpFetcher(
        timeout=settings.http_timeout_seconds,
        max_retries=settings.http_max_retries,
    ) as fetcher:
        for provider in providers:
            outcome = run_provider_update(
                provider=provider,
                fetcher=fetcher,
                store=store,
                lock_dir=settings.lock_dir,
                force=args.force,
            )
            outcomes.append(outcome)
            logger.info(
                "Summary [%s]: status=%s downloaded=%d inserted=%d skipped=%d categories=%s",
                outcome.source_name,
                outcome.status,
                outcome.downloaded_count,
                outcome.inserted_count,
                outcome.skipped_invalid_count,
                outcome.category_counts,
            )

    has_error = any(o.status == "error" for o in outcomes)
    return 1 if has_error else 0
