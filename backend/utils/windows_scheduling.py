"""Keep the inference server out of Windows background throttling.

Qwen decoding is kernel-launch bound: every acoustic frame runs the Talker plus
15 sequential CodePredictor steps with host synchronisations. Windows 11 power
throttling (EcoQoS) and the default 15.6 ms timer resolution apply to
background processes such as a detached server, and both stretch every host
wait. This opts the process out of execution-speed and timer throttling and
requests 1 ms timer resolution.

Runtime/environment work; no effect off Windows. ``VOICEBOX_WINDOWS_SCHEDULING=0``
disables it. Measured effect: LEARNINGS L-2026-11-17.
"""

from __future__ import annotations

import logging
import os
import sys

logger = logging.getLogger(__name__)

_PROCESS_POWER_THROTTLING = 4  # ProcessPowerThrottling information class
_EXECUTION_SPEED = 0x1
_IGNORE_TIMER_RESOLUTION = 0x4
_applied: dict | None = None


def configure_windows_scheduling() -> dict:
    """Apply once; returns what was applied (for runtime telemetry)."""
    global _applied
    if _applied is not None:
        return _applied
    status = {"platform": sys.platform, "power_throttling_disabled": False, "timer_resolution_ms": None, "reason": None}
    if sys.platform != "win32":
        status["reason"] = "not Windows"
    elif os.environ.get("VOICEBOX_WINDOWS_SCHEDULING", "1").strip().lower() in {"0", "false", "off", "no"}:
        status["reason"] = "disabled by VOICEBOX_WINDOWS_SCHEDULING=0"
    else:
        import ctypes
        from ctypes import wintypes

        class _PowerThrottlingState(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

        try:
            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            # GetCurrentProcess returns the pseudo-handle -1; without restype
            # ctypes truncates it to a C int and the call fails (error 6).
            kernel32.GetCurrentProcess.restype = wintypes.HANDLE
            kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            kernel32.SetProcessInformation.restype = wintypes.BOOL
            state = _PowerThrottlingState(1, _EXECUTION_SPEED | _IGNORE_TIMER_RESOLUTION, 0)
            ok = kernel32.SetProcessInformation(
                kernel32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)
            )
            status["power_throttling_disabled"] = bool(ok)
            if not ok:
                status["reason"] = f"SetProcessInformation failed ({ctypes.get_last_error()})"
        except Exception as error:  # older Windows builds lack the information class
            status["reason"] = f"power throttling opt-out unavailable: {error}"
        try:
            if ctypes.WinDLL("winmm").timeBeginPeriod(1) == 0:
                status["timer_resolution_ms"] = 1
        except Exception as error:
            status["reason"] = f"timer resolution unavailable: {error}"
    _applied = status
    logger.info("Windows inference scheduling: %s", status)
    return status
