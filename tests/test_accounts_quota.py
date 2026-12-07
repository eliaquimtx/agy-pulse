import tempfile
import unittest
from pathlib import Path

from core import accounts, db, quota


class TestAccountsAndQuota(unittest.TestCase):
    def test_switch_with_exhaustion_preserves_aggregate_and_computes_hours(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            # Two contiguous tasks on acc-1 (10:00-10:30, 10:35-11:05 -> 65 min active; gap 5m <= 10m)
            # One task after 45m break (11:50-12:20 -> 30 min active) -> total 95 min on acc-1
            for seq, (s, e) in enumerate(
                [
                    ("2026-12-03T10:00:00Z", "2026-12-03T10:30:00Z"),
                    ("2026-12-03T10:35:00Z", "2026-12-03T11:05:00Z"),
                    ("2026-12-03T11:50:00Z", "2026-12-03T12:20:00Z"),
                ],
                1,
            ):
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id, tier, usd_equivalent) "
                    "VALUES ('c1', ?, 'acc-1', ?, ?, 1800, 'gemini-4-neon-low', 'T2', 0.20)",
                    (seq, s, e),
                )
            conn.commit()
            accounts.switch_account(
                conn, "acc-2", exhausted_window="5h", ts="2026-12-03T12:21:00Z"
            )
            work = accounts.compute_active_work_hours(conn, idle_cutoff_minutes=10)
            self.assertAlmostEqual(work["total_hours"], 95.0 / 60.0, places=2)
            autonomy = accounts.compute_quota_autonomy_stats(
                conn, idle_cutoff_minutes=10
            )
            self.assertAlmostEqual(
                autonomy["by_account"]["acc-1"]["avg_5h_hours"],
                95.0 / 60.0,
                places=2,
            )
            conn.close()

    def test_quota_reset_does_not_poison_calibration(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            quota.record_snapshot(
                conn,
                "acc-1",
                "gemini",
                "5h",
                0.50,
                "manual_calibration",
                ts="2026-12-03T10:00:00Z",
            )
            conn.execute(
                "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id, tier, usd_equivalent) "
                "VALUES ('c1', 1, 'acc-1', '2026-12-03T10:05:00Z', '2026-12-03T10:15:00Z', 600, 'gemini-4-neon-low', 'T2', 1.00)"
            )
            conn.commit()
            quota.record_snapshot(
                conn,
                "acc-1",
                "gemini",
                "5h",
                0.30,
                "manual_calibration",
                ts="2026-12-03T10:20:00Z",
            )
            # Now simulate 5h reset jumping from 0.30 -> 1.00
            quota.record_snapshot(
                conn,
                "acc-1",
                "gemini",
                "5h",
                1.00,
                "manual_calibration",
                ts="2026-12-03T15:05:00Z",
            )
            pct, source = quota.estimate_task_quota_pct(conn, "acc-1", "gemini", 0.50)
            self.assertEqual(source, "calibrated_est")
            self.assertAlmostEqual(pct, 10.0, places=1)  # 20% per $1.00 -> $0.50 = 10%
            conn.close()

    def test_live_inference_appears_in_history_and_manual_correction_auto_adjusts(self) -> None:
        from datetime import datetime, timedelta, timezone

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)

            now = datetime.now(timezone.utc)
            t0 = (now - timedelta(minutes=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t1_s = (now - timedelta(minutes=35)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t1_e = (now - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t2 = (now - timedelta(minutes=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t3_s = (now - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t3_e = (now - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t4 = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t5_s = (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t5_e = (now - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")

            # Baseline: 100% -> spend $1 -> 90% => initial rate = 10%/USD
            quota.record_snapshot(conn, "acc-1", "gemini", "5h", 1.00, "manual_calibration", ts=t0)
            conn.execute(
                "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id, tier, usd_equivalent) "
                "VALUES ('c1', 1, 'acc-1', ?, ?, 300, 'gemini-4-neon-medium', 'T2', 1.00)",
                (t1_s, t1_e),
            )
            conn.commit()
            quota.record_snapshot(conn, "acc-1", "gemini", "5h", 0.90, "manual_calibration", ts=t2)

            # Next spend $1: algorithm infers 80%, user observes real 60% (-20 pp error)
            conn.execute(
                "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id, tier, usd_equivalent) "
                "VALUES ('c1', 2, 'acc-1', ?, ?, 300, 'gemini-4-neon-medium', 'T2', 1.00)",
                (t3_s, t3_e),
            )
            conn.commit()

            # Before manual correction, live inference MUST be visible at top of history
            hist_before = quota.get_calibration_history(conn, account_id="acc-1", limit=10)
            self.assertTrue(any(h.get("is_live_inference") and h.get("origin_kind") == "inferred" for h in hist_before))
            live_entry = next(h for h in hist_before if h.get("is_live_inference"))
            self.assertAlmostEqual(float(live_entry["remaining_pct"]), 80.0, places=1)

            # User submits manual correction (60% instead of inferred 80%)
            res = quota.record_snapshot(conn, "acc-1", "gemini", "5h", 0.60, "manual", ts=t4)
            self.assertTrue(res["auto_adjusted"])
            self.assertAlmostEqual(float(res["inferred_remaining_pct"]), 80.0, places=1)
            self.assertAlmostEqual(float(res["inferred_error_pct"]), -20.0, places=1)
            self.assertGreater(float(res["rate_after_pct_per_usd"]), float(res["rate_before_pct_per_usd"]))

            # Flat confirmation (60% -> 60% after $0.50 spend) should self-correct rate downward
            conn.execute(
                "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id, tier, usd_equivalent) "
                "VALUES ('c1', 3, 'acc-1', ?, ?, 180, 'gemini-4-neon-medium', 'T2', 0.50)",
                (t5_s, t5_e),
            )
            conn.commit()
            rate_pre_flat = float(res["rate_after_pct_per_usd"])
            res_flat = quota.record_snapshot(conn, "acc-1", "gemini", "5h", 0.60, "manual")
            self.assertTrue(res_flat["auto_adjusted"])
            self.assertLess(float(res_flat["rate_after_pct_per_usd"]), rate_pre_flat)

            # History retains inferred comparison & automatic accuracy evaluation on the manual rows
            hist_after = quota.get_calibration_history(conn, account_id="acc-1", limit=10)
            manual_corr = next(h for h in hist_after if not h.get("is_live_inference") and h.get("id") == res["id"])
            self.assertTrue(manual_corr["auto_adjusted"])
            self.assertAlmostEqual(float(manual_corr["inferred_remaining_pct"]), 80.0, places=1)
            self.assertAlmostEqual(float(manual_corr["inferred_error_pct"]), -20.0, places=1)
            ev = manual_corr.get("inference_eval")
            self.assertIsInstance(ev, dict)
            self.assertEqual(ev["grade"], "poor")
            self.assertEqual(ev["bias_direction"], "optimistic")
            self.assertIn("EWMA", str(ev["impact_tooltip"]))
            self.assertIn("BwK", str(ev["impact_tooltip"]))

            summary = quota.compute_inference_accuracy_summary(hist_after)
            self.assertGreaterEqual(int(summary["evaluated_count"]), 1)
            self.assertIsNotNone(summary["mae_pct"])
            self.assertIsNotNone(summary["last_eval"])

            # Direct unit check for accurate inference (<= 1pp error)
            good_ev = quota.score_inference_accuracy(
                real_pct=79.5,
                inferred_pct=80.0,
                rate_before=2.0,
                rate_after=2.02,
                pool="gemini",
                window_type="5h",
            )
            self.assertIsNotNone(good_ev)
            self.assertEqual(good_ev["grade"], "excellent")
            self.assertGreaterEqual(int(good_ev["score"]), 95)
            self.assertIn("estáveis", str(good_ev["impact_tooltip"]))
            conn.close()

    def test_parse_reset_input_formats(self) -> None:
        from datetime import datetime, timezone
        from core import quota

        now = datetime(2026, 12, 6, 18, 0, 0, tzinfo=timezone.utc)  # 15:00 SP
        self.assertEqual(
            quota.parse_reset_input("4h30", now_dt=now),
            "2026-12-06T22:30:00Z",
        )
        self.assertEqual(
            quota.parse_reset_input("5d 12h", now_dt=now),
            "2026-12-12T06:00:00Z",
        )
        # 19:30 SP -> 22:30 UTC same day
        self.assertEqual(
            quota.parse_reset_input("19:30", now_dt=now),
            "2026-12-06T22:30:00Z",
        )
        # 14:00 SP already passed (now is 15:00 SP) -> next day 17:00 UTC
        self.assertEqual(
            quota.parse_reset_input("14:00", now_dt=now),
            "2026-12-07T17:00:00Z",
        )
        # Explicit DD/MM HH:MM SP
        self.assertEqual(
            quota.parse_reset_input("13/12 09:00", now_dt=now),
            "2026-12-13T12:00:00Z",
        )

    def test_reset_carry_forward_auto_first_drop_and_account_rename(self) -> None:
        from datetime import datetime, timedelta, timezone
        from core import db, queries, quota

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)

            now = datetime.now(timezone.utc)
            t_base = (now - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t_next = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
            reset_iso = (now + timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")

            # 1. Manual calibration with reset_time
            s1 = quota.record_snapshot(
                conn, "acc-1", "gemini", "5h", 0.80, "manual", reset_time=reset_iso, ts=t_base
            )
            self.assertEqual(s1["reset_time"], reset_iso)

            # 2. Subsequent calibration without reset_time carries forward the future reset_time
            s2 = quota.record_snapshot(
                conn, "acc-1", "gemini", "5h", 0.70, "manual", ts=t_next
            )
            self.assertEqual(s2["reset_time"], reset_iso)

            # 3. reset_only update replaces reset_time without adding a new snapshot row
            count_before = conn.execute("SELECT COUNT(*) FROM quota_snapshots").fetchone()[0]
            upd = quota.update_latest_reset_time(conn, "acc-1", "gemini", "5h", "2h")
            count_after = conn.execute("SELECT COUNT(*) FROM quota_snapshots").fetchone()[0]
            self.assertEqual(count_before, count_after)
            self.assertTrue(upd["reset_only_updated"])
            self.assertIsNotNone(upd["reset_time"])

            # 4. Reset to 100% clears reset_time -> awaiting_first_drop until spend begins
            from core import accounts

            t_full = (now - timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
            quota.record_snapshot(conn, "acc-1", "claude_gpt", "5h", 1.0, "manual", ts=t_full)
            st_idle = quota.compute_live_quota_status(conn, accounts.list_accounts(conn))
            c5_idle = [w for w in st_idle[0]["windows"] if w["pool"] == "claude_gpt" and w["window_type"] == "5h"][0]
            self.assertEqual(c5_idle["reset_source"], "awaiting_first_drop")
            self.assertIsNone(c5_idle["reset_time"])

            # 5a. Tiny noise keeping est_rem >= 99.5% on a 100% account must NOT start the countdown
            t_noise = (now - timedelta(minutes=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
            quota.record_snapshot(conn, "acc-2", "gemini", "5h", 1.0, "manual", ts=t_full)
            conn.execute(
                """
                INSERT INTO tasks(conversation_id, task_seq, account_id, model_id, started_at, ended_at,
                                  duration_sec, input_tokens, output_tokens, cache_read_tokens,
                                  usd_equivalent)
                VALUES ('c2', 1, 'acc-2', 'gemini-4-neon-medium', ?, ?, 2, 100, 50, 0, 0.02)
                """,
                (t_noise, t_noise),
            )
            conn.commit()
            st_noise = quota.compute_live_quota_status(conn, accounts.list_accounts(conn))
            acc2_g5 = [
                w for a in st_noise if a["account_id"] == "acc-2"
                for w in a["windows"] if w["pool"] == "gemini" and w["window_type"] == "5h"
            ][0]
            self.assertEqual(acc2_g5["reset_source"], "awaiting_first_drop")
            self.assertIsNone(acc2_g5["reset_time"])

            # 5b. Once real spend drops quota below 99.5% after 100%, auto_first_drop starts 5h countdown automatically
            t_spend = (now - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
            conn.execute(
                """
                INSERT INTO tasks(conversation_id, task_seq, account_id, model_id, started_at, ended_at,
                                  duration_sec, input_tokens, output_tokens, cache_read_tokens,
                                  usd_equivalent)
                VALUES ('c1', 1, 'acc-1', 'claude-sonnet-4-6', ?, ?, 10, 1000, 500, 0, 0.50)
                """,
                (t_spend, t_spend),
            )
            conn.commit()
            st_active = quota.compute_live_quota_status(conn, accounts.list_accounts(conn))
            c5_act = [w for w in st_active[0]["windows"] if w["pool"] == "claude_gpt" and w["window_type"] == "5h"][0]
            self.assertEqual(c5_act["reset_source"], "auto_first_drop")
            self.assertIsNotNone(c5_act["reset_time"])
            self.assertGreater(int(c5_act["reset_remaining_sec"]), 4 * 3600)
            # And acc-2 must remain completely independent (still awaiting_first_drop)
            acc2_g5_after = [
                w for a in st_active if a["account_id"] == "acc-2"
                for w in a["windows"] if w["pool"] == "gemini" and w["window_type"] == "5h"
            ][0]
            self.assertEqual(acc2_g5_after["reset_source"], "awaiting_first_drop")
            self.assertIsNone(acc2_g5_after["reset_time"])
            conn.close()

            # 6. Renaming an account via handle_upsert_account preserves color_token & plan_tier
            res = queries.handle_upsert_account(
                {"account_id": "acc-1", "label": "Eliaquim Pro"},
                db_path=db_path,
            )
            self.assertEqual(res["account"]["label"], "Eliaquim Pro")
            self.assertTrue(bool(res["account"]["color_token"]))
            self.assertTrue(bool(res["account"]["plan_tier"]))

    def test_conn_cache_invalidates_on_external_wal_write(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "wal.db"
            db.init_db(db_path)
            conn1 = db.connect(db_path)
            conn2 = db.connect(db_path)
            try:
                k1 = quota._conn_cache_key(conn1, "probe")
                quota._conn_cache_set(k1, "stale")
                conn2.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES ('2026-12-06T10:00:00Z', 'acc-1', 'gemini', '5h', 0.80, 'manual')"
                )
                conn2.commit()
                k2 = quota._conn_cache_key(conn1, "probe")
                self.assertNotEqual(k1, k2)
                hit, _ = quota._conn_cache_get(k2)
                self.assertFalse(hit)
            finally:
                conn1.close()
                conn2.close()

    def test_weekly_zero_blocks_5h_while_preserving_raw_value_and_typo_guard(self) -> None:
        from datetime import datetime, timedelta, timezone

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "wkblock.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                future_iso = (datetime.now(timezone.utc) + timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
                quota.record_snapshot(conn, "acc-1", "gemini", "5h", 1.0, "manual_calibration", ts=now_iso)
                quota.record_snapshot(conn, "acc-1", "gemini", "weekly", 0.0, "manual_calibration", reset_time=future_iso, ts=now_iso)
                live = quota.compute_live_quota_status(conn, accounts.list_accounts(conn))
                acc1 = next(a for a in live if a["account_id"] == "acc-1")
                w5 = next(w for w in acc1["windows"] if w["pool"] == "gemini" and w["window_type"] == "5h")
                self.assertTrue(w5["blocked_by_weekly"])
                self.assertEqual(w5["raw_estimated_remaining_pct"], 100.0)
                self.assertEqual(w5["estimated_remaining_pct"], 0.0)
                self.assertEqual(w5["effective_remaining_pct"], 0.0)

                # Rapid manual typo correction (84% -> 96% in 32s) must not poison weekly burn rate
                quota.record_snapshot(conn, "acc-3", "gemini", "weekly", 1.0, "manual_calibration", ts="2026-12-07T12:00:00Z")
                quota.record_snapshot(conn, "acc-3", "gemini", "weekly", 0.84, "manual_calibration", ts="2026-12-07T13:53:05Z")
                quota.record_snapshot(conn, "acc-3", "gemini", "weekly", 0.96, "manual_calibration", ts="2026-12-07T13:53:37Z")
                r5, _ = quota._resolve_burn_rate(conn, "acc-3", "gemini", "5h")
                rw, _ = quota._resolve_burn_rate(conn, "acc-3", "gemini", "weekly")
                self.assertLessEqual(rw, r5 * 0.55 + 1e-6)
            finally:
                conn.close()

    def test_calibration_intervals_detects_reset_when_new_window_is_lower(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES ('2026-12-06T01:00:00Z', 'acc-1', 'gemini', '5h', 0.80, 'manual')"
                )
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, usd_equivalent) "
                    "VALUES ('c1', 1, 'acc-1', '2026-12-06T03:00:00Z', '2026-12-06T03:05:00Z', 'gemini-4-neon-low', 2.0)"
                )
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES ('2026-12-06T07:00:00Z', 'acc-1', 'gemini', '5h', 0.75, 'manual')"
                )
                conn.commit()
                intervals = quota._collect_calibration_intervals(conn, "acc-1", "gemini", "5h")
                self.assertEqual(len(intervals), 0)
            finally:
                conn.close()

    def test_live_quota_handles_more_than_16_cycles_and_uses_ts_order(self) -> None:
        from datetime import datetime, timedelta, timezone

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                now = datetime.now(timezone.utc)
                old_ts = (now - timedelta(hours=95)).strftime("%Y-%m-%dT%H:%M:%SZ")
                older_ts = (now - timedelta(hours=100)).strftime("%Y-%m-%dT%H:%M:%SZ")
                # Insert newer ts first, then older ts with higher id to verify ts ordering
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES (?, 'acc-1', 'gemini', '5h', 0.90, 'manual')",
                    (old_ts,),
                )
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES (?, 'acc-1', 'gemini', '5h', 0.20, 'manual')",
                    (older_ts,),
                )
                # Spend every 5h across 95h (> 16 cycles)
                for h in range(94, 0, -5):
                    t_ts = (now - timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")
                    conn.execute(
                        "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, usd_equivalent) "
                        "VALUES ('c-long', ?, 'acc-1', ?, ?, 'gemini-4-neon-low', 0.50)",
                        (100 - h, t_ts, t_ts),
                    )
                conn.commit()
                st = quota.compute_live_quota_status(conn, accounts.list_accounts(conn))
                g5 = [
                    w
                    for a in st
                    if a["account_id"] == "acc-1"
                    for w in a["windows"]
                    if w["pool"] == "gemini" and w["window_type"] == "5h"
                ][0]
                self.assertEqual(g5["snapshot_ts"], old_ts)
                # Must have rolled forward past the 95h old spend, so usd_since_snapshot is small (< 2.0)
                self.assertLess(float(g5["usd_since_snapshot"]), 2.0)
            finally:
                conn.close()

    def test_detect_post_exhaustion_anomaly_ignores_failed_429_tasks_and_uses_max_ts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO account_events(ts, account_id, event_type, pool, note) "
                    "VALUES ('2026-12-06T10:00:00Z', 'acc-1', 'quota_exhausted_5h', 'gemini', '429')"
                )
                # Failed 429 task with 0 output and 0 usd must NOT trigger anomaly
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, output_tokens, usd_equivalent) "
                    "VALUES ('c-429', 1, 'acc-1', '2026-12-06T10:05:00Z', '2026-12-06T10:05:01Z', 'gemini-4-neon-low', 0, 0.0)"
                )
                conn.commit()
                self.assertIsNone(quota.detect_post_exhaustion_anomaly(conn, "acc-1"))

                # Two real tasks after exhaustion -> must report MAX(ts) deterministically
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, output_tokens, usd_equivalent) "
                    "VALUES ('c-ok', 1, 'acc-1', '2026-12-06T10:10:00Z', '2026-12-06T10:12:00Z', 'gemini-4-neon-low', 200, 0.05)"
                )
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, output_tokens, usd_equivalent) "
                    "VALUES ('c-ok', 2, 'acc-1', '2026-12-06T10:30:00Z', '2026-12-06T10:35:00Z', 'gemini-4-neon-low', 300, 0.08)"
                )
                conn.commit()
                anom = quota.detect_post_exhaustion_anomaly(conn, "acc-1")
                self.assertIsNotNone(anom)
                self.assertEqual(anom["latest_task_ts"], "2026-12-06T10:35:00Z")
            finally:
                conn.close()

    def test_calibration_history_includes_cache_read_in_interval_tokens(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES ('2026-12-06T10:00:00Z', 'acc-1', 'gemini', '5h', 1.0, 'manual')"
                )
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, input_tokens, cache_read_tokens, output_tokens, usd_equivalent) "
                    "VALUES ('c-tok', 1, 'acc-1', '2026-12-06T10:05:00Z', '2026-12-06T10:06:00Z', 'gemini-4-neon-low', 1000, 50000, 500, 0.10)"
                )
                conn.execute(
                    "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, source) "
                    "VALUES ('2026-12-06T10:10:00Z', 'acc-1', 'gemini', '5h', 0.90, 'manual')"
                )
                conn.commit()
                hist = quota.get_calibration_history(conn, account_id="acc-1")
                closed = [h for h in hist if h.get("tasks_in_interval", 0) > 0]
                self.assertTrue(closed)
                self.assertEqual(int(closed[0]["interval_tokens"]), 51500)
            finally:
                conn.close()

    def test_switch_account_syncs_settings_and_autonomy_separates_pools(self) -> None:
        from core import settings

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "t.db"
            sp_path = Path(tmp) / "s.json"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                accounts.switch_account(conn, "acc-2", settings_path=sp_path)
                cfg = settings.load_settings(sp_path)
                self.assertEqual(cfg.get("activeAccountId"), "acc-2")

                # Insert alternating gemini and claude_gpt exhaustions with tasks
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id) "
                    "VALUES ('c-g1', 1, 'acc-1', '2026-12-06T08:00:00Z', '2026-12-06T09:00:00Z', 3600.0, 'gemini-4-neon-low')"
                )
                conn.execute(
                    "INSERT INTO account_events(ts, account_id, event_type, pool, note) "
                    "VALUES ('2026-12-06T09:01:00Z', 'acc-1', 'quota_exhausted_5h', 'gemini', 'ex')"
                )
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, duration_sec, model_id) "
                    "VALUES ('c-c1', 1, 'acc-1', '2026-12-06T09:05:00Z', '2026-12-06T09:20:00Z', 900.0, 'claude-sonnet-4.6')"
                )
                conn.execute(
                    "INSERT INTO account_events(ts, account_id, event_type, pool, note) "
                    "VALUES ('2026-12-06T09:21:00Z', 'acc-1', 'quota_exhausted_5h', 'claude_gpt', 'ex')"
                )
                conn.commit()
                aut = accounts.compute_quota_autonomy_stats(conn)
                acc1_stats = aut["by_account"]["acc-1"]
                self.assertIn("by_pool", acc1_stats)
                self.assertAlmostEqual(float(acc1_stats["by_pool"]["gemini"]["avg_5h_hours"]), 1.0, places=2)
                self.assertAlmostEqual(float(acc1_stats["by_pool"]["claude_gpt"]["avg_5h_hours"]), 0.25, places=2)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
