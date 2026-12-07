import multiprocessing
import os
import tempfile
import unittest
from pathlib import Path
from core import db, paths, settings


def _worker_insert(db_path_str: str, worker_id: int) -> None:
    conn = db.connect(Path(db_path_str))
    for i in range(25):
        conn.execute(
            "INSERT INTO account_events(ts, account_id, event_type, pool, note) VALUES (?, ?, ?, ?, ?)",
            (f"2026-12-03T10:00:{i:02d}Z", "acc-1", "switch", "gemini", f"w{worker_id}"),
        )
        conn.commit()
    conn.close()


class TestDbAndSettings(unittest.TestCase):
    def test_init_db_creates_all_tables_and_three_default_accounts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            version = db.init_db(db_path)
            self.assertEqual(version, 2)
            conn = db.connect(db_path)
            tables = {
                r["name"]
                for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            expected = {
                "schema_migrations",
                "sessions",
                "tasks",
                "steps_rollup",
                "accounts",
                "account_events",
                "quota_snapshots",
                "model_catalog",
                "bandit_state",
                "monthly_rollups",
            }
            self.assertTrue(expected.issubset(tables))
            accounts = conn.execute("SELECT id, is_active FROM accounts ORDER BY id").fetchall()
            self.assertEqual(len(accounts), 3)
            self.assertEqual(sum(a["is_active"] for a in accounts), 1)
            conn.close()

    def test_settings_roundtrip_and_defaults(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            sp = Path(tmp) / "settings.json"
            s = settings.load_settings(sp)
            self.assertEqual(s["inlineFooterMode"], "alerts_only")
            self.assertFalse(s["autoLaunchPopup"])
            self.assertFalse(s["globalHotkeyEnabled"])
            self.assertEqual(s["globalHotkey"], "Ctrl+Alt+P")
            self.assertEqual(s["idleCutoffMinutes"], 10)
            updated = settings.save_settings(
                {"inlineFooterMode": "always", "globalHotkeyEnabled": True}, sp
            )
            self.assertEqual(updated["inlineFooterMode"], "always")
            self.assertTrue(settings.load_settings(sp)["globalHotkeyEnabled"])

    def test_concurrent_wal_writes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "telemetry.db"
            db.init_db(db_path)
            p1 = multiprocessing.Process(target=_worker_insert, args=(str(db_path), 1))
            p2 = multiprocessing.Process(target=_worker_insert, args=(str(db_path), 2))
            p1.start()
            p2.start()
            p1.join(15)
            p2.join(15)
            self.assertEqual(p1.exitcode, 0)
            self.assertEqual(p2.exitcode, 0)
            conn = db.connect(db_path)
            count = conn.execute("SELECT COUNT(*) AS c FROM account_events").fetchone()["c"]
            self.assertEqual(count, 50)
            conn.close()

    def test_fresh_schema_includes_task_category_and_no_idle_sessionstart_hook(self) -> None:
        import json

        self.assertIn("task_category", db._MIGRATION_V1_SQL)
        hooks_path = Path(__file__).resolve().parents[1] / "hooks.json"
        hooks_cfg = json.loads(hooks_path.read_text(encoding="utf-8"))
        telemetry_hooks = hooks_cfg.get("agy-pulse-telemetry", {})
        self.assertNotIn("SessionStart", telemetry_hooks)
        self.assertIn("PreInvocation", telemetry_hooks)
        self.assertIn("PostInvocation", telemetry_hooks)
        self.assertIn("Stop", telemetry_hooks)


if __name__ == "__main__":
    unittest.main()
