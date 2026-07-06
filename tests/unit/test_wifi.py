from __future__ import annotations

import pytest

from launcher.settings.wifi import (
    MockBackend,
    NullBackend,
    WpaCliBackend,
    _dbm_to_percent,
    make_wifi_backend,
)


def test_mock_open_network_connects_without_psk() -> None:
    backend = MockBackend()
    assert backend.available()
    assert any(n.ssid == "cafe-guest" and not n.secured for n in backend.scan())
    assert backend.connect("cafe-guest", None) is True
    assert backend.status().connected


def test_mock_secured_requires_psk() -> None:
    backend = MockBackend()
    assert backend.connect("einky-lab", None) is False
    assert backend.connect("einky-lab", "hunter2") is True
    assert backend.status().ssid == "einky-lab"


def test_mock_unknown_ssid_fails() -> None:
    assert MockBackend().connect("nope", "x") is False


def test_null_backend_is_unavailable() -> None:
    backend = NullBackend()
    assert not backend.available()
    assert backend.scan() == []
    assert backend.connect("x", "y") is False
    assert not backend.status().connected


def test_dbm_to_percent_bounds() -> None:
    assert _dbm_to_percent("-30") == 100
    assert _dbm_to_percent("-90") == 0
    assert _dbm_to_percent("-60") == 50
    assert _dbm_to_percent("garbage") == 0


def test_factory_honours_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EINKY_WIFI_BACKEND", "mock")
    assert isinstance(make_wifi_backend(), MockBackend)
    monkeypatch.setenv("EINKY_WIFI_BACKEND", "null")
    assert isinstance(make_wifi_backend(), NullBackend)
    monkeypatch.setenv("EINKY_WIFI_BACKEND", "wpacli")
    assert isinstance(make_wifi_backend(), WpaCliBackend)
