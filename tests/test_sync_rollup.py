import json
import shutil
import tempfile
import unittest
from pathlib import Path

from core import db, pricing, queries


class TestSyncAndRollup(unittest.TestCase):
    def test_fetch_genai_prices_diff_and_apply_without_premature_mutation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src_matrix = (
                Path(__file__).resolve().parent.parent
                / "skills"
                / "model-cost-router"
                / "references"
                / "model-matrix.json"
            )
            tmp_matrix = Path(tmp) / "model-matrix.json"
            shutil.copyfile(src_matrix, tmp_matrix)

            original_text = tmp_matrix.read_text(encoding="utf-8")
            matrix = pricing.load_matrix(matrix_json_path=tmp_matrix)

            mock_payload = [
                {
                    "id": "google",
                    "models": [
                        {
                            "id": "gemini-4-neon",
                            "name": "Gemini 4 Neon",
                            "context_window": 1_000_000,
                            "prices": {
                                "input_mtok": 2.0,
                                "cache_read_mtok": 0.10,
                                "output_mtok": 10.0,
                            },
                        },
                        {
                            "id": "gemini-4.5-pro",
                            "name": "Gemini 4.5 Pro",
                            "context_window": 2_000_000,
                            "prices": {
                                "input_mtok": 2.5,
                                "cache_read_mtok": 0.125,
                                "output_mtok": 12.5,
                            },
                        },
                        {
                            "id": "gemini-4-hydrogen",
                            "name": "Gemini 4 Hydrogen",
                            "context_window": 1_000_000,
                            "prices": {
                                "input_mtok": 1.5,
                                "cache_read_mtok": 0.075,
                                "output_mtok": 7.5,
                            },
                        },
                    ],
                }
            ]

            diff = pricing.fetch_genai_prices_diff(matrix, raw_payload=mock_payload)

            # Must detect both newly added Gemini model and price drop
            added_ids = {item["model_id"] for item in diff["added"]}
            changed_ids = {item["model_id"] for item in diff["price_changes"]}
            self.assertIn("gemini-4.5-pro", added_ids)
            self.assertIn("gemini-4-neon-low", changed_ids)
            self.assertGreaterEqual(int(diff["unchanged_count"]), 1)

            # File must NOT be mutated before apply_price_updates
            self.assertEqual(tmp_matrix.read_text(encoding="utf-8"), original_text)

            # Apply both the added model and the price drop for gemini-4-neon-low
            updates = [
                next(item for item in diff["added"] if item["model_id"] == "gemini-4.5-pro"),
                next(
                    item
                    for item in diff["price_changes"]
                    if item["model_id"] == "gemini-4-neon-low"
                ),
            ]
            res = pricing.apply_price_updates(tmp_matrix, updates)
            self.assertEqual(res["applied_count"], 2)
            self.assertEqual(res["added_count"], 1)
            self.assertEqual(res["updated_count"], 1)

            reloaded = json.loads(tmp_matrix.read_text(encoding="utf-8"))
            self.assertIn("gemini-4.5-pro", reloaded["models"])
            self.assertEqual(reloaded["models"]["gemini-4-neon-low"]["input_per_1m"], 2.0)
            self.assertEqual(reloaded["models"]["gemini-4-neon-low"]["output_per_1m"], 10.0)

    def test_run_90d_rollup_aggregates_old_preserves_recent_excludes_subagent_and_is_idempotent(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                # Primary session and subagent session
                conn.execute(
                    "INSERT INTO sessions(conversation_id, is_subagent, account_id, last_active_at) "
                    "VALUES ('c-old', 0, 'acc-1', '2026-08-01T10:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO sessions(conversation_id, is_subagent, account_id, last_active_at) "
                    "VALUES ('c-sub', 1, 'acc-1', '2026-08-01T10:00:00Z')"
                )
                conn.execute(
                    "INSERT INTO sessions(conversation_id, is_subagent, account_id, last_active_at) "
                    "VALUES ('c-new', 0, 'acc-1', '2026-12-01T10:00:00Z')"
                )

                # Two old primary tasks (> 90d before 2026-09-05)
                for seq in (1, 2):
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                        "model_id, tier, task_archetype, input_tokens, cache_read_tokens, output_tokens, usd_equivalent, savings_usd_vs_baseline) "
                        "VALUES ('c-old', ?, 'acc-1', '2026-08-10T10:00:00Z', '2026-08-10T10:02:00Z', 120.0, "
                        "'gemini-4-neon-low', 'T2', 'debug', 1000, 500, 200, 0.10, 0.05)",
                        (seq,),
                    )
                    conn.execute(
                        "INSERT INTO steps_rollup(conversation_id, task_seq, step_index, ts, model_id) "
                        "VALUES ('c-old', ?, 1, '2026-08-10T10:01:00Z', 'gemini-4-neon-low')",
                        (seq,),
                    )

                # One old subagent task (must NOT be counted in monthly_rollups)
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, input_tokens, cache_read_tokens, output_tokens, usd_equivalent, savings_usd_vs_baseline) "
                    "VALUES ('c-sub', 1, 'acc-1', '2026-08-10T10:00:00Z', '2026-08-10T10:01:00Z', 60.0, "
                    "'gemini-4-neon-low', 'T2', 'debug', 9999, 0, 999, 9.99, 0.0)"
                )

                # One recent primary task (<= 90d)
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, "
                    "model_id, tier, task_archetype, input_tokens, cache_read_tokens, output_tokens, usd_equivalent, savings_usd_vs_baseline) "
                    "VALUES ('c-new', 1, 'acc-1', '2026-12-01T10:00:00Z', '2026-12-01T10:03:00Z', 180.0, "
                    "'gemini-4-neon-low', 'T2', 'debug', 2000, 1000, 400, 0.20, 0.10)"
                )
                conn.execute(
                    "INSERT INTO steps_rollup(conversation_id, task_seq, step_index, ts, model_id) "
                    "VALUES ('c-new', 1, 1, '2026-12-01T10:01:00Z', 'gemini-4-neon-low')"
                )
                conn.commit()

                cutoff = "2026-09-05T00:00:00Z"
                first = db.run_90d_rollup(conn, cutoff)
                self.assertEqual(first["rolled_up_tasks"], 2)
                self.assertEqual(first["pruned_steps"], 2)
                self.assertEqual(first["pruned_subagent_tasks"], 1)

                # Recent task + step preserved
                rem_tasks = conn.execute("SELECT conversation_id FROM tasks").fetchall()
                self.assertEqual([r["conversation_id"] for r in rem_tasks], ["c-new"])
                rem_steps = conn.execute("SELECT conversation_id FROM steps_rollup").fetchall()
                self.assertEqual([r["conversation_id"] for r in rem_steps], ["c-new"])

                # Monthly rollup has exact aggregate of the 2 primary tasks (subagent excluded)
                rollup = conn.execute(
                    "SELECT * FROM monthly_rollups WHERE month_key = '2026-08'"
                ).fetchone()
                self.assertIsNotNone(rollup)
                self.assertEqual(rollup["task_count"], 2)
                self.assertEqual(rollup["total_input_tokens"], 2000)
                self.assertAlmostEqual(float(rollup["total_usd_equivalent"]), 0.20, places=6)

                # Idempotency: second run changes nothing
                second = db.run_90d_rollup(conn, cutoff)
                self.assertEqual(second["rolled_up_tasks"], 0)
                self.assertEqual(second["pruned_steps"], 0)
                rollup_after = conn.execute(
                    "SELECT task_count, total_usd_equivalent FROM monthly_rollups WHERE month_key = '2026-08'"
                ).fetchone()
                self.assertEqual(rollup_after["task_count"], 2)
                self.assertAlmostEqual(float(rollup_after["total_usd_equivalent"]), 0.20, places=6)

                # Global KPIs must preserve lifetime totals across raw tasks + monthly_rollups
                gstate = queries.get_global_state(db_path=db_path, settings_path=Path(tmp) / "s.json")
                self.assertEqual(gstate["kpis"]["total_tasks"], 3)
                self.assertAlmostEqual(float(gstate["kpis"]["total_usd_equivalent"]), 0.40, places=6)
            finally:
                conn.close()

    def test_run_90d_rollup_prunes_auxiliary_tables(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                old_ts = "2026-07-01T10:00:00Z"
                new_ts = "2026-12-01T10:00:00Z"
                cutoff = "2026-09-05T00:00:00Z"

                conn.execute(
                    "INSERT INTO prediction_runs(created_at, conversation_id, task_seq) VALUES (?, 'c-old', 1)",
                    (old_ts,),
                )
                conn.execute(
                    "INSERT INTO prediction_runs(created_at, conversation_id, task_seq) VALUES (?, 'c-new', 1)",
                    (new_ts,),
                )
                conn.execute(
                    "INSERT INTO task_refined_labels(conversation_id, task_seq, refined_category, refined_archetype, updated_at) "
                    "VALUES ('c-old', 1, 'debug', 'debug', ?)",
                    (old_ts,),
                )
                conn.execute(
                    "INSERT INTO task_refined_labels(conversation_id, task_seq, refined_category, refined_archetype, updated_at) "
                    "VALUES ('c-new', 1, 'debug', 'debug', ?)",
                    (new_ts,),
                )
                conn.execute(
                    "INSERT INTO checklist_steps(conversation_id, root_task_seq, title, normalized_title, first_seen_at, last_updated_at) "
                    "VALUES ('c-old', 1, 'Old', 'old', ?, ?)",
                    (old_ts, old_ts),
                )
                conn.execute(
                    "INSERT INTO checklist_steps(conversation_id, root_task_seq, title, normalized_title, first_seen_at, last_updated_at) "
                    "VALUES ('c-new', 1, 'New', 'new', ?, ?)",
                    (new_ts, new_ts),
                )
                conn.execute(
                    "INSERT INTO hierarchical_feedback(scope_level, conversation_id, root_task_seq, checklist_step_id, rating, updated_at) "
                    "VALUES ('task', 'c-old', 1, 0, 1, ?)",
                    (old_ts,),
                )
                conn.execute(
                    "INSERT INTO hierarchical_feedback(scope_level, conversation_id, root_task_seq, checklist_step_id, rating, updated_at) "
                    "VALUES ('task', 'c-new', 1, 0, 1, ?)",
                    (new_ts,),
                )
                conn.commit()

                res = db.run_90d_rollup(conn, cutoff)
                self.assertEqual(res.get("pruned_prediction_runs"), 1)
                self.assertEqual(res.get("pruned_refined_labels"), 1)
                self.assertEqual(res.get("pruned_checklist_steps"), 1)
                self.assertEqual(res.get("pruned_hierarchical_feedback"), 1)

                for tbl in (
                    "prediction_runs",
                    "task_refined_labels",
                    "checklist_steps",
                    "hierarchical_feedback",
                ):
                    rows = conn.execute(f"SELECT conversation_id FROM {tbl}").fetchall()
                    self.assertEqual([r["conversation_id"] for r in rows], ["c-new"], f"table={tbl}")
            finally:
                conn.close()

    def test_handle_apply_price_sync_ignores_untrusted_payload_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            src_matrix = (
                Path(__file__).resolve().parent.parent
                / "skills"
                / "model-cost-router"
                / "references"
                / "model-matrix.json"
            )
            allowed_matrix = Path(tmp) / "allowed-matrix.json"
            victim_file = Path(tmp) / "victim.json"
            shutil.copyfile(src_matrix, allowed_matrix)
            victim_file.write_text('{"untouched": true}', encoding="utf-8")

            queries.handle_apply_price_sync(
                {
                    "matrix_json_path": str(victim_file),
                    "updates": [
                        {
                            "model_id": "gemini-4-neon-low",
                            "input_per_1m": 2.5,
                            "cached_per_1m": 0.12,
                            "output_per_1m": 12.0,
                        }
                    ],
                },
                matrix_json_path=allowed_matrix,
            )
            self.assertEqual(victim_file.read_text(encoding="utf-8"), '{"untouched": true}')
            updated = json.loads(allowed_matrix.read_text(encoding="utf-8"))
            self.assertEqual(updated["models"]["gemini-4-neon-low"]["input_per_1m"], 2.5)


if __name__ == "__main__":
    unittest.main()
