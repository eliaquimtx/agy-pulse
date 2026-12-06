from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timedelta, timezone

_EWMA_ALPHA = 0.4
_QUOTA_ERROR_RE = re.compile(
    r"(resource_exhausted|quota\s*exceeded|quota\s*limit|out\s*of\s*quota|rate[\s_-]?limit|\b429\b|too\s*many\s*requests)",
    re.IGNORECASE,
)
_WEEKLY_HINT_RE = re.compile(r"\b(week|weekly|semanal|7\s*d)\b", re.IGNORECASE)


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    raw = ts.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
        return dt.astimezone(timezone.utc) if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_snapshot(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    window_type: str,
    remaining_fraction: float,
    source: str,
    reset_time: str | None = None,
    ts: str | None = None,
) -> dict[str, object]:
    snap_ts = ts or _utc_now_iso()
    clamped = max(0.0, min(1.0, float(remaining_fraction)))
    conn.execute(
        """
        INSERT INTO quota_snapshots(
            ts, account_id, pool, window_type, remaining_fraction, reset_time, source
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (snap_ts, account_id, pool, window_type, clamped, reset_time, source),
    )
    conn.commit()
    return {
        "ts": snap_ts,
        "account_id": account_id,
        "pool": pool,
        "window_type": window_type,
        "remaining_fraction": clamped,
        "reset_time": reset_time,
        "source": source,
    }


def _compute_ewma_pct_per_usd(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> float | None:
    snaps = conn.execute(
        """
        SELECT ts, remaining_fraction
        FROM quota_snapshots
        WHERE account_id = ? AND pool = ? AND window_type = ?
        ORDER BY ts ASC, id ASC
        """,
        (account_id, pool, window_type),
    ).fetchall()

    if len(snaps) < 2:
        return None

    ewma: float | None = None
    for i in range(1, len(snaps)):
        prev_ts = str(snaps[i - 1]["ts"])
        curr_ts = str(snaps[i]["ts"])
        prev_rem = float(snaps[i - 1]["remaining_fraction"])
        curr_rem = float(snaps[i]["remaining_fraction"])

        # Ignore window resets (remaining_fraction jumped up or stayed flat)
        if curr_rem >= prev_rem:
            continue

        pct_drop = (prev_rem - curr_rem) * 100.0
        pool_filter = (
            "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
            if pool == "claude_gpt"
            else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
        )
        row = conn.execute(
            f"""
            SELECT COALESCE(SUM(t.usd_equivalent), 0.0) AS total_usd
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND t.account_id = ?
              AND t.started_at >= ? AND t.started_at <= ?
              AND {pool_filter}
            """,
            (account_id, prev_ts, curr_ts),
        ).fetchone()
        interval_usd = float(row["total_usd"]) if row is not None else 0.0
        if interval_usd <= 0.001:
            continue

        sample_pct_per_usd = pct_drop / interval_usd
        if ewma is None:
            ewma = sample_pct_per_usd
        else:
            ewma = _EWMA_ALPHA * sample_pct_per_usd + (1.0 - _EWMA_ALPHA) * ewma

    return ewma


def estimate_task_quota_pct(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    usd_equivalent: float,
) -> tuple[float | None, str]:
    for window_type in ("5h", "weekly"):
        pct_per_usd = _compute_ewma_pct_per_usd(conn, account_id, pool, window_type)
        if pct_per_usd is not None and pct_per_usd > 0.0:
            return round(usd_equivalent * pct_per_usd, 2), "calibrated_est"
    return None, "uncalibrated"


# Conservative fallback burn rates (% per USD equiv) when only 1 calibration snapshot exists
_FALLBACK_PCT_PER_USD: dict[tuple[str, str], float] = {
    ("gemini", "5h"): 0.8,
    ("gemini", "weekly"): 0.18,
    ("claude_gpt", "5h"): 2.5,
    ("claude_gpt", "weekly"): 0.65,
}


def _compute_plan_shared_ewma_pct_per_usd(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> float | None:
    """Share calibrated burn rates across sibling accounts on the same plan_tier."""
    acc_row = conn.execute(
        "SELECT plan_tier FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()
    plan_tier = str(acc_row["plan_tier"]) if acc_row else "pro"
    siblings = conn.execute(
        "SELECT id FROM accounts WHERE plan_tier = ? AND id != ?",
        (plan_tier, account_id),
    ).fetchall()
    rates: list[float] = []
    for sib in siblings:
        r = _compute_ewma_pct_per_usd(conn, str(sib["id"]), pool, window_type)
        if r is not None and r > 0.0:
            rates.append(r)
    if not rates:
        return None
    return sum(rates) / len(rates)


def _resolve_burn_rate(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> tuple[float, str]:
    own = _compute_ewma_pct_per_usd(conn, account_id, pool, window_type)
    if own is not None and own > 0.0:
        return own, "calibrated_est"
    shared = _compute_plan_shared_ewma_pct_per_usd(conn, account_id, pool, window_type)
    if shared is not None and shared > 0.0:
        return shared, "plan_shared_est"
    return _FALLBACK_PCT_PER_USD.get((pool, window_type), 0.8), "fallback_est"


def estimate_task_quota_deltas(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    usd_equivalent: float,
) -> dict[str, object]:
    """Translate a task's USD equivalent into estimated % of both 5h and weekly quotas."""
    usd = max(0.0, float(usd_equivalent or 0.0))
    rate_5h, src_5h = _resolve_burn_rate(conn, account_id, pool, "5h")
    rate_wk, src_wk = _resolve_burn_rate(conn, account_id, pool, "weekly")
    pct_5h = round(min(100.0, usd * rate_5h), 3)
    pct_wk = round(min(100.0, usd * rate_wk), 3)
    tasks_per_5h = int(round(100.0 / pct_5h)) if pct_5h >= 0.05 else None
    source = src_5h if src_5h != "fallback_est" else src_wk
    return {
        "pct_5h": pct_5h,
        "pct_weekly": pct_wk,
        "rate_5h_per_usd": round(rate_5h, 4),
        "rate_weekly_per_usd": round(rate_wk, 4),
        "tasks_per_5h_cycle": tasks_per_5h,
        "source": source,
    }


def detect_quota_error_from_stop(
    termination_reason: str,
    error_text: str,
    last_model_id: str = "",
) -> dict[str, str] | None:
    """Detect quota exhaustion from official Stop hook fields (terminationReason + error)."""
    combined = f"{termination_reason or ''} {error_text or ''}".strip()
    if not combined:
        return None
    if not _QUOTA_ERROR_RE.search(combined):
        return None
    low_m = (last_model_id or "").lower()
    low_err = combined.lower()
    if "claude" in low_err or "anthropic" in low_err or "claude" in low_m or "gpt" in low_m:
        pool = "claude_gpt"
    else:
        pool = "gemini"
    window_type = "weekly" if _WEEKLY_HINT_RE.search(combined) else "5h"
    return {"pool": pool, "window_type": window_type}


def record_auto_exhaustion(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    window_type: str,
    note: str = "auto_detected_stop_hook",
    ts: str | None = None,
) -> dict[str, object]:
    """Idempotently record quota exhaustion (0%) detected from Stop hook (10-min dedup)."""
    event_ts = ts or _utc_now_iso()
    ev_type = (
        "quota_exhausted_weekly" if window_type == "weekly" else "quota_exhausted_5h"
    )
    last_ev = conn.execute(
        """
        SELECT ts FROM account_events
        WHERE account_id = ? AND pool = ? AND event_type = ?
        ORDER BY ts DESC, id DESC LIMIT 1
        """,
        (account_id, pool, ev_type),
    ).fetchone()
    if last_ev is not None:
        t_prev = _parse_iso(str(last_ev["ts"]))
        t_now = _parse_iso(event_ts)
        if t_prev is not None and t_now is not None and abs((t_now - t_prev).total_seconds()) < 600:
            return {"recorded": False, "reason": "deduplicated_recent"}

    with conn:
        conn.execute(
            "INSERT INTO account_events(ts, account_id, event_type, pool, note) VALUES (?, ?, ?, ?, ?)",
            (event_ts, account_id, ev_type, pool, note[:200]),
        )
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, ?, ?, ?, 0.0, NULL, 'auto_stop_hook')
            """,
            (event_ts, account_id, pool, window_type),
        )
    return {
        "recorded": True,
        "account_id": account_id,
        "pool": pool,
        "window_type": window_type,
        "ts": event_ts,
    }


def detect_post_exhaustion_anomaly(
    conn: sqlite3.Connection,
    account_id: str,
) -> dict[str, object] | None:
    """Detect successful task activity after a recent quota_exhausted_* event (early reset vs forgot switch)."""
    ex_row = conn.execute(
        """
        SELECT id, ts, event_type, pool
        FROM account_events
        WHERE account_id = ?
          AND event_type IN ('quota_exhausted_5h', 'quota_exhausted_weekly')
        ORDER BY ts DESC, id DESC LIMIT 1
        """,
        (account_id,),
    ).fetchone()
    if ex_row is None:
        return None

    ex_ts = str(ex_row["ts"])
    pool = str(ex_row["pool"] or "gemini")
    win = "weekly" if ex_row["event_type"] == "quota_exhausted_weekly" else "5h"
    ex_dt = _parse_iso(ex_ts)
    if ex_dt is None:
        return None

    # Ignore if already resolved by a later refresh/switch or if natural window elapsed
    later_ev = conn.execute(
        """
        SELECT id FROM account_events
        WHERE ts > ?
          AND (
              (account_id = ? AND event_type IN ('quota_refreshed', 'quota_refreshed_early'))
              OR event_type = 'switch'
          )
        LIMIT 1
        """,
        (ex_ts, account_id),
    ).fetchone()
    if later_ev is not None:
        return None

    later_snap = conn.execute(
        """
        SELECT id FROM quota_snapshots
        WHERE account_id = ? AND pool = ? AND window_type = ?
          AND ts > ? AND remaining_fraction > 0.05
        LIMIT 1
        """,
        (account_id, pool, win, ex_ts),
    ).fetchone()
    if later_snap is not None:
        return None

    pool_filter = (
        "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
        if pool == "claude_gpt"
        else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
    )
    post_task = conn.execute(
        f"""
        SELECT COALESCE(t.ended_at, t.started_at) AS task_ts, COUNT(*) AS c
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND t.account_id = ?
          AND COALESCE(t.ended_at, t.started_at) > ?
          AND {pool_filter}
        ORDER BY COALESCE(t.ended_at, t.started_at) DESC
        LIMIT 1
        """,
        (account_id, ex_ts),
    ).fetchone()
    if post_task is None or int(post_task["c"] or 0) == 0:
        return None

    task_dt = _parse_iso(str(post_task["task_ts"]))
    if task_dt is None:
        return None
    elapsed_min = max(0.0, (task_dt - ex_dt).total_seconds() / 60.0)
    window_limit_min = 7 * 24 * 60 if win == "weekly" else 5 * 60
    if elapsed_min >= window_limit_min:
        return None

    return {
        "account_id": account_id,
        "pool": pool,
        "window_type": win,
        "exhausted_ts": ex_ts,
        "latest_task_ts": str(post_task["task_ts"]),
        "elapsed_minutes": round(elapsed_min, 1),
        "suggested_action": "switch_account" if elapsed_min < 20.0 else "early_reset",
    }


def resolve_quota_anomaly(
    conn: sqlite3.Connection,
    account_id: str,
    resolution: str,
    pool: str = "gemini",
    window_type: str = "5h",
    target_account_id: str | None = None,
    since_ts: str | None = None,
) -> dict[str, object]:
    """Resolve a post-exhaustion anomaly as 'early_reset' (100%) or 'switch_account'."""
    now = _utc_now_iso()
    if resolution == "early_reset":
        with conn:
            conn.execute(
                "INSERT INTO account_events(ts, account_id, event_type, pool, note) VALUES (?, ?, 'quota_refreshed_early', ?, ?)",
                (now, account_id, pool, f"Early reset confirmed ({window_type})"),
            )
            conn.execute(
                """
                INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
                VALUES (?, ?, ?, ?, 1.0, NULL, 'early_reset_confirmed')
                """,
                (now, account_id, pool, window_type),
            )
        return {"ok": True, "resolution": "early_reset", "account_id": account_id, "pool": pool, "window_type": window_type}

    if resolution == "switch_account":
        from core import accounts

        next_id = (target_account_id or "").strip()
        if not next_id:
            acc_list = accounts.list_accounts(conn)
            idx = next((i for i, a in enumerate(acc_list) if a["id"] == account_id), 0)
            next_id = str(acc_list[(idx + 1) % len(acc_list)]["id"]) if acc_list else account_id

        reassigned = 0
        if since_ts:
            cur = conn.execute(
                "UPDATE tasks SET account_id = ? WHERE account_id = ? AND COALESCE(ended_at, started_at) > ?",
                (next_id, account_id, since_ts),
            )
            reassigned = max(0, int(cur.rowcount))
            conn.commit()
        accounts.switch_account(conn, target_account_id=next_id, pool=pool, note="Reconciled post-exhaustion switch")
        return {
            "ok": True,
            "resolution": "switch_account",
            "target_account_id": next_id,
            "reassigned_tasks": reassigned,
        }

    raise ValueError(f"Unsupported resolution: {resolution}")


def compute_live_quota_status(
    conn: sqlite3.Connection,
    accounts_list: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Compute live estimated remaining quota per account, pool, and window (5h / weekly).

    Combines the latest snapshot with USD consumed since that snapshot, using calibrated EWMA
    (own -> plan_tier shared -> conservative fallback) and flags possible early resets.
    """
    snaps = conn.execute(
        """
        SELECT q.*
        FROM quota_snapshots q
        INNER JOIN (
            SELECT account_id, pool, window_type, MAX(id) AS max_id
            FROM quota_snapshots
            GROUP BY account_id, pool, window_type
        ) latest ON q.id = latest.max_id
        """
    ).fetchall()

    snap_map: dict[tuple[str, str, str], dict[str, object]] = {}
    for row in snaps:
        item = dict(row)
        snap_map[(str(item["account_id"]), str(item["pool"]), str(item["window_type"]))] = item

    now_dt = datetime.now(timezone.utc)
    results: list[dict[str, object]] = []
    for acc in accounts_list:
        acc_id = str(acc.get("id") or "")
        acc_label = str(acc.get("label") or acc_id)
        acc_color = str(acc.get("color_token") or "#2A9D8F")
        is_active = bool(acc.get("is_active"))

        windows_out: list[dict[str, object]] = []
        for pool in ("gemini", "claude_gpt"):
            for win in ("5h", "weekly"):
                snap = snap_map.get((acc_id, pool, win))
                burn_rate, burn_src = _resolve_burn_rate(conn, acc_id, pool, win)
                if snap is None:
                    windows_out.append(
                        {
                            "pool": pool,
                            "window_type": win,
                            "calibrated": False,
                            "snapshot_pct": None,
                            "estimated_remaining_pct": None,
                            "usd_since_snapshot": 0.0,
                            "pct_per_usd": round(burn_rate, 4),
                            "burn_source": burn_src,
                            "source": "uncalibrated",
                            "snapshot_ts": None,
                            "reset_time": None,
                            "possible_early_reset": False,
                        }
                    )
                    continue

                snap_ts = str(snap["ts"])
                snap_dt = _parse_iso(snap_ts)
                snap_pct = round(float(snap["remaining_fraction"]) * 100.0, 1)
                source = str(snap.get("source") or "manual_calibration")

                # Natural window roll-over: if > 5h (or > 7d) elapsed since snapshot, treat as reset to 100%
                window_delta = timedelta(days=7) if win == "weekly" else timedelta(hours=5)
                auto_rolled = snap_dt is not None and (now_dt - snap_dt) >= window_delta
                effective_base_pct = 100.0 if auto_rolled else snap_pct
                effective_since_ts = (
                    (now_dt - window_delta).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if auto_rolled
                    else snap_ts
                )

                pool_filter = (
                    "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
                    if pool == "claude_gpt"
                    else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
                )
                spent_row = conn.execute(
                    f"""
                    SELECT
                        COALESCE(SUM(t.usd_equivalent + t.subagent_usd_equivalent), 0.0) AS usd,
                        COUNT(*) AS task_cnt
                    FROM tasks t
                    LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                    WHERE COALESCE(s.is_subagent, 0) = 0
                      AND t.account_id = ?
                      AND COALESCE(t.ended_at, t.started_at) > ?
                      AND {pool_filter}
                    """,
                    (acc_id, effective_since_ts),
                ).fetchone()
                usd_since = round(float(spent_row["usd"]) if spent_row else 0.0, 4)
                tasks_since = int(spent_row["task_cnt"]) if spent_row else 0

                est_rem = round(
                    max(0.0, min(100.0, effective_base_pct - usd_since * burn_rate)), 1
                )
                possible_early_reset = (
                    not auto_rolled and est_rem <= 2.0 and tasks_since > 0
                )

                windows_out.append(
                    {
                        "pool": pool,
                        "window_type": win,
                        "calibrated": True,
                        "snapshot_pct": effective_base_pct,
                        "estimated_remaining_pct": est_rem,
                        "usd_since_snapshot": usd_since,
                        "pct_per_usd": round(burn_rate, 4),
                        "burn_source": burn_src,
                        "source": "window_auto_reset" if auto_rolled else source,
                        "snapshot_ts": snap_ts,
                        "reset_time": snap.get("reset_time"),
                        "possible_early_reset": possible_early_reset,
                    }
                )

        results.append(
            {
                "account_id": acc_id,
                "label": acc_label,
                "color_token": acc_color,
                "is_active": is_active,
                "windows": windows_out,
            }
        )

    return results


def get_calibration_history(
    conn: sqlite3.Connection,
    account_id: str | None = None,
    limit: int = 30,
) -> list[dict[str, object]]:
    """Return chronological quota calibration log enriched with interval tasks, models, USD and EWMA."""
    acc_labels = {
        str(r["id"]): str(r["label"])
        for r in conn.execute("SELECT id, label FROM accounts").fetchall()
    }
    params: list[object] = []
    where = ""
    if account_id:
        where = "WHERE account_id = ?"
        params.append(account_id)

    rows = conn.execute(
        f"""
        SELECT id, ts, account_id, pool, window_type, remaining_fraction, reset_time, source
        FROM quota_snapshots
        {where}
        ORDER BY ts ASC, id ASC
        """,
        params,
    ).fetchall()

    # Track previous snapshot and running EWMA per (account_id, pool, window_type)
    prev_by_key: dict[tuple[str, str, str], dict[str, object]] = {}
    ewma_by_key: dict[tuple[str, str, str], float | None] = {}
    entries: list[dict[str, object]] = []

    for r in rows:
        acc_id = str(r["account_id"])
        pool = str(r["pool"])
        win = str(r["window_type"])
        ts = str(r["ts"])
        rem_pct = round(float(r["remaining_fraction"]) * 100.0, 1)
        key = (acc_id, pool, win)
        prev = prev_by_key.get(key)
        ewma = ewma_by_key.get(key)

        prev_rem_pct: float | None = None
        delta_pct: float | None = None
        is_reset = False
        tasks_in_interval = 0
        interval_usd = 0.0
        interval_tokens = 0
        models_used: list[dict[str, object]] = []
        observed_rate: float | None = None

        if prev is not None:
            prev_ts = str(prev["ts"])
            prev_rem_pct = float(prev["remaining_pct"])
            delta_pct = round(prev_rem_pct - rem_pct, 1)
            is_reset = rem_pct > prev_rem_pct

            pool_filter = (
                "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
                if pool == "claude_gpt"
                else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
            )
            agg = conn.execute(
                f"""
                SELECT
                    COUNT(*) AS c,
                    COALESCE(SUM(t.usd_equivalent), 0.0) AS total_usd,
                    COALESCE(SUM(t.input_tokens + t.output_tokens), 0) AS total_tok
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND t.started_at >= ? AND t.started_at <= ?
                  AND {pool_filter}
                """,
                (acc_id, prev_ts, ts),
            ).fetchone()
            if agg is not None:
                tasks_in_interval = int(agg["c"] or 0)
                interval_usd = round(float(agg["total_usd"] or 0.0), 4)
                interval_tokens = int(agg["total_tok"] or 0)

            m_rows = conn.execute(
                f"""
                SELECT t.model_id, COUNT(*) AS c, ROUND(SUM(t.usd_equivalent), 4) AS usd
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND t.started_at >= ? AND t.started_at <= ?
                  AND {pool_filter}
                GROUP BY t.model_id
                ORDER BY usd DESC
                LIMIT 4
                """,
                (acc_id, prev_ts, ts),
            ).fetchall()
            models_used = [
                {"model_id": str(mr["model_id"]), "tasks": int(mr["c"] or 0), "usd": float(mr["usd"] or 0.0)}
                for mr in m_rows
            ]

            if not is_reset and delta_pct > 0 and interval_usd > 0.001:
                observed_rate = round(delta_pct / interval_usd, 3)
                ewma = (
                    observed_rate
                    if ewma is None
                    else round(_EWMA_ALPHA * observed_rate + (1.0 - _EWMA_ALPHA) * ewma, 3)
                )
                ewma_by_key[key] = ewma

        prev_by_key[key] = {"ts": ts, "remaining_pct": rem_pct}
        entries.append(
            {
                "id": int(r["id"]),
                "ts": ts,
                "account_id": acc_id,
                "account_label": acc_labels.get(acc_id, acc_id),
                "pool": pool,
                "window_type": win,
                "remaining_pct": rem_pct,
                "prev_remaining_pct": prev_rem_pct,
                "delta_pct": delta_pct,
                "is_reset": is_reset,
                "source": str(r["source"] or "manual"),
                "tasks_in_interval": tasks_in_interval,
                "interval_usd": interval_usd,
                "interval_tokens": interval_tokens,
                "models_used": models_used,
                "observed_pct_per_usd": observed_rate,
                "ewma_after_pct_per_usd": round(ewma, 3) if ewma is not None else None,
            }
        )

    entries.reverse()
    return entries[: max(1, int(limit))]
