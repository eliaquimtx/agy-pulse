from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from core.paths import get_settings_path

DEFAULT_SETTINGS: dict[str, object] = {
    "inlineFooterMode": "alerts_only",
    "autoLaunchPopup": False,
    "globalHotkeyEnabled": False,
    "globalHotkey": "Ctrl+Alt+P",
    "idleCutoffMinutes": 10,
    "activeAccountId": "acc-1",
    "baselineModelId": "gemini-4-neon-high",
    "contextBudgetTokens": 256_000,
    "lambdaProfile": "balanced",
    "proactiveNotificationMode": "strong_mismatch",
    "cliEmailAccountMap": {},
    "popupMode": "pill",
    "popupPosition": None,
}


def load_settings(path: Path | None = None) -> dict[str, object]:
    target = path if path is not None else get_settings_path()
    merged: dict[str, object] = dict(DEFAULT_SETTINGS)
    if not target.exists():
        return merged
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            merged.update(raw)
    except (OSError, json.JSONDecodeError):
        return merged
    return merged


def save_settings(
    patch: dict[str, object], path: Path | None = None
) -> dict[str, object]:
    target = path if path is not None else get_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    current = load_settings(target)
    current.update(patch)

    fd, tmp_name = tempfile.mkstemp(
        prefix=".settings-", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(current, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return current
