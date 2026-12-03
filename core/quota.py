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
