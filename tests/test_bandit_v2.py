from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pytest

from core import bandit, db, pricing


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


def _seed_tasks(conn: sqlite3.Connection, count: int = 12) -> None:
    for i in range(count):
        cid = f"conv-seed-{i}"
        conn.execute(
            """
            INSERT OR REPLACE INTO sessions (conversation_id, account_id, is_subagent, last_active_at)
            VALUES (?, 'acc-1', 0, '2026-12-07T00:05:00Z')
            """,
            (cid,),
        )
        conn.execute(
            """
            INSERT INTO tasks (
                conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                task_category, input_tokens, output_tokens, cache_read_tokens,
                usd_equivalent, duration_sec, tool_error_count, user_correction_flag,
                semantic_correction_flag, started_at, ended_at
            ) VALUES (
                ?, 1, 'acc-1', ?, ?, 'code_edit',
                'backend_logic', 50000, 4000, 20000,
                0.25, 45.0, 0, 0,
                0, '2026-12-07T00:00:00Z', '2026-12-07T00:01:00Z'
            )
            """,
            (
                cid,
                "gemini-4-neon-low" if i < 9 else "claude-opus-5.5-high",
                "T2" if i < 9 else "T1",
            ),
        )
    conn.commit()


def test_four_context_buckets_and_semantic_correction_penalizes_t1():
    assert bandit.context_bucket_for_tokens(20_000) == "small"
    assert bandit.context_bucket_for_tokens(100_000) == "medium"
    assert bandit.context_bucket_for_tokens(200_000) == "large"
    assert bandit.context_bucket_for_tokens(260_000) == "xlarge"
    s_t1_ok, _ = bandit.compute_task_reward(
        {"tier": "T1", "tool_error_count": 0, "semantic_correction_flag": 0}, 1.0, 0.35
    )
    s_t1_bad, _ = bandit.compute_task_reward(
        {"tier": "T1", "tool_error_count": 0, "semantic_correction_flag": 1}, 1.0, 0.35
    )
    assert s_t1_bad <= s_t1_ok - 0.35


def test_tdd_pass_does_not_penalize_tool_errors():
    s, _ = bandit.compute_task_reward(
        {
            "tool_error_count": 2,
            "extra_json": json.dumps({"exec_outcome": "tdd_pass", "non_tdd_tool_errors": 0}),
        },
        1.0,
        0.35,
    )
    assert s >= 0.95


def test_dual_envelope_bwk_blocks_surplus_when_weekly_tight():
    p = bandit.compute_dual_envelope_bwk_pacer(
        rem_5h_pct=45.0,
        reset_5h="2026-12-07T07:30:00Z",
        rem_weekly_pct=18.0,
        reset_weekly="2026-12-12T00:00:00Z",
        weekly_breach_prob=65.0,
        now_dt=datetime(2026, 12, 7, 7, 0, tzinfo=timezone.utc),
    )
    assert p["pacer_mode"] != "surplus_near_reset"
    assert float(p["pressure"]) >= 1.5


def test_gemini_first_blocks_claude_warmstart_and_unlocks_only_when_all_gemini_exhausted(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    _seed_tasks(conn, count=12)
    bwk_ok = (
        "acc-1",
        {
            "gemini": {"rem_pct": 60.0, "reset_time": None, "rem_weekly_pct": 80.0, "reset_weekly": None},
            "claude_gpt": {"rem_pct": 95.0, "reset_time": None, "rem_weekly_pct": 95.0, "reset_weekly": None},
        },
    )
    rec = bandit.recommend_hierarchical(
        conn,
        matrix,
        scope_level="step_category",
        scope_key="backend_logic",
        context_tokens=50_000,
        pool_preference="gemini_first",
        bwk_state_override=bwk_ok,
    )
    assert rec["pool_policy_applied"] == "gemini_first"
    for r in rec["rankings"]:
        assert r["pool"] != "claude_gpt"
        assert not str(r["model_id"]).startswith("orch:claude-")

    # Exhaust gemini across all accounts (< 10%) -> claude_gpt unlocks as fallback
    bwk_exhausted = (
        "acc-1",
        {
            "gemini": {"rem_pct": 5.0, "reset_time": None, "rem_weekly_pct": 5.0, "reset_weekly": None},
            "claude_gpt": {"rem_pct": 90.0, "reset_time": None, "rem_weekly_pct": 90.0, "reset_weekly": None},
        },
    )
    rec_fb = bandit.recommend_hierarchical(
        conn,
        matrix,
        scope_level="step_category",
        scope_key="backend_logic",
        context_tokens=50_000,
        pool_preference="gemini_first",
        bwk_state_override=bwk_exhausted,
    )
    claude_rows = [r for r in rec_fb["rankings"] if r["pool"] == "claude_gpt" or str(r["model_id"]).startswith("orch:claude-")]
    assert len(claude_rows) >= 1
    assert any(bool(r.get("fallback_only")) for r in claude_rows)


def test_risk_stratified_exploration_only_in_low_risk_tasks(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    _seed_tasks(conn, count=12)
    # Add 1 sample for an under-explored eligible gemini model (< 8 samples)
    conn.execute(
        """
        INSERT OR REPLACE INTO sessions (conversation_id, account_id, is_subagent, last_active_at)
        VALUES ('conv-explore', 'acc-1', 0, '2026-12-07T00:05:00Z')
        """
    )
    conn.execute(
        """
        INSERT INTO tasks (
            conversation_id, task_seq, account_id, model_id, tier, task_archetype,
            task_category, input_tokens, output_tokens, cache_read_tokens,
            usd_equivalent, duration_sec, tool_error_count, user_correction_flag,
            semantic_correction_flag, started_at, ended_at
        ) VALUES (
            'conv-explore', 1, 'acc-1', 'gemini-4-hydrogen-low', 'T3', 'test_verify',
            'test_verify', 20000, 1000, 10000,
            0.05, 15.0, 0, 0,
            0, '2026-12-07T00:00:00Z', '2026-12-07T00:01:00Z'
        )
        """
    )
    conn.commit()
    bwk_ok = (
        "acc-1",
        {
            "gemini": {"rem_pct": 70.0, "reset_time": None, "rem_weekly_pct": 80.0, "reset_weekly": None},
            "claude_gpt": {"rem_pct": 95.0, "reset_time": None, "rem_weekly_pct": 95.0, "reset_weekly": None},
        },
    )

    # Critical risk -> NEVER explores
    for seed in range(50):
        rec_crit = bandit.recommend_hierarchical(
            conn,
            matrix,
            scope_level="step_category",
            scope_key="deploy_infra",
            context_tokens=40_000,
            risk_level="critical",
            exploration_seed=seed,
            bwk_state_override=bwk_ok,
        )
        assert rec_crit["is_exploration"] is False

    # Low risk -> explores in ~10% of seeds (at least once in 50 seeds, not all 50)
    explored = 0
    for seed in range(50):
        rec_low = bandit.recommend_hierarchical(
            conn,
            matrix,
            scope_level="step_category",
            scope_key="test_verify",
            context_tokens=40_000,
            risk_level="low",
            exploration_seed=seed,
            bwk_state_override=bwk_ok,
        )
        if rec_low["is_exploration"]:
            explored += 1
    assert 1 <= explored <= 20


def test_log_policy_decision_inserts_into_policy_logs(conn: sqlite3.Connection):
    row_id = bandit.log_policy_decision(
        conn,
        {
            "conversation_id": "conv-1",
            "surface": "sidepanel",
            "scope_level": "step_category",
            "scope_key": "backend_logic",
            "context_bucket": "small",
            "chosen_model_id": "gemini-4-neon-low",
            "propensity": 0.9,
            "is_exploration": False,
            "candidates": [{"model_id": "gemini-4-neon-low", "score": 0.85}],
        },
    )
    assert row_id > 0
    row = conn.execute("SELECT * FROM policy_logs WHERE id = ?", (row_id,)).fetchone()
    assert row is not None
    assert row["chosen_model_id"] == "gemini-4-neon-low"
    assert abs(float(row["propensity_chosen"]) - 0.9) < 1e-6
