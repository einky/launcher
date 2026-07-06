"""Wi-Fi backends.

Three implementations behind one protocol:

* ``WpaCliBackend`` — the real device path: drives ``wpa_cli`` (scan / add / enable
  / save) and ``udhcpc`` for the lease.
* ``NullBackend`` — auto-selected when there is no ``wlan0`` (e.g. QEMU): the UI
  shows "Wi-Fi unavailable".
* ``MockBackend`` — env-forced (``EINKY_WIFI_BACKEND=mock``): canned scan results
  so the whole Wi-Fi flow is exercisable off-hardware.

``connect`` is synchronous (scan/associate/DHCP). Callers render a "Connecting…"
state around it; on this appliance a brief block on a settings action is fine.
"""

from __future__ import annotations

import logging
import os
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Network:
    ssid: str
    signal: int  # 0..100 (percent); best-effort from the backend
    secured: bool


@dataclass(frozen=True)
class WifiStatus:
    connected: bool
    ssid: str | None = None
    ip: str | None = None


class WifiBackend(Protocol):
    def available(self) -> bool: ...
    def scan(self) -> list[Network]: ...
    def connect(self, ssid: str, psk: str | None) -> bool: ...
    def status(self) -> WifiStatus: ...


class NullBackend:
    """No Wi-Fi hardware present."""

    def available(self) -> bool:
        return False

    def scan(self) -> list[Network]:
        return []

    def connect(self, ssid: str, psk: str | None) -> bool:
        return False

    def status(self) -> WifiStatus:
        return WifiStatus(connected=False)


class MockBackend:
    """Fake networks for exercising the UI in the emulator / tests."""

    def __init__(self) -> None:
        self._networks = [
            Network("einky-lab", 88, secured=True),
            Network("cafe-guest", 60, secured=False),
            Network("neighbour-5G", 34, secured=True),
        ]
        self._connected: str | None = None

    def available(self) -> bool:
        return True

    def scan(self) -> list[Network]:
        return list(self._networks)

    def connect(self, ssid: str, psk: str | None) -> bool:
        known = next((n for n in self._networks if n.ssid == ssid), None)
        if known is None:
            return False
        if known.secured and not psk:
            return False
        self._connected = ssid
        return True

    def status(self) -> WifiStatus:
        if self._connected is None:
            return WifiStatus(connected=False)
        return WifiStatus(connected=True, ssid=self._connected, ip="10.0.0.42")


class WpaCliBackend:
    """Drive wpa_cli + udhcpc on the device."""

    def __init__(self, interface: str = "wlan0", scan_wait: float = 2.5) -> None:
        self._iface = interface
        self._scan_wait = scan_wait

    def available(self) -> bool:
        return Path(f"/sys/class/net/{self._iface}").exists()

    def _wpa(self, *args: str) -> str:
        result = subprocess.run(
            ["wpa_cli", "-i", self._iface, *args],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout

    def scan(self) -> list[Network]:
        self._wpa("scan")
        time.sleep(self._scan_wait)
        out = self._wpa("scan_results")
        networks: dict[str, Network] = {}
        for line in out.splitlines()[1:]:  # skip the header row
            cols = line.split("\t")
            if len(cols) < 5:
                continue
            _bssid, _freq, signal, flags, ssid = cols[0], cols[1], cols[2], cols[3], cols[4]
            if not ssid:
                continue
            secured = "WPA" in flags or "WEP" in flags
            # Keep the strongest sighting of each SSID.
            existing = networks.get(ssid)
            pct = _dbm_to_percent(signal)
            if existing is None or pct > existing.signal:
                networks[ssid] = Network(ssid, pct, secured)
        return sorted(networks.values(), key=lambda n: n.signal, reverse=True)

    def connect(self, ssid: str, psk: str | None) -> bool:
        net_id = self._wpa("add_network").strip().splitlines()[-1].strip()
        if not net_id.isdigit():
            log.warning("wpa_cli add_network failed: %r", net_id)
            return False
        self._wpa("set_network", net_id, "ssid", f'"{ssid}"')
        if psk:
            self._wpa("set_network", net_id, "psk", f'"{psk}"')
        else:
            self._wpa("set_network", net_id, "key_mgmt", "NONE")
        self._wpa("enable_network", net_id)
        self._wpa("save_config")
        # Wait for association, then request a lease.
        for _ in range(20):
            if self.status().connected:
                break
            time.sleep(0.5)
        subprocess.run(["udhcpc", "-i", self._iface, "-n", "-q"], check=False)
        return self.status().connected

    def status(self) -> WifiStatus:
        fields = dict(
            line.split("=", 1) for line in self._wpa("status").splitlines() if "=" in line
        )
        connected = fields.get("wpa_state") == "COMPLETED"
        return WifiStatus(
            connected=connected,
            ssid=fields.get("ssid"),
            ip=fields.get("ip_address"),
        )


def _dbm_to_percent(signal: str) -> int:
    try:
        dbm = int(signal)
    except ValueError:
        return 0
    # Map -90 dBm..-30 dBm onto 0..100.
    return max(0, min(100, round((dbm + 90) * 100 / 60)))


def make_wifi_backend() -> WifiBackend:
    choice = os.environ.get("EINKY_WIFI_BACKEND", "auto")
    if choice == "mock":
        return MockBackend()
    if choice == "null":
        return NullBackend()
    if choice == "wpacli":
        return WpaCliBackend()
    # auto: real backend if the interface exists, else null.
    backend = WpaCliBackend()
    return backend if backend.available() else NullBackend()
