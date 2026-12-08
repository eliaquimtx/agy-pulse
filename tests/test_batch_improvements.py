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


def test_step_advisory_does_not_escalate_light_test_step_on_t2(tmp_path: Path) -> None:
    from core import intent

    db_path = tmp_path / "telemetry.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO bandit_hierarchy_state
              (scope_level, scope_key, context_bucket, tier, model_id, alpha, beta, n_samples, ewma_cost_usd, ewma_quota_5h_pct, updated_at)
            VALUES
              ('step_category', 'test_verify', 'all', 'T1', 'gemini-4-neon-high',   14.0, 2.0, 14, 1.20, 3.0, '2026-12-07T12:00:00Z'),
              ('step_category', 'test_verify', 'all', 'T2', 'gemini-4-neon-medium', 12.0, 3.0, 13, 0.45, 1.2, '2026-12-07T12:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO checklist_steps
              (conversation_id, root_task_seq, step_order, title, normalized_title, status, step_category, first_seen_at, last_updated_at)
            VALUES
              ('conv-test-step', 1, 1, 'Executar testes Python e Node', 'executar testes python e node', 'in_progress', 'test_verify', '2026-12-07T15:00:00Z', '2026-12-07T15:01:00Z'),
              ('conv-test-step', 1, 2, 'Sincronizar com plugin', 'sincronizar com plugin', 'pending', 'ops', '2026-12-07T15:00:00Z', '2026-12-07T15:01:00Z')
            """
        )
        conn.commit()
        matrix = pricing.load_matrix()
        adv = intent.evaluate_step_advisory(
            conn,
            matrix,
            conversation_id="conv-test-step",
            current_model_id="gemini-4-neon-medium",
            context_tokens=42_000,
            settings_cfg=settings.DEFAULT_SETTINGS,
        )
        assert adv is not None
        assert adv["severity"] in ("aligned", "keep_cache")
        assert adv["severity"] != "underpowered"
    finally:
        conn.close()


def test_llm_refiner_supports_extended_cloud_providers() -> None:
    for raw_prov, expected_prov, expected_env in (
        ("openrouter", "openrouter", "OPENROUTER_API_KEY"),
        ("claude", "anthropic", "ANTHROPIC_API_KEY"),
        ("groq", "groq", "GROQ_API_KEY"),
        ("grok", "xai", "XAI_API_KEY"),
        ("hf", "huggingface", "HF_TOKEN"),
    ):
        cfg = llm_refiner._normalize_cfg(
            {"provider": raw_prov, "endpoint": "http://127.0.0.1:11434", "model": ""}
        )
        assert cfg["provider"] == expected_prov
        assert cfg["provider"] in llm_refiner.VALID_PROVIDERS
        assert "127.0.0.1" not in cfg["endpoint"]
        assert cfg["apiKeyEnvVar"] == expected_env
        assert cfg["model"]


def test_classify_error_event_and_history_adjustment_insights(tmp_path: Path) -> None:
    from core import queries, transcript

    e1 = transcript.classify_error_event(
        "GENERIC",
        "no edits were applied; fix these and send all the edits again:\n- edit 1: target content not found in the file",
    )
    assert e1["type"] == "edit_target_mismatch"
    assert e1["cause"] == "model"

    e2 = transcript.classify_error_event("GENERIC", "file does not exist")
    assert e2["type"] == "file_not_found"
    assert e2["cause"] == "instruction"

    e3 = transcript.classify_error_event(
        "ERROR_MESSAGE",
        "API error (attempt 1): stream reading error: read tcp [2804:14c::1]:443: wsarecv",
    )
    assert e3["type"] == "network_api_error"
    assert e3["cause"] == "infra"
    assert "2804:14c" not in str(e3["hint"])

    db_path = tmp_path / "telemetry.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        extra = json.dumps({"adjustments": [e1], "adjustments_checked": True})
        conn.execute(
            """
            INSERT INTO sessions (conversation_id, account_id, project_name, last_active_at)
            VALUES ('conv-adj', 'acc-1', 'agy-pulse', '2026-12-07T15:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO tasks
              (conversation_id, task_seq, account_id, started_at, ended_at, duration_sec,
               model_id, tier, task_archetype, inference_calls, tool_calls, tool_error_count,
               usd_equivalent, extra_json)
            VALUES
              ('conv-adj', 1, 'acc-1', '2026-12-07T15:00:00Z', '2026-12-07T15:02:00Z', 120.0,
               'gemini-4-neon-medium', 'T2', 'code_edit', 5, 4, 1, 0.40, ?)
            """,
            (extra,),
        )
        conn.commit()
    finally:
        conn.close()

    res = queries.query_tasks_explorer({"period": "30d"}, db_path=db_path)
    ins = res["adjustment_insights"]
    assert ins["total_adjusted_tasks"] == 1
    assert ins["top_types"][0]["type"] == "edit_target_mismatch"
    assert res["rows"][0]["adjustments"][0]["type"] == "edit_target_mismatch"
