"""Process + Xvfb helpers for spawning and stopping a game.

A game runs in its own process group (``start_new_session``) so the launcher can
signal the whole tree — Ren'Py spawns children — with one ``killpg``.
"""

from __future__ import annotations

import contextlib
import logging
import os
import signal
import subprocess
import time
from collections.abc import Mapping
from pathlib import Path

log = logging.getLogger(__name__)


def spawn_group(cmd: list[str], env: Mapping[str, str], log_path: Path) -> subprocess.Popen[bytes]:
    """Spawn ``cmd`` in a new process group, with stdout+stderr to ``log_path``."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    logf = open(log_path, "ab")  # noqa: SIM115 - handed to the child; closed when it exits
    return subprocess.Popen(
        cmd,
        env=dict(env),
        stdout=logf,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
        start_new_session=True,
    )


def terminate_group(proc: subprocess.Popen[bytes] | None, grace: float = 5.0) -> None:
    """SIGTERM the process group, then SIGKILL if it doesn't exit within ``grace``."""
    if proc is None or proc.poll() is not None:
        return
    try:
        pgid = os.getpgid(proc.pid)
    except ProcessLookupError:
        return
    with contextlib.suppress(ProcessLookupError):
        os.killpg(pgid, signal.SIGTERM)
    try:
        proc.wait(grace)
    except subprocess.TimeoutExpired:
        log.warning("game did not exit within %.0fs; SIGKILL", grace)
        with contextlib.suppress(ProcessLookupError):
            os.killpg(pgid, signal.SIGKILL)


def ensure_xvfb(
    display: str = ":0",
    size: str = "1280x720x24",
    timeout: float = 15.0,
) -> subprocess.Popen[bytes] | None:
    """Ensure an Xvfb server is up on ``display``.

    Ren'Py needs an X server for its (software) GL context even though the
    launcher captures frames over the engine socket, not from X. Returns the
    spawned Xvfb (kept alive and reused across games) or ``None`` if one was
    already running.
    """
    x_sock = Path("/tmp/.X11-unix") / f"X{display.lstrip(':')}"
    if x_sock.exists():
        log.info("reusing existing Xvfb on %s", display)
        return None
    log.info("starting Xvfb on %s (%s)", display, size)
    proc = subprocess.Popen(
        ["Xvfb", display, "-screen", "0", size],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if x_sock.exists():
            return proc
        if proc.poll() is not None:
            raise RuntimeError(f"Xvfb exited early (rc={proc.returncode})")
        time.sleep(0.1)
    proc.terminate()
    raise RuntimeError(f"Xvfb did not come up on {display} within {timeout:.0f}s")
