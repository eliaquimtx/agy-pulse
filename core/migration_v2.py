from __future__ import annotations

import json
import re
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

_DEBUG_INTENT_RE = re.compile(
    r"\b(debug|bug|erro|error|fix|corrig|falha|fail|crash|exception|traceback|stack\s*trace|quebr|broken|regress)\b",
    re.IGNORECASE,
)

_EDIT_TOOLS = frozenset(
    {
        "edit_file",
        "write_file",
        "write_to_file",
        "replace_file_content",
        "multi_replace_file_content",
        "replace_symbol_body",
        "replace_content",
        "insert_after_symbol",
        "insert_before_symbol",
    }
)
_OPS_TOOLS = frozenset({"run_command", "command_status", "send_command_input"})
_RESEARCH_TOOLS = frozenset(
    {
        "read_file",
        "view_file",
        "grep_search",
        "find_by_name",
        "list_dir",
        "search_web",
        "read_url_content",
        "find_symbol",
        "get_symbols_overview",
    }
)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _bare_tool_name(name: str) -> str:
    raw = str(name or "").strip()
    if ":" in raw:
        return raw.rsplit(":", 1)[-1]
    return raw


def _infer_tool_archetype(tool_counts: dict[str, int]) -> str:
    bare_counts: dict[str, int] = {}
    for k, v in tool_counts.items():
        if v > 0:
            bk = _bare_tool_name(k)
            bare_counts[bk] = bare_counts.get(bk, 0) + v
    if any(bare_counts.get(t, 0) > 0 for t in _EDIT_TOOLS):
        return "code_edit"
    if any(bare_counts.get(t, 0) > 0 for t in _OPS_TOOLS):
        return "ops"
    if any(bare_counts.get(t, 0) > 0 for t in _RESEARCH_TOOLS):
        return "research"
    return "chat"


def run_migration_v2(
    db_path: Path,
    conn: sqlite3.Connection | None = None,
    *,
    create_backup: bool = True,
) -> dict[str, object]:
    """Run idempotent schema/data migration to v2 with optional WAL-safe backup."""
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
            "SELECT 1 FROM schema_migrations WHERE version = 2"
        ).fetchone()
        if row is not None:
            return {
                "applied": False,
                "backup_path": None,
                "deduped_predictions": 0,
                "reclassified_tasks": 0,
                "cleaned_correction_flags": 0,
            }

        # Check if there is existing data worth backing up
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

        deduped_predictions = 0
        reclassified_tasks = 0
        cleaned_correction_flags = 0

        with conn:
            # 1. Deduplicate prediction_runs per (conversation_id, task_seq)
            has_pred = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='prediction_runs'"
            ).fetchone()
            if has_pred is not None:
                groups = conn.execute(
                    """
                    SELECT conversation_id, task_seq, COUNT(*) AS cnt
                    FROM prediction_runs
                    WHERE conversation_id != ''
                    GROUP BY conversation_id, task_seq
                    HAVING cnt > 1
                    """
                ).fetchall()
                for g in groups:
                    conv_id = str(g["conversation_id"])
                    t_seq = int(g["task_seq"])
                    rows = conn.execute(
                        """
                        SELECT id, resolved_at
                        FROM prediction_runs
                        WHERE conversation_id = ? AND task_seq = ?
                        ORDER BY id ASC
                        """,
                        (conv_id, t_seq),
                    ).fetchall()
                    resolved_ids = [int(r["id"]) for r in rows if r["resolved_at"] is not None]
                    if resolved_ids:
                        keep_id = resolved_ids[-1]
                    else:
                        keep_id = int(rows[-1]["id"])
                    del_ids = [int(r["id"]) for r in rows if int(r["id"]) != keep_id]
                    if del_ids:
                        placeholders = ",".join("?" for _ in del_ids)
                        cur = conn.execute(
                            f"DELETE FROM prediction_runs WHERE id IN ({placeholders})",
                            del_ids,
                        )
                        deduped_predictions += max(0, int(cur.rowcount))

            # 2. Reclassify post-hoc leaked 'debug' tasks lacking debug intent
            if has_tasks is not None:
                debug_rows = conn.execute(
                    """
                    SELECT id, conversation_id, task_seq, prompt_preview, checklist_step_title
                    FROM tasks
                    WHERE task_archetype = 'debug'
                    """
                ).fetchall()
                for t in debug_rows:
                    text = f"{t['prompt_preview'] or ''} {t['checklist_step_title'] or ''}"
                    if _DEBUG_INTENT_RE.search(text):
                        continue
                    step_rows = conn.execute(
                        """
                        SELECT tool_name, COUNT(*) AS c
                        FROM steps_rollup
                        WHERE conversation_id = ? AND task_seq = ? AND tool_name IS NOT NULL AND tool_name != ''
                        GROUP BY tool_name
                        """,
                        (str(t["conversation_id"]), int(t["task_seq"])),
                    ).fetchall()
                    tool_counts = {str(sr["tool_name"]): int(sr["c"]) for sr in step_rows}
                    new_arch = _infer_tool_archetype(tool_counts)
                    if new_arch != "debug":
                        conn.execute(
                            "UPDATE tasks SET task_archetype = ? WHERE id = ?",
                            (new_arch, int(t["id"])),
                        )
                        reclassified_tasks += 1

                # 3. Clean false-positive user_correction_flag rows
                flagged_rows = conn.execute(
                    """
                    SELECT id, tool_error_count, extra_json
                    FROM tasks
                    WHERE user_correction_flag = 1
                    """
                ).fetchall()
                for t in flagged_rows:
                    if int(t["tool_error_count"] or 0) > 0:
                        continue
                    raw_extra = str(t["extra_json"] or "{}")
                    try:
                        extra = json.loads(raw_extra)
                        if not isinstance(extra, dict):
                            continue
                    except Exception:
                        # Preserve malformed JSON rows untouched
                        continue
                    if extra.get("user_rating") == -1:
                        continue
                    if str(extra.get("exec_outcome") or "") == "fail":
                        continue
                    if int(extra.get("file_thrash") or 0) >= 3:
                        continue
                    conn.execute(
                        "UPDATE tasks SET user_correction_flag = 0 WHERE id = ?",
                        (int(t["id"]),),
                    )
                    cleaned_correction_flags += 1

            # 4. Invalidate stale bandit caches so they rebuild from unbiased tasks
            for tbl in ("bandit_state", "bandit_hierarchy_state"):
                exists = conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (tbl,),
                ).fetchone()
                if exists is not None:
                    conn.execute(f"DELETE FROM {tbl}")

            # 5. Record schema version 2
            conn.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (2, ?)",
                (_utc_now_iso(),),
            )

        return {
            "applied": True,
            "backup_path": backup_path,
            "deduped_predictions": deduped_predictions,
            "reclassified_tasks": reclassified_tasks,
            "cleaned_correction_flags": cleaned_correction_flags,
        }
    finally:
        if owns_conn:
            conn.close()
