from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from core.paths import get_settings_path

DEFAULT_NOTIFICATION_SETTINGS: dict[str, object] = {
    "enabled": True,
    "showToastCards": True,
    "toastDurationSec": 8,
    "soundEnabled": False,
    "soundPreset": "chime",
    "soundVolume": 0.5,
    "quietHoursEnabled": False,
    "quietHoursStart": "22:00",
    "quietHoursEnd": "08:00",
    "categories": {
        "modelMismatch": True,
        "quotaLow": True,
        "quotaAnomaly": True,
        "contextCompact": True,
        "calibrationStale": True,
        "matrixExpired": False,
        "quotaRunwayRisk": True,
        "quotaSurplus": True,
        "contextForecast": True,
        "reworkLoopRisk": True,
        "modelHealthDrift": True,
        "accountRotation": True,
    },
    "toastCategories": [
        "quotaAnomaly",
        "quotaLow",
        "reworkLoopRisk",
        "modelHealthDrift",
        "accountRotation",
    ],
    "thresholds": {
        "quota5hWarnPct": 25,
        "quota5hCriticalPct": 10,
        "quotaWeeklyWarnPct": 20,
        "contextWarnPct": 75,
        "calibrationStaleHours": 12,
        "runwayBreachProbWarnPct": 65,
        "surplusMinPct": 20,
        "surplusMaxHoursToReset": 2.0,
        "contextForecastTurns": 3,
        "reworkRiskWarnScore": 70,
    },
    "predictiveToastPolicy": "high_only",
    "predictiveSoundEnabled": False,
}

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
    "poolPreference": "gemini_first",
    "circuitBreakerAgentNudge": True,
    "snoozedConversations": {},
    "proactiveNotificationMode": "strong_mismatch",
    "cliEmailAccountMap": {},
    "popupMode": "compact",
    "popupPosition": None,
    "themeMode": "system",
    "notifications": DEFAULT_NOTIFICATION_SETTINGS,
    "predictor": {
        "llmRefiner": {
            "enabled": False,
            "mode": "on_demand",
            "provider": "ollama",
            "endpoint": "http://127.0.0.1:11434",
            "model": "qwen2.5:3b",
            "apiKeyEnvVar": "GEMINI_API_KEY",
            "timeoutSec": 15.0,
        },
    },
    "uiPrefs": {},
}


def _deep_merge_dict(base: dict[str, object], override: dict[str, object]) -> dict[str, object]:
    out: dict[str, object] = {}
    for k, v in base.items():
        if isinstance(v, dict):
            out[k] = _deep_merge_dict(v, {})
        else:
            out[k] = v
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge_dict(out[k], v)  # type: ignore[arg-type]
        else:
            out[k] = v
    return out


def load_settings(path: Path | None = None) -> dict[str, object]:
    target = path if path is not None else get_settings_path()
    merged = _deep_merge_dict(DEFAULT_SETTINGS, {})
    if not target.exists():
        return merged
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            merged = _deep_merge_dict(merged, raw)
    except (OSError, json.JSONDecodeError):
        return merged
    return merged


def save_settings(
    patch: dict[str, object], path: Path | None = None
) -> dict[str, object]:
    target = path if path is not None else get_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    current = load_settings(target)
    current = _deep_merge_dict(current, patch)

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
