#!/usr/bin/env python3
"""Poll an Xvfb display, dither to 1-bit, push to ESP-32 when it changes.

Usage:
    DISPLAY=:99 ESP_URL=http://192.168.1.50/frame ./einky_bridge.py
"""

import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
from urllib.parse import urlparse

import mss
import requests
from PIL import Image

ESP_URL = os.environ.get("ESP_URL", "http://192.168.1.50/frame")
POLL_S = float(os.environ.get("POLL_S", "0.5"))
INPUT_POLL_S = float(os.environ.get("INPUT_POLL_S", "0.05"))
PANEL_W, PANEL_H = 800, 480
FRAME_BYTES = PANEL_W * PANEL_H // 8  # 48000

_parsed = urlparse(ESP_URL)
INPUT_URL = f"{_parsed.scheme}://{_parsed.netloc}/input"
DISPLAY = os.environ.get("DISPLAY", ":0")

KEY_MAP = {
    "left": "Left",
    "right": "Right",
    "up": "Up",
    "down": "Down",
    "enter": "Return",
}


def grab_display() -> Image.Image:
    with mss.MSS() as sct:
        shot = sct.grab(sct.monitors[1])
    return Image.frombytes("RGB", shot.size, shot.rgb)


def fit_to_panel(img: Image.Image) -> Image.Image:
    if img.size == (PANEL_W, PANEL_H):
        return img
    src_w, src_h = img.size
    scale = min(PANEL_W / src_w, PANEL_H / src_h)
    new_w, new_h = int(src_w * scale), int(src_h * scale)
    resized = img.resize((new_w, new_h), Image.LANCZOS)
    canvas = Image.new("RGB", (PANEL_W, PANEL_H), (255, 255, 255))
    canvas.paste(resized, ((PANEL_W - new_w) // 2, (PANEL_H - new_h) // 2))
    return canvas


def to_epd_bytes(img: Image.Image) -> bytes:
    """1 bit = black, 0 bit = white. MSB-first, row-major. 48000 bytes."""
    bw = img.convert("L").convert("1", dither=Image.FLOYDSTEINBERG)
    # PIL packs as 1=white, 0=black — invert so 1=black to match GxEPD2 drawBitmap.
    return bytes(b ^ 0xFF for b in bw.tobytes())


def push(packed: bytes) -> None:
    r = requests.post(
        ESP_URL,
        data=packed,
        headers={"Content-Type": "application/octet-stream"},
        timeout=30,
    )
    r.raise_for_status()


def inject_key(name: str) -> None:
    key = KEY_MAP.get(name)
    if key is None:
        print(f"unknown button: {name}", file=sys.stderr)
        return
    subprocess.run(
        ["xdotool", "key", key],
        env={**os.environ, "DISPLAY": DISPLAY},
        check=False,
    )


def input_pump() -> None:
    quiet_until_recovery = False
    while True:
        try:
            r = requests.get(INPUT_URL, timeout=5)
            r.raise_for_status()
        except Exception as e:
            if not quiet_until_recovery:
                print(f"input poll failed: {e}", file=sys.stderr)
                quiet_until_recovery = True
            time.sleep(1)
            continue
        if quiet_until_recovery:
            print("input poll: recovered", file=sys.stderr)
            quiet_until_recovery = False
        for line in r.text.splitlines():
            line = line.strip()
            if line:
                print(f"key: {line}")
                inject_key(line)
        time.sleep(INPUT_POLL_S)


def main() -> int:
    if shutil.which("xdotool"):
        threading.Thread(target=input_pump, daemon=True).start()
    else:
        print("xdotool not found; input forwarding disabled", file=sys.stderr)

    last_hash = None
    while True:
        try:
            img = grab_display()
        except Exception as e:
            print(f"grab failed: {e}", file=sys.stderr)
            time.sleep(POLL_S)
            continue

        packed = to_epd_bytes(fit_to_panel(img))
        if len(packed) != FRAME_BYTES:
            print(f"wrong frame size {len(packed)} != {FRAME_BYTES}", file=sys.stderr)
            time.sleep(POLL_S)
            continue

        digest = hashlib.blake2b(packed, digest_size=16).digest()
        if digest != last_hash:
            try:
                push(packed)
                last_hash = digest
                print(f"pushed {FRAME_BYTES}B")
            except Exception as e:
                print(f"push failed: {e}", file=sys.stderr)

        time.sleep(POLL_S)


if __name__ == "__main__":
    sys.exit(main() or 0)
