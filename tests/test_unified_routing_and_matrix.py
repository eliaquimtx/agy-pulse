from __future__ import annotations

import json
from pathlib import Path

from core import db, decision_engine, paths, pricing, queries, taxonomy


def test_user_matrix_precedence_and_corrupt_fallback(tmp_path: Path, monkeypatch) -> None:
    user_path = tmp_path / "model-matrix.user.json"
    monkeypatch.setenv("AGY_PULSE_USER_MATRIX", str(user_path))
    bundled = pricing.load_matrix()
    assert bundled.get("_matrix_source") == "bundled"

    # 1. Newer user override wins
    newer = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    newer["last_verified"] = "2099-01-01"
    # Validation must reject >2 days in future
    ok_future, errs_future, _ = pricing.validate_model_matrix(newer)
    assert not ok_future and any("future" in e.lower() for e in errs_future)

    newer["last_verified"] = bundled["last_verified"]
    res = pricing.save_user_matrix(newer, markdown_summary="# Custom Matrix")
    assert res["ok"] is True
    assert res["source"] == "user_override"
    loaded = pricing.load_matrix()
    assert loaded.get("_matrix_source") == "user_override"
    assert pricing.check_matrix_health(loaded)["source"] == "user_override"

    # 2. Older user override yields to newer bundled release
    older = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    older["last_verified"] = "2020-01-01"
    user_path.write_text(json.dumps(older), encoding="utf-8")
    loaded_old = pricing.load_matrix()
    assert loaded_old.get("_matrix_source") == "bundled"
    assert loaded_old.get("_user_override_older") is True

    # 3. Corrupt user JSON falls back cleanly without raising
    user_path.write_text("{corrupt json", encoding="utf-8")
    loaded_corrupt = pricing.load_matrix()
    assert loaded_corrupt.get("_matrix_source") == "bundled"

    # 4. Reset removes override and sync stamp changes
    pricing.save_user_matrix(newer)
    stamp_before = paths.get_sync_stamp(tmp_path / "t.db", tmp_path / "s.json")["version"]
    rst = pricing.reset_user_matrix()
    assert rst["ok"] is True and rst["source"] == "bundled"
    assert not user_path.exists()
    stamp_after = paths.get_sync_stamp(tmp_path / "t.db", tmp_path / "s.json")["version"]
    assert stamp_before != stamp_after


def test_validate_model_matrix_rejects_sunset_or_dominated_primary() -> None:
    bundled = pricing.load_matrix()
    bad = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    bad["tiers"]["T2"]["primary"] = "gemini-4-hydrogen-medium"  # pareto_dominated
    ok, errs, _ = pricing.validate_model_matrix(bad)
    assert not ok and any("pareto_dominated" in e for e in errs)

    bad2 = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    bad2["tiers"]["T1"]["primary"] = "gemini-4-argon-high"  # sunset
    ok2, errs2, _ = pricing.validate_model_matrix(bad2)
    assert not ok2 and any("active" in e for e in errs2)


def test_viterbi_cold_start_and_hierts_winner_alignment(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    db.init_db(db_path)
    matrix = pricing.load_matrix()
    conn = db.connect(db_path)
    try:
        steps = [
            {"step_category": "backend_logic"},
            {"step_category": "backend_logic"},
            {"step_category": "test_verify"},
        ]
        res = decision_engine.optimize_checklist_models(
            conn,
            matrix,
            steps,
            current_model_id="",
            context_tokens=20_000,
            hierts_winners={"backend_logic": "gemini-4-neon-medium"},
        )
        assert res["reason"] == "viterbi_cold_start_optimal"
        assert res["should_switch_now"] is False
        assert len(res["optimal_sequence"]) == 3
        assert res["recommended_model_id"] == res["optimal_sequence"][0]
        assert "gemini-4-neon-medium" in res["optimal_sequence"]
    finally:
        conn.close()


def test_resolve_single_model_unwraps_composite_orchestrator_arm() -> None:
    matrix = pricing.load_matrix()
    rec = {
        "mode": "bandit",
        "maturity": "mature",
        "recommended_model_id": "orch:gemini-4-neon-high+gemini-4-hydrogen-low",
        "recommended_tier": "T1",
        "recommended_pool": "gemini",
        "confidence": 0.88,
        "rankings": [
            {
                "model_id": "orch:gemini-4-neon-high+gemini-4-hydrogen-low",
                "score": 0.95,
                "tier": "T1",
                "pool": "gemini",
                "n_obs": 20,
            },
            {
                "model_id": "gemini-4-neon-medium",
                "score": 0.87,
                "tier": "T2",
                "pool": "gemini",
                "n_obs": 18,
            },
        ],
    }
    resolved = queries.resolve_single_model_from_hierts(rec, matrix)
    assert resolved["recommended_model_id"] == "gemini-4-neon-medium"
    orch = resolved.get("orchestrator_alternative")
    assert isinstance(orch, dict)
    assert orch["arm_id"] == "orch:gemini-4-neon-high+gemini-4-hydrogen-low"
    assert orch["planner_model_id"] == "gemini-4-neon-high"
    assert orch["executor_model_id"] == "gemini-4-hydrogen-low"


def test_get_planning_context_returns_unified_routing_viterbi_and_filtered_adjustments(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "telemetry.db"
    cfg_path = tmp_path / "settings.json"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        conn.execute(
            "INSERT OR IGNORE INTO sessions (conversation_id, project_name, is_subagent) VALUES ('c1', 'demo', 0)"
        )
        adjs_1 = json.dumps(
            {
                "adjustments": [
                    {"type": "user_correction", "cause": "instruction", "count": 2, "hint": "Specify exact file"},
                    {"type": "tool_error_edit", "cause": "model", "count": 1, "hint": "Target mismatch"},
                    {"type": "rate_limit_retry", "cause": "infra", "count": 3, "hint": "429 retry"},
                ]
            }
        )
        conn.execute(
            """
            INSERT INTO tasks (
                conversation_id, task_seq, project_name, model_id, task_archetype, task_category,
                input_tokens, output_tokens, context_after_tokens,
                usd_equivalent, quota_pct_delta, tool_error_count,
                extra_json, edited_files_json, started_at
            ) VALUES (
                'c1', 1, 'demo', 'gemini-4-neon-low', 'code_edit', 'backend_logic',
                15000, 2000, 30000, 0.05, 0.4, 1,
                ?, '["core/queries.py"]', datetime('now')
            )
            """,
            (adjs_1,),
        )
        # Malformed edited_files_json row must not crash
        conn.execute(
            """
            INSERT INTO tasks (
                conversation_id, task_seq, project_name, model_id, task_archetype, task_category,
                input_tokens, output_tokens, context_after_tokens,
                usd_equivalent, quota_pct_delta, tool_error_count,
                extra_json, edited_files_json, started_at
            ) VALUES (
                'c1', 2, 'demo', 'gemini-4-hydrogen-low', 'code_edit', 'test_verify',
                8000, 1000, 15000, 0.01, 0.1, 0,
                '{}', '{bad json', datetime('now')
            )
            """
        )
        conn.commit()
    finally:
        conn.close()

    res = queries.get_planning_context(
        {
            "project_name": "demo",
            "steps": [
                {"title": "Design", "category": "plan_design"},
                {"title": "Implement", "category": "backend_logic"},
                {"title": "Test", "category": "test_verify"},
            ],
        },
        db_path=db_path,
        settings_path=cfg_path,
    )
    assert res["engine"] == "unified_hierts_viterbi"
    assert res["matrix_source"] in ("bundled", "user_override")
    routing = res["routing_by_category"]
    for cat in taxonomy.CANONICAL_CATEGORIES:
        assert cat in routing
        assert "prior_model_id" in routing[cat]
        assert isinstance(routing[cat]["diverges_from_prior"], bool)
    assert len(res["viterbi_plan"]["optimal_sequence"]) == 3
    adj = res["adjustment_insights"]
    assert all(x["cause"] == "instruction" for x in adj["instruction_guardrails"])
    assert len(adj["instruction_guardrails"]) >= 1
    assert all(x["cause"] == "model" for x in adj["model_warnings"])
    assert len(adj["model_warnings"]) >= 1
    assert adj["non_prompt_counts"].get("infra", 0) >= 3
    assert len(res["repo_friction_hotspots"]) >= 1
    assert res["repo_friction_hotspots"][0]["file_path"] == "core/queries.py"
    assert isinstance(res["context_rot_ceilings"], dict)
    assert "gemini-4-neon-low" in res["context_rot_ceilings"]
    assert res["default_safe_ceiling_tokens"] == 150_000
    assert isinstance(res["quota_headroom"], dict)
    assert "account_id" in res["quota_headroom"]
    assert "pools" in res["quota_headroom"]
    assert "matrix_health" in res

    # Unknown project falls back to global_fallback
    res_unknown = queries.get_planning_context(
        {"project_name": "nonexistent"},
        db_path=db_path,
        settings_path=cfg_path,
    )
    assert res_unknown["adjustment_insights"]["scope"] == "global_fallback"


def test_get_enriched_model_matrix_merges_telemetry_and_tiers_comparison(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    cfg_path = tmp_path / "settings.json"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        conn.execute(
            "INSERT OR IGNORE INTO sessions (conversation_id, project_name, is_subagent) VALUES ('c1', 'demo', 0)"
        )
        for seq, (mid, err) in enumerate((("gemini-4-neon-low", 0), ("gemini-4-hydrogen-low", 1)), start=1):
            conn.execute(
                """
                INSERT INTO tasks (
                    conversation_id, task_seq, project_name, model_id, task_archetype, task_category,
                    input_tokens, output_tokens, context_after_tokens,
                    usd_equivalent, quota_pct_delta, tool_error_count, started_at
                ) VALUES (
                    'c1', ?, 'demo', ?, 'code_edit', 'backend_logic',
                    10000, 1500, 25000, 0.04, 0.25, ?, datetime('now')
                )
                """,
                (seq, mid, err),
            )
        conn.commit()
    finally:
        conn.close()

    res = queries.get_enriched_model_matrix({}, db_path=db_path, settings_path=cfg_path)
    assert "models" in res and len(res["models"]) > 0
    by_id = {m["model_id"]: m for m in res["models"]}
    assert "gemini-4-neon-low" in by_id
    emp = by_id["gemini-4-neon-low"]["empirical"]
    assert emp["tasks_observed"] == 1
    assert emp["first_pass_rate_pct"] == 100.0
    assert emp["empirical_safe_ceiling_tokens"] == 150_000
    for key in (
        "tasks_observed",
        "first_pass_rate_pct",
        "avg_quota_5h_pct",
        "avg_cost_usd",
        "avg_duration_sec",
        "empirical_safe_ceiling_tokens",
        "bandit_winning_categories",
    ):
        assert key in emp
    for tier_k in ("T1", "T2", "T3", "T4"):
        assert tier_k in res["tiers_comparison"]
        assert "diverges_from_prior" in res["tiers_comparison"][tier_k]
    assert "update_model_matrix" in str(res["refresh_prompt"])


def _load_local_mcp_server():
    import importlib.util

    srv_path = Path(__file__).resolve().parent.parent / "mcp" / "server.py"
    spec = importlib.util.spec_from_file_location("agy_pulse_mcp_server", srv_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_mcp_routing_parity_with_decision_engine(tmp_path: Path) -> None:
    mcp_server = _load_local_mcp_server()

    db_path = tmp_path / "telemetry.db"
    cfg_path = tmp_path / "settings.json"
    db.init_db(db_path)

    rec = mcp_server.get_recommendation(
        category="backend_logic",
        db_path=db_path,
        settings_path=cfg_path,
    )
    rec_arch = mcp_server.get_recommendation(
        task_archetype="code_edit",
        current_model_id="gemini-4-neon-high",
        context_tokens=40_000,
        db_path=db_path,
        settings_path=cfg_path,
    )
    plan_ctx = mcp_server.get_planning_context(
        db_path=db_path,
        settings_path=cfg_path,
    )
    prof = mcp_server.get_routing_profile(
        db_path=db_path,
        settings_path=cfg_path,
    )
    assert rec["recommended_model_id"] == rec_arch["recommended_model_id"]
    assert rec_arch["category"] == "backend_logic"
    assert isinstance(rec_arch["switch_advisory"], dict)
    assert "should_switch_now" in rec_arch["switch_advisory"]
    assert rec["recommended_model_id"] == plan_ctx["routing_by_category"]["backend_logic"]["recommended_model_id"]
    assert rec["recommended_model_id"] == prof["by_category"]["backend_logic"]["recommended_model_id"]

    refresh_res = mcp_server.app_start_model_refresh()
    assert "update_model_matrix" in str(refresh_res["fallbackPrompt"])


def test_mcp_get_recommendation_force_prior_and_legacy_tier(tmp_path: Path) -> None:
    mcp_server = _load_local_mcp_server()

    db_path = tmp_path / "telemetry.db"
    cfg_path = tmp_path / "settings.json"
    db.init_db(db_path)

    legacy = mcp_server.get_recommendation(task_archetype="plan", tier="T1")
    assert legacy["source"] == "model-matrix"
    assert legacy["recommended_tier"] == "T1"

    forced = mcp_server.get_recommendation(
        category="backend_logic",
        force_prior=True,
        db_path=db_path,
        settings_path=cfg_path,
    )
    assert forced["source"] == "model-matrix"


def test_mcp_update_and_get_model_matrix_roundtrip(tmp_path: Path, monkeypatch) -> None:
    mcp_server = _load_local_mcp_server()

    user_path = tmp_path / "model-matrix.user.json"
    monkeypatch.setenv("AGY_PULSE_USER_MATRIX", str(user_path))
    db_path = tmp_path / "telemetry.db"
    cfg_path = tmp_path / "settings.json"
    db.init_db(db_path)

    bundled = pricing.load_matrix()
    clean = {k: v for k, v in bundled.items() if not str(k).startswith("_")}
    upd = mcp_server.update_model_matrix(
        matrix_json=json.dumps(clean),
        markdown_summary="# Updated",
    )
    assert upd["ok"] is True
    assert upd["source"] == "user_override"

    fetched = mcp_server.get_model_matrix(db_path=db_path, settings_path=cfg_path)
    assert fetched["source"] == "user_override"

    rst = mcp_server.update_model_matrix(reset_to_default=True)
    assert rst["ok"] is True
    assert rst["source"] == "bundled"


def test_mcp_tool_registry_exposes_three_new_llm_tools() -> None:
    mcp_server = _load_local_mcp_server()

    srv = mcp_server.build_fastmcp_server()
    tool_names = set(srv._tool_manager._tools.keys())
    for expected in (
        "get_planning_context",
        "get_model_matrix",
        "update_model_matrix",
        "app_get_model_matrix",
        "app_reset_model_matrix",
        "app_get_update_status",
        "app_check_update",
        "app_apply_update",
        "app_test_os_notification",
    ):
        assert expected in tool_names, f"Missing MCP tool: {expected}"


def test_price_sync_diff_tags_providers_antigravity_and_task_cost() -> None:
    matrix = pricing.load_matrix()
    sample_raw = [
        {
            "id": "google",
            "models": [
                {
                    "id": "gemini-4-neon",
                    "name": "Gemini 4 Neon",
                    "prices": {"input_mtok": 2.5, "cache_read_mtok": 0.25, "output_mtok": 12.0},
                }
            ],
        },
        {
            "id": "anthropic",
            "models": [
                {
                    "id": "claude-3-5-haiku-latest",
                    "name": "Claude 3.5 Haiku",
                    "prices": {"input_mtok": 0.8, "cache_read_mtok": 0.08, "output_mtok": 4.0},
                }
            ],
        },
    ]
    diff = pricing.fetch_genai_prices_diff(matrix, raw_payload=sample_raw)
    assert diff["antigravity_count"] >= 1
    assert any(c["provider"] == "google" and c["in_antigravity"] is True and c["output_per_1m"] == 12.0 for c in diff["price_changes"])
    assert any(a["provider"] == "anthropic" and a["in_antigravity"] is False and a["output_per_1m"] == 4.0 and a["est_cost_per_task_usd"] > 0 for a in diff["added"])
    assert "google" in diff["providers_summary"]
    assert "anthropic" in diff["providers_summary"]


def test_artificial_analysis_benchmarks_fetch_cache_and_match(tmp_path: Path) -> None:
    cache_path = tmp_path / "aa_cache.json"
    calls = {"n": 0}

    def fake_fetcher(url: str) -> dict[str, object]:
        calls["n"] += 1
        return {
            "tier": "free",
            "intelligence_index_version": 5,
            "pagination": {"page": 1, "has_more": False},
            "data": [
                {
                    "slug": "gemini-4-neon",
                    "name": "Gemini 4 Neon",
                    "model_creator": {"name": "Google"},
                    "evaluations": {
                        "artificial_analysis_intelligence_index": 82.4,
                        "artificial_analysis_coding_index": 79.1,
                    },
                    "pricing": {"price_1m_input_tokens": 3.0, "price_1m_output_tokens": 15.0},
                }
            ],
        }

    res1 = pricing.fetch_artificial_analysis_benchmarks("aa_test_key_1234", force=True, cache_path=cache_path, fetcher=fake_fetcher)
    assert res1["ok"] is True
    assert res1["cached"] is False
    assert res1["intelligence_index_version"] == 5
    assert calls["n"] == 1

    # Second call uses disk cache without invoking fetcher
    res2 = pricing.fetch_artificial_analysis_benchmarks("aa_test_key_1234", force=False, cache_path=cache_path, fetcher=fake_fetcher)
    assert res2["ok"] is True
    assert res2["cached"] is True
    assert calls["n"] == 1

    bm = pricing.match_artificial_analysis_benchmark("gemini-4-neon-high", "Gemini 4 Neon (High)", res2["models"])
    assert bm is not None
    assert bm["intelligence_index"] == 82.4
    assert bm["coding_index"] == 79.1
    assert bm["est_cost_per_task_usd"] > 0
