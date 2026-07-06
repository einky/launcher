from __future__ import annotations

from launcher.ui.keyboard import OnScreenKeyboard


def test_types_first_key() -> None:
    kbd = OnScreenKeyboard()  # cursor at "1"
    assert kbd.activate() is False
    assert kbd.text == "1"


def test_backspace() -> None:
    kbd = OnScreenKeyboard()
    kbd.activate()
    kbd.activate()
    assert kbd.text == "11"
    kbd.backspace()
    assert kbd.text == "1"


def test_move_clamps_at_edges() -> None:
    kbd = OnScreenKeyboard()
    assert kbd.move(-1, 0) is False  # already at the top row
    assert kbd.move(0, -1) is False  # already at the left column
    assert kbd.move(1, 0) is True  # down one row


def test_shift_uppercases_letters() -> None:
    kbd = OnScreenKeyboard()
    kbd.move(5, 0)  # last row, SHIFT
    assert kbd.activate() is False  # toggles shift on
    kbd.move(-4, 0)  # up to the qwerty row, "q"
    kbd.activate()
    assert kbd.text == "Q"


def test_ok_submits() -> None:
    kbd = OnScreenKeyboard()
    kbd.move(5, 0)  # last row [SHIFT, SPACE, DEL, OK]
    kbd.move(0, 3)  # -> OK
    assert kbd.activate() is True


def test_space_and_del_keys() -> None:
    kbd = OnScreenKeyboard()
    kbd.activate()  # "1"
    kbd.move(5, 1)  # SPACE
    kbd.activate()
    assert kbd.text == "1 "
    kbd.move(0, 1)  # DEL
    kbd.activate()
    assert kbd.text == "1"
