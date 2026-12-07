from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

from core import db, notifications, quota, settings
from sidecars.hud import hud_popup


class TestNotificationsAndPopupModes(unittest.TestCase):
    def test_popup_three_modes_and_legacy_aliases(self) -> None:
        self.assertEqual(hud_popup.normalize_popup_mode("pill"), "compact")
        self.assertEqual(hud_popup.normalize_popup_mode("compact"), "compact")
        self.assertEqual(hud_popup.normalize_popup_mode("expanded"), "essential")
        self.assertEqual(hud_popup.normalize_popup_mode("essential"), "essential")
        self.assertEqual(hud_popup.normalize_popup_mode("full"), "full")

        self.assertEqual(hud_popup.size_for_mode("compact"), hud_popup.COMPACT_SIZE)
        self.assertEqual(hud_popup.size_for_mode("essential"), hud_popup.ESSENTIAL_SIZE)
        self.assertEqual(hud_popup.size_for_mode("full"), hud_popup.FULL_SIZE)

        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "settings.json"
            bridge = hud_popup.PopupBridge(settings_path=cfg_path)
            res = bridge.set_mode("full")
            self.assertEqual(res["mode"], "full")
            self.assertEqual((res["width"], res["height"]), hud_popup.FULL_SIZE)
            loaded = settings.load_settings(cfg_path)
            self.assertEqual(loaded["popupMode"], "full")

    def test_notifications_build_dismiss_read_and_test_action(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "settings.json"
            cfg = settings.load_settings(cfg_path)
            fake_global = {
                "active_account_id": "acc-1",
                "live_quota": {
                    "gemini": {
                        "estimated_remaining_5h_pct": 8.0,
                        "estimated_remaining_weekly_pct": 15.0,
                        "last_calibrated_at": "2026-12-06T08:00:00Z",
                    }
                },
                "live_advisory": {
                    "should_notify": True,
                    "severity": "overkill",
                    "conversation_id": "conv-123",
                    "recommended_model_id": "gemini-4-neon-low",
                    "message": "Use gemini-4-neon-low para ops.",
                },
                "latest_chat": {
                    "conversation_id": "conv-123",
                    "last_task": {"context_after_tokens": 210_000, "ended_at": "2026-12-06T08:30:00Z"},
                },
                "model_matrix_health": {"ttl_expired": True, "days_old": 45},
            }

            now = datetime(2026, 12, 6, 12, 0, tzinfo=timezone.utc)  # 09:00 SP
            out = notifications.build_notifications(fake_global, settings=cfg, settings_path=cfg_path, now=now)
            self.assertTrue(out["enabled"])
            self.assertFalse(out["quiet_active"])
            cats = {i["category"] for i in out["items"]}
            self.assertIn("quotaLow", cats)
            self.assertIn("modelMismatch", cats)
            self.assertIn("contextCompact", cats)
            self.assertNotIn("matrixExpired", cats)  # default False

            first_id = out["items"][0]["id"]
            notifications.handle_notification_action({"action": "mark_read", "id": first_id}, settings_path=cfg_path)
            out2 = notifications.build_notifications(fake_global, settings=cfg, settings_path=cfg_path, now=now)
            self.assertEqual(out2["unread_count"], out["unread_count"] - 1)

            notifications.handle_notification_action({"action": "dismiss", "id": first_id}, settings_path=cfg_path)
            out3 = notifications.build_notifications(fake_global, settings=cfg, settings_path=cfg_path, now=now)
            self.assertNotIn(first_id, {i["id"] for i in out3["items"]})

            notifications.handle_notification_action({"action": "test"}, settings_path=cfg_path)
            out4 = notifications.build_notifications(fake_global, settings=cfg, settings_path=cfg_path, now=now)
            self.assertTrue(any(str(i["id"]).startswith("test:") for i in out4["items"]))
            self.assertGreaterEqual(len(out4["history"]), 2)
            # Dismissed item remains in history with status='dismissed'
            hist_first = next((h for h in out4["history"] if h["id"] == first_id), None)
            self.assertIsNotNone(hist_first)
            self.assertEqual(hist_first["status"], "dismissed")

            notifications.handle_notification_action({"action": "clear_history"}, settings_path=cfg_path)
            state_after = notifications.load_notification_state(cfg_path)
            self.assertEqual(state_after["history"], [])

            # Sound preset & volume persist across save/load
            saved_cfg = settings.save_settings(
                {"notifications": {"soundEnabled": True, "soundPreset": "double", "soundVolume": 0.75}},
                cfg_path,
            )
            reloaded = settings.load_settings(cfg_path)
            self.assertEqual(reloaded["notifications"]["soundPreset"], "double")
            self.assertAlmostEqual(float(reloaded["notifications"]["soundVolume"]), 0.75, places=2)
            self.assertTrue(reloaded["notifications"]["soundEnabled"])
            _ = saved_cfg

    def test_quiet_hours_sao_paulo_overnight(self) -> None:
        cfg = {"quietHoursEnabled": True, "quietHoursStart": "22:00", "quietHoursEnd": "08:00"}
        # 02:00 UTC = 23:00 SP -> quiet active
        self.assertTrue(notifications.is_quiet_hours_active(cfg, now=datetime(2026, 12, 6, 2, 0, tzinfo=timezone.utc)))
        # 14:00 UTC = 11:00 SP -> quiet inactive
        self.assertFalse(notifications.is_quiet_hours_active(cfg, now=datetime(2026, 12, 6, 14, 0, tzinfo=timezone.utc)))

    def test_delete_calibration_snapshot_and_origin_classification(self) -> None:
        self.assertEqual(quota.classify_quota_origin("manual", has_inferred_consumption=False)[0], "manual")
        self.assertEqual(quota.classify_quota_origin("manual", has_inferred_consumption=True)[0], "inferred")
        self.assertEqual(quota.classify_quota_origin("window_auto_reset")[0], "inferred")
        self.assertEqual(quota.classify_quota_origin("auto_stop_hook")[0], "inferred")

        with tempfile.TemporaryDirectory() as tmp:
            from datetime import datetime, timedelta, timezone

            now = datetime.now(timezone.utc)
            t0 = (now - timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t1 = (now - timedelta(minutes=20)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t2 = (now - timedelta(minutes=15)).strftime("%Y-%m-%dT%H:%M:%SZ")
            t3 = (now - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")

            db_path = Path(tmp) / "t.db"
            db.init_db(db_path)
            conn = db.connect(db_path)
            try:
                quota.record_snapshot(conn, "acc-1", "gemini", "5h", 1.0, "manual", ts=t0)
                conn.execute(
                    "INSERT INTO tasks(conversation_id, task_seq, account_id, started_at, ended_at, model_id, tier, task_archetype, usd_equivalent) "
                    "VALUES ('c-del', 1, 'acc-1', ?, ?, 'gemini-4-neon-low', 'T2', 'code_edit', 5.0)",
                    (t1, t2),
                )
                conn.commit()
                s2 = quota.record_snapshot(conn, "acc-1", "gemini", "5h", 0.8, "auto_stop_hook", ts=t3)

                hist = quota.get_calibration_history(conn)
                self.assertEqual(len(hist), 2)
                self.assertEqual(hist[0]["origin_kind"], "inferred")
                self.assertEqual(hist[1]["origin_kind"], "manual")

                res = quota.delete_calibration_snapshot(conn, int(hist[0]["id"]))
                self.assertTrue(res["deleted"])
                hist_after = quota.get_calibration_history(conn)
                persisted_after = [h for h in hist_after if not h.get("is_live_inference")]
                self.assertEqual(len(persisted_after), 1)
                self.assertEqual(persisted_after[0]["origin_kind"], "manual")
                live_after = [h for h in hist_after if h.get("is_live_inference")]
                self.assertEqual(len(live_after), 1)
                self.assertEqual(live_after[0]["origin_kind"], "inferred")
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
