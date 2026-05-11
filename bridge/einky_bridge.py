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
import numpy as np
import requests
from PIL import Image

ESP_URL = os.environ.get("ESP_URL", "http://192.168.1.50/frame")
POLL_S = float(os.environ.get("POLL_S", "0.5"))
INPUT_POLL_S = float(os.environ.get("INPUT_POLL_S", "0.05"))
PARTIAL_AREA_THRESHOLD = float(os.environ.get("PARTIAL_AREA_THRESHOLD", "0.40"))
FULL_REFRESH_EVERY = int(os.environ.get("FULL_REFRESH_EVERY", "15"))
PANEL_W, PANEL_H = 800, 480
BYTES_PER_ROW = PANEL_W // 8  # 100
FRAME_BYTES = PANEL_W * PANEL_H // 8  # 48000

_parsed = urlparse(ESP_URL)
INPUT_URL = f"{_parsed.scheme}://{_parsed.netloc}/input"
PARTIAL_URL = f"{_parsed.scheme}://{_parsed.netloc}/partial"
DISPLAY = os.environ.get("DISPLAY", ":0")

KEY_MAP = {
    "left": "Left",
    "right": "Right",
    "up": "Up",
    "down": "Down",
    "enter": "Return",
    "esc": "Escape",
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


def push_partial(x: int, y: int, w: int, h: int, patch: bytes) -> None:
    r = requests.post(
        PARTIAL_URL,
        data=patch,
        headers={
            "Content-Type": "application/octet-stream",
            "X-Region": f"{x},{y},{w},{h}",
        },
        timeout=30,
    )
    r.raise_for_status()


def diff_bbox(prev: bytes, new: bytes):
    """Bounding box of changed bytes, snapped to 8-pixel x grid. None if no change."""
    a = np.frombuffer(prev, dtype=np.uint8)
    b = np.frombuffer(new, dtype=np.uint8)
    diff = (a ^ b).reshape(PANEL_H, BYTES_PER_ROW)
    rows = np.flatnonzero(diff.any(axis=1))
    if rows.size == 0:
        return None
    cols = np.flatnonzero(diff.any(axis=0))
    y, y_end = int(rows[0]), int(rows[-1]) + 1
    bx, bx_end = int(cols[0]), int(cols[-1]) + 1
    return bx * 8, y, (bx_end - bx) * 8, (y_end - y)


def extract_region(packed: bytes, x: int, y: int, w: int, h: int) -> bytes:
    arr = np.frombuffer(packed, dtype=np.uint8).reshape(PANEL_H, BYTES_PER_ROW)
    bx, bw = x // 8, w // 8
    return arr[y:y + h, bx:bx + bw].tobytes()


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
    prev_packed = None
    partials_since_full = 0
    panel_pixels = PANEL_W * PANEL_H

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
        if digest == last_hash:
            time.sleep(POLL_S)
            continue

        bbox = diff_bbox(prev_packed, packed) if prev_packed is not None else None
        force_full = (
            prev_packed is None
            or partials_since_full >= FULL_REFRESH_EVERY
            or bbox is None
            or (bbox[2] * bbox[3]) / panel_pixels > PARTIAL_AREA_THRESHOLD
        )

        try:
            if force_full:
                push(packed)
                partials_since_full = 0
                print(f"pushed full {FRAME_BYTES}B")
            else:
                x, y, w, h = bbox
                patch = extract_region(packed, x, y, w, h)
                push_partial(x, y, w, h, patch)
                partials_since_full += 1
                print(
                    f"pushed partial ({x},{y},{w}x{h}) {len(patch)}B "
                    f"[{partials_since_full}/{FULL_REFRESH_EVERY}]"
                )
            prev_packed = packed
            last_hash = digest
        except Exception as e:
            print(f"push failed: {e}", file=sys.stderr)

        time.sleep(POLL_S)


if __name__ == "__main__":
    sys.exit(main() or 0)
