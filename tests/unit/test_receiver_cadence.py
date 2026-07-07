"""Pin the in-game full/partial refresh cadence (GameFrameReceiver._show).

The library→game handoff is a whole-screen change, so the first game frame must
be a full refresh; after that, every ``full_refresh_every``-th frame is full to
clear accumulated partial-refresh ghosting, and everything in between is partial.
"""

from __future__ import annotations

from pathlib import Path

import pytest

import launcher.session.receiver as receiver_mod
from launcher.display.backend import PngBackend
from launcher.geometry import FRAME_BYTES
from launcher.session.receiver import GameFrameReceiver


@pytest.fixture
def receiver(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[GameFrameReceiver, Path]:
    """A receiver wired to a PngBackend, with the dither pipeline stubbed out.

    The cadence decision is what's under test; decoding real PNGs through the
    pure-Python Floyd-Steinberg dither would dominate the test's runtime.
    """
    monkeypatch.setattr(receiver_mod, "decode_frame", lambda png: b"\xff" * FRAME_BYTES)
    out_dir = tmp_path / "frames"
    backend = PngBackend(out_dir)
    return GameFrameReceiver(backend, str(tmp_path / "eink.sock"), full_refresh_every=3), out_dir


def _tags(out_dir: Path) -> list[str]:
    return [p.stem.split("_")[-1] for p in sorted(out_dir.glob("frame_*.png"))]


def test_first_game_frame_is_full(receiver: tuple[GameFrameReceiver, Path]) -> None:
    rec, out_dir = receiver
    rec._show(b"png")
    assert _tags(out_dir) == ["full"]


def test_ghost_budget_forces_periodic_fulls(receiver: tuple[GameFrameReceiver, Path]) -> None:
    rec, out_dir = receiver
    for _ in range(6):
        rec._show(b"png")
    # N=3: frame 1 full (handoff), 3 and 6 full (budget), the rest partial.
    assert _tags(out_dir) == ["full", "partial", "full", "partial", "partial", "full"]
