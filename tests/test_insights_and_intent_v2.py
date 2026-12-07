from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from core import db, insights, intent, pricing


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


def test_insights_respects_gemini_first_and_stale_advisory_ttl():
    now = datetime.now(timezone.utc)
    ts_stale = (now - timedelta(minutes=45)).strftime("%Y-%m-%dT%H:%M:%SZ")
    ts_fresh = (now - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # Case 1: gemini=40%, claude_gpt=95%, poolPreference='gemini_first' -> NO 'insight-idle-claude-gpt' card
    # AND live_advisory 45m old -> NO 'insight-overkill-model' card
    state1 = {
        "settings": {"poolPreference": "gemini_first"},
        "accounts": [{"id": "acc-1", "label": "Main", "is_active": True}],
        "quota_status": [
            {
                "account_id": "acc-1",
                "is_active": True,
                "windows": [
                    {"pool": "gemini", "window_type": "5h", "estimated_remaining_pct": 40.0},
                    {"pool": "claude_gpt", "window_type": "5h", "estimated_remaining_pct": 95.0},
                ],
            }
        ],
        "live_advisory": {
            "ts": ts_stale,
            "severity": "overkill",
            "should_notify": True,
            "recommended_model_id": "gemini-4-hydrogen-low",
        },
    }
    cards1 = insights.build_actionable_insights(state1)
    ids1 = {c["id"] for c in cards1}
    assert "insight-idle-claude-gpt" not in ids1
    assert "insight-overkill-model" not in ids1

    # Case 2: fresh live_advisory severity='underpowered', should_notify=True -> surfaces underpowered card
    state2 = {
        "settings": {"poolPreference": "gemini_first"},
        "live_advisory": {
            "ts": ts_fresh,
            "severity": "underpowered",
            "should_notify": True,
            "recommended_model_id": "gemini-4-neon-high",
        },
    }
    cards2 = insights.build_actionable_insights(state2)
    ids2 = {c["id"] for c in cards2}
    assert "insight-underpowered-model" in ids2


def test_evaluate_step_advisory_uses_viterbi_dp_and_eliminates_ping_pong(
    conn: sqlite3.Connection, matrix: dict[str, object]
):
    conn.execute(
        "INSERT OR REPLACE INTO sessions (conversation_id, account_id, is_subagent, last_active_at) VALUES ('conv-dp', 'acc-1', 0, '2026-12-07T00:05:00Z')"
    )
    steps = [
        (1, "Rodar testes", "rodar testes", "in_progress", "test_verify"),
        (2, "Implementar servico", "implementar servico", "pending", "backend_logic"),
        (3, "Corrigir regressao", "corrigir regressao", "pending", "debug_fix"),
    ]
    for order, title, norm, status, cat in steps:
        conn.execute(
            """
            INSERT INTO checklist_steps (
                conversation_id, root_task_seq, step_order, title, normalized_title,
                status, step_category, first_seen_at, last_updated_at
            ) VALUES (
                'conv-dp', 1, ?, ?, ?, ?, ?,
                '2026-12-07T00:00:00Z', '2026-12-07T00:05:00Z'
            )
            """,
            (order, title, norm, status, cat),
        )
    conn.commit()

    adv = intent.evaluate_step_advisory(
        conn,
        matrix,
        "conv-dp",
        "gemini-4-neon-low",
        95_000,
        {"poolPreference": "gemini_first"},
    )
    assert adv is not None
    assert adv["should_notify"] is False
    assert adv["viterbi_plan"] is not None
    assert adv["viterbi_plan"]["should_switch_now"] is False
