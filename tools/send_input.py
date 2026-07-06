#!/usr/bin/env python3
"""Send button names to the launcher's input server (dev workstation / QEMU).

Connects as a TCP client to the launcher ``TcpSource`` and sends ascii button
names (one per line). Two modes:

    # interactive: arrow keys / wasd move, j=a, k=b, enter=start, h=hold start, q=quit
    python3 tools/send_input.py --host 127.0.0.1 --port 5334

    # one-shot: send a fixed sequence and exit
    python3 tools/send_input.py --port 5334 down down a
"""

from __future__ import annotations

import argparse
import socket
import sys
import termios
import tty

# Single-key bindings for interactive mode.
_KEYS = {
    "w": "up",
    "s": "down",
    "a": "left",
    "d": "right",
    "j": "a",
    "k": "b",
    "\r": "start",
    "\n": "start",
    "h": "hold:start",
}
# Arrow-key escape tails (ESC [ A/B/C/D).
_ARROWS = {"A": "up", "B": "down", "C": "right", "D": "left"}


def _send(sock: socket.socket, name: str) -> None:
    sock.sendall((name + "\n").encode("ascii"))
    print(f"-> {name}")


def _interactive(sock: socket.socket) -> None:
    print("interactive: wasd/arrows move, j=a, k=b, enter=start, h=hold start, q=quit")
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        while True:
            ch = sys.stdin.read(1)
            if ch == "q" or ch == "\x03":
                break
            if ch == "\x1b":  # escape sequence: read "[X"
                seq = sys.stdin.read(2)
                name = _ARROWS.get(seq[-1:], "")
                if name:
                    _send(sock, name)
                continue
            name = _KEYS.get(ch)
            if name:
                _send(sock, name)
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5334)
    ap.add_argument("names", nargs="*", help="button names to send, then exit")
    args = ap.parse_args()

    sock = socket.create_connection((args.host, args.port))
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    try:
        if args.names:
            for name in args.names:
                _send(sock, name)
        else:
            _interactive(sock)
    finally:
        sock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
