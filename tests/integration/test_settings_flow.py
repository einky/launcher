"""Drive settings + power flows through the App and assert persistence."""

from __future__ import annotations

import json
from collections.abc import Callable

from launcher.app import App
from launcher.display.backend import PngBackend
from launcher.events import ButtonEvent

AppFactory = Callable[[list[str]], tuple[App, PngBackend]]


def _open_display_settings(app: App) -> None:
    app.boot()
    app.dispatch(ButtonEvent("start"))  # library -> settings menu
    app.dispatch(ButtonEvent("a"))  # Display (first entry)


def test_change_refresh_interval_persists_and_applies(app_factory: AppFactory) -> None:
    app, _ = app_factory(["the_question"])
    before = app.settings.full_refresh_every
    _open_display_settings(app)
    app.dispatch(ButtonEvent("right"))  # +5 on the refresh interval row

    assert app.settings.full_refresh_every == before + 5
    # persisted to disk
    saved = json.loads((app.config.state_dir / "settings.json").read_text())
    assert saved["full_refresh_every"] == before + 5
    # live policy reloaded: a run of N-1 partials then a full
    n = app.settings.full_refresh_every
    decisions = [app.policy.decide(want_full=False).full for _ in range(n)]
    assert decisions[-1] is True and not any(decisions[:-1])


def test_toggle_cover_dither_persists(app_factory: AppFactory) -> None:
    app, _ = app_factory(["the_question"])
    _open_display_settings(app)
    app.dispatch(ButtonEvent("down"))  # move to "Cover dithering"
    app.dispatch(ButtonEvent("a"))  # toggle off
    assert app.settings.cover_dither is False


def test_power_shutdown_is_suppressed_on_dev(app_factory: AppFactory) -> None:
    app, _ = app_factory(["the_question"])
    app.boot()
    app.dispatch(ButtonEvent("start"))  # settings menu
    app.dispatch(ButtonEvent("down"))
    app.dispatch(ButtonEvent("down"))  # -> Power
    app.dispatch(ButtonEvent("a"))  # open Power screen
    app.dispatch(ButtonEvent("a"))  # confirm dialog for "Shut down"
    app.dispatch(ButtonEvent("right"))  # focus "Confirm"
    app.dispatch(ButtonEvent("a"))  # allow_power=False -> no-op, must not raise
    assert app._running is True  # still alive; nothing shut down
