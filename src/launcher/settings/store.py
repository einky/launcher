"""Persisted launcher settings (JSON on the writable rootfs / data dir).

Kept intentionally tiny and schema-tolerant: unknown keys are ignored and a
missing/corrupt file falls back to defaults, so a settings file from an older or
newer build never bricks the launcher. Writes are atomic (tmp + ``os.replace``).
"""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any

from launcher.geometry import FULL_REFRESH_EVERY

log = logging.getLogger(__name__)

_MIN_REFRESH = 1
_MAX_REFRESH = 120


class SettingsStore:
    def __init__(self, path: Path, default_full_refresh_every: int = FULL_REFRESH_EVERY) -> None:
        self._path = path
        self._data: dict[str, Any] = {
            "full_refresh_every": default_full_refresh_every,
            "cover_dither": True,
            "last_played": None,
        }
        self._load()

    def _load(self) -> None:
        try:
            loaded = json.loads(self._path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, json.JSONDecodeError) as e:
            log.warning("ignoring unreadable settings %s: %s", self._path, e)
            return
        if isinstance(loaded, dict):
            for key in self._data:
                if key in loaded:
                    self._data[key] = loaded[key]

    def save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_name(self._path.name + ".tmp")
            tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
            os.replace(tmp, self._path)
        except OSError as e:
            log.warning("could not persist settings to %s: %s", self._path, e)

    # --- typed accessors -----------------------------------------------------
    @property
    def full_refresh_every(self) -> int:
        return int(self._data["full_refresh_every"])

    @full_refresh_every.setter
    def full_refresh_every(self, value: int) -> None:
        self._data["full_refresh_every"] = max(_MIN_REFRESH, min(_MAX_REFRESH, value))

    @property
    def cover_dither(self) -> bool:
        return bool(self._data["cover_dither"])

    @cover_dither.setter
    def cover_dither(self, value: bool) -> None:
        self._data["cover_dither"] = bool(value)

    @property
    def last_played(self) -> str | None:
        value = self._data["last_played"]
        return value if isinstance(value, str) else None

    @last_played.setter
    def last_played(self, value: str | None) -> None:
        self._data["last_played"] = value
