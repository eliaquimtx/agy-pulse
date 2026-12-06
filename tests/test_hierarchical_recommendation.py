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
        assert len(hg["archetypes"]) == 6
    finally:
        conn.close()
