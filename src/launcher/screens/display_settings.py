"""Display settings: refresh tuning + a manual ghost-clearing refresh.

Rows are navigated with Up/Down; values change with Left/Right. Changing the
full-refresh interval persists it and asks the app to reload the live refresh
policy (via ``ApplySettings``). "Refresh screen now" forces a single full refresh
to clear accumulated e-ink ghosting.
"""

from __future__ import annotations

from launcher.config import AppConfig
from launcher.display.render import Canvas
from launcher.events import DOWN, LEFT, RIGHT, UP, A, B, ButtonEvent, Event
from launcher.geometry import BLACK, PANEL_WIDTH, WHITE
from launcher.settings.store import SettingsStore
from launcher.ui import theme
from launcher.ui.core import ApplySettings, Outcome, Pop, Screen
from launcher.ui.widgets import Footer, StatusBar

_ROW_H = 58
_ROW_TOP = StatusBar.HEIGHT + 20
_REFRESH_STEP = 5

# Row identifiers.
_REFRESH = 0
_DITHER = 1
_CLEAR = 2
_ROW_COUNT = 3


class DisplaySettingsScreen(Screen):
    def __init__(self, config: AppConfig, settings: SettingsStore) -> None:
        self._config = config
        self._settings = settings
        self._index = 0

    def render(self, canvas: Canvas) -> None:
        StatusBar.render(canvas, "Display")
        self._row(
            canvas, _REFRESH, "Full refresh every", f"{self._settings.full_refresh_every} frames"
        )
        self._row(
            canvas, _DITHER, "Cover dithering", "On" if self._settings.cover_dither else "Off"
        )
        self._row(canvas, _CLEAR, "Refresh screen now", "[ A ]")
        Footer.render(canvas, "Up/Dn: Move   Left/Right: Change   A: Do   B: Back")

    def _row(self, canvas: Canvas, row: int, label: str, value: str) -> None:
        y = _ROW_TOP + row * _ROW_H
        selected = row == self._index
        fg = WHITE if selected else BLACK
        if selected:
            canvas.filled_rect((16, y, PANEL_WIDTH - 16, y + _ROW_H - 8), fill=BLACK)
        font = theme.body_font()
        canvas.text((32, y + 12), label, font=font, fill=fg)
        vw, _ = canvas.text_size(value, font)
        canvas.text((PANEL_WIDTH - 32 - vw, y + 12), value, font=font, fill=fg)

    def handle(self, event: Event) -> Outcome:
        if not isinstance(event, ButtonEvent):
            return Outcome.ignored()
        if event.name == UP:
            return self._move(-1)
        if event.name == DOWN:
            return self._move(1)
        if event.name == LEFT:
            return self._adjust(-1)
        if event.name == RIGHT:
            return self._adjust(1)
        if event.name == A:
            return self._activate()
        if event.name == B:
            return Outcome(command=Pop(), full_refresh=True)
        return Outcome.ignored()

    def _move(self, delta: int) -> Outcome:
        new = min(max(self._index + delta, 0), _ROW_COUNT - 1)
        if new == self._index:
            return Outcome.ignored()
        self._index = new
        return Outcome(dirty=True)

    def _adjust(self, direction: int) -> Outcome:
        if self._index == _REFRESH:
            self._settings.full_refresh_every += direction * _REFRESH_STEP
            self._settings.save()
            return Outcome(command=ApplySettings(), dirty=True)
        if self._index == _DITHER:
            self._settings.cover_dither = not self._settings.cover_dither
            self._settings.save()
            return Outcome(dirty=True)
        return Outcome.ignored()

    def _activate(self) -> Outcome:
        if self._index == _CLEAR:
            return Outcome(full_refresh=True, dirty=True)  # force a ghost-clearing full refresh
        if self._index == _DITHER:
            return self._adjust(1)  # A toggles the boolean too
        return Outcome.ignored()
