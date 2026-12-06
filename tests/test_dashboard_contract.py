from __future__ import annotations

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DASHBOARD_PATH = ROOT / "ui" / "dashboard.html"
LOGO_PATH = ROOT / "assets" / "logo.svg"

EXTERNAL_TAG_RE = re.compile(
    r"<(?:script|link)\b[^>]*(?:src|href)\s*=\s*['\"]https?://",
    re.IGNORECASE,
)


class TestDashboardContract(unittest.TestCase):
    def test_dashboard_html_is_self_contained_and_implements_mcp_app_protocol(self) -> None:
        self.assertTrue(DASHBOARD_PATH.exists(), "ui/dashboard.html must exist")
        raw = DASHBOARD_PATH.read_bytes()
        self.assertLess(len(raw), 1024 * 1024, "ui/dashboard.html must be < 1 MiB")
        html = raw.decode("utf-8")

        self.assertIsNone(
            EXTERNAL_TAG_RE.search(html),
            "ui/dashboard.html must not reference external http(s) scripts or stylesheets",
        )

        # Pulse UI System tokens inline (single-file CSP default-src 'none')
        for token in (
            "#F3F5F8",
            "#111318",
            "#1D5BD6",
            "#6FA0FF",
            ".p-panel",
            ".p-nav-indicator",
            "prefers-reduced-motion",
            "tabular-nums",
        ):
            self.assertIn(token, html, f"ui/dashboard.html missing Pulse UI token: {token}")

        # Zero legacy Laudei clutter classes
        for legacy in (".glass-card", ".hover-glow", "gradient-text", "#2A9D8F"):
            self.assertNotIn(legacy, html, f"ui/dashboard.html still contains legacy token: {legacy}")

        # MCP App JSON-RPC handshake + hostContext.theme + app_* tools + legacy tab migration + Modo Avancado
        for marker in (
            "ui/initialize",
            "ui/notifications/initialized",
            "hostContext",
            "data-theme",
            "tools/call",
            "app_get_dashboard",
            "app_switch_account",
            "app_calibrate_quota",
            "app_update_settings",
            "app_toggle_popup",
            "app_start_model_refresh",
            "app_preview_price_sync",
            "app_apply_price_sync",
            "TAB_MIGRATION",
            "Modo Avançado",
            "Como calculamos?",
        ):
            self.assertIn(marker, html, f"ui/dashboard.html missing MCP App / Pulse UI wiring: {marker}")

    def test_logo_svg_is_valid_square_svg(self) -> None:
        self.assertTrue(LOGO_PATH.exists(), "assets/logo.svg must exist")
        tree = ET.parse(LOGO_PATH)
        root = tree.getroot()
        self.assertTrue(root.tag.endswith("svg"))
        view_box = root.attrib.get("viewBox", "")
        parts = [float(p) for p in view_box.split()]
        self.assertEqual(len(parts), 4, "viewBox must have 4 numeric components")
        self.assertEqual(parts[2], parts[3], "logo.svg viewBox must be square")
        self.assertGreaterEqual(parts[2], 128.0, "logo.svg viewBox must be >= 128x128")


if __name__ == "__main__":
    unittest.main()
