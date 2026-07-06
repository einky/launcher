"""Events that flow from input sources / the session into the main loop.

Every blocking source (GPIO, TCP, stdin, the game watcher) runs on its own
thread and puts ``Event`` values on a single ``queue.Queue`` that the main loop
drains. Keeping one event type per concern (button vs hold vs game-exit) lets
screens pattern-match without caring which transport produced the press.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from time import monotonic

# Canonical button names, matching the runtime keymap `name` field.
UP = "up"
DOWN = "down"
LEFT = "left"
RIGHT = "right"
A = "a"
B = "b"
START = "start"


@dataclass(frozen=True)
class ButtonEvent:
    """A discrete button press, identified by its canonical name."""

    name: str
    at: float = field(default_factory=monotonic)


@dataclass(frozen=True)
class HoldEvent:
    """A button held past the long-press threshold (the exit-game combo)."""

    name: str
    at: float = field(default_factory=monotonic)


@dataclass(frozen=True)
class GameExitEvent:
    """The spawned game process exited (delivered by the session watcher)."""

    returncode: int
    fast: bool = False  # exited suspiciously quickly (likely a crash on launch)


@dataclass(frozen=True)
class RedrawEvent:
    """Ask the main loop to re-render, optionally forcing a full refresh."""

    full: bool = False


@dataclass(frozen=True)
class QuitEvent:
    """Ask the main loop to shut down cleanly."""


Event = ButtonEvent | HoldEvent | GameExitEvent | RedrawEvent | QuitEvent
