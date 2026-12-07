from __future__ import annotations

import sqlite3
from pathlib import Path

from core import db, migration_v2, settings


def test_settings_v2_defaults_and_deep_merge(tmp_path: Path) -> None:
    cfg = settings.load_settings(tmp_path / "settings.json")
    assert cfg["poolPreference"] == "gemini_first"
    assert cfg["circuitBreakerAgentNudge"] is True
    assert cfg["snoozedConversations"] == {}
    assert cfg["notifications"]["categories"]["modelHealthDrift"] is True
    assert cfg["notifications"]["categories"]["accountRotation"] is True
    assert "modelHealthDrift" in cfg["notifications"]["toastCategories"]
    assert "accountRotation" in cfg["notifications"]["toastCategories"]

    # Deep merge preserves v2 defaults when user only overrides a subset
    custom_path = tmp_path / "custom_settings.json"
    custom_path.write_text('{"poolPreference": "claude_first", "notifications": {"categories": {"modelMismatch": false}}}', encoding="utf-8")
    merged = settings.load_settings(custom_path)
    assert merged["poolPreference"] == "claude_first"
    assert merged["circuitBreakerAgentNudge"] is True
    assert merged["notifications"]["categories"]["modelMismatch"] is False
    assert merged["notifications"]["categories"]["modelHealthDrift"] is True
    assert merged["notifications"]["categories"]["accountRotation"] is True


def test_migration_v2_backup_dedup_unbias_idempotent_and_preserves_votes(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    db.init_db(db_path)

    conn = db.connect(db_path)
    try:
        # Simulate a v1 database state
        conn.execute("DELETE FROM schema_migrations WHERE version >= 2")

        # 10 duplicate prediction_runs for same (conv, task_seq) where 1 is resolved
        for i in range(10):
            resolved_at = "2026-12-06T12:00:00Z" if i == 4 else None
            conn.execute(
                """
                INSERT INTO prediction_runs(
                    created_at, source, conversation_id, task_seq, model_id, resolved_at
                ) VALUES (?, 'pre_invocation', 'conv-dup', 1, 'gemini-4-neon-low', ?)
                """,
                (f"2026-12-06T11:50:{i:02d}Z", resolved_at),
            )

        # Task 1: task_archetype='debug' caused only by tool_error_count=2 on edit_file prompt
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, started_at, model_id, task_archetype,
                tool_error_count, prompt_preview, extra_json
            ) VALUES (
                'conv-1', 1, '2026-12-06T10:00:00Z', 'gemini-4-neon-low', 'debug',
                2, 'implement button', '{"exec_outcome": "pass"}'
            )
            """
        )
        conn.execute(
            """
            INSERT INTO steps_rollup(conversation_id, task_seq, step_index, ts, tool_name, tool_error)
            VALUES ('conv-1', 1, 1, '2026-12-06T10:00:05Z', 'edit_file', 0)
            """
        )

        # Task 2: false positive user_correction_flag=1 (0 errors, no negative rating)
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, started_at, model_id, task_archetype,
                tool_error_count, user_correction_flag, prompt_preview, extra_json
            ) VALUES (
                'conv-1', 2, '2026-12-06T10:05:00Z', 'gemini-4-hydrogen-medium', 'code_edit',
                0, 1, 'add helper', '{"exec_outcome": "pass", "file_thrash": 0}'
            )
            """
        )

        # Task 3: real manual negative vote (must preserve user_correction_flag=1)
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, started_at, model_id, task_archetype,
                tool_error_count, user_correction_flag, prompt_preview, extra_json
            ) VALUES (
                'conv-1', 3, '2026-12-06T10:10:00Z', 'gemini-4-neon-low', 'code_edit',
                0, 1, 'refactor api', '{"user_rating": -1}'
            )
            """
        )

        # Task 4: malformed extra_json='{broken' (must survive without crash)
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, started_at, model_id, task_archetype,
                tool_error_count, user_correction_flag, prompt_preview, extra_json
            ) VALUES (
                'conv-1', 4, '2026-12-06T10:15:00Z', 'gemini-4-neon-low', 'code_edit',
                0, 1, 'broken json task', '{broken'
            )
            """
        )

        # Seed hierarchical_feedback, quota_snapshots, bandit_state, bandit_hierarchy_state
        conn.execute(
            """
            INSERT INTO hierarchical_feedback(scope_level, conversation_id, root_task_seq, checklist_step_id, rating, updated_at)
            VALUES ('task', 'conv-1', 3, 0, -1, '2026-12-06T10:11:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction)
            VALUES ('2026-12-06T10:00:00Z', 'acc-1', 'gemini', '5h', 0.8)
            """
        )
        conn.execute(
            """
            INSERT INTO bandit_state(task_archetype, context_bucket, tier, model_id, updated_at)
            VALUES ('debug', 'medium', 'T2', 'gemini-4-neon-low', '2026-12-06T10:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO bandit_hierarchy_state(scope_level, scope_key, context_bucket, tier, model_id, updated_at)
            VALUES ('archetype', 'debug', 'medium', 'T2', 'gemini-4-neon-low', '2026-12-06T10:00:00Z')
            """
        )
        conn.commit()
    finally:
        conn.close()

    res1 = migration_v2.run_migration_v2(db_path, create_backup=True)
    assert res1["applied"] is True
    assert res1["backup_path"] and Path(str(res1["backup_path"])).exists()
    assert res1["deduped_predictions"] == 9
    assert int(res1["reclassified_tasks"]) >= 1
    assert res1["cleaned_correction_flags"] == 1

    conn = db.connect(db_path)
    try:
        # Only 1 prediction_run remains and it's the resolved one
        pred_rows = conn.execute("SELECT resolved_at FROM prediction_runs WHERE conversation_id = 'conv-dup'").fetchall()
        assert len(pred_rows) == 1
        assert pred_rows[0]["resolved_at"] == "2026-12-06T12:00:00Z"

        # Task 1 reclassified from debug -> code_edit
        t1 = conn.execute("SELECT task_archetype FROM tasks WHERE conversation_id='conv-1' AND task_seq=1").fetchone()
        assert t1["task_archetype"] == "code_edit"

        # Task 2 false positive cleaned
        t2 = conn.execute("SELECT user_correction_flag FROM tasks WHERE conversation_id='conv-1' AND task_seq=2").fetchone()
        assert t2["user_correction_flag"] == 0

        # Task 3 manual negative vote preserved
        t3 = conn.execute("SELECT user_correction_flag FROM tasks WHERE conversation_id='conv-1' AND task_seq=3").fetchone()
        assert t3["user_correction_flag"] == 1

        # Task 4 malformed json survived
        t4 = conn.execute("SELECT extra_json FROM tasks WHERE conversation_id='conv-1' AND task_seq=4").fetchone()
        assert t4["extra_json"] == "{broken"

        # hierarchical_feedback & quota_snapshots preserved
        assert conn.execute("SELECT COUNT(*) FROM hierarchical_feedback").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM quota_snapshots").fetchone()[0] == 1

        # bandit caches invalidated
        assert conn.execute("SELECT COUNT(*) FROM bandit_state").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM bandit_hierarchy_state").fetchone()[0] == 0

        # schema_migrations has version 2
        v = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        assert v == 2

        # policy_logs table & new columns exist
        task_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(tasks)").fetchall()}
        assert "semantic_correction_flag" in task_cols
        assert "edited_files_json" in task_cols
        pred_cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(prediction_runs)").fetchall()}
        assert "turn_fingerprint" in pred_cols
        tables = {str(r["name"]) for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        assert "policy_logs" in tables
    finally:
        conn.close()

    # Idempotent on second call
    res2 = migration_v2.run_migration_v2(db_path, create_backup=True)
    assert res2["applied"] is False
