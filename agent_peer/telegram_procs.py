"""Tracks the running Telegram bridges so they can be listed and stopped.

A bridge writes ~/.agent-peer/telegram.<thread>.pid on start; the process start time stored with the pid
guards against a recycled pid being mistaken for a bridge."""

import hashlib
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional

from . import compat
from .protocol import atomic_write_json, get_proc_start

_LEGACY_CMD = re.compile(r"agent[-_]peer\S*\s+telegram\b")
_THREAD_ARG = re.compile(r"--thread[= ]+(\S+)")
_MANAGEMENT_CMD = re.compile(r"\btelegram\s+(?:kill|killall|list)\b")


def _dir() -> Path:
    return Path.home() / ".agent-peer"


def _pid_file(thread: str) -> Path:
    return _dir() / f"telegram.{re.sub(r'[^A-Za-z0-9_.-]', '_', thread)}.pid"


def bot_id(token: str) -> str:
    """Stable fingerprint of a bot token, so bridges can tell they share a bot without storing the token."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def register(thread: str, name: str, bot: str) -> None:
    _dir().mkdir(parents=True, exist_ok=True)
    atomic_write_json(str(_pid_file(thread)), {
        "pid": os.getpid(), "thread": thread, "name": name, "bot": bot, "started": time.time(),
        "start_token": get_proc_start(os.getpid()),
    })


def unregister(thread: str) -> None:
    path = _pid_file(thread)
    try:
        if json.loads(path.read_text(encoding="utf-8")).get("pid") == os.getpid():
            path.unlink()
    except (OSError, ValueError):
        pass


def _exited(pid: int) -> bool:
    """Gone, or a zombie its parent has not collected yet (which still answers a liveness probe)."""
    return not compat.is_pid_alive(pid) or compat.get_process_field(pid, "stat").startswith("Z")


def _is_bridge(rec: Dict) -> bool:
    pid = rec.get("pid")
    if not isinstance(pid, int) or _exited(pid):
        return False
    token = rec.get("start_token")
    return not token or get_proc_start(pid) in ("", token)


def _legacy_bridges(known: set) -> List[Dict]:
    """Bridges started before pid files existed, found through the process table (POSIX only)."""
    if compat.IS_WINDOWS:
        return []
    try:
        out = subprocess.check_output(["ps", "-axo", "pid=,etime=,command="], stderr=subprocess.DEVNULL).decode("utf-8", "replace")
    except (OSError, subprocess.SubprocessError):
        return []
    found = []
    for line in out.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit():
            continue
        pid, cmd = int(parts[0]), parts[2]
        if pid == os.getpid() or pid in known or not _LEGACY_CMD.search(cmd) or _MANAGEMENT_CMD.search(cmd) or "--print-chat-id" in cmd:
            continue
        m = _THREAD_ARG.search(cmd)
        found.append({"pid": pid, "thread": m.group(1) if m else "?", "name": None, "started": None, "legacy": True})
    return found


def running(thread: Optional[str] = None, include_legacy: bool = True) -> List[Dict]:
    """Live bridges, from their pid files (stale files are removed), plus untracked ones from the process table."""
    found = []
    for path in sorted(_dir().glob("telegram.*.pid")):
        try:
            rec = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict):
            continue
        if _is_bridge(rec):
            rec["path"] = str(path)
            found.append(rec)
        else:
            try:
                path.unlink()
            except OSError:
                pass
    if include_legacy:
        found += _legacy_bridges({r["pid"] for r in found})
    return [r for r in found if thread is None or r.get("thread") == thread]


def stop(thread: Optional[str] = None, timeout: float = 6.0) -> List[Dict]:
    """Ask each running bridge to stop (SIGTERM, then SIGKILL after `timeout`); returns {thread, pid, result}."""
    results = []
    for rec in running(thread):
        pid = rec["pid"]
        result = "stopped"
        try:
            os.kill(pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        except OSError:
            result = "not allowed"
        else:
            deadline = time.time() + timeout
            while not _exited(pid) and time.time() < deadline:
                time.sleep(0.1)
            if not _exited(pid):
                try:
                    os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
                    result = "killed"
                except OSError:
                    result = "still running"
        if result in ("stopped", "killed") and rec.get("path"):
            try:
                os.unlink(rec["path"])
            except OSError:
                pass
        results.append({"thread": rec.get("thread"), "pid": pid, "result": result})
    return results
