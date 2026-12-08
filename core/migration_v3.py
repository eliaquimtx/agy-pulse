from __future__ import annotations

import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

_MIGRATION_V3_SQL = """
-- 1. Granular per-tool-call telemetry (1 row per tool call inside a step)
CREATE TABLE IF NOT EXISTS tool_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL,
    task_seq INTEGER NOT NULL DEFAULT 0,
    step_index INTEGER NOT NULL,
    call_index INTEGER NOT NULL DEFAULT 0,
    ts TEXT NOT NULL,
    account_id TEXT NOT NULL DEFAULT 'acc-1',
    project_name TEXT NOT NULL DEFAULT '',
    model_id TEXT NOT NULL DEFAULT '',
    raw_tool_name TEXT NOT NULL,
    canonical_tool TEXT NOT NULL,
    mcp_server TEXT NOT NULL DEFAULT '',
    optimizer_id TEXT NOT NULL DEFAULT '',
    execution_mode TEXT NOT NULL DEFAULT 'raw',
    target_path TEXT NOT NULL DEFAULT '',
    target_ext TEXT NOT NULL DEFAULT '',
    file_total_lines INTEGER NOT NULL DEFAULT 0,
    lines_shown INTEGER NOT NULL DEFAULT 0,
    result_bytes INTEGER NOT NULL DEFAULT 0,
    truncated_bytes INTEGER NOT NULL DEFAULT 0,
    estimated_result_tokens INTEGER NOT NULL DEFAULT 0,
    estimated_raw_tokens INTEGER NOT NULL DEFAULT 0,
    saved_tokens INTEGER NOT NULL DEFAULT 0,
    savings_confidence TEXT NOT NULL DEFAULT 'none',
    avoidable_raw_tokens INTEGER NOT NULL DEFAULT 0,
    missed_optimizer_id TEXT NOT NULL DEFAULT '',
    is_error INTEGER NOT NULL DEFAULT 0,
    error_class TEXT NOT NULL DEFAULT '',
    rtk_command_id INTEGER,
    UNIQUE(conversation_id, step_index, call_index)
);
CREATE INDEX IF NOT EXISTS idx_tool_events_conv_task ON tool_events(conversation_id, task_seq);
CREATE INDEX IF NOT EXISTS idx_tool_events_opt_ts ON tool_events(optimizer_id, ts);
CREATE INDEX IF NOT EXISTS idx_tool_events_missed ON tool_events(missed_optimizer_id, ts);

-- 2. Every nudge / shadow / guardrail evaluation & post-nudge outcome
CREATE TABLE IF NOT EXISTS nudge_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT NOT NULL,
    conversation_id TEXT NOT NULL,
    task_seq INTEGER NOT NULL DEFAULT 0,
    step_index INTEGER NOT NULL DEFAULT 0,
    model_id TEXT NOT NULL DEFAULT '',
    model_family TEXT NOT NULL DEFAULT 'unknown',
    rule_id TEXT NOT NULL,
    optimizer_id TEXT NOT NULL DEFAULT '',
    mode TEXT NOT NULL,
    suppression_reason TEXT NOT NULL DEFAULT '',
    expected_gain_tokens INTEGER NOT NULL DEFAULT 0,
    nudge_tokens INTEGER NOT NULL DEFAULT 0,
    message_preview TEXT NOT NULL DEFAULT '',
    outcome_status TEXT NOT NULL DEFAULT 'pending',
    post_nudge_retry INTEGER NOT NULL DEFAULT 0,
    realized_saved_tokens INTEGER NOT NULL DEFAULT 0,
    cache_hit_before REAL,
    cache_hit_after REAL,
    reconciled_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_nudge_events_conv ON nudge_events(conversation_id, ts);
CREATE INDEX IF NOT EXISTS idx_nudge_events_rule_fam ON nudge_events(rule_id, model_family);

-- 3. Online Thompson Sampling posterior per (rule_id, model_family)
CREATE TABLE IF NOT EXISTS nudge_bandit_state (
    rule_id TEXT NOT NULL,
    model_family TEXT NOT NULL,
    alpha REAL NOT NULL DEFAULT 2.0,
    beta REAL NOT NULL DEFAULT 1.0,
    n_emitted INTEGER NOT NULL DEFAULT 0,
    n_adopted INTEGER NOT NULL DEFAULT 0,
    n_retried INTEGER NOT NULL DEFAULT 0,
    ewma_net_tokens REAL NOT NULL DEFAULT 0.0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (rule_id, model_family)
);

-- 4. Periodic/manual RTK & ecosystem health/version snapshots
CREATE TABLE IF NOT EXISTS optimizer_sync_state (
    optimizer_id TEXT PRIMARY KEY,
    last_rtk_row_id INTEGER NOT NULL DEFAULT 0,
    installed_version TEXT NOT NULL DEFAULT '',
    latest_version TEXT NOT NULL DEFAULT '',
    update_available INTEGER NOT NULL DEFAULT 0,
    deprecation_notice TEXT NOT NULL DEFAULT '',
    health_status TEXT NOT NULL DEFAULT 'unknown',
    health_detail TEXT NOT NULL DEFAULT '',
    checked_at TEXT NOT NULL DEFAULT '',
    extra_json TEXT NOT NULL DEFAULT '{}'
);
"""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_migration_v3(
    db_path: Path,
    conn: sqlite3.Connection | None = None,
    *,
    create_backup: bool = True,
) -> dict[str, object]:
    """Run idempotent schema migration to v3 with optional WAL-safe backup."""
    owns_conn = conn is None
    if conn is None:
        conn = sqlite3.connect(str(db_path), timeout=3.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA busy_timeout=3000;")

    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            )
            """
        )
        row = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version = 3"
        ).fetchone()
        if row is not None:
            return {
                "applied": False,
                "backup_path": None,
            }

        task_count = 0
        has_tasks = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'"
        ).fetchone()
        if has_tasks is not None:
            task_count = int(conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0])

        backup_path: str | None = None
        if create_backup and db_path.exists() and task_count > 0:
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
            except sqlite3.DatabaseError:
                pass
            ts_slug = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            bak_file = db_path.parent / f"{db_path.name}.bak-{ts_slug}"
            shutil.copy2(db_path, bak_file)
            backup_path = str(bak_file)

        conn.executescript(_MIGRATION_V3_SQL)
        with conn:
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (3, _utc_now_iso()),
            )

        return {
            "applied": True,
            "backup_path": backup_path,
        }
    finally:
        if owns_conn:
            conn.close()
