"""The overview's "last night" card, and narrowing the memory list by computer, agent and time."""

from __future__ import annotations

import json
import time

from tl_server import brief

from test_distill import fake, lab  # noqa: F401  (fixtures)


def at(day, hour, minute=0):
    return time.mktime((2026, 11, day, hour, minute, 0, 0, 0, -1))


def put(lab, statement, *, kind="decision", status="active", created=None, said="2026-11-29T10:00:00Z", agent_id=None, user_quoted=0):
    with lab.server.store._tx() as db:
        agent_id = agent_id or db.execute("SELECT MIN(id) FROM agents").fetchone()[0]
        return db.execute(
            "INSERT INTO memories (fingerprint, statement, kind, status, agent_id, session_id, created_at, said_at, user_quoted) "
            "VALUES (?, ?, ?, ?, ?, 's1', ?, ?, ?)",
            (f"fp-{statement}", statement, kind, status, agent_id, created or time.time(), said, user_quoted),
        ).lastrowid


def test_the_night_window_is_the_last_night_that_has_begun():
    assert brief.night_window(at(30, 9)) == (at(30, 2), at(30, 8))
    assert brief.night_window(at(30, 1)) == (at(29, 2), at(29, 8))  # before tonight's: last night


def test_last_night_says_what_the_nightly_work_did(lab):
    store = lab.server.store
    now = at(30, 9)
    put(lab, "以后部署前先暂停整理", kind="decision", created=at(30, 3), user_quoted=1)
    put(lab, "用户喜欢白话名", kind="preference", created=at(30, 3, 30))
    put(lab, "服务端在 NAS 上", kind="fact", created=at(30, 4))
    put(lab, "昨晚之前的", kind="fact", created=at(30, 1))
    put(lab, "重复的一条", kind="fact", status="folded", created=at(30, 4, 5))
    with store._tx() as db:
        db.execute("INSERT INTO distill_runs (trigger, kind, started_at, finished_at, status, windows, segments, memories) "
                   "VALUES ('nightly', 'daily', ?, ?, 'done', 15, 95, 32)", (at(30, 2), at(30, 2, 5)))
        db.execute("INSERT INTO distill_runs (trigger, kind, started_at, finished_at, status, windows, segments, memories, error_reason) "
                   "VALUES ('manual', 'import', ?, ?, 'stopped', 4, 40, 6, 'balance')", (at(29, 23), at(30, 3)))
        db.execute("INSERT INTO evolution_runs (trigger, started_at, finished_at, status, replaced, folded, experiences) "
                   "VALUES ('nightly', ?, ?, 'done', 2, 3, 1)", (at(30, 2, 10), at(30, 2, 30)))
        db.execute("INSERT INTO doctor_runs (trigger, started_at, finished_at, report) VALUES ('nightly', ?, ?, ?)",
                   (at(30, 2, 40), at(30, 2, 41), json.dumps({"worst": "warn", "checks": [{"status": "ok"}, {"status": "warn"}]})))
        for delivery, outcome in (("d1", "useful"), ("d1", None), ("d2", "misleading")):
            db.execute("INSERT INTO memory_loans (delivery_id, memory_id, mode, lent_at, outcome, returned_at) VALUES (?, 1, 'recall', ?, ?, ?)",
                       (delivery, now - 3600, outcome, now - 1800 if outcome else None))
    night = brief.night(store, now)
    assert (night["start"], night["end"], night["over"]) == (at(30, 2), at(30, 8), True)
    assert night["jobs"]["daily"] | {} == {"rounds": 1, "segments": 95, "memories": 32, "skipped": 0, "set_aside": 0,
                                           "status": "done", "error_reason": ""}
    assert (night["jobs"]["import"]["status"], night["jobs"]["import"]["error_reason"]) == ("stopped", "balance")
    assert night["new"] == 3 and night["shelves"] == {"preferences": 1, "decisions": 1, "facts": 1, "experience": 0}
    assert night["merged"] == 1
    assert night["tidy"] == {"replaced": 2, "folded": 3, "experiences": 1, "error": ""}
    assert night["checkup"] == {"worst": "warn", "issues": 1}
    assert night["lent"] == {"asks": 2, "memories": 3} and night["returns"] == {"useful": 1, "misleading": 1}
    assert [item["statement"] for item in night["examples"]] == ["以后部署前先暂停整理", "用户喜欢白话名"]  # the user's own words first


def test_a_quiet_night_says_nothing_happened_and_the_overview_carries_it(lab):
    night = brief.night(lab.server.store, at(30, 9))
    assert night["jobs"] == {} and night["new"] == 0 and night["tidy"] is None and night["checkup"] is None
    status, overview = lab.call("GET", f"/api/v1/admin/overview?since={time.time() - 3600}")
    assert status == 200 and set(overview["night"]) >= {"start", "jobs", "new", "lent", "examples"}


def test_memories_are_narrowed_by_computer_agent_and_the_day_they_were_said(lab):
    minted = lab.call("POST", "/api/v1/admin/pairing-tokens", {})[1]["pairing_token"]
    other_token = lab.call("POST", "/api/v1/pair", {"pairing_token": minted, "device": {"device_uid": "device-uid-0002", "name": "Office PC"}},
                           token=None)[1]["device_token"]
    codex = lab.call("POST", "/api/v1/agents/report", {"agent": {"name": "Codex"}}, token=other_token)[1]["agent_id"]
    put(lab, "Mac 上说的", said="2026-11-20T08:00:00Z")
    put(lab, "windows 上早先说的", said="2026-11-01T08:00:00Z", agent_id=codex)
    put(lab, "windows 上最近说的", said="2026-11-25T08:00:00Z", agent_id=codex)
    put(lab, "windows 上合并掉的", said="2026-11-25T08:00:00Z", agent_id=codex, status="folded")

    def listed(**query):
        path = "/api/v1/admin/memories?" + "&".join(f"{key}={value}" for key, value in query.items())
        status, reply = lab.call("GET", path)
        assert status == 200, reply
        return sorted(item["statement"] for item in reply["memories"]), reply

    names, reply = listed()
    assert names == ["Mac 上说的", "windows 上早先说的", "windows 上最近说的"]
    sources = {computer["name"]: computer for computer in reply["sources"]}
    assert sources["Office PC"]["memories"] == 2 and sources["Office PC"]["agents"] == [{"agent_id": codex, "name": "Codex", "memories": 2}]
    assert sources["Mac mini"]["agents"][0]["name"] == "Claude Code"
    windows = sources["Office PC"]["device_id"]
    assert listed(device=windows)[0] == ["windows 上早先说的", "windows 上最近说的"]
    assert listed(agent=codex, since="2026-11-10")[0] == ["windows 上最近说的"]
    assert listed(until="2026-11-21")[0] == ["Mac 上说的", "windows 上早先说的"]
    assert listed(since="2026-11-21", until="2026-11-30")[0] == ["windows 上最近说的"]
    assert listed(status="folded", device=windows)[0] == ["windows 上合并掉的"]
    assert reply["memories"][0]["said_at"]
    status, refused = lab.call("GET", "/api/v1/admin/memories?since=yesterday")
    assert status == 400 and refused["error"] == "invalid_field"
