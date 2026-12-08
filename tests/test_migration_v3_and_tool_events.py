from __future__ import annotations

from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# Task A1: Unified Path Resolvers (core/paths.py)
# ---------------------------------------------------------------------------


def test_guard_policy_path_uses_base_dir_without_touching_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core import paths

    monkeypatch.delenv("AGY_PULSE_GUARD_POLICY", raising=False)
    monkeypatch.delenv("AGY_PULSE_DATA_DIR", raising=False)
    monkeypatch.delenv("AGY_PULSE_SETTINGS", raising=False)

    p = paths.get_guard_policy_path(base_dir=tmp_path)
    assert p == tmp_path / "guard_policy.json"


def test_path_precedence_env_override_data_dir_settings_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from core import paths

    settings_dir = tmp_path / "from_settings"
    data_dir = tmp_path / "from_data_dir"
    explicit_file = tmp_path / "explicit" / "custom_guard_policy.json"

    monkeypatch.delenv("AGY_PULSE_GUARD_POLICY", raising=False)
    monkeypatch.delenv("AGY_PULSE_DATA_DIR", raising=False)
    monkeypatch.setenv("AGY_PULSE_SETTINGS", str(settings_dir / "settings.json"))

    assert paths.get_guard_policy_path() == settings_dir / "guard_policy.json"
    assert paths.get_user_optimizers_path() == settings_dir / "optimizers.user.json"
    assert paths.get_guard_sessions_dir() == settings_dir / "guard_sessions"
    assert paths.get_ecosystem_updates_cache_path() == settings_dir / "ecosystem_updates.json"

    monkeypatch.setenv("AGY_PULSE_DATA_DIR", str(data_dir))
    assert paths.get_guard_policy_path() == data_dir / "guard_policy.json"
    assert paths.get_user_optimizers_path() == data_dir / "optimizers.user.json"

    monkeypatch.setenv("AGY_PULSE_GUARD_POLICY", str(explicit_file))
    assert paths.get_guard_policy_path() == explicit_file

    # Explicit base_dir argument still overrides env when AGY_PULSE_GUARD_POLICY is unset
    monkeypatch.delenv("AGY_PULSE_GUARD_POLICY", raising=False)
    custom_base = tmp_path / "arg_base"
    assert paths.get_guard_policy_path(base_dir=custom_base) == custom_base / "guard_policy.json"


def test_get_rtk_db_paths_respects_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core import paths

    monkeypatch.setenv("AGY_PULSE_RTK_DIR", str(tmp_path))
    res = paths.get_rtk_db_paths()
    assert res == {
        "history": tmp_path / "history.db",
        "recall": tmp_path / "recall.db",
    }


def test_sync_stamp_watches_v2_ecosystem_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from core import paths

    monkeypatch.delenv("AGY_PULSE_GUARD_POLICY", raising=False)
    monkeypatch.delenv("AGY_PULSE_USER_OPTIMIZERS", raising=False)
    monkeypatch.delenv("AGY_PULSE_ECOSYSTEM_UPDATES", raising=False)
    monkeypatch.setenv("AGY_PULSE_DATA_DIR", str(tmp_path))

    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"

    s0 = paths.get_sync_stamp(db_path=db_path, settings_path=settings_path)["version"]

    (tmp_path / "optimizers.user.json").write_text("{}", encoding="utf-8")
    s1 = paths.get_sync_stamp(db_path=db_path, settings_path=settings_path)["version"]
    assert s1 != s0

    (tmp_path / "guard_policy.json").write_text("{}", encoding="utf-8")
    s2 = paths.get_sync_stamp(db_path=db_path, settings_path=settings_path)["version"]
    assert s2 != s1

    (tmp_path / "ecosystem_updates.json").write_text("{}", encoding="utf-8")
    s3 = paths.get_sync_stamp(db_path=db_path, settings_path=settings_path)["version"]
    assert s3 != s2


# ---------------------------------------------------------------------------
# Task A2: Schema v3 Migration & Retention Pruning
# ---------------------------------------------------------------------------


def test_init_db_creates_schema_v3_tables_and_indexes(tmp_path: Path) -> None:
    from core import db

    db_path = tmp_path / "telemetry.db"
    version = db.init_db(db_path)
    assert version == 3
    assert db.SCHEMA_VERSION == 3

    conn = db.connect(db_path)
    try:
        tables = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert {
            "tool_events",
            "nudge_events",
            "nudge_bandit_state",
            "optimizer_sync_state",
        }.issubset(tables)

        indexes = {
            r["name"]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        assert {
            "idx_tool_events_conv_task",
            "idx_tool_events_opt_ts",
            "idx_tool_events_missed",
            "idx_nudge_events_conv",
            "idx_nudge_events_rule_fam",
        }.issubset(indexes)

        mig = conn.execute("SELECT MAX(version) AS v FROM schema_migrations").fetchone()
        assert int(mig["v"]) == 3
    finally:
        conn.close()


def test_upgrade_v2_db_creates_backup_and_is_idempotent(tmp_path: Path) -> None:
    import sqlite3
    from core import db, migration_v3

    db_path = tmp_path / "v2.db"
    # Bootstrap a DB, seed a task, then downgrade schema_migrations to v2 and drop v3 tables
    db.init_db(db_path)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    with conn:
        conn.execute(
            """
            INSERT INTO sessions(conversation_id, account_id, last_active_at)
            VALUES ('conv-v2', 'acc-1', '2026-12-01T10:00:00Z')
            """
        )
        conn.execute(
            """
            INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, model_id)
            VALUES ('conv-v2', 1, 'acc-1', '2026-12-01T10:00:00Z', 'gemini-4-neon-high')
            """
        )
        conn.execute("DELETE FROM schema_migrations WHERE version >= 3")
        for tbl in ("tool_events", "nudge_events", "nudge_bandit_state", "optimizer_sync_state"):
            conn.execute(f"DROP TABLE IF EXISTS {tbl}")
    conn.close()

    res1 = migration_v3.run_migration_v3(db_path, create_backup=True)
    assert res1["applied"] is True
    assert res1["backup_path"] is not None
    assert Path(str(res1["backup_path"])).exists()

    # Idempotent re-run
    res2 = migration_v3.run_migration_v3(db_path, create_backup=True)
    assert res2["applied"] is False
    assert res2["backup_path"] is None

    # Existing v2 row preserved
    conn = db.connect(db_path)
    try:
        cnt = conn.execute("SELECT COUNT(*) AS c FROM tasks WHERE conversation_id='conv-v2'").fetchone()["c"]
        assert int(cnt) == 1
    finally:
        conn.close()


def test_run_90d_rollup_prunes_old_tool_and_nudge_events_only(tmp_path: Path) -> None:
    from core import db

    db_path = tmp_path / "rollup.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO tool_events(conversation_id, task_seq, step_index, call_index, ts, raw_tool_name, canonical_tool)
                VALUES
                    ('c1', 1, 1, 0, '2026-01-01T00:00:00Z', 'read_file', 'read_file'),
                    ('c1', 1, 2, 0, '2026-12-01T00:00:00Z', 'read_file', 'read_file')
                """
            )
            conn.execute(
                """
                INSERT INTO nudge_events(ts, conversation_id, rule_id, mode)
                VALUES
                    ('2026-01-01T00:00:00Z', 'c1', 'N1_file_not_found_cascade', 'shadow'),
                    ('2026-12-01T00:00:00Z', 'c1', 'N1_file_not_found_cascade', 'nudge')
                """
            )
            conn.execute(
                """
                INSERT INTO nudge_bandit_state(rule_id, model_family, updated_at)
                VALUES ('N1_file_not_found_cascade', 'gemini', '2026-01-01T00:00:00Z')
                """
            )
            conn.execute(
                """
                INSERT INTO optimizer_sync_state(optimizer_id, checked_at)
                VALUES ('rtk', '2026-01-01T00:00:00Z')
                """
            )

        summary = db.run_90d_rollup(conn, "2026-06-01T00:00:00Z")
        assert summary["pruned_tool_events"] == 1
        assert summary["pruned_nudge_events"] == 1

        assert conn.execute("SELECT COUNT(*) FROM tool_events").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM nudge_events").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM nudge_bandit_state").fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM optimizer_sync_state").fetchone()[0] == 1
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Task A3: bare_tool_name, _unquote_arg, unwrap_tool_call & tool_events
# ---------------------------------------------------------------------------


def test_bare_tool_name_and_unwrap_tool_call() -> None:
    from core import migration_v2, transcript

    assert transcript.bare_tool_name("serena:replace_symbol_body") == "replace_symbol_body"
    assert transcript.bare_tool_name("read_file") == "read_file"
    assert transcript.bare_tool_name("") == ""

    assert migration_v2._infer_tool_archetype({"serena:replace_symbol_body": 1}) == "code_edit"
    assert migration_v2._infer_tool_archetype({"serena:find_symbol": 2}) == "research"

    # Lazy MCP call_mcp_tool with JSON-quoted strings
    tc_lazy = {
        "name": "call_mcp_tool",
        "args": {
            "ServerName": '"local-docs"',
            "ToolName": '"search_docs"',
            "Arguments": '{"query":"foo","tokens":1500}',
        },
    }
    server, canonical, args = transcript.unwrap_tool_call(tc_lazy)
    assert server == "local-docs"
    assert canonical == "local-docs:search_docs"
    assert args == {"query": "foo", "tokens": 1500}

    # Eager MCP with doubled prefix
    tc_eager = {
        "name": "mcp_context7_context7_query-docs",
        "args": {"libraryId": '"/vercel/next.js"', "query": '"app router"'},
    }
    server2, canonical2, args2 = transcript.unwrap_tool_call(tc_eager)
    assert server2 == "context7"
    assert canonical2 == "context7:query-docs"
    assert args2["libraryId"] == "/vercel/next.js"


def test_serena_edit_classifies_as_code_edit_and_doom_loop_detects_oscillation(tmp_path: Path) -> None:
    import json
    from core import db, doom_loop, pricing, transcript

    db_path = tmp_path / "serena.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    matrix = pricing.load_matrix()

    tfile = tmp_path / "transcript.jsonl"
    events = [
        {"type": "USER_INPUT", "step_index": 1, "created_at": "2026-12-08T10:00:00Z", "content": "Refactor symbol"},
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 2,
            "created_at": "2026-12-08T10:00:02Z",
            "model": "gemini-4-neon-low",
            "input_tokens": 1000,
            "cache_read_tokens": 0,
            "output_tokens": 100,
            "tool_calls": [
                {
                    "name": "call_mcp_tool",
                    "args": {
                        "ServerName": '"serena"',
                        "ToolName": '"replace_symbol_body"',
                        "Arguments": '{"relative_path":"core/app.py"}',
                    },
                }
            ],
        },
        {
            "type": "GENERIC",
            "step_index": 3,
            "created_at": "2026-12-08T10:00:03Z",
            "status": "ERROR",
            "is_error": True,
            "content": "LSP error: symbol not found",
        },
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 4,
            "created_at": "2026-12-08T10:00:05Z",
            "model": "gemini-4-neon-low",
            "input_tokens": 1200,
            "cache_read_tokens": 500,
            "output_tokens": 100,
            "tool_calls": [
                {
                    "name": "call_mcp_tool",
                    "args": {
                        "ServerName": '"serena"',
                        "ToolName": '"replace_symbol_body"',
                        "Arguments": '{"relative_path":"core/app.py"}',
                    },
                }
            ],
        },
        {
            "type": "GENERIC",
            "step_index": 5,
            "created_at": "2026-12-08T10:00:06Z",
            "status": "ERROR",
            "is_error": True,
            "content": "LSP error: symbol not found",
        },
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 6,
            "created_at": "2026-12-08T10:00:08Z",
            "model": "gemini-4-neon-low",
            "input_tokens": 1300,
            "cache_read_tokens": 600,
            "output_tokens": 100,
            "tool_calls": [
                {
                    "name": "call_mcp_tool",
                    "args": {
                        "ServerName": '"serena"',
                        "ToolName": '"replace_symbol_body"',
                        "Arguments": '{"relative_path":"core/app.py"}',
                    },
                }
            ],
        },
    ]
    tfile.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

    try:
        summary = transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-serena",
            transcript_path=tfile,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=True,
        )
        assert summary["task_archetype"] == "code_edit"

        dl = doom_loop.detect_doom_loop(conn, "conv-serena")
        assert dl["signals"]["edit_fail_oscillation"] >= 1
    finally:
        conn.close()


def test_read_file_and_run_command_tool_events_ingestion(tmp_path: Path) -> None:
    import json
    from core import db, pricing, transcript

    db_path = tmp_path / "tools.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    matrix = pricing.load_matrix()

    tfile = tmp_path / "transcript.jsonl"
    events = [
        {"type": "USER_INPUT", "step_index": 1, "created_at": "2026-12-08T10:00:00Z", "content": "Inspect files"},
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 2,
            "created_at": "2026-12-08T10:00:02Z",
            "model": "gemini-4-neon-low",
            "input_tokens": 1000,
            "cache_read_tokens": 0,
            "output_tokens": 100,
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"C:\\\\repo\\\\big.py"', "StartLine": 100, "EndLine": 180}},
                {"name": "read_file", "args": {"Path": '"C:\\\\repo\\\\huge.py"'}},
                {"name": "read_file", "args": {"Path": '"C:\\\\repo\\\\missing.py"'}},
                {"name": "run_command", "args": {"CommandLine": '"git status"'}},
                {"name": "run_command", "args": {"CommandLine": '"rtk bypass pytest -q"'}},
                {"name": "run_command", "args": {"CommandLine": '"rtk pytest -q"'}},
            ],
        },
        {
            "type": "GENERIC",
            "step_index": 3,
            "created_at": "2026-12-08T10:00:03Z",
            "content": "Showing lines 100-180 of 600\n" + ("x" * 2000),
        },
        {
            "type": "GENERIC",
            "step_index": 4,
            "created_at": "2026-12-08T10:00:04Z",
            "content": "Partial read (lines 1-526 of 526). Showing bytes 0-46080 of 52438\n" + ("y" * 400),
        },
        {
            "type": "GENERIC",
            "step_index": 5,
            "created_at": "2026-12-08T10:00:05Z",
            "status": "ERROR",
            "content": "Error: file C:\\repo\\missing.py does not exist",
        },
        {
            "type": "GENERIC",
            "step_index": 6,
            "created_at": "2026-12-08T10:00:06Z",
            "content": "A pre-tool hook changed the arguments of this tool call before it ran. Changed: CommandLine.\nCommand exited with code 0.\nOn branch main",
        },
        {
            "type": "GENERIC",
            "step_index": 7,
            "created_at": "2026-12-08T10:00:07Z",
            "content": "Command exited with code 0.\n10 passed",
        },
        {
            "type": "GENERIC",
            "step_index": 8,
            "created_at": "2026-12-08T10:00:08Z",
            "content": "Command exited with code 0.\n10 passed",
        },
    ]
    tfile.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

    try:
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-tools",
            transcript_path=tfile,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=True,
        )
        rows = conn.execute(
            "SELECT * FROM tool_events WHERE conversation_id='conv-tools' ORDER BY step_index, call_index"
        ).fetchall()
        assert len(rows) == 6

        # 0: sliced read_file
        assert rows[0]["canonical_tool"] == "read_file"
        assert rows[0]["optimizer_id"] == "native_read_slice"
        assert rows[0]["execution_mode"] == "optimized"
        assert rows[0]["savings_confidence"] == "exact"
        assert rows[0]["file_total_lines"] == 600
        assert rows[0]["lines_shown"] == 81
        assert rows[0]["saved_tokens"] > 0
        assert rows[0]["target_ext"] == ".py"

        # 1: partial byte-truncated full read
        assert rows[1]["file_total_lines"] == 526
        assert rows[1]["result_bytes"] >= 52438
        assert rows[1]["execution_mode"] == "raw"

        # 2: missing file error
        assert rows[2]["is_error"] == 1
        assert rows[2]["error_class"] == "file_not_found"

        # 3: hook_rewritten run_command
        assert rows[3]["execution_mode"] == "hook_rewritten"

        # 4: rtk bypass
        assert rows[4]["execution_mode"] == "bypass"

        # 5: explicit rtk
        assert rows[5]["execution_mode"] == "optimized"
        assert rows[5]["optimizer_id"] == "rtk"
    finally:
        conn.close()


def test_cross_chunk_tool_event_pairing_updates_without_duplicating(tmp_path: Path) -> None:
    import json
    from core import db, pricing, transcript

    db_path = tmp_path / "cross_chunk.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    matrix = pricing.load_matrix()

    tfile = tmp_path / "transcript.jsonl"
    chunk1 = [
        {"type": "USER_INPUT", "step_index": 1, "created_at": "2026-12-08T10:00:00Z", "content": "Read two files"},
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 2,
            "created_at": "2026-12-08T10:00:02Z",
            "model": "gemini-4-neon-low",
            "input_tokens": 1000,
            "cache_read_tokens": 0,
            "output_tokens": 100,
            "tool_calls": [
                {"name": "read_file", "args": {"Path": '"C:\\\\repo\\\\a.py"', "StartLine": 10, "EndLine": 50}},
                {"name": "read_file", "args": {"Path": '"C:\\\\repo\\\\b.py"'}},
            ],
        },
    ]
    tfile.write_text("\n".join(json.dumps(e) for e in chunk1) + "\n", encoding="utf-8")

    try:
        # Ingest chunk 1 (no results yet)
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-chunk",
            transcript_path=tfile,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=False,
        )
        rows1 = conn.execute(
            "SELECT * FROM tool_events WHERE conversation_id='conv-chunk' ORDER BY call_index"
        ).fetchall()
        assert len(rows1) == 2
        assert rows1[0]["result_bytes"] == 0
        assert rows1[1]["result_bytes"] == 0

        # Append chunk 2 with matching GENERIC and TOOL_RESULT steps
        chunk2 = [
            {
                "type": "GENERIC",
                "step_index": 3,
                "created_at": "2026-12-08T10:00:03Z",
                "content": "Showing lines 10-50 of 400\n" + ("a" * 1000),
            },
            {
                "type": "TOOL_RESULT",
                "step_index": 4,
                "created_at": "2026-12-08T10:00:04Z",
                "status": "ERROR",
                "content": "File does not exist",
            },
        ]
        with tfile.open("a", encoding="utf-8") as fh:
            for e in chunk2:
                fh.write(json.dumps(e) + "\n")

        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-chunk",
            transcript_path=tfile,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="agy-pulse",
            finalize_task=True,
        )
        rows2 = conn.execute(
            "SELECT * FROM tool_events WHERE conversation_id='conv-chunk' ORDER BY call_index"
        ).fetchall()
        assert len(rows2) == 2
        assert rows2[0]["result_bytes"] > 1000
        assert rows2[0]["lines_shown"] == 41
        assert rows2[0]["optimizer_id"] == "native_read_slice"
        assert rows2[1]["is_error"] == 1
        assert rows2[1]["error_class"] == "file_not_found"
    finally:
        conn.close()
