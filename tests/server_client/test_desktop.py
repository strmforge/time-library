"""The client on the desktop: pausing collection, what the icon reads, and keeping the icon up."""

from __future__ import annotations

import json
import platform
import subprocess
import sys
import time
import zipfile
import io
from pathlib import Path

import pytest

import tl_client.__main__ as cli
from tl_client import desktop
from tl_client.state import State
from tl_server import client_package

from test_client_sync import append, assistant, connect, env, run, stored, user  # noqa: F401  (env is a fixture)


class Stop(Exception):
    pass


def one_round(env, monkeypatch, rounds=1):
    """Runs the background worker for a number of rounds."""
    monkeypatch.setattr(desktop, "icon_supported", lambda: False)  # never a real icon from a test
    left = {"n": rounds}

    def sleep(_seconds):
        left["n"] -= 1
        if left["n"] <= 0:
            raise Stop

    monkeypatch.setattr(cli.time, "sleep", sleep)
    with pytest.raises(Stop):
        run(env, "run", "--worker", "--interval", "0")


def device(env):
    (found,) = env.admin._call("GET", "/api/v1/admin/devices")["devices"]
    return found


def test_a_paused_computer_reads_and_sends_nothing_but_says_it_is_there(env, monkeypatch):
    connect(env)
    append(env.sessions / "p" / "s1.jsonl", user("先暂停一下"), assistant([{"type": "text", "text": "好"}]))
    assert run(env, "pause") == 0
    one_round(env, monkeypatch)
    assert stored(env) == []
    seen = device(env)
    assert seen["online"] and seen["paused_at"]
    status = desktop.read_status(env.home)
    assert status["state"] == "paused" and status["sent_today"] == 0
    assert run(env, "sync") == 0 and stored(env) == []  # by hand too

    assert run(env, "resume") == 0
    one_round(env, monkeypatch)
    assert [text for _, text in stored(env)] == ["先暂停一下", "好"]
    assert device(env)["paused_at"] is None
    status = desktop.read_status(env.home)
    assert (status["state"], status["sent_today"], status["pending"]) == ("ok", 2, 0)
    assert status["server"] == env.url and status["device"] == "Mac mini"
    assert "device_token" not in json.dumps(status) and State(env.home).config["device_token"] not in json.dumps(status)


def test_todays_count_carries_over_a_restart_and_starts_again_the_next_day(env, monkeypatch):
    connect(env)
    append(env.sessions / "p" / "s1.jsonl", user("一"), assistant([{"type": "text", "text": "二"}]))
    one_round(env, monkeypatch)
    assert desktop.read_status(env.home)["sent_today"] == 2
    report = desktop.Report(env.home, env.url, "Mac mini", "x")
    assert report.data["sent_today"] == 2
    status = desktop.read_status(env.home)
    status["day"] = "2000-01-01"
    desktop.write_status(env.home, status)
    assert desktop.Report(env.home, env.url, "Mac mini", "x").data["sent_today"] == 0


def test_a_check_asked_for_from_the_icon_runs_at_the_next_round(env, monkeypatch):
    connect(env)
    append(env.sessions / "p" / "s1.jsonl", user("核对一下"), assistant([{"type": "text", "text": "好"}]))
    one_round(env, monkeypatch)
    assert desktop.read_status(env.home).get("verify") is None  # not on its own this soon
    (env.home / desktop.VERIFY_NOW).write_text("")
    one_round(env, monkeypatch)
    status = desktop.read_status(env.home)
    assert status["verify"]["missing"] == 0 and status["verify"]["at"] > time.time() - 60
    assert not (env.home / desktop.VERIFY_NOW).exists()


def test_an_unreachable_server_is_what_the_icon_shows(env, monkeypatch):
    connect(env)
    state = State(env.home)
    state.config["server_url"] = "http://127.0.0.1:9"
    state.save_config()
    monkeypatch.setattr(cli, "REDISCOVER_AFTER", 1e9)
    one_round(env, monkeypatch)
    assert desktop.read_status(env.home)["state"] == "unreachable"


def test_the_icon_is_started_once_kept_up_and_left_alone_when_closed(tmp_path, monkeypatch):
    home = tmp_path / "client"
    home.mkdir()
    started = []
    script = ("import os, sys, time; open(os.path.join(sys.argv[1], 'icon.pid'), 'w').write(str(os.getpid()));"
              " time.sleep(float(sys.argv[2]))")

    def command(where):
        started.append(1)
        return [sys.executable, "-c", script, str(where), "60"]

    monkeypatch.setattr(desktop, "icon_supported", lambda: True)
    monkeypatch.setattr(desktop, "icon_command", command)
    monkeypatch.setattr(desktop, "_icon_checked", None)
    monkeypatch.setattr(desktop, "_icon_failed_at", None)
    try:
        desktop.keep_icon(home, {}, now=0.0)
        assert len(started) == 1 and desktop.icon_running(home)
        first = (home / desktop.ICON_PID).read_text()
        desktop.keep_icon(home, {}, now=30.0)
        desktop.keep_icon(home, {}, now=120.0)
        assert len(started) == 1  # already showing
        desktop.stop_icon(home)
        time.sleep(0.2)
        assert not desktop.icon_running(home)
        (home / desktop.ICON_OFF).write_text("")
        desktop.keep_icon(home, {}, now=300.0)
        assert len(started) == 1  # closed by the owner: not until the next login
        desktop.at_login(home)
        desktop.keep_icon(home, {"icon": False}, now=400.0)
        assert len(started) == 1  # turned off for good
        desktop.keep_icon(home, {}, now=500.0)
        assert len(started) == 2 and desktop.icon_running(home)
        # A worker that starts afresh (after an update) puts this version's icon in place of the one showing.
        monkeypatch.setattr(desktop, "_icon_checked", None)
        before = (home / desktop.ICON_PID).read_text()
        desktop.keep_icon(home, {}, now=600.0)
        assert len(started) == 3 and desktop.icon_running(home) and (home / desktop.ICON_PID).read_text() not in (first, before)
    finally:
        desktop.stop_icon(home)


def test_an_icon_that_cannot_show_is_not_tried_again_every_round(tmp_path, monkeypatch):
    home = tmp_path / "client"
    home.mkdir()
    started = []

    def command(_where):
        started.append(1)
        return [sys.executable, "-c", "raise SystemExit(1)"]  # no desktop session to show it in

    monkeypatch.setattr(desktop, "icon_supported", lambda: True)
    monkeypatch.setattr(desktop, "icon_command", command)
    monkeypatch.setattr(desktop, "_icon_checked", None)
    monkeypatch.setattr(desktop, "_icon_failed_at", None)
    desktop.keep_icon(home, {}, now=0.0)
    desktop.keep_icon(home, {}, now=120.0)
    desktop.keep_icon(home, {}, now=1800.0)
    assert len(started) == 1
    desktop.keep_icon(home, {}, now=3700.0)
    assert len(started) == 2


def test_the_icon_files_travel_in_the_client_package():
    names = zipfile.ZipFile(io.BytesIO(client_package._build())).namelist()
    for name in ("icon_mac.js", "icon_win.ps1"):
        assert f"app/tl_client/desktop/{name}" in names


def test_the_windows_icon_script_is_plain_ascii():
    # Windows PowerShell 5.1 reads a file without a byte order mark in the local code page:
    # Chinese in it would come out garbled. Its Chinese is written as \\u escapes.
    raw = (desktop.desktop_dir() / "icon_win.ps1").read_bytes()
    assert all(byte < 128 for byte in raw)


@pytest.mark.skipif(platform.system() != "Darwin", reason="the menu bar script runs on macOS")
def test_the_menu_bar_script_reads_what_the_worker_wrote(tmp_path):
    home = tmp_path / "client"
    home.mkdir()
    now = time.time()
    desktop.write_status(home, {"state": "ok", "at": now, "sent_today": 1234, "pending": 5, "server": "http://nas:9850",
                                "device": "Mac", "verify": {"at": now - 700, "missing": 0, "repaired": 3, "held_back": 0}})

    def look():
        out = subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", str(desktop.desktop_dir() / "icon_mac.js"), str(home), "--once"],
                             capture_output=True, text=True, timeout=30)
        return json.loads(out.stdout)

    seen = look()
    assert seen["state"] == "ok" and seen["can_verify"] and not seen["tint"] and len(seen["lines"]) == 3
    assert "1,234" in seen["lines"][0] and "5" in seen["lines"][1] and "3" in seen["lines"][2]
    desktop.pause(home)
    seen = look()
    assert seen["state"] == "paused" and seen["paused"] and not seen["can_verify"] and seen["tint"] == "grey"
    desktop.resume(home)
    desktop.write_status(home, {"state": "ok", "at": now - 3600})
    assert look()["state"] == "stale" and look()["tint"] == "orange"
    picture = tmp_path / "glyph.png"
    subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", str(desktop.desktop_dir() / "icon_mac.js"), str(home), "--glyph", str(picture), "2"],
                   check=True, capture_output=True, timeout=30)
    assert picture.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"  # the icon draws


def test_a_renamed_computer_is_renamed_on_the_server_unless_its_owner_named_it(env, monkeypatch):
    from tl_client import state as state_module

    monkeypatch.setattr(state_module, "NAME_LOOK_EVERY", 0.0)
    monkeypatch.setattr(state_module, "_looked", None)  # no name looked up here is kept for other tests
    monkeypatch.setattr(cli, "default_device_name", lambda: "Jane's MacBook Pro")
    monkeypatch.setattr(state_module, "default_device_name", lambda: "Jane's MacBook Pro")
    token = env.admin._call("POST", "/api/v1/admin/pairing-tokens", {})["pairing_token"]
    assert run(env, "pair", "--server", env.url, "--token", token) == 0
    assert device(env)["name"] == "Jane's MacBook Pro" and State(env.home).config["name_given"] is False
    assert run(env, "report-agent", "--name", "Claude Code", "--sessions", str(env.sessions), "--format",
               "message_envelope_content_blocks") == 0

    # The owner renames the computer (people often do, after its first owner's name): the server follows.
    monkeypatch.setattr(state_module, "default_device_name", lambda: "Studio Mac")
    one_round(env, monkeypatch)
    assert device(env)["name"] == "Studio Mac"
    assert State(env.home).config["device_name"] == "Studio Mac" and desktop.read_status(env.home)["device"] == "Studio Mac"

    # A name of the owner's own stays, whatever the computer is called.
    assert run(env, "name", "工作室") == 0
    assert device(env)["name"] == "工作室"
    monkeypatch.setattr(state_module, "default_device_name", lambda: "Studio Mac 2")
    one_round(env, monkeypatch)
    assert device(env)["name"] == "工作室"
    assert run(env, "name", "--follow") == 0
    assert device(env)["name"] == "Studio Mac 2"


def test_an_earlier_install_follows_the_computers_own_name(env, monkeypatch):
    from tl_client import state as state_module

    connect(env)  # paired by an earlier client, with a name of its own and no record of how it got it
    state = State(env.home)
    state.config.pop("name_given")
    state.save_config()
    monkeypatch.setattr(state_module, "NAME_LOOK_EVERY", 0.0)
    monkeypatch.setattr(state_module, "_looked", None)  # no name looked up here is kept for other tests
    monkeypatch.setattr(state_module, "default_device_name", lambda: "DESKTOP-AB12CD3")
    one_round(env, monkeypatch)
    assert device(env)["name"] == "DESKTOP-AB12CD3"


def test_a_heartbeat_without_a_name_leaves_it(env):
    connect(env)
    state = State(env.home)
    from tl_client.api import Api

    Api(state.config["server_url"], state.config["device_token"]).heartbeat({})
    assert device(env)["name"] == "Mac mini"
