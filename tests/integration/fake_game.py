#!/usr/bin/env python3
"""A stand-in for Ren'Py used by the session integration + fault tests.

Mimics the game side of the engine-capture contract: connect to
``$RENPY_EINK_SOCKET`` and push PNG frames framed ``[u32 BE length][PNG]``, then
idle until terminated. It ignores the game path argument.

The behaviour is selected by ``$FAKE_GAME_SCENARIO`` so one script can misbehave
on command for the fault-injection suite (rather than N fake games):

    frames     push 3 valid 800x480 frames, then idle  (default)
    garbage    push a bad-body frame (valid length, non-PNG) then a valid one on
               the SAME connection -- the receiver must drop the bad frame and
               still show the valid one
    oversized  send a >8 MiB length header (no body) -- the receiver must drop
               the CONNECTION -- then reconnect and push a valid frame
    wrongsize  push one valid PNG that is NOT 800x480 -- the pipeline resizes it
    noinput    like ``frames``; named for the test whose point is that this
               script never binds the input socket, so forwarded presses have
               nowhere to go
    prewarm    boot with NO receiver bound (the launcher prewarm case): wait up
               to ~60 s for the socket to appear, then push one frame -- the
               real eink hook's cache-and-resend-on-connect behaviour
"""

from __future__ import annotations

import contextlib
import os
import signal
import socket
import struct
import sys
import time
from io import BytesIO

from PIL import Image

_OVERSIZED = 9 * 1024 * 1024  # > the receiver's 8 MiB cap


def _png(size: tuple[int, int] = (800, 480), color: tuple[int, int, int] = (0, 0, 0)) -> bytes:
    buf = BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _connect(path: str, tries: int = 200) -> socket.socket:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for _ in range(tries):  # 20 ms polls; 200 ≈ 4 s (the receiver binds before we spawn)
        try:
            sock.connect(path)
            return sock
        except OSError:
            time.sleep(0.02)
    raise SystemExit(3)


def _send_frame(sock: socket.socket, png: bytes) -> None:
    sock.sendall(struct.pack(">I", len(png)) + png)


def _run_scenario(scenario: str, eink: str) -> None:
    # The prewarm scenario starts with no receiver bound and must survive until
    # the launcher adopts it (binds the socket) -- poll for up to ~60 s.
    sock = _connect(eink, tries=3000 if scenario == "prewarm" else 200)
    if scenario in ("frames", "noinput"):
        for color in ((0, 0, 0), (255, 255, 255), (0, 0, 0)):
            _send_frame(sock, _png(color=color))
    elif scenario == "garbage":
        # Valid length, non-PNG body: the receiver drops this frame but keeps the
        # connection, so the following valid frame must still display.
        sock.sendall(struct.pack(">I", 11) + b"not-a-png!!")
        _send_frame(sock, _png(color=(0, 0, 0)))
    elif scenario == "oversized":
        # Length header past the 8 MiB cap, no body: the receiver drops the whole
        # connection. Reconnect and prove it re-accepts and shows a valid frame.
        sock.sendall(struct.pack(">I", _OVERSIZED))
        with contextlib.suppress(OSError):
            sock.close()
        sock = _connect(eink)
        _send_frame(sock, _png(color=(255, 255, 255)))
    elif scenario == "wrongsize":
        _send_frame(sock, _png(size=(640, 360), color=(0, 0, 0)))  # not 800x480
    elif scenario == "prewarm":
        # Already connected by the long-poll below; push the "current screen".
        _send_frame(sock, _png(color=(255, 255, 255)))
    else:  # pragma: no cover - guards a typo'd scenario in a test
        raise SystemExit(f"unknown FAKE_GAME_SCENARIO {scenario!r}")


def main() -> int:
    eink = os.environ["RENPY_EINK_SOCKET"]
    scenario = os.environ.get("FAKE_GAME_SCENARIO", "frames")
    _run_scenario(scenario, eink)

    # Idle until the launcher terminates us (exit combo / teardown / SIGKILL).
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        time.sleep(0.2)


if __name__ == "__main__":
    sys.exit(main())
