"""The database files, kept in few pieces on the disk.

Some file systems (btrfs, on many a NAS) never write in place: every change of a page goes somewhere else. A
database that is written to all day ends up in a hundred thousand pieces, and a hard disk reads them one by one:
two gigabytes took five minutes instead of seconds. btrfs can gather a file's pieces while it is in use (it writes
them anew and only then lets go of the old ones, so a power cut in between loses nothing). That is done here, at
night, and soon after a start when it is very bad. On other file systems nothing is done.
"""

from __future__ import annotations

import logging
import os
import struct
import threading
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # not a Unix system
    fcntl = None  # type: ignore[assignment]

log = logging.getLogger("tl_server.files")

NAMES = ("server.db", "search.db", "sent.db")
FIEMAP = 0xC020660B  # FS_IOC_FIEMAP
DEFRAG_RANGE = 0x40309410  # BTRFS_IOC_DEFRAG_RANGE
START_IO = 2  # write it out now
STEP = 64 * 1024 * 1024
PIECE = 32 * 1024 * 1024  # pieces smaller than this are put together
PAUSE = 0.2  # seconds between steps: others want the disk, too
SMALL = 4 * 1024 * 1024  # files this small are not worth it
BAD, WORTH = 64 * 1024, 512 * 1024  # bytes a piece on average: at once, and at night
CHECK_EVERY, AT_MOST_EVERY = 3600.0, 12 * 3600.0
NIGHT = (3, 6)  # after the nightly rounds


def pieces(path: Path) -> int | None:
    """In how many separate places a file lies on the disk (None: cannot be told here)."""
    if fcntl is None:
        return None
    count, end, at, per = 0, None, 0, 512
    try:
        fd = os.open(path, os.O_RDONLY)
        try:
            size = os.fstat(fd).st_size
            while at < size:
                answer = bytearray(struct.pack("=QQLLLL", at, 0xFFFFFFFFFFFFFFFF - at, 0, 0, per, 0) + bytes(56 * per))
                fcntl.ioctl(fd, FIEMAP, answer)
                found = struct.unpack_from("=L", answer, 20)[0]
                if not found:
                    break
                for number in range(found):
                    logical, physical, length, _, _, flags = struct.unpack_from("=QQQQQL", answer, 32 + 56 * number)
                    if physical != end:
                        count += 1
                    end, at = physical + length, logical + length
                if flags & 1:  # the last one
                    break
        finally:
            os.close(fd)
    except OSError:
        return None
    return count


def gather(path: Path, stop: threading.Event | None = None) -> bool:
    """Put a file's pieces together. False when the file system cannot do that (or it was stopped)."""
    if fcntl is None:
        return False
    try:
        fd = os.open(path, os.O_RDWR)
    except OSError:
        return False
    try:
        size, at = os.fstat(fd).st_size, 0
        while at < size:
            fcntl.ioctl(fd, DEFRAG_RANGE, struct.pack("=QQQLL4L", at, STEP, START_IO, PIECE, 0, 0, 0, 0, 0))
            at += STEP
            if stop is not None and stop.wait(PAUSE):
                return False
    except OSError:
        return False
    finally:
        os.close(fd)
    return True


class Files:
    def __init__(self, data_dir: Path | str) -> None:
        self._dir = Path(data_dir)
        self._stop = threading.Event()
        self._last: dict[str, float] = {}

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="files").start()

    def shutdown(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        wait = 60.0
        while not self._stop.wait(wait):
            wait = CHECK_EVERY
            try:
                self.look()
            except Exception:  # noqa: BLE001 - it is housekeeping: never take anything down
                log.exception("gathering the database files")

    def look(self, hour: int | None = None) -> list[str]:
        """Gather the files that need it. Returns their names."""
        hour = time.localtime().tm_hour if hour is None else hour
        bar = WORTH if NIGHT[0] <= hour < NIGHT[1] else BAD
        done = []
        for name in NAMES:
            path = self._dir / name
            if not path.exists() or path.stat().st_size < SMALL or time.monotonic() - self._last.get(name, float("-inf")) < AT_MOST_EVERY:
                continue
            before = pieces(path)
            if not before or path.stat().st_size / before >= bar:
                continue
            self._last[name] = time.monotonic()
            started = time.monotonic()
            if gather(path, self._stop):
                done.append(name)
                log.info("%s was in %d pieces on the disk, now %s (%.0f s)", name, before, pieces(path), time.monotonic() - started)
        return done
