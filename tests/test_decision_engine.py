from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from core import db, decision_engine, pricing


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    db_path = tmp_path / "pulse.db"
    db.init_db(db_path)
    c = db.connect(db_path)
    c.execute(
        "INSERT OR REPLACE INTO accounts (id, label, color_token, is_active, created_at) VALUES (?, ?, ?, ?, ?)",
        ("acc-1", "Main", "#3b82f6", 1, "2026-12-07T00:00:00Z"),
    )
    c.commit()
    yield c
    c.close()


@pytest.fixture
def matrix() -> dict[str, object]:
    return pricing.load_matrix()


def test_viterbi_dp_prevents_ping_pong_and_switches_on_long_light_tail(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    # Case 1 (Ping-Pong): [test_verify, backend_logic, debug_fix] on T2 at 90k ctx -> should_switch_now is False!
    res1 = decision_engine.optimize_checklist_models(
        conn,
        matrix,
        steps=[
            {"step_category": "test_verify"},
            {"step_category": "backend_logic"},
            {"step_category": "debug_fix"},
        ],
        current_model_id="gemini-4-neon-low",
        context_tokens=90_000,
    )
    assert res1["should_switch_now"] is False

    # Case 2 (Long light tail): 5 consecutive test_verify/git_release steps on T1 at 30k ctx -> should_switch_now is True -> T3!
    res2 = decision_engine.optimize_checklist_models(
        conn,
        matrix,
        steps=[{"step_category": "test_verify"}] * 3 + [{"step_category": "git_release"}] * 2,
        current_model_id="gemini-4-neon-high",
        context_tokens=30_000,
    )
    assert res2["should_switch_now"] is True
    assert float(res2["net_savings_pct"]) > 0.0


def test_short_continuation_inherits_root_intent_and_blocks_downgrade(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    assert decision_engine.is_short_continuation("sim, aprovo", task_seq=2) is True
    assert decision_engine.is_short_continuation("implemente a nova API REST completa", task_seq=2) is False
    assert decision_engine.is_short_continuation("sim, aprovo", task_seq=1) is False

    conn.execute(
        "INSERT OR REPLACE INTO sessions (conversation_id, account_id, is_subagent, last_active_at) VALUES ('conv-cont', 'acc-1', 0, '2026-12-07T00:05:00Z')"
    )
    conn.execute(
        """
        INSERT INTO tasks (
            conversation_id, task_seq, account_id, model_id, tier, task_archetype,
            task_category, input_tokens, output_tokens, cache_read_tokens,
            usd_equivalent, duration_sec, tool_error_count, user_correction_flag,
            semantic_correction_flag, started_at, ended_at
        ) VALUES (
            'conv-cont', 1, 'acc-1', 'gemini-4-neon-high', 'T1', 'plan',
            'plan_design', 30000, 3000, 0,
            0.35, 40.0, 0, 0,
            0, '2026-12-07T00:00:00Z', '2026-12-07T00:01:00Z'
        )
        """
    )
    conn.commit()

    rec = decision_engine.recommend_decision(
        conn,
        matrix,
        prompt_text="sim, aprovo",
        conversation_id="conv-cont",
        current_model_id="gemini-4-neon-high",
        context_tokens=40_000,
        settings_cfg={"poolPreference": "gemini_first"},
    )
    assert rec["is_continuation"] is True
    assert rec["severity"] == "aligned"
    assert rec["should_notify"] is False


def test_warm_cache_zero_errors_blocks_spurious_underpowered(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    conn.execute(
        "INSERT OR REPLACE INTO sessions (conversation_id, account_id, is_subagent, last_active_at) VALUES ('conv-warm', 'acc-1', 0, '2026-12-07T00:05:00Z')"
    )
    conn.execute(
        """
        INSERT INTO tasks (
            conversation_id, task_seq, account_id, model_id, tier, task_archetype,
            task_category, input_tokens, output_tokens, cache_read_tokens,
            usd_equivalent, duration_sec, tool_error_count, user_correction_flag,
            semantic_correction_flag, started_at, ended_at
        ) VALUES (
            'conv-warm', 1, 'acc-1', 'gemini-4-neon-low', 'T2', 'code_edit',
            'backend_logic', 110000, 2000, 90000,
            0.15, 25.0, 0, 0,
            0, '2026-12-07T00:00:00Z', '2026-12-07T00:01:00Z'
        )
        """
    )
    conn.commit()

    rec = decision_engine.recommend_decision(
        conn,
        matrix,
        prompt_text="atualize o plano",
        conversation_id="conv-warm",
        current_model_id="gemini-4-neon-low",
        context_tokens=110_000,
        settings_cfg={"poolPreference": "gemini_first"},
    )
    assert rec["should_notify"] is False


def test_last_checklist_step_suppresses_compact_handoff(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    conn.execute(
        "INSERT OR REPLACE INTO sessions (conversation_id, account_id, is_subagent, last_active_at) VALUES ('conv-last', 'acc-1', 0, '2026-12-07T00:05:00Z')"
    )
    conn.execute(
        """
        INSERT INTO checklist_steps (
            conversation_id, root_task_seq, step_order, title, normalized_title,
            status, step_category, first_seen_at, last_updated_at
        ) VALUES (
            'conv-last', 1, 1, 'Finalizar PR', 'finalizar pr',
            'in_progress', 'git_release',
            '2026-12-07T00:00:00Z', '2026-12-07T00:05:00Z'
        )
        """
    )
    conn.commit()

    rec = decision_engine.recommend_decision(
        conn,
        matrix,
        prompt_text="finalize o PR agora",
        conversation_id="conv-last",
        current_model_id="gemini-4-neon-low",
        context_tokens=155_000,
        settings_cfg={"poolPreference": "gemini_first"},
    )
    assert rec["severity"] != "compact_handoff"


def test_horizon_cliff_gate_prefers_hydrogen_high_on_bounded_code_and_neon_on_long_or_debug(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    # Bounded 3-step backend_logic at 25k ctx -> Hydrogen High wins on cost
    bounded = decision_engine.optimize_checklist_models(
        conn,
        matrix,
        steps=[{"step_category": "backend_logic"}] * 3,
        current_model_id="",
        context_tokens=25_000,
    )
    assert bounded["recommended_model_id"] == "gemini-4-hydrogen-high"

    # Dense debug_fix -> Horizon Cliff Gate penalizes Hydrogen, Neon wins
    debug_res = decision_engine.optimize_checklist_models(
        conn,
        matrix,
        steps=[{"step_category": "debug_fix"}] * 3,
        current_model_id="",
        context_tokens=25_000,
    )
    assert "neon" in str(debug_res["recommended_model_id"])

    # Long horizon (>= 8 steps) -> Horizon Cliff Gate penalizes Hydrogen, Neon wins
    long_res = decision_engine.optimize_checklist_models(
        conn,
        matrix,
        steps=[{"step_category": "backend_logic"}] * 8,
        current_model_id="",
        context_tokens=25_000,
    )
    assert "neon" in str(long_res["recommended_model_id"])
