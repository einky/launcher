"""The per-frame drawing surface.

A ``Canvas`` is a fresh mode-"L" (8-bit grey) 800x480 image the top screen draws
into each frame; ``pack()`` thresholds it to 1-bit and returns the 48000-byte
MSB-first frame the panel expects. We threshold with ``dither=NONE`` (not
Floyd-Steinberg) because the UI is authored in pure black/white, so this is
byte-identical to the runtime's ``pack_1bit`` (asserted by a parity test) while
staying off the slow pure-Python dither used for game frames.
"""

from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont

from launcher.geometry import BLACK, FRAME_BYTES, PANEL_HEIGHT, PANEL_WIDTH

FontLike = ImageFont.FreeTypeFont | ImageFont.ImageFont
Box = tuple[int, int, int, int]


class Canvas:
    """A single 800x480 frame under construction."""

    def __init__(self) -> None:
        self.image = Image.new("L", (PANEL_WIDTH, PANEL_HEIGHT), "white")
        self.draw = ImageDraw.Draw(self.image)

    # --- drawing helpers -----------------------------------------------------
    def text(
        self,
        xy: tuple[int, int],
        s: str,
        font: FontLike,
        fill: int = BLACK,
        anchor: str | None = None,
    ) -> None:
        self.draw.text(xy, s, font=font, fill=fill, anchor=anchor)

    def text_size(self, s: str, font: FontLike) -> tuple[int, int]:
        left, top, right, bottom = self.draw.textbbox((0, 0), s, font=font)
        return int(right - left), int(bottom - top)

    def filled_rect(self, box: Box, fill: int = BLACK) -> None:
        self.draw.rectangle(box, fill=fill)

    def rect(self, box: Box, outline: int = BLACK, width: int = 1, fill: int | None = None) -> None:
        self.draw.rectangle(box, outline=outline, width=width, fill=fill)

    def hline(self, y: int, x0: int = 0, x1: int = PANEL_WIDTH, width: int = 1) -> None:
        self.draw.line((x0, y, x1, y), fill=BLACK, width=width)

    def paste(self, image: Image.Image, xy: tuple[int, int]) -> None:
        self.image.paste(image, xy)

    # --- output --------------------------------------------------------------
    def pack(self) -> bytes:
        packed = self.image.convert("1", dither=Image.Dither.NONE).tobytes()
        if len(packed) != FRAME_BYTES:
            raise ValueError(f"packed frame is {len(packed)} bytes, expected {FRAME_BYTES}")
        return packed


def ellipsize(canvas: Canvas, s: str, font: FontLike, max_width: int) -> str:
    """Truncate ``s`` with an ellipsis so it fits within ``max_width`` pixels."""
    if canvas.text_size(s, font)[0] <= max_width:
        return s
    ellipsis = "..."
    while s and canvas.text_size(s + ellipsis, font)[0] > max_width:
        s = s[:-1]
    return s + ellipsis
