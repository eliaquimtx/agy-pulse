from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

_EWMA_ALPHA = 0.4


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
        row = conn.execute(
            """
            SELECT COALESCE(SUM(usd_equivalent), 0.0) AS total_usd
            FROM tasks
            WHERE account_id = ? AND started_at >= ? AND started_at <= ?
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


def compute_live_quota_status(
    conn: sqlite3.Connection,
    accounts_list: list[dict[str, object]],
) -> list[dict[str, object]]:
    """Compute live estimated remaining quota per account, pool, and window (5h / weekly).

    Combines the latest snapshot (cli_statusline or manual_calibration) with USD consumed
    after that snapshot timestamp, applying calibrated EWMA burn rate (or conservative fallback).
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
                if snap is None:
                    windows_out.append(
                        {
                            "pool": pool,
                            "window_type": win,
                            "calibrated": False,
                            "snapshot_pct": None,
                            "estimated_remaining_pct": None,
                            "usd_since_snapshot": 0.0,
                            "source": "uncalibrated",
                            "snapshot_ts": None,
                            "reset_time": None,
                        }
                    )
                    continue

                snap_ts = str(snap["ts"])
                snap_pct = round(float(snap["remaining_fraction"]) * 100.0, 1)
                source = str(snap.get("source") or "manual_calibration")

                # Sum primary-session USD spent in this pool since snapshot
                pool_filter = (
                    "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
                    if pool == "claude_gpt"
                    else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
                )
                spent_row = conn.execute(
                    f"""
                    SELECT COALESCE(SUM(t.usd_equivalent + t.subagent_usd_equivalent), 0.0) AS usd
                    FROM tasks t
                    LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                    WHERE COALESCE(s.is_subagent, 0) = 0
                      AND t.account_id = ?
                      AND COALESCE(t.ended_at, t.started_at) > ?
                      AND {pool_filter}
                    """,
                    (acc_id, snap_ts),
                ).fetchone()
                usd_since = round(float(spent_row["usd"]) if spent_row else 0.0, 4)

                ewma_rate = _compute_ewma_pct_per_usd(conn, acc_id, pool, win)
                burn_rate = (
                    ewma_rate
                    if ewma_rate is not None and ewma_rate > 0.0
                    else _FALLBACK_PCT_PER_USD.get((pool, win), 0.8)
                )
                est_rem = round(max(0.0, min(100.0, snap_pct - usd_since * burn_rate)), 1)

                windows_out.append(
                    {
                        "pool": pool,
                        "window_type": win,
                        "calibrated": True,
                        "snapshot_pct": snap_pct,
                        "estimated_remaining_pct": est_rem,
                        "usd_since_snapshot": usd_since,
                        "source": source,
                        "snapshot_ts": snap_ts,
                        "reset_time": snap.get("reset_time"),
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
