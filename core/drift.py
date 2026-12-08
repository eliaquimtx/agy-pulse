"""Online Drift Seismograph for agy-pulse (Telemetry Intelligence v2).

Pure Python stdlib + SQLite.
Detects:
1. Silent model quality degradation (lower-sided CUSUM over unbiased quality score).
2. Quota burn-rate calibration drift (two-sided Page-Hinkley over inferred_error_pct).
3. Latency spikes (P90 recent vs 14d baseline ratio >= 2.0x).
"""

from __future__ import annotations

import math
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any


def _percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = (p / 100.0) * (len(s) - 1)
    lo = int(math.floor(idx))
    hi = min(len(s) - 1, int(math.ceil(idx)))
    if lo == hi:
        return s[lo]
    frac = idx - lo
    return s[lo] * (1.0 - frac) + s[hi] * frac


def detect_model_quality_drift(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
    delta: float = 0.08,
    threshold_h: float = 0.45,
) -> list[dict[str, object]]:
    """Run lower-sided CUSUM per model_id over chronological unbiased quality scores."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    try:
        rows = conn.execute(
            """
            SELECT
                LOWER(TRIM(model_id)) AS model_id,
                COALESCE(semantic_correction_flag, 0) AS sem_corr,
                COALESCE(tool_error_count, 0) AS non_tdd_err,
                COALESCE(ended_at, started_at) AS ts
            FROM tasks
            WHERE model_id IS NOT NULL
              AND TRIM(model_id) != ''
              AND COALESCE(ended_at, started_at) >= ?
            ORDER BY COALESCE(ended_at, started_at) ASC, task_seq ASC
            """,
            (cutoff,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    by_model: dict[str, list[float]] = {}
    for r in rows:
        mid = str(r["model_id"] or "")
        if not mid:
            continue
        sem_corr = int(r["sem_corr"] or 0)
        non_tdd = int(r["non_tdd_err"] or 0)
        score = max(0.0, 1.0 - (0.50 if sem_corr > 0 else 0.0) - min(0.45, 0.15 * non_tdd))
        by_model.setdefault(mid, []).append(score)

    drifts: list[dict[str, object]] = []
    for mid, scores in sorted(by_model.items()):
        if len(scores) < 22:
            continue
        baseline = scores[:20]
        mu0 = sum(baseline) / len(baseline)
        s_cusum = 0.0
        max_cusum = 0.0
        for x in scores[20:]:
            s_cusum = max(0.0, s_cusum + (mu0 - x - delta))
            if s_cusum > max_cusum:
                max_cusum = s_cusum
        recent_mean = sum(scores[-10:]) / min(10, len(scores))
        if s_cusum >= threshold_h or max_cusum >= threshold_h:
            status = "drift_detected"
        elif s_cusum >= threshold_h * 0.65:
            status = "watch"
        else:
            continue
        drifts.append(
            {
                "model_id": mid,
                "status": status,
                "baseline_quality": round(mu0, 3),
                "recent_quality": round(recent_mean, 3),
                "cusum_stat": round(s_cusum, 3),
                "sample_count": len(scores),
            }
        )
    return drifts


def detect_quota_burn_drift(
    conn: sqlite3.Connection,
    account_id: str,
    *,
    delta: float = 1.5,
    threshold: float = 8.0,
) -> list[dict[str, object]]:
    """Two-sided Page-Hinkley test over quota_snapshots.inferred_error_pct per (pool, window_type)."""
    try:
        rows = conn.execute(
            """
            SELECT pool, window_type, ts, inferred_error_pct
            FROM quota_snapshots
            WHERE account_id = ?
              AND inferred_error_pct IS NOT NULL
            ORDER BY ts ASC, id ASC
            """,
            (account_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    grouped: dict[tuple[str, str], list[float]] = {}
    for r in rows:
        key = (str(r["pool"] or "gemini"), str(r["window_type"] or "5h"))
        grouped.setdefault(key, []).append(float(r["inferred_error_pct"] or 0.0))

    drifts: list[dict[str, object]] = []
    for (pool, window_type), errs in sorted(grouped.items()):
        if len(errs) < 3:
            continue
        # Two-sided Page-Hinkley around 0% unbiased expectation
        ph_pos = 0.0
        ph_neg = 0.0
        max_ph = 0.0
        for e in errs[-20:]:
            ph_pos = max(0.0, ph_pos + (e - delta))
            ph_neg = max(0.0, ph_neg + (-e - delta))
            max_ph = max(max_ph, ph_pos, ph_neg)
        recent_bias = sum(errs[-3:]) / min(3, len(errs))
        if max_ph >= threshold:
            drifts.append(
                {
                    "pool": pool,
                    "window_type": window_type,
                    "status": "drift_detected",
                    "page_hinkley_stat": round(max_ph, 2),
                    "recent_bias_pct": round(recent_bias, 2),
                    "sample_count": len(errs),
                }
            )
    return drifts


def detect_latency_drift(
    conn: sqlite3.Connection,
    *,
    recent_hours: int = 2,
    baseline_days: int = 14,
    ratio_threshold: float = 2.0,
    min_steps: int = 8,
) -> list[dict[str, object]]:
    """Detect P90 latency spikes (recent_hours vs baseline_days) per model_id."""
    now = datetime.now(timezone.utc)
    recent_cutoff = (now - timedelta(hours=max(1, int(recent_hours)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    base_cutoff = (now - timedelta(days=max(1, int(baseline_days)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        rows = conn.execute(
            """
            SELECT LOWER(TRIM(model_id)) AS model_id, ts, latency_ms
            FROM steps_rollup
            WHERE model_id IS NOT NULL
              AND TRIM(model_id) != ''
              AND latency_ms IS NOT NULL
              AND latency_ms > 0
              AND ts >= ?
            """,
            (base_cutoff,),
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    recent_by_m: dict[str, list[float]] = {}
    base_by_m: dict[str, list[float]] = {}
    for r in rows:
        mid = str(r["model_id"] or "")
        if not mid:
            continue
        lat = float(r["latency_ms"] or 0.0)
        ts = str(r["ts"] or "")
        if ts >= recent_cutoff:
            recent_by_m.setdefault(mid, []).append(lat)
        else:
            base_by_m.setdefault(mid, []).append(lat)

    drifts: list[dict[str, object]] = []
    for mid, rec_vals in sorted(recent_by_m.items()):
        base_vals = base_by_m.get(mid, [])
        if len(rec_vals) < min_steps or len(base_vals) < min_steps:
            continue
        p90_rec = _percentile(rec_vals, 90.0)
        p90_base = max(1.0, _percentile(base_vals, 90.0))
        ratio = p90_rec / p90_base
        if ratio >= ratio_threshold:
            drifts.append(
                {
                    "model_id": mid,
                    "status": "drift_detected",
                    "p90_recent_ms": round(p90_rec, 1),
                    "p90_baseline_ms": round(p90_base, 1),
                    "ratio": round(ratio, 2),
                    "recent_steps": len(rec_vals),
                }
            )
    return drifts


def compute_drift_summary(
    conn: sqlite3.Connection,
    account_id: str,
) -> dict[str, object]:
    """Combine quality CUSUM, quota Page-Hinkley, and P90 latency drift into a single summary."""
    quality_drifts = detect_model_quality_drift(conn)
    quota_drifts = detect_quota_burn_drift(conn, account_id)
    latency_drifts = detect_latency_drift(conn)

    has_drift = any(
        d.get("status") == "drift_detected"
        for d in (*quality_drifts, *quota_drifts, *latency_drifts)
    )
    has_watch = any(
        d.get("status") == "watch"
        for d in (*quality_drifts, *quota_drifts, *latency_drifts)
    )
    if has_drift:
        overall = "drift_detected"
    elif has_watch:
        overall = "watch"
    else:
        overall = "healthy"

    cal_rec = len(quota_drifts) > 0
    cal_reason = ""
    if cal_rec:
        q0 = quota_drifts[0]
        cal_reason = (
            f"Desvio sistemático de calibração em {q0['pool']} ({q0['window_type']}): "
            f"viés recente {q0['recent_bias_pct']:+.1f}% (Page-Hinkley={q0['page_hinkley_stat']})."
        )

    return {
        "overall_status": overall,
        "quality_drifts": quality_drifts,
        "quota_drifts": quota_drifts,
        "latency_drifts": latency_drifts,
        "calibration_recommended": cal_rec,
        "calibration_reason": cal_reason,
    }
