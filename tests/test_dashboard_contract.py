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

        # Laudei tokens inline (single-file CSP default-src 'none')
        for token in (
            "#fcfcfc",
            "#0f1419",
            "#2A9D8F",
            "#34d1bf",
            "#C59D5F",
            "#d4ad6f",
            "#1a2332",
            ".glass-card",
            ".hover-glow",
            "tabular-nums",
            "gradient-text",
        ):
            self.assertIn(token, html, f"ui/dashboard.html missing Laudei token: {token}")

        # MCP App JSON-RPC handshake + hostContext.theme + app_* tools
        for marker in (
            "ui/initialize",
            "ui/notifications/initialized",
            "hostContext",
            'data-theme',
            "tools/call",
            "app_get_dashboard",
            "app_switch_account",
            "app_calibrate_quota",
            "app_update_settings",
            "app_toggle_popup",
            "app_start_model_refresh",
            "ttl_expired",
            "days_old",
            "patch:",
            "latest_chat",
            "chat-dot-grid",
            "chat-task-list",
        ):
            self.assertIn(marker, html, f"ui/dashboard.html missing MCP App wiring: {marker}")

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
