"""einky-launcher: the first-boot launcher/dashboard for the Einky handheld.

A pure-Python launcher that renders 1-bit frames with Pillow and pushes them
through the shared ``einky-runtime`` panel driver, reads the 7 GPIO buttons via
the shared keymap, and spawns Ren'Py games as supervised child processes. It
owns the panel (SPI) and the buttons (GPIO) for the whole uptime; games only
push PNG frames and receive button names over the engine-capture sockets.
"""

from __future__ import annotations

__version__ = "0.1.0"
