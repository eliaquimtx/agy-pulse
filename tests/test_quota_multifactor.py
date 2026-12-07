from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core import db, quota


@pytest.fixture
def conn(tmp_path):
    db_path = tmp_path / "quota_multifactor.db"
    db.init_db(db_path)
    c = db.connect(db_path)
    c.execute(
        """
        INSERT OR IGNORE INTO accounts (id, label, plan_tier, color_token, is_active)
        VALUES ('acc-1', 'Conta 1', 'pro', 'blue', 1)
        """
    )
    c.commit()
    yield c
    c.close()


def test_multifactor_ridge_learns_over_200k_premium_and_eliminates_negative_bias(conn):
    base = datetime(2026, 12, 7, 10, 0, 0, tzinfo=timezone.utc)
    rem = 1.0
    conn.execute(
        """
        INSERT INTO quota_snapshots (ts, account_id, pool, window_type, remaining_fraction, source)
        VALUES (?, 'acc-1', 'gemini', '5h', ?, 'manual')
        """,
        (base.isoformat(), rem),
    )

    # Seed 8 calibration intervals inside the same 5h window:
    # 4 intervals at <=120k burning 1.0%/USD (3.0 USD -> 3.0% drop)
    # 4 intervals at >=240k burning 2.2%/USD (3.0 USD -> 6.6% drop, including subagent spend)
    for idx in range(8):
        is_long = idx >= 4
        t_step = base + timedelta(minutes=15 * idx + 5)
        t_snap = base + timedelta(minutes=15 * idx + 12)
        conv_id = f"conv-{idx}"
        conn.execute(
            """
            INSERT INTO sessions (conversation_id, account_id, is_subagent, last_active_at)
            VALUES (?, 'acc-1', 0, ?)
            """,
            (conv_id, t_step.isoformat()),
        )
        step_usd = 2.5 if is_long else 3.0
        sub_usd = 0.5 if is_long else 0.0
        ctx_tok = 250_000 if is_long else 110_000
        conn.execute(
            """
            INSERT INTO tasks (
                conversation_id, task_seq, account_id, model_id,
                started_at, ended_at, input_tokens, output_tokens, cache_read_tokens,
                usd_equivalent, subagent_usd_equivalent
            )
            VALUES (?, 1, 'acc-1', 'gemini-4-neon-medium', ?, ?, ?, 1500, 0, ?, ?)
            """,
            (conv_id, t_step.isoformat(), t_step.isoformat(), ctx_tok, step_usd, sub_usd),
        )
        conn.execute(
            """
            INSERT INTO steps_rollup (
                conversation_id, task_seq, step_index, ts, model_id,
                input_tokens, cache_read_tokens, output_tokens, context_tokens,
                step_usd, pool, account_id
            )
            VALUES (?, 1, 1, ?, 'gemini-4-neon-medium', ?, 0, 1500, ?, ?, 'gemini', 'acc-1')
            """,
            (conv_id, t_step.isoformat(), ctx_tok, ctx_tok, step_usd),
        )
        drop_pct = 6.6 if is_long else 3.0
        rem = max(0.0, rem - drop_pct / 100.0)
        conn.execute(
            """
            INSERT INTO quota_snapshots (ts, account_id, pool, window_type, remaining_fraction, source)
            VALUES (?, 'acc-1', 'gemini', '5h', ?, 'manual')
            """,
            (t_snap.isoformat(), rem),
        )
    conn.commit()

    rates = quota.estimate_model_burn_rates(conn, "acc-1", "gemini", "5h")
    assert "gemini-4-neon-medium" in rates
    m = rates["gemini-4-neon-medium"]
    assert float(m["rate_gt200k"]) > float(m["rate"]) * 1.35
    assert abs(float(m["bias_pct"])) < 1.5

    q_low = quota.estimate_task_quota_deltas(
        conn, "acc-1", "gemini", 1.0, model_id="gemini-4-neon-medium", context_tokens=80_000
    )
    q_hi = quota.estimate_task_quota_deltas(
        conn, "acc-1", "gemini", 1.0, model_id="gemini-4-neon-medium", context_tokens=260_000
    )
    assert float(q_hi["pct_5h"]) > float(q_low["pct_5h"]) * 1.3


def test_multifactor_ridge_cold_start_empty_db_returns_empty_without_crash(conn):
    assert quota.estimate_model_burn_rates(conn, "acc-1", "gemini", "5h") == {}
