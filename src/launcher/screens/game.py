"""Screens shown around a game launch: the loading interstitial and crash error.

``StartingScreen`` is drawn once, directly, the moment a launch begins — Ren'Py
cold-starts slowly on software GL, so the player needs immediate feedback. It is
not pushed on the nav stack (the game, not a screen, owns the display while it
runs). ``GameErrorScreen`` is pushed onto the library if a game crashes on start.
"""

from __future__ import annotations

from launcher.display.render import Canvas, FontLike
from launcher.events import B, ButtonEvent, Event
from launcher.geometry import BLACK, PANEL_HEIGHT, PANEL_WIDTH
from launcher.ui import theme
from launcher.ui.core import Outcome, Pop, Screen
from launcher.ui.widgets import Footer, StatusBar


def _centered(canvas: Canvas, text: str, y: int, font: FontLike) -> None:
    w, h = canvas.text_size(text, font)
    canvas.text((PANEL_WIDTH // 2 - w // 2, y - h // 2), text, font=font, fill=BLACK)


class StartingScreen(Screen):
    def __init__(self, title: str) -> None:
        self._title = title

    def render(self, canvas: Canvas) -> None:
        _centered(canvas, "Starting", PANEL_HEIGHT // 2 - 40, theme.heading_font())
        _centered(canvas, self._title, PANEL_HEIGHT // 2 + 10, theme.title_font())
        _centered(canvas, "please wait...", PANEL_HEIGHT - 60, theme.small_font())


class GameErrorScreen(Screen):
    def __init__(self, title: str, message: str) -> None:
        self._title = title
        self._message = message

    def render(self, canvas: Canvas) -> None:
        StatusBar.render(canvas, self._title)
        _centered(canvas, self._message, PANEL_HEIGHT // 2 - 20, theme.body_font())
        _centered(
            canvas, "See logs under the state dir.", PANEL_HEIGHT // 2 + 30, theme.small_font()
        )
        Footer.render(canvas, "B: Back")

    def handle(self, event: Event) -> Outcome:
        if isinstance(event, ButtonEvent) and event.name == B:
            return Outcome(command=Pop(), full_refresh=True)
        return Outcome.ignored()
