#!/usr/bin/env python3
"""A stand-in for Ren'Py used by the session integration test.

Mimics the game side of the engine-capture contract: connect to
``$RENPY_EINK_SOCKET`` and push a few PNG frames framed ``[u32 BE length][PNG]``,
then idle until terminated. It ignores the game path argument.
"""

from __future__ import annotations

import os
import signal
import socket
import struct
import sys
import time
from io import BytesIO

from PIL import Image


def main() -> int:
    eink = os.environ["RENPY_EINK_SOCKET"]
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    for _ in range(100):
        try:
            sock.connect(eink)
            break
        except OSError:
            time.sleep(0.05)
    else:
        return 3

    for color in ((0, 0, 0), (255, 255, 255), (0, 0, 0)):
        buf = BytesIO()
        Image.new("RGB", (800, 480), color).save(buf, format="PNG")
        data = buf.getvalue()
        sock.sendall(struct.pack(">I", len(data)) + data)
        time.sleep(0.1)

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    while True:
        time.sleep(0.2)


if __name__ == "__main__":
    sys.exit(main())
