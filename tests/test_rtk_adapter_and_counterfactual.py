from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest


def _seed_rtk_dbs(rtk_dir: Path) -> None:
    rtk_dir.mkdir(parents=True, exist_ok=True)
    hist = sqlite3.connect(str(rtk_dir / "history.db"))
    with hist:
        hist.executescript(
            """
            CREATE TABLE commands (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                original_cmd TEXT NOT NULL,
                rtk_cmd TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                saved_tokens INTEGER NOT NULL,
                savings_pct REAL NOT NULL,
                exec_time_ms INTEGER NOT NULL,
                project_path TEXT NOT NULL
            );
            CREATE TABLE parse_failures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                raw_command TEXT NOT NULL,
                error_message TEXT NOT NULL,
                fallback_succeeded INTEGER NOT NULL DEFAULT 1
            );
            """
        )
        hist.executemany(
            """
            INSERT INTO commands(
                timestamp, original_cmd, rtk_cmd, input_tokens, output_tokens,
                saved_tokens, savings_pct, exec_time_ms, project_path
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                # Positive savings on git status with Windows UNC path & fractional UTC timestamp
                (
                    "2026-12-08T18:42:31.475386100+00:00",
                    "git status",
                    "rtk git status",
                    1200,
                    200,
                    1000,
                    83.3,
                    45,
                    r"\\?\C:\Users\dev\Repo",
                ),
                # Negative savings on git add (honest accounting!)
                (
                    "2026-12-08T18:43:10.100000000+00:00",
                    "git add foo.py",
                    "rtk git add foo.py",
                    50,
                    170,
                    -120,
                    -240.0,
                    30,
                    r"\\?\C:\Users\dev\Repo",
                ),
                # Long-running pytest (exec_time_ms = 185000 -> started at 18:45:00, finished at 18:48:05)
                (
                    "2026-12-08T18:48:05.000000000+00:00",
                    "pytest -q",
                    "rtk pytest -q",
                    8000,
                    500,
                    7500,
                    93.75,
                    185000,
                    r"\\?\C:\Users\dev\Repo",
                ),
            ],
        )
        hist.execute(
            """
            INSERT INTO parse_failures(timestamp, raw_command, error_message, fallback_succeeded)
            VALUES ('2026-12-08T18:44:00.000000000+00:00', 'git log --graph', 'unsupported flag', 1)
            """
        )
    hist.close()

    rec = sqlite3.connect(str(rtk_dir / "recall.db"))
    with rec:
        rec.executescript(
            """
            CREATE TABLE recall (
                hash TEXT PRIMARY KEY,
                command TEXT NOT NULL,
                cwd TEXT NOT NULL,
                exit_code INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                total_lines INTEGER NOT NULL,
                shown_upto INTEGER NOT NULL,
                byte_size INTEGER NOT NULL,
                truncated INTEGER NOT NULL,
                codec TEXT NOT NULL,
                blob BLOB,
                recalled INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE recall_stats (
                slug TEXT PRIMARY KEY,
                mode TEXT NOT NULL,
                elisions INTEGER NOT NULL,
                recalls INTEGER NOT NULL
            );
            """
        )
        rec.executemany(
            """
            INSERT INTO recall(
                hash, command, cwd, exit_code, created_at, total_lines,
                shown_upto, byte_size, truncated, codec, blob, recalled
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                ("h1", "pytest -q", r"\\?\C:\Users\dev\Repo", 1, 1796755000, 200, 40, 4096, 1, "zstd", b"", 1),
                ("h2", "ruff check", r"\\?\C:\Users\dev\Repo", 1, 1796750000, 100, 20, 2048, 1, "zstd", b"", 0),
                ("h3", "pytest -q", r"\\?\C:\Users\dev\Repo", 1, 1796756000, 150, 30, 3072, 1, "zstd", b"", 2),
            ],
        )
        rec.executemany(
            "INSERT INTO recall_stats(slug, mode, elisions, recalls) VALUES (?, ?, ?, ?)",
            [
                ("lint", "compact", 100, 11),
                ("pytest", "compact", 200, 4),
            ],
        )
    rec.close()


# ---------------------------------------------------------------------------
# Task B1: Read-Only RTK SQLite Adapter (core/rtk_adapter.py)
# ---------------------------------------------------------------------------


def test_rtk_adapter_missing_dir_degrades_cleanly(tmp_path: Path) -> None:
    from core import rtk_adapter

    missing = tmp_path / "does_not_exist"
    summary = rtk_adapter.get_rtk_summary("7d", rtk_dir=missing)
    assert summary["available"] is False
    assert summary["net_saved_tokens"] == 0

    health = rtk_adapter.get_rtk_health(rtk_dir=missing)
    assert health["available"] is False
    assert health["health_status"] == "not_installed"

    assert rtk_adapter.count_recent_recalls(0, rtk_dir=missing) == 0
    assert rtk_adapter.correlate_command("2026-12-08T18:42:31Z", "C:/Users/dev/Repo", "git", rtk_dir=missing) is None


def test_rtk_adapter_unc_normalization_and_ascii_utc_bounds(tmp_path: Path) -> None:
    from core import rtk_adapter

    assert rtk_adapter.normalize_rtk_path(r"\\?\C:\Users\dev\Repo") == rtk_adapter.normalize_rtk_path("C:/Users/dev/Repo")

    _seed_rtk_dbs(tmp_path)
    # Exact boundary: 2026-12-08T18:42:31Z MUST include 2026-12-08T18:42:31.475386100+00:00
    summary = rtk_adapter.get_rtk_summary(
        "all",
        since_iso="2026-12-08T18:42:31Z",
        rtk_dir=tmp_path,
    )
    assert summary["available"] is True
    assert summary["commands_count"] == 3
    # Honest net accounting: 1000 + (-120) + 7500 = 8380
    assert summary["net_saved_tokens"] == 8380
    assert summary["negative_commands_count"] == 1
    assert any(item["family"] == "git add" and item["net_saved_tokens"] == -120 for item in summary["top_negative_families"])
    assert summary["parse_failures_count"] == 1

    # Recall stats computed dynamically (no recall_pct column in schema)
    lint_stat = next(s for s in summary["recall_stats"] if s["slug"] == "lint")
    assert lint_stat["recall_pct"] == 11.0

    # Time-windowed recent recalls
    assert rtk_adapter.count_recent_recalls(1796754000, rtk_dir=tmp_path) == 2
    assert rtk_adapter.count_recent_recalls(1796755500, rtk_dir=tmp_path) == 1


def test_rtk_adapter_correlates_long_running_command(tmp_path: Path) -> None:
    from core import rtk_adapter

    _seed_rtk_dbs(tmp_path)
    # Planner started pytest at 18:45:00Z; RTK recorded completion at 18:48:05Z with exec_time_ms=185000
    match = rtk_adapter.correlate_command(
        "2026-12-08T18:45:00Z",
        "C:/Users/dev/Repo",
        "pytest",
        rtk_dir=tmp_path,
    )
    assert match is not None
    assert match["saved_tokens"] == 7500
    assert match["exec_time_ms"] == 185000


# ---------------------------------------------------------------------------
# Task B2: 3-Pillar Savings, Raw Leakage & Comparative CPRT ROI
# ---------------------------------------------------------------------------


def test_three_pillar_savings_zero_double_count_and_raw_leakage(tmp_path: Path) -> None:
    from core import counterfactual, db, pricing

    db_path = tmp_path / "cf.db"
    db.init_db(db_path)
    rtk_dir = tmp_path / "rtk"
    _seed_rtk_dbs(rtk_dir)

    matrix = pricing.load_matrix()
    conn = db.connect(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO sessions(conversation_id, account_id, project_name, last_active_at)
                VALUES ('c1', 'acc-1', 'agy-pulse', '2026-12-08T18:50:00Z')
                """
            )
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, started_at, ended_at,
                    model_id, input_tokens, cache_read_tokens, output_tokens,
                    usd_equivalent, savings_usd_vs_baseline, cache_miss_events, inference_calls
                ) VALUES (
                    'c1', 1, 'acc-1', '2026-12-08T18:40:00Z', '2026-12-08T18:50:00Z',
                    'gemini-4-neon-low', 20000, 100000, 3000,
                    0.12, 0.25, 1, 5
                )
                """
            )
            # Seed tool_events: 1 RTK correlated row + 1 native_read_slice + 1 serena estimated + 1 raw leakage
            conn.executemany(
                """
                INSERT INTO tool_events(
                    conversation_id, task_seq, step_index, call_index, ts,
                    account_id, project_name, model_id,
                    raw_tool_name, canonical_tool, mcp_server, optimizer_id, execution_mode,
                    saved_tokens, savings_confidence, avoidable_raw_tokens, missed_optimizer_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    ("c1", 1, 2, 0, "2026-12-08T18:42:31Z", "acc-1", "agy-pulse", "gemini-4-neon-low",
                     "run_command", "run_command", "", "rtk", "hook_rewritten", 1000, "exact", 0, ""),
                    ("c1", 1, 3, 0, "2026-12-08T18:43:00Z", "acc-1", "agy-pulse", "gemini-4-neon-low",
                     "read_file", "read_file", "", "native_read_slice", "optimized", 2000, "exact", 0, ""),
                    ("c1", 1, 4, 0, "2026-12-08T18:44:00Z", "acc-1", "agy-pulse", "gemini-4-neon-low",
                     "call_mcp_tool", "serena:find_symbol", "serena", "serena", "optimized", 4000, "estimated", 0, ""),
                    ("c1", 1, 5, 0, "2026-12-08T18:45:00Z", "acc-1", "agy-pulse", "gemini-4-neon-low",
                     "read_file", "read_file", "", "", "raw", 0, "none", 3500, "serena"),
                ],
            )

        # Global view: RTK MUST come solely from rtk/history.db (8380 net), NOT 8380 + 1000!
        res_global = counterfactual.compute_three_pillar_savings(
            conn, matrix, window="all", rtk_dir=rtk_dir
        )
        assert res_global["routing_savings_usd"] == pytest.approx(0.25, abs=1e-4)
        assert res_global["cache_savings_usd"] > 0.0
        assert res_global["optimizers"]["exact"]["direct_tokens_saved"] == 8380 + 2000
        assert res_global["optimizers"]["estimated"]["direct_tokens_saved"] == 4000
        assert res_global["optimizers"]["exact"]["direct_usd_equiv"] > 0.0
        assert res_global["optimizers"]["exact"]["context_carry_usd_est"] >= res_global["optimizers"]["exact"]["direct_usd_equiv"]
        assert "attribution_note" in res_global

        # Single-conversation view: uses ONLY tool_events (RTK=1000 + native_read_slice=2000 = 3000)
        res_conv = counterfactual.compute_three_pillar_savings(
            conn, matrix, window="all", conversation_id="c1", rtk_dir=rtk_dir
        )
        assert res_conv["optimizers"]["exact"]["direct_tokens_saved"] == 1000 + 2000

        # Raw leakage
        leak = counterfactual.compute_raw_leakage(conn, window="all")
        assert leak["total_avoidable_raw_tokens"] == 3500
        assert leak["by_missed_optimizer"][0]["optimizer_id"] == "serena"
        assert leak["by_missed_optimizer"][0]["avoidable_raw_tokens"] == 3500
    finally:
        conn.close()


def test_compute_optimizer_cprt_roi_min_samples_gate(tmp_path: Path) -> None:
    from core import counterfactual, db

    db_path = tmp_path / "roi.db"
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        with conn:
            conn.execute(
                "INSERT INTO sessions(conversation_id, account_id, last_active_at) VALUES ('c-roi', 'acc-1', '2026-12-08T18:00:00Z')"
            )
            # 5 optimized tasks (low cost 0.10) + 5 raw tasks (higher cost 0.25) in backend_logic
            # plus 2 optimized + 2 raw in ui_frontend (insufficient sample)
            for i in range(1, 6):
                conn.execute(
                    """
                    INSERT INTO tasks(
                        conversation_id, task_seq, account_id, started_at, ended_at,
                        task_category, input_tokens, cache_read_tokens, usd_equivalent
                    ) VALUES ('c-roi', ?, 'acc-1', '2026-12-08T18:00:00Z', '2026-12-08T18:01:00Z',
                              'backend_logic', 10000, 40000, 0.10)
                    """,
                    (i,),
                )
                conn.execute(
                    """
                    INSERT INTO tool_events(
                        conversation_id, task_seq, step_index, call_index, ts,
                        raw_tool_name, canonical_tool, optimizer_id, execution_mode
                    ) VALUES ('c-roi', ?, ?, 0, '2026-12-08T18:00:30Z',
                              'call_mcp_tool', 'serena:find_symbol', 'serena', 'optimized')
                    """,
                    (i, i),
                )
            for i in range(6, 11):
                conn.execute(
                    """
                    INSERT INTO tasks(
                        conversation_id, task_seq, account_id, started_at, ended_at,
                        task_category, input_tokens, cache_read_tokens, usd_equivalent
                    ) VALUES ('c-roi', ?, 'acc-1', '2026-12-08T18:00:00Z', '2026-12-08T18:01:00Z',
                              'backend_logic', 20000, 20000, 0.25)
                    """,
                    (i,),
                )
                conn.execute(
                    """
                    INSERT INTO tool_events(
                        conversation_id, task_seq, step_index, call_index, ts,
                        raw_tool_name, canonical_tool, optimizer_id, execution_mode
                    ) VALUES ('c-roi', ?, ?, 0, '2026-12-08T18:00:30Z',
                              'read_file', 'read_file', '', 'raw')
                    """,
                    (i, i),
                )
            for i in range(11, 13):
                conn.execute(
                    """
                    INSERT INTO tasks(
                        conversation_id, task_seq, account_id, started_at, ended_at,
                        task_category, input_tokens, cache_read_tokens, usd_equivalent
                    ) VALUES ('c-roi', ?, 'acc-1', '2026-12-08T18:00:00Z', '2026-12-08T18:01:00Z',
                              'ui_frontend', 10000, 10000, 0.15)
                    """,
                    (i,),
                )

        roi = counterfactual.compute_optimizer_cprt_roi(conn, window="all", min_samples=5)
        by_cat = {r["task_category"]: r for r in roi["categories"]}
        assert by_cat["backend_logic"]["sufficient_sample"] is True
        assert by_cat["backend_logic"]["median_cprt_optimized"] == pytest.approx(0.10, abs=1e-4)
        assert by_cat["backend_logic"]["median_cprt_raw"] == pytest.approx(0.25, abs=1e-4)
        assert by_cat["backend_logic"]["cprt_delta_usd"] == pytest.approx(-0.15, abs=1e-4)
        assert by_cat["ui_frontend"]["sufficient_sample"] is False
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Task B3: Enrich tool_events Ingestion (file_delta, budget_delta, leakage, RTK)
# ---------------------------------------------------------------------------


def test_ingest_delta_enriches_file_delta_budget_delta_leakage_and_rtk(tmp_path: Path) -> None:
    import json
    from core import db, pricing, transcript

    db_path = tmp_path / "enrich.db"
    db.init_db(db_path)
    rtk_dir = tmp_path / "rtk"
    _seed_rtk_dbs(rtk_dir)

    # Create a real 600-line .py file for serena file_delta estimation
    big_py = tmp_path / "big_module.py"
    big_py.write_text("\n".join(f"x_{i} = {i} * 1234567890" for i in range(600)) + "\n", encoding="utf-8")

    tfile = tmp_path / "transcript.jsonl"
    events = [
        {"type": "USER_INPUT", "step_index": 1, "created_at": "2026-12-08T18:42:30Z", "content": "Inspect and test"},
        {
            "type": "PLANNER_RESPONSE",
            "step_index": 2,
            "created_at": "2026-12-08T18:42:31Z",
            "model": "gemini-4-neon-low",
            "input_tokens": 1000,
            "cache_read_tokens": 0,
            "output_tokens": 100,
            "tool_calls": [
                {
                    "name": "call_mcp_tool",
                    "args": {
                        "ServerName": '"serena"',
                        "ToolName": '"find_symbol"',
                        "Arguments": json.dumps({"relative_path": str(big_py)}),
                    },
                },
                {
                    "name": "call_mcp_tool",
                    "args": {
                        "ServerName": '"local-docs"',
                        "ToolName": '"search_docs"',
                        "Arguments": '{"query":"architecture","tokens":1500}',
                    },
                },
                {"name": "read_file", "args": {"Path": '"C:\\\\repo\\\\large_code.py"'}},
                {"name": "read_file", "args": {"Path": '"C:\\\\repo\\\\notes.md"'}},
                {"name": "run_command", "args": {"CommandLine": '"git status"'}},
            ],
        },
        {
            "type": "GENERIC",
            "step_index": 3,
            "created_at": "2026-12-08T18:42:31Z",
            "content": "def foo(): pass\n",
        },
        {
            "type": "GENERIC",
            "step_index": 4,
            "created_at": "2026-12-08T18:42:31Z",
            "content": "Matched section: architecture overview (200 chars)...",
        },
        {
            "type": "GENERIC",
            "step_index": 5,
            "created_at": "2026-12-08T18:42:31Z",
            "content": "Showing lines 1-420 of 420\n" + ("a" * 8000),
        },
        {
            "type": "GENERIC",
            "step_index": 6,
            "created_at": "2026-12-08T18:42:31Z",
            "content": "Showing lines 1-420 of 420\n" + ("b" * 8000),
        },
        {
            "type": "GENERIC",
            "step_index": 7,
            "created_at": "2026-12-08T18:42:32Z",
            "content": "A pre-tool hook changed the arguments of this tool call before it ran. Changed: CommandLine.\nCommand exited with code 0.\nOn branch main",
        },
    ]
    tfile.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

    conn = db.connect(db_path)
    matrix = pricing.load_matrix()
    try:
        transcript.ingest_delta(
            conn=conn,
            conversation_id="conv-enrich",
            transcript_path=tfile,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="Repo",
            finalize_task=True,
            healthy_optimizers={"serena", "rtk"},
            rtk_dir=rtk_dir,
        )
        rows = conn.execute(
            "SELECT * FROM tool_events WHERE conversation_id='conv-enrich' ORDER BY call_index"
        ).fetchall()
        assert len(rows) == 5

        # 0: serena:find_symbol -> file_delta estimated
        assert rows[0]["optimizer_id"] == "serena"
        assert rows[0]["savings_confidence"] == "estimated"
        assert rows[0]["saved_tokens"] > 0

        # 1: local-docs:search_docs -> budget_delta estimated
        assert rows[1]["optimizer_id"] == "local-docs"
        assert rows[1]["savings_confidence"] == "estimated"
        assert rows[1]["saved_tokens"] > 0

        # 2: full read_file >= 300 lines on .py with serena healthy -> raw leakage tagged
        assert rows[2]["execution_mode"] == "raw"
        assert rows[2]["missed_optimizer_id"] == "serena"
        assert rows[2]["avoidable_raw_tokens"] > 0

        # 3: full read_file >= 300 lines on .md (not in docs/) -> NOT tagged serena
        assert rows[3]["missed_optimizer_id"] == ""
        assert rows[3]["avoidable_raw_tokens"] == 0

        # 4: run_command hook_rewritten correlated with rtk/history.db
        assert rows[4]["optimizer_id"] == "rtk"
        assert rows[4]["rtk_command_id"] is not None
        assert rows[4]["saved_tokens"] == 1000
        assert rows[4]["savings_confidence"] == "exact"
    finally:
        conn.close()
