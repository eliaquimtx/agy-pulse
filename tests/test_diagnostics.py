from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import db, diagnostics


def _make_conn(tmp_path: Path):
    db_path = tmp_path / "diag.db"
    db.init_db(db_path)
    return db.connect(db_path)


def test_diagnostics_empty_db_and_missing_context_report_safe(tmp_path: Path):
    conn = _make_conn(tmp_path)
    try:
        out = diagnostics.build_diagnostics_overview(conn, context_report=None)
        assert out["waste_anatomy"]["total_usd"] == 0.0
        assert out["context_action"]["action"] == "continue"
        assert out["repo_friction"] == []
        assert len(out["delivery_and_circadian"]["circadian_24h"]) == 24
        assert out["session_autopsies"] == []
        assert out["repetitive_workflows"] == []
    finally:
        conn.close()


def test_context_tax_and_compact_vs_new_chat_vs_continue(tmp_path: Path):
    conn = _make_conn(tmp_path)
    try:
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        conn.execute(
            "INSERT INTO sessions(conversation_id, last_active_at, compaction_count) VALUES ('conv-c1', ?, 0)",
            (now,),
        )
        conn.execute(
            "INSERT INTO sessions(conversation_id, last_active_at, compaction_count) VALUES ('conv-c2', ?, 2)",
            (now,),
        )
        for step_idx in range(1, 5):
            conn.execute(
                """
                INSERT INTO checklist_steps(
                    conversation_id, root_task_seq, step_order, title, normalized_title,
                    status, first_seen_at, last_updated_at
                ) VALUES ('conv-c1', 1, ?, ?, ?, 'pending', ?, ?)
                """,
                (step_idx, f"Step {step_idx}", f"step {step_idx}", now, now),
            )
        conn.commit()

        mock_cr = {
            "total_tokens": 165_000,
            "sections": {
                "mcp_tools": 18_000,
                "rules": 9_000,
                "tool_outputs": 95_000,
                "conversation": 43_000,
            },
        }
        tax = diagnostics.compute_context_tax(conn, mock_cr)
        assert tax["turn0_fixed_tokens"] >= 27_000

        # Case 1: rem_steps == 1 -> continue
        act1 = diagnostics.advise_context_action(conn, "conv-nonexistent", mock_cr, remaining_steps=1)
        assert act1["action"] == "continue"

        # Case 2: rem_steps == 4, compaction_count == 0, tool_outputs > 50% -> compact
        act2 = diagnostics.advise_context_action(conn, "conv-c1", mock_cr)
        assert act2["action"] == "compact"

        # Case 3: compaction_count >= 2 -> new_chat with handoff_snippet
        act3 = diagnostics.advise_context_action(conn, "conv-c2", mock_cr, remaining_steps=4)
        assert act3["action"] == "new_chat"
        assert act3["handoff_snippet"] != ""
    finally:
        conn.close()


def test_waste_anatomy_six_slices_and_repo_friction_and_circadian_and_ope(tmp_path: Path):
    conn = _make_conn(tmp_path)
    try:
        now = datetime.now(timezone.utc)
        cid = "conv-w1"
        conn.execute(
            "INSERT INTO sessions(conversation_id, last_active_at) VALUES (?, ?)",
            (cid, now.strftime("%Y-%m-%dT%H:%M:%SZ")),
        )
        for i in range(6):
            ts = (now - timedelta(minutes=30 - i * 4)).strftime("%Y-%m-%dT%H:%M:%SZ")
            edited = json.dumps({"core/hot_file.py": 3, "core/other.py": 1} if i < 4 else {"core/other.py": 1})
            extra = json.dumps({
                "file_thrash_count": 3 if i < 4 else 0,
                "committed": i in (2, 5),
                "prompt_hash": "hash-repeat" if i < 3 else f"hash-{i}",
            })
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, started_at, ended_at,
                    model_id, tier, context_after_tokens, input_tokens,
                    cache_read_tokens, output_tokens, usd_equivalent,
                    tool_error_count, semantic_correction_flag,
                    edited_files_json, task_archetype, duration_sec, extra_json
                ) VALUES (?, ?, 'acc-1', ?, ?, 'gemini-4-neon', 'T2', ?, 50000, 10000, 2000, ?, ?, ?, ?, 'backend', 60.0, ?)
                """,
                (
                    cid,
                    i + 1,
                    ts,
                    ts,
                    220_000 if i < 2 else 80_000,
                    2.0,
                    2 if i < 2 else 0,
                    1 if i == 0 else 0,
                    edited,
                    extra,
                ),
            )
            conn.execute(
                """
                INSERT INTO steps_rollup(conversation_id, task_seq, step_index, ts, model_id, cache_miss, tool_name, tool_error, step_usd, account_id, pool)
                VALUES (?, ?, 1, ?, 'gemini-4-neon', ?, 'run_command', ?, 0.5, 'acc-1', 'gemini')
                """,
                (cid, i + 1, ts, 1 if i < 2 else 0, 1 if i < 2 else 0),
            )
            conn.execute(
                """
                INSERT INTO policy_logs(
                    ts, conversation_id, task_seq, scope_key,
                    chosen_model_id, recommended_model_id, propensity_chosen,
                    propensity_rec, score_rec, reward_actual
                ) VALUES (?, ?, ?, 'backend', 'gemini-4-neon', 'gemini-4-neon', 0.8, 0.8, 0.9, 1.0)
                """,
                (ts, cid, i + 1),
            )
        conn.commit()

        waste = diagnostics.compute_waste_anatomy(conn, days=30)
        assert waste["total_usd"] > 0.0
        assert len(waste["slices"]) == 6
        pct_sum = sum(float(s["pct"]) for s in waste["slices"])
        assert 99.0 <= pct_sum <= 101.0

        friction = diagnostics.compute_repo_friction_heatmap(conn, days=60)
        assert len(friction) >= 1
        assert friction[0]["file_path"] == "core/hot_file.py"

        delivery = diagnostics.compute_delivery_and_circadian(conn, days=30)
        assert delivery["space"]["cost_per_commit_usd"] > 0.0
        assert len(delivery["circadian_24h"]) == 24

        ope = diagnostics.compute_counterfactual_scoreboard(conn, days=30)
        assert ope["adherence_pct"] == 100.0
        assert ope["pulse_policy_est_usd"] > 0.0

        workflows = diagnostics.mine_repetitive_workflows(conn, days=60)
        assert len(workflows) >= 1

        hygiene = diagnostics.compute_tool_hygiene(conn, days=30)
        assert hygiene["total_tool_calls"] >= 6
    finally:
        conn.close()
