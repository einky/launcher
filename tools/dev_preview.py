#!/usr/bin/env python3
"""Live preview window for launcher frames (dev workstation / QEMU forward).

Connects as a TCP client to the launcher's frame server (``TcpBackend`` /
``TcpFrameSink``), decodes the length-prefixed 1-bit frames, and shows them in a
Tk window scaled up. This is the off-device stand-in for the e-ink panel.

    python3 tools/dev_preview.py --host 127.0.0.1 --port 5333

With ``--input-port`` the same window is also the gamepad: key presses are
forwarded to the launcher's ``TcpSource`` (arrows/wasd move, j=a, k=b,
enter=start, h=hold start), so one window is both screen and controller and the
terminal stays free for the serial console.

    python3 tools/dev_preview.py --wait --scale 2 --input-port 5334

``--wait`` keeps retrying the connection until the guest launcher is listening
(so it can be started before/alongside QEMU) and reconnects when the stream
drops (e.g. the launcher supervisor restarts it after a game exits).

Wire format (little-endian): b"EINK" | u32 width | u32 height | packed 1-bit.
"""

from __future__ import annotations

import argparse
import queue
import socket
import struct
import threading
import time
import tkinter as tk

from PIL import Image, ImageTk

MAGIC = b"EINK"

# Tk keysym -> launcher button name. Mirrors tools/send_input.py's bindings.
_KEYSYMS = {
    "Up": "up",
    "Down": "down",
    "Left": "left",
    "Right": "right",
    "w": "up",
    "s": "down",
    "a": "left",
    "d": "right",
    "j": "a",
    "k": "b",
    "Return": "start",
    "KP_Enter": "start",
    "h": "hold:start",  # exit-game combo
}


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("frame server closed the connection")
        buf += chunk
    return bytes(buf)


def _read_frame(sock: socket.socket) -> Image.Image:
    header = _recv_exact(sock, 12)
    if header[:4] != MAGIC:
        raise ValueError(f"bad magic {header[:4]!r}")
    width, height = struct.unpack("<II", header[4:12])
    packed = _recv_exact(sock, height * (width // 8))
    return Image.frombytes("1", (width, height), packed)


def _reader(
    host: str,
    port: int,
    wait: bool,
    out: "queue.Queue[tuple[str, object]]",
    stop: threading.Event,
) -> None:
    """Background frame reader: connects (retrying if ``wait``), pushes decoded
    frames onto ``out``, and reconnects when the stream drops. Runs off the Tk
    thread so key events stay responsive even between the panel's ~2 FPS frames.
    """
    while not stop.is_set():
        sock: socket.socket | None = None
        while sock is None and not stop.is_set():
            try:
                sock = socket.create_connection((host, port), timeout=2)
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                sock.settimeout(None)
            except OSError as e:
                if not wait:
                    out.put(("fatal", f"could not connect to {host}:{port}: {e}"))
                    return
                time.sleep(0.5)
        if sock is None:
            return
        out.put(("status", f"connected to frame server {host}:{port}; waiting for frames…"))
        try:
            while not stop.is_set():
                out.put(("frame", _read_frame(sock)))
        except (ConnectionError, ValueError, OSError) as e:
            out.put(("status", f"stream ended: {e}"))
        finally:
            try:
                sock.close()
            except OSError:
                pass
        if not wait:
            out.put(("fatal", "stream ended"))
            return
        # reconnect on the next loop iteration


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5333)
    ap.add_argument("--scale", type=int, default=1)
    ap.add_argument("--wait", action="store_true",
                    help="retry until the launcher is up, and reconnect if the stream drops")
    ap.add_argument("--input-port", type=int, default=0,
                    help="forward key presses to the launcher TcpSource on this port (e.g. 5334)")
    args = ap.parse_args()

    root = tk.Tk()
    root.title("einky preview")
    label = tk.Label(root)
    label.pack()
    state: dict[str, object] = {"photo": None, "input_sock": None}

    # --- input forwarding (optional) ---------------------------------------
    def connect_input() -> None:
        if not args.input_port:
            return
        try:
            s = socket.create_connection((args.host, args.input_port), timeout=2)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            state["input_sock"] = s
            print(f"input -> {args.host}:{args.input_port} (arrows/wasd, j=a k=b Enter=start, h=hold-start)")
        except OSError as e:
            state["input_sock"] = None
            print(f"input server {args.host}:{args.input_port} not reachable ({e}); will retry on next keypress")

    def on_key(event: "tk.Event") -> None:
        name = _KEYSYMS.get(event.keysym)
        if not name:
            return
        s = state.get("input_sock")
        if s is None:
            connect_input()
            s = state.get("input_sock")
        if s is None:
            return
        try:
            s.sendall((name + "\n").encode("ascii"))  # type: ignore[union-attr]
        except OSError:
            try:
                s.close()  # type: ignore[union-attr]
            except OSError:
                pass
            state["input_sock"] = None

    if args.input_port:
        root.bind("<KeyPress>", on_key)
        connect_input()

    # --- frame reader thread + non-blocking Tk drain -----------------------
    frame_q: "queue.Queue[tuple[str, object]]" = queue.Queue(maxsize=8)
    stop = threading.Event()
    reader = threading.Thread(
        target=_reader, args=(args.host, args.port, args.wait, frame_q, stop), daemon=True
    )
    reader.start()

    def render(frame: Image.Image) -> None:
        if args.scale != 1:
            frame = frame.resize(
                (frame.width * args.scale, frame.height * args.scale), Image.Resampling.NEAREST
            )
        photo = ImageTk.PhotoImage(frame.convert("L"))
        label.configure(image=photo)
        state["photo"] = photo  # keep a reference so Tk doesn't GC it

    def drain() -> None:
        try:
            while True:
                kind, payload = frame_q.get_nowait()
                if kind == "frame":
                    render(payload)  # type: ignore[arg-type]
                elif kind == "status":
                    print(payload)
                elif kind == "fatal":
                    print(payload)
                    root.destroy()
                    return
        except queue.Empty:
            pass
        root.after(16, drain)

    root.after(16, drain)
    try:
        root.mainloop()
    finally:
        stop.set()
        s = state.get("input_sock")
        if s is not None:
            try:
                s.close()  # type: ignore[union-attr]
            except OSError:
                pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
