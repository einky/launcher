"""Cover-art loading: fit to a tile, dither to 1-bit, cache to disk.

Cover art is the one place the launcher *does* want Floyd-Steinberg dithering
(photographic source, not authored B/W), so we use Pillow's C-implemented
``convert("1", FLOYDSTEINBERG)`` and cache the result keyed by source mtime, so
the slow conversion happens once per cover rather than every frame.
"""

from __future__ import annotations

import logging
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from launcher.games.manifest import Game

log = logging.getLogger(__name__)

COVER_SIZE = (260, 330)


def _cache_path(cache_dir: Path, slug: str) -> Path:
    return cache_dir / f"{slug}.png"


def load_cover(game: Game, cache_dir: Path, dither: bool = True) -> Image.Image | None:
    """Return a 1-bit-rendered mode-"L" cover tile for ``game``, or ``None``.

    ``dither`` picks Floyd-Steinberg (photographic look) vs a hard threshold. The
    cache key encodes the mode so toggling the setting doesn't serve a stale tile.
    """
    if game.cover is None:
        return None

    mode = "fs" if dither else "th"
    cache = _cache_path(cache_dir, f"{game.slug}-{mode}")
    try:
        if cache.is_file() and cache.stat().st_mtime >= game.cover.stat().st_mtime:
            return Image.open(cache).convert("L")
    except OSError as e:
        log.warning("cover cache read failed for %s: %s", game.slug, e)

    try:
        src = Image.open(game.cover).convert("L")
    except (OSError, UnidentifiedImageError) as e:
        log.warning("cannot read cover %s: %s", game.cover, e)
        return None

    tile = _fit(src, COVER_SIZE)
    dither_mode = Image.Dither.FLOYDSTEINBERG if dither else Image.Dither.NONE
    rendered = tile.convert("1", dither=dither_mode)
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        rendered.save(cache)
    except OSError as e:
        log.warning("cover cache write failed for %s: %s", game.slug, e)
    return rendered.convert("L")


def _fit(img: Image.Image, size: tuple[int, int]) -> Image.Image:
    """Letterbox ``img`` onto a white tile of ``size``, preserving aspect ratio."""
    tile = Image.new("L", size, "white")
    scaled = img.copy()
    scaled.thumbnail(size, Image.Resampling.LANCZOS)
    tile.paste(scaled, ((size[0] - scaled.width) // 2, (size[1] - scaled.height) // 2))
    return tile
