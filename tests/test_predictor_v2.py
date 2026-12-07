from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from core import db, predictor, pricing


@pytest.fixture
def conn(tmp_path):
    db_path = tmp_path / "predictor_v2.db"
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


@pytest.fixture
def matrix():
    return pricing.load_matrix()


def test_cqr_calibrates_p85_coverage_near_85_pct_and_handles_empty_db(conn):
    empty = predictor.compute_conformal_multipliers(conn, "backend_logic")
    assert empty["method"] == "prior"
    assert float(empty["mult_p85"]) > 1.0

    # Seed 50 resolved prediction_runs where actual ~ 0.6 * pred_p50 (over-prediction bias)
    base = datetime(2026, 12, 1, 10, 0, 0, tzinfo=timezone.utc)
    ratios = []
    for i in range(50):
        pred_p50 = 1.0
        # Spread around 0.60 (from 0.45 to 0.78)
        ratio = 0.45 + (i % 10) * 0.035
        ratios.append(ratio)
        actual = pred_p50 * ratio
        ts = (base + timedelta(hours=i)).isoformat()
        conn.execute(
            """
            INSERT INTO prediction_runs (
                created_at, source, classifier_mode, account_id, inferred_category,
                pred_usd_p50, pred_usd_p85, resolved_at, actual_usd
            )
            VALUES (?, 'simulator', 'heuristic', 'acc-1', 'backend_logic', ?, 1.5, ?, ?)
            """,
            (ts, pred_p50, ts, actual),
        )
    conn.commit()

    cqr = predictor.compute_conformal_multipliers(conn, "backend_logic")
    assert cqr["method"] == "cqr"
    assert float(cqr["mult_p50"]) < 0.85
    # Verify calibrated P85 covers ~80-92% of residuals (not 99%!)
    covered = sum(1 for r in ratios if r <= float(cqr["mult_p85"]))
    coverage = covered / len(ratios)
    assert 0.78 <= coverage <= 0.94


def test_burst_decay_reduces_false_runway_alarm_when_idle():
    # Velocity 35%/h from 15m burst, 0 inflight chats
    _, _, _, active_breach = predictor._project_runway_metrics(
        40.0, 2.0, 35.0, 10.0, idle_minutes=0.0
    )
    _, _, _, idle_breach = predictor._project_runway_metrics(
        40.0, 2.0, 35.0, 10.0, idle_minutes=35.0
    )
    assert idle_breach < active_breach * 0.5


def test_surplus_alert_blocked_when_weekly_quota_tight(conn):
    forecast = {
        "pools": {
            "gemini": {
                "remaining_5h_pct": 45.0,
                "hours_to_reset": 1.0,
                "velocity_pct_per_hour_p50": 5.0,
                "breach_prob_pct": 5.0,
                "weekly_breach_prob_pct": 70.0,
                "remaining_weekly_pct": 18.0,
            },
            "claude_gpt": {
                "remaining_5h_pct": 90.0,
                "hours_to_reset": 1.0,
                "velocity_pct_per_hour_p50": 0.0,
                "breach_prob_pct": 0.0,
                "weekly_breach_prob_pct": 5.0,
                "remaining_weekly_pct": 95.0,
            },
        }
    }
    pacing = predictor.compute_pacing_and_spillover(
        conn, "acc-1", forecast, settings_cfg={"poolPreference": "gemini_first"}
    )
    assert pacing["surplus_by_pool"]["gemini"]["surplus_alert"] is False
    # claude_gpt surplus also gated when poolPreference=gemini_first
    assert pacing["surplus_by_pool"]["claude_gpt"]["surplus_alert"] is False


def test_simulate_prompt_uses_decision_engine_and_pool_preference(conn, matrix):
    sim = predictor.simulate_prompt(
        conn,
        matrix,
        prompt_text="Implement feature X",
        settings_cfg={"poolPreference": "gemini_first"},
    )
    assert sim["recommended_model_id"]
    assert all(
        m["pool"] == "gemini"
        for m in sim["models"]
        if m["model_id"] == sim["recommended_model_id"]
    )
