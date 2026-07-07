"""Importable client for the launcher's e-ink frame stream + button input.

This is the single host-side implementation of the dev/QEMU wire protocols
(see ``meta/shared/protocol.md``). It is shared by ``tools/dev_preview.py`` (the
Tk preview window) and ``buildroot_os/tests/e2e_emulator.py`` (the end-to-end
emulator acceptance test), so the byte format lives in exactly one place.

Nothing here imports Tk or the ``launcher`` package, so it is safe to use from
any host-side tool. Pillow is only imported lazily (``Frame.to_image``), so the
protocol/decode/compare paths work without it.

Frame stream (TCP, launcher ``TcpBackend`` -> runtime ``TcpFrameSink``)::

    b"EINK" | u32 width LE | u32 height LE | packed 1-bit (width/8 * height bytes)

``bit = 1`` is WHITE, MSB first. One frame per send; the connection stays open,
and a freshly connected client is immediately replayed the *last* frame.

Input (TCP, launcher ``TcpSource``): ascii button names, one per line, LF
terminated -- ``up/down/left/right/a/b/start`` plus ``hold:start`` (the
exit-a-game combo).

The client classes never sleep for a fixed duration waiting on the guest: every
wait is a poll against a deadline, and a dropped connection (launcher restart,
game handoff, reboot) is transparently retried within that deadline.
"""

from __future__ import annotations

import contextlib
import socket
import struct
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from PIL import Image

MAGIC = b"EINK"
_HEADER_LEN = 12

# Button names accepted by the launcher TcpSource (contract [[button]].name),
# plus the hold combo. Handy for callers; not enforced by InputClient.
BUTTONS = ("up", "down", "left", "right", "a", "b", "start")
HOLD_START = "hold:start"


@dataclass(frozen=True)
class Frame:
    """One decoded 1-bit panel frame.

    ``data`` is the packed payload exactly as it went over the wire
    (``width // 8 * height`` bytes, MSB first, bit=1 -> white). Two frames are
    equal iff their packed bytes are identical, which is what golden matching and
    change detection compare on.
    """

    width: int
    height: int
    data: bytes

    def to_image(self) -> Image.Image:
        """Decode to a Pillow mode-"1" image (lazy import so Pillow stays optional)."""
        from PIL import Image

        return Image.frombytes("1", (self.width, self.height), self.data)

    def save_png(self, path: str) -> None:
        self.to_image().convert("L").save(path)

    def black_ratio(self) -> float:
        """Fraction of black pixels (bit == 0). Blank white -> 0.0, all black -> 1.0."""
        total = self.width * self.height
        if total == 0:
            return 0.0
        white_bits = int.from_bytes(self.data, "big").bit_count()
        return (total - white_bits) / total


def _deadline(timeout: float) -> float:
    return time.monotonic() + timeout


def _recv_exact(sock: socket.socket, n: int, deadline: float | None) -> bytes:
    """Read exactly ``n`` bytes.

    With a ``deadline`` (monotonic seconds) each ``recv`` is bounded by the time
    left, so a stalled stream raises ``TimeoutError`` instead of blocking; a
    peer close raises ``ConnectionError``. With ``deadline is None`` the socket's
    own timeout applies (used by the blocking preview reader).
    """
    buf = bytearray()
    while len(buf) < n:
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"timed out reading {n} bytes (got {len(buf)})")
            sock.settimeout(remaining)
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("frame server closed the connection")
        buf += chunk
    return bytes(buf)


def read_frame(sock: socket.socket, deadline: float | None = None) -> Frame:
    """Read and decode one frame from an already-connected socket."""
    header = _recv_exact(sock, _HEADER_LEN, deadline)
    if header[:4] != MAGIC:
        raise ValueError(f"bad frame magic {header[:4]!r} (expected {MAGIC!r})")
    width, height = struct.unpack("<II", header[4:_HEADER_LEN])
    data = _recv_exact(sock, height * (width // 8), deadline)
    return Frame(width, height, data)


class FrameClient:
    """A retrying TCP client for the launcher frame stream.

    Every read is bounded by a caller-supplied timeout and a dropped connection
    is reconnected transparently within that budget, so a single call survives
    the launcher restarting, a game handoff, or a reboot.
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 5333) -> None:
        self.host = host
        self.port = port
        self._sock: socket.socket | None = None

    # --- connection management ----------------------------------------------
    def _ensure_connected(self, deadline: float) -> socket.socket:
        while self._sock is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"could not connect to {self.host}:{self.port} in time")
            try:
                s = socket.create_connection((self.host, self.port), timeout=min(2.0, remaining))
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self._sock = s
            except OSError:
                time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
        return self._sock

    def _drop(self) -> None:
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None

    def close(self) -> None:
        self._drop()

    def __enter__(self) -> FrameClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # --- reads ---------------------------------------------------------------
    def _read(self, deadline: float) -> Frame:
        """Read one frame, reconnecting on a dropped connection until ``deadline``."""
        while True:
            sock = self._ensure_connected(deadline)
            try:
                return read_frame(sock, deadline)
            except TimeoutError:
                raise  # overall deadline hit on a live connection
            except (ConnectionError, OSError, ValueError):
                self._drop()  # peer closed / garbage -> reconnect within deadline

    def read_frame(self, timeout: float) -> Frame:
        return self._read(_deadline(timeout))

    def wait_for(self, predicate: Callable[[Frame], bool], timeout: float) -> Frame:
        """Return the next frame satisfying ``predicate`` (frames push on change)."""
        deadline = _deadline(timeout)
        while True:
            frame = self._read(deadline)
            if predicate(frame):
                return frame

    def wait_for_change(self, reference: bytes, timeout: float) -> Frame:
        """Return the next frame whose bytes differ from ``reference``."""
        return self.wait_for(lambda f: f.data != reference, timeout)

    def wait_for_match(self, expected: bytes, timeout: float) -> Frame:
        """Return the next frame whose bytes equal ``expected`` (e.g. a golden)."""
        return self.wait_for(lambda f: f.data == expected, timeout)


class InputClient:
    """A retrying TCP client for the launcher input server (ascii button names)."""

    def __init__(self, host: str = "127.0.0.1", port: int = 5334) -> None:
        self.host = host
        self.port = port
        self._sock: socket.socket | None = None

    def _ensure_connected(self, deadline: float) -> socket.socket:
        while self._sock is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError(f"could not connect to input {self.host}:{self.port} in time")
            try:
                s = socket.create_connection((self.host, self.port), timeout=min(2.0, remaining))
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                self._sock = s
            except OSError:
                time.sleep(min(0.25, max(0.0, deadline - time.monotonic())))
        return self._sock

    def connect(self, timeout: float = 10.0) -> None:
        self._ensure_connected(_deadline(timeout))

    def send(self, name: str, timeout: float = 5.0) -> None:
        """Send one button name, reconnecting once if the connection was reset."""
        deadline = _deadline(timeout)
        line = (name + "\n").encode("ascii")
        for _ in range(2):
            sock = self._ensure_connected(deadline)
            try:
                sock.sendall(line)
                return
            except OSError:
                self._drop()  # launcher restarted; reconnect and retry once
        raise ConnectionError(f"could not deliver input {name!r} to {self.host}:{self.port}")

    def _drop(self) -> None:
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None

    def close(self) -> None:
        self._drop()

    def __enter__(self) -> InputClient:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()
