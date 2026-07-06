from __future__ import annotations

from pathlib import Path

from launcher.games.library import order_games, scan_games
from launcher.games.manifest import Game


def test_scan_finds_and_orders_games(tmp_path: Path) -> None:
    for name in ("bravo", "alpha"):
        (tmp_path / name / "game").mkdir(parents=True)
    (tmp_path / "loose_file").write_text("x")
    (tmp_path / "not_a_game").mkdir()

    games = scan_games(tmp_path)
    assert [g.slug for g in games] == ["alpha", "bravo"]


def test_scan_missing_root_is_empty(tmp_path: Path) -> None:
    assert scan_games(tmp_path / "nope") == []


def test_sort_key_beats_title() -> None:
    games = [
        Game(slug="z", title="Zed", path=Path("z"), sort_key="010"),
        Game(slug="a", title="Aardvark", path=Path("a"), sort_key="020"),
    ]
    assert [g.slug for g in order_games(games, last_played=None)] == ["z", "a"]


def test_last_played_hoisted() -> None:
    games = [
        Game(slug="a", title="A", path=Path("a")),
        Game(slug="b", title="B", path=Path("b")),
    ]
    assert order_games(games, last_played="b")[0].slug == "b"
