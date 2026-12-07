from __future__ import annotations

import subprocess
from pathlib import Path

from core import settings


def test_ui_prefs_defaults_and_sanitization(tmp_path: Path) -> None:
    sp = tmp_path / "settings.json"
    cfg = settings.load_settings(sp)
    assert cfg["uiPrefs"]["appMode"] == "simples"
    assert cfg["uiPrefs"]["simples"]["blocks"] == []
    assert cfg["popupMode"] == "compact"

    settings.save_settings(
        {
            "popupMode": "expanded",
            "uiPrefs": {
                "appMode": "invalid_mode",
                "customFlag": True,
                "simples": {
                    "blocks": [
                        {"id": "hoje_accounts_runway", "enabled": True, "variant": "compact"},
                        {"id": "hoje_accounts_runway", "enabled": False, "variant": "full"},
                        {"id": "planejar_pareto", "enabled": True, "variant": "weird"},
                        {"id": "", "enabled": True, "variant": "full"},
                        "not-a-dict",
                    ]
                },
            },
        },
        sp,
    )
    loaded = settings.load_settings(sp)
    assert loaded["uiPrefs"]["appMode"] == "simples"
    assert loaded["uiPrefs"]["customFlag"] is True
    blocks = loaded["uiPrefs"]["simples"]["blocks"]
    assert [b["id"] for b in blocks] == ["hoje_accounts_runway", "planejar_pareto"]
    assert blocks[0] == {"id": "hoje_accounts_runway", "enabled": True, "variant": "compact"}
    assert blocks[1] == {"id": "planejar_pareto", "enabled": True, "variant": "full"}
    assert loaded["popupMode"] == "expanded"

    # Switching appMode preserves popupMode independently
    settings.save_settings({"uiPrefs": {"appMode": "completo"}}, sp)
    loaded2 = settings.load_settings(sp)
    assert loaded2["uiPrefs"]["appMode"] == "completo"
    assert loaded2["popupMode"] == "expanded"
    assert [b["id"] for b in loaded2["uiPrefs"]["simples"]["blocks"]] == [
        "hoje_accounts_runway",
        "planejar_pareto",
    ]
