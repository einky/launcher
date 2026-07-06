"""A game project and its optional metadata manifest.

A "game" is any directory containing a ``game/`` subdirectory (a Ren'Py project).
An optional ``inky-manifest.toml`` beside it supplies presentation metadata:

    title = "The Question"
    author = "Tom Rothamel"
    cover = "cover.png"      # relative to the game dir
    sort_key = "010"          # optional ordering hint; falls back to title

With no manifest the title is the directory name, so the stock ``the_question``
works with zero metadata.
"""

from __future__ import annotations

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger(__name__)

MANIFEST_NAME = "inky-manifest.toml"


@dataclass(frozen=True)
class Game:
    slug: str
    title: str
    path: Path  # the project dir (contains game/)
    author: str | None = None
    cover: Path | None = None
    sort_key: str = ""


def load_game(game_dir: Path) -> Game | None:
    """Build a ``Game`` from a project directory, or ``None`` if it isn't one."""
    if not (game_dir / "game").is_dir():
        return None

    data: dict[str, object] = {}
    manifest = game_dir / MANIFEST_NAME
    if manifest.is_file():
        try:
            data = tomllib.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as e:
            log.warning("ignoring bad manifest %s: %s", manifest, e)

    def _str(key: str) -> str | None:
        value = data.get(key)
        return value if isinstance(value, str) else None

    title = _str("title") or game_dir.name
    cover_name = _str("cover")
    cover = game_dir / cover_name if cover_name else None
    if cover is not None and not cover.is_file():
        cover = None
    return Game(
        slug=game_dir.name,
        title=title,
        path=game_dir,
        author=_str("author"),
        cover=cover,
        sort_key=_str("sort_key") or "",
    )
