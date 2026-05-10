#!/usr/bin/env bash
# Start Xvfb on :0 and exec the Ren'Py launcher under it. Designed to run
# as the foreground process of inky-launcher.service.
#
# The runtime's frame_processor captures from this same DISPLAY; the input
# handler injects keysyms into it. Both depend on inky-launcher.service so
# Xvfb is always up before they start.
set -euo pipefail

DISPLAY_NUM=":0"
SCREEN_GEOMETRY="800x480x24"
LAUNCHER_DIR="/opt/einky/launcher"
RENPY="/opt/renpy-sdk/renpy.sh"

Xvfb "${DISPLAY_NUM}" -screen 0 "${SCREEN_GEOMETRY}" -ac -nolisten tcp &
XVFB_PID=$!
trap 'kill "${XVFB_PID}" 2>/dev/null || true' EXIT

for _ in 1 2 3 4 5 6 7 8 9 10; do
    if xdpyinfo -display "${DISPLAY_NUM}" >/dev/null 2>&1; then
        break
    fi
    sleep 0.2
done

export DISPLAY="${DISPLAY_NUM}"
exec "${RENPY}" "${LAUNCHER_DIR}"
