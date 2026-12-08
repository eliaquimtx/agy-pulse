from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from core import os_notify


def test_windows_toast_xml_escapes_special_chars_and_sets_silent_audio(monkeypatch: pytest.MonkeyPatch) -> None:
    popen_calls: list[list[str]] = []

    def fake_popen(cmd, **kwargs):  # type: ignore[no-untyped-def]
        popen_calls.append(list(cmd))
        return MagicMock()

    monkeypatch.setattr(os_notify.subprocess, "Popen", fake_popen)
    played: list[tuple[str, int]] = []

    fake_winsound = MagicMock()
    fake_winsound.SND_FILENAME = 1
    fake_winsound.SND_ASYNC = 2
    fake_winsound.PlaySound.side_effect = lambda path, flags: played.append((str(path), int(flags)))

    with patch.dict("sys.modules", {"winsound": fake_winsound}):
        result = os_notify.send_os_notification(
            'Quota <Critical> & "High"',
            "Body with 'quotes' & <tags>",
            sound_preset="double",
            sound_volume=0.55,
            play_sound=True,
            platform_override="win32",
        )

    assert result["ok"] is True
    assert result["platform"] == "win32"
    assert len(popen_calls) == 1
    cmd = popen_calls[0]
    assert cmd[0].lower().startswith("powershell")
    ps_script = cmd[-1]
    assert "&lt;Critical&gt;" in ps_script
    assert "&amp;" in ps_script
    assert "&quot;High&quot;" in ps_script
    assert "&apos;quotes&apos;" in ps_script
    assert '<audio silent="true"/>' in ps_script
    assert len(played) == 1
    assert played[0][0].endswith("double.wav")
    assert played[0][1] == (fake_winsound.SND_FILENAME | fake_winsound.SND_ASYNC)


def test_macos_notification_uses_osascript_and_afplay(monkeypatch: pytest.MonkeyPatch) -> None:
    popen_calls: list[list[str]] = []

    def fake_popen(cmd, **kwargs):  # type: ignore[no-untyped-def]
        popen_calls.append(list(cmd))
        return MagicMock()

    monkeypatch.setattr(os_notify.subprocess, "Popen", fake_popen)

    result = os_notify.send_os_notification(
        'Alert "Quota" \\ test',
        'Runway low "soon"',
        sound_preset="chime",
        sound_volume=0.5,
        play_sound=True,
        platform_override="darwin",
    )

    assert result["ok"] is True
    assert result["platform"] == "darwin"
    assert len(popen_calls) == 2
    osascript_cmd = popen_calls[0]
    afplay_cmd = popen_calls[1]
    assert osascript_cmd[0] == "osascript"
    assert osascript_cmd[1] == "-e"
    assert "display notification" in osascript_cmd[2]
    assert '\\"Quota\\"' in osascript_cmd[2]
    assert afplay_cmd[0] == "afplay"
    assert afplay_cmd[1] == "-v"
    assert afplay_cmd[2] == "0.50"
    assert afplay_cmd[3].endswith("chime.wav")


def test_dispatch_deduplicates_and_respects_quiet_hours_and_toggle(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[tuple[str, str]] = []

    def fake_send(title: str, body: str, **kwargs):  # type: ignore[no-untyped-def]
        sent.append((title, body))
        return {"ok": True}

    monkeypatch.setattr(os_notify, "send_os_notification", fake_send)

    notifications = [
        {"id": "n-1", "title": "Quota low", "body": "15% left", "severity": "warn", "toast": True},
        {"id": "n-2", "title": "Info only", "body": "Silent", "severity": "info", "toast": False},
        {"id": "n-3", "title": "Critical", "body": "0% left", "severity": "critical", "toast": True},
    ]
    cfg = {
        "notifications": {
            "osNotificationsEnabled": True,
            "osSoundEnabled": True,
            "soundPreset": "double",
            "soundVolume": 0.55,
        }
    }
    state: dict[str, object] = {}

    # Suppressed when quiet_active=True
    dispatched_quiet = os_notify.dispatch_new_os_notifications(notifications, cfg, state, quiet_active=True)
    assert dispatched_quiet == []
    assert sent == []

    # Suppressed when toggle disabled
    cfg_off = {"notifications": {"osNotificationsEnabled": False}}
    dispatched_off = os_notify.dispatch_new_os_notifications(notifications, cfg_off, state, quiet_active=False)
    assert dispatched_off == []
    assert sent == []

    # Dispatches only toast-eligible items once
    dispatched_1 = os_notify.dispatch_new_os_notifications(notifications, cfg, state, quiet_active=False)
    assert dispatched_1 == ["n-1", "n-3"]
    assert len(sent) == 2
    assert state["os_notified_ids"] == ["n-1", "n-3"]

    # Second call deduplicates
    dispatched_2 = os_notify.dispatch_new_os_notifications(notifications, cfg, state, quiet_active=False)
    assert dispatched_2 == []
    assert len(sent) == 2


def test_dispatch_handles_real_build_notifications_without_toast_key(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[str] = []

    def fake_send(title: str, body: str, **kwargs):  # type: ignore[no-untyped-def]
        sent.append(title)
        return {"ok": True}

    monkeypatch.setattr(os_notify, "send_os_notification", fake_send)

    notifications = [
        {"id": "w-1", "title": "Quota warning", "body": "20% left", "severity": "warning", "read": False},
        {"id": "c-1", "title": "Quota critical", "body": "0% left", "severity": "critical", "read": False},
        {"id": "i-1", "title": "Info card", "body": "FYI", "severity": "info", "read": False},
        {"id": "r-1", "title": "Already read", "body": "Done", "severity": "critical", "read": True},
        {"id": "s-1", "title": "Suppressed", "body": "Throttled", "severity": "warning", "suppress_toast": True},
    ]
    cfg = {"notifications": {"osNotificationsEnabled": True, "osSoundEnabled": True}}
    state: dict[str, object] = {}

    dispatched = os_notify.dispatch_new_os_notifications(notifications, cfg, state, quiet_active=False)
    assert dispatched == ["w-1", "c-1"]
    assert sent == ["Quota warning", "Quota critical"]
