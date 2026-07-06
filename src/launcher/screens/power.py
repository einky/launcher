"""Power menu: shut down / restart, each behind a confirm dialog."""

from __future__ import annotations

from launcher.config import AppConfig
from launcher.display.render import Canvas
from launcher.events import DOWN, LEFT, RIGHT, UP, A, B, ButtonEvent, Event
from launcher.ui.core import Outcome, Pop, PowerAction, Screen
from launcher.ui.widgets import Dialog, Footer, ListView, StatusBar

_MENU_BOX = (16, StatusBar.HEIGHT + 12, 784, Footer.Y - 16)
_ACTIONS = (("Shut down", "poweroff"), ("Restart", "reboot"))


class PowerScreen(Screen):
    def __init__(self, config: AppConfig) -> None:
        self._config = config
        self._list: ListView[tuple[str, str]] = ListView(list(_ACTIONS), label=lambda a: a[0])
        self._dialog: Dialog | None = None
        self._pending: str | None = None

    def render(self, canvas: Canvas) -> None:
        StatusBar.render(canvas, "Power")
        self._list.render(canvas, _MENU_BOX)
        Footer.render(canvas, "Up/Dn: Move   A: Select   B: Back")
        if self._dialog is not None:
            self._dialog.render(canvas)

    def handle(self, event: Event) -> Outcome:
        if not isinstance(event, ButtonEvent):
            return Outcome.ignored()
        if self._dialog is not None:
            return self._handle_dialog(event)
        if event.name == UP:
            return Outcome(dirty=self._list.move(-1))
        if event.name == DOWN:
            return Outcome(dirty=self._list.move(1))
        if event.name == A:
            action = self._list.current
            if action is None:
                return Outcome.ignored()
            label, self._pending = action
            self._dialog = Dialog(f"{label}?", ["Cancel", "Confirm"])
            return Outcome(full_refresh=True)
        if event.name == B:
            return Outcome(command=Pop(), full_refresh=True)
        return Outcome.ignored()

    def _handle_dialog(self, event: ButtonEvent) -> Outcome:
        dialog = self._dialog
        assert dialog is not None
        if event.name in (LEFT, RIGHT):
            return Outcome(dirty=dialog.move(-1 if event.name == LEFT else 1))
        if event.name == A:
            confirmed = dialog.current == "Confirm"
            kind = self._pending
            self._dialog = None
            self._pending = None
            if confirmed and kind is not None:
                return Outcome(command=PowerAction(kind))
            return Outcome(full_refresh=True)  # cancelled -> redraw without the dialog
        if event.name == B:
            self._dialog = None
            self._pending = None
            return Outcome(full_refresh=True)
        return Outcome.ignored()
