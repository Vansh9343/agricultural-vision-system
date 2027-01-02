"""Keep a Windows laptop awake and at full speed while the map runs.

On battery Windows goes to sleep after a few minutes without a key press, and slows down
programs whose window isn't in front, which the map's window never is.
"""

import ctypes
import sys

STAY_ON = 0x80000000 | 0x1 | 0x2  # From now on: no sleep, and keep the screen on
ABOVE_NORMAL = 0x8000
POWER_THROTTLING = 4
# Windows may neither slow this program down nor make its timers less exact.
THROTTLES = 0x1 | 0x4


class Throttling(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulong) for name in ("version", "control", "state")]


def keep_awake():
    """Must be called from the main thread: Windows forgets it when that thread ends.
    Returns whether (sleep is off, the speed limit is off, the priority is raised)."""
    if sys.platform != "win32":
        return False, False, False
    kernel = ctypes.WinDLL("kernel32")
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    me = ctypes.c_void_p(kernel.GetCurrentProcess())
    awake = kernel.SetThreadExecutionState(ctypes.c_uint(STAY_ON))
    no_limit = Throttling(1, THROTTLES, 0)
    fast = kernel.SetProcessInformation(me, POWER_THROTTLING, ctypes.byref(no_limit),
                                        ctypes.sizeof(no_limit))
    first = kernel.SetPriorityClass(me, ABOVE_NORMAL)
    return bool(awake), bool(fast), bool(first)
