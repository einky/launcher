"""Input sources: each runs a thread that puts button events on the queue.

The launcher owns the buttons directly (unlike the game path, which forwards
names over a socket), so these sources emit ``ButtonEvent``/``HoldEvent`` rather
than injecting keysyms. Names are validated against the runtime keymap so the
button table stays the single source of truth across every transport.
"""

from __future__ import annotations

import logging
import queue
import socket
import sys
import threading

from input.keymap import BUTTON_MAP, DEBOUNCE_SECONDS

from launcher.config import AppConfig
from launcher.events import ButtonEvent, Event, HoldEvent

log = logging.getLogger(__name__)

VALID_NAMES = frozenset(b.name for b in BUTTON_MAP)
HOLD_SECONDS = 2.0
HOLD_BUTTON = "start"  # holding this is the global "exit game" combo


class StdinSource:
    """Read button names (one per line) from stdin. For pure-host runs."""

    def __init__(self, out: queue.Queue[Event]) -> None:
        self._out = out
        self._thread = threading.Thread(target=self._run, name="stdin-input", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        pass  # daemon thread dies with the process; stdin read can't be interrupted portably

    def _run(self) -> None:
        for line in sys.stdin:
            _emit(self._out, line.strip())


class TcpSource:
    """Accept ascii button names over TCP (the emulator / host-forward path).

    Wire format mirrors the runtime ``net_handler``: one button ``name`` per LF
    line. A ``hold:<name>`` line synthesizes a ``HoldEvent`` for dev testing of
    the exit-game combo.
    """

    _ACCEPT_TIMEOUT = 0.5

    def __init__(self, out: queue.Queue[Event], host: str, port: int) -> None:
        self._out = out
        self._addr = (host, port)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name="tcp-input", daemon=True)
        self._server: socket.socket | None = None

    def start(self) -> None:
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.close()

    def _run(self) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(self._addr)
        srv.listen(1)
        srv.settimeout(self._ACCEPT_TIMEOUT)
        self._server = srv
        log.info("input listener on %s:%d", *self._addr)
        while not self._stop.is_set():
            try:
                conn, peer = srv.accept()
            except TimeoutError:
                continue
            except OSError:
                break
            log.info("input client %s:%d connected", peer[0], peer[1])
            with conn:
                self._read(conn)

    def _read(self, conn: socket.socket) -> None:
        buf = b""
        while not self._stop.is_set():
            try:
                chunk = conn.recv(256)
            except OSError:
                return
            if not chunk:
                return
            buf += chunk
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                self._dispatch(line.strip().decode("ascii", errors="replace"))

    def _dispatch(self, line: str) -> None:
        if line.startswith("hold:"):
            name = line[len("hold:") :]
            if name in VALID_NAMES:
                self._out.put(HoldEvent(name))
            return
        _emit(self._out, line)


class GpioSource:
    """Read the 7 GPIO buttons via gpiozero and emit press / hold events."""

    def __init__(self, out: queue.Queue[Event]) -> None:
        self._out = out
        self._buttons: list[object] = []

    def start(self) -> None:
        from gpiozero import Button

        for b in BUTTON_MAP:
            btn = Button(b.gpio, pull_up=True, bounce_time=DEBOUNCE_SECONDS, hold_time=HOLD_SECONDS)
            btn.when_pressed = self._on_press(b.name)
            if b.name == HOLD_BUTTON:
                btn.when_held = self._on_hold(b.name)
            self._buttons.append(btn)
            log.info("bound GPIO %d -> %s", b.gpio, b.name)

    def stop(self) -> None:
        for btn in self._buttons:
            close = getattr(btn, "close", None)
            if callable(close):
                close()
        self._buttons.clear()

    def _on_press(self, name: str):  # type: ignore[no-untyped-def]
        def _cb() -> None:
            self._out.put(ButtonEvent(name))

        return _cb

    def _on_hold(self, name: str):  # type: ignore[no-untyped-def]
        def _cb() -> None:
            self._out.put(HoldEvent(name))

        return _cb


def _emit(out: queue.Queue[Event], name: str) -> None:
    if not name:
        return
    if name not in VALID_NAMES:
        log.warning("unknown button %r (known: %s)", name, sorted(VALID_NAMES))
        return
    out.put(ButtonEvent(name))


def make_source(config: AppConfig, out: queue.Queue[Event]) -> StdinSource | TcpSource | GpioSource:
    if config.input_source == "gpio":
        return GpioSource(out)
    if config.input_source == "tcp":
        return TcpSource(out, config.input_tcp_host, config.input_tcp_port)
    if config.input_source == "stdin":
        return StdinSource(out)
    raise ValueError(
        f"unknown EINKY_INPUT_SOURCE={config.input_source!r} (expected 'gpio', 'tcp', or 'stdin')"
    )
