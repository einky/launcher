"""Fonts and sizing for a 3.97" 800x480 1-bit panel viewed at arm's length.

Font resolution order (first hit wins), cached by pixel size:
  1. ``$EINKY_FONT_PATH`` (an explicit TTF override),
  2. a DejaVuSans bundled under ``assets/fonts/`` (shipped in the wheel),
  3. common on-image / system DejaVuSans paths (Buildroot ``dejavu`` package),
  4. Pillow's built-in scalable default (so host dev works with no fonts at all).
"""

from __future__ import annotations

import os
from functools import cache
from pathlib import Path

from PIL import ImageFont

# Semantic sizes tuned for 800x480 at reading distance.
TITLE = 40
HEADING = 30
BODY = 26
SMALL = 20

_ASSET_FONT = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "DejaVuSans.ttf"
_SYSTEM_FONTS = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf",
)


def _font_path() -> str | None:
    override = os.environ.get("EINKY_FONT_PATH")
    if override and Path(override).is_file():
        return override
    if _ASSET_FONT.is_file():
        return str(_ASSET_FONT)
    for candidate in _SYSTEM_FONTS:
        if Path(candidate).is_file():
            return candidate
    return None


@cache
def font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    path = _font_path()
    if path is not None:
        return ImageFont.truetype(path, size)
    # Pillow >= 10.1 returns a scalable built-in font for a given size.
    return ImageFont.load_default(size=size)


def title_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return font(TITLE)


def heading_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return font(HEADING)


def body_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return font(BODY)


def small_font() -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    return font(SMALL)
