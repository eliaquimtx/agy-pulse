from __future__ import annotations

import json
from pathlib import Path

from core import bandit, db, llm_refiner, pricing, settings


def test_api_key_protected_at_rest_and_sanitized_for_ui(tmp_path: Path):
    settings_path = tmp_path / "settings.json"
    secret = "AIzaSyTestSecretKey1234567890wXYZ"

    saved = settings.save_settings(
        {
            "predictor": {
                "llmRefiner": {
                    "enabled": True,
                    "provider": "gemini_api",
                    "model": "gemini-2.5-flash",
                    "apiKey": secret,
                }
            }
        },
        settings_path,
    )

    raw_disk = settings_path.read_text(encoding="utf-8")
    assert secret not in raw_disk
    raw_json = json.loads(raw_disk)
    ref_disk = raw_json["predictor"]["llmRefiner"]
    enc = ref_disk["apiKeyEncrypted"]
    assert enc.startswith(("dpapi:", "obf1:"))
    assert settings.unprotect_secret(enc) == secret
    assert "apiKey" not in ref_disk

    ui_cfg = settings.sanitize_settings_for_ui(saved)
    ref_ui = ui_cfg["predictor"]["llmRefiner"]
    assert "apiKey" not in ref_ui
    assert "apiKeyEncrypted" not in ref_ui
    assert ref_ui["hasApiKey"] is True
    assert ref_ui["apiKeyHint"].startswith("AIza")
    assert ref_ui["apiKeyHint"].endswith("wXYZ")
    assert secret not in json.dumps(ui_cfg)

    # Resolver in llm_refiner retrieves the decrypted key
    resolved_key, resolved_err, resolved_src = llm_refiner._resolve_cfg_api_key(saved["predictor"]["llmRefiner"])
    assert resolved_key == secret
    assert resolved_err is None
    assert "protegida" in resolved_src

    # Explicit clear removes the stored encrypted key
    cleared = settings.save_settings(
        {"predictor": {"llmRefiner": {"clearApiKey": True}}},
        settings_path,
    )
    ui_cleared = settings.sanitize_settings_for_ui(cleared)
    assert ui_cleared["predictor"]["llmRefiner"]["hasApiKey"] is False
    assert ui_cleared["predictor"]["llmRefiner"]["apiKeyHint"] == ""
    cleared_key, _, _ = llm_refiner._resolve_cfg_api_key(cleared["predictor"]["llmRefiner"])
    assert not cleared_key


def test_bandit_auto_profile_and_t3_guardrail_on_complex_tasks(tmp_path: Path):
    db_path = tmp_path / "t.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO bandit_hierarchy_state
              (scope_level, scope_key, context_bucket, tier, model_id,
               alpha, beta, n_samples, ewma_cost_usd, ewma_quota_5h_pct, updated_at)
            VALUES
              ('task_category', 'plan_design', 'all', 'T1', 'gemini-4-neon-high',     30.0, 3.0, 31, 0.90, 2.5, '2026-12-07T12:00:00Z'),
              ('step_category', 'plan_design', 'all', 'T3', 'gemini-4-hydrogen-low',  12.0, 2.0, 12, 0.08, 0.3, '2026-12-07T12:00:00Z'),
              ('task_category', 'git_release', 'all', 'T3', 'gemini-4-hydrogen-low',  10.0, 2.0, 10, 0.12, 0.4, '2026-12-07T12:00:00Z'),
              ('task_category', 'git_release', 'all', 'T1', 'gemini-4-neon-high',     10.0, 2.0, 10, 0.95, 2.8, '2026-12-07T12:00:00Z')
            """
        )
        conn.commit()
        matrix = pricing.load_matrix()

        bwk_override = (
            "acc-1",
            {"gemini": {"pressure": 1.5, "remaining_5h_pct": 80.0, "remaining_weekly_pct": 85.0}},
        )

        rec_plan = bandit.recommend_hierarchical(
            conn,
            matrix,
            scope_level="task_category",
            scope_key="plan_design",
            lambda_profile="auto",
            min_tasks=0,
            bwk_state_override=bwk_override,
            skip_refresh=True,
        )
        assert rec_plan["recommended_model_id"] != "gemini-4-hydrogen-low"
        assert rec_plan["category_total_samples"] >= 31

        rec_git = bandit.recommend_hierarchical(
            conn,
            matrix,
            scope_level="task_category",
            scope_key="git_release",
            lambda_profile="auto",
            min_tasks=0,
            bwk_state_override=bwk_override,
            skip_refresh=True,
        )
        assert rec_git["recommended_model_id"] == "gemini-4-hydrogen-low"
    finally:
        conn.close()
