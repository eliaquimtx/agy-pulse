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


if __name__ == "__main__":
    unittest.main()
