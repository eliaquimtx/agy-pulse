from __future__ import annotations

import sqlite3
from datetime import datetime, timezone


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(ts: str | None) -> float | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _fmt_iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def list_accounts(conn: sqlite3.Connection) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT id, label, color_token, plan_tier, is_active, created_at "
        "FROM accounts ORDER BY id"
    ).fetchall()
    return [dict(r) for r in rows]


def get_active_account_id(conn: sqlite3.Connection) -> str:
    row = conn.execute(
        "SELECT id FROM accounts WHERE is_active = 1 ORDER BY id LIMIT 1"
    ).fetchone()
    if row is not None:
        return str(row["id"])
    first = conn.execute("SELECT id FROM accounts ORDER BY id LIMIT 1").fetchone()
    return str(first["id"]) if first is not None else "acc-1"


_VALID_PLAN_TIERS = {"free", "pro", "team", "ultra"}


def normalize_plan_tier(raw: str | None) -> str:
    val = str(raw or "pro").strip().lower()
    return val if val in _VALID_PLAN_TIERS else "pro"


def upsert_account(
    conn: sqlite3.Connection,
    account_id: str,
    label: str,
    color_token: str,
    plan_tier: str = "pro",
) -> dict[str, object]:
    now = _utc_now_iso()
    norm_tier = normalize_plan_tier(plan_tier)
    conn.execute(
        """
        INSERT INTO accounts(id, label, color_token, plan_tier, is_active, created_at)
        VALUES (?, ?, ?, ?, 0, ?)
        ON CONFLICT(id) DO UPDATE SET
            label = excluded.label,
            color_token = excluded.color_token,
            plan_tier = excluded.plan_tier
        """,
        (account_id, label, color_token, norm_tier, now),
    )
    conn.commit()
    row = conn.execute(
        "SELECT id, label, color_token, plan_tier, is_active, created_at "
        "FROM accounts WHERE id = ?",
        (account_id,),
    ).fetchone()
    return dict(row) if row is not None else {}


def switch_account(
    conn: sqlite3.Connection,
    target_account_id: str,
    exhausted_window: str | None = None,
    pool: str = "gemini",
    note: str = "",
    ts: str | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    event_ts = ts or _utc_now_iso()
    prev_account_id = get_active_account_id(conn)

    if exhausted_window in ("5h", "weekly"):
        conn.execute(
            "INSERT INTO account_events(ts, account_id, event_type, pool, note) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                event_ts,
                prev_account_id,
                f"quota_exhausted_{exhausted_window}",
                pool,
                note,
            ),
        )

    conn.execute("UPDATE accounts SET is_active = 0")
    conn.execute(
        "UPDATE accounts SET is_active = 1 WHERE id = ?",
        (target_account_id,),
    )
    conn.execute(
        "INSERT INTO account_events(ts, account_id, event_type, pool, note) "
        "VALUES (?, ?, 'switch', ?, ?)",
        (event_ts, target_account_id, pool, note),
    )
    conn.commit()
    try:
        from core import settings as core_settings

        core_settings.save_settings({"activeAccountId": target_account_id}, settings_path)
    except Exception:
        pass
    return {
        "previous_account_id": prev_account_id,
        "active_account_id": target_account_id,
        "exhausted_window": exhausted_window,
        "pool": pool,
        "ts": event_ts,
    }


def _merge_intervals(
    intervals: list[tuple[float, float]], idle_cutoff_sec: float
) -> list[tuple[float, float]]:
    if not intervals:
        return []
    ordered = sorted(intervals, key=lambda x: x[0])
    merged: list[tuple[float, float]] = [ordered[0]]
    for start, end in ordered[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end + idle_cutoff_sec:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def _compute_intervals_for_rows(
    rows: list[sqlite3.Row], idle_cutoff_minutes: int
) -> tuple[float, dict[str, float], list[dict[str, object]]]:
    idle_sec = max(0, idle_cutoff_minutes) * 60.0
    per_account: dict[str, list[tuple[float, float]]] = {}
    for r in rows:
        s = _parse_iso(r["started_at"])
        e = _parse_iso(r["ended_at"])
        if s is None:
            continue
        if e is None or e < s:
            dur = float(r["duration_sec"] or 0.0)
            e = s + max(0.0, dur)
        acc = str(r["account_id"] or "acc-1")
        per_account.setdefault(acc, []).append((s, e))

    by_account: dict[str, float] = {}
    timeline_blocks: list[dict[str, object]] = []
    total_sec = 0.0

    for acc_id, raw_intervals in sorted(per_account.items()):
        merged = _merge_intervals(raw_intervals, idle_sec)
        acc_sec = 0.0
        for s, e in merged:
            dur = max(0.0, e - s)
            acc_sec += dur
            timeline_blocks.append(
                {
                    "account_id": acc_id,
                    "start": _fmt_iso(s),
                    "end": _fmt_iso(e),
                    "duration_sec": round(dur, 2),
                }
            )
        by_account[acc_id] = round(acc_sec / 3600.0, 4)
        total_sec += acc_sec

    timeline_blocks.sort(key=lambda b: str(b["start"]))
    return round(total_sec / 3600.0, 4), by_account, timeline_blocks


def compute_active_work_hours(
    conn: sqlite3.Connection,
    idle_cutoff_minutes: int = 10,
    since_iso: str | None = None,
) -> dict[str, object]:
    if since_iso:
        rows = conn.execute(
            "SELECT t.account_id, t.started_at, t.ended_at, t.duration_sec "
            "FROM tasks t LEFT JOIN sessions s ON s.conversation_id = t.conversation_id "
            "WHERE COALESCE(s.is_subagent, 0) = 0 AND t.started_at >= ? ORDER BY t.started_at",
            (since_iso,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT t.account_id, t.started_at, t.ended_at, t.duration_sec "
            "FROM tasks t LEFT JOIN sessions s ON s.conversation_id = t.conversation_id "
            "WHERE COALESCE(s.is_subagent, 0) = 0 ORDER BY t.started_at"
        ).fetchall()

    total_hours, by_account, timeline_blocks = _compute_intervals_for_rows(
        rows, idle_cutoff_minutes
    )
    return {
        "total_hours": total_hours,
        "by_account": by_account,
        "timeline_blocks": timeline_blocks,
    }


def compute_quota_autonomy_stats(
    conn: sqlite3.Connection, idle_cutoff_minutes: int = 10
) -> dict[str, object]:
    acc_rows = conn.execute("SELECT id FROM accounts ORDER BY id").fetchall()
    by_account: dict[str, dict[str, object]] = {}
    combined_5h = 0.0
    combined_weekly = 0.0

    for acc_row in acc_rows:
        acc_id = str(acc_row["id"])
        stats: dict[str, object] = {}
        by_pool: dict[str, dict[str, object]] = {
            "gemini": {},
            "claude_gpt": {},
        }

        for window in ("5h", "weekly"):
            ev_type = f"quota_exhausted_{window}"
            all_cycle_hours: list[float] = []
            all_cycle_tasks: list[int] = []

            for pool in ("gemini", "claude_gpt"):
                pool_filter = (
                    "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
                    if pool == "claude_gpt"
                    else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
                )
                events = conn.execute(
                    "SELECT ts FROM account_events "
                    "WHERE account_id = ? AND event_type = ? AND COALESCE(NULLIF(pool, ''), 'gemini') = ? "
                    "ORDER BY ts",
                    (acc_id, ev_type, pool),
                ).fetchall()

                p_hours: list[float] = []
                p_tasks: list[int] = []
                prev_ts = ""
                for ev in events:
                    curr_ts = str(ev["ts"])
                    if prev_ts:
                        t_rows = conn.execute(
                            f"SELECT t.account_id, t.started_at, t.ended_at, t.duration_sec "
                            f"FROM tasks t LEFT JOIN sessions s ON s.conversation_id = t.conversation_id "
                            f"WHERE COALESCE(s.is_subagent, 0) = 0 AND t.account_id = ? "
                            f"AND t.started_at > ? AND t.started_at <= ? AND {pool_filter} "
                            f"ORDER BY t.started_at",
                            (acc_id, prev_ts, curr_ts),
                        ).fetchall()
                    else:
                        t_rows = conn.execute(
                            f"SELECT t.account_id, t.started_at, t.ended_at, t.duration_sec "
                            f"FROM tasks t LEFT JOIN sessions s ON s.conversation_id = t.conversation_id "
                            f"WHERE COALESCE(s.is_subagent, 0) = 0 AND t.account_id = ? "
                            f"AND t.started_at <= ? AND {pool_filter} "
                            f"ORDER BY t.started_at",
                            (acc_id, curr_ts),
                        ).fetchall()
                    hrs, _, _ = _compute_intervals_for_rows(t_rows, idle_cutoff_minutes)
                    p_hours.append(hrs)
                    p_tasks.append(len(t_rows))
                    prev_ts = curr_ts

                by_pool[pool][f"avg_{window}_hours"] = (
                    round(sum(p_hours) / len(p_hours), 4) if p_hours else 0.0
                )
                by_pool[pool][f"avg_{window}_tasks"] = (
                    round(sum(p_tasks) / len(p_tasks), 2) if p_tasks else 0.0
                )
                by_pool[pool][f"cycles_{window}"] = len(p_hours)
                all_cycle_hours.extend(p_hours)
                all_cycle_tasks.extend(p_tasks)

            avg_h = (
                round(sum(all_cycle_hours) / len(all_cycle_hours), 4) if all_cycle_hours else 0.0
            )
            avg_t = (
                round(sum(all_cycle_tasks) / len(all_cycle_tasks), 2) if all_cycle_tasks else 0.0
            )
            stats[f"avg_{window}_hours"] = avg_h
            stats[f"avg_{window}_tasks"] = avg_t
            stats[f"cycles_{window}"] = len(all_cycle_hours)
            if window == "5h":
                combined_5h += avg_h
            else:
                combined_weekly += avg_h

        stats["by_pool"] = by_pool
        by_account[acc_id] = stats

    return {
        "by_account": by_account,
        "combined_5h_hours": round(combined_5h, 4),
        "combined_weekly_hours": round(combined_weekly, 4),
    }
