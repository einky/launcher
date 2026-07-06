"""Wi-Fi settings: scan, pick a network, enter a passphrase, join.

A small state machine: LIST (scan results) -> PASSWORD (on-screen keyboard for a
secured network) -> RESULT. An unavailable backend (no wlan0) shows a notice.
"""

from __future__ import annotations

from launcher.config import AppConfig
from launcher.display.render import Canvas, ellipsize
from launcher.events import DOWN, LEFT, RIGHT, START, UP, A, B, ButtonEvent, Event
from launcher.geometry import BLACK, PANEL_HEIGHT, PANEL_WIDTH
from launcher.settings.wifi import Network, WifiBackend, make_wifi_backend
from launcher.ui import theme
from launcher.ui.core import Outcome, Pop, Screen
from launcher.ui.keyboard import OnScreenKeyboard
from launcher.ui.widgets import Footer, ListView, StatusBar

_LIST_BOX = (16, StatusBar.HEIGHT + 40, PANEL_WIDTH - 16, Footer.Y - 16)
_KBD_BOX = (16, StatusBar.HEIGHT + 12, PANEL_WIDTH - 16, Footer.Y - 12)

_LIST, _PASSWORD, _RESULT = "list", "password", "result"


class WifiScreen(Screen):
    def __init__(self, config: AppConfig, backend: WifiBackend | None = None) -> None:
        self._config = config
        self._wifi = backend if backend is not None else make_wifi_backend()
        self._state = _LIST
        self._networks: list[Network] = []
        self._list: ListView[Network] = ListView([], label=self._label)
        self._kbd = OnScreenKeyboard()
        self._target: Network | None = None
        self._result_ok = False

    def on_enter(self) -> None:
        if self._wifi.available():
            self._rescan()

    # --- rendering -----------------------------------------------------------
    def render(self, canvas: Canvas) -> None:
        if not self._wifi.available():
            self._render_unavailable(canvas)
            return
        if self._state == _PASSWORD:
            self._render_password(canvas)
        elif self._state == _RESULT:
            self._render_result(canvas)
        else:
            self._render_list(canvas)

    def _render_unavailable(self, canvas: Canvas) -> None:
        StatusBar.render(canvas, "Wi-Fi")
        font = theme.body_font()
        msg = "Wi-Fi unavailable on this device"
        w, h = canvas.text_size(msg, font)
        canvas.text((PANEL_WIDTH // 2 - w // 2, PANEL_HEIGHT // 2 - h), msg, font=font, fill=BLACK)
        Footer.render(canvas, "B: Back")

    def _render_list(self, canvas: Canvas) -> None:
        status = self._wifi.status()
        right = f"Connected: {status.ssid}" if status.connected else "Not connected"
        StatusBar.render(canvas, "Wi-Fi", right=right)
        if not self._networks:
            canvas.text((24, StatusBar.HEIGHT + 40), "No networks found", theme.body_font())
        else:
            self._list.render(canvas, _LIST_BOX)
        Footer.render(canvas, "A: Join   Start: Rescan   B: Back")

    def _render_password(self, canvas: Canvas) -> None:
        ssid = self._target.ssid if self._target else ""
        StatusBar.render(canvas, ellipsize(canvas, f"Wi-Fi: {ssid}", theme.heading_font(), 700))
        self._kbd.render(canvas, _KBD_BOX, self._kbd.text)
        Footer.render(canvas, "A: Type   B: Backspace   Start: Connect")

    def _render_result(self, canvas: Canvas) -> None:
        StatusBar.render(canvas, "Wi-Fi")
        font = theme.body_font()
        status = self._wifi.status()
        if self._result_ok:
            msg = f"Connected to {status.ssid}"
            sub = f"IP {status.ip}" if status.ip else ""
        else:
            msg = "Could not connect"
            sub = "Check the passphrase and try again."
        w, _ = canvas.text_size(msg, font)
        canvas.text((PANEL_WIDTH // 2 - w // 2, PANEL_HEIGHT // 2 - 40), msg, font=font, fill=BLACK)
        if sub:
            sw, _ = canvas.text_size(sub, theme.small_font())
            canvas.text(
                (PANEL_WIDTH // 2 - sw // 2, PANEL_HEIGHT // 2 + 10), sub, theme.small_font(), BLACK
            )
        Footer.render(canvas, "B: Back")

    # --- input ---------------------------------------------------------------
    def handle(self, event: Event) -> Outcome:
        if not isinstance(event, ButtonEvent):
            return Outcome.ignored()
        if not self._wifi.available():
            return self._pop_on_b(event)
        if self._state == _PASSWORD:
            return self._handle_password(event)
        if self._state == _RESULT:
            if event.name == B:
                self._state = _LIST
                return Outcome(full_refresh=True)
            return Outcome.ignored()
        return self._handle_list(event)

    def _handle_list(self, event: ButtonEvent) -> Outcome:
        if event.name == UP:
            return Outcome(dirty=self._list.move(-1))
        if event.name == DOWN:
            return Outcome(dirty=self._list.move(1))
        if event.name == START:
            self._rescan()
            return Outcome(full_refresh=True)
        if event.name == A:
            target = self._list.current
            if target is None:
                return Outcome.ignored()
            if target.secured:
                self._target = target
                self._kbd = OnScreenKeyboard()
                self._state = _PASSWORD
                return Outcome(full_refresh=True)
            return self._connect(target, None)
        if event.name == B:
            return Outcome(command=Pop(), full_refresh=True)
        return Outcome.ignored()

    def _handle_password(self, event: ButtonEvent) -> Outcome:
        if event.name == UP:
            return Outcome(dirty=self._kbd.move(-1, 0))
        if event.name == DOWN:
            return Outcome(dirty=self._kbd.move(1, 0))
        if event.name == LEFT:
            return Outcome(dirty=self._kbd.move(0, -1))
        if event.name == RIGHT:
            return Outcome(dirty=self._kbd.move(0, 1))
        if event.name == A:
            if self._kbd.activate():  # OK pressed
                return self._submit_password()
            return Outcome(dirty=True)
        if event.name == B:
            self._kbd.backspace()
            return Outcome(dirty=True)
        if event.name == START:
            return self._submit_password()
        return Outcome.ignored()

    def _submit_password(self) -> Outcome:
        assert self._target is not None
        return self._connect(self._target, self._kbd.text)

    def _connect(self, network: Network, psk: str | None) -> Outcome:
        self._result_ok = self._wifi.connect(network.ssid, psk)
        self._state = _RESULT
        return Outcome(full_refresh=True)

    def _pop_on_b(self, event: ButtonEvent) -> Outcome:
        if event.name == B:
            return Outcome(command=Pop(), full_refresh=True)
        return Outcome.ignored()

    # --- helpers -------------------------------------------------------------
    def _rescan(self) -> None:
        self._networks = self._wifi.scan()
        self._list = ListView(self._networks, label=self._label)

    @staticmethod
    def _label(network: Network) -> str:
        lock = "[*]" if network.secured else "   "
        return f"{lock} {network.ssid}  ({network.signal}%)"
