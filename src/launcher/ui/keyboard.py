"""A d-pad-driven on-screen keyboard for entering a Wi-Fi passphrase.

Up/Down/Left/Right move the cursor over a character grid; A types the focused
key. The grid includes SHIFT (case), SPACE, DEL (backspace) and OK (submit); the
owning screen also maps B->backspace and Start->submit as shortcuts.
"""

from __future__ import annotations

from launcher.display.render import Box, Canvas
from launcher.geometry import BLACK, WHITE
from launcher.ui import theme

SHIFT, SPACE, DEL, OK = "SHIFT", "SPACE", "DEL", "OK"

_LAYOUT: list[list[str]] = [
    list("1234567890"),
    list("qwertyuiop"),
    list("asdfghjkl"),
    list("zxcvbnm"),
    ["-", "_", ".", "@", "!", "#", "?", "&"],
    [SHIFT, SPACE, DEL, OK],
]

_LABELS = {SHIFT: "Aa", SPACE: "spc", DEL: "del", OK: "OK"}


class OnScreenKeyboard:
    def __init__(self) -> None:
        self.text = ""
        self._row = 0
        self._col = 0
        self._shift = False

    def move(self, d_row: int, d_col: int) -> bool:
        row = min(max(self._row + d_row, 0), len(_LAYOUT) - 1)
        col = self._col + d_col
        row_len = len(_LAYOUT[row])
        col = min(max(col, 0), row_len - 1)
        if (row, col) == (self._row, self._col):
            return False
        self._row, self._col = row, col
        return True

    def activate(self) -> bool:
        """Type / act on the focused key. Returns True if OK (submit) was pressed."""
        key = _LAYOUT[self._row][self._col]
        if key == OK:
            return True
        if key == SHIFT:
            self._shift = not self._shift
        elif key == SPACE:
            self.text += " "
        elif key == DEL:
            self.backspace()
        else:
            self.text += key.upper() if self._shift else key
        return False

    def backspace(self) -> None:
        self.text = self.text[:-1]

    def render(self, canvas: Canvas, box: Box, masked: str) -> None:
        x0, y0, x1, y1 = box
        font = theme.body_font()
        # Entry field.
        field_h = 44
        canvas.rect((x0, y0, x1, y0 + field_h), outline=BLACK, width=2)
        shown = masked if masked else " "
        canvas.text((x0 + 12, y0 + 8), shown, font=font, fill=BLACK)

        # Key grid below the field.
        grid_top = y0 + field_h + 12
        rows = len(_LAYOUT)
        row_h = (y1 - grid_top) // rows
        kfont = theme.small_font()
        for r, row in enumerate(_LAYOUT):
            cell_w = (x1 - x0) // len(row)
            ry = grid_top + r * row_h
            for c, key in enumerate(row):
                cx = x0 + c * cell_w
                selected = (r, c) == (self._row, self._col)
                cell = (cx + 2, ry + 2, cx + cell_w - 2, ry + row_h - 2)
                if selected:
                    canvas.filled_rect(cell, fill=BLACK)
                else:
                    canvas.rect(cell, outline=BLACK, width=1)
                label = self._label(key)
                lw, lh = canvas.text_size(label, kfont)
                canvas.text(
                    ((cell[0] + cell[2]) // 2 - lw // 2, (cell[1] + cell[3]) // 2 - lh // 2),
                    label,
                    font=kfont,
                    fill=WHITE if selected else BLACK,
                )

    def _label(self, key: str) -> str:
        if key in _LABELS:
            return _LABELS[key] if key != SHIFT else ("AB" if self._shift else "ab")
        return key.upper() if self._shift and key.isalpha() else key
