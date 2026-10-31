"""Ask Windows to run this process at full speed.

Windows 11 can put a process that it thinks is working in the background into "efficiency mode" (EcoQoS, power throttling): it then runs
slowly, on the processor's efficiency cores. The web app's server runs in a terminal behind the browser, so Windows can treat it that way.
Measured on the team's laptop (31 October 2026): reading one scanned quotation took 15 to 25 seconds with throttling and about 2 seconds
without it. keep_full_speed() opts the current process out. It changes nothing for other programs, and does nothing on other systems.
"""
import ctypes
import sys

_PROCESS_POWER_THROTTLING = 4  # PROCESS_INFORMATION_CLASS.ProcessPowerThrottling
_EXECUTION_SPEED = 0x1  # PROCESS_POWER_THROTTLING_EXECUTION_SPEED


def keep_full_speed() -> bool:
    """Switch power throttling off for this process. True if Windows accepted it; False elsewhere or on any failure (it never raises)."""
    if sys.platform != "win32":
        return False
    try:
        from ctypes import wintypes

        class _State(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]

        state = _State(1, _EXECUTION_SPEED, 0)  # version 1; we decide the execution speed; 0 = not throttled
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.SetProcessInformation.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel32.SetProcessInformation.restype = wintypes.BOOL
        return bool(kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), _PROCESS_POWER_THROTTLING, ctypes.byref(state), ctypes.sizeof(state)))
    except Exception:
        return False
