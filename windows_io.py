"""Windows desktop I/O for a single, foreground Aimlabs window."""

import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path

import win32api
import win32gui
import win32process
import pywintypes


def game_path():
    configured = os.environ.get("AIMLABS_EXE")
    if configured:
        return Path(configured).expanduser().resolve()
    program_files = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"))
    default = program_files / "Steam/steamapps/common/Aim Lab/AimLab_tb.exe"
    previous_default = Path(r"D:\Steam\steamapps\common\Aim Lab\AimLab_tb.exe")
    if not default.is_file() and previous_default.is_file():
        return previous_default.resolve()
    return default.resolve()


GAME = game_path()
F6, F8, F10 = 0x75, 0x77, 0x79
user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
query_name = kernel.QueryFullProcessImageNameW
query_name.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]
query_name.restype = wt.BOOL


class Mouse(ct.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("data", wt.DWORD),
                ("flags", wt.DWORD), ("time", wt.DWORD), ("extra", ct.c_size_t)]


class Input(ct.Structure):
    # MOUSEINPUT is the largest member of the Win32 INPUT union.
    _fields_ = [("type", wt.DWORD), ("mouse", Mouse)]


send_input = user.SendInput
send_input.argtypes = [wt.UINT, ct.POINTER(Input), ct.c_int]
send_input.restype = wt.UINT


def physical_coordinates():
    # Request physical client coordinates even on mixed-DPI desktops.
    user.SetThreadDpiAwarenessContext.argtypes = [ct.c_void_p]
    user.SetThreadDpiAwarenessContext.restype = ct.c_void_p
    if not user.SetThreadDpiAwarenessContext(-4):
        raise ct.WinError(ct.get_last_error())


def down(key):
    return bool(win32api.GetAsyncKeyState(key) & 0x8000)


def interrupted():
    return down(F10) or down(0x1B) or down(0x12) or down(0x01)


def mode():
    if interrupted():
        return 0
    if down(F6):
        return F6
    return F8 if down(F8) else 0


def executable(pid):
    handle = win32api.OpenProcess(0x1000, False, pid)  # limited query only
    try:
        size = wt.DWORD(32768)
        buf = ct.create_unicode_buffer(size.value)
        if not query_name(int(handle), 0, buf, ct.byref(size)):
            raise ct.WinError(ct.get_last_error())
        return Path(buf.value)
    finally:
        handle.Close()


def foreground():
    try:
        hwnd = win32gui.GetForegroundWindow()
        if not hwnd or win32gui.IsIconic(hwnd) or win32gui.GetCursorInfo()[0] & 1:
            return None
        _, pid = win32process.GetWindowThreadProcessId(hwnd)
        _, _, w, h = win32gui.GetClientRect(hwnd)
        x, y = win32gui.ClientToScreen(hwnd, (0, 0))
        if w >= 640 and h >= 400:
            return hwnd, pid, x, y, w, h
    except pywintypes.error:
        pass
    return None


def acquire():
    window = foreground()
    try:
        if window and executable(window[1]) == GAME:
            return window
    except (OSError, pywintypes.error):
        pass
    return None


def dispatch(action, window, key, *, until=None):
    if action.kind == "move":
        events = (Input * 1)(Input(0, Mouse(action.dx, action.dy, 0, 1)))
    elif action.kind == "fire" and key == F8:
        events = (Input * 2)(Input(0, Mouse(flags=2)), Input(0, Mouse(flags=4)))
    else:
        return False
    if not window or foreground() != window:
        return False
    if until is None:
        if mode() != key:
            return False
    else:
        import time
        if interrupted() or time.perf_counter() >= until:
            return False
    sent = send_input(len(events), events, ct.sizeof(Input))
    if sent != len(events):
        if sent == 1 and len(events) == 2:
            send_input(1, ct.byref(events[1]), ct.sizeof(Input))
        raise RuntimeError("Windows 未接受完整的鼠标输入，已停止。")
    return True
