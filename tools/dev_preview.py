#!/usr/bin/env python3
"""Live preview window for launcher frames (dev workstation / QEMU forward).

Connects as a TCP client to the launcher's frame server (``TcpBackend`` /
``TcpFrameSink``), decodes the length-prefixed 1-bit frames, and shows them in a
Tk window scaled up. This is the off-device stand-in for the e-ink panel.

    python3 tools/dev_preview.py --host 127.0.0.1 --port 5333

Wire format (little-endian): b"EINK" | u32 width | u32 height | packed 1-bit.
"""

from __future__ import annotations

import argparse
import struct
import tkinter as tk

from PIL import Image, ImageTk

MAGIC = b"EINK"
SCALE = 1


def _recv_exact(sock: object, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))  # type: ignore[attr-defined]
        if not chunk:
            raise ConnectionError("frame server closed the connection")
        buf += chunk
    return bytes(buf)


def _read_frame(sock: object) -> Image.Image:
    header = _recv_exact(sock, 12)
    if header[:4] != MAGIC:
        raise ValueError(f"bad magic {header[:4]!r}")
    width, height = struct.unpack("<II", header[4:12])
    packed = _recv_exact(sock, height * (width // 8))
    return Image.frombytes("1", (width, height), packed)


def main() -> int:
    import socket

    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5333)
    ap.add_argument("--scale", type=int, default=1)
    args = ap.parse_args()

    sock = socket.create_connection((args.host, args.port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    print(f"connected to {args.host}:{args.port}; waiting for frames…")

    root = tk.Tk()
    root.title("einky preview")
    label = tk.Label(root)
    label.pack()
    state: dict[str, object] = {}

    def poll() -> None:
        try:
            frame = _read_frame(sock)
        except (ConnectionError, ValueError, OSError) as e:
            print(f"preview ended: {e}")
            root.destroy()
            return
        if args.scale != 1:
            frame = frame.resize(
                (frame.width * args.scale, frame.height * args.scale), Image.Resampling.NEAREST
            )
        photo = ImageTk.PhotoImage(frame.convert("L"))
        label.configure(image=photo)
        state["photo"] = photo  # keep a reference so Tk doesn't GC it
        root.after(10, poll)

    root.after(10, poll)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
