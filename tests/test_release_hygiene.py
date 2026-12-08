"""Release privacy hygiene gate tests for agy-pulse."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from core import priors, settings

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_default_settings_contain_no_personal_data_or_secrets() -> None:
    cfg = settings.DEFAULT_SETTINGS
    assert cfg["activeAccountId"] is None
    assert cfg["popupPosition"] == {}
    assert cfg["snoozedConversations"] == {}
    assert cfg.get("snoozedChats", {}) == {}

    llm = cfg["predictor"]["llmRefiner"]  # type: ignore[index]
    assert llm["enabled"] is False
    assert llm.get("apiKeyEncrypted", "") == ""
    assert llm.get("apiKeyHint", "") == ""

    ui_prefs = cfg["uiPrefs"]  # type: ignore[index]
    assert ui_prefs["appMode"] == "completo"
    assert ui_prefs["tooltips"]["enabled"] is True
    assert ui_prefs["tooltips"]["trigger"] == "icon_hover"
    assert ui_prefs["tooltips"]["disabledKeys"] == []

    blocks = ui_prefs["simples"]["blocks"]
    enabled_ids = {b["id"]: b["variant"] for b in blocks if b["enabled"]}
    disabled_ids = [b["id"] for b in blocks if not b["enabled"]]
    assert enabled_ids == {
        "hoje_accounts_runway": "full",
        "hoje_chat_context": "compact",
        "planejar_simulator": "full",
        "hoje_actions_now": "full",
    }
    assert len(disabled_ids) == 13

    assert cfg["inlineFooterMode"] == "always"
    assert cfg["autoLaunchPopup"] is True
    assert cfg["globalHotkeyEnabled"] is True
    assert cfg["popupMode"] == "full"
    assert cfg["themeMode"] == "dark"
    assert cfg["proactiveNotificationMode"] == "always"

    notif = cfg["notifications"]  # type: ignore[index]
    assert notif["soundPreset"] == "double"
    assert notif["soundVolume"] == 0.55


def test_tracked_files_contain_no_personal_paths_emails_or_tokens() -> None:
    import re

    out = subprocess.check_output(
        ["git", "ls-files"],
        cwd=str(REPO_ROOT),
        text=True,
        encoding="utf-8",
    )
    forbidden_literals = (
        "@gmail.com",
    )
    forbidden_patterns = (
        ("win_user_path", re.compile(r"[A-Za-z]:[\\/]Users[\\/](?!<|user\b|username\b|youruser\b|example\b)[A-Za-z0-9._-]+", re.I)),
        ("mac_user_path", re.compile(r"/Users/(?!<|user\b|username\b|youruser\b|example\b)[A-Za-z0-9._-]+")),
        ("dpapi_blob", re.compile(r"dpapi:[A-Za-z0-9+/=]{16,}")),
        ("google_api_key", re.compile(r"AIza[0-9A-Za-z_-]{20,}")),
        ("oauth_token", re.compile(r"AQ\.A[0-9A-Za-z_-]{16,}")),
    )
    hits: list[str] = []
    for rel in out.splitlines():
        rel_norm = rel.replace("\\", "/")
        if rel_norm.startswith("tests/") or rel_norm.startswith("docs/superpowers/"):
            continue
        p = REPO_ROOT / rel
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for token in forbidden_literals:
            if token.lower() in text.lower():
                hits.append(f"{rel_norm}: matched {token!r}")
        for label, pat in forbidden_patterns:
            if pat.search(text):
                hits.append(f"{rel_norm}: matched {label}")
    assert hits == [], "Personal data/paths found in tracked files:\n" + "\n".join(hits)


def test_shipped_priors_pass_pii_gate() -> None:
    priors_path = REPO_ROOT / "assets" / "priors.json"
    assert priors_path.exists(), "assets/priors.json must exist"
    data = json.loads(priors_path.read_text(encoding="utf-8"))
    assert priors.validate_priors_payload(data) == []
