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
            transcript.classify_archetype({"edit_file": 3, "run_command": 2}, 2, prompt_preview="Fix crash in parser"),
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

    def test_stop_with_empty_delta_preserves_accumulated_metrics_and_returns_real_summary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                tr = Path(tmp) / "transcript.jsonl"
                events = [
                    {
                        "step_index": 0,
                        "type": "USER_INPUT",
                        "content": "Fix parser bug",
                        "created_at": "2026-12-06T10:00:00Z",
                    },
                    {
                        "step_index": 1,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-low",
                        "input_tokens": 2000,
                        "cache_read_tokens": 10000,
                        "output_tokens": 300,
                        "tool_calls": [{"name": "read_file", "arguments": {"path": "a.py"}}],
                        "created_at": "2026-12-06T10:00:05Z",
                    },
                    {
                        "step_index": 2,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-low",
                        "input_tokens": 3000,
                        "cache_read_tokens": 15000,
                        "output_tokens": 400,
                        "tool_calls": [{"name": "edit_file", "arguments": {"path": "a.py"}}],
                        "created_at": "2026-12-06T10:00:15Z",
                    },
                ]
                tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
                matrix = pricing.load_matrix()

                transcript.ingest_delta(
                    conn=conn,
                    conversation_id="conv-empty-stop",
                    transcript_path=tr,
                    matrix=matrix,
                    baseline_model_id="gemini-4-neon-high",
                    account_id="acc-1",
                    project_name="test-proj",
                    finalize_task=False,
                )
                row_before = conn.execute(
                    "SELECT inference_to_tool_ratio, context_growth_per_turn, usd_equivalent, ended_at "
                    "FROM tasks WHERE conversation_id = 'conv-empty-stop' AND task_seq = 1"
                ).fetchone()
                self.assertIsNone(row_before["ended_at"])
                self.assertGreater(float(row_before["inference_to_tool_ratio"]), 0.0)
                prev_growth = float(row_before["context_growth_per_turn"])

                # Stop with 0 new events
                summary = transcript.ingest_delta(
                    conn=conn,
                    conversation_id="conv-empty-stop",
                    transcript_path=tr,
                    matrix=matrix,
                    baseline_model_id="gemini-4-neon-high",
                    account_id="acc-1",
                    project_name="test-proj",
                    finalize_task=True,
                )
                row_after = conn.execute(
                    "SELECT inference_to_tool_ratio, context_growth_per_turn, ended_at "
                    "FROM tasks WHERE conversation_id = 'conv-empty-stop' AND task_seq = 1"
                ).fetchone()
                self.assertIsNotNone(row_after["ended_at"])
                self.assertGreater(float(row_after["inference_to_tool_ratio"]), 0.0)
                self.assertAlmostEqual(float(row_after["context_growth_per_turn"]), prev_growth, places=2)
                self.assertGreater(float(summary.get("usd_equivalent") or 0.0), 0.0)
                self.assertGreater(int(summary.get("inference_calls") or 0), 0)
                self.assertGreaterEqual(float(summary.get("duration_sec") or -1.0), 0.0)
                self.assertGreater(float(summary.get("quota_pct_delta") or 0.0), 0.0)
            finally:
                conn.close()

    def test_multi_delta_accumulates_ratios_tools_and_orchestration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                tr = Path(tmp) / "transcript.jsonl"
                delta1 = [
                    {
                        "step_index": 0,
                        "type": "USER_INPUT",
                        "content": "Refactor module cleanly",
                        "created_at": "2026-12-06T10:00:00Z",
                    },
                    {
                        "step_index": 1,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-high",
                        "input_tokens": 4000,
                        "cache_read_tokens": 0,
                        "output_tokens": 500,
                        "tool_calls": [
                            {"name": "edit_file", "arguments": {"path": "a.py", "text": "x" * 200}},
                        ],
                        "created_at": "2026-12-06T10:00:05Z",
                    },
                    {
                        "step_index": 2,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-high",
                        "input_tokens": 4200,
                        "cache_read_tokens": 2000,
                        "output_tokens": 400,
                        "tool_calls": [
                            {"name": "edit_file", "arguments": {"path": "b.py", "text": "y" * 200}},
                        ],
                        "created_at": "2026-12-06T10:00:08Z",
                    },
                ]
                tr.write_text("\n".join(json.dumps(e) for e in delta1) + "\n", encoding="utf-8")
                matrix = pricing.load_matrix()
                transcript.ingest_delta(
                    conn=conn,
                    conversation_id="conv-multi-delta",
                    transcript_path=tr,
                    matrix=matrix,
                    baseline_model_id="gemini-4-neon-high",
                    account_id="acc-1",
                    project_name="test-proj",
                    finalize_task=False,
                )

                delta2 = [
                    {
                        "step_index": 3,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-hydrogen-low",
                        "input_tokens": 5000,
                        "cache_read_tokens": 4000,
                        "output_tokens": 400,
                        "tool_calls": [
                            {"name": "edit_file", "arguments": {"path": "c.py", "text": "z" * 100}},
                            {"name": "edit_file", "arguments": {"path": "d.py", "text": "w" * 100}},
                        ],
                        "created_at": "2026-12-06T10:00:15Z",
                    },
                    {
                        "step_index": 4,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-hydrogen-low",
                        "input_tokens": 2000,
                        "cache_read_tokens": 8000,
                        "output_tokens": 300,
                        "tool_calls": [
                            {"name": "read_file", "arguments": {"path": "d.py"}},
                        ],
                        "created_at": "2026-12-06T10:00:25Z",
                    },
                ]
                with tr.open("a", encoding="utf-8") as fh:
                    for e in delta2:
                        fh.write(json.dumps(e) + "\n")

                transcript.ingest_delta(
                    conn=conn,
                    conversation_id="conv-multi-delta",
                    transcript_path=tr,
                    matrix=matrix,
                    baseline_model_id="gemini-4-neon-high",
                    account_id="acc-1",
                    project_name="test-proj",
                    finalize_task=True,
                )
                row = conn.execute(
                    "SELECT execution_mode, task_archetype, inference_calls, tool_calls, "
                    "inference_to_tool_ratio, top_heavy_tools_json, task_category "
                    "FROM tasks WHERE conversation_id = 'conv-multi-delta' AND task_seq = 1"
                ).fetchone()
                self.assertEqual(row["execution_mode"], "orchestrator")
                self.assertEqual(row["task_archetype"], "refactor")
                self.assertEqual(int(row["inference_calls"]), 4)
                self.assertEqual(int(row["tool_calls"]), 5)
                self.assertAlmostEqual(float(row["inference_to_tool_ratio"]), 4 / 5, places=3)
                heavy = json.loads(str(row["top_heavy_tools_json"]))
                heavy_map = {h["tool"]: int(h["bytes"]) for h in heavy}
                self.assertIn("edit_file", heavy_map)
                self.assertGreater(heavy_map["edit_file"], 400)
                self.assertTrue(bool(str(row["task_category"] or "").strip()))
            finally:
                conn.close()

    def test_steps_rollup_records_tool_error_and_latency_ms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                tr = Path(tmp) / "transcript.jsonl"
                events = [
                    {
                        "step_index": 1,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-low",
                        "input_tokens": 1000,
                        "output_tokens": 100,
                        "tool_calls": [{"name": "run_command", "arguments": {"cmd": "pytest"}}],
                        "created_at": "2026-12-06T10:00:00Z",
                    },
                    {
                        "step_index": 2,
                        "type": "TOOL_RESULT",
                        "is_error": True,
                        "content": "AssertionError: failed",
                        "created_at": "2026-12-06T10:00:02Z",
                    },
                    {
                        "step_index": 3,
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-4-neon-low",
                        "input_tokens": 1200,
                        "output_tokens": 150,
                        "created_at": "2026-12-06T10:00:05Z",
                    },
                ]
                tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
                transcript.ingest_delta(
                    conn=conn,
                    conversation_id="conv-step-err",
                    transcript_path=tr,
                    matrix=pricing.load_matrix(),
                    baseline_model_id="gemini-4-neon-high",
                    account_id="acc-1",
                    project_name="test-proj",
                    finalize_task=True,
                )
                steps = conn.execute(
                    "SELECT step_index, tool_error, latency_ms FROM steps_rollup "
                    "WHERE conversation_id = 'conv-step-err' ORDER BY step_index ASC"
                ).fetchall()
                self.assertEqual(len(steps), 2)
                self.assertEqual(int(steps[0]["tool_error"]), 1)
                self.assertGreaterEqual(float(steps[0]["latency_ms"]), 0.0)
                self.assertAlmostEqual(float(steps[1]["latency_ms"]), 5000.0, delta=10.0)
            finally:
                conn.close()


def test_classify_archetype_no_posthoc_debug_leakage():
    assert (
        transcript.classify_archetype(
            {"edit_file": 2, "run_command": 1},
            tool_error_count=3,
            prompt_preview="Add export button",
        )
        == "code_edit"
    )
    assert (
        transcript.classify_archetype(
            {"edit_file": 1, "run_command": 2},
            tool_error_count=0,
            prompt_preview="Corrigir erro 500 no login",
        )
        == "debug"
    )


def test_tdd_red_then_green_sets_tdd_pass_and_final_fail_preserved(tmp_path):
    db_path = tmp_path / "tdd.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        # Case A: RED (pytest FAILED) -> edit_file -> GREEN (pytest passed) => tdd_pass, non_tdd_tool_errors == 0
        tr_a = tmp_path / "tr_a.jsonl"
        events_a = [
            {"step_index": 0, "type": "USER_INPUT", "content": "Implement feature X", "created_at": "2026-12-07T10:00:00Z"},
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1000,
                "output_tokens": 100,
                "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest tests/test_x.py"}}],
                "created_at": "2026-12-07T10:00:02Z",
            },
            {"step_index": 2, "type": "TOOL_RESULT", "is_error": True, "content": "1 failed, FAILED tests/test_x.py", "created_at": "2026-12-07T10:00:05Z"},
            {
                "step_index": 3,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1200,
                "output_tokens": 120,
                "tool_calls": [{"name": "edit_file", "arguments": {"Path": "C:\\repo\\agy-pulse\\core\\x.py"}}],
                "created_at": "2026-12-07T10:00:08Z",
            },
            {
                "step_index": 4,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1300,
                "output_tokens": 100,
                "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest tests/test_x.py"}}],
                "created_at": "2026-12-07T10:00:10Z",
            },
            {"step_index": 5, "type": "TOOL_RESULT", "is_error": False, "content": "1 passed in 0.2s", "created_at": "2026-12-07T10:00:12Z"},
        ]
        tr_a.write_text("\n".join(json.dumps(e) for e in events_a) + "\n", encoding="utf-8")
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-tdd-a",
            transcript_path=tr_a,
            matrix=pricing.load_matrix(),
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=True,
        )
        row_a = conn.execute("SELECT extra_json FROM tasks WHERE conversation_id='conv-tdd-a'").fetchone()
        extra_a = json.loads(str(row_a["extra_json"]))
        assert extra_a["exec_outcome"] == "tdd_pass"
        assert extra_a["non_tdd_tool_errors"] == 0

        # Case B: pytest FAILED at end even if earlier git commit existed => exec_outcome == "fail"
        tr_b = tmp_path / "tr_b.jsonl"
        events_b = [
            {"step_index": 0, "type": "USER_INPUT", "content": "Commit and run tests", "created_at": "2026-12-07T10:05:00Z"},
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1000,
                "output_tokens": 100,
                "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "git commit -m 'wip'"}}],
                "created_at": "2026-12-07T10:05:02Z",
            },
            {
                "step_index": 2,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1100,
                "output_tokens": 100,
                "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest tests/test_x.py"}}],
                "created_at": "2026-12-07T10:05:05Z",
            },
            {"step_index": 3, "type": "TOOL_RESULT", "is_error": True, "content": "FAILED tests/test_x.py", "created_at": "2026-12-07T10:05:08Z"},
        ]
        tr_b.write_text("\n".join(json.dumps(e) for e in events_b) + "\n", encoding="utf-8")
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-tdd-b",
            transcript_path=tr_b,
            matrix=pricing.load_matrix(),
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=True,
        )
        row_b = conn.execute("SELECT extra_json FROM tasks WHERE conversation_id='conv-tdd-b'").fetchone()
        extra_b = json.loads(str(row_b["extra_json"]))
        assert extra_b["exec_outcome"] == "fail"
    finally:
        conn.close()


def test_clean_tier_escalation_does_not_flag_user_correction_but_semantic_correction_flags_t1(tmp_path):
    assert transcript.detect_semantic_correction("não funcionou, ainda dá erro") is True
    assert transcript.detect_semantic_correction("sim, pode prosseguir") is False
    assert transcript.detect_semantic_correction("") is False

    db_path = tmp_path / "sem.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        # Task 1 on T3 with 0 errors -> Task 2 on T2 => Task 1 user_correction_flag == 0
        tr = tmp_path / "tr_esc.jsonl"
        events = [
            {"step_index": 0, "type": "USER_INPUT", "content": "Read config", "created_at": "2026-12-07T10:00:00Z"},
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-hydrogen-medium",
                "input_tokens": 1000,
                "output_tokens": 100,
                "tool_calls": [{"name": "read_file", "arguments": {"Path": "core/settings.py"}}],
                "created_at": "2026-12-07T10:00:05Z",
            },
            {"step_index": 2, "type": "USER_INPUT", "content": "Now implement feature", "created_at": "2026-12-07T10:01:00Z"},
            {
                "step_index": 3,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1500,
                "output_tokens": 200,
                "tool_calls": [{"name": "edit_file", "arguments": {"Path": "core/settings.py"}}],
                "created_at": "2026-12-07T10:01:10Z",
            },
        ]
        tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-esc",
            transcript_path=tr,
            matrix=pricing.load_matrix(),
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=True,
        )
        t1 = conn.execute("SELECT user_correction_flag FROM tasks WHERE conversation_id='conv-esc' AND task_seq=1").fetchone()
        assert int(t1["user_correction_flag"]) == 0

        # Task 1 on T1 with 0 errors -> Task 2 prompt "não funcionou, ainda dá erro" => Task 1 semantic_correction_flag == 1
        tr2 = tmp_path / "tr_t1.jsonl"
        events2 = [
            {"step_index": 0, "type": "USER_INPUT", "content": "Refactor auth", "created_at": "2026-12-07T10:10:00Z"},
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "model": "claude-opus-4-6-thinking",
                "input_tokens": 2000,
                "output_tokens": 300,
                "tool_calls": [{"name": "edit_file", "arguments": {"Path": "core/auth.py"}}],
                "created_at": "2026-12-07T10:10:10Z",
            },
            {"step_index": 2, "type": "USER_INPUT", "content": "não funcionou, ainda dá erro", "created_at": "2026-12-07T10:11:00Z"},
            {
                "step_index": 3,
                "type": "PLANNER_RESPONSE",
                "model": "claude-opus-4-6-thinking",
                "input_tokens": 2500,
                "output_tokens": 300,
                "tool_calls": [{"name": "edit_file", "arguments": {"Path": "core/auth.py"}}],
                "created_at": "2026-12-07T10:11:10Z",
            },
        ]
        tr2.write_text("\n".join(json.dumps(e) for e in events2) + "\n", encoding="utf-8")
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-t1",
            transcript_path=tr2,
            matrix=pricing.load_matrix(),
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=True,
        )
        t1_sem = conn.execute("SELECT semantic_correction_flag FROM tasks WHERE conversation_id='conv-t1' AND task_seq=1").fetchone()
        assert int(t1_sem["semantic_correction_flag"]) == 1
    finally:
        conn.close()


def test_edited_files_json_stores_relative_paths_and_detects_backtrack(tmp_path):
    assert transcript.to_repo_relative_path(r"C:\repo\Hemo\core\quota.py", project_name="Hemo") == "core/quota.py"

    db_path = tmp_path / "bt.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        tr = tmp_path / "tr_bt.jsonl"
        events = [
            {"step_index": 0, "type": "USER_INPUT", "content": "Update quota calc", "created_at": "2026-12-07T10:00:00Z"},
            {
                "step_index": 1,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1000,
                "output_tokens": 100,
                "tool_calls": [{"name": "edit_file", "arguments": {"Path": r"C:\repo\Hemo\core\quota.py"}}],
                "created_at": "2026-12-07T10:00:10Z",
            },
            {"step_index": 2, "type": "USER_INPUT", "content": "Adjust quota calc", "created_at": "2026-12-07T10:02:00Z"},
            {
                "step_index": 3,
                "type": "PLANNER_RESPONSE",
                "model": "gemini-4-neon-low",
                "input_tokens": 1200,
                "output_tokens": 120,
                "tool_calls": [{"name": "edit_file", "arguments": {"Path": r"C:\repo\Hemo\core\quota.py"}}],
                "created_at": "2026-12-07T10:02:10Z",
            },
            {"step_index": 4, "type": "TOOL_RESULT", "is_error": True, "content": "error", "created_at": "2026-12-07T10:02:12Z"},
        ]
        tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-bt",
            transcript_path=tr,
            matrix=pricing.load_matrix(),
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="Hemo",
            finalize_task=True,
        )
        t1 = conn.execute("SELECT edited_files_json FROM tasks WHERE conversation_id='conv-bt' AND task_seq=1").fetchone()
        t2 = conn.execute("SELECT edited_files_json, extra_json FROM tasks WHERE conversation_id='conv-bt' AND task_seq=2").fetchone()
        assert "core/quota.py" in json.loads(str(t1["edited_files_json"]))
        assert "core/quota.py" in json.loads(str(t2["edited_files_json"]))
        extra_t2 = json.loads(str(t2["extra_json"]))
        assert extra_t2["file_backtrack"] is True
    finally:
        conn.close()


if __name__ == "__main__":
    unittest.main()
