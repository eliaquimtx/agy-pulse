from __future__ import annotations

import json
from pathlib import Path

from core import bandit, db, pricing, queries, transcript


def _write_jsonl(path: Path, records: list[dict[str, object]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(r) for r in records) + "\n",
        encoding="utf-8",
    )


def test_update_steps_extraction_and_hierarchical_feedback_precedence(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    db.init_db(db_path)
    matrix = pricing.load_matrix()
    tr_path = tmp_path / "conv-h1" / ".system_generated" / "logs" / "transcript.jsonl"

    steps_1 = json.dumps(
        [
            {"title": "Consultar docs de ops", "status": "in_progress"},
            {"title": "Disparar deploy", "status": "pending"},
        ]
    )
    steps_2 = json.dumps(
        [
            {"title": "Consultar docs de ops", "status": "done"},
            {"title": "Disparar deploy", "status": "in_progress"},
        ]
    )

    _write_jsonl(
        tr_path,
        [
            {
                "step_index": 1,
                "type": "USER_INPUT",
                "created_at": "2026-12-06T10:00:00Z",
                "content": "Fazer provisionamento completo de staging",
            },
            {
                "step_index": 2,
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-06T10:00:05Z",
                "model": "gemini-4-neon-medium",
                "input_tokens": 5000,
                "cache_read_tokens": 20000,
                "output_tokens": 400,
                "tool_calls": [
                    {"name": "update_steps", "args": {"steps": steps_1}},
                    {"name": "read_file", "args": {"Path": "docs/ops.md"}},
                ],
            },
        ],
    )

    conn = db.connect(db_path)
    try:
        transcript.ingest_delta(
            conn,
            conversation_id="conv-h1",
            transcript_path=tr_path,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="Hemo",
            finalize_task=True,
        )

        # Second execution (continuation, same prompt) moves to step 2 with edit_file -> code_edit
        with tr_path.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "step_index": 3,
                        "type": "PLANNER_RESPONSE",
                        "created_at": "2026-12-06T10:02:00Z",
                        "model": "gemini-4-neon-medium",
                        "input_tokens": 6000,
                        "cache_read_tokens": 25000,
                        "output_tokens": 600,
                        "tool_calls": [
                            {"name": "update_steps", "args": {"steps": steps_2}},
                            {"name": "edit_file", "args": {"Path": "deploy.py"}},
                        ],
                    }
                )
                + "\n"
            )
        transcript.ingest_delta(
            conn,
            conversation_id="conv-h1",
            transcript_path=tr_path,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="Hemo",
            finalize_task=True,
        )

        # Third execution (continuation under step 2, ops)
        with tr_path.open("a", encoding="utf-8") as fh:
            fh.write(
                json.dumps(
                    {
                        "step_index": 4,
                        "type": "PLANNER_RESPONSE",
                        "created_at": "2026-12-06T10:03:00Z",
                        "model": "gemini-4-neon-low",
                        "input_tokens": 4000,
                        "cache_read_tokens": 26000,
                        "output_tokens": 300,
                        "tool_calls": [
                            {"name": "run_command", "args": {"CommandLine": "deploy"}},
                        ],
                    }
                )
                + "\n"
            )
        transcript.ingest_delta(
            conn,
            conversation_id="conv-h1",
            transcript_path=tr_path,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="Hemo",
            finalize_task=True,
        )

        trows = [
            dict(r)
            for r in conn.execute(
                "SELECT id, conversation_id, task_seq, root_task_seq, checklist_step_id, checklist_step_title, task_archetype "
                "FROM tasks WHERE conversation_id = 'conv-h1' ORDER BY task_seq ASC"
            ).fetchall()
        ]
        assert len(trows) == 3
        # All 3 share root_task_seq = 1
        assert [r["root_task_seq"] for r in trows] == [1, 1, 1]
        assert trows[0]["checklist_step_title"] == "Consultar docs de ops"
        assert trows[1]["checklist_step_title"] == "Disparar deploy"
        assert trows[2]["checklist_step_title"] == "Disparar deploy"
        step1_id = int(trows[0]["checklist_step_id"])
        step2_id = int(trows[1]["checklist_step_id"])
        assert step1_id != step2_id

        # Level 1 vote (+1 on whole prompt): all 3 inherit +1 from prompt
        bandit.record_hierarchical_feedback(
            conn, "prompt", 1, conversation_id="conv-h1", root_task_seq=1
        )
        c_map, p_map = bandit.load_hierarchical_feedback_maps(conn)
        assert bandit.resolve_effective_rating(trows[0], c_map, p_map) == (1, "prompt")
        assert bandit.resolve_effective_rating(trows[1], c_map, p_map) == (1, "prompt")
        assert bandit.resolve_effective_rating(trows[2], c_map, p_map) == (1, "prompt")

        # Level 2 vote (-1 on step 2): step 2 tasks inherit -1, step 1 still inherits +1 from prompt
        bandit.record_hierarchical_feedback(
            conn, "checklist", -1, checklist_step_id=step2_id
        )
        c_map, p_map = bandit.load_hierarchical_feedback_maps(conn)
        assert bandit.resolve_effective_rating(trows[0], c_map, p_map) == (1, "prompt")
        assert bandit.resolve_effective_rating(trows[1], c_map, p_map) == (-1, "checklist")
        assert bandit.resolve_effective_rating(trows[2], c_map, p_map) == (-1, "checklist")

        # Level 3 direct vote (+1 on task 2): overrides step 2's -1 without affecting task 3
        bandit.record_hierarchical_feedback(conn, "task", 1, task_id=int(trows[1]["id"]))
        trows_fresh = [
            dict(r)
            for r in conn.execute(
                "SELECT id, conversation_id, task_seq, root_task_seq, checklist_step_id, extra_json "
                "FROM tasks WHERE conversation_id = 'conv-h1' ORDER BY task_seq ASC"
            ).fetchall()
        ]
        c_map, p_map = bandit.load_hierarchical_feedback_maps(conn)
        assert bandit.resolve_effective_rating(trows_fresh[0], c_map, p_map) == (1, "prompt")
        assert bandit.resolve_effective_rating(trows_fresh[1], c_map, p_map) == (1, "direct")
        assert bandit.resolve_effective_rating(trows_fresh[2], c_map, p_map) == (-1, "checklist")

        # Bandit posterior reflects direct +1 for task 2 (code_edit) and checklist -1 for task 3 (ops)
        bandit.update_bandit_state(conn, matrix)
        b_code = conn.execute(
            "SELECT alpha, beta FROM bandit_state WHERE task_archetype = 'code_edit'"
        ).fetchone()
        b_ops = conn.execute(
            "SELECT alpha, beta FROM bandit_state WHERE task_archetype = 'ops'"
        ).fetchone()
        assert b_code is not None and float(b_code["alpha"]) > float(b_code["beta"])
        assert b_ops is not None and float(b_ops["beta"]) > float(b_ops["alpha"])

        # Clearing Level 3 direct vote (rating=0) reverts task 2 back to Level 2 (-1 from checklist)
        bandit.record_hierarchical_feedback(conn, "task", 0, task_id=int(trows[1]["id"]))
        t2_cleared = dict(
            conn.execute(
                "SELECT id, conversation_id, task_seq, root_task_seq, checklist_step_id, extra_json "
                "FROM tasks WHERE id = ?",
                (int(trows[1]["id"]),),
            ).fetchone()
        )
        assert bandit.resolve_effective_rating(t2_cleared, c_map, p_map) == (-1, "checklist")
    finally:
        conn.close()

    # Explorer returns 3-level hierarchy & filters by task_query
    exp = queries.query_tasks_explorer({"period": "all", "task_query": "deploy"}, db_path=db_path)
    assert exp["total"] == 2
    assert len(exp["groups"]) == 1
    grp = exp["groups"][0]
    assert grp["prompt_rating"] == 1
    assert len(grp["checklist_steps"]) == 1
    assert grp["checklist_steps"][0]["title"] == "Disparar deploy"
    assert grp["checklist_steps"][0]["checklist_rating"] == -1
    assert len(grp["checklist_steps"][0]["tasks"]) == 2
