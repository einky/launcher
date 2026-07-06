from __future__ import annotations

from pathlib import Path

from launcher.games.manifest import load_game


def _make_game(root: Path, name: str) -> Path:
    game_dir = root / name
    (game_dir / "game").mkdir(parents=True)
    return game_dir


def test_non_game_dir_returns_none(tmp_path: Path) -> None:
    (tmp_path / "not_a_game").mkdir()
    assert load_game(tmp_path / "not_a_game") is None


def test_bare_game_uses_dirname(tmp_path: Path) -> None:
    game_dir = _make_game(tmp_path, "the_question")
    game = load_game(game_dir)
    assert game is not None
    assert game.title == "the_question"
    assert game.slug == "the_question"
    assert game.author is None


def test_manifest_fields(tmp_path: Path) -> None:
    game_dir = _make_game(tmp_path, "q")
    (game_dir / "inky-manifest.toml").write_text(
        'title = "The Question"\nauthor = "Tom"\nsort_key = "010"\n', encoding="utf-8"
    )
    game = load_game(game_dir)
    assert game is not None
    assert (game.title, game.author, game.sort_key) == ("The Question", "Tom", "010")


def test_missing_cover_is_dropped(tmp_path: Path) -> None:
    game_dir = _make_game(tmp_path, "q")
    (game_dir / "inky-manifest.toml").write_text('cover = "nope.png"\n', encoding="utf-8")
    game = load_game(game_dir)
    assert game is not None
    assert game.cover is None


def test_present_cover_is_resolved(tmp_path: Path) -> None:
    game_dir = _make_game(tmp_path, "q")
    (game_dir / "cover.png").write_bytes(b"not really a png but the file exists")
    (game_dir / "inky-manifest.toml").write_text('cover = "cover.png"\n', encoding="utf-8")
    game = load_game(game_dir)
    assert game is not None
    assert game.cover == game_dir / "cover.png"


def test_bad_manifest_is_ignored(tmp_path: Path) -> None:
    game_dir = _make_game(tmp_path, "q")
    (game_dir / "inky-manifest.toml").write_text("this is not = valid = toml", encoding="utf-8")
    game = load_game(game_dir)
    assert game is not None
    assert game.title == "q"  # fell back to dirname
