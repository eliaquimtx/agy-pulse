from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UI_DIR = ROOT / "ui"

EXTERNAL_TAG_RE = re.compile(
    r"<(?:script|link)\b[^>]*(?:src|href)\s*=\s*['\"]https?://",
    re.IGNORECASE,
)


class TestUiAssets(unittest.TestCase):
    def test_tokens_css_defines_laudei_palette_and_utilities(self) -> None:
        tokens_path = UI_DIR / "tokens.css"
        self.assertTrue(tokens_path.exists(), "ui/tokens.css must exist")
        css = tokens_path.read_text(encoding="utf-8")

        for token in (
            "#fcfcfc",
            "#0f1419",
            "#2A9D8F",
            "#34d1bf",
            "#C59D5F",
            "#d4ad6f",
            "#1a2332",
            "[data-theme=\"dark\"]",
            ".glass-card",
            ".hover-glow",
            "tabular-nums",
            "gradient-text",
        ):
            self.assertIn(token, css, f"Missing Laudei token/class: {token}")

    def test_hud_and_aux_have_no_external_scripts_or_links(self) -> None:
        for name in ("hud.html", "aux_pane.html"):
            path = UI_DIR / name
            self.assertTrue(path.exists(), f"ui/{name} must exist")
            html = path.read_text(encoding="utf-8")
            self.assertIsNone(
                EXTERNAL_TAG_RE.search(html),
                f"ui/{name} must not reference external http(s) scripts or stylesheets",
            )
            self.assertIn("tokens.css", html)

    def test_hud_html_contains_all_required_controls(self) -> None:
        html = (UI_DIR / "hud.html").read_text(encoding="utf-8")
        shared_js = (UI_DIR / "pulse_app.js").read_text(encoding="utf-8")
        bundle = html + "\n" + shared_js
        for control in (
            "inlineFooterMode",
            "autoLaunchPopup",
            "globalHotkeyEnabled",
            "globalHotkey",
            "lambdaProfile",
            "/api/chat",
            "/api/global",
            "/api/accounts/switch",
            "/api/quota/calibrate",
            "/api/settings",
            "/api/notifications/action",
            "exhausted_window",
            "set_mode",
            "Compacto",
            "Essencial",
            "Completo",
        ):
            self.assertIn(control, bundle, f"ui/hud.html+pulse_app.js missing control/wiring: {control}")

    def test_aux_html_contains_context_and_popup_cta(self) -> None:
        html = (UI_DIR / "aux_pane.html").read_text(encoding="utf-8")
        shared_js = (UI_DIR / "pulse_app.js").read_text(encoding="utf-8")
        bundle = html + "\n" + shared_js
        for marker in (
            "/api/chat",
            "/api/global",
            "/api/popup/toggle",
            "/api/accounts/switch",
            "/api/quota/calibrate",
            "/api/settings",
            "/api/models/refresh",
            "/api/notifications/action",
            "dot-grid",
            "contextReport",
            "Abrir/Fixar Popup",
            "timeline-svg",
            "archetype-body",
            "matrix-ttl-badge",
            "bandit-progress-badge",
            "set-inlineFooterMode",
            "pane-accounts",
            "pane-settings",
            "formatChatCell",
            "formatAgentsCell",
        ):
            self.assertIn(marker, bundle, f"ui/aux_pane.html+pulse_app.js missing marker: {marker}")

    def test_dashboard_and_pulse_app_separate_accounts_and_settings_tabs(self) -> None:
        dash = (UI_DIR / "dashboard.html").read_text(encoding="utf-8")
        js = (UI_DIR / "pulse_app.js").read_text(encoding="utf-8")
        for label, src in (("dashboard.html", dash), ("pulse_app.js", js)):
            self.assertIn('data-tab="accounts"', src, f"{label} missing accounts tab")
            self.assertIn('data-tab="settings"', src, f"{label} missing settings tab")
            self.assertIn('id="pane-accounts"', src, f"{label} missing pane-accounts")
            self.assertIn('id="pane-settings"', src, f"{label} missing pane-settings")
            self.assertNotIn('id="pane-config"', src, f"{label} still has legacy merged pane-config")


if __name__ == "__main__":
    unittest.main()
