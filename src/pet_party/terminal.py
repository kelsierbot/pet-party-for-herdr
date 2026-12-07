"""Interactive terminal input on Unix and Windows."""

from contextlib import contextmanager
import os
import sys
import time

WINDOWS_KEYS = {
    "H": "\x1b[A", "P": "\x1b[B", "K": "\x1b[D", "M": "\x1b[C",
    "I": "\x1b[5~", "Q": "\x1b[6~",
}


@contextmanager
def terminal_mode():
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.GetStdHandle.argtypes = [wintypes.DWORD]
        kernel.GetStdHandle.restype = wintypes.HANDLE
        kernel.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        handle = kernel.GetStdHandle(-11)
        mode = wintypes.DWORD()
        known = kernel.GetConsoleMode(handle, ctypes.byref(mode))
        if known:
            kernel.SetConsoleMode(handle, mode.value | 0x0004)
        try:
            yield
        finally:
            if known:
                kernel.SetConsoleMode(handle, mode)
    else:
        import termios
        import tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        tty.setcbreak(fd)
        try:
            yield
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)


def read_keys(timeout):
    if os.name == "nt":
        import msvcrt
        end = time.monotonic() + timeout
        while not msvcrt.kbhit():
            if time.monotonic() >= end:
                return ""
            time.sleep(0.02)
        key = msvcrt.getwch()
        if key in ("\x00", "\xe0"):
            return WINDOWS_KEYS.get(msvcrt.getwch(), "")
        return key
    import select
    fd = sys.stdin.fileno()
    ready, _, _ = select.select([fd], [], [], timeout)
    return os.read(fd, 4096).decode(errors="ignore") if ready else ""
