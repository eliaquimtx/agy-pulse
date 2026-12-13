from __future__ import annotations

from pathlib import Path

from core import bandit, db, pricing, queries, taxonomy, transcript


def test_taxonomy_classifies_ptbr_and_en_steps_and_root_tasks() -> None:
    assert taxonomy.classify_step_category("Disparar 1º deploy e bootstrap de roles SQL") in ("deploy_infra", "db_schema")
    assert taxonomy.classify_step_category("Provisionar segredos e rotas no Cloudflare") == "deploy_infra"
    assert taxonomy.classify_step_category("Ajustar layout CSS do popup e tooltip") == "ui_frontend"
    assert taxonomy.classify_step_category("Rodar pytest e smoke test de contratos") == "test_verify"
    assert taxonomy.classify_step_category("Commitar alterações e sincronizar plugin") == "git_release"
    assert taxonomy.classify_step_category("Investigar bug e corrigir erro de sincronia") == "debug_fix"
    assert taxonomy.classify_step_category("Criar migration SQL e backfill de tabela") == "db_schema"
    assert taxonomy.classify_step_category("Planejar arquitetura e spec do protocolo") == "plan_design"
    assert taxonomy.classify_step_category("Implementar motor Bandit e endpoint API") == "backend_logic"

    # Substantive domain should win over trailing housekeeping (git_release/test_verify)
    root_cat = taxonomy.classify_task_category(
        "Ajustar a UI do popup e tooltip",
        step_categories=["ui_frontend", "test_verify", "git_release"],
    )
    assert root_cat == "ui_frontend"


def test_hierts_3_level_shrinkage_and_explainability(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"
    db.init_db(db_path)
    matrix = pricing.load_matrix()

    conn = db.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, last_active_at, is_subagent) "
            "VALUES ('conv-h1', 'acc-1', 'proj', '2026-12-06T10:20:00Z', 0)"
        )
        # Create 3 checklist steps (deploy_infra x2, test_verify x1) under root_task_seq=1
        for idx, (title, cat) in enumerate(
            [
                ("Provisionar segredos e deploy staging", "deploy_infra"),
                ("Subir worker Cloudflare em staging", "deploy_infra"),
                ("Validar smoke HTTP", "test_verify"),
            ]
        ):
            conn.execute(
                """
                INSERT INTO checklist_steps(
                    conversation_id, root_task_seq, step_order, title, normalized_title,
                    step_category, status, first_seen_at, last_updated_at
                ) VALUES ('conv-h1', 1, ?, ?, ?, ?, 'done', '2026-12-06T10:00:00Z', '2026-12-06T10:05:00Z')
                """,
                (idx, title, title.lower(), cat),
            )
        step_ids = [
            int(r["id"])
            for r in conn.execute("SELECT id FROM checklist_steps ORDER BY step_order ASC").fetchall()
        ]

        # Insert 12 primary tasks across two models so Bandit activates cleanly
        for i in range(1, 13):
            model = "gemini-4-neon-medium" if i <= 8 else "gemini-4-neon-high"
            tier = "T2" if i <= 8 else "T1"
            usd = 0.08 if i <= 8 else 0.25
            cs_id = step_ids[0] if i <= 6 else (step_ids[1] if i <= 9 else step_ids[2])
            arch = "ops" if i <= 10 else "code_edit"
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, root_task_seq, checklist_step_id,
                    checklist_step_title, account_id, model_id, tier, task_archetype,
                    prompt_preview, context_after_tokens, inference_calls,
                    tool_error_count, user_correction_flag, usd_equivalent,
                    duration_sec, started_at, ended_at
                ) VALUES (
                    'conv-h1', ?, 1, ?, 'Provisionar deploy', 'acc-1', ?, ?, ?,
                    'Deploy completo em staging', 45000, 2, 0, 0, ?, 45.0,
                    '2026-12-06T10:00:00Z', '2026-12-06T10:01:00Z'
                )
                """,
                (i, cs_id, model, tier, arch, usd),
            )
        conn.commit()

        # Record a direct Level 2 vote on step 1
        bandit.record_hierarchical_feedback(
            conn,
            scope_level="checklist",
            conversation_id="conv-h1",
            root_task_seq=1,
            checklist_step_id=step_ids[0],
            rating=1,
        )

        # Backfill taxonomy and verify bandit_hierarchy_state populated across all 3 levels
        tax_res = transcript.backfill_taxonomy_categories(conn, force=True)
        assert tax_res["steps_categorized"] == 3
        assert tax_res["tasks_categorized"] == 12

        bandit.update_bandit_state(conn, matrix)
        levels = {
            str(r["scope_level"])
            for r in conn.execute("SELECT DISTINCT scope_level FROM bandit_hierarchy_state").fetchall()
        }
        assert levels == {"task_category", "step_category", "archetype"}

        # Level 2 recommendation for observed step_category (deploy_infra)
        rec_l2 = bandit.recommend_hierarchical(
            conn, matrix, scope_level="step_category", scope_key="deploy_infra", min_tasks=5
        )
        assert rec_l2["mode"] == "bandit"
        assert rec_l2["scope_level"] == "step_category"
        assert rec_l2["recommended_model_id"] == "gemini-4-neon-medium"
        ex = rec_l2["explainability"]
        assert ex["direct_samples"] >= 1
        assert ex["direct_votes"] >= 1
        assert 0 < ex["parent_shrinkage_pct"] < 100
        assert len(ex["summary_bullets"]) >= 2

        # Level 2 recommendation for unseen category (ui_frontend) should shrink 100% from parent/archetype
        rec_unseen = bandit.recommend_hierarchical(
            conn, matrix, scope_level="step_category", scope_key="ui_frontend", min_tasks=5
        )
        assert rec_unseen["explainability"]["direct_samples"] == 0
        assert rec_unseen["explainability"]["parent_shrinkage_pct"] == 100

        # Global state exposes hierarchical_guide across all 3 levels
        g = queries.get_global_state(db_path=db_path, settings_path=settings_path)
        hg = g["hierarchical_guide"]
        assert len(hg["task_categories"]) == len(taxonomy.CANONICAL_CATEGORIES)
        assert len(hg["step_categories"]) == len(taxonomy.CANONICAL_CATEGORIES)
        assert len(hg["archetypes"]) == 8
    finally:
        conn.close()


def test_bwk_time_to_reset_pacer_regimes():
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)

    # 1. Burning 60% quota in only 20% of 5h window (4h left) -> pace_ratio = 3.0 -> high pressure
    p_fast = bandit.compute_bwk_pacer(
        rem_pct=40.0,
        reset_time=(now + timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        now_dt=now,
    )
    assert p_fast["pacer_mode"] == "ahead_of_pace"
    assert float(p_fast["pace_ratio"]) >= 2.9
    assert float(p_fast["pressure"]) > 2.0
    assert p_fast["time_to_reset_min"] == 240

    # 2. Surplus near reset: 35% quota left with only 20 min until reset (T < 0.15) -> relax < 1.0x
    p_surplus = bandit.compute_bwk_pacer(
        rem_pct=35.0,
        reset_time=(now + timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        now_dt=now,
    )
    assert p_surplus["pacer_mode"] == "surplus_near_reset"
    assert float(p_surplus["pressure"]) < 1.0
    assert float(p_surplus["pressure"]) >= 0.65

    # 3. Critical scarcity (<= 10% remaining with 2h left) -> >= 2.2x
    p_crit = bandit.compute_bwk_pacer(
        rem_pct=8.0,
        reset_time=(now + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        now_dt=now,
    )
    assert p_crit["pacer_mode"] == "critical"
    assert float(p_crit["pressure"]) >= 2.2

    # 4. Fallback without reset_time
    p_fallback = bandit.compute_bwk_pacer(rem_pct=40.0, reset_time=None, now_dt=now)
    assert p_fallback["pacer_mode"] == "quota_only"
    assert float(p_fallback["pressure"]) > 1.5
    assert p_fallback["time_to_reset_min"] is None


def test_kv_cache_breakeven_and_step_advisory(tmp_path: Path):
    from core import intent

    matrix = pricing.load_matrix()
    expensive = pricing.resolve_model("claude-opus-4-6-thinking", matrix)
    cheaper = pricing.resolve_model("gemini-4-neon-medium", matrix)

    # Warm chat (100k tokens) with only 1 step left and small per-step savings -> keep_cache
    kv_keep = intent.compute_kv_cache_breakeven(
        context_tokens=100_000,
        curr_spec=expensive,
        rec_spec=cheaper,
        curr_unit_usd=0.22,
        rec_unit_usd=0.18,
        remaining_steps=1,
    )
    assert kv_keep["worth_switching"] is False
    assert float(kv_keep["cache_miss_usd"]) > 0.0

    # Large per-step savings over 5 remaining steps -> worth_switching
    kv_switch = intent.compute_kv_cache_breakeven(
        context_tokens=40_000,
        curr_spec=expensive,
        rec_spec=cheaper,
        curr_unit_usd=0.55,
        rec_unit_usd=0.10,
        remaining_steps=5,
    )
    assert kv_switch["worth_switching"] is True
    assert float(kv_switch["net_benefit_usd"]) > 0.0

    # End-to-end evaluate_step_advisory & get_chat_state.step_advisory
    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, last_active_at, is_subagent) "
            "VALUES ('conv-step', 'acc-1', 'agy-pulse', '2026-12-06T12:00:00Z', 0)"
        )
        conn.execute(
            "INSERT INTO checklist_steps(conversation_id, root_task_seq, step_order, title, normalized_title, step_category, status, first_seen_at, last_updated_at) "
            "VALUES ('conv-step', 1, 0, 'Criar schema SQL', 'criar schema sql', 'db_schema', 'done', '2026-12-06T12:00:00Z', '2026-12-06T12:00:00Z')"
        )
        conn.execute(
            "INSERT INTO checklist_steps(conversation_id, root_task_seq, step_order, title, normalized_title, step_category, status, first_seen_at, last_updated_at) "
            "VALUES ('conv-step', 1, 1, 'Validar smoke pytest', 'validar smoke pytest', 'test_verify', 'in_progress', '2026-12-06T12:01:00Z', '2026-12-06T12:01:00Z')"
        )
        conn.execute(
            "INSERT INTO checklist_steps(conversation_id, root_task_seq, step_order, title, normalized_title, step_category, status, first_seen_at, last_updated_at) "
            "VALUES ('conv-step', 1, 2, 'Commitar e sincronizar plugin', 'commitar e sincronizar plugin', 'git_release', 'pending', '2026-12-06T12:01:00Z', '2026-12-06T12:01:00Z')"
        )
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                context_after_tokens, usd_equivalent, started_at, ended_at, inference_calls
            ) VALUES (
                'conv-step', 1, 'acc-1', 'claude-opus-4-6-thinking', 'T1', 'ops',
                60000, 0.50, '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 2
            )
            """
        )
        conn.commit()

        adv = intent.evaluate_step_advisory(
            conn=conn,
            matrix=matrix,
            conversation_id="conv-step",
            current_model_id="claude-opus-4-6-thinking",
            context_tokens=60_000,
            settings_cfg={"lambdaProfile": "balanced", "proactiveNotificationMode": "strong_mismatch"},
        )
        assert adv is not None
        assert adv["advisory_scope"] == "step_category"
        assert adv["active_step_category"] == "test_verify"
        assert adv["remaining_steps"] == 2
        assert adv["done_steps"] == 1
        assert adv["total_steps"] == 3
        assert "kv_breakeven" in adv

        chat_state = queries.get_chat_state(
            conversation_id="conv-step", db_path=db_path, settings_path=settings_path
        )
        assert chat_state["step_advisory"] is not None
        assert chat_state["step_advisory"]["active_step_category"] == "test_verify"
    finally:
        conn.close()


def test_tier_prior_uses_mean_success_directly_not_beta_ratio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import priors

    monkeypatch.setattr(priors, "DEFAULT_PRIORS_PATH", tmp_path / "no_priors.json")
    priors._PRIORS_CACHE.clear()
    db_path = tmp_path / "pulse.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        matrix = pricing.load_matrix()
        # Seed minimal hierarchy state so candidate_ids has a model with 0 direct/parent samples
        # and falls back to tier_priors.
        conn.execute(
            """
            INSERT INTO bandit_hierarchy_state(
                scope_level, scope_key, context_bucket, tier, model_id,
                alpha, beta, ewma_cost_usd, n_samples, updated_at
            ) VALUES (
                'task_category', 'backend_logic', 'all', 'T2', 'gemini-4-neon-low',
                1.0, 1.0, 0.25, 0, '2026-12-06T12:00:00Z'
            )
            """
        )
        conn.commit()
        rec = bandit.recommend_hierarchical(
            conn=conn,
            matrix=matrix,
            scope_level="task_category",
            scope_key="backend_logic",
            context_tokens=40_000,
            min_tasks=0,
            tier_priors_override={"T1": (0.90, 2.50), "T2": (0.85, 0.90)},
            skip_refresh=True,
        )
        ranking = [r for r in rec["rankings"] if r["model_id"] == "gemini-4-neon-low"]
        assert ranking, "expected gemini-4-neon-low in rankings"
        # With tp_mean=0.85 (not 0.85/(0.85+0.90)=0.48), post_mean should be near 78–85%
        assert float(ranking[0]["success_rate_pct"]) >= 75.0, (
            f"success_rate_pct={ranking[0]['success_rate_pct']} indicates broken beta ratio with avg_cost_usd"
        )
    finally:
        conn.close()


def test_plan_and_planning_share_same_bucket_and_guide_includes_refactor_review(tmp_path: Path) -> None:
    db_path = tmp_path / "pulse.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        matrix = pricing.load_matrix()
        for i in range(10):
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                    context_after_tokens, usd_equivalent, started_at, ended_at, inference_calls
                ) VALUES (
                    'conv-plan', ?, 'acc-1', 'gemini-4-neon-high', 'T1', 'plan',
                    50000, 0.60, '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 3
                )
                """,
                (i + 1,),
            )
        conn.commit()
        bandit.update_bandit_state(conn, matrix)
        guide = bandit.build_hierarchical_guide(conn, matrix, context_tokens=50_000)
        arch_keys = [a["scope_key"] for a in guide["archetypes"]]
        assert "plan" in arch_keys
        assert "refactor" in arch_keys
        assert "review" in arch_keys
        plan_entry = next(a for a in guide["archetypes"] if a["scope_key"] == "plan")
        assert int(plan_entry.get("arm_samples") or 0) > 0
        # Calling with alias "planning" should normalize to "plan"
        rec_alias = bandit.recommend_hierarchical(
            conn, matrix, scope_level="archetype", scope_key="planning", context_tokens=50_000, skip_refresh=True
        )
        assert rec_alias["scope_key"] == "plan"
        assert int(rec_alias.get("arm_samples") or 0) > 0
    finally:
        conn.close()


def test_warmstart_claude_orchestrator_has_explicit_high_effort(tmp_path: Path) -> None:
    db_path = tmp_path / "pulse.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        matrix = pricing.load_matrix()
        for i in range(5):
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                    task_category, context_after_tokens, usd_equivalent, started_at, ended_at, inference_calls
                ) VALUES (
                    'conv-orch', ?, 'acc-1', 'gemini-4-neon-low', 'T2', 'code_edit',
                    'backend_logic', 50000, 0.30, '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 3
                )
                """,
                (i + 1,),
            )
        conn.commit()
        rec = bandit.recommend_hierarchical(
            conn,
            matrix,
            scope_level="task_category",
            scope_key="backend_logic",
            context_tokens=50_000,
            min_tasks=1,
            pool_preference="balanced",
        )
        model_ids = [r["model_id"] for r in rec["rankings"]]
        assert "orch:claude-opus-5.5+gemini-4-hydrogen-low" not in model_ids
        assert "orch:claude-opus-5.5-high+gemini-4-hydrogen-low" in model_ids

        rec_gem = bandit.recommend_hierarchical(
            conn,
            matrix,
            scope_level="task_category",
            scope_key="backend_logic",
            context_tokens=50_000,
            min_tasks=1,
            pool_preference="gemini_first",
        )
        gem_ids = [r["model_id"] for r in rec_gem["rankings"]]
        assert "orch:gemini-4-neon-high+gemini-4-hydrogen-high" in gem_ids
    finally:
        conn.close()


def test_horizon_cliff_gate_penalizes_hydrogen_on_plan_design_even_with_low_tool_errors(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "pulse.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        matrix = pricing.load_matrix()
        # Even if Hydrogen Low has 14 tool-error-free planning tasks (markdown output),
        # Horizon Cliff Gate must prevent it from beating Neon on plan_design.
        for i in range(14):
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                    task_category, context_after_tokens, usd_equivalent, started_at, ended_at,
                    inference_calls, tool_error_count
                ) VALUES (
                    'conv-hc-h', ?, 'acc-1', 'gemini-4-hydrogen-low', 'T3', 'plan',
                    'plan_design', 40000, 0.08, '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 2, 0
                )
                """,
                (i + 1,),
            )
        for i in range(12):
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                    task_category, context_after_tokens, usd_equivalent, started_at, ended_at,
                    inference_calls, tool_error_count
                ) VALUES (
                    'conv-hc-n', ?, 'acc-1', 'gemini-4-neon-medium', 'T2', 'plan',
                    'plan_design', 40000, 0.30, '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z', 2, 0
                )
                """,
                (i + 1,),
            )
        conn.commit()
        rec = bandit.recommend_hierarchical(
            conn,
            matrix,
            scope_level="task_category",
            scope_key="plan_design",
            context_tokens=50_000,
            min_tasks=1,
        )
        assert rec["recommended_model_id"] == "gemini-4-neon-medium"
        h_row = next(r for r in rec["rankings"] if r["model_id"] == "gemini-4-hydrogen-low")
        assert float(h_row["horizon_cliff_penalty"]) >= 0.20
    finally:
        conn.close()
