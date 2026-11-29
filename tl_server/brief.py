"""What last night did: the first card on the overview.

The nightly work starts at the nightly hour (organising the day's dialogue,
tidying memories, a checkup) and is done within six hours. This reads what that
night left behind: the rounds and what came of them, the memories it added, what
the tidying changed, the checkup, and how the agents used memory over the last
day. Read only; nothing is computed that the night did not record.
"""

from __future__ import annotations

import json
import sqlite3
import time
from typing import Any

from .distill import NIGHTLY_HOUR, SHELF_KINDS

NIGHT_HOURS = 6
EXAMPLES = 3
KEEP_FOR = 60.0  # seconds a brief is kept before it is read again


def night_window(now: float) -> tuple[float, float]:
    """The last night that has begun: its nightly hour (local time), and six hours later."""
    local = time.localtime(now)
    start = time.mktime((local.tm_year, local.tm_mon, local.tm_mday, NIGHTLY_HOUR, 0, 0, 0, 0, -1))
    if now < start:
        start = time.mktime((local.tm_year, local.tm_mon, local.tm_mday - 1, NIGHTLY_HOUR, 0, 0, 0, 0, -1))
    return start, start + NIGHT_HOURS * 3600


def _rows(db, sql: str, params: tuple = ()) -> list[sqlite3.Row]:
    try:
        return db.execute(sql, params).fetchall()
    except sqlite3.OperationalError:
        return []  # a part of the server that has not made its table yet


def night(store, now: float | None = None) -> dict[str, Any]:
    now = store._clock() if now is None else now
    start, end = night_window(now)
    until = min(end, now)
    shelf_of = {kind: shelf for shelf, kinds in SHELF_KINDS.items() for kind in kinds}
    with store.reading() as db:
        rounds = _rows(db, """
            SELECT kind, status, windows, segments, memories, error_reason, skipped, set_aside
            FROM distill_runs WHERE started_at < ? AND (finished_at IS NULL OR finished_at >= ?) ORDER BY id""", (until, start))
        kinds = _rows(db, """
            SELECT kind, COUNT(*) AS n FROM memories
            WHERE status IN ('active', 'expired') AND created_at >= ? AND created_at < ? GROUP BY kind""", (start, until))
        merged = _rows(db, "SELECT COUNT(*) AS n FROM memories WHERE status = 'folded' AND created_at >= ? AND created_at < ?", (start, until))
        tidy = _rows(db, """
            SELECT COALESCE(SUM(replaced), 0) AS replaced, COALESCE(SUM(folded), 0) AS folded, COALESCE(SUM(experiences), 0) AS experiences,
                   COUNT(*) AS runs, MAX(error) AS error
            FROM evolution_runs WHERE started_at >= ? AND started_at < ?""", (start, until))
        checkup = _rows(db, """
            SELECT report FROM doctor_runs WHERE started_at >= ? AND started_at < ? AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 1""",
                        (start, until))
        lent = _rows(db, "SELECT COUNT(DISTINCT delivery_id) AS asks, COUNT(*) AS memories FROM memory_loans WHERE lent_at >= ?", (now - 86400,))
        returned = _rows(db, """
            SELECT outcome, COUNT(*) AS n FROM memory_loans WHERE returned_at >= ? AND outcome IS NOT NULL GROUP BY outcome""", (now - 86400,))
        examples = _rows(db, f"""
            SELECT id, kind, title, statement FROM memories
            WHERE status = 'active' AND created_at >= ? AND created_at < ?
              AND kind IN ({','.join('?' * 4)}) ORDER BY user_quoted DESC, id DESC LIMIT ?""",
                         (start, until, "preference", "correction", "decision", "lesson", EXAMPLES))
    jobs: dict[str, dict[str, Any]] = {}
    for row in rounds:
        job = jobs.setdefault(row["kind"], {"rounds": 0, "segments": 0, "memories": 0, "skipped": 0, "set_aside": 0,
                                            "status": "", "error_reason": ""})
        job["rounds"] += 1
        for key in ("segments", "memories", "set_aside"):
            job[key] += row[key] or 0
        job["skipped"] = row["skipped"] or 0  # only the last round's: earlier ones were tried again
        job["status"] = row["status"]
        job["error_reason"] = row["error_reason"] if row["status"] == "stopped" else ""
    shelves = {shelf: 0 for shelf in SHELF_KINDS}
    for row in kinds:
        shelf = shelf_of.get(row["kind"])
        if shelf:
            shelves[shelf] += row["n"]
    report = None
    if checkup:
        try:
            report = json.loads(checkup[0]["report"] or "{}")
        except ValueError:
            report = None
    tidied = tidy[0] if tidy and tidy[0]["runs"] else None
    return {
        "start": start,
        "end": end,
        "over": now >= end,
        "jobs": jobs,
        "new": sum(shelves.values()),
        "shelves": shelves,
        "merged": merged[0]["n"] if merged else 0,
        "tidy": {"replaced": tidied["replaced"], "folded": tidied["folded"], "experiences": tidied["experiences"],
                 "error": tidied["error"] or ""} if tidied else None,
        "checkup": {"worst": report.get("worst", "ok"),
                    "issues": sum(1 for check in report.get("checks", []) if check.get("status") != "ok")} if report else None,
        "lent": {"asks": lent[0]["asks"], "memories": lent[0]["memories"]} if lent else {"asks": 0, "memories": 0},
        "returns": {row["outcome"]: row["n"] for row in returned},
        "examples": [{"id": row["id"], "shelf": shelf_of.get(row["kind"], ""), "title": row["title"] or "", "statement": row["statement"]}
                     for row in examples],
    }


class Brief:
    """The night's brief, read again at most once a minute (the overview asks every ten seconds)."""

    def __init__(self, store) -> None:
        self._store = store
        self._kept: tuple[float, dict[str, Any]] | None = None

    def get(self) -> dict[str, Any]:
        now = time.monotonic()
        if self._kept is None or now - self._kept[0] >= KEEP_FOR:
            self._kept = (now, night(self._store))
        return self._kept[1]
