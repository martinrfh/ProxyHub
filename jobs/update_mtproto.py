from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from jobs import run_cli  # noqa: E402
from providers.mtproto import MTProtoProvider  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    return run_cli(
        providers=[MTProtoProvider()],
        log_filename="cron_mtproto.log",
        description="Update MTProto proxies from upstream repository.",
        argv=argv,
    )


if __name__ == "__main__":
    raise SystemExit(main())
