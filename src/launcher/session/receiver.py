"""Receive PNG frames a running game pushes, dither them, show them.

The game's ``eink_hook.rpy`` ships one PNG per stable frame to the engine-capture
Unix socket, framed ``[u32 BE length][PNG]`` (``[protocol.engine_capture]``). We
decode each PNG through the *same* runtime pipeline the device uses everywhere
else — ``to_panel_grey`` -> ``floyd_steinberg`` -> ``pack_1bit`` (ADR 0008, one
dither implementation) — and push the packed frame to the launcher's display
backend, with a periodic full refresh to clear ghosting.

Unlike runtime's ``EinkReceiver.serve_forever`` this accept loop is stoppable, so
the launcher can tear it down cleanly when the game exits.
"""

from __future__ import annotations

import contextlib
import logging
import os
import socket
import struct
import threading
from io import BytesIO

import numpy as np
from frame_processor.dither import floyd_steinberg, pack_1bit
from frame_processor.processor import to_panel_grey
from PIL import Image, UnidentifiedImageError

from launcher.display.backend import DisplayBackend

log = logging.getLogger(__name__)

_MAX_PNG_BYTES = 8 * 1024 * 1024
_POLL_TIMEOUT = 0.5


def decode_frame(png: bytes) -> bytes:
    """PNG bytes -> 48000-byte packed 1-bit frame (the shared runtime pipeline)."""
    img = Image.open(BytesIO(png)).convert("RGB")
    rgb = np.asarray(img, dtype=np.uint8)
    return bytes(pack_1bit(floyd_steinberg(to_panel_grey(rgb))))


class GameFrameReceiver:
    """Accept PNG frames on a Unix socket and drive the display until stopped."""

    def __init__(self, backend: DisplayBackend, socket_path: str, full_refresh_every: int) -> None:
        self._backend = backend
        self._path = socket_path
        self._full_every = max(1, full_refresh_every)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="game-frames", daemon=True)
        self._srv: socket.socket | None = None
        self._frame_count = 0

    def start(self) -> None:
        self._unlink_stale()
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self._path)
        srv.listen(1)
        srv.settimeout(_POLL_TIMEOUT)
        self._srv = srv
        log.info("game frame receiver on %s", self._path)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._srv is not None:
            self._srv.close()
        if self._thread.is_alive():
            self._thread.join(timeout=3.0)
        self._unlink_stale()

    def _run(self) -> None:
        assert self._srv is not None
        while not self._stop.is_set():
            try:
                conn, _ = self._srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            log.info("game engine capture connected")
            with conn:
                self._read_frames(conn)

    def _read_frames(self, conn: socket.socket) -> None:
        conn.settimeout(_POLL_TIMEOUT)
        while not self._stop.is_set():
            header = self._recv_exact(conn, 4)
            if header is None:
                return
            (length,) = struct.unpack(">I", header)
            if not 0 < length <= _MAX_PNG_BYTES:
                log.warning("bad PNG length %d; dropping game connection", length)
                return
            png = self._recv_exact(conn, length)
            if png is None:
                return
            self._show(png)

    def _show(self, png: bytes) -> None:
        try:
            packed = decode_frame(png)
        except (UnidentifiedImageError, OSError, ValueError) as e:
            log.warning("dropping unreadable game frame: %s", e)
            return
        self._frame_count += 1
        # The first game frame replaces the whole screen (the "Starting…" page →
        # the game world), so the library→game handoff is a full refresh; after
        # that, every full_refresh_every-th frame clears accumulated ghosting.
        full = self._frame_count == 1 or self._frame_count % self._full_every == 0
        # A misbehaving backend (a preview client that vanished mid-send, an SPI
        # glitch) must never kill the receiver thread and freeze the panel for the
        # rest of the game: drop the frame and keep serving. TcpBackend already
        # swallows a gone client; this covers the other backends too.
        try:
            self._backend.show(packed, full=full)
        except OSError as e:
            log.warning("display backend rejected a game frame (%s); dropping", e)

    def _recv_exact(self, conn: socket.socket, n: int) -> bytes | None:
        buf = bytearray()
        while len(buf) < n:
            try:
                chunk = conn.recv(n - len(buf))
            except TimeoutError:
                if self._stop.is_set():
                    return None
                continue
            except OSError:
                return None
            if not chunk:
                return None
            buf += chunk
        return bytes(buf)

    def _unlink_stale(self) -> None:
        with contextlib.suppress(FileNotFoundError):
            os.unlink(self._path)
