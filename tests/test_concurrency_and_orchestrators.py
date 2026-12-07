from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import bandit, db, intent, quota


class TestPhaseAConcurrencyAndStepQuota(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "telemetry.db"
        db.init_db(self.db_path)
        self.conn = db.connect(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_step_level_attribution_eliminates_boundary_straddling_and_splits_cross_pool(self) -> None:
        # Task spans across a manual calibration snapshot at 10:05Z:
        # - step 1 (10:02Z, gemini, $1.00) BEFORE snapshot
        # - step 2 (10:07Z, gemini, $0.50) AFTER snapshot
        # - step 3 (10:08Z, claude_gpt, $2.00) AFTER snapshot (cross-pool orchestrator)
        self.conn.execute(
            "INSERT INTO sessions(conversation_id, is_subagent, account_id, last_active_at) VALUES (?, 0, 'acc-1', ?)",
            ("conv-orch", "2026-12-06T10:10:00Z"),
        )
        self.conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, started_at, ended_at,
                model_id, tier, usd_equivalent
            ) VALUES (?, 1, 'acc-1', '2026-12-06T10:00:00Z', '2026-12-06T10:10:00Z',
                      'claude-opus-5.5', 'T1', 3.50)
            """,
            ("conv-orch",),
        )
        self.conn.executemany(
            """
            INSERT INTO steps_rollup(
                conversation_id, task_seq, step_index, ts, model_id,
                input_tokens, cache_read_tokens, output_tokens, context_tokens,
                step_usd, pool, account_id
            ) VALUES (?, 1, ?, ?, ?, 1000, 0, 500, 1000, ?, ?, 'acc-1')
            """,
            [
                ("conv-orch", 1, "2026-12-06T10:02:00Z", "gemini-4-neon-high", 1.00, "gemini"),
                ("conv-orch", 2, "2026-12-06T10:07:00Z", "gemini-4-hydrogen-low", 0.50, "gemini"),
                ("conv-orch", 3, "2026-12-06T10:08:00Z", "claude-opus-5.5", 2.00, "claude_gpt"),
            ],
        )
        self.conn.commit()

        # Interval after 10:05Z should see ONLY $0.50 on gemini (NOT the $1.00 before 10:05Z)
        gem_after = quota._estimate_window_consumption(
            self.conn, "acc-1", "gemini", "5h", "2026-12-06T10:05:00Z", until_ts="2026-12-06T10:15:00Z"
        )
        self.assertAlmostEqual(float(gem_after["usd"]), 0.50, places=3)

        # Cross-pool step on claude_gpt should be attributed to claude_gpt even though gemini also ran
        cla_after = quota._estimate_window_consumption(
            self.conn, "acc-1", "claude_gpt", "5h", "2026-12-06T10:05:00Z", until_ts="2026-12-06T10:15:00Z"
        )
        self.assertAlmostEqual(float(cla_after["usd"]), 2.00, places=3)

    def test_concurrent_bwk_pacer_and_pool_concurrency_marginal_priority(self) -> None:
        now = datetime(2026, 12, 6, 12, 0, 0, tzinfo=timezone.utc)
        reset_iso = (now + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        snap_iso = (now - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")

        # Seed 5h snapshot: 40% remaining, 3h until reset
        quota.record_snapshot(
            self.conn, "acc-1", "gemini", "5h", 0.40, "manual", reset_time=reset_iso, ts=snap_iso
        )
        # Seed 2 concurrent primary chats in last 15 min:
        # chat-hi (plan_design, T1) and chat-lo (test_verify, T2) burning fast
        for cid, title, cat, tier, mid, usd in [
            ("chat-hi", "Arquitetura", "plan_design", "T1", "gemini-4-neon-high", 2.0),
            ("chat-lo", "Rodar Testes", "test_verify", "T2", "gemini-4-neon-medium", 2.0),
        ]:
            ts_str = (now - timedelta(minutes=4)).strftime("%Y-%m-%dT%H:%M:%SZ")
            self.conn.execute(
                "INSERT INTO sessions(conversation_id, is_subagent, account_id, chat_title, last_active_at) VALUES (?, 0, 'acc-1', ?, ?)",
                (cid, title, ts_str),
            )
            self.conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, started_at, ended_at,
                    model_id, tier, task_category, usd_equivalent
                ) VALUES (?, 1, 'acc-1', ?, NULL, ?, ?, ?, ?)
                """,
                (cid, ts_str, mid, tier, cat, usd),
            )
            self.conn.execute(
                """
                INSERT INTO steps_rollup(
                    conversation_id, task_seq, step_index, ts, model_id,
                    input_tokens, cache_read_tokens, output_tokens, context_tokens,
                    step_usd, pool, account_id
                ) VALUES (?, 1, 1, ?, ?, 2000, 0, 500, 2000, ?, 'gemini', 'acc-1')
                """,
                (cid, ts_str, mid, usd),
            )
        self.conn.commit()

        conc = quota.compute_pool_concurrency(
            self.conn, "acc-1", window_minutes=15, now_iso=now.strftime("%Y-%m-%dT%H:%M:%SZ")
        )
        gem = conc["pools"]["gemini"]  # type: ignore[index]
        self.assertEqual(gem["active_primary_count"], 2)
        self.assertGreater(float(gem["velocity_pct_per_hour"]), 0.0)
        self.assertGreater(float(gem["inflight_reserved_pct"]), 0.0)
        self.assertIsNotNone(gem["tte_min"])
        self.assertIsNotNone(gem["rho_conc"])
        self.assertIn(gem["status"], ("pressure", "critical"))
        # Marginal priority: plan_design ranked first and kept; test_verify advised to downgrade
        chats = gem["active_chats"]
        self.assertEqual(chats[0]["conversation_id"], "chat-hi")
        self.assertIn("Manter", str(chats[0]["recommended_action"]))
        self.assertEqual(chats[1]["conversation_id"], "chat-lo")
        self.assertIn("Rebaixar", str(chats[1]["recommended_action"]))
        # Cross-pool spillover hint should suggest Claude/GPT while Gemini is pressured
        self.assertTrue(conc["spillover_hint"])

        # Concurrent BwK pacer should amplify pressure above single-stream pacer
        p_single = bandit.compute_bwk_pacer(40.0, reset_time=reset_iso, now_dt=now, concurrency_n=1)
        p_multi = bandit.compute_concurrent_bwk_pacer(
            40.0,
            reset_time=reset_iso,
            now_dt=now,
            concurrency_n=3,
            velocity_pct_per_hour=30.0,
            inflight_reserved_pct=4.0,
        )
        self.assertGreater(float(p_multi["pressure"]), float(p_single["pressure"]))
        self.assertEqual(p_multi["pacer_mode"], "concurrent_pressure")
        self.assertGreater(float(p_multi["rho_conc"] or 0.0), 1.0)

    def test_live_advisory_partitioned_per_conversation(self) -> None:
        adv_path = self.tmp_dir / "live_advisory.json"
        intent.save_live_advisory(
            {"conversation_id": "chat-a", "ts": "2026-12-06T10:00:00Z", "message": "Msg A"},
            advisory_path=adv_path,
        )
        intent.save_live_advisory(
            {"conversation_id": "chat-b", "ts": "2026-12-06T10:01:00Z", "message": "Msg B"},
            advisory_path=adv_path,
        )
        a = intent.load_live_advisory(advisory_path=adv_path, conversation_id="chat-a")
        b = intent.load_live_advisory(advisory_path=adv_path, conversation_id="chat-b")
        latest = intent.load_live_advisory(advisory_path=adv_path)
        self.assertIsNotNone(a)
        self.assertIsNotNone(b)
        self.assertEqual(a["message"], "Msg A")  # type: ignore[index]
        self.assertEqual(b["message"], "Msg B")  # type: ignore[index]
        self.assertEqual(latest["conversation_id"], "chat-b")  # type: ignore[index]


class TestPhaseBOrchestratorsAndCostDecomposition(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "telemetry.db"
        db.init_db(self.db_path)
        self.conn = db.connect(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_orchestrator_v2_detection_cost_decomposition_and_dual_kv_cache(self) -> None:
        import json
        from core import orchestration, pricing, transcript

        matrix = pricing.load_matrix()
        tr_path = self.tmp_dir / "orch_v2.jsonl"
        events = [
            {"step_index": 1, "type": "USER_INPUT", "created_at": "2026-12-06T10:00:00Z", "content": "Implementar feature multi-passo"},
            {
                "step_index": 2,
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-06T10:00:10Z",
                "model": "gemini-4-neon-high",
                "input_tokens": 20000,
                "cache_read_tokens": 0,
                "output_tokens": 1200,
                "tool_calls": [{"name": "exit_plan_mode", "args": {}}],
            },
            {
                "step_index": 3,
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-06T10:00:30Z",
                "model": "gemini-4-hydrogen-low",
                "input_tokens": 22000,
                "cache_read_tokens": 0,
                "output_tokens": 1500,
                "tool_calls": [{"name": "edit_file", "args": {"Path": "a.py"}}],
            },
            {
                "step_index": 4,
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-06T10:00:50Z",
                "model": "gemini-4-hydrogen-low",
                "input_tokens": 2000,
                "cache_read_tokens": 22000,
                "output_tokens": 1500,
                "tool_calls": [{"name": "edit_file", "args": {"Path": "b.py"}}],
            },
            {
                "step_index": 5,
                "type": "PLANNER_RESPONSE",
                "created_at": "2026-12-06T10:01:10Z",
                "model": "gemini-4-neon-high",
                "input_tokens": 1000,
                "cache_read_tokens": 21000,
                "output_tokens": 800,
                "tool_calls": [],
            },
        ]
        tr_path.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

        transcript.ingest_delta(
            conn=self.conn,
            conversation_id="conv-orch-v2",
            transcript_path=tr_path,
            matrix=matrix,
            baseline_model_id="gemini-4-neon-high",
            account_id="acc-1",
            project_name="test-proj",
            finalize_task=True,
        )

        row = self.conn.execute(
            "SELECT execution_mode, orchestrator_profile, cache_miss_events, extra_json FROM tasks WHERE conversation_id = 'conv-orch-v2'"
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row["execution_mode"], "orchestrator")
        self.assertEqual(row["orchestrator_profile"], "orch:gemini-4-neon-high+gemini-4-hydrogen-low")
        # Only 1 cold cache miss (1st entry to Executor), NOT 2 (returning to warm Planner with cache_read=21k is warm!)
        self.assertEqual(int(row["cache_miss_events"]), 1)

        extra = json.loads(row["extra_json"])
        orch = extra["orchestration"]
        self.assertEqual(orch["planner_model_id"], "gemini-4-neon-high")
        self.assertEqual(orch["executor_model_id"], "gemini-4-hydrogen-low")
        self.assertEqual(orch["handoff_count"], 2)
        self.assertGreater(float(orch["dual_cache_tax_usd"]), 0.0)
        self.assertGreater(float(orch["usd_if_planner_only"]), 0.0)
        self.assertGreater(float(orch["orchestrator_net_savings_usd"]), 0.0)

    def test_swarm_worker_detection_and_coordination_overhead(self) -> None:
        from core import orchestration, pricing

        matrix = pricing.load_matrix()
        steps = [
            {
                "model_id": "gemini-4-hydrogen-low",
                "input_tokens": 10000,
                "cache_read_tokens": 0,
                "output_tokens": 500,
                "step_usd": 0.02,
                "tool_names": ["read_board", "swarm_wait"],
            },
            {
                "model_id": "gemini-4-hydrogen-low",
                "input_tokens": 2000,
                "cache_read_tokens": 10000,
                "output_tokens": 800,
                "step_usd": 0.04,
                "tool_names": ["edit_file"],
            },
        ]
        res = orchestration.classify_execution_from_steps(
            steps,
            {"read_board": 1, "swarm_wait": 1, "edit_file": 1},
            matrix=matrix,
            system_hints="[swarm] new board message sender=12345678-1234-1234-1234-123456789abc",
        )
        self.assertEqual(res["execution_mode"], "swarm")
        self.assertEqual(res["orchestrator_profile"], "swarm:worker")
        self.assertEqual(res["swarm_parent_conversation_id"], "12345678-1234-1234-1234-123456789abc")
        self.assertAlmostEqual(float(res["coordination_overhead_usd"]), 0.02, places=4)


class TestPhaseCCompositeArmsAndPareto(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.db_path = self.tmp_dir / "telemetry.db"
        db.init_db(self.db_path)
        self.conn = db.connect(self.db_path)

    def tearDown(self) -> None:
        self.conn.close()
        self._tmp.cleanup()

    def test_composite_arms_and_pareto_frontier_in_hierts(self) -> None:
        from core import pricing

        matrix = pricing.load_matrix()
        self.conn.execute(
            "INSERT INTO sessions(conversation_id, is_subagent, account_id, last_active_at) VALUES ('c1', 0, 'acc-1', '2026-12-06T12:00:00Z')"
        )
        # Seed 12 tasks: 6 single neon-high (expensive), 6 orchestrator neon-high+hydrogen-low (cheaper, high success)
        for i in range(1, 13):
            is_orch = i > 6
            self.conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, root_task_seq, account_id,
                    started_at, ended_at, model_id, tier, task_archetype, task_category,
                    usd_equivalent, execution_mode, orchestrator_profile
                ) VALUES ('c1', ?, ?, 'acc-1', '2026-12-06T11:00:00Z', '2026-12-06T11:05:00Z',
                          ?, ?, 'code_edit', 'backend_logic', ?, ?, ?)
                """,
                (
                    i,
                    i,
                    "gemini-4-neon-high",
                    "T1",
                    0.90 if not is_orch else 0.45,
                    "orchestrator" if is_orch else "single",
                    "orch:gemini-4-neon-high+gemini-4-hydrogen-low" if is_orch else "",
                ),
            )
        self.conn.commit()

        bandit.update_bandit_state(self.conn, matrix)
        rec = bandit.recommend_hierarchical(
            self.conn,
            matrix=matrix,
            scope_level="task_category",
            scope_key="backend_logic",
            context_tokens=40_000,
            lambda_profile="balanced",
            min_tasks=5,
            pool_preference="balanced",
        )
        pts = rec.get("pareto_points") or []
        self.assertGreaterEqual(len(pts), 2)
        kinds = {p["arm_kind"] for p in pts}
        self.assertIn("single", kinds)
        self.assertIn("orchestrator", kinds)
        # Verify cross-pool warm-start arm was injected for comparison
        ids = {p["model_id"] for p in pts}
        self.assertIn("orch:claude-opus-5.5-high+gemini-4-hydrogen-low", ids)
        self.assertTrue(any(p["is_pareto_optimal"] for p in pts))

        guide = bandit.build_hierarchical_guide(self.conn, matrix=matrix)
        orch_sum = guide.get("orchestrator_summary") or {}
        self.assertEqual((orch_sum.get("counts") or {}).get("orchestrator"), 6)

    def test_notifications_include_chat_metadata_for_multiple_chats(self) -> None:
        from core import notifications

        settings_path = self.db_path.parent / "settings.json"
        global_state = {
            "active_account_id": "acc-1",
            "live_advisories_by_chat": {
                "conv-alpha-11112222": {
                    "conversation_id": "conv-alpha-11112222",
                    "should_notify": True,
                    "severity": "overkill",
                    "recommended_model_id": "gemini-4-neon-low",
                    "message": "Contexto em 270k.",
                    "updated_at": "2026-12-06T14:30:00Z",
                },
                "conv-beta-99998888": {
                    "conversation_id": "conv-beta-99998888",
                    "should_notify": True,
                    "severity": "info",
                    "recommended_model_id": "gemini-4-hydrogen-low",
                    "message": "Troque para T3.",
                    "updated_at": "2026-12-06T14:35:00Z",
                },
            },
            "chat_meta_by_id": {
                "conv-alpha-11112222": {
                    "conversation_id": "conv-alpha-11112222",
                    "chat_short_id": "conv-alp",
                    "chat_title": "Integrated Plugin Development",
                    "project_name": "agy-pulse",
                    "chat_label": "Integrated Plugin Development",
                },
                "conv-beta-99998888": {
                    "conversation_id": "conv-beta-99998888",
                    "chat_short_id": "conv-bet",
                    "chat_title": "Fix RLS Policies",
                    "project_name": "veno",
                    "chat_label": "Fix RLS Policies",
                },
            },
        }
        now_dt = datetime(2026, 12, 6, 14, 40, tzinfo=timezone.utc)
        res = notifications.build_notifications(
            global_state,
            settings={"notifications": {"enabled": True}},
            settings_path=settings_path,
            now=now_dt,
        )
        items = [it for it in res["items"] if it["category"] == "modelMismatch"]
        self.assertEqual(len(items), 2)
        by_cid = {it["chat"]["conversation_id"]: it for it in items}
        self.assertEqual(by_cid["conv-alpha-11112222"]["chat"]["label"], "Integrated Plugin Development")
        self.assertEqual(by_cid["conv-alpha-11112222"]["chat"]["project_name"], "agy-pulse")
        self.assertEqual(by_cid["conv-beta-99998888"]["chat"]["label"], "Fix RLS Policies")
        hist = res["history"]
        self.assertTrue(any((h.get("chat") or {}).get("conversation_id") == "conv-alpha-11112222" for h in hist))

    def test_workspace_isolation_prevents_combining_distinct_projects(self) -> None:
        now_str = "2026-12-06T15:00:00Z"
        for cid, proj, title, model, cat in [
            ("c-plugin-1", "agy-pulse", "Plugin Dev", "gemini-4-neon-medium", "backend_logic"),
            ("c-agendas-2", "AramAgendas", "Agendas Sync", "gemini-4-neon-medium", "ui_frontend"),
            ("c-termos-3", "AramTermos", "Revisão Termos", "gemini-4-neon-high", "review"),
        ]:
            self.conn.execute(
                "INSERT INTO sessions(conversation_id, project_name, repo_name, chat_title, is_subagent, last_active_at) VALUES (?,?,?,?,0,?)",
                (cid, proj, proj, title, "2026-12-06T14:58:00Z"),
            )
            self.conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, model_id, tier,
                    task_archetype, task_category, started_at, ended_at, usd_equivalent
                ) VALUES (?,1,'acc-1',?,'T2','code_edit',?,?,?,0.30)
                """,
                (cid, model, cat, "2026-12-06T14:52:00Z", "2026-12-06T14:58:00Z"),
            )
        self.conn.execute(
            "INSERT INTO quota_snapshots(account_id, pool, window_type, remaining_fraction, ts, source) VALUES ('acc-1','gemini','5h',0.20,'2026-12-06T14:40:00Z','manual')"
        )
        self.conn.execute(
            "INSERT INTO quota_snapshots(account_id, pool, window_type, remaining_fraction, ts, source) VALUES ('acc-1','claude_gpt','5h',0.90,'2026-12-06T14:40:00Z','manual')"
        )
        self.conn.commit()

        conc = quota.compute_pool_concurrency(self.conn, "acc-1", now_iso=now_str)
        iso = conc["workspace_isolation"]
        self.assertEqual(iso["distinct_project_count"], 3)
        self.assertFalse(iso["can_combine_in_orchestrator"])
        self.assertIn("não combinar em um mesmo Orquestrador", iso["isolation_note"])
        self.assertIn("mantendo cada projeto em seu próprio chat", conc["spillover_hint"])

    def test_pool_concurrency_applies_rollover_on_expired_snapshot(self) -> None:
        from datetime import datetime, timedelta, timezone

        now_dt = datetime.now(timezone.utc)
        old_snap_ts = (now_dt - timedelta(hours=8)).strftime("%Y-%m-%dT%H:%M:%SZ")
        expired_reset_ts = (now_dt - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
        now_str = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        self.conn.execute(
            "INSERT INTO quota_snapshots(account_id, pool, window_type, remaining_fraction, reset_time, ts, source) "
            "VALUES ('acc-1', 'gemini', '5h', 0.05, ?, ?, 'manual')",
            (expired_reset_ts, old_snap_ts),
        )
        self.conn.commit()

        conc = quota.compute_pool_concurrency(self.conn, "acc-1", now_iso=now_str)
        gem = conc["pools"]["gemini"]
        self.assertNotEqual(gem["status"], "critical")
        self.assertGreaterEqual(float(gem["rem_5h_pct"] or 0.0), 99.0)


if __name__ == "__main__":
    unittest.main()
