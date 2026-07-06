"""The settings top menu: Display, Wi-Fi, Power.

Each entry maps to a factory that builds its page.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from launcher.config import AppConfig
from launcher.display.render import Canvas
from launcher.events import DOWN, UP, A, B, ButtonEvent, Event
from launcher.settings.store import SettingsStore
from launcher.ui.core import Outcome, Pop, Push, Screen
from launcher.ui.widgets import Footer, ListView, StatusBar

PageFactory = Callable[[], Screen]

_MENU_BOX = (16, StatusBar.HEIGHT + 12, 784, Footer.Y - 16)


@dataclass(frozen=True)
class MenuEntry:
    label: str
    factory: PageFactory


def _entries(config: AppConfig, settings: SettingsStore) -> list[MenuEntry]:
    from launcher.screens.display_settings import DisplaySettingsScreen
    from launcher.screens.power import PowerScreen
    from launcher.screens.wifi import WifiScreen

    return [
        MenuEntry("Display", lambda: DisplaySettingsScreen(config, settings)),
        MenuEntry("Wi-Fi", lambda: WifiScreen(config)),
        MenuEntry("Power", lambda: PowerScreen(config)),
    ]


class SettingsMenuScreen(Screen):
    def __init__(self, config: AppConfig, settings: SettingsStore) -> None:
        self._entries = _entries(config, settings)
        self._list: ListView[MenuEntry] = ListView(self._entries, label=lambda e: e.label)

    def render(self, canvas: Canvas) -> None:
        StatusBar.render(canvas, "Settings")
        self._list.render(canvas, _MENU_BOX)
        Footer.render(canvas, "Up/Dn: Move   A: Select   B: Back")

    def handle(self, event: Event) -> Outcome:
        if not isinstance(event, ButtonEvent):
            return Outcome.ignored()
        if event.name == UP:
            return Outcome(dirty=self._list.move(-1))
        if event.name == DOWN:
            return Outcome(dirty=self._list.move(1))
        if event.name == A:
            entry = self._list.current
            if entry is None:
                return Outcome.ignored()
            return Outcome(command=Push(entry.factory()), full_refresh=True)
        if event.name == B:
            return Outcome(command=Pop(), full_refresh=True)
        return Outcome.ignored()
