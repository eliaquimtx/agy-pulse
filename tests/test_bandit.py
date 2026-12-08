import tempfile
import unittest
from pathlib import Path

from core import bandit, db, pricing


class TestBanditRecommendation(unittest.TestCase):
    def test_falls_back_to_matrix_prior_under_25_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                rec = bandit.recommend_model(conn, "debug", 40_000, matrix, min_tasks=25)
                self.assertEqual(rec["mode"], "prior")
                self.assertEqual(rec["recommended_tier"], "T2")
            finally:
                conn.close()

    def test_bandit_prefers_high_success_cheaper_model_and_inherits_tier_cold_start(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                # Insert 20 clean Neon Low ($0.08) + 10 clean Neon High ($0.32) debug tasks
                for i in range(20):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:02:00Z', 120, 'gemini-4-neon-low', 'T2', 'debug', 50000, 0, 0, 0.08)",
                        (i,),
                    )
                for i in range(20, 30):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:02:00Z', 120, 'gemini-4-neon-high', 'T1', 'debug', 50000, 0, 0, 0.32)",
                        (i,),
                    )
                conn.commit()
                updated = bandit.update_bandit_state(conn, matrix)
                self.assertGreaterEqual(updated, 2)

                rec = bandit.recommend_model(
                    conn,
                    "debug",
                    50_000,
                    matrix,
                    lambda_profile="balanced",
                    min_tasks=25,
                    rng_seed=42,
                )
                self.assertEqual(rec["mode"], "bandit")
                self.assertEqual(rec["recommended_model_id"], "gemini-4-neon-low")
                self.assertGreater(float(rec["estimated_savings_pct"]), 50.0)
                # Active T2 sibling (e.g. gemini-4-neon-medium) has < 10 tasks -> cold_start_candidate
                self.assertIsNotNone(rec["cold_start_candidate"])
            finally:
                conn.close()

    def test_excludes_subagent_sessions_and_never_recommends_sunset_or_dominated(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                # Mark subagent session
                conn.execute(
                    "INSERT INTO sessions(conversation_id, is_subagent, account_id, last_active_at) "
                    "VALUES ('sub-1', 1, 'acc-1', '2026-12-03T10:00:00Z')"
                )
                # Insert 30 subagent tasks (must be ignored -> stays in prior mode)
                for i in range(30):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('sub-1', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:01:00Z', 60, 'gemini-4-argon-low', 'T2', 'debug', 40000, 0, 0, 0.01)",
                        (i,),
                    )
                conn.commit()
                self.assertEqual(bandit.update_bandit_state(conn, matrix), 0)
                rec_sub = bandit.recommend_model(conn, "debug", 40_000, matrix, min_tasks=25)
                self.assertEqual(rec_sub["mode"], "prior")

                # Insert 25 primary tasks with sunset/dominated models + 5 with active model
                conn.execute(
                    "INSERT INTO sessions(conversation_id, is_subagent, account_id, last_active_at) "
                    "VALUES ('main-1', 0, 'acc-1', '2026-12-03T11:00:00Z')"
                )
                for i in range(25):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('main-1', ?, 'acc-1', '2026-12-03T11:00:00Z', '2026-12-03T11:01:00Z', 60, 'gemini-4-argon-low', 'T2', 'debug', 40000, 0, 0, 0.01)",
                        (i,),
                    )
                for i in range(25, 30):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('main-1', ?, 'acc-1', '2026-12-03T11:00:00Z', '2026-12-03T11:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'debug', 40000, 0, 0, 0.08)",
                        (i,),
                    )
                conn.commit()
                bandit.update_bandit_state(conn, matrix)
                rec = bandit.recommend_model(
                    conn, "debug", 40_000, matrix, min_tasks=25, rng_seed=7
                )
                self.assertEqual(rec["mode"], "bandit")
                self.assertEqual(rec["recommended_model_id"], "gemini-4-neon-low")
                self.assertNotEqual(rec["recommended_model_id"], "gemini-4-argon-low")
            finally:
                conn.close()

    def test_unpriced_model_excluded_and_bandit_auto_refreshes_on_new_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                # 20 unpriced unknown model tasks ($0.00) + 10 active gemini-4-neon-low tasks ($0.08)
                for i in range(20):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-u', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:01:00Z', 60, 'unknown-free-model', 'unknown', 'chat', 40000, 0, 0, 0.0)",
                        (i,),
                    )
                for i in range(20, 30):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-u', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'chat', 40000, 0, 0, 0.08)",
                        (i,),
                    )
                conn.commit()

                rec1 = bandit.recommend_model(
                    conn, "chat", 40_000, matrix, min_tasks=25, rng_seed=11
                )
                self.assertEqual(rec1["mode"], "bandit")
                self.assertEqual(rec1["recommended_model_id"], "gemini-4-neon-low")

                # Add 20 newer clean cheaper active tasks WITHOUT calling update_bandit_state manually
                for i in range(30, 50):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-u', ?, 'acc-1', '2026-12-05T10:00:00Z', '2026-12-05T10:01:00Z', 60, 'gemini-4-hydrogen-low', 'T3', 'chat', 40000, 0, 0, 0.02)",
                        (i,),
                    )
                conn.commit()

                rec2 = bandit.recommend_model(
                    conn, "chat", 40_000, matrix, min_tasks=25, rng_seed=11
                )
                self.assertEqual(rec2["mode"], "bandit")
                self.assertEqual(rec2["observed_tasks"], 50)
                self.assertEqual(rec2["recommended_model_id"], "gemini-4-hydrogen-low")
            finally:
                conn.close()

    def test_cost_normalized_per_turn_prevents_large_task_bias(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                # 20 multi-turn Neon Low tasks: $2.00 total across 20 turns ($0.10/turn)
                for i in range(20):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, inference_calls, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-t', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:05:00Z', 300, 'gemini-4-neon-low', 'T2', 'code_edit', 50000, 20, 0, 0, 2.00)",
                        (i,),
                    )
                # 10 single-turn Neon High tasks: $0.80 total across 1 turn ($0.80/turn — 8x pricier per turn!)
                for i in range(20, 30):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, inference_calls, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-t', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:01:00Z', 60, 'gemini-4-neon-high', 'T1', 'code_edit', 50000, 1, 0, 0, 0.80)",
                        (i,),
                    )
                conn.commit()
                rec = bandit.recommend_model(
                    conn, "code_edit", 50_000, matrix, min_tasks=25, rng_seed=42
                )
                self.assertEqual(rec["mode"], "bandit")
                self.assertEqual(rec["recommended_model_id"], "gemini-4-neon-low")
                self.assertGreater(float(rec["estimated_savings_pct"]), 70.0)
            finally:
                conn.close()

    def test_context_bucket_shrinkage_applies_to_alpha_beta_not_only_cost(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                # 12 successes in small context (20k)
                for i in range(12):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, inference_calls, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-ctx', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'code_edit', 20000, 3, 0, 0, 0.20)",
                        (i,),
                    )
                # 12 failures in large context (180k)
                for i in range(12, 24):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, context_after_tokens, inference_calls, tool_error_count, user_correction_flag, usd_equivalent) "
                        "VALUES ('c-ctx', ?, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'code_edit', 180000, 3, 5, 1, 0.40)",
                        (i,),
                    )
                conn.commit()
                bandit.update_bandit_state(conn, matrix)
                small_arms = bandit._load_arms_for_query(conn, "code_edit", bandit.context_bucket_for_tokens(20_000))
                large_arms = bandit._load_arms_for_query(conn, "code_edit", bandit.context_bucket_for_tokens(180_000))
                s_arm = next(a for a in small_arms if a["model_id"] == "gemini-4-neon-low")
                l_arm = next(a for a in large_arms if a["model_id"] == "gemini-4-neon-low")
                s_mean = float(s_arm["alpha"]) / (float(s_arm["alpha"]) + float(s_arm["beta"]))
                l_mean = float(l_arm["alpha"]) / (float(l_arm["alpha"]) + float(l_arm["beta"]))
                self.assertGreater(s_mean - l_mean, 0.20)
            finally:
                conn.close()

    def test_update_bandit_state_selects_prompt_preview_for_l1_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                matrix = pricing.load_matrix()
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, task_category, prompt_preview, context_after_tokens, inference_calls, tool_error_count, user_correction_flag, usd_equivalent) "
                    "VALUES ('c-pp', 1, 'acc-1', '2026-12-03T10:00:00Z', '2026-12-03T10:01:00Z', 60, 'gemini-4-neon-low', 'T2', 'code_edit', '', "
                    "'Criar migration SQL com tabela de pedidos e RLS no banco', 30000, 2, 0, 0, 0.15)"
                )
                conn.commit()
                bandit.update_bandit_state(conn, matrix)
                row = conn.execute(
                    "SELECT scope_key FROM bandit_hierarchy_state WHERE scope_level = 'task_category' AND model_id = 'gemini-4-neon-low'"
                ).fetchone()
                self.assertIsNotNone(row)
                self.assertEqual(row["scope_key"], "db_schema")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
