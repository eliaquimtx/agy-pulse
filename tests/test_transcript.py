import json
import tempfile
import unittest
from pathlib import Path

from core import db, pricing, queries, transcript


class TestTranscriptIngest(unittest.TestCase):
    def test_partial_jsonl_line_preserves_offset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "transcript.jsonl"
            line1 = (
                json.dumps(
                    {
                        "step_index": 0,
                        "type": "USER_INPUT",
                        "created_at": "2026-12-03T10:00:00Z",
                    }
                )
                + "\n"
            )
            partial = '{"step_index": 1, "type": "PLANNER_RESPO'
            p.write_text(line1 + partial, encoding="utf-8", newline="\n")
            events, new_offset = transcript.read_new_events(p, 0)
            self.assertEqual(len(events), 1)
            self.assertEqual(new_offset, len(line1.encode("utf-8")))

    def test_subagent_dedup_and_popup_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            matrix = pricing.load_matrix()
            child_tr = Path(tmp) / "child.jsonl"
            child_tr.write_text(
                json.dumps(
                    {
                        "step_index": 0,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-hydrogen-low",
                        "input_tokens": 10000,
                        "cache_read_tokens": 0,
                        "output_tokens": 500,
                        "created_at": "2026-12-03T10:00:05Z",
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            parent_tr = Path(tmp) / "parent.jsonl"
            parent_lines = [
                {
                    "step_index": 0,
                    "type": "USER_INPUT",
                    "created_at": "2026-12-03T10:00:00Z",
                },
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-neon-low",
                    "input_tokens": 20000,
                    "cache_read_tokens": 10000,
                    "output_tokens": 1000,
                    "created_at": "2026-12-03T10:00:02Z",
                    "tool_calls": [{"name": "invoke_subagent"}],
                },
                {
                    "step_index": 2,
                    "type": "GENERIC",
                    "created_at": "2026-12-03T10:00:03Z",
                    "content": json.dumps(
                        {
                            "conversationId": "child-uuid-1",
                            "logAbsoluteUri": child_tr.as_uri(),
                        }
                    ),
                },
            ]
            parent_tr.write_text(
                "\n".join(json.dumps(x) for x in parent_lines) + "\n",
                encoding="utf-8",
            )
            summary = transcript.ingest_delta(
                conn,
                "parent-uuid-1",
                parent_tr,
                matrix,
                "gemini-4-neon-high",
                "acc-1",
                "proj",
                finalize_task=True,
            )
            self.assertEqual(summary["subagent_count"], 1)
            self.assertGreater(summary["subagent_usd_equivalent"], 0.0)
            # Mark child ingest too — must remain is_subagent=1 and not hijack primary focus
            transcript.ingest_delta(
                conn,
                "child-uuid-1",
                child_tr,
                matrix,
                "gemini-4-neon-high",
                "acc-1",
                "proj",
                finalize_task=True,
            )
            self.assertEqual(
                transcript.get_latest_primary_conversation_id(conn),
                "parent-uuid-1",
            )
            conn.close()
            # Global KPIs must NOT double-count child subagent as a separate task or double-sum its USD
            gstate = queries.get_global_state(db_path=db_path)
            self.assertEqual(gstate["kpis"]["total_tasks"], 1)
            self.assertAlmostEqual(
                gstate["kpis"]["total_usd_equivalent"],
                float(summary["usd_equivalent"]) + float(summary["subagent_usd_equivalent"]),
                places=5,
            )

    def test_archetype_classification_and_cache_miss_detection(self) -> None:
        self.assertEqual(
            transcript.classify_archetype({"read_file": 4, "search_web": 2}, 0),
            "research",
        )
        self.assertEqual(
            transcript.classify_archetype({"edit_file": 3, "run_command": 2}, 2),
            "debug",
        )
        self.assertEqual(
            transcript.classify_archetype({"edit_file": 5}, 0), "refactor"
        )

    def test_multi_turn_backfill_splits_on_user_input_and_clamps_idle_duration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            matrix = pricing.load_matrix()
            tr = Path(tmp) / "multi.jsonl"
            events = [
                {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-01T10:00:00Z"},
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-hydrogen-low",
                    "input_tokens": 100_000,
                    "cache_read_tokens": 0,
                    "output_tokens": 10_000,
                    "created_at": "2026-12-01T10:01:00Z",
                },
                # 24 hours later, new user turn on a different model
                {"step_index": 2, "type": "USER_INPUT", "created_at": "2026-12-02T10:00:00Z"},
                {
                    "step_index": 3,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-neon-high",
                    "input_tokens": 100_000,
                    "cache_read_tokens": 0,
                    "output_tokens": 10_000,
                    "created_at": "2026-12-02T10:02:00Z",
                },
            ]
            tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
            transcript.ingest_delta(
                conn, "conv-multi", tr, matrix, "gemini-4-neon-high", "acc-1", "proj", finalize_task=True
            )
            rows = conn.execute(
                "SELECT task_seq, model_id, duration_sec, usd_equivalent, started_at, ended_at "
                "FROM tasks WHERE conversation_id = 'conv-multi' ORDER BY task_seq"
            ).fetchall()
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["model_id"], "gemini-4-hydrogen-low")
            self.assertAlmostEqual(float(rows[0]["duration_sec"]), 60.0, places=1)
            self.assertEqual(rows[0]["ended_at"], "2026-12-01T10:01:00Z")
            self.assertEqual(rows[1]["model_id"], "gemini-4-neon-high")
            self.assertAlmostEqual(float(rows[1]["duration_sec"]), 120.0, places=1)
            # Hydrogen cost (100k in=$0.15 + 10k out=$0.075 = $0.225) != Neon cost ($0.45)
            self.assertAlmostEqual(float(rows[0]["usd_equivalent"]), 0.225, places=4)
            self.assertAlmostEqual(float(rows[1]["usd_equivalent"]), 0.45, places=4)
            conn.close()

    def test_mixed_models_within_single_turn_are_priced_per_step(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            matrix = pricing.load_matrix()
            tr = Path(tmp) / "mixed.jsonl"
            events = [
                {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-03T10:00:00Z"},
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-hydrogen-low",
                    "input_tokens": 100_000,
                    "cache_read_tokens": 0,
                    "output_tokens": 10_000,
                    "created_at": "2026-12-03T10:00:30Z",
                },
                {
                    "step_index": 2,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-neon-high",
                    "input_tokens": 100_000,
                    "cache_read_tokens": 0,
                    "output_tokens": 10_000,
                    "created_at": "2026-12-03T10:01:00Z",
                },
            ]
            tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
            transcript.ingest_delta(
                conn, "conv-mixed", tr, matrix, "gemini-4-neon-high", "acc-1", "proj", finalize_task=True
            )
            row = conn.execute(
                "SELECT model_id, usd_equivalent FROM tasks WHERE conversation_id = 'conv-mixed'"
            ).fetchone()
            # Exact sum: $0.225 (hydrogen) + $0.45 (neon) = $0.675 (NOT 2 * $0.45 = $0.90)
            self.assertAlmostEqual(float(row["usd_equivalent"]), 0.675, places=4)
            self.assertEqual(row["model_id"], "gemini-4-neon-high")
            conn.close()

    def test_reconcile_from_transcripts_rebuilds_cleanly_and_keeps_snapshots(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            brain_dir = Path(tmp) / "brain"
            conv_log = brain_dir / "conv-r1" / ".system_generated" / "logs" / "transcript.jsonl"
            conv_log.parent.mkdir(parents=True)
            events = [
                {"step_index": 0, "type": "USER_INPUT", "created_at": "2026-12-01T10:00:00Z"},
                {
                    "step_index": 1,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-neon-low",
                    "input_tokens": 10_000,
                    "cache_read_tokens": 0,
                    "output_tokens": 1_000,
                    "created_at": "2026-12-01T10:01:00Z",
                },
                {"step_index": 2, "type": "USER_INPUT", "created_at": "2026-12-02T10:00:00Z"},
                {
                    "step_index": 3,
                    "type": "PLANNER_RESPONSE",
                    "model": "gemini-4-neon-high",
                    "input_tokens": 10_000,
                    "cache_read_tokens": 0,
                    "output_tokens": 1_000,
                    "created_at": "2026-12-02T10:01:00Z",
                },
            ]
            conv_log.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

            db.init_db(db_path)
            conn = db.connect(db_path)
            conn.execute(
                "INSERT INTO sessions(conversation_id, account_id, project_name, transcript_offset, last_active_at) "
                "VALUES ('conv-r1', 'acc-2', 'my-proj', 999999, '2026-12-02T10:01:00Z')"
            )
            conn.execute(
                "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                "VALUES ('2026-12-02T09:00:00Z', 'acc-2', 'gemini', '5h', 0.90, 'manual_calibration')"
            )
            conn.commit()
            conn.close()

            res = transcript.reconcile_from_transcripts(
                db_path=db_path, brain_dir=brain_dir, matrix=pricing.load_matrix()
            )
            self.assertEqual(res["sessions_replayed"], 1)
            self.assertEqual(res["tasks_total"], 2)
            self.assertTrue(Path(str(res["backup_path"])).exists())
            conn = db.connect(db_path)
            snaps = conn.execute("SELECT COUNT(*) AS c FROM quota_snapshots").fetchone()["c"]
            acc = conn.execute("SELECT account_id FROM tasks WHERE conversation_id = 'conv-r1' LIMIT 1").fetchone()["account_id"]
            self.assertEqual(snaps, 1)
            self.assertEqual(acc, "acc-2")
            conn.close()


if __name__ == "__main__":
    unittest.main()
