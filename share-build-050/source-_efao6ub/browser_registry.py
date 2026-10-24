"""Supported native browsers and their allowed top-level window classes."""

SUPPORTED_BROWSERS = {
    "chrome.exe": {"display_name": "Chrome", "classes": ("Chrome_WidgetWin_1",)},
    "brave.exe": {"display_name": "Brave", "classes": ("Chrome_WidgetWin_1",)},
    "firefox.exe": {"display_name": "Firefox", "classes": ("MozillaWindowClass",)},
    "msedge.exe": {"display_name": "Edge", "classes": ("Chrome_WidgetWin_1",)},
}


def matches_browser(executable, window_class):
    entry = SUPPORTED_BROWSERS.get(executable.lower())
    return entry is not None and window_class in entry["classes"]
