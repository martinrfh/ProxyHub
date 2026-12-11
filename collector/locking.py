from __future__ import annotations

import os
from pathlib import Path
from typing import IO


class JobLock:
    """Cross-platform non-blocking exclusive file lock for Cron job serialization."""

    def __init__(self, lock_dir: Path, name: str) -> None:
        self.lock_dir = lock_dir
        self.lock_path = lock_dir / f"{name}.lock"
        self._fp: IO[bytes] | None = None
        self.acquired = False

    def acquire(self) -> bool:
        """Attempt to acquire an exclusive non-blocking lock. Returns False if busy."""
        if self.acquired:
            return True
        self.lock_dir.mkdir(parents=True, exist_ok=True)
        fp = open(self.lock_path, "a+b")
        try:
            if os.name == "nt":
                import msvcrt

                fp.seek(0, os.SEEK_END)
                if fp.tell() == 0:
                    fp.write(b"\0")
                    fp.flush()
                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            fp.close()
            self._fp = None
            self.acquired = False
            return False

        self._fp = fp
        self.acquired = True
        return True

    def release(self) -> None:
        """Release the lock and close the underlying file descriptor."""
        if self._fp is None:
            self.acquired = False
            return
        fp = self._fp
        self._fp = None
        self.acquired = False
        try:
            if os.name == "nt":
                import msvcrt

                fp.seek(0)
                msvcrt.locking(fp.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fp.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            fp.close()

    def __enter__(self) -> JobLock:
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.release()
