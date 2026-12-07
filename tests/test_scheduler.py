from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import accounts, db, notifications, quota, scheduler


def _seed_three_accounts(db_path: Path, now_dt: datetime) -> tuple[object, str]:
    db.init_db(db_path)
    conn = db.connect(db_path)
    accounts.upsert_account(conn, "acc-1", "Principal", "blue", "Pro")
    accounts.upsert_account(conn, "acc-2", "Secundaria", "emerald", "Pro")
    accounts.upsert_account(conn, "acc-3", "Reserva", "amber", "Pro")
    conn.execute("UPDATE accounts SET is_active = CASE WHEN id = 'acc-1' THEN 1 ELSE 0 END")
    conn.commit()
    return conn, now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _record_snap(conn, account_id: str, pool: str, pct_5h: float, reset_5h_dt: datetime | None, pct_w: float, now_dt: datetime) -> None:
    ts = (now_dt - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    r5 = reset_5h_dt.strftime("%Y-%m-%dT%H:%M:%SZ") if reset_5h_dt else None
    rw = (now_dt + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
    conn.execute(
        "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source) VALUES (?, ?, ?, '5h', ?, ?, 'manual')",
        (ts, account_id, pool, pct_5h / 100.0, r5),
    )
    conn.execute(
        "INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source) VALUES (?, ?, ?, 'weekly', ?, ?, 'manual')",
        (ts, account_id, pool, pct_w / 100.0, rw),
    )
    conn.commit()


def test_rotation_prioritizes_staggered_reset_gemini_account_and_flags_switch(tmp_path: Path):
    now_dt = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc)
    conn, now_iso = _seed_three_accounts(tmp_path / "t.db", now_dt)
    try:
        # acc-1 (active): gemini 5h=12% (reset in 3.5h), weekly=80%
        _record_snap(conn, "acc-1", "gemini", 12.0, now_dt + timedelta(hours=3, minutes=30), 80.0, now_dt)
        # acc-2: gemini 5h=55% (reset in 1.2h), weekly=90%
        _record_snap(conn, "acc-2", "gemini", 55.0, now_dt + timedelta(hours=1, minutes=12), 90.0, now_dt)
        # acc-3: gemini 5h=100% (unstarted), weekly=95%
        _record_snap(conn, "acc-3", "gemini", 100.0, None, 95.0, now_dt)

        sch = scheduler.compute_account_rotation_schedule(
            conn,
            {"poolPreference": "gemini_first", "activeAccountId": "acc-1"},
            now_iso=now_iso,
        )
        assert sch["active_account_id"] == "acc-1"
        assert sch["recommended_pool"] == "gemini"
        assert sch["recommended_account_id"] == "acc-2"
        assert sch["should_notify_switch"] is True
        assert sch["all_gemini_exhausted"] is False
        assert len(sch["timeline_blocks"]) >= 1

        # Verify discrete accountRotation notification is emitted
        notifs = notifications.build_notifications(
            {"account_rotation": sch},
            settings={"notifications": {"enabled": True, "categories": {"accountRotation": True}}},
            settings_path=tmp_path / "settings.json",
            now=now_dt,
        )
        cats = [item["category"] for item in notifs["items"]]
        assert "accountRotation" in cats
    finally:
        conn.close()


def test_rotation_unlocks_claude_fallback_only_when_all_accounts_gemini_exhausted(tmp_path: Path):
    now_dt = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc)
    conn, now_iso = _seed_three_accounts(tmp_path / "t.db", now_dt)
    try:
        for aid in ("acc-1", "acc-2", "acc-3"):
            _record_snap(conn, aid, "gemini", 5.0, now_dt + timedelta(hours=2), 40.0, now_dt)
        _record_snap(conn, "acc-1", "claude_gpt", 90.0, now_dt + timedelta(hours=4), 85.0, now_dt)
        _record_snap(conn, "acc-2", "claude_gpt", 40.0, now_dt + timedelta(hours=4), 70.0, now_dt)

        sch = scheduler.compute_account_rotation_schedule(
            conn,
            {"poolPreference": "gemini_first", "activeAccountId": "acc-1"},
            now_iso=now_iso,
        )
        assert sch["all_gemini_exhausted"] is True
        assert sch["recommended_pool"] == "claude_gpt"
        assert sch["recommended_account_id"] == "acc-1"
        assert "último recurso" in str(sch["switch_reason"]).lower()
    finally:
        conn.close()


def test_smart_block_splitter_groups_by_tier_and_context_ceiling():
    batch_sim = {
        "count": 6,
        "items": [
            {"index": 1, "category": "architecture", "complexity_scale": "L", "recommended_model_id": "gemini-4-argon", "tier": "T1", "pool": "gemini", "usd_p50": 0.4, "quota_5h_p50": 5.0, "est_context_tokens": 60_000},
            {"index": 2, "category": "planning", "complexity_scale": "L", "recommended_model_id": "gemini-4-argon", "tier": "T1", "pool": "gemini", "usd_p50": 0.4, "quota_5h_p50": 5.0, "est_context_tokens": 60_000},
            {"index": 3, "category": "backend", "complexity_scale": "M", "recommended_model_id": "gemini-4-neon", "tier": "T2", "pool": "gemini", "usd_p50": 0.2, "quota_5h_p50": 3.0, "est_context_tokens": 55_000},
            {"index": 4, "category": "backend", "complexity_scale": "M", "recommended_model_id": "gemini-4-neon", "tier": "T2", "pool": "gemini", "usd_p50": 0.2, "quota_5h_p50": 3.0, "est_context_tokens": 55_000},
            {"index": 5, "category": "backend", "complexity_scale": "M", "recommended_model_id": "gemini-4-neon", "tier": "T2", "pool": "gemini", "usd_p50": 0.2, "quota_5h_p50": 3.0, "est_context_tokens": 55_000},
            {"index": 6, "category": "tests", "complexity_scale": "S", "recommended_model_id": "gemini-4-hydrogen", "tier": "T3", "pool": "gemini", "usd_p50": 0.05, "quota_5h_p50": 1.0, "est_context_tokens": 25_000},
        ],
    }
    blocks = scheduler.split_batch_into_blocks(batch_sim, schedule={"recommended_account_id": "acc-2", "recommended_account_label": "Secundaria", "recommended_pool": "gemini"})
    assert len(blocks) >= 3  # T1 block (120k), T2 block 1 (110k), T2 block 2 (55k), T3 block (25k)
    for b in blocks:
        assert b["est_context_tokens"] <= 140_000
        assert b["handoff_text"]
        assert b["account_id"] == "acc-2"
        assert b["pool"] == "gemini"
