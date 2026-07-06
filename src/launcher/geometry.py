"""Panel geometry, re-exported from the runtime contract.

The single source of truth for panel size / frame size is the generated
``frame_processor.constants`` in the sibling ``einky-runtime`` package (which is
generated from ``meta/shared/hardware.toml``). Importing them here keeps the
launcher on the same contract without adding a third generated copy (ADR 0008).
"""

from __future__ import annotations

from frame_processor.constants import (
    FRAME_BYTES,
    FULL_REFRESH_EVERY,
    PANEL_HEIGHT,
    PANEL_WIDTH,
)

# Drawing colours in the mode-"L" compositing image. The UI is strictly black
# and white (no greys) so the threshold-to-1-bit step never has to dither chrome.
BLACK = 0
WHITE = 255

__all__ = [
    "BLACK",
    "FRAME_BYTES",
    "FULL_REFRESH_EVERY",
    "PANEL_HEIGHT",
    "PANEL_WIDTH",
    "WHITE",
]
