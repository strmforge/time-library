"""The database files, kept in few pieces on the disk (btrfs never writes in place)."""

from __future__ import annotations

import struct
import threading

import pytest

from tl_server import files as module
from tl_server.files import DEFRAG_RANGE, FIEMAP, STEP, Files, gather, pieces


class Disk:
    """A btrfs that answers the two questions asked of it."""

    def __init__(self, extents=()) -> None:
        self.extents, self.gathered, self.refuse = list(extents), [], False

    def ioctl(self, _fd, what, argument):
        if self.refuse:
            raise OSError(25, "Inappropriate ioctl for device")
        if what == FIEMAP:
            start, _length, _flags, _mapped, per, _ = struct.unpack_from("=QQLLLL", argument)
            rest = [extent for extent in self.extents if extent[0] + extent[2] > start][:per]
            struct.pack_into("=L", argument, 20, len(rest))
            for number, (logical, physical, length) in enumerate(rest):
                last = (logical, physical, length) == self.extents[-1]
                struct.pack_into("=QQQQQL", argument, 32 + 56 * number, logical, physical, length, 0, 0, 1 if last else 0)
        elif what == DEFRAG_RANGE:
            start, length, flags, *_ = struct.unpack("=QQQLL4L", argument)
            self.gathered.append((start, length, flags))


@pytest.fixture()
def disk(monkeypatch):
    disk = Disk()
    monkeypatch.setattr(module, "fcntl", disk)
    monkeypatch.setattr(module, "PAUSE", 0.0)
    return disk


def put(path, megabytes):
    with path.open("wb") as out:
        out.truncate(megabytes << 20)
    return path


def test_pieces_are_counted_and_neighbours_are_one(disk, tmp_path):
    path = put(tmp_path / "server.db", 1)
    page = 4096
    disk.extents = [(n * page, (n if n < 100 else 5000 + 2 * n) * page, page) for n in range(256)]  # more than one answer holds
    assert pieces(path) == 1 + 156
    disk.refuse = True
    assert pieces(path) is None and gather(path) is False  # another file system: nothing is done, nothing is said to be wrong


def test_a_file_is_gone_through_in_steps_and_can_be_stopped(disk, tmp_path):
    path = put(tmp_path / "server.db", 150)
    assert gather(path, threading.Event()) is True
    assert [start for start, _, _ in disk.gathered] == [0, STEP, 2 * STEP]
    stop = threading.Event()
    stop.set()
    disk.gathered.clear()
    assert gather(path, stop) is False and len(disk.gathered) == 1


def test_only_what_needs_it_at_once_when_very_bad_otherwise_at_night(disk, tmp_path, monkeypatch):
    for name in ("server.db", "search.db"):
        put(tmp_path / name, 64)
    put(tmp_path / "sent.db", 1)  # too small to be worth it
    state = {"server.db": 64 * 64, "search.db": 64 * 4, "sent.db": 10_000}  # 16 KB and 256 KB a piece on average
    monkeypatch.setattr(module, "pieces", lambda path: state[path.name])
    kept = Files(tmp_path)
    assert kept.look(hour=15) == ["server.db"]
    assert kept.look(hour=15) == []  # not again so soon
    assert kept.look(hour=4) == ["search.db"]
    state["search.db"] = 2
    assert Files(tmp_path).look(hour=4) == ["server.db"]
    monkeypatch.setattr(module, "pieces", lambda path: None)
    assert Files(tmp_path).look(hour=4) == []
