"""Fault-injection coverage for the game session layer.

One test per row of the failure-mode table in
``docs/docs/software/boot-and-session.md``. Everything is driven with the
scriptable ``fake_game.py`` (no Ren'Py / Xvfb) and a ``PngBackend``; there are no
fixed sleeps -- every wait polls a condition (a frame count, a socket file, a
thread state) against a deadline -- and every test uses per-test socket paths so
parallel runs never collide.
"""

from __future__ import annotations

import contextlib
import os
import queue
import signal
import socket
import struct
import sys
import time
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from launcher.app import App
from launcher.config import AppConfig
from launcher.display.backend import PngBackend, TcpBackend
from launcher.events import ButtonEvent, HoldEvent
from launcher.session import game_session
from launcher.session.receiver import GameFrameReceiver

FAKE_GAME = Path(__file__).parent / "fake_game.py"
ConfigBuilder = Callable[[Path, Path], AppConfig]
_DEADLINE = 20.0


# --- helpers ---------------------------------------------------------------
def _wait(cond: Callable[[], bool], timeout: float = _DEADLINE, msg: str = "condition") -> None:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if cond():
            return
        time.sleep(0.02)
    raise AssertionError(f"timed out waiting for {msg}")


def _game_env(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, scenario: str = "frames"
) -> tuple[Path, Path]:
    eink = tmp_path / "eink.sock"
    inp = tmp_path / "input.sock"
    monkeypatch.setenv("EINKY_SPAWN_XVFB", "0")  # no X server in the test env
    monkeypatch.setenv("EINKY_PYTHON", sys.executable)
    monkeypatch.setenv("EINKY_RENPY", str(FAKE_GAME))
    monkeypatch.setenv("RENPY_EINK_SOCKET", str(eink))
    monkeypatch.setenv("RENPY_INPUT_SOCKET", str(inp))
    monkeypatch.setenv("FAKE_GAME_SCENARIO", scenario)
    return eink, inp


def _build_app(tmp_path: Path, config_builder: ConfigBuilder) -> tuple[App, PngBackend]:
    games = tmp_path / "games"
    (games / "g" / "game").mkdir(parents=True)
    config = config_builder(games, tmp_path / "state")
    backend = PngBackend(config.png_out_dir)
    return App(config, backend), backend


def _launch_and_wait_frame(app: App, backend: PngBackend) -> int:
    """Launch the game and block until the first game frame reaches the panel."""
    app.boot()
    base = backend.frame_count
    app.dispatch(ButtonEvent("a"))  # launch; renders the interstitial too
    assert app._session is not None
    _wait(lambda: backend.frame_count >= base + 2, msg="a game frame to display")
    return base


def _threads_stopped(session: game_session.GameSession) -> bool:
    receiver = session._receiver._thread
    watcher = session._watcher
    return (not receiver.is_alive()) and (watcher is None or not watcher.is_alive())


def _drain_exit(app: App) -> None:
    """Deliver the watcher's GameExitEvent to the app (tears the session down)."""
    event = app.queue.get(timeout=_DEADLINE)
    app.dispatch(event)


def _newest_frame_is_full(frames_dir: Path) -> bool:
    frames = sorted(frames_dir.glob("frame_*.png"))
    return bool(frames) and frames[-1].name.endswith("_full.png")


# --- (a) SIGKILL mid-frame -------------------------------------------------
def test_sigkill_midframe_tears_down_and_returns_to_library(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    eink, _ = _game_env(monkeypatch, tmp_path)
    # Any exit past t=0 counts as "not a launch crash", so the kill returns to the
    # library rather than the crash screen (that path is its own test).
    monkeypatch.setattr(game_session, "FAST_EXIT_SECONDS", 0.0)
    app, backend = _build_app(tmp_path, config_builder)
    _launch_and_wait_frame(app, backend)
    session = app._session
    assert session is not None and session._proc is not None
    assert eink.exists()  # receiver bound the engine-capture socket

    os.kill(session._proc.pid, signal.SIGKILL)  # kill mid-stream
    _drain_exit(app)

    assert app._session is None
    assert app.nav.depth == 1  # library, NOT the error screen
    _wait(lambda: not eink.exists(), msg="the input/eink socket to be unlinked")
    assert _newest_frame_is_full(backend._dir)  # library re-render is a full refresh
    _wait(lambda: _threads_stopped(session), msg="receiver + watcher threads to join")


# --- (b1) garbage bytes ----------------------------------------------------
def test_garbage_frame_dropped_receiver_survives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    _game_env(monkeypatch, tmp_path, scenario="garbage")
    app, backend = _build_app(tmp_path, config_builder)
    _launch_and_wait_frame(app, backend)  # the valid follow-up frame displays
    session = app._session
    assert session is not None
    assert session._receiver._thread.is_alive()  # bad frame did not kill the thread
    assert backend.last_packed is not None and len(backend.last_packed) == 48000
    _teardown(app)


# --- (b2) oversized length header -----------------------------------------
def test_oversized_header_drops_connection_receiver_reaccepts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    _game_env(monkeypatch, tmp_path, scenario="oversized")
    app, backend = _build_app(tmp_path, config_builder)
    # After the oversized header the receiver drops the connection; the fake game
    # reconnects and the receiver must re-accept and display the valid frame.
    _launch_and_wait_frame(app, backend)
    session = app._session
    assert session is not None and session._receiver._thread.is_alive()
    assert backend.last_packed is not None and len(backend.last_packed) == 48000
    _teardown(app)


# --- (c) wrong-dimension PNG -> scaled to the panel ------------------------
def test_wrong_dimension_png_is_scaled_to_panel(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    _game_env(monkeypatch, tmp_path, scenario="wrongsize")
    app, backend = _build_app(tmp_path, config_builder)
    _launch_and_wait_frame(app, backend)
    # Defined behaviour: a non-800x480 frame is *scaled* to the panel (the shared
    # to_panel_grey resize), never dropped or mis-sized downstream.
    assert backend.last_packed is not None and len(backend.last_packed) == 48000
    _teardown(app)


# --- (d) game never opens its input socket --------------------------------
def test_input_socket_absent_presses_dropped_silently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    _eink, inp = _game_env(monkeypatch, tmp_path, scenario="noinput")
    app, backend = _build_app(tmp_path, config_builder)
    _launch_and_wait_frame(app, backend)
    session = app._session
    assert session is not None
    assert not inp.exists()  # the game never bound the input socket

    # Forwarding presses must not raise and must not spin: each press is a single
    # connect attempt that fails quietly, leaving the sender reset for the next.
    for _ in range(5):
        app.dispatch(ButtonEvent("a"))
    assert app._session is session  # session unaffected
    assert session._sender._sock is None  # no leaked half-open connection
    _teardown(app)


# --- (e) ensure_xvfb raising ----------------------------------------------
def test_ensure_xvfb_failure_shows_error_and_unlinks_socket(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    eink, _ = _game_env(monkeypatch, tmp_path)
    monkeypatch.setenv("EINKY_SPAWN_XVFB", "1")  # force the Xvfb path

    def _boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("Xvfb unavailable")

    monkeypatch.setattr(game_session, "ensure_xvfb", _boom)
    app, _ = _build_app(tmp_path, config_builder)
    app.boot()
    app.dispatch(ButtonEvent("a"))

    assert app._session is None  # partial start torn down
    assert app.nav.depth == 2  # "Could not start the game" pushed over the library
    assert not eink.exists()  # the receiver it bound was stopped + socket unlinked


# --- (f) fast crash vs clean exit -----------------------------------------
def test_fast_nonzero_crash_shows_error_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    _game_env(monkeypatch, tmp_path)
    monkeypatch.setenv("EINKY_RENPY", str(tmp_path / "missing.py"))  # spawns, exits rc!=0 fast
    app, _ = _build_app(tmp_path, config_builder)
    app.boot()
    app.dispatch(ButtonEvent("a"))
    assert app._session is not None
    _drain_exit(app)
    assert app._session is None
    assert app.nav.depth == 2  # crash-on-launch -> error screen


def test_clean_fast_exit_returns_silently(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    _game_env(monkeypatch, tmp_path)
    exit0 = tmp_path / "exit0.py"
    exit0.write_text("raise SystemExit(0)\n")  # exits rc==0 immediately
    monkeypatch.setenv("EINKY_RENPY", str(exit0))
    app, _ = _build_app(tmp_path, config_builder)
    app.boot()
    app.dispatch(ButtonEvent("a"))
    assert app._session is not None
    _drain_exit(app)
    # Pinned behaviour: a clean (rc==0) exit returns to the library silently,
    # however fast -- "fast" only means "crash on launch" when rc != 0.
    assert app._session is None
    assert app.nav.depth == 1


# --- (g) display backend .show() raising ----------------------------------
class _FlakyBackend:
    """A backend whose first show() raises OSError, then records frames."""

    def __init__(self) -> None:
        self.shown: list[bytes] = []
        self._first = True

    def show(self, packed: bytes, full: bool) -> None:
        if self._first:
            self._first = False
            raise OSError("preview client vanished mid-send")
        self.shown.append(packed)

    def close(self) -> None:
        pass


def test_receiver_survives_backend_show_oserror(tmp_path: Path) -> None:
    sock_path = str(tmp_path / "eink.sock")
    backend = _FlakyBackend()
    receiver = GameFrameReceiver(backend, sock_path, full_refresh_every=30)
    receiver.start()
    try:
        _wait(lambda: Path(sock_path).exists(), msg="receiver to bind")
        client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        client.connect(sock_path)
        png = _valid_png()
        client.sendall(struct.pack(">I", len(png)) + png)  # first show() raises
        client.sendall(struct.pack(">I", len(png)) + png)  # must still be served
        _wait(lambda: len(backend.shown) >= 1, msg="a frame after the raising one")
        assert receiver._thread.is_alive()  # the raise did not kill the thread
        client.close()
    finally:
        receiver.stop()
    assert not receiver._thread.is_alive()  # stop() joins the thread
    assert not Path(sock_path).exists()  # socket unlinked


def test_tcp_backend_drops_frames_with_no_client(tmp_path: Path) -> None:
    # A TcpBackend must never raise when the preview client is absent or vanishes
    # mid-session -- the launcher must outlive its preview.
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    backend = TcpBackend("127.0.0.1", port)
    try:
        frame = bytes(48000)
        backend.show(frame, full=True)  # no client -> dropped, no raise
        client = socket.create_connection(("127.0.0.1", port))
        _wait_accept(backend)
        backend.show(frame, full=False)  # delivered (or dropped) -- must not raise
        client.close()
        backend.show(frame, full=True)  # client vanished mid-session -> no raise
    finally:
        backend.close()


# --- (h) rapid relaunch, no stale socket ----------------------------------
def test_rapid_relaunch_reuses_socket_cleanly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    eink, _ = _game_env(monkeypatch, tmp_path)
    monkeypatch.setattr(game_session, "FAST_EXIT_SECONDS", 0.0)
    app, backend = _build_app(tmp_path, config_builder)

    _launch_and_wait_frame(app, backend)
    first = app._session
    assert first is not None
    app.dispatch(HoldEvent("start"))  # request exit
    _drain_exit(app)
    assert app._session is None
    _wait(lambda: _threads_stopped(first), msg="first session threads to join")
    _wait(lambda: not eink.exists(), msg="first socket unlinked")

    # Relaunch immediately: the receiver must rebind (no "address already in use")
    # and stream again on a fresh thread.
    base = backend.frame_count
    app.dispatch(ButtonEvent("a"))
    second = app._session
    assert second is not None and second is not first
    _wait(lambda: backend.frame_count >= base + 2, msg="second session to stream")
    assert second._receiver._thread is not first._receiver._thread
    assert not first._receiver._thread.is_alive()  # no crossed receiver threads
    _teardown(app)


# --- shared teardown -------------------------------------------------------
def _teardown(app: App) -> None:
    session = app._session
    if session is None:
        return
    if session._proc is not None and session._proc.poll() is None:
        app.dispatch(HoldEvent("start"))
    with contextlib.suppress(queue.Empty):  # game may already be reaped
        _drain_exit(app)
    if app._session is not None:
        app._session.stop()


def _wait_accept(backend: TcpBackend) -> None:
    # The sink accepts in a background thread; poll its client handle instead of
    # sleeping a fixed amount.
    _wait(lambda: backend._sink._client is not None, timeout=5.0, msg="tcp client accept")


def _valid_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (800, 480), (0, 0, 0)).save(buf, format="PNG")
    return buf.getvalue()
