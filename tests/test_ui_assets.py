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
    def test_tokens_css_defines_pulse_ui_palette_and_utilities(self) -> None:
        tokens_path = UI_DIR / "tokens.css"
        self.assertTrue(tokens_path.exists(), "ui/tokens.css must exist")
        css = tokens_path.read_text(encoding="utf-8")

        for token in (
            "#F3F5F8",
            "#111318",
            "#1D5BD6",
            "#6FA0FF",
            '[data-theme="dark"]',
            ".p-panel",
            ".p-nav-indicator",
            "prefers-reduced-motion",
            "tabular-nums",
        ):
            self.assertIn(token, css, f"Missing Pulse UI token/class: {token}")

        for legacy in (".glass-card", ".hover-glow", "gradient-text", "#2A9D8F"):
            self.assertNotIn(legacy, css, f"Legacy Laudei token/class must be removed: {legacy}")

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
            "/api/accounts/exhaust",
            "set_mode",
            "Compacto",
            "Essencial",
            "Completo",
            "ess-quotas",
        ):
            self.assertIn(control, bundle, f"ui/hud.html+pulse_app.js missing control/wiring: {control}")

    def test_aux_html_contains_context_and_popup_cta(self) -> None:
        html = (UI_DIR / "aux_pane.html").read_text(encoding="utf-8")
        shared_js = (UI_DIR / "pulse_app.js").read_text(encoding="utf-8")
        bundle = html + "\n" + shared_js
        for marker in (
            "pulse_app.js",
            "aux-root",
            "/api/chat",
            "/api/global",
            "/api/popup/toggle",
            "/api/accounts/switch",
            "/api/quota/calibrate",
            "/api/settings",
            "/api/models/refresh",
            "/api/notifications/action",
            "hdr-hud-btn",
            "launchHud",
            "Modo Avançado",
        ):
            self.assertIn(marker, bundle, f"ui/aux_pane.html+pulse_app.js missing marker: {marker}")

    def test_dashboard_and_pulse_app_separate_accounts_and_settings_tabs(self) -> None:
        dash = (UI_DIR / "dashboard.html").read_text(encoding="utf-8")
        js = (UI_DIR / "pulse_app.js").read_text(encoding="utf-8")
        for label, src in (("dashboard.html", dash), ("pulse_app.js", js)):
            for tab in ("hoje", "planejar", "historico", "contas", "ajustes"):
                self.assertIn(f"id: '{tab}'", src, f"{label} missing tab id: {tab}")
            self.assertIn("TAB_MIGRATION", src, f"{label} missing legacy TAB_MIGRATION map")
            self.assertNotIn('id="pane-config"', src, f"{label} still has legacy merged pane-config")


if __name__ == "__main__":
    unittest.main()
