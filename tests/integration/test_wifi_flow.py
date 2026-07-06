"""Drive the Wi-Fi screen end-to-end against the mock backend."""

from __future__ import annotations

from launcher.config import AppConfig
from launcher.display.render import Canvas
from launcher.events import ButtonEvent
from launcher.screens.wifi import WifiScreen
from launcher.settings.wifi import MockBackend, NullBackend


def _render_ok(screen: WifiScreen) -> None:
    screen.render(Canvas())  # must not raise in any state


def test_secured_network_join_flow() -> None:
    screen = WifiScreen(AppConfig.from_env(), backend=MockBackend())
    screen.on_enter()  # scans
    _render_ok(screen)

    screen.handle(ButtonEvent("a"))  # first network (einky-lab, secured) -> password
    assert screen._state == "password"
    _render_ok(screen)

    screen.handle(ButtonEvent("a"))  # type a char
    screen.handle(ButtonEvent("start"))  # submit
    assert screen._state == "result"
    assert screen._result_ok is True
    _render_ok(screen)


def test_rescan_and_back() -> None:
    screen = WifiScreen(AppConfig.from_env(), backend=MockBackend())
    screen.on_enter()
    screen.handle(ButtonEvent("start"))  # rescan
    out = screen.handle(ButtonEvent("b"))  # back
    assert out.command is not None  # a Pop


def test_unavailable_backend_renders_and_backs_out() -> None:
    screen = WifiScreen(AppConfig.from_env(), backend=NullBackend())
    screen.on_enter()
    _render_ok(screen)
    out = screen.handle(ButtonEvent("b"))
    assert out.command is not None  # Pop
