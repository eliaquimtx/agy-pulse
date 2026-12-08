import json
import tempfile
import unittest
from pathlib import Path

from core import bandit, db, intent, pricing, queries, quota


class TestPhase3Features(unittest.TestCase):
    def test_auto_exhaustion_and_early_reset_vs_switch_anomaly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                err = quota.detect_quota_error_from_stop(
                    "error", "HTTP 429 RESOURCE_EXHAUSTED on gemini 5h quota", "gemini-4-neon-low"
                )
                self.assertEqual(err, {"pool": "gemini", "window_type": "5h"})

                r1 = quota.record_auto_exhaustion(
                    conn, "acc-1", "gemini", "5h", ts="2026-12-05T10:00:00Z"
                )
                self.assertTrue(r1["recorded"])
                # Deduplicated within 10 min
                r2 = quota.record_auto_exhaustion(
                    conn, "acc-1", "gemini", "5h", ts="2026-12-05T10:02:00Z"
                )
                self.assertFalse(r2["recorded"])

                # Task succeeds 5 minutes later while still on acc-1 -> triggers anomaly
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, "
                    "model_id, tier, task_archetype, usd_equivalent) "
                    "VALUES ('c1', 1, 'acc-1', '2026-12-05T10:04:00Z', '2026-12-05T10:05:00Z', "
                    "'gemini-4-neon-low', 'T2', 'code_edit', 0.50)"
                )
                conn.commit()
                anom = quota.detect_post_exhaustion_anomaly(conn, "acc-1")
                self.assertIsNotNone(anom)
                self.assertEqual(anom["suggested_action"], "switch_account")

                # Resolve as early_reset clears anomaly
                quota.resolve_quota_anomaly(conn, "acc-1", "early_reset", "gemini", "5h")
                self.assertIsNone(quota.detect_post_exhaustion_anomaly(conn, "acc-1"))
            finally:
                conn.close()

    def test_dual_quota_deltas_and_plan_shared_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                # Calibrate acc-1: 100% -> 80% over $10 USD = 2% per USD
                quota.record_snapshot(conn, "acc-1", "gemini", "5h", 1.0, "manual_calibration", ts="2026-12-05T08:00:00Z")
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, "
                    "model_id, tier, task_archetype, usd_equivalent) "
                    "VALUES ('c-q', 1, 'acc-1', '2026-12-05T08:30:00Z', '2026-12-05T08:35:00Z', "
                    "'gemini-4-neon-low', 'T2', 'code_edit', 10.0)"
                )
                conn.commit()
                quota.record_snapshot(conn, "acc-1", "gemini", "5h", 0.8, "manual_calibration", ts="2026-12-05T09:00:00Z")

                # Sibling account acc-2 (same plan_tier='pro') inherits shared calibration!
                deltas = quota.estimate_task_quota_deltas(conn, "acc-2", "gemini", 5.0)
                self.assertEqual(deltas["source"], "plan_shared_est")
                self.assertAlmostEqual(float(deltas["pct_5h"]), 10.0, places=1)
                self.assertGreater(float(deltas["pct_weekly"]), 0.0)

                matrix = pricing.load_matrix()
                bf = db.backfill_task_quota(conn, matrix)
                self.assertEqual(bf["updated"], 1)
                row = conn.execute("SELECT quota_pct_delta, extra_json FROM tasks WHERE id = 1").fetchone()
                self.assertGreater(float(row["quota_pct_delta"]), 0.0)
                self.assertIn("quota_pct_weekly_delta", json.loads(row["extra_json"]))
            finally:
                conn.close()

    def test_prompt_intent_classifier_and_cache_aware_live_advisory(self) -> None:
        feat_mixed = intent.extract_prompt_features(
            "Quero redesenhar a UI do painel em ui/dashboard.html e ao mesmo tempo implementar uma nova feature de filtros"
        )
        self.assertEqual(feat_mixed["session_mode"], "adhoc")
        self.assertTrue(feat_mixed["is_mixed_scope"])

        feat_plan = intent.extract_prompt_features(
            "Execute Block B (Tasks 4-5) of the Implementation Plan in core/bandit.py"
        )
        self.assertEqual(feat_plan["session_mode"], "planned")
        self.assertFalse(feat_plan["is_mixed_scope"])

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                cfg = {"lambdaProfile": "balanced", "proactiveNotificationMode": "strong_mismatch", "activeAccountId": "acc-1"}
                # Clean chat with T1 Neon High on simple ops -> warns overkill
                adv_clean = intent.evaluate_live_advisory(
                    conn, matrix, "gemini-4-neon-high", "git status e rodar pytest", 0, cfg
                )
                self.assertEqual(adv_clean["severity"], "overkill")
                self.assertTrue(adv_clean["should_notify"])

                # Warm chat (80k tokens) with same prompt -> protects KV cache!
                adv_warm = intent.evaluate_live_advisory(
                    conn, matrix, "gemini-4-neon-high", "git status e rodar pytest", 80_000, cfg
                )
                self.assertEqual(adv_warm["severity"], "keep_cache")
                self.assertFalse(adv_warm["should_notify"])
            finally:
                conn.close()

    def test_execution_signals_feedback_explorer_and_long_term_analytics(self) -> None:
        # Reward reflects execution failure and file thrashing
        succ_ok, _ = bandit.compute_task_reward(
            {"tool_error_count": 0, "user_correction_flag": 0, "extra_json": json.dumps({"exec_outcome": "pass", "file_thrash": 1})},
            1.0,
            0.35,
        )
        succ_bad, _ = bandit.compute_task_reward(
            {"tool_error_count": 0, "user_correction_flag": 0, "extra_json": json.dumps({"exec_outcome": "fail", "file_thrash": 5})},
            1.0,
            0.35,
        )
        self.assertGreater(succ_ok, succ_bad)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            settings_path = Path(tmp) / "s.json"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, project_name, inference_calls, tool_error_count, usd_equivalent, quota_pct_delta) "
                    "VALUES ('c-e', 1, 'acc-1', '2026-12-05T10:00:00Z', '2026-12-05T10:02:00Z', 120, "
                    "'claude-sonnet-5-5-medium', 'T2', 'debug', 'agy-pulse', 4, 2, 1.20, 3.0)"
                )
                conn.execute(
                    "INSERT INTO monthly_rollups(month_key, account_id, model_id, task_archetype, task_count, total_usd_equivalent, total_savings_usd, total_duration_sec) "
                    "VALUES ('2026-08', 'acc-1', 'gemini-4-neon-low', 'code_edit', 15, 3.5, 4.2, 3600)"
                )
                conn.commit()
            finally:
                conn.close()

            # Explorer filters by pool + errors_only
            exp = queries.query_tasks_explorer(
                {"period": "all", "pool": "claude_gpt", "errors_only": True},
                db_path=db_path,
            )
            self.assertEqual(exp["total"], 1)
            self.assertAlmostEqual(float(exp["rows"][0]["usd_per_turn"]), 0.30, places=3)

            # 1-click user feedback works
            fb = queries.handle_task_feedback({"task_id": exp["rows"][0]["id"], "rating": -1}, db_path=db_path)
            self.assertTrue(fb["ok"])

            # Long-term merges raw + monthly_rollups
            lt = queries.get_long_term_analytics({"horizon": "all"}, db_path=db_path)
            month_keys = [m["month_key"] for m in lt["months"]]
            self.assertIn("2026-08", month_keys)
            self.assertIn("2026-12", month_keys)

            # Routing profile for skills
            prof = queries.get_routing_profile({"project_name": "agy-pulse"}, db_path=db_path, settings_path=settings_path)
            self.assertIn("code_edit", prof["by_archetype"])
            self.assertEqual(prof["project_insights"]["tasks"], 1)

            # Matrix health doesn't false-alarm for historical sunset models
            matrix = pricing.load_matrix()
            health = pricing.check_matrix_health(matrix, today_iso="2026-12-06")
            self.assertFalse(health["needs_attention"])

    def test_query_tasks_explorer_imports_sqlite3_selects_step_category_and_paginates_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            settings_path = Path(tmp) / "settings.json"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO sessions(conversation_id, account_id, project_name, last_active_at, is_subagent) "
                    "VALUES ('c-pg', 'acc-1', 'proj', '2026-12-06T12:00:00Z', 0)"
                )
                for rseq in (1, 2, 3):
                    conn.execute(
                        "INSERT INTO checklist_steps(conversation_id, root_task_seq, step_order, title, normalized_title, step_category, status, first_seen_at, last_updated_at) "
                        "VALUES ('c-pg', ?, 0, 'Passo generico', 'passo generico', 'db_schema', 'done', '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z')",
                        (rseq,),
                    )
                    cs_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, root_task_seq, checklist_step_id, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, inference_calls, usd_equivalent) "
                        "VALUES ('c-pg', ?, ?, ?, 'acc-1', '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'code_edit', 2, 0.20)",
                        (rseq, rseq, cs_id),
                    )
                conn.commit()
            finally:
                conn.close()

            page = queries.query_tasks_explorer({"limit": 1, "offset": 1}, db_path=db_path)
            self.assertEqual(len(page["groups"]), 1)
            self.assertEqual(page["groups"][0]["checklist_steps"][0]["step_category"], "db_schema")

    def test_chat_state_includes_subagent_usd_and_prediction_overview_skips_subagents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            settings_path = Path(tmp) / "settings.json"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO sessions(conversation_id, account_id, project_name, last_active_at, is_subagent) "
                    "VALUES ('c-main', 'acc-1', 'proj', '2026-12-06T12:00:00Z', 0)"
                )
                conn.execute(
                    "INSERT INTO sessions(conversation_id, account_id, project_name, last_active_at, is_subagent) "
                    "VALUES ('c-child', 'acc-1', 'proj', '2026-12-06T12:05:00Z', 1)"
                )
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, inference_calls, usd_equivalent, subagent_usd_equivalent) "
                    "VALUES ('c-main', 1, 'acc-1', '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'code_edit', 2, 0.50, 0.35)"
                )
                conn.commit()
            finally:
                conn.close()

            cs = queries.get_chat_state(conversation_id="c-main", db_path=db_path, settings_path=settings_path)
            self.assertAlmostEqual(float(cs["totals"]["total_usd_equivalent"]), 0.85, places=4)

            ov = queries.get_prediction_overview({}, db_path=db_path, settings_path=settings_path)
            self.assertEqual(ov["chat_behavior"]["conversation_id"], "c-main")

    def test_total_savings_quota_pct_5h_not_clamped_at_100(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            settings_path = Path(tmp) / "settings.json"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO sessions(conversation_id, account_id, project_name, last_active_at, is_subagent) "
                    "VALUES ('c-sav', 'acc-1', 'proj', '2026-12-06T12:00:00Z', 0)"
                )
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, inference_calls, usd_equivalent, savings_usd_vs_baseline) "
                    "VALUES ('c-sav', 1, 'acc-1', '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'code_edit', 2, 1.00, 250.00)"
                )
                conn.commit()
            finally:
                conn.close()

            g = queries.get_global_state(db_path=db_path, settings_path=settings_path)
            self.assertGreater(float(g["kpis"]["total_savings_quota_pct_5h"]), 100.0)


if __name__ == "__main__":
    unittest.main()
