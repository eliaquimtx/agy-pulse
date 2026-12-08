from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

ROOT = Path(__file__).resolve().parent.parent
SOUNDS_DIR = ROOT / "assets" / "sounds"
ICON_PATH = ROOT / "assets" / "agy_pulse.ico"
WINDOWS_APP_ID = "AgyPulse.Desktop"
WINDOWS_APP_DISPLAY_NAME = "Agy Pulse"
VALID_SOUND_PRESETS = frozenset({"soft", "chime", "double", "glass", "bong", "urgent"})
MAX_TRACKED_OS_NOTIFIED_IDS = 200
_AUMID_REGISTERED = False


def ensure_windows_aumid_registered(
    app_id: str = WINDOWS_APP_ID,
    display_name: str = WINDOWS_APP_DISPLAY_NAME,
    icon_path: Path | None = None,
) -> bool:
    """Register HKCU AppUserModelId so Windows 10/11 Action Center & Settings recognize Agy Pulse."""
    global _AUMID_REGISTERED
    if not sys.platform.startswith("win"):
        return False
    if _AUMID_REGISTERED and app_id == WINDOWS_APP_ID:
        return True
    try:
        import winreg  # type: ignore[import-not-found]

        resolved_icon = icon_path if icon_path is not None else ICON_PATH
        key_path = f"Software\\Classes\\AppUserModelId\\{app_id}"
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, display_name)
            winreg.SetValueEx(key, "ShowInSettings", 0, winreg.REG_DWORD, 1)
            if resolved_icon.is_file():
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, str(resolved_icon))

        notif_key_path = f"Software\\Microsoft\\Windows\\CurrentVersion\\Notifications\\Settings\\{app_id}"
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER,
            notif_key_path,
            0,
            winreg.KEY_QUERY_VALUE | winreg.KEY_SET_VALUE,
        ) as nkey:
            try:
                winreg.QueryValueEx(nkey, "ShowInActionCenter")
            except FileNotFoundError:
                winreg.SetValueEx(nkey, "ShowInActionCenter", 0, winreg.REG_DWORD, 1)
        if app_id == WINDOWS_APP_ID:
            _AUMID_REGISTERED = True
        return True
    except Exception:
        return False


def _resolve_wav_path(sound_preset: str) -> Path | None:
    preset = str(sound_preset or "").strip().lower()
    if preset in ("", "none", "mute"):
        return None
    if preset not in VALID_SOUND_PRESETS:
        preset = "double"
    path = SOUNDS_DIR / f"{preset}.wav"
    return path if path.is_file() else None


def _escape_xml_text(value: str) -> str:
    return xml_escape(str(value or ""), {'"': "&quot;", "'": "&apos;"})


def _escape_applescript_string(value: str) -> str:
    return str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").replace("\r", " ")


def play_local_wav(
    sound_preset: str,
    volume: float = 0.55,
    platform_override: str | None = None,
) -> bool:
    wav_path = _resolve_wav_path(sound_preset)
    if wav_path is None:
        return False

    plat = (platform_override or sys.platform).lower()
    vol = min(1.0, max(0.05, float(volume)))

    if plat.startswith("win"):
        try:
            import winsound  # type: ignore[import-not-found]

            winsound.PlaySound(str(wav_path), winsound.SND_FILENAME | winsound.SND_ASYNC)
            return True
        except Exception:
            return False

    if plat == "darwin":
        try:
            subprocess.Popen(
                ["afplay", "-v", f"{vol:.2f}", str(wav_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True
        except Exception:
            return False

    # Linux / other POSIX
    for player in ("paplay", "aplay"):
        if shutil.which(player):
            try:
                subprocess.Popen(
                    [player, str(wav_path)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except Exception:
                return False
    return False


def send_os_notification(
    title: str,
    body: str,
    *,
    sound_preset: str = "double",
    sound_volume: float = 0.55,
    play_sound: bool = True,
    platform_override: str | None = None,
) -> dict[str, Any]:
    plat = (platform_override or sys.platform).lower()
    clean_title = str(title or "Agy Pulse").strip()[:120]
    clean_body = str(body or "").strip()[:300]
    sound_played = False

    if plat.startswith("win"):
        ensure_windows_aumid_registered()
        t_xml = _escape_xml_text(clean_title)
        b_xml = _escape_xml_text(clean_body)
        toast_xml = (
            "<toast>"
            "<visual><binding template=\"ToastGeneric\">"
            f"<text>{t_xml}</text>"
            f"<text>{b_xml}</text>"
            "</binding></visual>"
            "<audio silent=\"true\"/>"
            "</toast>"
        )
        ps_script = (
            "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
            "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime] > $null; "
            f"$xml = New-Object Windows.Data.Xml.Dom.XmlDocument; $xml.LoadXml('{toast_xml.replace(chr(39), chr(39)*2)}'); "
            "$toast = New-Object Windows.UI.Notifications.ToastNotification $xml; "
            f"[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('{WINDOWS_APP_ID}').Show($toast)"
        )
        try:
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-NonInteractive",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    ps_script,
                ],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            if play_sound:
                sound_played = play_local_wav(sound_preset, sound_volume, platform_override=plat)
            return {"ok": True, "platform": plat, "sound_played": sound_played}
        except Exception as exc:
            return {"ok": False, "platform": plat, "error": str(exc), "sound_played": False}

    if plat == "darwin":
        esc_title = _escape_applescript_string(clean_title)
        esc_body = _escape_applescript_string(clean_body)
        script = f'display notification "{esc_body}" with title "{esc_title}"'
        try:
            subprocess.Popen(
                ["osascript", "-e", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if play_sound:
                sound_played = play_local_wav(sound_preset, sound_volume, platform_override=plat)
            return {"ok": True, "platform": plat, "sound_played": sound_played}
        except Exception as exc:
            return {"ok": False, "platform": plat, "error": str(exc), "sound_played": False}

    # Linux fallback
    if shutil.which("notify-send"):
        try:
            subprocess.Popen(
                ["notify-send", "-a", "Agy Pulse", clean_title, clean_body],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if play_sound:
                sound_played = play_local_wav(sound_preset, sound_volume, platform_override=plat)
            return {"ok": True, "platform": plat, "sound_played": sound_played}
        except Exception as exc:
            return {"ok": False, "platform": plat, "error": str(exc), "sound_played": False}

    return {"ok": False, "platform": plat, "error": "unsupported_platform", "sound_played": False}


def dispatch_new_os_notifications(
    notifications: list[dict[str, Any]],
    settings_cfg: dict[str, Any],
    notif_state: dict[str, Any],
    *,
    quiet_active: bool = False,
) -> list[str]:
    if quiet_active:
        return []
    notif_cfg = settings_cfg.get("notifications") if isinstance(settings_cfg, dict) else {}
    if not isinstance(notif_cfg, dict):
        notif_cfg = {}
    if not notif_cfg.get("osNotificationsEnabled", True):
        return []

    raw_seen = notif_state.get("os_notified_ids")
    seen_list: list[str] = [str(x) for x in raw_seen if isinstance(x, str)] if isinstance(raw_seen, list) else []
    seen_set = set(seen_list)

    play_sound = bool(notif_cfg.get("osSoundEnabled", True))
    sound_preset = str(notif_cfg.get("soundPreset") or "double")
    sound_volume = float(notif_cfg.get("soundVolume") or 0.55)

    dispatched: list[str] = []
    for item in notifications:
        if not isinstance(item, dict):
            continue
        nid = str(item.get("id") or "").strip()
        if not nid or nid in seen_set:
            continue
        if item.get("suppress_toast") or item.get("read") or item.get("dismissed"):
            continue
        # Dispatch items explicitly marked toast=True, or active warning/critical items (unless toast=False)
        toast_flag = item.get("toast")
        severity = str(item.get("severity") or "").strip().lower()
        is_eligible = (toast_flag is True) or (
            toast_flag is not False and severity in ("warning", "warn", "critical", "error")
        )
        if not is_eligible:
            continue
        title = str(item.get("title") or "Agy Pulse")
        body = str(item.get("body") or item.get("message") or "")
        send_os_notification(
            title,
            body,
            sound_preset=sound_preset,
            sound_volume=sound_volume,
            play_sound=play_sound,
        )
        seen_set.add(nid)
        seen_list.append(nid)
        dispatched.append(nid)

    if dispatched:
        notif_state["os_notified_ids"] = seen_list[-MAX_TRACKED_OS_NOTIFIED_IDS:]
    return dispatched
