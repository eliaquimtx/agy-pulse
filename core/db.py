from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from core.paths import get_db_path

SCHEMA_VERSION = 3

_MIGRATION_V1_SQL = """
CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS accounts (
    id TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    color_token TEXT NOT NULL,
    plan_tier TEXT NOT NULL DEFAULT 'pro',
    is_active INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    conversation_id TEXT PRIMARY KEY,
    is_subagent INTEGER NOT NULL DEFAULT 0,
    parent_conversation_id TEXT,
    account_id TEXT NOT NULL DEFAULT 'acc-1',
    project_name TEXT,
    chat_title TEXT,
    repo_name TEXT,
    compaction_count INTEGER NOT NULL DEFAULT 0,
    peak_context_tokens INTEGER NOT NULL DEFAULT 0,
    transcript_offset INTEGER NOT NULL DEFAULT 0,
    last_active_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    task_seq INTEGER NOT NULL,
    account_id TEXT NOT NULL DEFAULT 'acc-1',
    started_at TEXT NOT NULL,
    ended_at TEXT,
    duration_sec REAL NOT NULL DEFAULT 0.0,
    model_id TEXT NOT NULL DEFAULT '',
    model_family TEXT NOT NULL DEFAULT 'unknown',
    effort TEXT NOT NULL DEFAULT 'unknown',
    tier TEXT NOT NULL DEFAULT 'unknown',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cache_hit_ratio REAL NOT NULL DEFAULT 0.0,
    cache_miss_events INTEGER NOT NULL DEFAULT 0,
    context_before_tokens INTEGER NOT NULL DEFAULT 0,
    context_after_tokens INTEGER NOT NULL DEFAULT 0,
    context_delta_tokens INTEGER NOT NULL DEFAULT 0,
    task_archetype TEXT NOT NULL DEFAULT 'chat',
    inference_calls INTEGER NOT NULL DEFAULT 0,
    tool_calls INTEGER NOT NULL DEFAULT 0,
    tool_error_count INTEGER NOT NULL DEFAULT 0,
    inference_to_tool_ratio REAL NOT NULL DEFAULT 0.0,
    usd_equivalent REAL NOT NULL DEFAULT 0.0,
    quota_pct_delta REAL NOT NULL DEFAULT 0.0,
    quota_source TEXT NOT NULL DEFAULT 'estimated',
    compaction_epoch INTEGER NOT NULL DEFAULT 0,
    context_growth_per_turn REAL NOT NULL DEFAULT 0.0,
    subagent_count INTEGER NOT NULL DEFAULT 0,
    subagent_usd_equivalent REAL NOT NULL DEFAULT 0.0,
    user_correction_flag INTEGER NOT NULL DEFAULT 0,
    semantic_correction_flag INTEGER NOT NULL DEFAULT 0,
    edited_files_json TEXT NOT NULL DEFAULT '{}',
    top_heavy_tools_json TEXT NOT NULL DEFAULT '[]',
    baseline_model_id TEXT NOT NULL DEFAULT 'gemini-4-neon-high',
    savings_usd_vs_baseline REAL NOT NULL DEFAULT 0.0,
    -- Reserved compatibility columns (kept to avoid destructive migrations): step_latencies_ms_json, category_tokens_json (and model_catalog table)
    step_latencies_ms_json TEXT NOT NULL DEFAULT '[]',
    category_tokens_json TEXT NOT NULL DEFAULT '{}',
    project_name TEXT,
    prompt_preview TEXT NOT NULL DEFAULT '',
    root_task_seq INTEGER NOT NULL DEFAULT 0,
    checklist_step_id INTEGER,
    checklist_step_title TEXT NOT NULL DEFAULT '',
    task_category TEXT NOT NULL DEFAULT '',
    execution_mode TEXT NOT NULL DEFAULT 'single',
    orchestrator_profile TEXT NOT NULL DEFAULT '',
    model_matrix_version TEXT,
    extra_json TEXT NOT NULL DEFAULT '{}',
    UNIQUE(conversation_id, task_seq)
);

CREATE TABLE IF NOT EXISTS steps_rollup (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    task_seq INTEGER NOT NULL DEFAULT 0,
    step_index INTEGER NOT NULL,
    ts TEXT NOT NULL,
    model_id TEXT NOT NULL DEFAULT '',
    input_tokens INTEGER NOT NULL DEFAULT 0,
    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    context_tokens INTEGER NOT NULL DEFAULT 0,
    cache_miss INTEGER NOT NULL DEFAULT 0,
    tool_name TEXT,
    tool_error INTEGER NOT NULL DEFAULT 0,
    latency_ms REAL NOT NULL DEFAULT 0.0,
    step_usd REAL NOT NULL DEFAULT 0.0,
    pool TEXT NOT NULL DEFAULT '',
    account_id TEXT NOT NULL DEFAULT '',
    checklist_step_id INTEGER
);

CREATE TABLE IF NOT EXISTS account_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    account_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    pool TEXT NOT NULL DEFAULT 'gemini',
    note TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS quota_snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    account_id TEXT NOT NULL,
    pool TEXT NOT NULL DEFAULT 'gemini',
    window_type TEXT NOT NULL,
    remaining_fraction REAL NOT NULL,
    reset_time TEXT,
    source TEXT NOT NULL DEFAULT 'manual_calibration',
    inferred_remaining_fraction REAL,
    inferred_error_pct REAL,
    rate_before_pct_per_usd REAL,
    rate_after_pct_per_usd REAL,
    auto_adjusted INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS model_catalog (
    model_id TEXT PRIMARY KEY,
    display_name TEXT NOT NULL,
    model_family TEXT NOT NULL,
    effort TEXT NOT NULL,
    tier TEXT NOT NULL,
    pool TEXT NOT NULL DEFAULT 'gemini',
    input_per_1m REAL NOT NULL DEFAULT 0.0,
    cached_per_1m REAL NOT NULL DEFAULT 0.0,
    output_per_1m REAL NOT NULL DEFAULT 0.0,
    context_window INTEGER NOT NULL DEFAULT 1000000,
    status TEXT NOT NULL DEFAULT 'active',
    pareto_dominated INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL DEFAULT 'matrix',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bandit_state (
    task_archetype TEXT NOT NULL,
    context_bucket TEXT NOT NULL,
    tier TEXT NOT NULL,
    model_id TEXT NOT NULL,
    alpha REAL NOT NULL DEFAULT 1.0,
    beta REAL NOT NULL DEFAULT 1.0,
    ewma_cost_usd REAL NOT NULL DEFAULT 0.0,
    ewma_duration_sec REAL NOT NULL DEFAULT 0.0,
    sample_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (task_archetype, context_bucket, tier, model_id)
);

CREATE TABLE IF NOT EXISTS monthly_rollups (
    month_key TEXT NOT NULL,
    account_id TEXT NOT NULL,
    model_id TEXT NOT NULL,
    task_archetype TEXT NOT NULL,
    task_count INTEGER NOT NULL DEFAULT 0,
    total_input_tokens INTEGER NOT NULL DEFAULT 0,
    total_cache_read_tokens INTEGER NOT NULL DEFAULT 0,
    total_output_tokens INTEGER NOT NULL DEFAULT 0,
    total_usd_equivalent REAL NOT NULL DEFAULT 0.0,
    total_savings_usd REAL NOT NULL DEFAULT 0.0,
    total_duration_sec REAL NOT NULL DEFAULT 0.0,
    PRIMARY KEY (month_key, account_id, model_id, task_archetype)
);

CREATE TABLE IF NOT EXISTS checklist_steps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    root_task_seq INTEGER NOT NULL,
    step_order INTEGER NOT NULL DEFAULT 0,
    title TEXT NOT NULL,
    normalized_title TEXT NOT NULL,
    step_category TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    first_seen_at TEXT NOT NULL,
    last_updated_at TEXT NOT NULL,
    UNIQUE(conversation_id, root_task_seq, normalized_title)
);

CREATE TABLE IF NOT EXISTS bandit_hierarchy_state (
    scope_level TEXT NOT NULL,
    scope_key TEXT NOT NULL,
    context_bucket TEXT NOT NULL,
    tier TEXT NOT NULL,
    model_id TEXT NOT NULL,
    alpha REAL NOT NULL DEFAULT 2.0,
    beta REAL NOT NULL DEFAULT 1.0,
    n_samples INTEGER NOT NULL DEFAULT 0,
    n_direct_votes INTEGER NOT NULL DEFAULT 0,
    n_inherited_votes INTEGER NOT NULL DEFAULT 0,
    ewma_cost_usd REAL NOT NULL DEFAULT 0.0,
    ewma_quota_5h_pct REAL NOT NULL DEFAULT 0.0,
    avg_steps_per_unit REAL NOT NULL DEFAULT 1.0,
    avg_turns_per_unit REAL NOT NULL DEFAULT 1.0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (scope_level, scope_key, context_bucket, model_id)
);

CREATE TABLE IF NOT EXISTS hierarchical_feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope_level TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    root_task_seq INTEGER NOT NULL,
    checklist_step_id INTEGER NOT NULL DEFAULT 0,
    rating INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(scope_level, conversation_id, root_task_seq, checklist_step_id)
);

CREATE INDEX IF NOT EXISTS idx_tasks_conv_seq ON tasks(conversation_id, task_seq);
CREATE INDEX IF NOT EXISTS idx_tasks_conv_root ON tasks(conversation_id, root_task_seq);
CREATE INDEX IF NOT EXISTS idx_tasks_account_started ON tasks(account_id, started_at);
CREATE INDEX IF NOT EXISTS idx_steps_conv_step ON steps_rollup(conversation_id, step_index);
CREATE INDEX IF NOT EXISTS idx_steps_conv_task ON steps_rollup(conversation_id, task_seq);
CREATE INDEX IF NOT EXISTS idx_steps_ts_pool ON steps_rollup(ts, pool);
CREATE INDEX IF NOT EXISTS idx_account_events_ts ON account_events(ts);
CREATE INDEX IF NOT EXISTS idx_quota_snapshots_acc_pool ON quota_snapshots(account_id, pool, window_type, ts);
CREATE INDEX IF NOT EXISTS idx_checklist_steps_conv_root ON checklist_steps(conversation_id, root_task_seq, step_order);
CREATE INDEX IF NOT EXISTS idx_hier_fb_conv_root ON hierarchical_feedback(conversation_id, root_task_seq);
"""

_DEFAULT_ACCOUNTS: tuple[tuple[str, str, str, str, int], ...] = (
    ("acc-1", "Conta 1", "#2A9D8F", "pro", 1),
    ("acc-2", "Conta 2", "#C59D5F", "pro", 0),
    ("acc-3", "Conta 3", "#3B82F6", "pro", 0),
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ensure_predictive_tables(conn: sqlite3.Connection) -> None:
    """Idempotently create predictive telemetry tables and indexes."""
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS prediction_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'pre_invocation',
            classifier_mode TEXT NOT NULL DEFAULT 'local_hybrid',
            prompt_hash TEXT NOT NULL DEFAULT '',
            conversation_id TEXT NOT NULL DEFAULT '',
            task_seq INTEGER NOT NULL DEFAULT 0,
            turn_fingerprint TEXT NOT NULL DEFAULT '',
            account_id TEXT NOT NULL DEFAULT 'acc-1',
            project_name TEXT NOT NULL DEFAULT '',
            repo_name TEXT NOT NULL DEFAULT '',
            pool TEXT NOT NULL DEFAULT 'gemini',
            model_id TEXT NOT NULL DEFAULT '',
            execution_mode TEXT NOT NULL DEFAULT 'single',
            inferred_archetype TEXT NOT NULL DEFAULT 'code_edit',
            inferred_category TEXT NOT NULL DEFAULT 'backend_logic',
            complexity_scale TEXT NOT NULL DEFAULT 'M',
            context_tokens INTEGER NOT NULL DEFAULT 0,
            pred_usd_p50 REAL NOT NULL DEFAULT 0.0,
            pred_usd_p85 REAL NOT NULL DEFAULT 0.0,
            pred_quota_5h_p50 REAL NOT NULL DEFAULT 0.0,
            pred_quota_5h_p85 REAL NOT NULL DEFAULT 0.0,
            pred_quota_weekly_p50 REAL NOT NULL DEFAULT 0.0,
            pred_steps_p50 REAL NOT NULL DEFAULT 1.0,
            pred_duration_sec_p50 REAL NOT NULL DEFAULT 0.0,
            confidence REAL NOT NULL DEFAULT 0.0,
            resolved_at TEXT,
            actual_usd REAL,
            actual_quota_5h_pct REAL,
            actual_steps INTEGER,
            actual_duration_sec REAL,
            abs_error_quota_5h REAL,
            within_p85 INTEGER
        );
        CREATE INDEX IF NOT EXISTS idx_pred_runs_conv_seq ON prediction_runs(conversation_id, task_seq);
        CREATE INDEX IF NOT EXISTS idx_pred_runs_created ON prediction_runs(created_at);
        CREATE INDEX IF NOT EXISTS idx_pred_runs_resolved ON prediction_runs(resolved_at);

        CREATE TABLE IF NOT EXISTS policy_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts TEXT NOT NULL,
            conversation_id TEXT NOT NULL DEFAULT '',
            task_seq INTEGER NOT NULL DEFAULT 0,
            scope_key TEXT NOT NULL DEFAULT '',
            chosen_model_id TEXT NOT NULL DEFAULT '',
            recommended_model_id TEXT NOT NULL DEFAULT '',
            propensity_chosen REAL NOT NULL DEFAULT 1.0,
            propensity_rec REAL NOT NULL DEFAULT 1.0,
            score_rec REAL NOT NULL DEFAULT 0.0,
            reward_actual REAL
        );
        CREATE INDEX IF NOT EXISTS idx_policy_logs_ts ON policy_logs(ts);

        CREATE TABLE IF NOT EXISTS task_refined_labels (
            conversation_id TEXT NOT NULL,
            task_seq INTEGER NOT NULL,
            refined_category TEXT NOT NULL,
            refined_archetype TEXT NOT NULL,
            complexity_scale TEXT NOT NULL DEFAULT 'M',
            confidence REAL NOT NULL DEFAULT 0.7,
            provider TEXT NOT NULL DEFAULT '',
            model_used TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL,
            PRIMARY KEY (conversation_id, task_seq)
        );
        CREATE TABLE IF NOT EXISTS ai_prompt_analyses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            prompt_hash TEXT NOT NULL,
            project_name TEXT NOT NULL DEFAULT '',
            provider TEXT NOT NULL DEFAULT '',
            model TEXT NOT NULL DEFAULT '',
            latency_ms REAL NOT NULL DEFAULT 0.0,
            status TEXT NOT NULL DEFAULT 'ok',
            error_text TEXT NOT NULL DEFAULT '',
            local_category TEXT NOT NULL DEFAULT '',
            local_archetype TEXT NOT NULL DEFAULT '',
            local_scale TEXT NOT NULL DEFAULT 'M',
            local_steps REAL NOT NULL DEFAULT 4.0,
            ai_category TEXT NOT NULL DEFAULT '',
            ai_archetype TEXT NOT NULL DEFAULT '',
            ai_scale TEXT NOT NULL DEFAULT 'M',
            ai_mode TEXT NOT NULL DEFAULT 'single',
            ai_steps REAL NOT NULL DEFAULT 4.0,
            ai_confidence REAL NOT NULL DEFAULT 0.0,
            subtasks_json TEXT NOT NULL DEFAULT '[]',
            rationale TEXT NOT NULL DEFAULT '',
            recommended_model_id TEXT NOT NULL DEFAULT '',
            priority_profile TEXT NOT NULL DEFAULT 'balanced',
            user_rating INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_ai_prompt_analyses_hash
            ON ai_prompt_analyses(prompt_hash, created_at DESC);
        CREATE INDEX IF NOT EXISTS idx_ai_prompt_analyses_cat
            ON ai_prompt_analyses(local_category, status, created_at DESC);
        """
    )


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    target = db_path if db_path is not None else get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=3.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=3000;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db(db_path: Path | None = None) -> int:
    conn = connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            );
            """
        )
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations"
        ).fetchone()
        current_version = int(row["v"]) if row is not None else 0

        if current_version < 1:
            conn.executescript(_MIGRATION_V1_SQL)
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (1, _utc_now_iso()),
            )
            current_version = 1

        # Idempotent additive columns on sessions for existing DBs
        sess_cols = {
            str(r["name"])
            for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
        }
        if "chat_title" not in sess_cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN chat_title TEXT")
        if "repo_name" not in sess_cols:
            conn.execute("ALTER TABLE sessions ADD COLUMN repo_name TEXT")

        task_cols = {
            str(r["name"])
            for r in conn.execute("PRAGMA table_info(tasks)").fetchall()
        }
        if "prompt_preview" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN prompt_preview TEXT NOT NULL DEFAULT ''")
        if "root_task_seq" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN root_task_seq INTEGER NOT NULL DEFAULT 0")
        if "checklist_step_id" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN checklist_step_id INTEGER")
        if "checklist_step_title" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN checklist_step_title TEXT NOT NULL DEFAULT ''")
        if "task_category" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN task_category TEXT NOT NULL DEFAULT ''")
        if "execution_mode" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN execution_mode TEXT NOT NULL DEFAULT 'single'")
        if "orchestrator_profile" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN orchestrator_profile TEXT NOT NULL DEFAULT ''")
        if "semantic_correction_flag" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN semantic_correction_flag INTEGER NOT NULL DEFAULT 0")
        if "edited_files_json" not in task_cols:
            conn.execute("ALTER TABLE tasks ADD COLUMN edited_files_json TEXT NOT NULL DEFAULT '{}'")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_exec_mode ON tasks(execution_mode)")

        existing_tables = {
            str(r["name"])
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "checklist_steps" not in existing_tables or "hierarchical_feedback" not in existing_tables:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS checklist_steps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    conversation_id TEXT NOT NULL,
                    root_task_seq INTEGER NOT NULL,
                    step_order INTEGER NOT NULL DEFAULT 0,
                    title TEXT NOT NULL,
                    normalized_title TEXT NOT NULL,
                    step_category TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'pending',
                    first_seen_at TEXT NOT NULL,
                    last_updated_at TEXT NOT NULL,
                    UNIQUE(conversation_id, root_task_seq, normalized_title)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS hierarchical_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    scope_level TEXT NOT NULL,
                    conversation_id TEXT NOT NULL,
                    root_task_seq INTEGER NOT NULL,
                    checklist_step_id INTEGER NOT NULL DEFAULT 0,
                    rating INTEGER NOT NULL,
                    updated_at TEXT NOT NULL,
                    UNIQUE(scope_level, conversation_id, root_task_seq, checklist_step_id)
                )
                """
            )
            conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_conv_root ON tasks(conversation_id, root_task_seq)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_checklist_steps_conv_root ON checklist_steps(conversation_id, root_task_seq, step_order)")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_hier_fb_conv_root ON hierarchical_feedback(conversation_id, root_task_seq)")
        else:
            cs_cols = {
                str(r["name"])
                for r in conn.execute("PRAGMA table_info(checklist_steps)").fetchall()
            }
            if "step_category" not in cs_cols:
                conn.execute("ALTER TABLE checklist_steps ADD COLUMN step_category TEXT NOT NULL DEFAULT ''")

        if "bandit_hierarchy_state" not in existing_tables:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS bandit_hierarchy_state (
                    scope_level TEXT NOT NULL,
                    scope_key TEXT NOT NULL,
                    context_bucket TEXT NOT NULL,
                    tier TEXT NOT NULL,
                    model_id TEXT NOT NULL,
                    alpha REAL NOT NULL DEFAULT 2.0,
                    beta REAL NOT NULL DEFAULT 1.0,
                    n_samples INTEGER NOT NULL DEFAULT 0,
                    n_direct_votes INTEGER NOT NULL DEFAULT 0,
                    n_inherited_votes INTEGER NOT NULL DEFAULT 0,
                    ewma_cost_usd REAL NOT NULL DEFAULT 0.0,
                    ewma_quota_5h_pct REAL NOT NULL DEFAULT 0.0,
                    avg_steps_per_unit REAL NOT NULL DEFAULT 1.0,
                    avg_turns_per_unit REAL NOT NULL DEFAULT 1.0,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (scope_level, scope_key, context_bucket, model_id)
                )
                """
            )

        snap_cols = {
            str(r["name"])
            for r in conn.execute("PRAGMA table_info(quota_snapshots)").fetchall()
        }
        if "inferred_remaining_fraction" not in snap_cols:
            conn.execute("ALTER TABLE quota_snapshots ADD COLUMN inferred_remaining_fraction REAL")
        if "inferred_error_pct" not in snap_cols:
            conn.execute("ALTER TABLE quota_snapshots ADD COLUMN inferred_error_pct REAL")
        if "rate_before_pct_per_usd" not in snap_cols:
            conn.execute("ALTER TABLE quota_snapshots ADD COLUMN rate_before_pct_per_usd REAL")
        if "rate_after_pct_per_usd" not in snap_cols:
            conn.execute("ALTER TABLE quota_snapshots ADD COLUMN rate_after_pct_per_usd REAL")
        if "auto_adjusted" not in snap_cols:
            conn.execute("ALTER TABLE quota_snapshots ADD COLUMN auto_adjusted INTEGER NOT NULL DEFAULT 0")

        step_cols = {
            str(r["name"])
            for r in conn.execute("PRAGMA table_info(steps_rollup)").fetchall()
        }
        if "step_usd" not in step_cols:
            conn.execute("ALTER TABLE steps_rollup ADD COLUMN step_usd REAL NOT NULL DEFAULT 0.0")
        if "pool" not in step_cols:
            conn.execute("ALTER TABLE steps_rollup ADD COLUMN pool TEXT NOT NULL DEFAULT ''")
        if "account_id" not in step_cols:
            conn.execute("ALTER TABLE steps_rollup ADD COLUMN account_id TEXT NOT NULL DEFAULT ''")
        if "checklist_step_id" not in step_cols:
            conn.execute("ALTER TABLE steps_rollup ADD COLUMN checklist_step_id INTEGER")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_steps_conv_task ON steps_rollup(conversation_id, task_seq)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_steps_ts_pool ON steps_rollup(ts, pool)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_steps_checklist ON steps_rollup(conversation_id, checklist_step_id)")

        _ensure_predictive_tables(conn)

        pred_cols = {
            str(r["name"])
            for r in conn.execute("PRAGMA table_info(prediction_runs)").fetchall()
        }
        if "turn_fingerprint" not in pred_cols:
            conn.execute("ALTER TABLE prediction_runs ADD COLUMN turn_fingerprint TEXT NOT NULL DEFAULT ''")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_pred_conv_fp ON prediction_runs(conversation_id, turn_fingerprint)")

        if current_version < 2:
            from core import migration_v2

            target_path = db_path if db_path is not None else get_db_path()
            migration_v2.run_migration_v2(target_path, conn=conn, create_backup=True)
            current_version = 2

        if current_version < 3:
            from core import migration_v3

            target_path = db_path if db_path is not None else get_db_path()
            migration_v3.run_migration_v3(target_path, conn=conn, create_backup=True)
            current_version = 3

        acc_count = conn.execute("SELECT COUNT(*) AS c FROM accounts").fetchone()["c"]
        if acc_count == 0:
            now = _utc_now_iso()
            conn.executemany(
                """
                INSERT INTO accounts(id, label, color_token, plan_tier, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    (acc_id, label, color, tier, active, now)
                    for acc_id, label, color, tier, active in _DEFAULT_ACCOUNTS
                ],
            )

        conn.commit()
        return current_version
    finally:
        conn.close()


def run_90d_rollup(conn: sqlite3.Connection, cutoff_iso: str) -> dict[str, int]:
    """Idempotently aggregate tasks older than cutoff_iso into monthly_rollups and prune raw rows.

    Subagent sessions (is_subagent = 1) are excluded from monthly_rollups aggregates
    and pruned from raw tables when older than cutoff_iso.
    """
    with conn:
        old_rows = conn.execute(
            """
            SELECT
                t.id,
                t.conversation_id,
                t.task_seq,
                COALESCE(s.is_subagent, 0) AS is_subagent
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(t.ended_at, t.started_at) < ?
            """,
            (cutoff_iso,),
        ).fetchall()

        primary_count = sum(1 for r in old_rows if int(r["is_subagent"]) == 0)
        subagent_count = len(old_rows) - primary_count

        agg_rows = []
        pruned_steps = 0
        if old_rows:
            agg_rows = conn.execute(
                """
                SELECT
                    substr(COALESCE(t.ended_at, t.started_at), 1, 7) AS month_key,
                    t.account_id,
                    t.model_id,
                    t.task_archetype,
                    COUNT(*) AS task_count,
                    COALESCE(SUM(t.input_tokens), 0) AS total_input_tokens,
                    COALESCE(SUM(t.cache_read_tokens), 0) AS total_cache_read_tokens,
                    COALESCE(SUM(t.output_tokens), 0) AS total_output_tokens,
                    COALESCE(SUM(t.usd_equivalent + t.subagent_usd_equivalent), 0.0) AS total_usd_equivalent,
                    COALESCE(SUM(t.savings_usd_vs_baseline), 0.0) AS total_savings_usd,
                    COALESCE(SUM(t.duration_sec), 0.0) AS total_duration_sec
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(t.ended_at, t.started_at) < ?
                  AND COALESCE(s.is_subagent, 0) = 0
                GROUP BY month_key, t.account_id, t.model_id, t.task_archetype
                """,
                (cutoff_iso,),
            ).fetchall()

            if agg_rows:
                conn.executemany(
                    """
                    INSERT INTO monthly_rollups(
                        month_key, account_id, model_id, task_archetype,
                        task_count, total_input_tokens, total_cache_read_tokens,
                        total_output_tokens, total_usd_equivalent,
                        total_savings_usd, total_duration_sec
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(month_key, account_id, model_id, task_archetype) DO UPDATE SET
                        task_count = task_count + excluded.task_count,
                        total_input_tokens = total_input_tokens + excluded.total_input_tokens,
                        total_cache_read_tokens = total_cache_read_tokens + excluded.total_cache_read_tokens,
                        total_output_tokens = total_output_tokens + excluded.total_output_tokens,
                        total_usd_equivalent = total_usd_equivalent + excluded.total_usd_equivalent,
                        total_savings_usd = total_savings_usd + excluded.total_savings_usd,
                        total_duration_sec = total_duration_sec + excluded.total_duration_sec
                    """,
                    [
                        (
                            str(r["month_key"]),
                            str(r["account_id"]),
                            str(r["model_id"]),
                            str(r["task_archetype"]),
                            int(r["task_count"]),
                            int(r["total_input_tokens"]),
                            int(r["total_cache_read_tokens"]),
                            int(r["total_output_tokens"]),
                            round(float(r["total_usd_equivalent"]), 6),
                            round(float(r["total_savings_usd"]), 6),
                            round(float(r["total_duration_sec"]), 3),
                        )
                        for r in agg_rows
                    ],
                )

            for r in old_rows:
                cur = conn.execute(
                    "DELETE FROM steps_rollup WHERE conversation_id = ? AND task_seq = ?",
                    (str(r["conversation_id"]), int(r["task_seq"])),
                )
                pruned_steps += max(0, int(cur.rowcount))

            conn.execute(
                "DELETE FROM tasks WHERE COALESCE(ended_at, started_at) < ?",
                (cutoff_iso,),
            )

            # Prune orphan steps older than cutoff_iso that no longer belong to any remaining task.
            cur_old_steps = conn.execute(
                """
                DELETE FROM steps_rollup
                WHERE ts < ?
                  AND NOT EXISTS (
                      SELECT 1 FROM tasks t
                      WHERE t.conversation_id = steps_rollup.conversation_id
                        AND t.task_seq = steps_rollup.task_seq
                  )
                """,
                (cutoff_iso,),
            )
            pruned_steps += max(0, int(cur_old_steps.rowcount))

        # O QUE FAZ: Poda tabelas auxiliares antigas (< cutoff_iso) para evitar crescimento ilimitado
        pruned_prediction_runs = max(
            0,
            int(
                conn.execute(
                    "DELETE FROM prediction_runs WHERE created_at < ?",
                    (cutoff_iso,),
                ).rowcount
            ),
        )
        pruned_refined_labels = max(
            0,
            int(
                conn.execute(
                    "DELETE FROM task_refined_labels WHERE updated_at < ?",
                    (cutoff_iso,),
                ).rowcount
            ),
        )
        pruned_checklist_steps = max(
            0,
            int(
                conn.execute(
                    "DELETE FROM checklist_steps WHERE last_updated_at < ?",
                    (cutoff_iso,),
                ).rowcount
            ),
        )
        pruned_hierarchical_feedback = max(
            0,
            int(
                conn.execute(
                    "DELETE FROM hierarchical_feedback WHERE updated_at < ?",
                    (cutoff_iso,),
                ).rowcount
            ),
        )
        pruned_tool_events = 0
        pruned_nudge_events = 0
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tool_events'"
        ).fetchone() is not None:
            pruned_tool_events = max(
                0,
                int(
                    conn.execute(
                        "DELETE FROM tool_events WHERE ts < ?",
                        (cutoff_iso,),
                    ).rowcount
                ),
            )
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='nudge_events'"
        ).fetchone() is not None:
            pruned_nudge_events = max(
                0,
                int(
                    conn.execute(
                        "DELETE FROM nudge_events WHERE ts < ?",
                        (cutoff_iso,),
                    ).rowcount
                ),
            )

    return {
        "rolled_up_tasks": primary_count,
        "pruned_steps": pruned_steps,
        "pruned_subagent_tasks": subagent_count,
        "rollup_groups_updated": len(agg_rows),
        "pruned_prediction_runs": pruned_prediction_runs,
        "pruned_refined_labels": pruned_refined_labels,
        "pruned_checklist_steps": pruned_checklist_steps,
        "pruned_hierarchical_feedback": pruned_hierarchical_feedback,
        "pruned_tool_events": pruned_tool_events,
        "pruned_nudge_events": pruned_nudge_events,
    }


def backfill_task_pricing(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    baseline_model_id: str = "gemini-4-neon-high",
) -> dict[str, int]:
    """Recalculate tier, model_family, effort, usd_equivalent, and savings for unpriced/unknown tasks."""
    from core import counterfactual, pricing

    rows = conn.execute(
        """
        SELECT id, model_id, tier, input_tokens, cache_read_tokens, output_tokens, usd_equivalent, baseline_model_id
        FROM tasks
        WHERE tier = 'unknown'
           OR (usd_equivalent = 0.0 AND (input_tokens + cache_read_tokens + output_tokens) > 0)
        """
    ).fetchall()

    updated = 0
    with conn:
        for r in rows:
            spec = pricing.resolve_model(str(r["model_id"] or ""), matrix)
            if not spec.priced:
                continue
            inp = int(r["input_tokens"] or 0)
            cached = int(r["cache_read_tokens"] or 0)
            out = int(r["output_tokens"] or 0)
            usd = pricing.compute_cost_usd(spec, inp, cached, out)
            base_id = str(r["baseline_model_id"] or "").strip() or baseline_model_id
            cf = counterfactual.compute_savings(usd, inp, cached, out, base_id, matrix)
            conn.execute(
                """
                UPDATE tasks
                SET model_family = ?,
                    effort = ?,
                    tier = ?,
                    usd_equivalent = ?,
                    savings_usd_vs_baseline = ?
                WHERE id = ?
                """,
                (
                    spec.model_family,
                    spec.effort,
                    spec.tier,
                    round(usd, 6),
                    round(float(cf["savings_usd"]), 6),
                    int(r["id"]),
                ),
            )
            updated += 1

    return {"scanned": len(rows), "updated": updated}


def backfill_task_archetypes(conn: sqlite3.Connection) -> dict[str, int]:
    """Reclassify tasks labeled 'chat' using persisted steps_rollup tool history."""
    from core import transcript

    rows = conn.execute(
        """
        SELECT id, conversation_id, task_seq, tool_error_count
        FROM tasks
        WHERE task_archetype = 'chat'
        """
    ).fetchall()

    updated = 0
    with conn:
        for r in rows:
            tool_rows = conn.execute(
                """
                SELECT tool_name, COUNT(*) AS c
                FROM steps_rollup
                WHERE conversation_id = ? AND task_seq = ?
                  AND tool_name IS NOT NULL AND tool_name != ''
                GROUP BY tool_name
                """,
                (str(r["conversation_id"]), int(r["task_seq"])),
            ).fetchall()
            if not tool_rows:
                continue
            tool_counts = {str(tr["tool_name"]): int(tr["c"]) for tr in tool_rows}
            new_arch = transcript.classify_archetype(
                tool_counts, int(r["tool_error_count"] or 0)
            )
            if new_arch != "chat":
                conn.execute(
                    "UPDATE tasks SET task_archetype = ? WHERE id = ?",
                    (new_arch, int(r["id"])),
                )
                updated += 1

    return {"scanned": len(rows), "updated": updated}


def backfill_task_quota(conn: sqlite3.Connection, matrix: dict[str, object]) -> dict[str, int]:
    """Populate quota_pct_delta (5h), quota_source, and extra_json['quota_pct_weekly_delta'] on tasks."""
    import json
    from core import pricing, quota

    rows = conn.execute(
        """
        SELECT id, account_id, model_id, usd_equivalent, subagent_usd_equivalent, extra_json
        FROM tasks
        WHERE usd_equivalent > 0 OR subagent_usd_equivalent > 0
        """
    ).fetchall()

    updated = 0
    with conn:
        for r in rows:
            spec = pricing.resolve_model(str(r["model_id"] or ""), matrix)
            total_usd = float(r["usd_equivalent"] or 0.0) + float(r["subagent_usd_equivalent"] or 0.0)
            q_deltas = quota.estimate_task_quota_deltas(
                conn, str(r["account_id"] or "acc-1"), spec.pool, total_usd
            )
            extra: dict[str, object] = {}
            if r["extra_json"]:
                try:
                    parsed = json.loads(str(r["extra_json"]))
                    if isinstance(parsed, dict):
                        extra = parsed
                except json.JSONDecodeError:
                    extra = {}
            extra["quota_pct_weekly_delta"] = q_deltas["pct_weekly"]
            extra["tasks_per_5h_cycle"] = q_deltas["tasks_per_5h_cycle"]
            extra["pool"] = spec.pool
            conn.execute(
                """
                UPDATE tasks
                SET quota_pct_delta = ?, quota_source = ?, extra_json = ?
                WHERE id = ?
                """,
                (
                    float(q_deltas["pct_5h"]),
                    str(q_deltas["source"]),
                    json.dumps(extra),
                    int(r["id"]),
                ),
            )
            updated += 1

    return {"scanned": len(rows), "updated": updated}
