from __future__ import annotations

import argparse
import ctypes
import json
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

if sys.platform == "win32":
    import ctypes.wintypes  # type: ignore[import-not-found]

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


def build_edge_fallback_cmd(
    url: str,
    width: int,
    height: int,
    x: int | None = None,
    y: int | None = None,
    maximized: bool = False,
) -> list[str]:
    """Build a command line to launch Microsoft Edge in borderless app mode as fallback."""
    cmd = [
        _find_edge_binary(),
        f"--app={url}",
        f"--window-size={int(width)},{int(height)}",
    ]
    if x is not None and y is not None:
        cmd.append(f"--window-position={int(x)},{int(y)}")
    if maximized:
        cmd.append("--start-maximized")
    return cmd


def get_virtual_screen_bounds() -> tuple[int, int, int, int] | None:
    """Return (left, top, width, height) covering all connected Windows monitors."""
    if sys.platform != "win32":
        return None
    try:
        user32 = ctypes.windll.user32
        left = int(user32.GetSystemMetrics(76))   # SM_XVIRTUALSCREEN
        top = int(user32.GetSystemMetrics(77))    # SM_YVIRTUALSCREEN
        width = int(user32.GetSystemMetrics(78))  # SM_CXVIRTUALSCREEN
        height = int(user32.GetSystemMetrics(79)) # SM_CYVIRTUALSCREEN
        if width > 0 and height > 0:
            return (left, top, width, height)
    except Exception:
        pass
    return None


def sanitize_window_state(
    raw_pos: Any,
    default_size: tuple[int, int],
    virtual_bounds: tuple[int, int, int, int] | None = None,
) -> dict[str, Any]:
    """Normalize saved popup geometry and clamp into visible multi-monitor bounds."""
    def_w, def_h = int(default_size[0]), int(default_size[1])
    out: dict[str, Any] = {
        "x": None,
        "y": None,
        "width": def_w,
        "height": def_h,
        "maximized": False,
    }
    if not isinstance(raw_pos, dict):
        return out

    try:
        if raw_pos.get("width") is not None:
            out["width"] = max(280, min(3840, int(raw_pos["width"])))
        if raw_pos.get("height") is not None:
            out["height"] = max(48, min(2160, int(raw_pos["height"])))
    except (TypeError, ValueError):
        pass

    out["maximized"] = bool(raw_pos.get("maximized", False))

    if raw_pos.get("x") is not None and raw_pos.get("y") is not None:
        try:
            x = int(raw_pos["x"])
            y = int(raw_pos["y"])
            if virtual_bounds is not None:
                v_left, v_top, v_w, v_h = virtual_bounds
                v_right = v_left + v_w
                v_bottom = v_top + v_h
                # Keep at least 80x40 of the window reachable on any connected monitor
                if x + out["width"] < v_left + 80 or x > v_right - 80:
                    x = max(v_left, min(v_right - out["width"], v_left + 40))
                if y + out["height"] < v_top + 40 or y > v_bottom - 40:
                    y = max(v_top, min(v_bottom - out["height"], v_top + 40))
            out["x"] = x
            out["y"] = y
        except (TypeError, ValueError):
            pass
    return out


def resolve_icon_path() -> Path | None:
    """Locate the plugin's multi-resolution Windows .ico asset."""
    candidates = [
        _PLUGIN_ROOT / "assets" / "agy_pulse.ico",
        _PLUGIN_ROOT / "ui" / "agy_pulse.ico",
    ]
    for path in candidates:
        if path.exists() and path.is_file():
            return path
    return None


def _set_win32_app_id(app_id: str = "AgyPulse.HUD.Popup") -> None:
    """Detach the HUD popup from python.exe in the Windows taskbar so it uses its own icon."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(str(app_id))
    except Exception:
        pass


def _apply_win32_topmost(window: Any, enabled: bool) -> None:
    """Explicitly toggle HWND_TOPMOST / HWND_NOTOPMOST on Win32 so pywebview respects unpinning."""
    if sys.platform != "win32":
        return
    try:
        user32 = ctypes.windll.user32
        hwnd = 0
        native = getattr(window, "native", None)
        if native is not None:
            handle = getattr(native, "Handle", None)
            if handle is not None:
                try:
                    hwnd = int(handle.ToInt64())
                except Exception:
                    try:
                        hwnd = int(handle)
                    except Exception:
                        hwnd = 0
        if not hwnd:
            hwnd = int(user32.FindWindowW(None, "Agy Pulse") or 0)
        if not hwnd:
            return
        HWND_TOPMOST = -1
        HWND_NOTOPMOST = -2
        SWP_NOMOVE = 0x0002
        SWP_NOSIZE = 0x0001
        SWP_NOACTIVATE = 0x0010
        insert_after = HWND_TOPMOST if enabled else HWND_NOTOPMOST
        user32.SetWindowPos(hwnd, insert_after, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:
        pass


def _apply_win32_window_icon(window: Any, icon_path: Path | None) -> None:
    """Apply both small (title bar) and big (taskbar/Alt+Tab) Win32 icons to the WebView window."""
    if sys.platform != "win32" or icon_path is None or not icon_path.exists():
        return
    try:
        user32 = ctypes.windll.user32
        hwnd = 0
        native = getattr(window, "native", None)
        if native is not None:
            handle = getattr(native, "Handle", None)
            if handle is not None:
                try:
                    hwnd = int(handle.ToInt64())
                except Exception:
                    try:
                        hwnd = int(handle)
                    except Exception:
                        hwnd = 0
        if not hwnd:
            hwnd = int(user32.FindWindowW(None, "Agy Pulse") or 0)
        if not hwnd:
            return
        IMAGE_ICON = 1
        LR_LOADFROMFILE = 0x0010
        LR_DEFAULTSIZE = 0x0040
        WM_SETICON = 0x0080
        ICON_SMALL = 0
        ICON_BIG = 1
        icon_str = str(icon_path)
        hicon_small = user32.LoadImageW(None, icon_str, IMAGE_ICON, 16, 16, LR_LOADFROMFILE)
        hicon_big = user32.LoadImageW(None, icon_str, IMAGE_ICON, 48, 48, LR_LOADFROMFILE | LR_DEFAULTSIZE)
        if hicon_small:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hicon_small)
        if hicon_big:
            user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hicon_big)
    except Exception:
        pass


def _append_mode_to_url(url: str, mode: str) -> str:
    if "mode=" in url:
        return url
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}mode={mode}"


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
        initial_state: dict[str, Any] | None = None,
    ) -> None:
        self._window: Any = None
        self._visible: bool = True
        self._settings_path = settings_path or get_settings_path()
        self._stop_event = stop_event or threading.Event()
        self._state_lock = threading.Lock()
        self._save_timer: threading.Timer | None = None
        init = dict(initial_state) if isinstance(initial_state, dict) else {}
        self._window_state: dict[str, Any] = {
            "x": init.get("x"),
            "y": init.get("y"),
            "width": init.get("width"),
            "height": init.get("height"),
            "maximized": bool(init.get("maximized", False)),
        }

    def _schedule_persist_state(self, immediate: bool = False) -> None:
        def _flush() -> None:
            with self._state_lock:
                self._save_timer = None
                payload = {k: v for k, v in self._window_state.items() if v is not None}
            if payload:
                try:
                    save_settings({"popupPosition": payload}, self._settings_path)
                except Exception:
                    pass

        with self._state_lock:
            if self._save_timer is not None:
                self._save_timer.cancel()
                self._save_timer = None
            if immediate:
                pass
            else:
                timer = threading.Timer(0.35, _flush)
                timer.daemon = True
                self._save_timer = timer
                timer.start()
                return
        _flush()

    def _is_window_maximized(self) -> bool:
        if self._window is None:
            return bool(self._window_state.get("maximized", False))
        try:
            native = getattr(self._window, "native", None)
            if native is not None:
                ws = getattr(native, "WindowState", None)
                if ws is not None and str(ws).lower().endswith("maximized"):
                    return True
        except Exception:
            pass
        return bool(self._window_state.get("maximized", False))

    def attach_window(self, window: Any) -> None:
        self._window = window
        events = getattr(window, "events", None)
        if events is None:
            return

        def _on_moved(x: int, y: int) -> None:
            if self._is_window_maximized():
                return
            with self._state_lock:
                self._window_state["x"] = int(x)
                self._window_state["y"] = int(y)
            self._schedule_persist_state(immediate=False)

        def _on_resized(width: int, height: int) -> None:
            if self._is_window_maximized():
                return
            with self._state_lock:
                self._window_state["width"] = int(width)
                self._window_state["height"] = int(height)
            self._schedule_persist_state(immediate=False)

        def _on_maximized() -> None:
            with self._state_lock:
                self._window_state["maximized"] = True
            self._schedule_persist_state(immediate=True)

        def _on_restored() -> None:
            with self._state_lock:
                self._window_state["maximized"] = False
            self._schedule_persist_state(immediate=True)

        def _on_closing() -> None:
            try:
                is_max = self._is_window_maximized()
                with self._state_lock:
                    self._window_state["maximized"] = is_max
                    if not is_max and window is not None:
                        wx = getattr(window, "x", None)
                        wy = getattr(window, "y", None)
                        ww = getattr(window, "width", None)
                        wh = getattr(window, "height", None)
                        if wx is not None and wy is not None:
                            self._window_state["x"] = int(wx)
                            self._window_state["y"] = int(wy)
                        if ww is not None and wh is not None and int(ww) > 0 and int(wh) > 0:
                            self._window_state["width"] = int(ww)
                            self._window_state["height"] = int(wh)
            except Exception:
                pass
            self._schedule_persist_state(immediate=True)

        for name, cb in (
            ("moved", _on_moved),
            ("resized", _on_resized),
            ("maximized", _on_maximized),
            ("restored", _on_restored),
            ("closing", _on_closing),
        ):
            ev = getattr(events, name, None)
            if ev is not None:
                try:
                    ev += cb
                except Exception:
                    pass

    def set_mode(self, mode: str) -> dict[str, object]:
        normalized = normalize_popup_mode(mode)
        width, height = size_for_mode(normalized)
        if self._window is not None:
            try:
                if normalized != "full" and self._is_window_maximized():
                    restore_fn = getattr(self._window, "restore", None)
                    if callable(restore_fn):
                        restore_fn()
                    with self._state_lock:
                        self._window_state["maximized"] = False
                self._window.resize(width, height)
            except Exception:
                pass
        with self._state_lock:
            self._window_state["width"] = width
            self._window_state["height"] = height
        save_settings({"popupMode": normalized}, self._settings_path)
        self._schedule_persist_state(immediate=True)
        return {"mode": normalized, "width": width, "height": height}

    def get_always_on_top(self) -> dict[str, object]:
        cfg = load_settings(self._settings_path)
        return {"on_top": bool(cfg.get("popupAlwaysOnTop", False))}

    def set_always_on_top(self, enabled: bool) -> dict[str, object]:
        flag = bool(enabled)
        if self._window is not None:
            try:
                self._window.on_top = flag
            except Exception:
                pass
            _apply_win32_topmost(self._window, flag)
        save_settings({"popupAlwaysOnTop": flag}, self._settings_path)
        return {"on_top": flag}

    def save_position(
        self,
        x: int,
        y: int,
        width: int | None = None,
        height: int | None = None,
        maximized: bool | None = None,
    ) -> dict[str, object]:
        with self._state_lock:
            self._window_state["x"] = int(x)
            self._window_state["y"] = int(y)
            if width is not None:
                self._window_state["width"] = int(width)
            if height is not None:
                self._window_state["height"] = int(height)
            if maximized is not None:
                self._window_state["maximized"] = bool(maximized)
            snapshot = {k: v for k, v in self._window_state.items() if v is not None}
        save_settings({"popupPosition": snapshot}, self._settings_path)
        return snapshot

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
    default_size = size_for_mode(mode)
    win_state = sanitize_window_state(
        cfg.get("popupPosition"),
        default_size,
        virtual_bounds=get_virtual_screen_bounds(),
    )
    width = int(win_state["width"])
    height = int(win_state["height"])
    x_pos = win_state["x"]
    y_pos = win_state["y"]
    want_maximized = bool(win_state["maximized"])
    launch_url = _append_mode_to_url(url, mode)

    try:
        import webview  # type: ignore[import-not-found]
    except ImportError:
        cmd = build_edge_fallback_cmd(
            launch_url,
            width,
            height,
            x=x_pos,
            y=y_pos,
            maximized=want_maximized,
        )
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return 0

    _set_win32_app_id("AgyPulse.HUD.Popup")
    icon_path = resolve_icon_path()

    stop_event = threading.Event()
    bridge = PopupBridge(
        settings_path=cfg_path,
        stop_event=stop_event,
        initial_state=win_state,
    )

    always_on_top = bool(cfg.get("popupAlwaysOnTop", False))
    kwargs: dict[str, Any] = {
        "width": width,
        "height": height,
        "on_top": always_on_top,
        "frameless": False,
        "easy_drag": True,
        "maximized": want_maximized,
        "js_api": bridge,
    }
    if x_pos is not None and y_pos is not None:
        kwargs["x"] = x_pos
        kwargs["y"] = y_pos

    window = webview.create_window("Agy Pulse", launch_url, **kwargs)
    bridge.attach_window(window)

    events = getattr(window, "events", None)
    shown_ev = getattr(events, "shown", None) if events is not None else None
    if shown_ev is not None:
        def _on_shown() -> None:
            _apply_win32_window_icon(window, icon_path)
            _apply_win32_topmost(window, always_on_top)
            if want_maximized:
                try:
                    window.maximize()
                except Exception:
                    pass
        try:
            shown_ev += _on_shown
        except Exception:
            pass

    hotkey_thread = _Win32HotkeyThread(bridge, cfg_path, stop_event)
    hotkey_thread.start()

    try:
        if icon_path is not None:
            webview.start(icon=str(icon_path))
        else:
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
