from __future__ import annotations

import json
import re
import subprocess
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
            "/api/active-chat",
            "/api/global",
            "onConversationChange",
            "readRawHostCid",
            "/api/accounts/switch",
            "/api/quota/calibrate",
            "/api/settings",
            "/api/notifications/action",
            "exhausted_window",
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
            "/api/active-chat",
            "/api/global",
            "onConversationChange",
            "readRawHostCid",
            "/api/popup/toggle",
            "/api/accounts/switch",
            "/api/quota/calibrate",
            "/api/settings",
            "/api/models/refresh",
            "/api/notifications/action",
            "hdr-hud-btn",
            "togglePopup",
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
            self.assertIn("transport.init(", src, f"{label} must initialize transport (MCP listener / HTTP SSE)")
            for legacy_key in ("now:", "predict:", "rec:", "explore:", "longterm:", "accounts:", "settings:", "methodology:"):
                self.assertIn(legacy_key, src, f"{label} missing legacy migration key: {legacy_key}")

    def test_default_ui_has_zero_external_urls_and_no_jargon_leaks(self) -> None:
        for name in ("dashboard.html", "aux_pane.html", "hud.html", "tokens.css", "pulse_app.js"):
            txt = (UI_DIR / name).read_text(encoding="utf-8")
            self.assertNotRegex(txt, r"https?://", f"ui/{name} must not contain external http(s):// URLs")
        for src_file in sorted((UI_DIR / "src").glob("*.js")):
            txt = src_file.read_text(encoding="utf-8")
            for forbidden in ("HierTS", "BwK", "EWMA", "Spillover", "Camada A", "Camada B", "Camada C", "contrafactual", "Laudei", "glass-card", "hover-glow"):
                self.assertNotIn(forbidden, txt, f"{src_file.name} leaked forbidden jargon/legacy token: {forbidden}")
        tokens_css = (UI_DIR / "tokens.css").read_text(encoding="utf-8")
        self.assertNotRegex(
            tokens_css,
            r":root,\s*\.pulse-ui\s*\{",
            "Light tokens must live only on :root so .pulse-ui descendants never override dark mode",
        )

    def test_sidecar_app_registers_accounts_and_restart_routes(self) -> None:
        src = (ROOT / "sidecars" / "hud" / "main.mjs").read_text(encoding="utf-8")
        self.assertNotIn("join(pluginRoot,", src, "BUG-01: favicon must use PLUGIN_ROOT, not undefined pluginRoot")
        self.assertIn("join(PLUGIN_ROOT, 'assets', 'agy_pulse.ico')", src)
        # Inspect SidecarApp registration block
        idx = src.find("app.api('/api/chat'")
        self.assertGreater(idx, 0, "SidecarApp route registration block not found")
        sidecar_block = src[idx:]
        self.assertIn("app.api('/api/accounts'", sidecar_block, "BUG-02: SidecarApp missing /api/accounts")
        self.assertIn("app.api('/api/plugin/restart'", sidecar_block, "BUG-02: SidecarApp missing /api/plugin/restart")
        self.assertIn("app.api('/api/sync-version'", sidecar_block, "BUG-02: SidecarApp missing /api/sync-version")

    def test_hud_full_mode_has_mode_switcher_and_preserves_restored_size(self) -> None:
        html = (UI_DIR / "hud.html").read_text(encoding="utf-8")
        # Full mode must include mode switcher buttons inside #hud-full-view
        full_idx = html.find('id="hud-full-view"')
        self.assertGreater(full_idx, 0)
        full_section = html[full_idx : full_idx + 1200]
        self.assertIn("data-hud-mode", full_section, "BUG-37: #hud-full-view must expose mode switcher buttons")
        self.assertIn("pulse-app-root", full_section, "BUG-37: #hud-full-view must have #pulse-app-root mount target")
        # setMode on initial boot must not call pywebview.api.set_mode unless user-triggered
        self.assertRegex(
            html,
            r"function\s+setMode\s*\(\s*mode\s*,\s*isUserAction",
            "BUG-41c: setMode must accept isUserAction flag to preserve restored popup size on boot",
        )
        self.assertIn("if (isUserAction && window.pywebview", html)

    def test_mcp_transport_get_chat_returns_chat_shape(self) -> None:
        transport_js = (UI_DIR / "src" / "transport.js").read_text(encoding="utf-8")
        script = f"""
const listeners = [];
globalThis.window = {{
  __AgyPulseInternal: {{}},
  addEventListener: (ev, fn) => listeners.push({{ ev, fn }}),
  parent: {{
    postMessage: (msg) => {{
      if (msg && msg.method === 'ui/initialize') {{
        const reply = {{ jsonrpc: '2.0', id: msg.id, result: {{ hostContext: {{ theme: 'dark' }} }} }};
        setTimeout(() => listeners.forEach((l) => l.fn({{ data: reply }})), 0);
        return;
      }}
      if (msg && msg.method === 'tools/call' && msg.params && msg.params.name === 'app_get_dashboard') {{
        const reply = {{
          jsonrpc: '2.0',
          id: msg.id,
          result: {{
            structuredContent: {{
              latest_chat: {{
                conversation_id: 'conv-mcp-1',
                tasks: [{{ id: 1, prompt_preview: 'hello' }}],
                totals: {{ tasks: 1, peak_context_tokens: 12000 }},
                last_task: {{ id: 1 }},
                session: {{ title: 'MCP Chat' }},
              }},
              live_advisory: {{ title: 'ok' }},
              predictions: {{ latest_chat_behavior: {{ turns_to_150k: 9 }} }},
              pool_concurrency: {{ gemini: {{ active: 1 }} }},
              settings: {{ theme: 'dark' }},
            }},
          }},
        }};
        setTimeout(() => listeners.forEach((l) => l.fn({{ data: reply }})), 0);
      }}
    }},
  }},
}};
{transport_js}
const api = window.__AgyPulseInternal.createTransport('mcp');
api.init().then(() => api.getChat('conv-mcp-1')).then((res) => {{
  console.log(JSON.stringify(res));
  process.exit(0);
}}).catch((err) => {{
  console.error(err);
  process.exit(1);
}});
"""
        proc = subprocess.run(
            ["node", "-e", script],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        data = json.loads(proc.stdout.strip())
        self.assertEqual(data.get("conversation_id"), "conv-mcp-1")
        self.assertEqual(len(data.get("tasks") or []), 1)
        self.assertEqual((data.get("totals") or {}).get("tasks"), 1)
        self.assertEqual((data.get("last_task") or {}).get("id"), 1)
        self.assertEqual((data.get("behavior_forecast") or {}).get("turns_to_150k"), 9)


if __name__ == "__main__":
    unittest.main()
