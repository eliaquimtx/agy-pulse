from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

from core import pricing, rtk_adapter

_WINDOW_DAYS: dict[str, int] = {
    "24h": 1,
    "1d": 1,
    "7d": 7,
    "30d": 30,
    "90d": 90,
}

_ATTRIBUTION_NOTE = (
    "Os 3 pilares usam bases distintas (modelo de referência, preço sem cache KV e saída bruta "
    "de ferramentas) e são apresentados separadamente para evitar inflação de economia."
)


def _window_cutoff_iso(window: str) -> str | None:
    days = _WINDOW_DAYS.get(str(window or "").lower())
    if days is None:
        return None
    dt = datetime.now(timezone.utc) - timedelta(days=days)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def compute_savings(
    actual_usd: float,
    input_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
    baseline_model_id: str,
    matrix: dict[str, object],
) -> dict[str, float]:
    baseline_spec = pricing.resolve_model(baseline_model_id, matrix)
    baseline_usd = pricing.compute_cost_usd(
        baseline_spec, input_tokens, cache_read_tokens, output_tokens
    )
    savings_usd = baseline_usd - float(actual_usd)
    savings_pct = (savings_usd / baseline_usd * 100.0) if baseline_usd > 0.0 else 0.0
    return {
        "baseline_usd": baseline_usd,
        "savings_usd": savings_usd,
        "savings_pct": savings_pct,
    }


def _weighted_input_price_per_1m(
    task_rows: list[sqlite3.Row],
    matrix: dict[str, object],
) -> float:
    total_tok = 0
    weighted = 0.0
    for r in task_rows:
        spec = pricing.resolve_model(str(r["model_id"] or ""), matrix)
        toks = max(1, int(r["input_tokens"] or 0) + int(r["cache_read_tokens"] or 0))
        total_tok += toks
        weighted += spec.input_per_1m * toks
    if total_tok > 0:
        return weighted / total_tok
    fallback = pricing.resolve_model("gemini-4-neon-low", matrix)
    return float(fallback.input_per_1m)


def compute_three_pillar_savings(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    *,
    window: str = "7d",
    conversation_id: str | None = None,
    project_name: str | None = None,
    rtk_dir: Path | None = None,
) -> dict[str, object]:
    """Decompose savings into 3 independent pillars with zero RTK double-counting."""
    cutoff_iso = _window_cutoff_iso(window)

    t_where = ["1=1"]
    t_params: list[object] = []
    if cutoff_iso is not None and not conversation_id:
        t_where.append("COALESCE(ended_at, started_at) >= ?")
        t_params.append(cutoff_iso)
    if conversation_id:
        t_where.append("conversation_id = ?")
        t_params.append(conversation_id)
    if project_name:
        t_where.append("project_name = ?")
        t_params.append(project_name)

    task_rows = conn.execute(
        f"""
        SELECT model_id, input_tokens, cache_read_tokens, output_tokens,
               usd_equivalent, savings_usd_vs_baseline, cache_miss_events, inference_calls
        FROM tasks
        WHERE {' AND '.join(t_where)}
        """,
        tuple(t_params),
    ).fetchall()

    routing_savings_usd = 0.0
    cache_savings_usd = 0.0
    cache_miss_penalty_usd = 0.0
    total_turns = 0
    for r in task_rows:
        spec = pricing.resolve_model(str(r["model_id"] or ""), matrix)
        routing_savings_usd += float(r["savings_usd_vs_baseline"] or 0.0)
        cache_r = int(r["cache_read_tokens"] or 0)
        inp = int(r["input_tokens"] or 0)
        misses = int(r["cache_miss_events"] or 0)
        total_turns += max(1, int(r["inference_calls"] or 0))
        rate_diff = max(0.0, float(spec.input_per_1m) - float(spec.cached_per_1m))
        cache_savings_usd += cache_r * rate_diff / 1_000_000.0
        if misses > 0 and inp > 0:
            cache_miss_penalty_usd += (inp * 0.25) * rate_diff / 1_000_000.0

    avg_turns = (total_turns / len(task_rows)) if task_rows else 1.0
    carry_mult = 1.0 + 0.10 * (min(avg_turns, 10.0) - 1.0)
    avg_inp_per_1m = _weighted_input_price_per_1m(task_rows, matrix)

    exact_tokens = 0
    est_tokens = 0
    exact_by_opt: dict[str, int] = {}
    est_by_opt: dict[str, int] = {}

    has_te = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tool_events'"
        ).fetchone()
        is not None
    )

    if has_te:
        te_where = ["saved_tokens != 0"]
        te_params: list[object] = []
        if cutoff_iso is not None and not conversation_id:
            te_where.append("ts >= ?")
            te_params.append(cutoff_iso)
        if conversation_id:
            te_where.append("conversation_id = ?")
            te_params.append(conversation_id)
        else:
            # Zero double-counting rule: on global/windowed view, RTK comes solely from rtk/history.db
            te_where.append("optimizer_id != 'rtk'")
        if project_name:
            te_where.append("project_name = ?")
            te_params.append(project_name)

        te_rows = conn.execute(
            f"""
            SELECT optimizer_id, savings_confidence, SUM(saved_tokens) AS net_saved
            FROM tool_events
            WHERE {' AND '.join(te_where)}
            GROUP BY optimizer_id, savings_confidence
            """,
            tuple(te_params),
        ).fetchall()

        for r in te_rows:
            opt = str(r["optimizer_id"] or "other")
            conf = str(r["savings_confidence"] or "none")
            sav = int(r["net_saved"] or 0)
            if conf == "exact":
                exact_tokens += sav
                exact_by_opt[opt] = exact_by_opt.get(opt, 0) + sav
            elif conf == "estimated":
                est_tokens += sav
                est_by_opt[opt] = est_by_opt.get(opt, 0) + sav

    rtk_summary: dict[str, object] | None = None
    if not conversation_id:
        rtk_summary = rtk_adapter.get_rtk_summary(window=window, rtk_dir=rtk_dir)
        if rtk_summary.get("available"):
            rtk_net = int(rtk_summary.get("net_saved_tokens") or 0)
            exact_tokens += rtk_net
            exact_by_opt["rtk"] = exact_by_opt.get("rtk", 0) + rtk_net

    exact_usd = round(exact_tokens * avg_inp_per_1m / 1_000_000.0, 6)
    est_usd = round(est_tokens * avg_inp_per_1m / 1_000_000.0, 6)

    return {
        "window": window,
        "routing_savings_usd": round(routing_savings_usd, 6),
        "cache_savings_usd": round(cache_savings_usd, 6),
        "cache_miss_penalty_usd": round(cache_miss_penalty_usd, 6),
        "optimizers": {
            "exact": {
                "direct_tokens_saved": exact_tokens,
                "direct_usd_equiv": exact_usd,
                "context_carry_usd_est": round(exact_usd * carry_mult, 6),
                "by_optimizer": exact_by_opt,
            },
            "estimated": {
                "direct_tokens_saved": est_tokens,
                "direct_usd_equiv": est_usd,
                "context_carry_usd_est": round(est_usd * carry_mult, 6),
                "by_optimizer": est_by_opt,
            },
            "carry_multiplier": round(carry_mult, 3),
        },
        "rtk_summary": rtk_summary,
        "attribution_note": _ATTRIBUTION_NOTE,
    }


def compute_raw_leakage(
    conn: sqlite3.Connection,
    *,
    window: str = "7d",
    conversation_id: str | None = None,
) -> dict[str, object]:
    """Aggregate avoidable raw tokens where a healthy optimizer was skipped."""
    if (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tool_events'"
        ).fetchone()
        is None
    ):
        return {
            "window": window,
            "total_avoidable_raw_tokens": 0,
            "events_count": 0,
            "by_missed_optimizer": [],
        }

    cutoff_iso = _window_cutoff_iso(window)
    where = ["execution_mode = 'raw'", "avoidable_raw_tokens > 0"]
    params: list[object] = []
    if cutoff_iso is not None and not conversation_id:
        where.append("ts >= ?")
        params.append(cutoff_iso)
    if conversation_id:
        where.append("conversation_id = ?")
        params.append(conversation_id)

    rows = conn.execute(
        f"""
        SELECT missed_optimizer_id, COUNT(*) AS cnt, SUM(avoidable_raw_tokens) AS tot_tok
        FROM tool_events
        WHERE {' AND '.join(where)}
        GROUP BY missed_optimizer_id
        ORDER BY tot_tok DESC
        """,
        tuple(params),
    ).fetchall()

    by_opt = [
        {
            "optimizer_id": str(r["missed_optimizer_id"] or "unknown"),
            "events_count": int(r["cnt"] or 0),
            "avoidable_raw_tokens": int(r["tot_tok"] or 0),
        }
        for r in rows
    ]
    return {
        "window": window,
        "total_avoidable_raw_tokens": sum(int(x["avoidable_raw_tokens"]) for x in by_opt),
        "events_count": sum(int(x["events_count"]) for x in by_opt),
        "by_missed_optimizer": by_opt,
    }


def compute_optimizer_cprt_roi(
    conn: sqlite3.Connection,
    *,
    window: str = "30d",
    min_samples: int = 5,
) -> dict[str, object]:
    """Compare median CPRT and KV-cache hit rate for optimized vs raw-only tasks per category."""
    cutoff_iso = _window_cutoff_iso(window)
    where = ["1=1"]
    params: list[object] = []
    if cutoff_iso is not None:
        where.append("COALESCE(t.ended_at, t.started_at) >= ?")
        params.append(cutoff_iso)

    has_te = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tool_events'"
        ).fetchone()
        is not None
    )

    if has_te:
        sql = f"""
            SELECT
                COALESCE(NULLIF(t.task_category, ''), t.task_archetype, 'other') AS cat,
                t.usd_equivalent,
                t.input_tokens,
                t.cache_read_tokens,
                EXISTS (
                    SELECT 1 FROM tool_events te
                    WHERE te.conversation_id = t.conversation_id
                      AND te.task_seq = t.task_seq
                      AND te.optimizer_id != ''
                      AND te.execution_mode IN ('optimized', 'hook_rewritten')
                ) AS used_optimizer
            FROM tasks t
            WHERE {' AND '.join(where)}
        """
    else:
        sql = f"""
            SELECT
                COALESCE(NULLIF(t.task_category, ''), t.task_archetype, 'other') AS cat,
                t.usd_equivalent,
                t.input_tokens,
                t.cache_read_tokens,
                0 AS used_optimizer
            FROM tasks t
            WHERE {' AND '.join(where)}
        """

    groups: dict[str, dict[str, list[tuple[float, float]]]] = {}
    for r in conn.execute(sql, tuple(params)).fetchall():
        cat = str(r["cat"] or "other")
        usd = float(r["usd_equivalent"] or 0.0)
        inp = int(r["input_tokens"] or 0)
        cr = int(r["cache_read_tokens"] or 0)
        hit = (cr / (inp + cr)) if (inp + cr) > 0 else 0.0
        bucket = "opt" if int(r["used_optimizer"] or 0) > 0 else "raw"
        if cat not in groups:
            groups[cat] = {"opt": [], "raw": []}
        groups[cat][bucket].append((usd, hit))

    categories: list[dict[str, object]] = []
    for cat, buckets in sorted(groups.items()):
        n_opt = len(buckets["opt"])
        n_raw = len(buckets["raw"])
        sufficient = n_opt >= min_samples and n_raw >= min_samples
        if sufficient:
            med_opt = round(median(x[0] for x in buckets["opt"]), 6)
            med_raw = round(median(x[0] for x in buckets["raw"]), 6)
            hit_opt = round(median(x[1] for x in buckets["opt"]), 4)
            hit_raw = round(median(x[1] for x in buckets["raw"]), 4)
            categories.append(
                {
                    "task_category": cat,
                    "sufficient_sample": True,
                    "n_optimized": n_opt,
                    "n_raw": n_raw,
                    "median_cprt_optimized": med_opt,
                    "median_cprt_raw": med_raw,
                    "cprt_delta_usd": round(med_opt - med_raw, 6),
                    "cache_hit_optimized": hit_opt,
                    "cache_hit_raw": hit_raw,
                    "cache_hit_delta": round(hit_opt - hit_raw, 4),
                }
            )
        else:
            categories.append(
                {
                    "task_category": cat,
                    "sufficient_sample": False,
                    "n_optimized": n_opt,
                    "n_raw": n_raw,
                    "label": f"Amostra insuficiente ({min(n_opt, n_raw)}/{min_samples})",
                }
            )

    return {
        "window": window,
        "min_samples": min_samples,
        "categories": categories,
    }
