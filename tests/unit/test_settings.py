from __future__ import annotations

from pathlib import Path

from launcher.settings.power import run_power_action
from launcher.settings.store import SettingsStore


def test_defaults_when_missing(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "settings.json", default_full_refresh_every=25)
    assert store.full_refresh_every == 25
    assert store.cover_dither is True
    assert store.last_played is None


def test_roundtrip_persists(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    store = SettingsStore(path)
    store.full_refresh_every = 12
    store.cover_dither = False
    store.last_played = "the_question"
    store.save()

    reloaded = SettingsStore(path)
    assert reloaded.full_refresh_every == 12
    assert reloaded.cover_dither is False
    assert reloaded.last_played == "the_question"


def test_full_refresh_is_clamped(tmp_path: Path) -> None:
    store = SettingsStore(tmp_path / "s.json")
    store.full_refresh_every = 0
    assert store.full_refresh_every == 1
    store.full_refresh_every = 9999
    assert store.full_refresh_every == 120


def test_corrupt_file_falls_back(tmp_path: Path) -> None:
    path = tmp_path / "settings.json"
    path.write_text("{ not valid json", encoding="utf-8")
    store = SettingsStore(path, default_full_refresh_every=30)
    assert store.full_refresh_every == 30


def test_power_suppressed_when_not_allowed() -> None:
    assert run_power_action("poweroff", allow=False) is False


def test_power_unknown_kind_rejected() -> None:
    import pytest

    with pytest.raises(ValueError, match="unknown power action"):
        run_power_action("explode", allow=True)
