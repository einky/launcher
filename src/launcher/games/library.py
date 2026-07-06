"""Scan a games root into an ordered list of ``Game`` objects."""

from __future__ import annotations

import logging
from pathlib import Path

from launcher.games.manifest import Game, load_game

log = logging.getLogger(__name__)


def scan_games(root: Path) -> list[Game]:
    """Return every game project directly under ``root``, ordered for display."""
    if not root.is_dir():
        log.warning("games dir %s does not exist", root)
        return []
    games = [g for child in sorted(root.iterdir()) if (g := _try_load(child)) is not None]
    return order_games(games, last_played=None)


def _try_load(child: Path) -> Game | None:
    if not child.is_dir():
        return None
    return load_game(child)


def order_games(games: list[Game], last_played: str | None) -> list[Game]:
    """Sort by (sort_key, title); hoist the last-played game to the top if given."""
    ordered = sorted(games, key=lambda g: (g.sort_key, g.title.lower()))
    if last_played is not None:
        ordered.sort(key=lambda g: g.slug != last_played)
    return ordered
