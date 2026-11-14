"""Runtime hygiene: Windows scheduling opt-out and model unload collection."""

from __future__ import annotations

import sys

import pytest

from backend.utils import windows_scheduling


@pytest.fixture(autouse=True)
def _reset_applied(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(windows_scheduling, "_applied", None)


def test_scheduling_is_a_no_op_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    status = windows_scheduling.configure_windows_scheduling()
    assert status["reason"] == "not Windows"
    assert status["timer_resolution_ms"] is None


def test_scheduling_can_be_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("VOICEBOX_WINDOWS_SCHEDULING", "0")
    status = windows_scheduling.configure_windows_scheduling()
    assert "disabled" in status["reason"]
    assert status["power_throttling_disabled"] is False


@pytest.mark.skipif(sys.platform != "win32", reason="Windows API")
def test_scheduling_applies_on_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VOICEBOX_WINDOWS_SCHEDULING", raising=False)
    status = windows_scheduling.configure_windows_scheduling()
    assert status["timer_resolution_ms"] == 1
    assert status["power_throttling_disabled"] is True
    assert windows_scheduling.configure_windows_scheduling() is status, "applied once"


def test_unload_cache_release_collects_reference_cycles(monkeypatch: pytest.MonkeyPatch) -> None:
    import gc

    from backend.backends import base

    calls: list[str] = []
    monkeypatch.setattr(gc, "collect", lambda *a: calls.append("gc") or 0)
    base.empty_device_cache("cpu")
    assert calls == ["gc"], "cycles (patched methods, graphs) must be collected before releasing device memory"
