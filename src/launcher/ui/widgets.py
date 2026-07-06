"""Reusable widgets for the 7-button focus model.

Kept deliberately small: a vertical ``ListView``, a top ``StatusBar``, a modal
``Dialog``, and a transient ``Toast``. Everything renders in pure black/white and
draws the focused row/button as an inverted (black) bar with white text — the
highest-contrast affordance on 1-bit e-ink.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Generic, TypeVar

from launcher.display.render import Box, Canvas, ellipsize
from launcher.geometry import BLACK, PANEL_WIDTH, WHITE
from launcher.ui import theme

T = TypeVar("T")


class ListView(Generic[T]):
    """A vertical, wrap-around, single-selection list."""

    def __init__(
        self,
        items: Sequence[T],
        label: Callable[[T], str],
        row_height: int = 44,
    ) -> None:
        self.items = list(items)
        self._label = label
        self._row_height = row_height
        self.index = 0
        self._top = 0  # index of the first visible row

    @property
    def current(self) -> T | None:
        if not self.items:
            return None
        return self.items[self.index]

    def move(self, delta: int) -> bool:
        """Move the selection by ``delta`` rows (wrapping). Returns False if a no-op."""
        if len(self.items) <= 1:
            return False
        self.index = (self.index + delta) % len(self.items)
        return True

    def _visible_rows(self, box: Box) -> int:
        _, y0, _, y1 = box
        return max(1, (y1 - y0) // self._row_height)

    def render(self, canvas: Canvas, box: Box) -> None:
        x0, y0, x1, _ = box
        rows = self._visible_rows(box)
        # Scroll so the selection stays visible.
        if self.index < self._top:
            self._top = self.index
        elif self.index >= self._top + rows:
            self._top = self.index - rows + 1

        font = theme.body_font()
        pad = 10
        for i in range(self._top, min(self._top + rows, len(self.items))):
            row_y = y0 + (i - self._top) * self._row_height
            selected = i == self.index
            if selected:
                canvas.filled_rect((x0, row_y, x1, row_y + self._row_height - 4), fill=BLACK)
            text = ellipsize(canvas, self._label(self.items[i]), font, x1 - x0 - 2 * pad)
            canvas.text(
                (x0 + pad, row_y + pad),
                text,
                font=font,
                fill=WHITE if selected else BLACK,
            )


class StatusBar:
    """The fixed title bar drawn at the top of every screen."""

    HEIGHT = 62

    @staticmethod
    def render(canvas: Canvas, title: str, right: str | None = None) -> None:
        canvas.text((20, 12), title, font=theme.heading_font(), fill=BLACK)
        if right:
            font = theme.small_font()
            w, _ = canvas.text_size(right, font)
            canvas.text((PANEL_WIDTH - 20 - w, 20), right, font=font, fill=BLACK)
        canvas.hline(StatusBar.HEIGHT, x0=0, x1=PANEL_WIDTH, width=2)


class Footer:
    """A one-line hint bar drawn at the bottom (button legend)."""

    Y = 448

    @staticmethod
    def render(canvas: Canvas, hint: str) -> None:
        canvas.hline(Footer.Y - 8, x0=0, x1=PANEL_WIDTH, width=1)
        canvas.text((20, Footer.Y), hint, font=theme.small_font(), fill=BLACK)


class Dialog:
    """A modal confirm box with left/right focusable options."""

    def __init__(self, message: str, options: Sequence[str]) -> None:
        self.message = message
        self.options = list(options)
        self.index = 0

    @property
    def current(self) -> str:
        return self.options[self.index]

    def move(self, delta: int) -> bool:
        new = min(max(self.index + delta, 0), len(self.options) - 1)
        if new == self.index:
            return False
        self.index = new
        return True

    def render(self, canvas: Canvas) -> None:
        box = (120, 150, PANEL_WIDTH - 120, 330)
        x0, y0, x1, y1 = box
        canvas.filled_rect(box, fill=WHITE)
        canvas.rect(box, outline=BLACK, width=3)
        font = theme.body_font()
        mw, _ = canvas.text_size(self.message, font)
        canvas.text(((x0 + x1) // 2 - mw // 2, y0 + 30), self.message, font=font, fill=BLACK)

        n = len(self.options)
        slot = (x1 - x0) // n
        for i, opt in enumerate(self.options):
            selected = i == self.index
            bx0 = x0 + i * slot + 20
            bx1 = x0 + (i + 1) * slot - 20
            bbox = (bx0, y1 - 70, bx1, y1 - 20)
            if selected:
                canvas.filled_rect(bbox, fill=BLACK)
            else:
                canvas.rect(bbox, outline=BLACK, width=2)
            ow, oh = canvas.text_size(opt, font)
            canvas.text(
                ((bx0 + bx1) // 2 - ow // 2, (bbox[1] + bbox[3]) // 2 - oh // 2),
                opt,
                font=font,
                fill=WHITE if selected else BLACK,
            )


class Toast:
    """A transient centered message near the bottom of the screen."""

    @staticmethod
    def render(canvas: Canvas, message: str) -> None:
        font = theme.body_font()
        w, h = canvas.text_size(message, font)
        box = (PANEL_WIDTH // 2 - w // 2 - 24, 380, PANEL_WIDTH // 2 + w // 2 + 24, 380 + h + 24)
        canvas.filled_rect(box, fill=WHITE)
        canvas.rect(box, outline=BLACK, width=2)
        canvas.text((box[0] + 24, box[1] + 12), message, font=font, fill=BLACK)
