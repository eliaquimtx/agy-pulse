import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

from core import db

_ROOT = Path(__file__).resolve().parent.parent
_SERVER_PATH = _ROOT / "mcp" / "server.py"
_UI_DIR = _ROOT / "ui"
_EXTERNAL_URL_RE = re.compile(r"""(?:src|href)\s*=\s*["']https?://""", re.IGNORECASE)


def _load_server_module():
    spec = importlib.util.spec_from_file_location("agy_pulse_mcp_server_p2", _SERVER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestPhase2UiIntegration(unittest.TestCase):
    def test_get_recommendation_returns_bandit_mode_after_25_tasks(self) -> None:
        srv = _load_server_module()
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            settings_path = Path(tmp) / "settings.json"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                for i in range(20):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-p2', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:02:00Z', 120, 'gemini-4-neon-low', 'T2', 'debug', 45000, 0, 0, 0.08)",
                        (i,),
                    )
                for i in range(20, 30):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-p2', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:02:00Z', 120, 'gemini-4-neon-high', 'T1', 'debug', 45000, 0, 0, 0.32)",
                        (i,),
                    )
                conn.commit()
            finally:
                conn.close()

            rec = srv.get_recommendation(
                task_archetype="debug",
                context_tokens=45_000,
                db_path=db_path,
                settings_path=settings_path,
            )
            self.assertEqual(rec["mode"], "bandit")
            self.assertIn("evidence_summary", rec)
            self.assertTrue(rec["evidence_summary"])
            self.assertIn("cold_start_candidate", rec)
            self.assertIn("estimated_savings_pct", rec)
            self.assertIn("rankings", rec)
            self.assertGreaterEqual(len(rec["rankings"]), 1)
            self.assertTrue(rec["recommended_model"])
            if rec["cold_start_candidate"]:
                self.assertFalse(
                    str(rec["cold_start_candidate"]).startswith(("gemini-2.", "gemini-3.")),
                    "cold_start_candidate must not suggest legacy generation",
                )

    def test_dashboard_hud_and_aux_have_bandit_evidence_and_price_sync_modal_without_external_assets(
        self,
    ) -> None:
        dash_html = (_UI_DIR / "dashboard.html").read_text(encoding="utf-8")
        pulse_js = (_UI_DIR / "pulse_app.js").read_text(encoding="utf-8")
        hud_html = (_UI_DIR / "hud.html").read_text(encoding="utf-8")
        aux_html = (_UI_DIR / "aux_pane.html").read_text(encoding="utf-8")

        for name, content in (
            ("dashboard.html", dash_html),
            ("pulse_app.js", pulse_js),
            ("hud.html", hud_html),
            ("aux_pane.html", aux_html),
        ):
            self.assertIsNone(
                _EXTERNAL_URL_RE.search(content),
                f"{name} must not load external scripts or stylesheets",
            )

        # Unified containers rendered by pulse_app.js (inlined in dashboard.html, loaded by aux_pane.html)
        for name, content in (("dashboard.html", dash_html), ("pulse_app.js", pulse_js)):
            self.assertIn("bandit-evidence", content, f"{name} missing bandit-evidence")
            self.assertIn("recommendations-hub", content, f"{name} missing recommendations-hub")
            self.assertIn("live-quota-grid", content, f"{name} missing live-quota-grid")
            self.assertIn("price-sync-modal", content, f"{name} missing price-sync-modal")
            self.assertIn("app_preview_price_sync", content, f"{name} missing app_preview_price_sync")
            self.assertIn("app_apply_price_sync", content, f"{name} missing app_apply_price_sync")

        self.assertIn("pulse_app.js", aux_html)
        self.assertIn("bandit-evidence", hud_html)
        self.assertIn("ess-quotas", hud_html)

    def test_model_matrix_subtab_ajustes_shortcut_and_dual_transport(self) -> None:
        src_dir = _UI_DIR / "src"
        planejar_js = (src_dir / "views_planejar.js").read_text(encoding="utf-8")
        ajustes_js = (src_dir / "views_ajustes.js").read_text(encoding="utf-8")
        transport_js = (src_dir / "transport.js").read_text(encoding="utf-8")

        for token in (
            'data-planejar-sub="matrix"',
            'data-planejar-panel="matrix"',
            "matrix-ai-refresh-btn",
            "matrix-refresh-prompt-box",
            "matrix-reset-btn",
            "matrix-tiers-grid",
            "matrix-models-tbody",
        ):
            self.assertIn(token, planejar_js, f"views_planejar.js missing {token}")

        self.assertIn("set-open-matrix", ajustes_js)
        self.assertIn("planejar", ajustes_js)
        self.assertIn("matrix", ajustes_js)

        self.assertIn("app_get_model_matrix", transport_js)
        self.assertIn("app_reset_model_matrix", transport_js)
        self.assertIn("/api/model-matrix", transport_js)
        self.assertIn("/api/model-matrix/reset", transport_js)
        self.assertGreaterEqual(
            transport_js.count("getModelMatrix:"),
            2,
            "getModelMatrix must be exposed in both MCP and HTTP transports",
        )
        self.assertGreaterEqual(
            transport_js.count("resetModelMatrix:"),
            2,
            "resetModelMatrix must be exposed in both MCP and HTTP transports",
        )


if __name__ == "__main__":
    unittest.main()
