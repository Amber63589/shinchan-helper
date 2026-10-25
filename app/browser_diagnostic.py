"""Read-only native browser inventory; never activates windows or sends input."""
import ctypes
from ctypes import wintypes
import json
from pathlib import Path

from browser_registry import SUPPORTED_BROWSERS


def inspect_browsers():
    user = ctypes.WinDLL("user32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    user.GetForegroundWindow.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user.GetDpiForWindow.argtypes = [wintypes.HWND]
    user.GetDpiForWindow.restype = wintypes.UINT
    user.IsWindowVisible.argtypes = [wintypes.HWND]
    user.IsIconic.argtypes = [wintypes.HWND]
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    foreground = int(user.GetForegroundWindow() or 0)
    rows = []
    callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    @callback_type
    def collect(hwnd, _):
        pid = wintypes.DWORD()
        user.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        handle = kernel.OpenProcess(0x1000, False, pid.value)
        if not handle:
            return True
        try:
            path = ctypes.create_unicode_buffer(32768)
            length = wintypes.DWORD(len(path))
            if not kernel.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(length)):
                return True
        finally:
            kernel.CloseHandle(handle)
        executable = Path(path.value).name.lower()
        if executable not in SUPPORTED_BROWSERS:
            return True
        title = ctypes.create_unicode_buffer(1024)
        name = ctypes.create_unicode_buffer(256)
        rect = wintypes.RECT()
        user.GetWindowTextW(hwnd, title, len(title))
        user.GetClassNameW(hwnd, name, len(name))
        user.GetWindowRect(hwnd, ctypes.byref(rect))
        rows.append(dict(hwnd=int(hwnd), title=title.value, window_class=name.value,
                         pid=pid.value, executable=path.value, dpi=user.GetDpiForWindow(hwnd),
                         rect=[rect.left, rect.top, rect.right, rect.bottom],
                         foreground=int(hwnd) == foreground,
                         visible=bool(user.IsWindowVisible(hwnd)), minimized=bool(user.IsIconic(hwnd))))
        return True

    user.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    if not user.EnumWindows(collect, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return dict(windows=rows, input_sent=False)


if __name__ == "__main__":
    print(json.dumps(inspect_browsers(), ensure_ascii=True, indent=2))
