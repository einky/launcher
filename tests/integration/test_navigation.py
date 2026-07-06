"""Drive the App synchronously through scripted button events (no threads).

These are the "golden" render tests done robustly: rather than committing
font-dependent pixel goldens, we assert the frame pipeline is deterministic and
that navigation changes the frame / stack as expected.
"""

from __future__ import annotations

from collections.abc import Callable

from launcher.app import App
from launcher.display.backend import PngBackend
from launcher.events import ButtonEvent

AppFactory = Callable[[list[str]], tuple[App, PngBackend]]


def test_boot_renders_full_frame(app_factory: AppFactory) -> None:
    app, backend = app_factory(["alpha", "bravo"])
    app.boot()
    assert backend.last_packed is not None
    assert len(backend.last_packed) == 48000


def test_render_is_deterministic(app_factory: AppFactory) -> None:
    app, backend = app_factory(["alpha", "bravo"])
    app.boot()
    first = backend.last_packed
    app.render(full=True)
    assert backend.last_packed == first


def test_moving_selection_changes_frame(app_factory: AppFactory) -> None:
    app, backend = app_factory(["alpha", "bravo"])
    app.boot()
    before = backend.last_packed
    app.dispatch(ButtonEvent("down"))
    assert backend.last_packed != before


def test_boundary_press_is_noop(app_factory: AppFactory) -> None:
    # A single game: moving can't change selection, so no new frame is emitted.
    app, backend = app_factory(["only"])
    app.boot()
    frames_before = backend.frame_count
    app.dispatch(ButtonEvent("up"))
    assert backend.frame_count == frames_before


def test_start_opens_settings_and_back_returns(app_factory: AppFactory) -> None:
    app, _ = app_factory(["alpha"])
    app.boot()
    assert app.nav.depth == 1
    app.dispatch(ButtonEvent("start"))
    assert app.nav.depth == 2  # settings menu
    app.dispatch(ButtonEvent("b"))
    assert app.nav.depth == 1  # back to library
