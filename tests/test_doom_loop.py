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


def test_stop_and_escalate_handoff_and_ladder(conn: sqlite3.Connection) -> None:
    # Hydrogen High burning >20k output tokens across 9 steps with repeated errors -> horizon_cliff + overthinking_burn
    conn.execute(
        """
        INSERT INTO tasks(
            conversation_id, task_seq, started_at, model_id, task_archetype,
            output_tokens, tool_error_count, context_after_tokens, extra_json
        ) VALUES ('conv-h-esc', 1, '2026-12-13T10:00:00Z', 'gemini-4-hydrogen-high', 'debug', 24000, 3, 110000, '{}')
        """
    )
    for idx in range(1, 10):
        terr = 1 if idx >= 7 else 0
        tname = "run_command" if idx >= 7 else "read_file"
        conn.execute(
            """
            INSERT INTO steps_rollup(
                conversation_id, task_seq, step_index, ts, model_id,
                input_tokens, output_tokens, context_tokens, tool_name, tool_error
            ) VALUES ('conv-h-esc', 1, ?, '2026-12-13T10:00:05Z', 'gemini-4-hydrogen-high', 3000, 3000, 110000, ?, ?)
            """,
            (idx, tname, terr),
        )
    conn.commit()

    res = doom_loop.detect_doom_loop(conn, "conv-h-esc")
    assert res["trigger_circuit_breaker"] is True
    assert res["signals"]["horizon_cliff"] is True
    assert res["signals"]["overthinking_burn"] is True

    inj = doom_loop.build_circuit_breaker_injection(res, agent_nudge_enabled=True, project_name="agy-pulse")
    assert inj is not None
    step_msg = inj["injectSteps"][0]["systemMessage"]
    sys_txt = step_msg["systemMessage"]
    usr_txt = step_msg["metadata"]["user_markdown"]
    esc = step_msg["metadata"]["escalation"]

    assert esc["target_model_id"] == "gemini-4-neon-medium"
    assert esc["prefer_new_chat"] is True
    assert "INTERROMPA" in sys_txt
    assert "Novo Chat" in sys_txt
    assert "/compact" in sys_txt
    assert "Gemini 4 Neon (Medium)" in sys_txt
    assert "Gemini 4 Neon (Medium)" in usr_txt
    assert "agy-pulse" in usr_txt

    # Ladder checks across tiers
    esc_h_low_code = doom_loop.resolve_escalation_target(
        "gemini-4-hydrogen-low", dominant_pattern="identical_error_streak", task_archetype="code_edit", context_tokens=30_000
    )
    assert esc_h_low_code["target_model_id"] == "gemini-4-hydrogen-high"

    esc_h_low_debug = doom_loop.resolve_escalation_target(
        "gemini-4-hydrogen-low", dominant_pattern="horizon_cliff", task_archetype="debug", context_tokens=105_000
    )
    assert esc_h_low_debug["target_model_id"] == "gemini-4-neon-medium"

    esc_n_med = doom_loop.resolve_escalation_target("gemini-4-neon-medium")
    assert esc_n_med["target_model_id"] == "gemini-4-neon-high"

    esc_n_high = doom_loop.resolve_escalation_target("gemini-4-neon-high")
    assert esc_n_high["target_model_id"] == "gemini-4-neon-xhigh"


def test_stop_escalate_is_disabled_by_default_and_gated_in_collect(tmp_path: Path, monkeypatch) -> None:
    from core import settings
    from hooks import collect

    db_path = tmp_path / "pulse.db"
    settings_path = tmp_path / "settings.json"
    db.init_db(db_path)
    cfg = settings.load_settings(settings_path)
    assert cfg["stopEscalateNudgeEnabled"] is False

    conn = db.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, started_at, model_id, task_archetype,
                tool_error_count, extra_json
            ) VALUES ('conv-optin', 1, '2026-12-13T10:00:00Z', 'gemini-4-hydrogen-high', 'debug', 3, '{}')
            """
        )
        for s in range(1, 4):
            conn.execute(
                """
                INSERT INTO steps_rollup(
                    conversation_id, task_seq, step_index, ts, model_id,
                    input_tokens, output_tokens, context_tokens, tool_name, tool_error
                ) VALUES ('conv-optin', 1, ?, '2026-12-13T10:00:05Z', 'gemini-4-hydrogen-high', 2000, 1000, 20000, 'run_command', 1)
                """,
                (s,),
            )
        conn.commit()
    finally:
        conn.close()

    monkeypatch.setenv("AGY_PULSE_DB", str(db_path))
    monkeypatch.setenv("AGY_PULSE_SETTINGS", str(settings_path))
    monkeypatch.setattr(collect, "_load_runtime_state", lambda: {})
    monkeypatch.setattr(collect, "_save_runtime_state", lambda _s: None)

    payload = {
        "hookEventName": "PreInvocation",
        "conversationId": "conv-optin",
    }
    # Default OFF -> zero injection
    out_off = collect._handle_event(payload)
    assert out_off == {}

    # Explicitly enabled by user -> injects Stop & Escalate handoff
    settings.save_settings({"stopEscalateNudgeEnabled": True}, settings_path)
    out_on = collect._handle_event(payload)
    assert "injectSteps" in out_on
    sys_msg = out_on["injectSteps"][0]["systemMessage"]["systemMessage"]
    assert "INTERROMPA" in sys_msg
