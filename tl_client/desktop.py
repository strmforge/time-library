"""The client on the desktop: a small icon, and pausing collection on this computer.

The icon is the operating system's own (the menu bar on macOS, the notification
area on Windows), drawn by a script the system already runs (JavaScript for
Automation, PowerShell): nothing to install. It never talks to the server. The
worker writes what it is doing to status.json; the icon reads that, and asks
for things by leaving a file the worker looks for:

  paused       collection on this computer is paused (recall still works)
  verify-now   check the session files against the server at the next round
  icon-off     the owner closed the icon; it comes back at the next login

Linux has no icon: `tl.py status` says the same.
"""

from __future__ import annotations

import json
import os
import platform
import subprocess
import time
from pathlib import Path
from typing import Any

STATUS = "status.json"
PAUSED = "paused"
VERIFY_NOW = "verify-now"
ICON_OFF = "icon-off"
ICON_PID = "icon.pid"
ICON_LOG = "icon.log"
STALE_AFTER = 15 * 60  # the icon says the client is not running when status.json is older than this
ICON_RETRY_AFTER = 3600.0  # an icon that would not start (no desktop session) is not tried again before this
ICON_LOOK_EVERY = 60.0

_icon_checked: float | None = None
_icon_failed_at: float | None = None


def desktop_dir() -> Path:
    return Path(__file__).resolve().parent / "desktop"


# ---- pausing ----------------------------------------------------------------

def is_paused(home: Path) -> bool:
    return (home / PAUSED).exists()


def paused_since(home: Path) -> float | None:
    try:
        return (home / PAUSED).stat().st_mtime
    except OSError:
        return None


def pause(home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / PAUSED).write_text(time.strftime("%Y-%m-%dT%H:%M:%S") + "\n", encoding="utf-8")


def resume(home: Path) -> None:
    (home / PAUSED).unlink(missing_ok=True)


def take_verify_request(home: Path) -> bool:
    """Whether a check was asked for (the request is used up)."""
    try:
        (home / VERIFY_NOW).unlink()
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


# ---- what the worker is doing ---------------------------------------------------

def read_status(home: Path) -> dict[str, Any]:
    try:
        data = json.loads((home / STATUS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_status(home: Path, status: dict[str, Any]) -> None:
    """Holds no token and no dialogue: readable by the icon (a separate program)."""
    path = home / STATUS
    tmp = path.with_name(f".{STATUS}.{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(status, ensure_ascii=False, indent=1), encoding="utf-8")
        for attempt in range(10):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                # Windows: the icon may be reading it this very moment.
                if attempt == 9:
                    raise
                time.sleep(0.1)
    except OSError:
        pass  # the icon shows an older state; the next round writes again
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass


class Report:
    """What the worker tells the icon, carried from round to round (and across restarts, for today's count)."""

    def __init__(self, home: Path, server: str, device: str, version: str) -> None:
        self.home = home
        before = read_status(home)
        today = time.strftime("%Y-%m-%d")
        self.data: dict[str, Any] = {
            "version": version,
            "server": server,
            "device": device,
            "log": str(home / "client.log"),
            "state": "starting",
            "since": time.time(),
            "day": today,
            "sent_today": before.get("sent_today", 0) if before.get("day") == today else 0,
            "last_sent_at": before.get("last_sent_at"),
            "pending": before.get("pending", 0),
            "agents": before.get("agents", []),
            "verify": before.get("verify"),
            "problem": "",
        }

    def round(self, state: str, results: list | None = None, problem: str = "") -> None:
        now = time.time()
        today = time.strftime("%Y-%m-%d")
        if self.data["day"] != today:
            self.data["day"], self.data["sent_today"] = today, 0
        if state != self.data["state"]:
            self.data["since"] = now
        self.data["state"] = state
        self.data["problem"] = problem
        if results is not None:
            sent = sum(result.accepted for result in results)
            if sent:
                self.data["sent_today"] += sent
                self.data["last_sent_at"] = now
            self.data["pending"] = sum(result.pending for result in results)
            self.data["agents"] = [{"name": result.agent, "pending": result.pending, "stopped": result.paused} for result in results]
        self.data["at"] = now
        write_status(self.home, self.data)

    def verified(self, found: dict[str, dict[str, int]]) -> None:
        self.data["verify"] = {
            "at": time.time(),
            "missing": sum(item.get("missing", 0) for item in found.values()),
            "repaired": sum(item.get("repaired", 0) for item in found.values()),
            "held_back": sum(item.get("held_back", 0) for item in found.values()),
        }
        write_status(self.home, self.data)


# ---- the icon ---------------------------------------------------------------

def icon_supported() -> bool:
    return platform.system() in ("Darwin", "Windows")


def icon_command(home: Path) -> list[str]:
    folder = desktop_dir()
    if platform.system() == "Darwin":
        return ["/usr/bin/osascript", "-l", "JavaScript", str(folder / "icon_mac.js"), str(home)]
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-WindowStyle", "Hidden",
            "-File", str(folder / "icon_win.ps1"), "-ClientHome", str(home)]


def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if platform.system() == "Windows":
        import ctypes

        kernel = ctypes.windll.kernel32  # type: ignore[attr-defined]
        handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(kernel.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def icon_running(home: Path) -> bool:
    try:
        pid = int((home / ICON_PID).read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return False
    return _alive(pid)


def icon_wanted(home: Path, config: dict[str, Any]) -> bool:
    return icon_supported() and config.get("icon", True) is not False and not (home / ICON_OFF).exists()


def start_icon(home: Path) -> subprocess.Popen | None:
    """Starts the icon now (it writes its own pid file once it is up)."""
    if not icon_supported():
        return None
    log = open(home / ICON_LOG, "a", encoding="utf-8")  # noqa: SIM115 - handed to the child
    options: dict[str, Any] = {"stdin": subprocess.DEVNULL, "stdout": log, "stderr": log, "cwd": str(home)}
    if platform.system() == "Windows":
        options["creationflags"] = 0x08000000 | 0x00000200  # CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(icon_command(home), **options)
    except OSError as error:
        print(f"the desktop icon could not start: {error}", file=log)
        return None
    finally:
        log.close()


def keep_icon(home: Path, config: dict[str, Any], *, now: float | None = None) -> None:
    """Called by the worker every round: the icon is there when the owner wants it.

    Looks at most once a minute. An icon that ends within a minute of starting
    (no desktop session to show it in) is not tried again for an hour. A worker
    that has just started (after an update, say) replaces an icon already
    showing, so the icon is always this version's."""
    global _icon_checked, _icon_failed_at
    now = time.monotonic() if now is None else now
    first = _icon_checked is None
    if not first and now - _icon_checked < ICON_LOOK_EVERY:
        return
    _icon_checked = now
    if not icon_wanted(home, config):
        return
    if icon_running(home):
        if not first:
            return
        stop_icon(home)
        time.sleep(0.5)
    if _icon_failed_at is not None and now - _icon_failed_at < ICON_RETRY_AFTER:
        return
    child = start_icon(home)
    if child is None:
        _icon_failed_at = now
        return
    try:
        child.wait(timeout=8)
    except subprocess.TimeoutExpired:
        return  # still up: it is showing
    if not icon_running(home):
        _icon_failed_at = now


def stop_icon(home: Path) -> None:
    try:
        pid = int((home / ICON_PID).read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return
    if not _alive(pid):
        return
    if platform.system() == "Windows":
        subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, check=False)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass
    (home / ICON_PID).unlink(missing_ok=True)


def at_login(home: Path) -> None:
    """The service starts: an icon closed by hand last time shows again."""
    (home / ICON_OFF).unlink(missing_ok=True)
