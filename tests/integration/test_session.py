"""Game session handoff, exercised with a fake game (no Ren'Py / Xvfb needed).

The fake game pushes PNG frames over the engine-capture socket; we assert the
launcher decodes + displays them, then that a held-Start tears the game down and
returns to the library.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from launcher.app import App
from launcher.config import AppConfig
from launcher.display.backend import PngBackend
from launcher.events import ButtonEvent, HoldEvent
from launcher.session.process import terminate_group

FAKE_GAME = Path(__file__).parent / "fake_game.py"
ConfigBuilder = Callable[[Path, Path], AppConfig]


def _game_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("EINKY_SPAWN_XVFB", "0")  # no X server in the test env
    monkeypatch.setenv("EINKY_PYTHON", sys.executable)
    monkeypatch.setenv("EINKY_RENPY", str(FAKE_GAME))
    monkeypatch.setenv("RENPY_EINK_SOCKET", str(tmp_path / "eink.sock"))
    monkeypatch.setenv("RENPY_INPUT_SOCKET", str(tmp_path / "input.sock"))


def _build_app(tmp_path: Path, config_builder: ConfigBuilder) -> tuple[App, PngBackend]:
    games = tmp_path / "games"
    (games / "g" / "game").mkdir(parents=True)
    config = config_builder(games, tmp_path / "state")
    backend = PngBackend(config.png_out_dir)
    return App(config, backend), backend


def test_launch_streams_frames_then_hold_exits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    _game_env(monkeypatch, tmp_path)
    app, backend = _build_app(tmp_path, config_builder)
    app.boot()
    frames_at_boot = backend.frame_count

    app.dispatch(ButtonEvent("a"))  # launch the game
    assert app._session is not None

    # The fake game pushes 3 frames; wait for them to reach the display.
    deadline = time.time() + 20
    while time.time() < deadline and backend.frame_count < frames_at_boot + 1 + 3:
        time.sleep(0.1)
    assert backend.frame_count >= frames_at_boot + 1 + 3  # interstitial + >=3 game frames
    assert backend.last_packed is not None and len(backend.last_packed) == 48000

    try:
        app.dispatch(HoldEvent("start"))  # exit combo -> terminate the game
        exit_event = app.queue.get(timeout=20)  # watcher reports the exit
        app.dispatch(exit_event)
        assert app._session is None  # back to the library
    finally:
        if app._session is not None:
            app._session.stop()


def _teardown(app: App) -> None:
    if app._session is not None:
        app._session.stop()
    if app._prewarmed is not None:
        terminate_group(app._prewarmed.proc)


def _build_prewarm_app(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    config_builder: ConfigBuilder,
    games: list[str],
    prewarm: str,
) -> tuple[App, PngBackend]:
    _game_env(monkeypatch, tmp_path)
    monkeypatch.setenv("FAKE_GAME_SCENARIO", "prewarm")
    games_dir = tmp_path / "games"
    for name in games:
        (games_dir / name / "game").mkdir(parents=True)
    config = replace(config_builder(games_dir, tmp_path / "state"), prewarm_game=prewarm)
    backend = PngBackend(config.png_out_dir)
    return App(config, backend), backend


def test_prewarmed_game_is_adopted_and_streams(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    app, backend = _build_prewarm_app(tmp_path, monkeypatch, config_builder, ["g"], prewarm="g")
    try:
        app.boot()
        assert app._prewarmed is not None and app._prewarmed.alive
        prewarmed_pid = app._prewarmed.proc.pid
        frames_at_boot = backend.frame_count

        app.dispatch(ButtonEvent("a"))  # launch the prewarmed game
        session = app._session
        assert session is not None
        assert session._proc is not None and session._proc.pid == prewarmed_pid  # adopted
        assert app._prewarmed is None  # handed over, not re-warmed mid-session

        # The adopted process pushes its cached frame once the receiver is up.
        deadline = time.time() + 20
        while time.time() < deadline and backend.frame_count < frames_at_boot + 2:
            time.sleep(0.1)
        assert backend.frame_count >= frames_at_boot + 2  # "Starting…" + adopted frame

        app.dispatch(HoldEvent("start"))  # exit combo
        app.dispatch(app.queue.get(timeout=20))
        assert app._session is None
        # A fresh prewarm is booted for the next launch.
        assert app._prewarmed is not None and app._prewarmed.proc.pid != prewarmed_pid
    finally:
        _teardown(app)


def test_prewarm_killed_when_launching_a_different_game(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    app, _ = _build_prewarm_app(tmp_path, monkeypatch, config_builder, ["g", "h"], prewarm="g")
    try:
        app.boot()
        assert app._prewarmed is not None
        prewarmed = app._prewarmed

        app.dispatch(ButtonEvent("down"))  # move focus g -> h
        app.dispatch(ButtonEvent("a"))  # launch h
        session = app._session
        assert session is not None
        assert session._proc is not None and session._proc.pid != prewarmed.proc.pid
        assert prewarmed.proc.poll() is not None  # RAM reclaimed before the spawn
        assert app._prewarmed is None
    finally:
        _teardown(app)


def test_dead_prewarm_falls_back_to_fresh_spawn(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    app, backend = _build_prewarm_app(tmp_path, monkeypatch, config_builder, ["g"], prewarm="g")
    try:
        app.boot()
        assert app._prewarmed is not None
        dead_pid = app._prewarmed.proc.pid
        terminate_group(app._prewarmed.proc)  # the prewarm crashed / was killed
        frames_before = backend.frame_count

        app.dispatch(ButtonEvent("a"))
        session = app._session
        assert session is not None
        assert session._proc is not None and session._proc.pid != dead_pid  # fresh spawn
        deadline = time.time() + 20
        while time.time() < deadline and backend.frame_count < frames_before + 2:
            time.sleep(0.1)
        assert backend.frame_count >= frames_before + 2  # the fresh process streams
    finally:
        _teardown(app)


def test_spawn_failure_shows_error_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    # A missing interpreter makes the spawn itself raise -> handled inline.
    _game_env(monkeypatch, tmp_path)
    monkeypatch.setenv("EINKY_PYTHON", str(tmp_path / "no_such_python"))
    app, _ = _build_app(tmp_path, config_builder)
    app.boot()
    app.dispatch(ButtonEvent("a"))
    assert app._session is None  # start failed before a session was active
    assert app.nav.depth == 2  # error screen pushed over the library


def test_fast_crash_shows_error_screen(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, config_builder: ConfigBuilder
) -> None:
    # Valid interpreter, missing game script -> spawns fine then exits non-zero
    # quickly; the error surfaces via the GameExitEvent path.
    _game_env(monkeypatch, tmp_path)
    monkeypatch.setenv("EINKY_RENPY", str(tmp_path / "does_not_exist.py"))
    app, _ = _build_app(tmp_path, config_builder)
    app.boot()
    app.dispatch(ButtonEvent("a"))
    assert app._session is not None  # spawned; the crash comes next
    exit_event = app.queue.get(timeout=20)
    app.dispatch(exit_event)
    assert app._session is None
    assert app.nav.depth == 2  # error screen for the fast non-zero exit
