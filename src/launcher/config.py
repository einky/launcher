"""Runtime configuration, wired from the environment.

The board overlays (``/etc/default/inky-session``) set these on device; the
Makefile sets them for host runs. Defaults are device-safe (spi/gpio) *except*
the two network ports, which are harmless when unused.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from frame_processor.constants import FRAME_TCP_PORT, FULL_REFRESH_EVERY, INPUT_TCP_PORT


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class AppConfig:
    display_backend: str  # "spi" | "tcp" | "png"
    input_source: str  # "gpio" | "tcp" | "stdin"
    games_dir: Path
    state_dir: Path
    frame_tcp_host: str
    frame_tcp_port: int
    input_tcp_host: str
    input_tcp_port: int
    spi_dev: str
    png_out_dir: Path
    full_refresh_every: int
    allow_power: bool
    # Slug of a game to boot invisibly in the background so pressing Play
    # adopts the already-running process (demo/kiosk snappiness). Unset = off.
    prewarm_game: str | None = None

    @classmethod
    def from_env(cls) -> AppConfig:
        state_dir = Path(_env("EINKY_STATE_DIR", "/var/lib/inky"))
        return cls(
            display_backend=_env("EINKY_DISPLAY_BACKEND", "spi"),
            input_source=_env("EINKY_INPUT_SOURCE", "gpio"),
            games_dir=Path(_env("EINKY_GAMES_DIR", "/opt/games")),
            state_dir=state_dir,
            frame_tcp_host=_env("EINKY_FRAME_TCP_HOST", "0.0.0.0"),
            frame_tcp_port=int(_env("EINKY_FRAME_TCP_PORT", str(FRAME_TCP_PORT))),
            input_tcp_host=_env("EINKY_INPUT_TCP_HOST", "0.0.0.0"),
            input_tcp_port=int(_env("EINKY_INPUT_TCP_PORT", str(INPUT_TCP_PORT))),
            spi_dev=_env("EINKY_SPI_DEV", "/dev/spidev0.0"),
            png_out_dir=Path(_env("EINKY_PNG_DIR", str(state_dir / "frames"))),
            full_refresh_every=int(_env("EINKY_FULL_REFRESH_EVERY", str(FULL_REFRESH_EVERY))),
            allow_power=_env("EINKY_ALLOW_POWER", "0") == "1",
            prewarm_game=_env("EINKY_PREWARM_GAME", "") or None,
        )
