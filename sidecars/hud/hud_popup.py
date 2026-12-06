from __future__ import annotations

import argparse
import ctypes
import ctypes.wintypes
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

# Ensure plugin root is importable when executed directly.
_PLUGIN_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

from core.paths import get_runtime_state_path, get_settings_path
from core.settings import load_settings, save_settings

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
WM_HOTKEY = 0x0312
PM_REMOVE = 0x0001

COMPACT_SIZE = (380, 56)
ESSENTIAL_SIZE = (460, 600)
FULL_SIZE = (960, 720)

# Backwards-compatible aliases
PILL_SIZE = COMPACT_SIZE
EXPANDED_SIZE = ESSENTIAL_SIZE


def normalize_popup_mode(mode: str | None) -> str:
    raw = str(mode or "compact").strip().lower()
    if raw in ("full", "completo", "complete"):
        return "full"
    if raw in ("essential", "essencial", "expanded", "medium", "standard"):
        return "essential"
    return "compact"


def size_for_mode(mode: str | None) -> tuple[int, int]:
    norm = normalize_popup_mode(mode)
    if norm == "full":
        return FULL_SIZE
    if norm == "essential":
        return ESSENTIAL_SIZE
    return COMPACT_SIZE

_MODIFIER_MAP: dict[str, int] = {
    "alt": MOD_ALT,
    "ctrl": MOD_CONTROL,
    "control": MOD_CONTROL,
    "shift": MOD_SHIFT,
    "win": MOD_WIN,
    "meta": MOD_WIN,
    "super": MOD_WIN,
}

_SPECIAL_VK_MAP: dict[str, int] = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "home": 0x24,
    "end": 0x23,
    "pgup": 0x21,
    "pageup": 0x21,
    "pgdn": 0x22,
    "pagedown": 0x22,
    "insert": 0x2D,
    "delete": 0x2E,
}


def parse_hotkey(spec: str) -> tuple[int, int]:
    """Parse a human-readable hotkey like 'Ctrl+Alt+P' into (modifiers_mask, vk_code)."""
    if not isinstance(spec, str) or not spec.strip():
        raise ValueError("Hotkey specification must be a non-empty string")

    parts = [p.strip() for p in spec.split("+") if p.strip()]
    if not parts:
        raise ValueError(f"Invalid hotkey specification: {spec!r}")

    mods = 0
    key_tokens: list[str] = []

    for token in parts:
        low = token.lower()
        if low in _MODIFIER_MAP:
            mods |= _MODIFIER_MAP[low]
        else:
            key_tokens.append(token)

    if len(key_tokens) != 1:
        raise ValueError(f"Hotkey must contain exactly one non-modifier key: {spec!r}")

    key = key_tokens[0]
    key_low = key.lower()

    if len(key) == 1 and key.isascii() and key.isalnum():
        return mods, ord(key.upper())

    if key_low in _SPECIAL_VK_MAP:
        return mods, _SPECIAL_VK_MAP[key_low]

    if key_low.startswith("f") and key_low[1:].isdigit():
        fn_num = int(key_low[1:])
        if 1 <= fn_num <= 24:
            return mods, 0x70 + (fn_num - 1)

    raise ValueError(f"Unsupported hotkey key token {key!r} in {spec!r}")


def _find_edge_binary() -> str:
    found = shutil.which("msedge") or shutil.which("msedge.exe")
    if found:
        return found
    candidates = [
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
        Path(r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"),
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    return "msedge"


def build_edge_fallback_cmd(url: str, width: int, height: int) -> list[str]:
    """Build a command line to launch Microsoft Edge in borderless app mode as fallback."""
    return [
        _find_edge_binary(),
        f"--app={url}",
        f"--window-size={int(width)},{int(height)}",
    ]


def resolve_hud_url(explicit_url: str | None = None) -> str:
    if explicit_url and explicit_url.strip():
        return explicit_url.strip()
    rt_path = get_runtime_state_path()
    if rt_path.exists():
        try:
            data = json.loads(rt_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if data.get("url"):
                    return f"{str(data['url']).rstrip('/')}/hud"
                if data.get("port"):
                    return f"http://127.0.0.1:{int(data['port'])}/hud"
        except (OSError, json.JSONDecodeError, ValueError):
            pass
    raise RuntimeError("HUD URL not provided and runtime_state.json is unavailable.")


class PopupBridge:
    """JS-to-Python API exposed to WebView2 via window.pywebview.api."""

    def __init__(
        self,
        settings_path: Path | None = None,
        stop_event: threading.Event | None = None,
    ) -> None:
        self._window: Any = None
        self._visible: bool = True
        self._settings_path = settings_path or get_settings_path()
        self._stop_event = stop_event or threading.Event()

    def attach_window(self, window: Any) -> None:
        self._window = window

    def set_mode(self, mode: str) -> dict[str, object]:
        normalized = normalize_popup_mode(mode)
        width, height = size_for_mode(normalized)
        if self._window is not None:
            try:
                self._window.resize(width, height)
            except Exception:
                pass
        save_settings({"popupMode": normalized}, self._settings_path)
        return {"mode": normalized, "width": width, "height": height}

    def set_always_on_top(self, enabled: bool) -> dict[str, object]:
        flag = bool(enabled)
        if self._window is not None:
            try:
                self._window.on_top = flag
            except Exception:
                pass
        return {"on_top": flag}

    def save_position(self, x: int, y: int) -> dict[str, object]:
        pos = {"x": int(x), "y": int(y)}
        save_settings({"popupPosition": pos}, self._settings_path)
        return pos

    def hide_window(self) -> dict[str, object]:
        if self._window is not None:
            try:
                self._window.hide()
            except Exception:
                pass
        self._visible = False
        return {"visible": False}

    def show_window(self) -> dict[str, object]:
        if self._window is not None:
            try:
                self._window.show()
            except Exception:
                pass
        self._visible = True
        return {"visible": True}

    def toggle_window(self) -> dict[str, object]:
        if self._visible:
            return self.hide_window()
        return self.show_window()

    def quit_popup(self) -> dict[str, object]:
        self._stop_event.set()
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
        return {"ok": True}


class _Win32HotkeyThread(threading.Thread):
    """Lightweight daemon thread managing a configurable Win32 global hotkey."""

    HOTKEY_ID = 0xA915

    def __init__(
        self,
        bridge: PopupBridge,
        settings_path: Path,
        stop_event: threading.Event,
    ) -> None:
        super().__init__(name="agy-pulse-hotkey", daemon=True)
        self._bridge = bridge
        self._settings_path = settings_path
        self._stop_event = stop_event

    def run(self) -> None:
        if sys.platform != "win32":
            return

        user32 = ctypes.windll.user32
        registered = False
        active_spec: tuple[bool, str] = (False, "")
        last_poll = 0.0
        msg = ctypes.wintypes.MSG()

        try:
            while not self._stop_event.is_set():
                now = time.monotonic()
                if now - last_poll >= 1.5:
                    last_poll = now
                    cfg = load_settings(self._settings_path)
                    enabled = bool(cfg.get("globalHotkeyEnabled", False))
                    spec = str(cfg.get("globalHotkey") or "Ctrl+Alt+P")
                    desired = (enabled, spec)
                    if desired != active_spec:
                        if registered:
                            user32.UnregisterHotKey(None, self.HOTKEY_ID)
                            registered = False
                        active_spec = desired
                        if enabled:
                            try:
                                mods, vk = parse_hotkey(spec)
                                if user32.RegisterHotKey(None, self.HOTKEY_ID, mods, vk):
                                    registered = True
                            except ValueError:
                                pass

                while user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, PM_REMOVE):
                    if msg.message == WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                        self._bridge.toggle_window()

                time.sleep(0.05)
        finally:
            if registered:
                try:
                    user32.UnregisterHotKey(None, self.HOTKEY_ID)
                except Exception:
                    pass


def run_popup(url: str, settings_path: Path | None = None) -> int:
    cfg_path = settings_path or get_settings_path()
    cfg = load_settings(cfg_path)
    mode = normalize_popup_mode(str(cfg.get("popupMode") or "compact"))
    width, height = size_for_mode(mode)
    pos = cfg.get("popupPosition")
    x_pos = int(pos["x"]) if isinstance(pos, dict) and "x" in pos else None
    y_pos = int(pos["y"]) if isinstance(pos, dict) and "y" in pos else None

    try:
        import webview  # type: ignore[import-not-found]
    except ImportError:
        cmd = build_edge_fallback_cmd(url, width, height)
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0

    stop_event = threading.Event()
    bridge = PopupBridge(settings_path=cfg_path, stop_event=stop_event)

    kwargs: dict[str, Any] = {
        "width": width,
        "height": height,
        "on_top": True,
        "frameless": False,
        "easy_drag": True,
        "js_api": bridge,
    }
    if x_pos is not None and y_pos is not None:
        kwargs["x"] = x_pos
        kwargs["y"] = y_pos

    window = webview.create_window("Agy Pulse", url, **kwargs)
    bridge.attach_window(window)

    hotkey_thread = _Win32HotkeyThread(bridge, cfg_path, stop_event)
    hotkey_thread.start()

    try:
        webview.start()
    finally:
        stop_event.set()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Agy Pulse floating WebView2 HUD daemon")
    parser.add_argument("--url", default=None, help="Loopback HUD URL (e.g. http://127.0.0.1:45123/hud)")
    args = parser.parse_args(argv)
    url = resolve_hud_url(args.url)
    return run_popup(url)


if __name__ == "__main__":
    raise SystemExit(main())
