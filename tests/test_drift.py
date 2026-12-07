from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core import db, drift


@pytest.fixture
def conn(tmp_path):
    db_path = tmp_path / "drift.db"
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


def test_cusum_detects_silent_model_quality_drop(conn):
    base = datetime.now(timezone.utc) - timedelta(days=5)
    conn.execute(
        """
        INSERT INTO sessions (conversation_id, account_id, is_subagent, last_active_at)
        VALUES ('conv-q', 'acc-1', 0, ?)
        """,
        (base.isoformat(),),
    )
    # 20 healthy tasks followed by 10 degraded tasks (semantic_correction_flag=1 & tool errors)
    for i in range(30):
        ts = (base + timedelta(hours=i)).isoformat()
        degraded = i >= 20
        conn.execute(
            """
            INSERT INTO tasks (
                conversation_id, task_seq, account_id, model_id,
                started_at, ended_at, input_tokens, output_tokens, cache_read_tokens,
                usd_equivalent, semantic_correction_flag, tool_error_count
            )
            VALUES ('conv-q', ?, 'acc-1', 'gemini-4-neon-low', ?, ?, 10000, 1000, 0, 0.05, ?, ?)
            """,
            (i + 1, ts, ts, 1 if degraded else 0, 3 if degraded else 0),
        )
    conn.commit()

    drifts = drift.detect_model_quality_drift(conn)
    assert any(
        d["model_id"] == "gemini-4-neon-low" and d["status"] == "drift_detected"
        for d in drifts
    )


def test_page_hinkley_replaces_fixed_12h_stale_calibration(conn):
    now = datetime.now(timezone.utc)
    # Case A: Snapshot 18h old with 0% error bias -> NO calibration_recommended
    conn.execute(
        """
        INSERT INTO quota_snapshots (
            ts, account_id, pool, window_type, remaining_fraction, source, inferred_error_pct
        )
        VALUES (?, 'acc-1', 'gemini', '5h', 0.80, 'manual', 0.0)
        """,
        ((now - timedelta(hours=18)).isoformat(),),
    )
    conn.commit()
    summary_a = drift.compute_drift_summary(conn, "acc-1")
    assert summary_a["calibration_recommended"] is False

    # Case B: 3 consecutive snapshots with inferred_error_pct = -5.0 -> Page-Hinkley triggers!
    for idx in range(1, 4):
        conn.execute(
            """
            INSERT INTO quota_snapshots (
                ts, account_id, pool, window_type, remaining_fraction, source, inferred_error_pct
            )
            VALUES (?, 'acc-1', 'gemini', '5h', ?, 'manual', -5.0)
            """,
            ((now - timedelta(hours=4 - idx)).isoformat(), 0.80 - idx * 0.10),
        )
    conn.commit()
    summary_b = drift.compute_drift_summary(conn, "acc-1")
    assert summary_b["calibration_recommended"] is True
    assert len(summary_b["quota_drifts"]) >= 1


def test_latency_drift_and_empty_db_safe(conn):
    empty = drift.compute_drift_summary(conn, "acc-1")
    assert empty["overall_status"] == "healthy"
    assert empty["calibration_recommended"] is False

    now = datetime.now(timezone.utc)
    conn.execute(
        """
        INSERT INTO sessions (conversation_id, account_id, is_subagent, last_active_at)
        VALUES ('conv-lat', 'acc-1', 0, ?)
        """,
        (now.isoformat(),),
    )
    # 20 baseline steps (3 days ago) at 400ms
    for i in range(20):
        ts = (now - timedelta(days=3) + timedelta(minutes=i)).isoformat()
        conn.execute(
            """
            INSERT INTO steps_rollup (
                conversation_id, task_seq, step_index, ts, model_id,
                latency_ms, step_usd, pool, account_id
            )
            VALUES ('conv-lat', 1, ?, ?, 'gemini-4-neon-medium', 400, 0.01, 'gemini', 'acc-1')
            """,
            (i + 1, ts),
        )
    # 10 recent steps (last 30m) at 1500ms
    for i in range(10):
        ts = (now - timedelta(minutes=30 - i)).isoformat()
        conn.execute(
            """
            INSERT INTO steps_rollup (
                conversation_id, task_seq, step_index, ts, model_id,
                latency_ms, step_usd, pool, account_id
            )
            VALUES ('conv-lat', 2, ?, ?, 'gemini-4-neon-medium', 1500, 0.01, 'gemini', 'acc-1')
            """,
            (i + 1, ts),
        )
    conn.commit()

    summary = drift.compute_drift_summary(conn, "acc-1")
    assert len(summary["latency_drifts"]) >= 1
    assert summary["latency_drifts"][0]["model_id"] == "gemini-4-neon-medium"
    assert summary["overall_status"] in ("watch", "drift_detected")
