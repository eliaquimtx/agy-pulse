"""Tests for privacy-preserving priors distillation and cold-start warm blending."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from core import bandit, db, predictor, priors


def _seed_temp_db(db_path: Path) -> None:
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO accounts (id, label, color_token, is_active, created_at)
            VALUES ('acc-eliaquim', 'eliaquim@gmail.com', 'blue', 1, '2026-12-01T00:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO sessions (conversation_id, account_id, repo_name, is_subagent, last_active_at)
            VALUES ('conv-1', 'acc-eliaquim', 'secret-corp', 0, '2026-12-01T10:02:00Z')
            """
        )
        for i in range(15):
            conn.execute(
                """
                INSERT INTO tasks (
                    conversation_id, task_seq, account_id, project_name,
                    task_archetype, task_category, tier, model_id,
                    prompt_preview, started_at, ended_at,
                    input_tokens, output_tokens, cache_read_tokens,
                    usd_equivalent, subagent_usd_equivalent,
                    quota_pct_delta, inference_calls, duration_sec
                ) VALUES (
                    'conv-1', ?, 'acc-eliaquim', 'secret-corp',
                    'code_edit', 'backend_logic', 'T2', 'gemini-4-neon-low',
                    'my secret password for secret-corp', '2026-12-01T10:00:00Z', '2026-12-01T10:02:00Z',
                    4000, 1200, 2000,
                    0.08, 0.0,
                    1.5, 4, 120.0
                )
                """,
                (i + 1,),
            )
        conn.execute(
            """
            INSERT INTO bandit_state (
                task_archetype, context_bucket, tier, model_id,
                alpha, beta, ewma_cost_usd, ewma_duration_sec, sample_count, updated_at
            ) VALUES (
                'code_edit', 'medium', 'T2', 'gemini-4-neon-low',
                25.0, 5.0, 0.09, 110.0, 28, '2026-12-01T10:00:00Z'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO bandit_hierarchy_state (
                scope_level, scope_key, context_bucket, tier, model_id,
                alpha, beta, n_samples, n_direct_votes, n_inherited_votes,
                ewma_cost_usd, ewma_quota_5h_pct, avg_steps_per_unit, avg_turns_per_unit, updated_at
            ) VALUES (
                'task_category', 'backend_logic', 'all', 'T2', 'gemini-4-neon-low',
                20.0, 4.0, 22, 10, 12,
                0.085, 1.4, 4.0, 2.0, '2026-12-01T10:00:00Z'
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def test_export_priors_strips_all_pii_and_damps_weights(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    out_path = tmp_path / "priors.json"
    _seed_temp_db(db_path)

    payload = priors.export_priors_from_db(db_path, out_path, prior_weight_cap=8.0)

    assert out_path.exists()
    raw = out_path.read_text(encoding="utf-8")
    for forbidden in ("secret-corp", "password", "eliaquim", "acc-eliaquim", "C:\\Users\\"):
        assert forbidden.lower() not in raw.lower()

    assert priors.validate_priors_payload(payload) == []
    assert payload["schema_version"] == 1
    assert payload["source_task_count"] == 15
    assert payload["prior_weight_cap"] == 8.0

    assert len(payload["bandit_arms"]) >= 1
    for arm in payload["bandit_arms"]:
        n_eff = float(arm["alpha"]) + float(arm["beta"]) - 2.0
        assert n_eff <= 8.0 + 1e-6

    assert len(payload["hierarchy_arms"]) >= 1
    for arm in payload["hierarchy_arms"]:
        n_eff = float(arm["alpha"]) + float(arm["beta"]) - 2.0
        assert n_eff <= 8.0 + 1e-6

    assert "backend_logic" in payload["category_priors"]
    cat = payload["category_priors"]["backend_logic"]
    assert cat["sample_count"] == 15
    assert cat["p50_cost_usd"] > 0


def test_validate_priors_rejects_unknown_keys_and_paths() -> None:
    bad_payload: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": "2026-12-08",
        "source_task_count": 10,
        "prior_weight_cap": 8.0,
        "bandit_arms": [
            {
                "archetype": "secret_repo_archetype",
                "context_bucket": "medium",
                "tier": "T2",
                "model_id": "gemini-4-neon-low",
                "alpha": 5.0,
                "beta": 2.0,
                "avg_cost_usd": 0.05,
                "avg_duration_sec": 60.0,
                "avg_quota_pct": 1.0,
                "weight": 5.0,
            }
        ],
        "hierarchy_arms": [
            {
                "level": "task_category",
                "key": "C:\\Users\\alice\\repo",
                "context_bucket": "all",
                "tier": "T2",
                "model_id": "user@example.com",
                "alpha": 3.0,
                "beta": 2.0,
                "avg_cost_usd": 0.05,
                "avg_duration_sec": 60.0,
                "avg_quota_pct": 1.0,
                "weight": 3.0,
            }
        ],
        "category_priors": {
            "550e8400-e29b-41d4-a716-446655440000": {
                "sample_count": 3,
                "p50_tokens": 1000,
                "p90_tokens": 2000,
                "p50_cost_usd": 0.05,
                "p90_cost_usd": 0.1,
                "p50_duration_sec": 40.0,
                "p50_quota_pct": 1.0,
            }
        },
    }
    violations = priors.validate_priors_payload(bad_payload)
    assert len(violations) >= 4
    joined = "\n".join(violations).lower()
    assert "archetype" in joined or "unknown" in joined
    assert "path" in joined or "email" in joined or "uuid" in joined


def test_bandit_and_predictor_warm_start_from_shipped_priors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shipped_path = tmp_path / "priors.json"
    shipped_payload = {
        "schema_version": 1,
        "generated_at": "2026-12-08",
        "source_task_count": 50,
        "prior_weight_cap": 8.0,
        "bandit_arms": [
            {
                "archetype": "code_edit",
                "context_bucket": "medium",
                "tier": "T2",
                "model_id": "gemini-4-neon-low",
                "alpha": 7.5,
                "beta": 1.5,
                "avg_cost_usd": 0.07,
                "avg_duration_sec": 95.0,
                "avg_quota_pct": 1.2,
                "weight": 7.0,
            }
        ],
        "hierarchy_arms": [
            {
                "level": "task_category",
                "key": "backend_logic",
                "context_bucket": "all",
                "tier": "T2",
                "model_id": "gemini-4-neon-low",
                "alpha": 7.0,
                "beta": 1.5,
                "avg_cost_usd": 0.07,
                "avg_duration_sec": 95.0,
                "avg_quota_pct": 1.2,
                "weight": 6.5,
            }
        ],
        "category_priors": {
            "backend_logic": {
                "sample_count": 20,
                "p50_tokens": 8000,
                "p90_tokens": 18000,
                "p50_cost_usd": 0.12,
                "p90_cost_usd": 0.25,
                "p50_duration_sec": 140.0,
                "p50_quota_pct": 1.8,
            }
        },
    }
    shipped_path.write_text(json.dumps(shipped_payload), encoding="utf-8")
    monkeypatch.setattr(priors, "DEFAULT_PRIORS_PATH", shipped_path)
    priors._PRIORS_CACHE.clear()

    empty_db = tmp_path / "empty.db"
    db.init_db(empty_db)
    conn = db.connect(empty_db)
    try:
        # 1. Cold-start bandit arms should be populated from shipped priors
        arms = bandit._load_arms_for_query(conn, "code_edit", "medium")
        assert len(arms) == 1
        assert arms[0]["model_id"] == "gemini-4-neon-low"
        assert float(arms[0]["alpha"]) > 1.0

        # 2. Cold-start hierarchy arms should be populated from shipped priors
        h_arms = bandit._load_hierarchy_arms(conn, "task_category", "backend_logic", "all")
        assert "gemini-4-neon-low" in h_arms
        assert float(h_arms["gemini-4-neon-low"]["alpha"]) > 1.0

        # 3. Cold-start predictor category stats should fall back to shipped priors
        stats = predictor._category_historical_stats(conn, "backend_logic")
        assert stats["usd_p50"] == pytest.approx(0.12, rel=1e-3)
        assert stats["dur_p50"] == pytest.approx(140.0, rel=1e-3)

        # 4. Once local samples reach >= _COLD_START_MIN_SAMPLES, local overrides shipped smoothly
        conn.execute(
            """
            INSERT INTO bandit_state (
                task_archetype, context_bucket, tier, model_id,
                alpha, beta, ewma_cost_usd, ewma_duration_sec, sample_count, updated_at
            ) VALUES (
                'code_edit', 'medium', 'T2', 'gemini-4-neon-low',
                2.0, 12.0, 0.50, 300.0, 12, '2026-12-08T10:00:00Z'
            )
            """
        )
        conn.commit()
        arms_local = bandit._load_arms_for_query(conn, "code_edit", "medium")
        assert len(arms_local) == 1
        # Local beta=12 dominates shipped alpha=7.5 (shipped weight -> 0 at sample_count >= 10)
        assert float(arms_local[0]["beta"]) > float(arms_local[0]["alpha"])
        assert float(arms_local[0]["ewma_cost_usd"]) == pytest.approx(0.50, rel=1e-2)
    finally:
        conn.close()
