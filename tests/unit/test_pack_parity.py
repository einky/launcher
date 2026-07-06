"""The launcher's fast Pillow packing must be byte-identical to runtime's.

``Canvas.pack()`` thresholds with ``dither=NONE`` and packs via Pillow's C
``tobytes()``; the runtime dispatch path packs game frames with ``pack_1bit``.
Both must agree bit-for-bit so launcher chrome and game frames land the same way
on the panel (bit=1 == white, MSB-first).
"""

from __future__ import annotations

import numpy as np
from frame_processor.dither import pack_1bit
from PIL import Image

from launcher.display.render import Canvas
from launcher.geometry import FRAME_BYTES, PANEL_HEIGHT, PANEL_WIDTH


def test_pack_length_matches_frame_bytes() -> None:
    assert len(Canvas().pack()) == FRAME_BYTES


def test_parity_pure_black_white() -> None:
    canvas = Canvas()
    canvas.filled_rect((0, 0, 400, 240), fill=0)
    canvas.filled_rect((400, 240, 800, 480), fill=0)
    assert canvas.pack() == pack_1bit(np.asarray(canvas.image, dtype=np.uint8))


def test_parity_across_all_grey_levels() -> None:
    # Both packers threshold at the same boundary, so any grey (e.g. antialiased
    # text edges) maps identically. Column x uses grey level x % 256.
    img = Image.new("L", (PANEL_WIDTH, PANEL_HEIGHT))
    ramp = np.tile((np.arange(PANEL_WIDTH) % 256).astype(np.uint8), (PANEL_HEIGHT, 1))
    img = Image.fromarray(ramp, mode="L")
    via_pillow = img.convert("1", dither=Image.Dither.NONE).tobytes()
    via_runtime = pack_1bit(np.asarray(img, dtype=np.uint8))
    assert via_pillow == via_runtime
