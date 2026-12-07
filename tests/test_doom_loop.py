from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from core import db, doom_loop


@pytest.fixture()
def conn(tmp_path: Path):
    db_path = tmp_path / "doom.db"
    db.init_db(db_path)
    c = db.connect(db_path)
    try:
        yield c
    finally:
        c.close()


def test_four_healthy_tasks_do_not_trigger_false_positive(conn: sqlite3.Connection) -> None:
    for seq in range(1, 5):
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, started_at, model_id, task_archetype,
                tool_error_count, extra_json
            ) VALUES ('conv-healthy', ?, '2026-12-07T10:00:00Z', 'gemini-4-neon-low', 'code_edit', 0, '{}')
            """,
            (seq,),
        )
        for s in range(1, 7):
            tool = "read_file" if s <= 2 else ("edit_file" if s <= 4 else "run_command")
            conn.execute(
                """
                INSERT INTO steps_rollup(
                    conversation_id, task_seq, step_index, ts, model_id,
                    input_tokens, cache_read_tokens, output_tokens, context_tokens,
                    tool_name, tool_error
                ) VALUES ('conv-healthy', ?, ?, '2026-12-07T10:00:05Z', 'gemini-4-neon-low', 2000, 10000, 200, 12000, ?, 0)
                """,
                (seq, seq * 10 + s, tool),
            )
    conn.commit()

    res = doom_loop.detect_doom_loop(conn, "conv-healthy")
    assert int(res["risk_score"]) < 45
    assert res["status"] == "ok"
    assert res["trigger_circuit_breaker"] is False
    assert doom_loop.build_circuit_breaker_injection(res) is None


def test_identical_error_streak_triggers_critical_circuit_breaker(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        INSERT INTO tasks(
            conversation_id, task_seq, started_at, model_id, task_archetype,
            tool_error_count, extra_json
        ) VALUES ('conv-1', 1, '2026-12-07T10:00:00Z', 'gemini-4-neon-low', 'debug', 3, '{}')
        """
    )
    for s in range(1, 4):
        conn.execute(
            """
            INSERT INTO steps_rollup(
                conversation_id, task_seq, step_index, ts, model_id,
                input_tokens, cache_read_tokens, output_tokens, context_tokens,
                tool_name, tool_error
            ) VALUES ('conv-1', 1, ?, '2026-12-07T10:00:05Z', 'gemini-4-neon-low', 2000, 10000, 200, 12000, 'run_command', 1)
            """,
            (s,),
        )
    conn.commit()

    res = doom_loop.detect_doom_loop(conn, "conv-1")
    assert int(res["risk_score"]) >= 75
    assert res["status"] == "critical_loop"
    assert res["trigger_circuit_breaker"] is True

    inj_dual = doom_loop.build_circuit_breaker_injection(res, agent_nudge_enabled=True)
    assert inj_dual is not None
    step_msg = inj_dual["injectSteps"][0]["systemMessage"]
    assert step_msg["systemMessage"] != ""
    assert "💡" not in step_msg["metadata"]["user_markdown"]
    assert step_msg["metadata"]["user_markdown"] != ""

    inj_user_only = doom_loop.build_circuit_breaker_injection(res, agent_nudge_enabled=False)
    assert inj_user_only is not None
    assert inj_user_only["injectSteps"][0]["systemMessage"]["systemMessage"] == ""
    assert inj_user_only["injectSteps"][0]["systemMessage"]["metadata"]["user_markdown"] != ""


def test_edit_fail_oscillation_and_search_spin_scored_accurately(conn: sqlite3.Connection) -> None:
    # Case A: file_thrash=4 + tool_error=1 -> edit-fail oscillation >= 45
    conn.execute(
        """
        INSERT INTO tasks(
            conversation_id, task_seq, started_at, model_id, task_archetype,
            tool_error_count, extra_json
        ) VALUES ('conv-osc', 1, '2026-12-07T10:00:00Z', 'gemini-4-neon-low', 'code_edit', 2, ?)
        """,
        (json.dumps({"file_thrash": 4}),),
    )
    seq_tools = [
        ("edit_file", 0),
        ("run_command", 1),
        ("edit_file", 0),
        ("run_command", 1),
        ("edit_file", 0),
    ]
    for idx, (tname, terr) in enumerate(seq_tools, start=1):
        conn.execute(
            """
            INSERT INTO steps_rollup(
                conversation_id, task_seq, step_index, ts, model_id,
                input_tokens, output_tokens, context_tokens, tool_name, tool_error
            ) VALUES ('conv-osc', 1, ?, '2026-12-07T10:00:05Z', 'gemini-4-neon-low', 2000, 200, 20000, ?, ?)
            """,
            (idx, tname, terr),
        )

    # Case B: 7 consecutive read_file steps burning 30k new tokens with 0 edits -> search spin >= 20
    conn.execute(
        """
        INSERT INTO tasks(
            conversation_id, task_seq, started_at, model_id, task_archetype,
            tool_error_count, extra_json
        ) VALUES ('conv-spin', 1, '2026-12-07T10:00:00Z', 'gemini-4-neon-low', 'research', 0, '{}')
        """
    )
    for idx in range(1, 8):
        conn.execute(
            """
            INSERT INTO steps_rollup(
                conversation_id, task_seq, step_index, ts, model_id,
                input_tokens, output_tokens, context_tokens, tool_name, tool_error
            ) VALUES ('conv-spin', 1, ?, '2026-12-07T10:00:05Z', 'gemini-4-neon-low', 5000, 200, 30000, 'read_file', 0)
            """,
            (idx,),
        )
    conn.commit()

    res_a = doom_loop.detect_doom_loop(conn, "conv-osc")
    assert int(res_a["risk_score"]) >= 45

    res_b = doom_loop.detect_doom_loop(conn, "conv-spin")
    assert int(res_b["risk_score"]) >= 20
    assert res_b["signals"]["search_spin_steps"] >= 7
