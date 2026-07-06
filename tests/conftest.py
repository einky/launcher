from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from launcher.app import App
from launcher.config import AppConfig
from launcher.display.backend import PngBackend


def make_config(games_dir: Path, state_dir: Path) -> AppConfig:
    return AppConfig(
        display_backend="png",
        input_source="stdin",
        games_dir=games_dir,
        state_dir=state_dir,
        frame_tcp_host="127.0.0.1",
        frame_tcp_port=5333,
        input_tcp_host="127.0.0.1",
        input_tcp_port=5334,
        spi_dev="/dev/null",
        png_out_dir=state_dir / "frames",
        full_refresh_every=30,
        allow_power=False,
    )


@pytest.fixture
def config_builder() -> Callable[[Path, Path], AppConfig]:
    """Expose ``make_config`` to tests that build an App with custom env."""
    return make_config


@pytest.fixture
def app_factory(tmp_path: Path) -> Callable[[list[str]], tuple[App, PngBackend]]:
    """Return a builder that creates games named ``names`` and a booted-ready App."""

    def build(names: list[str]) -> tuple[App, PngBackend]:
        games_dir = tmp_path / "games"
        for name in names:
            (games_dir / name / "game").mkdir(parents=True)
        config = make_config(games_dir, tmp_path / "state")
        backend = PngBackend(config.png_out_dir)
        return App(config, backend), backend

    return build
