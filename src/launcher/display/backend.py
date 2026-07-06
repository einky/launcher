"""Display backends: SPI panel on device, TCP preview / PNG dump off device.

All three take an already-packed 48000-byte frame and a ``full`` flag. The wire
preview protocol (reused from ``frame_processor.dispatch``) has no refresh-mode
field, so ``TcpBackend`` only logs the mode; the real distinction matters solely
on the panel via ``SpiBackend``.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol

from PIL import Image

from launcher.config import AppConfig
from launcher.geometry import PANEL_HEIGHT, PANEL_WIDTH

log = logging.getLogger(__name__)


class DisplayBackend(Protocol):
    def show(self, packed: bytes, full: bool) -> None: ...
    def close(self) -> None: ...


class SpiBackend:
    """Push frames to the GDEM0397T81P via the runtime C SPI driver."""

    def __init__(self, spi_dev: str) -> None:
        from spi_driver import open_panel

        self._panel = open_panel(spi_dev)
        self._panel.init()

    def show(self, packed: bytes, full: bool) -> None:
        if full:
            self._panel.full_refresh(packed)
        else:
            self._panel.partial_refresh(packed)

    def close(self) -> None:
        self._panel.sleep()


class TcpBackend:
    """Stream frames to a TCP preview client (dev workstation / QEMU forward)."""

    def __init__(self, host: str, port: int) -> None:
        from frame_processor.dispatch import TcpFrameSink

        self._sink = TcpFrameSink(host, port)

    def show(self, packed: bytes, full: bool) -> None:
        log.debug("frame (%s refresh)", "full" if full else "partial")
        self._sink.send(packed, PANEL_WIDTH, PANEL_HEIGHT)

    def close(self) -> None:
        self._sink.close()


class PngBackend:
    """Write each frame as a numbered PNG. Used by golden / headless tests."""

    def __init__(self, out_dir: Path) -> None:
        self._dir = out_dir
        self._dir.mkdir(parents=True, exist_ok=True)
        self.frame_count = 0
        self.last_packed: bytes | None = None

    def show(self, packed: bytes, full: bool) -> None:
        self.last_packed = packed
        img = Image.frombytes("1", (PANEL_WIDTH, PANEL_HEIGHT), packed).convert("L")
        tag = "full" if full else "partial"
        img.save(self._dir / f"frame_{self.frame_count:04d}_{tag}.png")
        self.frame_count += 1

    def close(self) -> None:
        pass


def make_backend(config: AppConfig) -> DisplayBackend:
    if config.display_backend == "spi":
        return SpiBackend(config.spi_dev)
    if config.display_backend == "tcp":
        return TcpBackend(config.frame_tcp_host, config.frame_tcp_port)
    if config.display_backend == "png":
        return PngBackend(config.png_out_dir)
    raise ValueError(
        f"unknown EINKY_DISPLAY_BACKEND={config.display_backend!r} "
        "(expected 'spi', 'tcp', or 'png')"
    )
