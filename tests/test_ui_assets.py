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

    def test_views_hoje_planejar_historico_backend_contract(self) -> None:
        core_js = (UI_DIR / "src" / "core.js").read_text(encoding="utf-8")
        copy_js = (UI_DIR / "src" / "copy.js").read_text(encoding="utf-8")
        hoje_js = (UI_DIR / "src" / "views_hoje.js").read_text(encoding="utf-8")
        planejar_js = (UI_DIR / "src" / "views_planejar.js").read_text(encoding="utf-8")
        historico_js = (UI_DIR / "src" / "views_historico.js").read_text(encoding="utf-8")
        script = f"""
globalThis.window = {{ __AgyPulseInternal: {{}}, AgyPulseApp: {{}} }};
{core_js}
{copy_js}
{hoje_js}
{planejar_js}
{historico_js}

function makeEl(id, extra = {{}}) {{
  const listeners = {{}};
  return {{
    id,
    innerHTML: '',
    textContent: '',
    value: extra.value ?? '',
    checked: Boolean(extra.checked),
    options: extra.options || [],
    hidden: false,
    disabled: false,
    className: '',
    style: {{}},
    classList: {{ toggle() {{}}, add() {{}}, remove() {{}} }},
    attrs: Object.assign({{}}, extra.attrs || {{}}),
    getAttribute(k) {{ return this.attrs[k] ?? null; }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); }},
    addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    dispatch(ev, obj) {{
      const fns = listeners[ev] || [];
      return Promise.all(fns.map((fn) => fn(obj)));
    }},
    closest(sel) {{
      if (extra.closest && extra.closest[sel]) return extra.closest[sel];
      return null;
    }},
  }};
}}

function makeRoot(ids, overrides = {{}}) {{
  const map = {{}};
  ids.forEach((id) => {{ map[id] = makeEl(id, overrides[id] || {{}}); }});
  const root = makeEl('root');
  root.querySelector = (sel) => {{
    if (sel.startsWith('#')) return map[sel.slice(1)] || null;
    return null;
  }};
  root.querySelectorAll = () => [];
  root._map = map;
  return root;
}}

(async () => {{
  const ns = window.__AgyPulseInternal;
  const out = {{}};

  // 1. Hoje contract
  const hojeRoot = makeRoot([
    'live-advisory-banner', 'quota-anomaly-banner',
    'kpi-savings', 'kpi-savings-sub', 'kpi-cache', 'kpi-cache-sub',
    'kpi-first-pass', 'kpi-first-pass-sub',
    'pool-concurrency-card', 'pool-concurrency-text', 'pool-concurrency-pill',
    'chat-switcher-sel', 'chat-ctx-pill', 'chat-ctx-bar', 'chat-dot-grid',
    'chat-meta-sub', 'chat-compact-hint', 'chat-kpi-compactions', 'chat-kpi-cache',
    'chat-kpi-cost', 'chat-task-list',
  ]);
  let resolvedPayload = null;
  const hojeGlobal = {{
    active_account_id: 'acc-1',
    accounts: [{{ id: 'acc-1', label: 'Conta 1' }}],
    kpis: {{ first_pass_rate: 0, first_pass_tasks: 0, total_tasks: 5, total_savings_usd: 1.2, avg_cache_hit_ratio: 0.5 }},
    pending_quota_anomaly: {{
      account_id: 'acc-1', pool: 'gemini', window_type: '5h', exhausted_ts: '2026-12-06T10:00:00Z',
    }},
    predictions: {{ latest_chat_behavior: {{ turns_to_150k: 12 }} }},
    latest_chat: {{
      conversation_id: 'conv-1',
      tasks: [{{
        id: 1,
        effective_prompt: 'Corrigir bug no parser',
        model_id: 'gemini-4-neon-low',
        tool_error_count: 2,
        user_correction_flag: 0,
        quota_pct_5h: 1.4,
        usd_equivalent: 0.12,
      }}],
      totals: {{ peak_context_tokens: 40000 }},
    }},
  }};
  const hojeChat = {{
    conversation_id: 'conv-1',
    behavior_forecast: {{ turns_to_150k: 2 }},
    tasks: hojeGlobal.latest_chat.tasks,
    totals: hojeGlobal.latest_chat.totals,
  }};
  const hojeCtx = {{
    root: hojeRoot,
    state: {{ global: hojeGlobal, chat: hojeChat }},
    transport: {{
      resolveAnomaly: async (p) => {{ resolvedPayload = p; return {{ ok: true }}; }},
    }},
  }};
  ns.viewsHoje.bind(hojeCtx);
  ns.viewsHoje.render(hojeCtx, hojeGlobal, hojeChat);
  const anomBtn = makeEl('anom-btn', {{ attrs: {{ 'data-anomaly-action': 'early_reset' }} }});
  anomBtn.closest = (s) => (s === '[data-anomaly-action]' ? anomBtn : null);
  await hojeRoot.dispatch('click', {{ target: anomBtn }});
  out.hoje = {{
    firstPassSub: hojeRoot._map['kpi-first-pass-sub'].textContent,
    compactHint: hojeRoot._map['chat-compact-hint'].textContent,
    taskListHtml: hojeRoot._map['chat-task-list'].innerHTML,
    resolvedPayload,
  }};

  // 2. Planejar contract
  const planRoot = makeRoot([
    'sim-prompt-text', 'sim-batch-text', 'sim-parallel-count',
    'sim-pool-sel', 'sim-tier-sel', 'sim-project-sel', 'sim-ctx-sel',
    'sim-cat-sel', 'sim-complexity-sel', 'sim-exec-sel', 'sim-status-hint',
    'sim-result-box', 'archetype-guide-grid', 'bandit-ranking-body', 'guide-pareto-svg',
    'runway-tracks-list', 'runway-status-pill', 'runway-surplus-box',
  ], {{
    'sim-prompt-text': {{ value: 'Refatorar modulo auth' }},
    'sim-batch-text': {{ value: 'Prompt linha 1\\nPrompt linha 2' }},
    'sim-pool-sel': {{ value: 'claude_gpt' }},
    'sim-cat-sel': {{ value: 'code_refactor' }},
    'sim-complexity-sel': {{ value: 'auto' }},
    'sim-exec-sel': {{ value: 'auto' }},
  }});
  let lastSimPayload = null;
  const planGlobal = {{
    active_account_id: 'acc-1',
    accounts: [{{ id: 'acc-1', label: 'Conta 1' }}],
    live_quota: [{{
      account_id: 'acc-1',
      windows: [
        {{ pool: 'gemini', window_type: '5h', estimated_remaining_pct: 80 }},
        {{ pool: 'gemini', window_type: 'weekly', estimated_remaining_pct: 60 }},
        {{ pool: 'claude_gpt', window_type: '5h', estimated_remaining_pct: 40 }},
      ],
    }}],
    predictions: {{
      runway_by_pool: {{
        gemini: {{ hours_to_reset: 2.5, weekly_hours_to_reset: 84 }},
        claude_gpt: {{ hours_to_reset: 3.0 }},
      }},
    }},
    hierarchical_guide: {{
      task_categories: [{{
        category_key: 'code_refactor',
        category_label: 'Refatoração',
        recommended_model_id: 'gemini-4-neon-low',
        arm_samples: 12,
        estimated_quota_5h_per_unit_pct: 1.8,
        predicted_success_pct: 91,
        rankings: [{{
          model_id: 'gemini-4-neon-low',
          tier: 'T2',
          predicted_success_pct: 91,
          estimated_quota_5h_per_unit_pct: 1.8,
          avg_usd: 0.08,
          arm_samples: 12,
        }}],
      }}],
    }},
  }};
  const planCtx = {{
    root: planRoot,
    state: Object.assign({{ simMode: 'single', guideDetail: 'task', selectedArchetype: 'code_refactor' }}, planGlobal),
    transport: {{
      simulatePrompt: async (p) => {{
        lastSimPayload = p;
        if (p.mode === 'batch') {{
          return {{
            items: [{{ index: 0, recommended_model_id: 'gemini-4-neon-low', usd_p50: 0.05, quota_5h_p50: 1.2 }}],
            totals: {{ usd_p50: 0.05, quota_5h_p50: 1.2 }},
          }};
        }}
        return {{
          recommended_model_id: 'claude-sonnet-5',
          models: [{{
            model_id: 'claude-sonnet-5',
            pool: 'claude_gpt',
            tier: 'T2',
            quota_5h_p50: 5.0,
            quota_5h_p85: 8.0,
            predicted_success_pct: 73,
          }}],
        }};
      }},
    }},
  }};
  ns.viewsPlanejar.bind(planCtx);
  ns.viewsPlanejar.render(planCtx, planGlobal);
  const runBtn = makeEl('sim-run-free-btn');
  runBtn.closest = (s) => (s === '#sim-run-free-btn' || s === 'button' ? runBtn : null);
  await planRoot.dispatch('click', {{ target: runBtn }});
  const singleResultHtml = planRoot._map['sim-result-box'].innerHTML;
  const singlePayload = lastSimPayload;

  planCtx.state.simMode = 'batch';
  await planRoot.dispatch('click', {{ target: runBtn }});
  const batchResultHtml = planRoot._map['sim-result-box'].innerHTML;

  out.planejar = {{
    singlePayload,
    singleResultHtml,
    batchResultHtml,
    guideTbodyHtml: planRoot._map['bandit-ranking-body'].innerHTML,
    runwayTracksHtml: planRoot._map['runway-tracks-list'].innerHTML,
  }};

  // 3. Historico contract
  const histRoot = makeRoot([
    'hist-tbody', 'hist-table-sub', 'hist-errors-only',
  ], {{
    'hist-errors-only': {{ checked: true }},
  }});
  histRoot._map['hist-errors-only'].type = 'checkbox';
  let explorerParams = null;
  const histCtx = {{
    root: histRoot,
    state: {{ active_account_id: 'acc-1', accounts: [{{ id: 'acc-1', label: 'Conta 1' }}] }},
    transport: {{
      queryExplorer: async (p) => {{
        explorerParams = p;
        return {{
          groups: [{{
            group_key: 'g-1',
            prompt_title: 'Grupo Auth',
            models: ['gemini-4-neon-low', 'claude-sonnet-5'],
            quota_pct_5h: 2.3,
            total_usd: 0.25,
            tool_error_count: 1,
            user_correction_flag: 0,
          }}],
          tasks: [],
        }};
      }},
      queryLongTerm: async () => ({{}}),
    }},
  }};
  ns.viewsHistorico.bind(histCtx);
  // Trigger errorsOnly checkbox change
  await histRoot._map['hist-errors-only'].dispatch('change', {{ target: histRoot._map['hist-errors-only'] }});
  await new Promise((r) => setTimeout(r, 10));
  out.historico = {{
    explorerParams,
    tbodyHtml: histRoot._map['hist-tbody'].innerHTML,
  }};

  console.log(JSON.stringify(out));
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
        proc = subprocess.run(
            ["node", "-"],
            input=script,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Node script failed:\n{proc.stderr}")
        res = json.loads(proc.stdout.strip())

        # Hoje assertions
        self.assertIn("0 tarefas sem retrabalho", res["hoje"]["firstPassSub"])
        self.assertIn("~2 turnos antes de compactar", res["hoje"]["compactHint"])
        self.assertIn("-1.4%", res["hoje"]["taskListHtml"])
        self.assertIn("Corrigir bug no parser", res["hoje"]["taskListHtml"])
        self.assertIn("Com ajuste", res["hoje"]["taskListHtml"])
        self.assertEqual(
            res["hoje"]["resolvedPayload"],
            {
                "resolution": "early_reset",
                "account_id": "acc-1",
                "pool": "gemini",
                "window_type": "5h",
                "since_ts": "2026-12-06T10:00:00Z",
            },
        )

        # Planejar assertions
        self.assertEqual((res["planejar"]["singlePayload"].get("manual_override") or {}).get("category"), "code_refactor")
        self.assertIn("73%", res["planejar"]["singleResultHtml"])
        self.assertIn("35.0%", res["planejar"]["singleResultHtml"])  # 40% claude_gpt - 5% = 35.0%
        self.assertIn("Prompt linha 1", res["planejar"]["batchResultHtml"])
        self.assertIn("1.8%", res["planejar"]["guideTbodyHtml"])
        self.assertIn("91%", res["planejar"]["guideTbodyHtml"])
        self.assertIn("Claude/GPT 5h", res["planejar"]["runwayTracksHtml"])
        self.assertIn("left:50%", res["planejar"]["runwayTracksHtml"])

        # Historico assertions
        self.assertTrue(res["historico"]["explorerParams"].get("errors_only"))
        self.assertNotIn("only_errors", res["historico"]["explorerParams"])
        self.assertIn("+", res["historico"]["tbodyHtml"])  # joined models
        self.assertIn("-2.3%", res["historico"]["tbodyHtml"])
        self.assertIn("Com ajuste", res["historico"]["tbodyHtml"])

    def test_views_contas_ajustes_overlays_backend_contract(self) -> None:
        contas_src = (ROOT / "ui" / "src" / "views_contas.js").read_text(encoding="utf-8")
        ajustes_src = (ROOT / "ui" / "src" / "views_ajustes.js").read_text(encoding="utf-8")
        overlays_src = (ROOT / "ui" / "src" / "overlays.js").read_text(encoding="utf-8")

        # Contas contracts
        self.assertIn("primary_chat", contas_src)
        self.assertIn("timelineZoom", contas_src)

        # Ajustes contracts
        self.assertIn('<option value="alerts_only">', ajustes_src)
        self.assertNotIn('<option value="compact">', ajustes_src)
        for key in (
            "quotaLow",
            "contextCompact",
            "modelMismatch",
            "quotaAnomaly",
            "calibrationStale",
            "quotaRunwayRisk",
            "quotaSurplus",
            "contextForecast",
            "reworkLoopRisk",
        ):
            self.assertIn(key, ajustes_src)
        self.assertIn("llmRefiner", ajustes_src)
        self.assertIn("fallbackPrompt", ajustes_src)
        self.assertIn("ttl_expired", ajustes_src)

        # Overlays contracts
        self.assertIn("price_changes", overlays_src)
        self.assertIn("mark_read", overlays_src)
        self.assertIn("mark_all_read", overlays_src)
        self.assertIn("restore", overlays_src)


if __name__ == "__main__":
    unittest.main()
