from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from collector.locking import JobLock  # noqa: E402
from config import configure_logging, load_settings  # noqa: E402
from database.db import Database  # noqa: E402
from database.models import SQLiteUpdateStore  # noqa: E402


def main(argv: Sequence[str] | None = None) -> int:
    """Run daily SQLite cleanup and optimization safely under a file lock."""
    parser = argparse.ArgumentParser(
        description="Clean up expired SQLite history, processed updates, and rate limits."
    )
    parser.add_argument("--history-days", type=int, default=14)
    parser.add_argument("--updates-hours", type=int, default=48)
    parser.add_argument("--rate-limit-seconds", type=int, default=3600)
    args = parser.parse_args(argv)

    settings = load_settings()
    logger = configure_logging(settings, log_filename="cron_cleanup.log")

    with JobLock(lock_dir=settings.lock_dir, name="cleanup") as lock:
        if not lock.acquired:
            logger.info("Skipping cleanup: another cleanup job holds the lock")
            return 0
        try:
            db = Database(settings.database_path)
            db.initialize()
            stats = SQLiteUpdateStore(db).cleanup(
                history_retention_days=args.history_days,
                updates_retention_hours=args.updates_hours,
                rate_limit_retention_seconds=args.rate_limit_seconds,
            )
            logger.info(
                "Cleanup complete: history=%d processed_updates=%d rate_limits=%d inactive_configs=%d",
                stats.deleted_history,
                stats.deleted_updates,
                stats.deleted_rate_limits,
                stats.deleted_inactive_configs,
            )
            return 0
        except Exception as exc:
            logger.error("Cleanup failed: %s", exc)
            return 1


if __name__ == "__main__":
    raise SystemExit(main())
