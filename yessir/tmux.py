"""Run a doer as an interactive Claude Code / Codex session in tmux, so you can attach and watch it work
(`tmux attach -t ys-<bucket>`), and steer it mid-flight with `yessir nudge`.

Lessons baked in (each one cost a lane at some point):
- Paste with `send-keys -l` (literal) and press Enter as a SEPARATE call. A non-literal paste of a path
  that contains "/" can open a slash-command popup, and the Enter then confirms the popup instead.
- Startup dialogs swallow the first paste. Press Enter only on a "trust this folder" dialog; on an
  "update available" dialog press Escape (Enter installs the update and exits the session).
- Typing into a BUSY session does not interrupt it: the text is queued and read when the turn ends.
  That is what makes nudging a running lane possible.
- Check BUSY before IDLE: the input prompt is always on screen, so "prompt visible" alone means nothing.
- Confirm delivery: after Enter, the pane must show a busy marker within a few seconds, else retry once.
"""
from __future__ import annotations

import re
import shlex
import subprocess
import time

BUSY = re.compile(r"esc to interrupt|Working \(|Messages to be submitted|queued", re.I)
TRUST = re.compile(r"Do you trust|Trust this folder|trust the files", re.I)
UPDATE = re.compile(r"Update available|update now", re.I)
READY = re.compile(r"Ask Codex to do anything|>\s*$|❯|Try \"", re.M)


def _t(*a, check=False) -> subprocess.CompletedProcess:
    return subprocess.run(["tmux", *a], capture_output=True, text=True, check=check)


def pane(session: str) -> str:
    return _t("capture-pane", "-p", "-t", session, "-S", "-60").stdout


def alive(session: str) -> bool:
    return _t("has-session", "-t", session).returncode == 0


def busy(session: str) -> bool:
    return bool(BUSY.search(pane(session)[-1500:]))


def _clear_dialogs(session: str, wait: float = 60) -> bool:
    end = time.time() + wait
    while time.time() < end:
        p = pane(session)[-2000:]
        if UPDATE.search(p):
            _t("send-keys", "-t", session, "Escape")
        elif TRUST.search(p):
            _t("send-keys", "-t", session, "Enter")
        elif READY.search(p):
            time.sleep(2)          # a dialog can still appear right after the composer
            p2 = pane(session)[-2000:]
            if not (TRUST.search(p2) or UPDATE.search(p2)):
                return True
            continue
        time.sleep(1.5)
    return False


def send(session: str, text: str) -> bool:
    """Deliver text into the session (queued if it is busy) and confirm it was taken."""
    text = " ".join(text.split())
    for _ in range(2):
        _t("send-keys", "-t", session, "-l", text)
        time.sleep(0.6)
        _t("send-keys", "-t", session, "Enter")
        for _ in range(10):
            time.sleep(1)
            if busy(session):
                return True
        if "tab to queue" in pane(session).lower():
            _t("send-keys", "-t", session, "Tab")
            time.sleep(2)
            if busy(session):
                return True
    return False


def spawn(session: str, cwd: str, cmd: str, mission: str) -> bool:
    if alive(session):
        return send(session, mission)
    # no `exec`: if the agent exits, the pane stays and says why
    _t("new-session", "-d", "-s", session, "-x", "220", "-y", "50", "-c", cwd,
       f"{cmd}; echo YESSIR_LANE_EXIT=$?; sleep 86400", check=True)
    if not _clear_dialogs(session):
        return False
    return send(session, mission)


def kill(session: str) -> None:
    _t("kill-session", "-t", session)


def attach_hint(session: str) -> str:
    return f"tmux attach -t {shlex.quote(session)}"
