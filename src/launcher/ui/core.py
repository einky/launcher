"""Screen model, navigation stack, and the command protocol between them.

A ``Screen`` draws a full frame and handles one event at a time, returning an
``Outcome``: whether anything visible changed (``dirty``), whether the change
needs a full refresh, and an optional ``Command`` for the app to act on
(navigate, launch a game, power off, quit). The ``Navigator`` owns the screen
stack and calls ``on_enter``/``on_exit`` as screens come and go.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from launcher.display.render import Canvas
from launcher.events import Event

if TYPE_CHECKING:
    from launcher.games.manifest import Game


class Command:
    """Base for app-level actions a screen can request."""


@dataclass(frozen=True)
class Push(Command):
    screen: Screen


@dataclass(frozen=True)
class Pop(Command):
    pass


@dataclass(frozen=True)
class Replace(Command):
    screen: Screen


@dataclass(frozen=True)
class LaunchGame(Command):
    game: Game


@dataclass(frozen=True)
class PowerAction(Command):
    kind: str  # "poweroff" | "reboot"


@dataclass(frozen=True)
class ApplySettings(Command):
    """A setting changed; ask the app to re-read anything it caches (the policy)."""


@dataclass(frozen=True)
class Quit(Command):
    pass


@dataclass(frozen=True)
class Outcome:
    """Result of ``Screen.handle``.

    ``dirty=True`` (the default) re-renders the frame; a screen that ignored the
    event returns ``Outcome.ignored()`` so e-ink doesn't flash for a no-op.
    """

    command: Command | None = None
    full_refresh: bool = False
    dirty: bool = True

    @classmethod
    def ignored(cls) -> Outcome:
        return cls(command=None, full_refresh=False, dirty=False)


class Screen:
    def on_enter(self) -> None:
        """Called when this screen becomes the top of the stack."""

    def on_exit(self) -> None:
        """Called when this screen is popped or replaced."""

    def render(self, canvas: Canvas) -> None:
        raise NotImplementedError

    def handle(self, event: Event) -> Outcome:
        return Outcome.ignored()


class Navigator:
    """A stack of screens; the top one is live."""

    def __init__(self, root: Screen) -> None:
        self._stack: list[Screen] = [root]

    @property
    def top(self) -> Screen:
        return self._stack[-1]

    @property
    def depth(self) -> int:
        return len(self._stack)

    def push(self, screen: Screen) -> None:
        self.top.on_exit()
        self._stack.append(screen)
        screen.on_enter()

    def pop(self) -> bool:
        """Pop the top screen. Returns False if it was the last (root) screen."""
        if len(self._stack) <= 1:
            return False
        self._stack.pop().on_exit()
        self.top.on_enter()
        return True

    def replace(self, screen: Screen) -> None:
        self._stack.pop().on_exit()
        self._stack.append(screen)
        screen.on_enter()
