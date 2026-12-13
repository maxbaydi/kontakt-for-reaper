"""Starts the window: pywebview on WebView2 (built into Windows 10 and 11), page in gui/web."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import webview

from .api import Api

WEB = Path(__file__).with_name("web")


def _folder_dialog(window: Any) -> Any:
    def choose(kind: str, title: str) -> str | None:
        result = window.create_file_dialog(webview.FileDialog.FOLDER)
        return str(result[0]) if result else None

    return choose


def run() -> int:
    holder: dict[str, Any] = {}
    api = Api(choose=lambda kind, title: _folder_dialog(holder["window"])(kind, title))
    title = api.state()["texts"]["app_title"]
    window = webview.create_window(
        title, url=str(WEB / "index.html"), js_api=api, width=480, height=760, min_size=(420, 640),
        background_color="#1C1C1E" if _dark_mode() else "#F5F5F2",
    )  # fmt: skip
    if window is None:
        return 1
    holder["window"] = window
    api._window = window
    window.events.closing += api.closing  # returning False keeps the window open and asks the page first
    webview.start(gui="edgechromium")
    return 0


def _dark_mode() -> bool:
    try:
        import winreg

        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        return bool(winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0)
    except OSError:
        return False
