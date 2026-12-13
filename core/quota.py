from __future__ import annotations

import json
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


_RESET_REL_TOKEN_RE = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(d(?:ias?|ays?)?|h(?:oras?|rs?)?|m(?:in(?:utos?|s)?)?)",
    re.IGNORECASE,
)
_RESET_DATE_TIME_RE = re.compile(
    r"^(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\s+(\d{1,2}):(\d{2})$"
)
_RESET_CLOCK_RE = re.compile(r"^(\d{1,2}):(\d{2})$")


def parse_reset_input(
    raw: str | None,
    *,
    now_dt: datetime | None = None,
    tz_offset_hours: int = -3,
) -> str | None:
    """Parse flexible reset input into UTC ISO-8601.

    Supports:
    - ISO-8601 timestamps (e.g. '2026-12-06T22:00:00Z')
    - Relative durations (e.g. '4h30', '4h 30m', '5d 12h', '45m', '2d')
    - Local clock time in SP (UTC-3) (e.g. '19:30' -> today or tomorrow)
    - Local date + time in SP (e.g. '13/12 09:00')
    """
    if not raw or not str(raw).strip():
        return None
    text = str(raw).strip()
    iso_dt = _parse_iso(text)
    if iso_dt is not None:
        return iso_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    base_utc = now_dt or datetime.now(timezone.utc)
    local_tz = timezone(timedelta(hours=tz_offset_hours))

    # DD/MM[/YYYY] HH:MM
    m_dt = _RESET_DATE_TIME_RE.match(text)
    if m_dt:
        day, month, yr_s, hh, mm = m_dt.groups()
        base_local = base_utc.astimezone(local_tz)
        year = base_local.year
        if yr_s:
            year = int(yr_s) + (2000 if len(yr_s) == 2 else 0)
        try:
            cand = datetime(year, int(month), int(day), int(hh), int(mm), tzinfo=local_tz)
            if not yr_s and cand < base_local - timedelta(hours=1):
                cand = datetime(year + 1, int(month), int(day), int(hh), int(mm), tzinfo=local_tz)
            return cand.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            return None

    # HH:MM (today or next day if already passed)
    m_clk = _RESET_CLOCK_RE.match(text)
    if m_clk:
        hh, mm = int(m_clk.group(1)), int(m_clk.group(2))
        if 0 <= hh <= 23 and 0 <= mm <= 59:
            base_local = base_utc.astimezone(local_tz)
            cand = base_local.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if cand <= base_local:
                cand += timedelta(days=1)
            return cand.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        return None

    # Relative duration: '4h30', '4h 30m', '5d 12h', '45m', '3h'
    compact = re.sub(r"\b(\d+)\s*h\s*(\d{1,2})\b(?!\s*[dhm])", r"\1h \2m", text, flags=re.IGNORECASE)
    matches = _RESET_REL_TOKEN_RE.findall(compact)
    if matches:
        total_sec = 0.0
        for num_s, unit in matches:
            val = float(num_s.replace(",", "."))
            u = unit.lower()[0]
            if u == "d":
                total_sec += val * 86400.0
            elif u == "h":
                total_sec += val * 3600.0
            elif u == "m":
                total_sec += val * 60.0
        if total_sec > 0:
            return (base_utc + timedelta(seconds=total_sec)).strftime("%Y-%m-%dT%H:%M:%SZ")

    return None


def _first_spend_ts_since(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    since_ts: str,
    *,
    until_ts: str | None = None,
) -> str | None:
    """Return the earliest timestamp of real consumption (tasks or steps_rollup) for (account, pool) since since_ts."""
    candidates: list[str] = []
    task_pool_expr = _pool_sql_expr("t")
    t_upper = "AND COALESCE(t.ended_at, t.started_at) <= ?" if until_ts else ""
    t_params: list[object] = [account_id, since_ts]
    if until_ts:
        t_params.append(until_ts)
    t_params.append(pool)
    t_row = conn.execute(
        f"""
        SELECT MIN(t.started_at) AS first_ts
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND t.account_id = ?
          AND COALESCE(t.ended_at, t.started_at) > ?
          {t_upper}
          AND {task_pool_expr} = ?
          AND (COALESCE(t.usd_equivalent, 0.0) + COALESCE(t.subagent_usd_equivalent, 0.0) > 0.0 OR COALESCE(t.output_tokens, 0) > 0)
        """,
        tuple(t_params),
    ).fetchone()
    if t_row and t_row["first_ts"]:
        candidates.append(str(t_row["first_ts"]))

    try:
        step_pool_expr = _pool_sql_expr("sr", has_pool_col=True)
        s_upper = "AND sr.ts <= ?" if until_ts else ""
        s_params: list[object] = [account_id, since_ts]
        if until_ts:
            s_params.append(until_ts)
        s_params.append(pool)
        s_row = conn.execute(
            f"""
            SELECT MIN(sr.ts) AS first_ts
            FROM steps_rollup sr
            LEFT JOIN sessions s ON s.conversation_id = sr.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND sr.account_id = ?
              AND sr.ts > ?
              {s_upper}
              AND {step_pool_expr} = ?
              AND COALESCE(sr.step_usd, 0.0) > 0.0
            """,
            tuple(s_params),
        ).fetchone()
        if s_row and s_row["first_ts"]:
            candidates.append(str(s_row["first_ts"]))
    except sqlite3.OperationalError:
        pass

    return min(candidates) if candidates else None


def update_latest_reset_time(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    window_type: str,
    reset_time: str | None,
    *,
    ts: str | None = None,
) -> dict[str, object]:
    """Update only reset_time on the latest snapshot for (account_id, pool, window_type) without adding noise to EWMA."""
    now_iso = ts or _utc_now_iso()
    now_dt = _parse_iso(now_iso) or datetime.now(timezone.utc)
    parsed_reset = parse_reset_input(reset_time, now_dt=now_dt) if reset_time else None

    row = conn.execute(
        """
        SELECT id, ts, remaining_fraction, source
        FROM quota_snapshots
        WHERE account_id = ? AND pool = ? AND window_type = ?
        ORDER BY ts DESC, id DESC LIMIT 1
        """,
        (account_id, pool, window_type),
    ).fetchone()

    if row is None:
        return record_snapshot(
            conn,
            account_id=account_id,
            pool=pool,
            window_type=window_type,
            remaining_fraction=1.0,
            source="manual",
            reset_time=parsed_reset,
            ts=now_iso,
        )

    conn.execute(
        "UPDATE quota_snapshots SET reset_time = ? WHERE id = ?",
        (parsed_reset, int(row["id"])),
    )
    conn.commit()
    return {
        "id": int(row["id"]),
        "ts": str(row["ts"]),
        "account_id": account_id,
        "pool": pool,
        "window_type": window_type,
        "remaining_fraction": float(row["remaining_fraction"]),
        "reset_time": parsed_reset,
        "source": str(row["source"]),
        "reset_only_updated": True,
    }


def score_inference_accuracy(
    real_pct: float,
    inferred_pct: float | None,
    rate_before: float | None = None,
    rate_after: float | None = None,
    *,
    is_reset: bool = False,
    usd_since: float = 0.0,
    models_used: list[str] | None = None,
    pool: str = "gemini",
    window_type: str = "5h",
) -> dict[str, object] | None:
    """Evaluate how accurate the prior algorithm inference was when a manual snapshot is recorded.

    Returns a structured score (0-100), grade, bias direction, and a concrete Portuguese tooltip
    explaining how the discrepancy adjusts EWMA, per-model Ridge burn rates, and BwK pacing.
    """
    if is_reset:
        return {
            "grade": "reset",
            "label": "Reset",
            "score": None,
            "tone": "subtle",
            "inferred_pct": inferred_pct,
            "real_pct": round(float(real_pct), 1),
            "error_pct": None,
            "abs_error_pct": None,
            "bias_direction": "reset",
            "rate_before": round(float(rate_before), 3) if rate_before is not None else None,
            "rate_after": round(float(rate_after), 3) if rate_after is not None else None,
            "rate_delta_pct": None,
            "auto_adjusted": False,
            "short_summary": "Reset de janela detectado — inferência anterior não penalizada.",
            "impact_tooltip": (
                "Reset de cota detectado (valor real maior que o registro anterior). "
                "O intervalo não altera a taxa EWMA nem penaliza a precisão das inferências."
            ),
        }

    if inferred_pct is None:
        return None

    real_r = round(float(real_pct), 1)
    inf_r = round(float(inferred_pct), 1)
    err = round(real_r - inf_r, 1)
    abs_err = round(abs(err), 1)

    if abs_err <= 1.0:
        grade = "excellent"
        label = "Precisa"
        tone = "ok"
        score = int(round(100 - abs_err * 5.0))
    elif abs_err <= 2.5:
        grade = "good"
        label = "Boa"
        tone = "ok"
        score = int(round(94 - (abs_err - 1.0) * 9.3))
    elif abs_err <= 5.0:
        grade = "fair"
        label = "Desvio moderado"
        tone = "warn"
        score = int(round(79 - (abs_err - 2.5) * 9.6))
    else:
        grade = "poor"
        label = "Desvio alto"
        tone = "danger"
        score = max(10, int(round(55 - (abs_err - 5.0) * 3.0)))

    if abs_err < 0.5:
        bias_direction = "aligned"
        bias_desc = "em linha com o real"
    elif err > 0:
        bias_direction = "conservative"
        bias_desc = "algoritmo conservador (estimou gasto maior que o real)"
    else:
        bias_direction = "optimistic"
        bias_desc = "algoritmo otimista (subestimou o gasto real)"

    rb = round(float(rate_before), 3) if rate_before is not None else None
    ra = round(float(rate_after), 3) if rate_after is not None else None
    rate_delta_pct: float | None = None
    if rb is not None and ra is not None and rb > 0.001:
        rate_delta_pct = round(((ra - rb) / rb) * 100.0, 1)

    auto_adj = abs_err >= 1.5 and (rb is None or ra is None or rb != ra)
    sign = "+" if err > 0 else ""
    pool_lbl = "Claude/GPT" if pool == "claude_gpt" else "Gemini"
    win_lbl = "5h" if window_type == "5h" else "Semanal"

    real_disp = f"{int(round(real_r))}" if abs(real_r - round(real_r)) < 0.05 else f"{real_r:.1f}"
    parts: list[str] = [
        f"Avaliação ({pool_lbl} · {win_lbl}): {label} ({score}/100).",
        f"Inferido: {inf_r:.1f}% vs. Real: {real_disp}% (Δ {sign}{err:.1f} pp — {bias_desc}).",
    ]

    if rb is not None and ra is not None:
        if abs(ra - rb) >= 0.005:
            direction_verb = "sobe" if ra > rb else "cai"
            pct_str = f" ({'+' if (rate_delta_pct or 0) > 0 else ''}{rate_delta_pct:.1f}%)" if rate_delta_pct is not None else ""
            parts.append(f"Taxa EWMA {direction_verb}: {rb:.2f} → {ra:.2f}%/USD{pct_str}.")
        else:
            parts.append(f"Taxa EWMA mantida em {ra:.2f}%/USD.")

    if abs_err >= 1.5:
        if models_used:
            m_str = ", ".join(models_used[:3])
            parts.append(
                f"Impacto: alpha adaptativo acelerado e regressão Ridge repondera {m_str}."
            )
        else:
            parts.append("Impacto: alpha adaptativo acelerado para convergir à queima real.")
        if err < 0:
            parts.append(
                "No recomendador (BwK): aumenta o peso da cota nas próximas recomendações, favorecendo modelos econômicos mais cedo."
            )
        else:
            parts.append(
                "No recomendador (BwK): alivia a pressão de cota, liberando modelos mais capazes quando compensar."
            )
    else:
        parts.append(
            "Impacto: erro dentro da margem de arredondamento (±1.5 pp); taxa e pressão do BwK permanecem estáveis."
        )

    short_summary = f"{label} ({score}/100) · Inf. {inf_r:.1f}% vs Real {real_disp}% ({sign}{err:.1f} pp)"
    return {
        "pool": pool,
        "window_type": window_type,
        "grade": grade,
        "label": label,
        "score": score,
        "tone": tone,
        "inferred_pct": inf_r,
        "real_pct": real_r,
        "error_pct": err,
        "abs_error_pct": abs_err,
        "bias_direction": bias_direction,
        "rate_before": rb,
        "rate_after": ra,
        "rate_delta_pct": rate_delta_pct,
        "auto_adjusted": auto_adj,
        "usd_since": round(float(usd_since), 4),
        "short_summary": short_summary,
        "impact_tooltip": " ".join(parts),
    }


def compute_inference_accuracy_summary(
    history: list[dict[str, object]],
) -> dict[str, object]:
    """Summarize automatic inference evaluations across closed manual calibration records."""
    evaluated: list[dict[str, object]] = []
    live_pending_count = 0
    for item in history:
        if item.get("is_live_inference"):
            live_pending_count += 1
            continue
        ev = item.get("inference_eval")
        if isinstance(ev, dict) and ev.get("score") is not None and ev.get("abs_error_pct") is not None:
            evaluated.append(
                {
                    "snapshot_id": item.get("id"),
                    "ts": item.get("ts"),
                    "account_id": item.get("account_id"),
                    "account_label": item.get("account_label"),
                    "pool": item.get("pool"),
                    "window_type": item.get("window_type"),
                    **ev,
                }
            )

    if not evaluated:
        return {
            "evaluated_count": 0,
            "mae_pct": None,
            "avg_score": None,
            "good_rate_pct": None,
            "live_pending_count": live_pending_count,
            "last_eval": None,
        }

    abs_errs = [float(x["abs_error_pct"]) for x in evaluated]
    scores = [int(x["score"]) for x in evaluated]
    good_cnt = sum(1 for x in evaluated if str(x.get("grade")) in ("excellent", "good"))
    return {
        "evaluated_count": len(evaluated),
        "mae_pct": round(sum(abs_errs) / len(abs_errs), 2),
        "avg_score": int(round(sum(scores) / len(scores))),
        "good_rate_pct": int(round((good_cnt / len(evaluated)) * 100.0)),
        "live_pending_count": live_pending_count,
        "last_eval": evaluated[0],
    }


def _has_snapshot_inference_cols(conn: sqlite3.Connection) -> bool:
    cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(quota_snapshots)").fetchall()}
    return "inferred_remaining_fraction" in cols and "auto_adjusted" in cols


import weakref as _weakref

_CONN_CACHE: dict[tuple[object, ...], object] = {}
_CONN_CACHE_MAX = 1024
_CONN_DB_FILE_CACHE: dict[int, tuple[object, str]] = {}


def _conn_cache_key(conn: sqlite3.Connection, tag: str, *parts: object) -> tuple[object, ...]:
    cid = id(conn)
    cached_meta = _CONN_DB_FILE_CACHE.get(cid)
    if cached_meta is not None and cached_meta[0]() is conn:
        db_file = cached_meta[1]
    else:
        try:
            row = conn.execute("PRAGMA database_list").fetchone()
            db_file = str(row[2]) if row is not None and len(row) > 2 else ""
        except sqlite3.OperationalError:
            db_file = ""
        if len(_CONN_DB_FILE_CACHE) > 64:
            _CONN_DB_FILE_CACHE.clear()
        try:
            _CONN_DB_FILE_CACHE[cid] = (_weakref.ref(conn), db_file)
        except TypeError:
            pass
    try:
        dv_row = conn.execute("PRAGMA data_version").fetchone()
        data_version = int(dv_row[0]) if dv_row is not None else 0
    except sqlite3.OperationalError:
        data_version = 0
    return (cid, db_file, conn.total_changes, data_version, tag, *parts)


def _conn_cache_get(key: tuple[object, ...]) -> tuple[bool, object]:
    if key in _CONN_CACHE:
        return True, _CONN_CACHE[key]
    return False, None


def _conn_cache_set(key: tuple[object, ...], val: object) -> None:
    if len(_CONN_CACHE) >= _CONN_CACHE_MAX:
        _CONN_CACHE.clear()
    _CONN_CACHE[key] = val


def _has_steps_pricing_cols(conn: sqlite3.Connection) -> bool:
    ck = _conn_cache_key(conn, "has_steps_pricing_cols")
    hit, val = _conn_cache_get(ck)
    if hit:
        return bool(val)
    try:
        cols = {str(r["name"]) for r in conn.execute("PRAGMA table_info(steps_rollup)").fetchall()}
        res = "step_usd" in cols and "pool" in cols
    except sqlite3.OperationalError:
        res = False
    _conn_cache_set(ck, res)
    return res


def _pool_sql_expr(alias: str, has_pool_col: bool = False) -> str:
    if has_pool_col:
        return (
            f"CASE WHEN COALESCE({alias}.pool, '') != '' THEN LOWER(TRIM({alias}.pool)) "
            f"WHEN LOWER({alias}.model_id) LIKE '%claude%' OR LOWER({alias}.model_id) LIKE '%gpt%' THEN 'claude_gpt' "
            f"ELSE 'gemini' END"
        )
    return (
        f"CASE WHEN LOWER({alias}.model_id) LIKE '%claude%' OR LOWER({alias}.model_id) LIKE '%gpt%' "
        f"THEN 'claude_gpt' ELSE 'gemini' END"
    )


def _query_interval_features(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    since_ts: str,
    until_ts: str | None = None,
) -> dict[str, object]:
    """Extract multi-factor spend features in (since_ts, until_ts] separating <=200k vs >200k context,
    output tokens (MTok), call count, and subagent spend."""
    has_step_cols = _has_steps_pricing_cols(conn)
    by_model_le200k: dict[str, float] = {}
    by_model_gt200k: dict[str, float] = {}
    subagent_usd = 0.0
    output_tokens_sum = 0.0
    call_count = 0
    last_ts_seen: str | None = None

    def _bump_ts(lts: str | None) -> None:
        nonlocal last_ts_seen
        if lts and (last_ts_seen is None or lts > last_ts_seen):
            last_ts_seen = lts

    if has_step_cols:
        step_pool_expr = _pool_sql_expr("sr", has_pool_col=True)
        step_params: list[object] = [account_id, since_ts]
        step_upper = ""
        if until_ts:
            step_upper = "AND sr.ts <= ?"
            step_params.append(until_ts)
        step_params.append(pool)
        try:
            s_rows = conn.execute(
                f"""
                SELECT
                    LOWER(TRIM(sr.model_id)) AS mid,
                    COUNT(*) AS step_cnt,
                    COALESCE(SUM(CASE WHEN COALESCE(sr.context_tokens, 0) > 200000 THEN sr.step_usd ELSE 0.0 END), 0.0) AS usd_gt200k,
                    COALESCE(SUM(CASE WHEN COALESCE(sr.context_tokens, 0) <= 200000 THEN sr.step_usd ELSE 0.0 END), 0.0) AS usd_le200k,
                    COALESCE(SUM(COALESCE(sr.output_tokens, 0)), 0) AS out_tok,
                    MAX(sr.ts) AS last_ts
                FROM steps_rollup sr
                LEFT JOIN tasks t
                    ON t.conversation_id = sr.conversation_id AND t.task_seq = sr.task_seq
                LEFT JOIN sessions s
                    ON s.conversation_id = sr.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND COALESCE(NULLIF(sr.account_id, ''), t.account_id, s.account_id, 'acc-1') = ?
                  AND sr.ts > ?
                  {step_upper}
                  AND ({step_pool_expr}) = ?
                  AND sr.step_usd > 0.0
                GROUP BY LOWER(TRIM(sr.model_id))
                """,
                step_params,
            ).fetchall()
            for r in s_rows:
                mid = str(r["mid"] or "")
                u_gt = float(r["usd_gt200k"] or 0.0)
                u_le = float(r["usd_le200k"] or 0.0)
                if mid:
                    if u_le > 0.0:
                        by_model_le200k[mid] = by_model_le200k.get(mid, 0.0) + u_le
                    if u_gt > 0.0:
                        by_model_gt200k[mid] = by_model_gt200k.get(mid, 0.0) + u_gt
                output_tokens_sum += float(r["out_tok"] or 0.0)
                call_count += int(r["step_cnt"] or 0)
                _bump_ts(str(r["last_ts"] or "") or None)

            sub_params: list[object] = [account_id, since_ts]
            sub_upper = ""
            if until_ts:
                sub_upper = "AND COALESCE(t.ended_at, t.started_at) <= ?"
                sub_params.append(until_ts)
            task_pool_expr = _pool_sql_expr("t", has_pool_col=False)
            sub_rows = conn.execute(
                f"""
                SELECT
                    LOWER(TRIM(t.model_id)) AS mid,
                    COALESCE(t.subagent_usd_equivalent, 0.0) AS sub_usd,
                    COALESCE(t.input_tokens, 0) + COALESCE(t.cache_read_tokens, 0) AS ctx_tok,
                    t.extra_json AS extra_json,
                    ({task_pool_expr}) AS task_pool,
                    COALESCE(t.ended_at, t.started_at) AS last_ts
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND COALESCE(t.ended_at, t.started_at) > ?
                  {sub_upper}
                  AND COALESCE(t.subagent_usd_equivalent, 0.0) > 0.0
                  AND EXISTS (
                      SELECT 1 FROM steps_rollup sr
                      WHERE sr.conversation_id = t.conversation_id
                        AND sr.task_seq = t.task_seq
                        AND sr.step_usd > 0.0
                  )
                """,
                sub_params,
            ).fetchall()
            for r in sub_rows:
                u = 0.0
                used_pool_map = False
                raw_ex = r["extra_json"]
                if raw_ex:
                    try:
                        parsed_ex = json.loads(str(raw_ex))
                        if isinstance(parsed_ex, dict):
                            by_pool = parsed_ex.get("subagent_usd_by_pool")
                            if isinstance(by_pool, dict) and by_pool:
                                used_pool_map = True
                                u = float(by_pool.get(pool) or 0.0)
                    except (json.JSONDecodeError, TypeError, ValueError):
                        pass
                if not used_pool_map and str(r["task_pool"] or "") == pool:
                    u = float(r["sub_usd"] or 0.0)
                if u > 0.0:
                    subagent_usd += u
                    mid = str(r["mid"] or "")
                    if mid:
                        if int(r["ctx_tok"] or 0) > 200_000:
                            by_model_gt200k[mid] = by_model_gt200k.get(mid, 0.0) + u
                        else:
                            by_model_le200k[mid] = by_model_le200k.get(mid, 0.0) + u
                    _bump_ts(str(r["last_ts"] or "") or None)
        except sqlite3.OperationalError:
            has_step_cols = False

    # Fallback: task-level attribution for tasks WITHOUT priced steps_rollup rows
    task_pool_expr = _pool_sql_expr("t", has_pool_col=False)
    t_params: list[object] = [account_id, since_ts]
    t_upper = ""
    if until_ts:
        t_upper = "AND COALESCE(t.ended_at, t.started_at) <= ?"
        t_params.append(until_ts)
    t_params.append(pool)
    no_priced_steps_clause = (
        """
        AND NOT EXISTS (
            SELECT 1 FROM steps_rollup sr
            WHERE sr.conversation_id = t.conversation_id
              AND sr.task_seq = t.task_seq
              AND sr.step_usd > 0.0
        )
        """
        if has_step_cols
        else ""
    )
    t_rows = conn.execute(
        f"""
        SELECT
            LOWER(TRIM(t.model_id)) AS mid,
            COUNT(*) AS task_cnt,
            COALESCE(SUM(CASE WHEN (COALESCE(t.input_tokens, 0) + COALESCE(t.cache_read_tokens, 0)) > 200000 THEN t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0) ELSE 0.0 END), 0.0) AS usd_gt200k,
            COALESCE(SUM(CASE WHEN (COALESCE(t.input_tokens, 0) + COALESCE(t.cache_read_tokens, 0)) <= 200000 THEN t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0) ELSE 0.0 END), 0.0) AS usd_le200k,
            COALESCE(SUM(COALESCE(t.subagent_usd_equivalent, 0.0)), 0.0) AS sub_usd,
            COALESCE(SUM(COALESCE(t.output_tokens, 0)), 0) AS out_tok,
            MAX(COALESCE(t.ended_at, t.started_at)) AS last_ts
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND t.account_id = ?
          AND COALESCE(t.ended_at, t.started_at) > ?
          {t_upper}
          AND ({task_pool_expr}) = ?
          {no_priced_steps_clause}
        GROUP BY LOWER(TRIM(t.model_id))
        """,
        t_params,
    ).fetchall()
    for r in t_rows:
        mid = str(r["mid"] or "")
        u_gt = float(r["usd_gt200k"] or 0.0)
        u_le = float(r["usd_le200k"] or 0.0)
        if mid:
            if u_le > 0.0:
                by_model_le200k[mid] = by_model_le200k.get(mid, 0.0) + u_le
            if u_gt > 0.0:
                by_model_gt200k[mid] = by_model_gt200k.get(mid, 0.0) + u_gt
        subagent_usd += float(r["sub_usd"] or 0.0)
        output_tokens_sum += float(r["out_tok"] or 0.0)
        call_count += int(r["task_cnt"] or 0)
        _bump_ts(str(r["last_ts"] or "") or None)

    return {
        "by_model_usd_le200k": by_model_le200k,
        "by_model_usd_gt200k": by_model_gt200k,
        "subagent_usd": round(subagent_usd, 6),
        "output_mtok": round(output_tokens_sum / 1_000_000.0, 6),
        "call_count": call_count,
        "last_ts": last_ts_seen,
    }


def _query_interval_spend_by_model(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    since_ts: str,
    until_ts: str | None = None,
) -> tuple[dict[str, dict[str, object]], str | None]:
    """Compute per-model USD spend in (since_ts, until_ts] using step-level timestamps when available.

    Eliminates boundary straddling on long-running/concurrent tasks and enables exact cross-pool
    attribution for Orchestrators (e.g., Claude Planner + Gemini Executor inside the same task).
    Falls back cleanly to task-level attribution for tasks that have no steps_rollup rows.
    """
    has_step_cols = _has_steps_pricing_cols(conn)
    by_model: dict[str, dict[str, object]] = {}
    last_ts_seen: str | None = None

    def _accum(mid: str, usd: float, task_cnt: int, lts: str | None) -> None:
        nonlocal last_ts_seen
        if lts and (last_ts_seen is None or lts > last_ts_seen):
            last_ts_seen = lts
        if not mid and usd <= 0.0:
            return
        entry = by_model.setdefault(mid, {"usd": 0.0, "tasks": 0, "steps": 0})
        entry["usd"] = float(entry["usd"]) + usd
        entry["tasks"] = int(entry["tasks"]) + task_cnt

    # 1) Step-level attribution from steps_rollup (exact step timestamp & model pool)
    if has_step_cols:
        step_pool_expr = _pool_sql_expr("sr", has_pool_col=True)
        step_params: list[object] = [account_id, since_ts]
        step_upper = ""
        if until_ts:
            step_upper = "AND sr.ts <= ?"
            step_params.append(until_ts)
        step_params.append(pool)

        try:
            s_rows = conn.execute(
                f"""
                SELECT
                    LOWER(TRIM(sr.model_id)) AS mid,
                    COUNT(DISTINCT sr.conversation_id || ':' || sr.task_seq) AS task_cnt,
                    COUNT(*) AS step_cnt,
                    COALESCE(SUM(sr.step_usd), 0.0) AS usd,
                    MAX(sr.ts) AS last_ts
                FROM steps_rollup sr
                LEFT JOIN tasks t
                    ON t.conversation_id = sr.conversation_id AND t.task_seq = sr.task_seq
                LEFT JOIN sessions s
                    ON s.conversation_id = sr.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND COALESCE(NULLIF(sr.account_id, ''), t.account_id, s.account_id, 'acc-1') = ?
                  AND sr.ts > ?
                  {step_upper}
                  AND ({step_pool_expr}) = ?
                  AND sr.step_usd > 0.0
                GROUP BY LOWER(TRIM(sr.model_id))
                """,
                step_params,
            ).fetchall()
            for r in s_rows:
                mid = str(r["mid"] or "")
                u = float(r["usd"] or 0.0)
                tc = int(r["task_cnt"] or 0)
                sc = int(r["step_cnt"] or 0)
                lts = str(r["last_ts"] or "")
                _accum(mid, u, tc, lts or None)
                if mid in by_model:
                    by_model[mid]["steps"] = int(by_model[mid]["steps"]) + sc

            # Also include subagent_usd_equivalent for tasks that had priced steps in this interval.
            # O QUE FAZ: Atribui gasto de subagente ao pool real do filho via extra_json.subagent_usd_by_pool (fallback ao pool do pai em registros legados).
            sub_params: list[object] = [account_id, since_ts]
            sub_upper = ""
            if until_ts:
                sub_upper = "AND COALESCE(t.ended_at, t.started_at) <= ?"
                sub_params.append(until_ts)
            task_pool_expr = _pool_sql_expr("t", has_pool_col=False)
            sub_rows = conn.execute(
                f"""
                SELECT
                    LOWER(TRIM(t.model_id)) AS mid,
                    COALESCE(t.subagent_usd_equivalent, 0.0) AS sub_usd,
                    t.extra_json AS extra_json,
                    ({task_pool_expr}) AS task_pool,
                    COALESCE(t.ended_at, t.started_at) AS last_ts
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND COALESCE(t.ended_at, t.started_at) > ?
                  {sub_upper}
                  AND COALESCE(t.subagent_usd_equivalent, 0.0) > 0.0
                  AND EXISTS (
                      SELECT 1 FROM steps_rollup sr
                      WHERE sr.conversation_id = t.conversation_id
                        AND sr.task_seq = t.task_seq
                        AND sr.step_usd > 0.0
                  )
                """,
                sub_params,
            ).fetchall()
            for r in sub_rows:
                u = 0.0
                used_pool_map = False
                raw_ex = r["extra_json"]
                if raw_ex:
                    try:
                        parsed_ex = json.loads(str(raw_ex))
                        if isinstance(parsed_ex, dict):
                            by_pool = parsed_ex.get("subagent_usd_by_pool")
                            if isinstance(by_pool, dict) and by_pool:
                                used_pool_map = True
                                u = float(by_pool.get(pool) or 0.0)
                    except (json.JSONDecodeError, TypeError, ValueError):
                        pass
                if not used_pool_map and str(r["task_pool"] or "") == pool:
                    u = float(r["sub_usd"] or 0.0)
                if u > 0.0:
                    _accum(str(r["mid"] or ""), u, 0, str(r["last_ts"] or "") or None)
        except sqlite3.OperationalError:
            has_step_cols = False

    # 2) Fallback: task-level attribution for tasks WITHOUT priced steps_rollup rows
    # (preserves 100% compatibility with historical rows before backfill & unit tests)
    task_pool_expr = _pool_sql_expr("t", has_pool_col=False)
    t_params: list[object] = [account_id, since_ts]
    t_upper = ""
    if until_ts:
        t_upper = "AND COALESCE(t.ended_at, t.started_at) <= ?"
        t_params.append(until_ts)
    t_params.append(pool)
    no_priced_steps_clause = (
        """
        AND NOT EXISTS (
            SELECT 1 FROM steps_rollup sr
            WHERE sr.conversation_id = t.conversation_id
              AND sr.task_seq = t.task_seq
              AND sr.step_usd > 0.0
        )
        """
        if has_step_cols
        else ""
    )
    t_rows = conn.execute(
        f"""
        SELECT
            LOWER(TRIM(t.model_id)) AS mid,
            COUNT(*) AS task_cnt,
            COALESCE(SUM(t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0)), 0.0) AS usd,
            MAX(COALESCE(t.ended_at, t.started_at)) AS last_ts
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND t.account_id = ?
          AND COALESCE(t.ended_at, t.started_at) > ?
          {t_upper}
          AND ({task_pool_expr}) = ?
          {no_priced_steps_clause}
        GROUP BY LOWER(TRIM(t.model_id))
        """,
        t_params,
    ).fetchall()
    for r in t_rows:
        _accum(
            str(r["mid"] or ""),
            float(r["usd"] or 0.0),
            int(r["task_cnt"] or 0),
            str(r["last_ts"] or "") or None,
        )

    return by_model, last_ts_seen


def _estimate_window_consumption(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    window_type: str,
    since_ts: str,
    until_ts: str | None = None,
) -> dict[str, object]:
    """Compute USD spent and inferred % drop since a snapshot using step-level per-model rates."""
    by_model, last_task_ts = _query_interval_spend_by_model(
        conn, account_id, pool, since_ts, until_ts=until_ts
    )

    pool_rate, pool_src = _resolve_burn_rate(conn, account_id, pool, window_type)
    model_rates = estimate_model_burn_rates(conn, account_id, pool, window_type)

    total_usd = 0.0
    total_tasks = 0
    est_drop_pct = 0.0
    used_model_rate = False
    for mid, info in by_model.items():
        u = float(info.get("usd") or 0.0)
        c = int(info.get("tasks") or 0)
        total_usd += u
        total_tasks += c
        if mid in model_rates and model_rates[mid].get("source") == "calibrated_model":
            r_rate = float(model_rates[mid]["rate"])
            used_model_rate = True
        else:
            r_rate = pool_rate
        est_drop_pct += u * r_rate

    eff_rate = (est_drop_pct / total_usd) if total_usd > 0.001 else pool_rate
    eff_src = "calibrated_model" if used_model_rate else pool_src
    return {
        "usd": round(total_usd, 4),
        "tasks": total_tasks,
        "est_drop_pct": est_drop_pct,
        "effective_rate": round(eff_rate, 4),
        "pool_rate": round(pool_rate, 4),
        "burn_source": eff_src,
        "last_task_ts": last_task_ts,
    }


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
    snap_dt_parsed = _parse_iso(snap_ts) or datetime.now(timezone.utc)
    clamped = max(0.0, min(1.0, float(remaining_fraction)))
    real_pct = round(clamped * 100.0, 1)
    effective_reset_time = parse_reset_input(reset_time, now_dt=snap_dt_parsed) if reset_time else None

    is_manual_src = str(source or "").strip().lower() in (
        "manual",
        "manual_calibration",
        "early_reset_confirmed",
    )
    inferred_frac: float | None = None
    inferred_pct: float | None = None
    inferred_err: float | None = None
    rate_before: float | None = None
    rate_after: float | None = None
    auto_adjusted = False
    usd_since = 0.0
    is_reset = False

    if is_manual_src:
        prev_row = conn.execute(
            """
            SELECT ts, remaining_fraction, reset_time
            FROM quota_snapshots
            WHERE account_id = ? AND pool = ? AND window_type = ? AND ts < ?
            ORDER BY ts DESC, id DESC LIMIT 1
            """,
            (account_id, pool, window_type, snap_ts),
        ).fetchone()
        if prev_row is not None:
            prev_ts = str(prev_row["ts"])
            prev_pct = round(float(prev_row["remaining_fraction"]) * 100.0, 1)
            is_reset = real_pct > prev_pct
            prev_dt = _parse_iso(prev_ts)
            snap_dt = snap_dt_parsed
            window_delta = timedelta(days=7) if window_type == "weekly" else timedelta(hours=5)
            prev_reset_dt = _parse_iso(str(prev_row["reset_time"] or ""))
            # Carry forward a still-future manual reset_time when user calibrates % without re-entering reset
            if effective_reset_time is None and not is_reset and real_pct < 99.9:
                if prev_reset_dt is not None and prev_reset_dt > snap_dt:
                    effective_reset_time = prev_reset_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
            auto_rolled = (
                (prev_reset_dt is not None and snap_dt >= prev_reset_dt)
                or (prev_dt is not None and (snap_dt - prev_dt) >= window_delta)
            )
            eff_base_pct = 100.0 if auto_rolled else prev_pct
            eff_since_ts = (
                prev_reset_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                if (prev_reset_dt is not None and snap_dt >= prev_reset_dt)
                else (
                    (snap_dt - window_delta).strftime("%Y-%m-%dT%H:%M:%SZ")
                    if auto_rolled
                    else prev_ts
                )
            )
            cons = _estimate_window_consumption(
                conn, account_id, pool, window_type, eff_since_ts, until_ts=snap_ts
            )
            usd_since = float(cons["usd"])
            rate_before = float(cons["effective_rate"])
            if usd_since > 0.001 and not is_reset:
                inferred_pct = round(
                    max(0.0, min(100.0, eff_base_pct - float(cons["est_drop_pct"]))), 1
                )
                inferred_frac = round(inferred_pct / 100.0, 4)
                inferred_err = round(real_pct - inferred_pct, 1)

    has_inf_cols = _has_snapshot_inference_cols(conn)
    if has_inf_cols:
        cur = conn.execute(
            """
            INSERT INTO quota_snapshots(
                ts, account_id, pool, window_type, remaining_fraction, reset_time, source,
                inferred_remaining_fraction, inferred_error_pct, rate_before_pct_per_usd,
                rate_after_pct_per_usd, auto_adjusted
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, 0)
            """,
            (
                snap_ts,
                account_id,
                pool,
                window_type,
                clamped,
                effective_reset_time,
                source,
                inferred_frac,
                inferred_err,
                rate_before,
            ),
        )
        new_id = int(cur.lastrowid or 0)
    else:
        cur = conn.execute(
            """
            INSERT INTO quota_snapshots(
                ts, account_id, pool, window_type, remaining_fraction, reset_time, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (snap_ts, account_id, pool, window_type, clamped, effective_reset_time, source),
        )
        new_id = int(cur.lastrowid or 0)
    conn.commit()

    if is_manual_src and usd_since > 0.001 and not is_reset:
        new_rate, _ = _resolve_burn_rate(conn, account_id, pool, window_type)
        rate_after = round(float(new_rate), 4)
        if inferred_err is not None and abs(inferred_err) >= 1.5:
            auto_adjusted = True
        if has_inf_cols and new_id > 0:
            conn.execute(
                """
                UPDATE quota_snapshots
                SET rate_after_pct_per_usd = ?, auto_adjusted = ?
                WHERE id = ?
                """,
                (rate_after, 1 if auto_adjusted else 0, new_id),
            )
            conn.commit()

    inference_eval = (
        score_inference_accuracy(
            real_pct=real_pct,
            inferred_pct=inferred_pct,
            rate_before=rate_before,
            rate_after=rate_after,
            is_reset=is_reset,
            usd_since=usd_since,
            pool=pool,
            window_type=window_type,
        )
        if is_manual_src
        else None
    )

    return {
        "id": new_id,
        "ts": snap_ts,
        "account_id": account_id,
        "pool": pool,
        "window_type": window_type,
        "remaining_fraction": clamped,
        "reset_time": effective_reset_time,
        "source": source,
        "inferred_remaining_pct": inferred_pct,
        "inferred_error_pct": inferred_err,
        "rate_before_pct_per_usd": rate_before,
        "rate_after_pct_per_usd": rate_after,
        "auto_adjusted": auto_adjusted,
        "inference_eval": inference_eval,
    }


def _collect_calibration_intervals(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> list[dict[str, object]]:
    ck = _conn_cache_key(conn, "cal_intervals", account_id, pool, window_type)
    hit, cached = _conn_cache_get(ck)
    if hit:
        return cached  # type: ignore[return-value]
    snaps_raw = conn.execute(
        """
        SELECT ts, remaining_fraction, source, reset_time
        FROM quota_snapshots
        WHERE account_id = ? AND pool = ? AND window_type = ?
        ORDER BY ts ASC, id ASC
        """,
        (account_id, pool, window_type),
    ).fetchall()
    # Filter rapid manual typo corrections: if a manual snapshot is raised by another
    # manual snapshot within 180s (e.g. typed 84% in weekly then fixed to 96% 32s later),
    # discard the superseded typo so it cannot poison burn-rate inference.
    snaps = []
    for idx_s, row_s in enumerate(snaps_raw):
        if idx_s + 1 < len(snaps_raw):
            nxt = snaps_raw[idx_s + 1]
            src_cur = str(row_s["source"] or "")
            src_nxt = str(nxt["source"] or "")
            if "manual" in src_cur and "manual" in src_nxt:
                dt_cur = _parse_iso(str(row_s["ts"]))
                dt_nxt = _parse_iso(str(nxt["ts"]))
                if (
                    dt_cur is not None
                    and dt_nxt is not None
                    and 0.0 <= (dt_nxt - dt_cur).total_seconds() <= 180.0
                    and float(nxt["remaining_fraction"]) > float(row_s["remaining_fraction"])
                ):
                    continue
        snaps.append(row_s)
    if len(snaps) < 2:
        _conn_cache_set(ck, [])
        return []

    pool_filter = (
        "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
        if pool == "claude_gpt"
        else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
    )
    window_delta = timedelta(days=7) if window_type == "weekly" else timedelta(hours=5)
    intervals: list[dict[str, object]] = []
    run_id = 0
    for i in range(1, len(snaps)):
        prev_ts = str(snaps[i - 1]["ts"])
        curr_ts = str(snaps[i]["ts"])
        prev_rem = float(snaps[i - 1]["remaining_fraction"])
        curr_rem = float(snaps[i]["remaining_fraction"])
        prev_dt = _parse_iso(prev_ts)
        curr_dt = _parse_iso(curr_ts)
        prev_reset_raw = snaps[i - 1]["reset_time"] if "reset_time" in snaps[i - 1].keys() else None
        prev_reset_dt = _parse_iso(str(prev_reset_raw)) if prev_reset_raw else None
        window_reset = (
            (prev_reset_dt is not None and curr_dt is not None and curr_dt >= prev_reset_dt)
            or (prev_dt is not None and curr_dt is not None and (curr_dt - prev_dt) >= window_delta)
        )
        if curr_rem > prev_rem or window_reset:
            run_id += 1
            continue
        if curr_rem == prev_rem and curr_rem <= 0.0:
            run_id += 1
            continue
        pct_drop = max(0.0, (prev_rem - curr_rem) * 100.0)
        by_model_raw, _ = _query_interval_spend_by_model(
            conn, account_id, pool, prev_ts, until_ts=curr_ts
        )
        feats = _query_interval_features(
            conn, account_id, pool, prev_ts, until_ts=curr_ts
        )
        by_model = {
            mid: float(info["usd"])
            for mid, info in by_model_raw.items()
            if mid and float(info.get("usd") or 0.0) > 0.0
        }
        interval_usd = sum(by_model.values())
        if interval_usd <= 0.001:
            # Break the contiguous run so untracked drops / manual typo corrections aren't attributed to the next tiny task
            run_id += 1
            continue
        if pct_drop == 0.0 and interval_usd < 0.05:
            # Ignore duplicate confirmations with negligible spend between them
            continue
        intervals.append(
            {
                "run_id": run_id,
                "prev_ts": prev_ts,
                "curr_ts": curr_ts,
                "pct_drop": pct_drop,
                "interval_usd": interval_usd,
                "by_model_usd": by_model,
                "by_model_usd_le200k": dict(feats["by_model_usd_le200k"]),  # type: ignore[arg-type]
                "by_model_usd_gt200k": dict(feats["by_model_usd_gt200k"]),  # type: ignore[arg-type]
                "subagent_usd": float(feats["subagent_usd"]),
                "output_mtok": float(feats["output_mtok"]),
                "call_count": int(feats["call_count"]),
            }
        )
    _conn_cache_set(ck, intervals)
    return intervals


def _merge_micro_intervals(
    intervals: list[dict[str, object]], min_drop_pct: float = 3.0
) -> list[dict[str, object]]:
    """Aggregate adjacent 1%-2% drops within the same reset-free run to reduce ±0.5% integer rounding noise."""
    merged: list[dict[str, object]] = []
    acc_drop = 0.0
    acc_usd = 0.0
    acc_models: dict[str, float] = {}
    acc_le200k: dict[str, float] = {}
    acc_gt200k: dict[str, float] = {}
    acc_sub_usd = 0.0
    acc_out_mtok = 0.0
    acc_calls = 0
    acc_run: int | None = None

    def _flush() -> None:
        nonlocal acc_drop, acc_usd, acc_models, acc_le200k, acc_gt200k, acc_sub_usd, acc_out_mtok, acc_calls, acc_run
        if (acc_drop > 0.0 and acc_usd > 0.001) or (acc_drop == 0.0 and acc_usd >= 0.25):
            merged.append(
                {
                    "pct_drop": acc_drop,
                    "interval_usd": acc_usd,
                    "by_model_usd": dict(acc_models),
                    "by_model_usd_le200k": dict(acc_le200k),
                    "by_model_usd_gt200k": dict(acc_gt200k),
                    "subagent_usd": acc_sub_usd,
                    "output_mtok": acc_out_mtok,
                    "call_count": acc_calls,
                }
            )
        acc_drop = 0.0
        acc_usd = 0.0
        acc_models = {}
        acc_le200k = {}
        acc_gt200k = {}
        acc_sub_usd = 0.0
        acc_out_mtok = 0.0
        acc_calls = 0
        acc_run = None

    for it in intervals:
        r_id = int(it["run_id"])
        if acc_run is not None and r_id != acc_run:
            _flush()
        acc_run = r_id
        acc_drop += float(it["pct_drop"])
        acc_usd += float(it["interval_usd"])
        for mid, u in dict(it["by_model_usd"]).items():  # type: ignore[arg-type]
            acc_models[mid] = acc_models.get(mid, 0.0) + float(u)
        for mid, u in dict(it.get("by_model_usd_le200k") or {}).items():  # type: ignore[arg-type]
            acc_le200k[mid] = acc_le200k.get(mid, 0.0) + float(u)
        for mid, u in dict(it.get("by_model_usd_gt200k") or {}).items():  # type: ignore[arg-type]
            acc_gt200k[mid] = acc_gt200k.get(mid, 0.0) + float(u)
        acc_sub_usd += float(it.get("subagent_usd") or 0.0)
        acc_out_mtok += float(it.get("output_mtok") or 0.0)
        acc_calls += int(it.get("call_count") or 0)
        if acc_drop >= min_drop_pct and acc_usd > 0.001:
            _flush()
    _flush()
    return merged


def _compute_ewma_pct_per_usd(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> float | None:
    ck = _conn_cache_key(conn, "ewma_pct_per_usd", account_id, pool, window_type)
    hit, cached = _conn_cache_get(ck)
    if hit:
        return cached  # type: ignore[return-value]
    raw = _collect_calibration_intervals(conn, account_id, pool, window_type)
    if not raw:
        _conn_cache_set(ck, None)
        return None
    blocks = _merge_micro_intervals(raw, min_drop_pct=3.0)
    if not blocks:
        _conn_cache_set(ck, None)
        return None

    total_drop = sum(float(b["pct_drop"]) for b in blocks)
    total_usd = sum(float(b["interval_usd"]) for b in blocks)
    global_rate = (total_drop / total_usd) if total_usd > 0.001 else None

    ewma: float | None = None
    for b in blocks:
        interval_usd = float(b["interval_usd"])
        if interval_usd <= 0.001:
            continue
        pct_drop = float(b["pct_drop"])
        # When UI remained flat after >= $0.25 spend, treat as <0.5% quantized upper bound so burn rate self-corrects downward
        eff_drop = pct_drop if pct_drop > 0.0 else 0.45
        sample_pct_per_usd = eff_drop / interval_usd
        # Huber-style clamp relative to overall pool ratio while allowing faster self-correction on real drift
        if global_rate is not None and global_rate > 0.0 and len(blocks) >= 2:
            sample_pct_per_usd = max(global_rate * 0.20, min(global_rate * 3.5, sample_pct_per_usd))
        if ewma is None:
            ewma = sample_pct_per_usd
        else:
            rel_err = abs(sample_pct_per_usd - ewma) / max(ewma, 0.05)
            # Adaptive alpha: larger manual correction error accelerates convergence toward observed reality
            alpha = min(0.65, _EWMA_ALPHA + 0.25 * min(1.0, max(0.0, rel_err - 0.25)))
            ewma = alpha * sample_pct_per_usd + (1.0 - alpha) * ewma
    _conn_cache_set(ck, ewma)
    return ewma


def estimate_model_burn_rates(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> dict[str, dict[str, object]]:
    """Estimate per-model burn rates (%/USD) via Multi-Factor Non-Negative Ridge Regression
    separating <=200k vs >200k context, output MTok weight, and call count weight."""
    ck = _conn_cache_key(conn, "model_burn_rates", account_id, pool, window_type)
    hit, cached = _conn_cache_get(ck)
    if hit:
        return cached  # type: ignore[return-value]
    base_rate, base_src = _resolve_burn_rate(conn, account_id, pool, window_type)
    raw = _collect_calibration_intervals(conn, account_id, pool, window_type)
    blocks = _merge_micro_intervals(raw, min_drop_pct=2.0)
    if not blocks:
        _conn_cache_set(ck, {})
        return {}

    models = sorted(
        {m for b in blocks for m in dict(b["by_model_usd"]).keys()}  # type: ignore[arg-type]
    )
    if not models:
        _conn_cache_set(ck, {})
        return {}

    # Hierarchical Multi-Factor Ridge with projected coordinate descent (30 iters)
    mu0 = max(0.05, float(base_rate))
    w = {m: mu0 for m in models}
    hi_long = mu0 * 3.5
    w_long = {m: min(hi_long, mu0 * 1.5) for m in models}
    beta_out = 0.0
    beta_calls = 0.0

    lam = 8.0 if len(models) >= 2 else 2.0
    lam_long = 3.0
    lam_out = 4.0
    lam_calls = 5.0
    # Bound <=200k per-model rates tightly [0.80x, 1.35x] when multiple models share
    # calibration intervals (prevents collinearity from inverting tier costs), while
    # allowing single-model pools wider [0.45x, 2.5x] separation for <=200k vs >200k.
    if len(models) >= 2:
        lo, hi = mu0 * 0.80, mu0 * 1.35
    else:
        lo, hi = mu0 * 0.45, mu0 * 2.50
    if window_type == "weekly":
        rate_5h_ref, _ = _resolve_burn_rate(conn, account_id, pool, "5h")
        if rate_5h_ref > 0.0:
            hi = min(hi, rate_5h_ref * 0.55)
            hi_long = min(hi_long, rate_5h_ref * 0.85)
            lo = min(lo, hi)
            mu0 = min(mu0, hi)
            w = {m: mu0 for m in models}
            w_long = {m: min(hi_long, mu0 * 1.5) for m in models}

    n_blocks = len(blocks)
    # Pre-extract per-block dicts/scalars once instead of copying dicts inside 30xM inner loops
    pre_blocks: list[tuple[dict[str, float], dict[str, float], float, float, float, float]] = []
    for idx, b in enumerate(blocks):
        le_raw = b.get("by_model_usd_le200k")
        gt_raw = b.get("by_model_usd_gt200k")
        le = {str(k): float(v) for k, v in le_raw.items()} if isinstance(le_raw, dict) and le_raw else {}
        gt = {str(k): float(v) for k, v in gt_raw.items()} if isinstance(gt_raw, dict) and gt_raw else {}
        if not le and not gt:
            by_m = b.get("by_model_usd")
            if isinstance(by_m, dict):
                le = {str(k): float(v) for k, v in by_m.items()}
        pct_drop = float(b["pct_drop"])
        wt = (0.88 ** (n_blocks - 1 - idx)) * min(5.0, max(1.0, pct_drop))
        pre_blocks.append((le, gt, pct_drop, float(b.get("output_mtok") or 0.0), float(b.get("call_count") or 0), wt))

    for _ in range(30):
        # 1) Update w[m] (<=200k rate)
        for m in models:
            num = lam * mu0
            den = lam
            for le, gt, pct_drop, out_m, calls_c, wt in pre_blocks:
                xm = le.get(m, 0.0)
                if xm <= 0.0:
                    continue
                pred_other = (
                    sum(u * w[om] for om, u in le.items() if om != m)
                    + sum(u * w_long[om] for om, u in gt.items())
                    + out_m * beta_out
                    + calls_c * beta_calls
                )
                num += wt * xm * (pct_drop - pred_other)
                den += wt * xm * xm
            w[m] = max(lo, min(hi, num / den)) if den > 0.0 else mu0

        # 2) Update w_long[m] (>200k rate anchored to 1.5 * w[m])
        for m in models:
            prior_long = min(hi_long, w[m] * 1.5)
            num = lam_long * prior_long
            den = lam_long
            for le, gt, pct_drop, out_m, calls_c, wt in pre_blocks:
                xm = gt.get(m, 0.0)
                if xm <= 0.0:
                    continue
                pred_other = (
                    sum(u * w[om] for om, u in le.items())
                    + sum(u * w_long[om] for om, u in gt.items() if om != m)
                    + out_m * beta_out
                    + calls_c * beta_calls
                )
                num += wt * xm * (pct_drop - pred_other)
                den += wt * xm * xm
            w_long[m] = max(lo, min(hi_long, num / den)) if den > 0.0 else prior_long

        # 3) Update beta_out (%/MTok output, anchored to 0.0)
        num_o = 0.0
        den_o = lam_out
        for le, gt, pct_drop, xo, calls_c, wt in pre_blocks:
            if xo <= 0.0:
                continue
            pred_other = (
                sum(u * w[om] for om, u in le.items())
                + sum(u * w_long[om] for om, u in gt.items())
                + calls_c * beta_calls
            )
            num_o += wt * xo * (pct_drop - pred_other)
            den_o += wt * xo * xo
        beta_out = max(0.0, min(2.0, num_o / den_o)) if den_o > 0.0 else 0.0

        # 4) Update beta_calls (%/call, anchored to 0.0)
        num_c = 0.0
        den_c = lam_calls
        for le, gt, pct_drop, out_m, xc, wt in pre_blocks:
            if xc <= 0.0:
                continue
            pred_other = (
                sum(u * w[om] for om, u in le.items())
                + sum(u * w_long[om] for om, u in gt.items())
                + out_m * beta_out
            )
            num_c += wt * xc * (pct_drop - pred_other)
            den_c += wt * xc * xc
        beta_calls = max(0.0, min(0.5, num_c / den_c)) if den_c > 0.0 else 0.0

    # Compute fit MAE (%) and signed bias (%) across blocks
    abs_errors: list[float] = []
    signed_errors: list[float] = []
    model_counts: dict[str, int] = {m: 0 for m in models}
    for (le, gt, actual, out_m, calls_c, _wt), b in zip(pre_blocks, blocks):
        pred = (
            sum(u * w[om] for om, u in le.items())
            + sum(u * w_long[om] for om, u in gt.items())
            + out_m * beta_out
            + calls_c * beta_calls
        )
        abs_errors.append(abs(actual - pred))
        signed_errors.append(pred - actual)
        for om in dict(b["by_model_usd"]):  # type: ignore[arg-type]
            model_counts[om] = model_counts.get(om, 0) + 1
    fit_mae = round(sum(abs_errors) / len(abs_errors), 2) if abs_errors else None
    bias_pct = round(sum(signed_errors) / len(signed_errors), 2) if signed_errors else 0.0

    out: dict[str, dict[str, object]] = {}
    for m in models:
        cnt = model_counts.get(m, 0)
        src = "calibrated_model" if (cnt >= 2 and base_src == "calibrated_est") else base_src
        mult = round(w_long[m] / max(0.01, w[m]), 3)
        out[m] = {
            "rate": round(w[m], 4),
            "rate_gt200k": round(w_long[m], 4),
            "long_context_multiplier": mult,
            "output_weight_pct_per_mtok": round(beta_out, 4),
            "call_weight_pct": round(beta_calls, 4),
            "source": src,
            "intervals": cnt,
            "fit_mae_pct": fit_mae,
            "bias_pct": bias_pct,
        }
    _conn_cache_set(ck, out)
    return out


_SOURCE_LABELS_PT: dict[str, str] = {
    "calibrated_model": "Calibrado (modelo)",
    "calibrated_est": "Calibrado (pool)",
    "plan_shared_est": "Est. plano",
    "fallback_est": "Estimado",
}


def quota_source_label(source: str) -> str:
    return _SOURCE_LABELS_PT.get(source, "Estimado")


def estimate_task_quota_pct(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    usd_equivalent: float,
    model_id: str | None = None,
) -> tuple[float | None, str]:
    mid = (model_id or "").strip().lower()
    for window_type in ("5h", "weekly"):
        if mid:
            m_rates = estimate_model_burn_rates(conn, account_id, pool, window_type)
            if mid in m_rates and m_rates[mid]["source"] == "calibrated_model":
                return round(usd_equivalent * float(m_rates[mid]["rate"]), 2), "calibrated_model"
        pct_per_usd = _compute_ewma_pct_per_usd(conn, account_id, pool, window_type)
        if pct_per_usd is not None and pct_per_usd > 0.0:
            return round(usd_equivalent * pct_per_usd, 2), "calibrated_est"
    return None, "uncalibrated"


# Conservative fallback burn rates (% per USD equiv) by plan_tier when no calibration exists
_FALLBACK_PCT_PER_USD: dict[tuple[str, str], float] = {
    ("gemini", "5h"): 0.8,
    ("gemini", "weekly"): 0.18,
    ("claude_gpt", "5h"): 2.5,
    ("claude_gpt", "weekly"): 0.65,
}

_FALLBACK_BY_PLAN_TIER: dict[str, dict[tuple[str, str], float]] = {
    "free": {
        ("gemini", "5h"): 12.0,
        ("gemini", "weekly"): 3.0,
        ("claude_gpt", "5h"): 14.0,
        ("claude_gpt", "weekly"): 3.5,
    },
    "pro": {
        ("gemini", "5h"): 3.2,
        ("gemini", "weekly"): 0.85,
        ("claude_gpt", "5h"): 3.5,
        ("claude_gpt", "weekly"): 0.90,
    },
    "team": {
        ("gemini", "5h"): 1.6,
        ("gemini", "weekly"): 0.42,
        ("claude_gpt", "5h"): 1.75,
        ("claude_gpt", "weekly"): 0.45,
    },
    "ultra": {
        ("gemini", "5h"): 0.65,
        ("gemini", "weekly"): 0.17,
        ("claude_gpt", "5h"): 0.70,
        ("claude_gpt", "weekly"): 0.18,
    },
}


def _account_plan_tier(conn: sqlite3.Connection, account_id: str) -> str:
    acc_row = conn.execute(
        "SELECT plan_tier FROM accounts WHERE id = ?", (account_id,)
    ).fetchone()
    raw = str(acc_row["plan_tier"]).strip().lower() if acc_row and acc_row["plan_tier"] else "pro"
    return raw if raw in _FALLBACK_BY_PLAN_TIER else "pro"


def _fallback_rate_for_account(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> float:
    tier = _account_plan_tier(conn, account_id)
    tier_map = _FALLBACK_BY_PLAN_TIER.get(tier)
    if tier_map and (pool, window_type) in tier_map:
        return tier_map[(pool, window_type)]
    return _FALLBACK_PCT_PER_USD.get((pool, window_type), 0.8)


def _compute_plan_shared_ewma_pct_per_usd(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> float | None:
    """Share calibrated burn rates across sibling accounts on the same plan_tier (case-insensitive)."""
    ck = _conn_cache_key(conn, "plan_shared_ewma", account_id, pool, window_type)
    hit, cached = _conn_cache_get(ck)
    if hit:
        return cached  # type: ignore[return-value]
    plan_tier = _account_plan_tier(conn, account_id)
    siblings = conn.execute(
        "SELECT id FROM accounts WHERE LOWER(COALESCE(plan_tier, 'pro')) = ? AND id != ?",
        (plan_tier, account_id),
    ).fetchall()
    rates: list[float] = []
    for sib in siblings:
        r = _compute_ewma_pct_per_usd(conn, str(sib["id"]), pool, window_type)
        if r is not None and r > 0.0:
            rates.append(r)
    res = (sum(rates) / len(rates)) if rates else None
    _conn_cache_set(ck, res)
    return res


def get_historical_pct_per_usd(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str = "5h"
) -> tuple[float, str, str]:
    """Volume-weighted historical %/USD for accurate 30-day cycle accounting per (account, plan_tier, pool).

    Unlike short-term EWMA (tuned for immediate live-window reactivity), historical reporting
    aggregates sum(pct_drop) / sum(interval_usd) across all calibrated blocks on the account
    and its same-plan siblings so multi-week totals match real observed cycles without recency bias.
    """
    ck = _conn_cache_key(conn, "hist_pct_per_usd", account_id, pool, window_type)
    hit, cached = _conn_cache_get(ck)
    if hit:
        return cached  # type: ignore[return-value]

    plan_tier = _account_plan_tier(conn, account_id)
    own_blocks = _merge_micro_intervals(
        _collect_calibration_intervals(conn, account_id, pool, window_type),
        min_drop_pct=2.0,
    )
    own_drop = sum(float(b["pct_drop"]) for b in own_blocks)
    own_usd = sum(float(b["interval_usd"]) for b in own_blocks)

    sib_rows = conn.execute(
        "SELECT id FROM accounts WHERE LOWER(COALESCE(plan_tier, 'pro')) = ? AND id != ?",
        (plan_tier, account_id),
    ).fetchall()
    sib_drop = 0.0
    sib_usd = 0.0
    for sr in sib_rows:
        s_blocks = _merge_micro_intervals(
            _collect_calibration_intervals(conn, str(sr["id"]), pool, window_type),
            min_drop_pct=2.0,
        )
        sib_drop += sum(float(b["pct_drop"]) for b in s_blocks)
        sib_usd += sum(float(b["interval_usd"]) for b in s_blocks)

    if own_usd > 0.5 and len(own_blocks) >= 6:
        rate = own_drop / own_usd
        src = "calibrated_hist"
    elif (own_usd + sib_usd) > 0.5:
        rate = (own_drop + sib_drop) / (own_usd + sib_usd)
        src = "plan_calibrated_hist"
    else:
        rate = _fallback_rate_for_account(conn, account_id, pool, window_type)
        src = "plan_fallback"

    if window_type == "weekly":
        r5, _, _ = get_historical_pct_per_usd(conn, account_id, pool, "5h")
        if r5 > 0.0 and rate > r5 * 0.55:
            rate = r5 * 0.55

    res = (round(max(0.05, rate), 4), src, plan_tier)
    _conn_cache_set(ck, res)
    return res


def _resolve_burn_rate(
    conn: sqlite3.Connection, account_id: str, pool: str, window_type: str
) -> tuple[float, str]:
    ck = _conn_cache_key(conn, "resolve_burn_rate", account_id, pool, window_type)
    hit, cached = _conn_cache_get(ck)
    if hit:
        return cached  # type: ignore[return-value]
    own = _compute_ewma_pct_per_usd(conn, account_id, pool, window_type)
    shared = _compute_plan_shared_ewma_pct_per_usd(conn, account_id, pool, window_type)
    if own is not None and own > 0.0:
        n_own = len(
            _merge_micro_intervals(
                _collect_calibration_intervals(conn, account_id, pool, window_type),
                min_drop_pct=3.0,
            )
        )
        # Empirical Bayes shrinkage toward sibling plan-tier rate when account has few calibration blocks
        if n_own < 6 and shared is not None and shared > 0.0:
            k_prior = 4.0
            blended = (n_own * own + k_prior * shared) / (n_own + k_prior)
            res = (blended, "calibrated_est")
        else:
            res = (own, "calibrated_est")
    elif shared is not None and shared > 0.0:
        res = (shared, "plan_shared_est")
    else:
        res = (_fallback_rate_for_account(conn, account_id, pool, window_type), "fallback_est")

    # Physical invariant: weekly %/USD can never exceed 55% of the same pool's 5h %/USD
    if window_type == "weekly":
        rate_5h, _ = _resolve_burn_rate(conn, account_id, pool, "5h")
        if rate_5h > 0.0 and res[0] > rate_5h * 0.55:
            res = (round(rate_5h * 0.55, 6), res[1])

    _conn_cache_set(ck, res)
    return res


def estimate_task_quota_deltas(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    usd_equivalent: float,
    model_id: str | None = None,
    *,
    context_tokens: int = 0,
    output_tokens: int = 0,
    call_count: int = 0,
) -> dict[str, object]:
    """Translate a task's USD equivalent into estimated % of both 5h and weekly quotas."""
    usd = max(0.0, float(usd_equivalent or 0.0))
    mid = (model_id or "").strip().lower()
    is_long_ctx = int(context_tokens or 0) > 200_000
    out_mtok = max(0.0, float(output_tokens or 0) / 1_000_000.0)
    calls = max(0, int(call_count or 0))

    rate_5h, src_5h = _resolve_burn_rate(conn, account_id, pool, "5h")
    rate_wk, src_wk = _resolve_burn_rate(conn, account_id, pool, "weekly")
    out_w_5h = 0.0
    call_w_5h = 0.0
    out_w_wk = 0.0
    call_w_wk = 0.0
    fit_mae_5h: float | None = None
    if mid:
        m5 = estimate_model_burn_rates(conn, account_id, pool, "5h")
        if mid in m5:
            n_int5 = int(m5[mid].get("intervals") or 0)
            raw_m5_rate = float(m5[mid]["rate_gt200k"] if is_long_ctx else m5[mid]["rate"])
            # Shrink small-sample per-model Ridge rates (<5 intervals) toward pool rate so
            # noisy 1-3 sample models cannot invert effort-tier cost ordering
            if n_int5 >= 5:
                rate_5h = raw_m5_rate
                src_5h = str(m5[mid]["source"])
            elif n_int5 >= 2:
                w_m = n_int5 / (n_int5 + 4.0)
                rate_5h = w_m * raw_m5_rate + (1.0 - w_m) * rate_5h
                src_5h = str(m5[mid]["source"])
            fit_mae_5h = m5[mid]["fit_mae_pct"]  # type: ignore[assignment]
            out_w_5h = float(m5[mid].get("output_weight_pct_per_mtok") or 0.0)
            call_w_5h = float(m5[mid].get("call_weight_pct") or 0.0)
        mw = estimate_model_burn_rates(conn, account_id, pool, "weekly")
        if mid in mw:
            rate_wk = float(mw[mid]["rate_gt200k"] if is_long_ctx else mw[mid]["rate"])
            src_wk = str(mw[mid]["source"])
            out_w_wk = float(mw[mid].get("output_weight_pct_per_mtok") or 0.0)
            call_w_wk = float(mw[mid].get("call_weight_pct") or 0.0)
    pct_5h = round(min(100.0, usd * rate_5h + out_mtok * out_w_5h + calls * call_w_5h), 3)
    pct_wk = round(min(100.0, usd * rate_wk + out_mtok * out_w_wk + calls * call_w_wk), 3)
    tasks_per_5h = int(round(100.0 / pct_5h)) if pct_5h >= 0.05 else None
    source = src_5h if src_5h != "fallback_est" else src_wk
    return {
        "pct_5h": pct_5h,
        "pct_weekly": pct_wk,
        "rate_5h_per_usd": round(rate_5h, 4),
        "rate_weekly_per_usd": round(rate_wk, 4),
        "tasks_per_5h_cycle": tasks_per_5h,
        "source": source,
        "source_label": quota_source_label(source),
        "is_estimated": source in ("fallback_est", "plan_shared_est"),
        "fit_mae_pct": fit_mae_5h,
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
        SELECT MAX(COALESCE(t.ended_at, t.started_at)) AS task_ts, COUNT(*) AS c
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND t.account_id = ?
          AND COALESCE(t.ended_at, t.started_at) > ?
          AND (COALESCE(t.output_tokens, 0) > 0 OR COALESCE(t.usd_equivalent, 0) > 0)
          AND {pool_filter}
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
        SELECT *
        FROM (
            SELECT
                q.*,
                ROW_NUMBER() OVER (
                    PARTITION BY q.account_id, q.pool, q.window_type
                    ORDER BY q.ts DESC, q.id DESC
                ) AS rn
            FROM quota_snapshots q
        ) ranked
        WHERE rn = 1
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
                            "reset_source": "unknown",
                            "reset_remaining_sec": None,
                            "possible_early_reset": False,
                        }
                    )
                    continue

                snap_ts = str(snap["ts"])
                snap_dt = _parse_iso(snap_ts)
                snap_pct = round(float(snap["remaining_fraction"]) * 100.0, 1)
                source = str(snap.get("source") or "manual_calibration")
                stored_reset_iso = str(snap.get("reset_time") or "") or None
                stored_reset_dt = _parse_iso(stored_reset_iso)

                # Natural or scheduled window roll-over
                window_delta = timedelta(days=7) if win == "weekly" else timedelta(hours=5)
                if stored_reset_dt is not None and now_dt >= stored_reset_dt:
                    auto_rolled = True
                    cycle_floor_dt = stored_reset_dt
                elif stored_reset_dt is None and snap_dt is not None and (now_dt - snap_dt) >= window_delta:
                    auto_rolled = True
                    cycle_floor_dt = now_dt - window_delta
                else:
                    auto_rolled = False
                    cycle_floor_dt = snap_dt or now_dt

                effective_base_pct = 100.0 if auto_rolled else snap_pct
                effective_since_ts = (
                    cycle_floor_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                    if auto_rolled
                    else snap_ts
                )

                # Resolve effective reset_time & auto-start countdown on first drop
                eff_reset_dt: datetime | None = None
                reset_source = "unknown"

                if stored_reset_dt is not None and now_dt < stored_reset_dt:
                    eff_reset_dt = stored_reset_dt
                    reset_source = "manual"
                elif auto_rolled or snap_pct >= 99.9:
                    # Window was full (100% or just rolled over): advance cycles if needed & start counting on 1st drop
                    cursor_ts = effective_since_ts
                    win_sec = window_delta.total_seconds()
                    for _ in range(512):
                        first_ts = _first_spend_ts_since(conn, acc_id, pool, cursor_ts)
                        if not first_ts:
                            eff_reset_dt = None
                            reset_source = "awaiting_first_drop"
                            effective_since_ts = cursor_ts
                            effective_base_pct = 100.0
                            break
                        first_dt = _parse_iso(first_ts)
                        if first_dt is None:
                            break
                        cand_reset = first_dt + window_delta
                        if now_dt < cand_reset:
                            eff_reset_dt = cand_reset
                            reset_source = "auto_first_drop"
                            effective_since_ts = cursor_ts
                            break
                        # That auto cycle also elapsed -> roll forward to next cycle
                        auto_rolled = True
                        effective_base_pct = 100.0
                        cursor_ts = cand_reset.strftime("%Y-%m-%dT%H:%M:%SZ")
                    else:
                        # Safety jump for extreme multi-year gaps
                        c_dt = _parse_iso(cursor_ts)
                        if c_dt is not None and now_dt > c_dt and win_sec > 0:
                            cycles = int((now_dt - c_dt).total_seconds() // win_sec)
                            effective_since_ts = (c_dt + timedelta(seconds=cycles * win_sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
                        effective_base_pct = 100.0
                else:
                    # Mid-window calibration without explicit reset_time: check for a 100% anchor in the last window
                    floor_iso = (now_dt - window_delta).strftime("%Y-%m-%dT%H:%M:%SZ")
                    full_anchor = conn.execute(
                        """
                        SELECT ts FROM quota_snapshots
                        WHERE account_id = ? AND pool = ? AND window_type = ?
                          AND remaining_fraction >= 0.999 AND ts >= ?
                        ORDER BY ts DESC, id DESC LIMIT 1
                        """,
                        (acc_id, pool, win, floor_iso),
                    ).fetchone()
                    if full_anchor and full_anchor["ts"]:
                        first_ts = _first_spend_ts_since(conn, acc_id, pool, str(full_anchor["ts"]))
                        first_dt = _parse_iso(first_ts) if first_ts else None
                        if first_dt is not None:
                            cand_reset = first_dt + window_delta
                            if now_dt < cand_reset:
                                eff_reset_dt = cand_reset
                                reset_source = "auto_first_drop"
                    if eff_reset_dt is None:
                        first_ts = _first_spend_ts_since(conn, acc_id, pool, floor_iso)
                        first_dt = _parse_iso(first_ts) if first_ts else None
                        if first_dt is not None:
                            cand_reset = first_dt + window_delta
                            if now_dt < cand_reset:
                                eff_reset_dt = cand_reset
                                reset_source = "estimated"

                cons = _estimate_window_consumption(
                    conn, acc_id, pool, win, effective_since_ts
                )
                usd_since = float(cons["usd"])
                tasks_since = int(cons["tasks"])
                eff_burn_rate = float(cons["effective_rate"])
                eff_burn_src = str(cons["burn_source"])

                est_rem = round(
                    max(0.0, min(100.0, effective_base_pct - float(cons["est_drop_pct"]))), 1
                )

                # If quota is still effectively at 100% (>= 99.5%, displays as 100%) and no manual reset was set,
                # do NOT start the countdown yet — wait for real usage to drop the quota.
                if reset_source != "manual" and est_rem >= 99.5:
                    eff_reset_dt = None
                    reset_source = "awaiting_first_drop"

                eff_reset_iso = (
                    eff_reset_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                    if eff_reset_dt is not None
                    else None
                )
                reset_remaining_sec = (
                    max(0, int((eff_reset_dt - now_dt).total_seconds()))
                    if eff_reset_dt is not None
                    else None
                )

                possible_early_reset = (
                    not auto_rolled and est_rem <= 2.0 and tasks_since > 0
                )

                eff_source = "window_auto_reset" if auto_rolled else source
                origin_kind, origin_label = classify_quota_origin(
                    eff_source,
                    has_inferred_consumption=(usd_since > 0.001),
                )
                windows_out.append(
                    {
                        "pool": pool,
                        "window_type": win,
                        "calibrated": True,
                        "snapshot_pct": effective_base_pct,
                        "estimated_remaining_pct": est_rem,
                        "usd_since_snapshot": usd_since,
                        "pct_per_usd": round(eff_burn_rate, 4),
                        "burn_source": eff_burn_src,
                        "source": eff_source,
                        "origin_kind": origin_kind,
                        "origin_label": origin_label,
                        "snapshot_ts": snap_ts,
                        "reset_time": eff_reset_iso,
                        "reset_source": reset_source,
                        "reset_remaining_sec": reset_remaining_sec,
                        "possible_early_reset": possible_early_reset,
                    }
                )

        # Weekly 0% blocks the 5h window: keep raw 5h value for display distinction while marking effective availability 0%
        for pool in ("gemini", "claude_gpt"):
            w5 = next((w for w in windows_out if w["pool"] == pool and w["window_type"] == "5h"), None)
            ww = next((w for w in windows_out if w["pool"] == pool and w["window_type"] == "weekly"), None)
            if w5 is not None:
                raw_5h = w5.get("estimated_remaining_pct")
                w5["raw_estimated_remaining_pct"] = raw_5h
                weekly_exhausted = bool(
                    ww is not None
                    and ww.get("calibrated")
                    and ww.get("estimated_remaining_pct") is not None
                    and float(ww["estimated_remaining_pct"]) <= 0.0
                )
                w5["blocked_by_weekly"] = weekly_exhausted
                if weekly_exhausted:
                    w5["effective_remaining_pct"] = 0.0
                    w5["estimated_remaining_pct"] = 0.0
                else:
                    w5["effective_remaining_pct"] = raw_5h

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


def classify_quota_origin(
    source: str | None,
    *,
    has_inferred_consumption: bool = False,
) -> tuple[str, str]:
    """Return (origin_kind, origin_label) clearly distinguishing user manual input vs algorithm inference."""
    src = str(source or "manual").strip().lower()
    is_manual_src = src in ("manual", "manual_calibration", "early_reset_confirmed")
    if is_manual_src:
        if has_inferred_consumption:
            return ("inferred", "Inferida (algoritmo · base manual)")
        return ("manual", "Manual (você)")
    if src == "live_inference":
        return ("inferred", "Inferida (algoritmo · ao vivo)")
    if src == "window_auto_reset":
        return ("inferred", "Inferida (reset 5h)")
    if src in ("auto_stop_hook", "auto_exhaustion", "exhaustion"):
        return ("inferred", "Inferida (auto 429)")
    if src == "cli_statusline":
        return ("inferred", "Inferida (CLI)")
    return ("inferred", f"Inferida ({src})")


def delete_calibration_snapshot(
    conn: sqlite3.Connection,
    snapshot_id: int,
) -> dict[str, object]:
    """Delete a quota_snapshots row by id (EWMA & Ridge burn rates recompute dynamically from remaining rows)."""
    row = conn.execute(
        "SELECT id, account_id, pool, window_type FROM quota_snapshots WHERE id = ?",
        (int(snapshot_id),),
    ).fetchone()
    if row is None:
        return {"ok": False, "deleted": False, "error": "snapshot_not_found", "id": int(snapshot_id)}

    acc_id = str(row["account_id"])
    pool = str(row["pool"])
    win = str(row["window_type"])

    with conn:
        conn.execute("DELETE FROM quota_snapshots WHERE id = ?", (int(snapshot_id),))

    return {
        "ok": True,
        "deleted": True,
        "id": int(snapshot_id),
        "account_id": acc_id,
        "pool": pool,
        "window_type": win,
    }


def get_chats_agent_metadata(
    conn: sqlite3.Connection,
    conversation_ids: list[str],
) -> dict[str, dict[str, object]]:
    """Return chat label, short ID, subagent usage flag, count, and subagent models per conversation_id."""
    unique_ids = sorted({str(cid).strip() for cid in conversation_ids if str(cid or "").strip()})
    if not unique_ids:
        return {}

    placeholders = ",".join("?" for _ in unique_ids)
    sess_cols = {
        str(r["name"])
        for r in conn.execute("PRAGMA table_info(sessions)").fetchall()
    }
    title_col = "chat_title" if "chat_title" in sess_cols else "NULL AS chat_title"
    repo_col = "repo_name" if "repo_name" in sess_cols else "NULL AS repo_name"
    sess_rows = conn.execute(
        f"""
        SELECT conversation_id, project_name, {title_col}, {repo_col}, last_active_at
        FROM sessions
        WHERE conversation_id IN ({placeholders})
        """,
        unique_ids,
    ).fetchall()
    sess_map = {str(r["conversation_id"]): dict(r) for r in sess_rows}

    # Subagent sessions linked to these parent chats
    sub_rows = conn.execute(
        f"""
        SELECT
            s.parent_conversation_id AS parent_id,
            s.conversation_id AS sub_id,
            COALESCE(
                NULLIF(t.model_id, ''),
                NULLIF(sr.model_id, ''),
                ''
            ) AS sub_model
        FROM sessions s
        LEFT JOIN tasks t ON t.conversation_id = s.conversation_id
        LEFT JOIN steps_rollup sr ON sr.conversation_id = s.conversation_id
        WHERE s.is_subagent = 1
          AND s.parent_conversation_id IN ({placeholders})
        """,
        unique_ids,
    ).fetchall()

    sub_ids_by_parent: dict[str, set[str]] = {cid: set() for cid in unique_ids}
    sub_models_by_parent: dict[str, set[str]] = {cid: set() for cid in unique_ids}
    for sr in sub_rows:
        pid = str(sr["parent_id"] or "")
        sid = str(sr["sub_id"] or "")
        smod = str(sr["sub_model"] or "").strip()
        if pid in sub_ids_by_parent:
            if sid:
                sub_ids_by_parent[pid].add(sid)
            if smod:
                sub_models_by_parent[pid].add(smod)

    # Also check tasks.subagent_count fallback (when child transcript wasn't ingested as separate session)
    task_sub_rows = conn.execute(
        f"""
        SELECT conversation_id, COALESCE(SUM(subagent_count), 0) AS tc
        FROM tasks
        WHERE conversation_id IN ({placeholders})
        GROUP BY conversation_id
        """,
        unique_ids,
    ).fetchall()
    task_sub_map = {str(r["conversation_id"]): int(r["tc"] or 0) for r in task_sub_rows}

    result: dict[str, dict[str, object]] = {}
    for cid in unique_ids:
        short_id = cid[:8]
        s_info = sess_map.get(cid) or {}
        proj = str(s_info.get("project_name") or "").strip()
        title = str(s_info.get("chat_title") or "").strip()
        repo = str(s_info.get("repo_name") or "").strip()
        chat_label = title or proj or repo or f"Chat {short_id}"
        sub_count = max(len(sub_ids_by_parent.get(cid, set())), task_sub_map.get(cid, 0))
        sub_models = sorted(sub_models_by_parent.get(cid, set()))
        has_sub = sub_count > 0 or len(sub_models) > 0
        result[cid] = {
            "conversation_id": cid,
            "chat_short_id": short_id,
            "chat_title": title,
            "project_name": proj,
            "repo_name": repo,
            "chat_label": chat_label,
            "has_subagents": has_sub,
            "subagent_count": sub_count,
            "agent_mode": "subagents" if has_sub else "single",
            "subagent_models": sub_models,
        }
    return result


def _build_task_inference_entries(
    conn: sqlite3.Connection,
    *,
    acc_id: str,
    acc_label: str,
    pool: str,
    win: str,
    since_ts: str,
    until_ts: str | None,
    start_pct: float,
    target_end_pct: float,
    eff_rate: float,
    is_open_interval: bool,
    auto_rolled: bool = False,
) -> list[dict[str, object]]:
    """Build chronological task-level inferred quota steps synchronized with live inference."""
    pool_filter = (
        "(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')"
        if pool == "claude_gpt"
        else "(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')"
    )
    until_clause = "AND COALESCE(t.ended_at, t.started_at) <= ?" if until_ts else ""
    params: list[object] = [acc_id, since_ts]
    if until_ts:
        params.append(until_ts)

    t_rows = conn.execute(
        f"""
        SELECT
            t.id,
            t.conversation_id,
            t.model_id,
            COALESCE(t.ended_at, t.started_at) AS task_ts,
            (t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0)) AS total_usd,
            (t.input_tokens + t.cache_read_tokens + t.output_tokens) AS total_tokens
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND t.account_id = ?
          AND COALESCE(t.ended_at, t.started_at) > ?
          {until_clause}
          AND {pool_filter}
        ORDER BY COALESCE(t.ended_at, t.started_at) ASC, t.id ASC
        """,
        params,
    ).fetchall()

    tasks_list = [dict(r) for r in t_rows if float(r["total_usd"] or 0.0) > 0.001]
    if not tasks_list:
        return []

    raw_usd_total = sum(float(t["total_usd"] or 0.0) for t in tasks_list)
    if raw_usd_total <= 0.001:
        return []
    total_drop = max(0.0, round(start_pct - target_end_pct, 4))

    chat_ids = list({str(t["conversation_id"]) for t in tasks_list if t.get("conversation_id")})
    chat_meta_map = get_chats_agent_metadata(conn, chat_ids)

    # Group tiny micro-tasks (< 0.2 pp drop) into the next meaningful step so the table stays clean
    chunks: list[list[dict[str, object]]] = []
    cur_chunk: list[dict[str, object]] = []
    cur_drop = 0.0
    for idx, t in enumerate(tasks_list):
        cur_chunk.append(t)
        t_usd = float(t["total_usd"] or 0.0)
        cur_drop += (total_drop * (t_usd / raw_usd_total)) if total_drop > 0 else 0.0
        is_last = idx == len(tasks_list) - 1
        if is_last or cur_drop >= 0.2:
            chunks.append(cur_chunk)
            cur_chunk = []
            cur_drop = 0.0
    if cur_chunk:
        chunks.append(cur_chunk)

    out: list[dict[str, object]] = []
    running_pct = round(start_pct, 1)
    cum_usd = 0.0
    for c_idx, ch in enumerate(chunks):
        is_last_chunk = c_idx == len(chunks) - 1
        ch_usd = round(sum(float(t["total_usd"] or 0.0) for t in ch), 4)
        ch_tokens = int(sum(int(t["total_tokens"] or 0) for t in ch))
        cum_usd += ch_usd
        if is_last_chunk:
            next_pct = round(target_end_pct, 1)
        else:
            next_pct = round(
                max(target_end_pct, min(start_pct, start_pct - total_drop * (cum_usd / raw_usd_total))),
                1,
            )
        step_delta = round(max(0.0, running_pct - next_pct), 1)
        if not is_last_chunk and step_delta <= 0.0:
            continue

        by_model: dict[str, dict[str, object]] = {}
        by_chat: dict[str, dict[str, object]] = {}
        for t in ch:
            mid = str(t.get("model_id") or "")
            u = float(t.get("total_usd") or 0.0)
            if mid:
                m_ent = by_model.setdefault(mid, {"model_id": mid, "tasks": 0, "usd": 0.0})
                m_ent["tasks"] = int(m_ent["tasks"]) + 1
                m_ent["usd"] = round(float(m_ent["usd"]) + u, 4)
            cid = str(t.get("conversation_id") or "")
            if cid:
                c_ent = by_chat.setdefault(cid, {"cid": cid, "tasks": 0, "usd": 0.0})
                c_ent["tasks"] = int(c_ent["tasks"]) + 1
                c_ent["usd"] = round(float(c_ent["usd"]) + u, 4)

        models_used = sorted(by_model.values(), key=lambda x: float(x["usd"]), reverse=True)[:4]
        chats_sorted = sorted(
            by_chat.values(), key=lambda x: (float(x["usd"]), int(x["tasks"])), reverse=True
        )[:4]
        chats_used: list[dict[str, object]] = []
        for cs in chats_sorted:
            cid = str(cs["cid"])
            meta = chat_meta_map.get(cid) or {}
            chats_used.append(
                {
                    "conversation_id": cid,
                    "chat_short_id": meta.get("chat_short_id", cid[:8]),
                    "chat_title": meta.get("chat_title", ""),
                    "project_name": meta.get("project_name", ""),
                    "repo_name": meta.get("repo_name", ""),
                    "chat_label": meta.get("chat_label", f"Chat {cid[:8]}"),
                    "tasks": int(cs["tasks"]),
                    "usd": float(cs["usd"]),
                    "has_subagents": bool(meta.get("has_subagents", False)),
                    "subagent_count": int(meta.get("subagent_count") or 0),
                    "agent_mode": str(meta.get("agent_mode") or "single"),
                    "subagent_models": list(meta.get("subagent_models") or []),
                }
            )
        primary_chat = chats_used[0] if chats_used else None
        sub_models = sorted({m for item in chats_used for m in (item.get("subagent_models") or [])})
        has_sub = any(bool(item.get("has_subagents")) for item in chats_used)
        chunk_ts = str(ch[-1].get("task_ts") or _utc_now_iso())
        is_latest_open = is_open_interval and is_last_chunk
        out.append(
            {
                "id": None,
                "is_live_inference": True,
                "ts": chunk_ts,
                "account_id": acc_id,
                "account_label": acc_label,
                "pool": pool,
                "window_type": win,
                "remaining_pct": next_pct,
                "prev_remaining_pct": running_pct,
                "delta_pct": step_delta,
                "is_reset": auto_rolled and c_idx == 0,
                "source": "live_inference" if is_latest_open else "task_inference",
                "origin_kind": "inferred",
                "origin_label": (
                    "Inferida (algoritmo · ao vivo)"
                    if is_latest_open
                    else "Inferida (algoritmo · por tarefa)"
                ),
                "inferred_remaining_pct": next_pct,
                "inferred_error_pct": None,
                "rate_before_pct_per_usd": None,
                "rate_after_pct_per_usd": round(float(eff_rate), 3),
                "auto_adjusted": False,
                "tasks_in_interval": len(ch),
                "interval_usd": ch_usd,
                "interval_tokens": ch_tokens,
                "models_used": models_used,
                "chats_used": chats_used,
                "primary_chat": primary_chat,
                "has_subagents": has_sub,
                "subagent_models": sub_models,
                "observed_pct_per_usd": None,
                "ewma_after_pct_per_usd": round(float(eff_rate), 3),
            }
        )
        running_pct = next_pct
    return out


def get_calibration_history(
    conn: sqlite3.Connection,
    account_id: str | None = None,
    limit: int = 30,
    include_live_inferences: bool = True,
) -> list[dict[str, object]]:
    """Return chronological quota calibration log enriched with interval tasks, models, USD, EWMA and live inferences."""
    acc_labels = {
        str(r["id"]): str(r["label"])
        for r in conn.execute("SELECT id, label FROM accounts").fetchall()
    }
    params: list[object] = []
    where = ""
    if account_id:
        where = "WHERE account_id = ?"
        params.append(account_id)

    has_inf_cols = _has_snapshot_inference_cols(conn)
    extra_cols = (
        ", inferred_remaining_fraction, inferred_error_pct, rate_before_pct_per_usd, rate_after_pct_per_usd, auto_adjusted"
        if has_inf_cols
        else ""
    )
    rows = conn.execute(
        f"""
        SELECT id, ts, account_id, pool, window_type, remaining_fraction, reset_time, source{extra_cols}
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
    closed_interval_specs: list[dict[str, object]] = []

    for r in rows:
        acc_id = str(r["account_id"])
        pool = str(r["pool"])
        win = str(r["window_type"])
        ts = str(r["ts"])
        rem_pct = round(float(r["remaining_fraction"]) * 100.0, 1)
        key = (acc_id, pool, win)
        prev = prev_by_key.get(key)
        ewma_prev = ewma_by_key.get(key)
        ewma = ewma_prev

        prev_rem_pct: float | None = None
        delta_pct: float | None = None
        is_reset = False
        tasks_in_interval = 0
        interval_usd = 0.0
        interval_tokens = 0
        models_used: list[dict[str, object]] = []
        chats_used: list[dict[str, object]] = []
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
                    COALESCE(SUM(t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0)), 0.0) AS total_usd,
                    COALESCE(SUM(t.input_tokens + t.cache_read_tokens + t.output_tokens), 0) AS total_tok
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND COALESCE(t.ended_at, t.started_at) > ? AND COALESCE(t.ended_at, t.started_at) <= ?
                  AND {pool_filter}
                """,
                (acc_id, prev_ts, ts),
            ).fetchone()
            if agg is not None:
                tasks_in_interval = int(agg["c"] or 0)
                interval_usd = round(float(agg["total_usd"] or 0.0), 4)
                interval_tokens = int(agg["total_tok"] or 0)

            # Fallback to steps_rollup spend when calibration happened mid-task before Stop finalized `tasks`
            if interval_usd <= 0.001 and not is_reset:
                by_m, _ = _query_interval_spend_by_model(conn, acc_id, pool, prev_ts, until_ts=ts)
                if isinstance(by_m, dict) and by_m:
                    step_usd = round(sum(float(info.get("usd") or 0.0) for info in by_m.values()), 4)
                    if step_usd > 0.001:
                        interval_usd = step_usd
                        tasks_in_interval = max(
                            tasks_in_interval,
                            sum(int(info.get("tasks") or 0) for info in by_m.values()),
                        )
                        models_used = [
                            {
                                "model_id": str(mid),
                                "tasks": int(info.get("tasks") or 1),
                                "usd": round(float(info.get("usd") or 0.0), 4),
                            }
                            for mid, info in sorted(
                                by_m.items(),
                                key=lambda kv: float(kv[1].get("usd") or 0.0),
                                reverse=True,
                            )[:4]
                        ]

            m_rows = conn.execute(
                f"""
                SELECT t.model_id, COUNT(*) AS c, ROUND(SUM(t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0)), 4) AS usd
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND COALESCE(t.ended_at, t.started_at) > ? AND COALESCE(t.ended_at, t.started_at) <= ?
                  AND {pool_filter}
                GROUP BY t.model_id
                ORDER BY usd DESC
                LIMIT 4
                """,
                (acc_id, prev_ts, ts),
            ).fetchall()
            if m_rows:
                models_used = [
                    {"model_id": str(mr["model_id"]), "tasks": int(mr["c"] or 0), "usd": float(mr["usd"] or 0.0)}
                    for mr in m_rows
                ]

            c_rows = conn.execute(
                f"""
                SELECT t.conversation_id, COUNT(*) AS c, ROUND(SUM(t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0)), 4) AS usd
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND COALESCE(t.ended_at, t.started_at) > ? AND COALESCE(t.ended_at, t.started_at) <= ?
                  AND {pool_filter}
                GROUP BY t.conversation_id
                ORDER BY usd DESC, c DESC
                LIMIT 4
                """,
                (acc_id, prev_ts, ts),
            ).fetchall()
            chat_ids = [str(cr["conversation_id"]) for cr in c_rows if cr["conversation_id"]]
            chat_meta_map = get_chats_agent_metadata(conn, chat_ids)
            for cr in c_rows:
                cid = str(cr["conversation_id"] or "")
                if not cid:
                    continue
                meta = chat_meta_map.get(cid) or {}
                chats_used.append(
                    {
                        "conversation_id": cid,
                        "chat_short_id": meta.get("chat_short_id", cid[:8]),
                        "chat_title": meta.get("chat_title", ""),
                        "project_name": meta.get("project_name", ""),
                        "repo_name": meta.get("repo_name", ""),
                        "chat_label": meta.get("chat_label", f"Chat {cid[:8]}"),
                        "tasks": int(cr["c"] or 0),
                        "usd": float(cr["usd"] or 0.0),
                        "has_subagents": bool(meta.get("has_subagents", False)),
                        "subagent_count": int(meta.get("subagent_count") or 0),
                        "agent_mode": str(meta.get("agent_mode") or "single"),
                        "subagent_models": list(meta.get("subagent_models") or []),
                    }
                )

            if not is_reset and interval_usd > 0.001:
                if delta_pct > 0:
                    observed_rate = round(delta_pct / interval_usd, 3)
                elif delta_pct == 0 and interval_usd >= 0.25 and rem_pct > 0.0:
                    observed_rate = round(0.45 / interval_usd, 3)
                if observed_rate is not None:
                    if ewma is None:
                        ewma = observed_rate
                    else:
                        rel_err = abs(observed_rate - ewma) / max(ewma, 0.05)
                        alpha = min(0.65, _EWMA_ALPHA + 0.25 * min(1.0, max(0.0, rel_err - 0.25)))
                        ewma = round(alpha * observed_rate + (1.0 - alpha) * ewma, 3)
                    ewma_by_key[key] = ewma

        if not chats_used:
            # Fallback: most recent active primary chat for this account up to snapshot ts
            last_c = conn.execute(
                """
                SELECT t.conversation_id
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.account_id = ?
                  AND t.started_at <= ?
                ORDER BY COALESCE(t.ended_at, t.started_at) DESC
                LIMIT 1
                """,
                (acc_id, ts),
            ).fetchone()
            if last_c is not None and last_c["conversation_id"]:
                cid = str(last_c["conversation_id"])
                meta = get_chats_agent_metadata(conn, [cid]).get(cid) or {}
                chats_used.append(
                    {
                        "conversation_id": cid,
                        "chat_short_id": meta.get("chat_short_id", cid[:8]),
                        "chat_title": meta.get("chat_title", ""),
                        "project_name": meta.get("project_name", ""),
                        "repo_name": meta.get("repo_name", ""),
                        "chat_label": meta.get("chat_label", f"Chat {cid[:8]}"),
                        "tasks": 0,
                        "usd": 0.0,
                        "has_subagents": bool(meta.get("has_subagents", False)),
                        "subagent_count": int(meta.get("subagent_count") or 0),
                        "agent_mode": str(meta.get("agent_mode") or "single"),
                        "subagent_models": list(meta.get("subagent_models") or []),
                    }
                )

        primary_chat = chats_used[0] if chats_used else None
        agg_sub_models = sorted(
            {m for ch in chats_used for m in (ch.get("subagent_models") or [])}
        )
        any_subagents = any(bool(ch.get("has_subagents")) for ch in chats_used)

        inferred_rem_pct: float | None = None
        inferred_err_pct: float | None = None
        rate_before: float | None = None
        rate_after: float | None = None
        auto_adj = False
        if has_inf_cols:
            if r["inferred_remaining_fraction"] is not None:
                inferred_rem_pct = round(float(r["inferred_remaining_fraction"]) * 100.0, 1)
            if r["inferred_error_pct"] is not None:
                inferred_err_pct = round(float(r["inferred_error_pct"]), 1)
            if r["rate_before_pct_per_usd"] is not None:
                rate_before = round(float(r["rate_before_pct_per_usd"]), 3)
            if r["rate_after_pct_per_usd"] is not None:
                rate_after = round(float(r["rate_after_pct_per_usd"]), 3)
            auto_adj = bool(r["auto_adjusted"])

        # Retrospective estimate for historical manual snapshots recorded before inference columns existed
        if (
            inferred_rem_pct is None
            and prev_rem_pct is not None
            and not is_reset
            and interval_usd > 0.001
            and ewma_prev is not None
        ):
            inferred_rem_pct = round(max(0.0, min(100.0, prev_rem_pct - interval_usd * ewma_prev)), 1)
            inferred_err_pct = round(rem_pct - inferred_rem_pct, 1)
            rate_before = round(ewma_prev, 3)
            if ewma is not None:
                rate_after = round(ewma, 3)
            if abs(inferred_err_pct) >= 1.5 and rate_after is not None and rate_before != rate_after:
                auto_adj = True

        src_str = str(r["source"] or "manual")
        origin_kind, origin_label = classify_quota_origin(src_str, has_inferred_consumption=False)
        eval_models = [str(m["model_id"]) for m in models_used if m.get("model_id")]
        inference_eval = (
            score_inference_accuracy(
                real_pct=rem_pct,
                inferred_pct=inferred_rem_pct,
                rate_before=rate_before,
                rate_after=rate_after,
                is_reset=is_reset,
                usd_since=interval_usd,
                models_used=eval_models,
                pool=pool,
                window_type=win,
            )
            if origin_kind == "manual"
            else None
        )
        if (
            include_live_inferences
            and prev is not None
            and not is_reset
            and interval_usd > 0.001
            and inferred_rem_pct is not None
            and rate_before is not None
            and rate_before > 0.0
        ):
            closed_interval_specs.append(
                {
                    "acc_id": acc_id,
                    "acc_label": acc_labels.get(acc_id, acc_id),
                    "pool": pool,
                    "win": win,
                    "since_ts": str(prev["ts"]),
                    "until_ts": ts,
                    "start_pct": float(prev["remaining_pct"]),
                    "target_end_pct": float(inferred_rem_pct),
                    "eff_rate": float(rate_before),
                }
            )
        prev_by_key[key] = {"ts": ts, "remaining_pct": rem_pct}
        entries.append(
            {
                "id": int(r["id"]),
                "is_live_inference": False,
                "ts": ts,
                "account_id": acc_id,
                "account_label": acc_labels.get(acc_id, acc_id),
                "pool": pool,
                "window_type": win,
                "remaining_pct": rem_pct,
                "prev_remaining_pct": prev_rem_pct,
                "delta_pct": delta_pct,
                "is_reset": is_reset,
                "source": src_str,
                "origin_kind": origin_kind,
                "origin_label": origin_label,
                "inferred_remaining_pct": inferred_rem_pct,
                "inferred_error_pct": inferred_err_pct,
                "rate_before_pct_per_usd": rate_before,
                "rate_after_pct_per_usd": rate_after,
                "auto_adjusted": auto_adj,
                "inference_eval": inference_eval,
                "tasks_in_interval": tasks_in_interval,
                "interval_usd": interval_usd,
                "interval_tokens": interval_tokens,
                "models_used": models_used,
                "chats_used": chats_used,
                "primary_chat": primary_chat,
                "has_subagents": any_subagents,
                "subagent_models": agg_sub_models,
                "observed_pct_per_usd": observed_rate,
                "ewma_after_pct_per_usd": round(ewma, 3) if ewma is not None else None,
            }
        )

    # Append task-level inferences (for recent closed intervals + open live intervals)
    # so the history table stays 100% synchronized with the live progression shown in "Agora"
    live_entries: list[dict[str, object]] = []
    if include_live_inferences:
        for spec in closed_interval_specs[-10:]:
            live_entries.extend(
                _build_task_inference_entries(
                    conn,
                    acc_id=str(spec["acc_id"]),
                    acc_label=str(spec["acc_label"]),
                    pool=str(spec["pool"]),
                    win=str(spec["win"]),
                    since_ts=str(spec["since_ts"]),
                    until_ts=str(spec["until_ts"]),
                    start_pct=float(spec["start_pct"]),
                    target_end_pct=float(spec["target_end_pct"]),
                    eff_rate=float(spec["eff_rate"]),
                    is_open_interval=False,
                )
            )
        now_dt = datetime.now(timezone.utc)
        for (acc_id, pool, win), last_snap in prev_by_key.items():
            last_ts = str(last_snap["ts"])
            last_pct = float(last_snap["remaining_pct"])
            last_dt = _parse_iso(last_ts)
            window_delta = timedelta(days=7) if win == "weekly" else timedelta(hours=5)
            auto_rolled = last_dt is not None and (now_dt - last_dt) >= window_delta
            eff_base_pct = 100.0 if auto_rolled else last_pct
            eff_since_ts = (
                (now_dt - window_delta).strftime("%Y-%m-%dT%H:%M:%SZ")
                if auto_rolled
                else last_ts
            )
            cons = _estimate_window_consumption(conn, acc_id, pool, win, eff_since_ts)
            usd_since = float(cons["usd"])
            if usd_since <= 0.001:
                continue
            est_rem = round(max(0.0, min(100.0, eff_base_pct - float(cons["est_drop_pct"]))), 1)
            open_steps = _build_task_inference_entries(
                conn,
                acc_id=acc_id,
                acc_label=acc_labels.get(acc_id, acc_id),
                pool=pool,
                win=win,
                since_ts=eff_since_ts,
                until_ts=None,
                start_pct=eff_base_pct,
                target_end_pct=est_rem,
                eff_rate=float(cons["effective_rate"]),
                is_open_interval=True,
                auto_rolled=auto_rolled,
            )
            if open_steps:
                live_entries.extend(open_steps)
                continue
            est_delta = round(eff_base_pct - est_rem, 1)
            live_ts = str(cons.get("last_task_ts") or _utc_now_iso())
            live_entries.append(
                {
                    "id": None,
                    "is_live_inference": True,
                    "ts": live_ts,
                    "account_id": acc_id,
                    "account_label": acc_labels.get(acc_id, acc_id),
                    "pool": pool,
                    "window_type": win,
                    "remaining_pct": est_rem,
                    "prev_remaining_pct": eff_base_pct,
                    "delta_pct": est_delta,
                    "is_reset": auto_rolled,
                    "source": "live_inference",
                    "origin_kind": "inferred",
                    "origin_label": "Inferida (algoritmo · ao vivo)",
                    "inferred_remaining_pct": est_rem,
                    "inferred_error_pct": None,
                    "rate_before_pct_per_usd": None,
                    "rate_after_pct_per_usd": round(float(cons["effective_rate"]), 3),
                    "auto_adjusted": False,
                    "tasks_in_interval": int(cons["tasks"]),
                    "interval_usd": usd_since,
                    "interval_tokens": 0,
                    "models_used": [],
                    "chats_used": [],
                    "primary_chat": None,
                    "has_subagents": False,
                    "subagent_models": [],
                    "observed_pct_per_usd": None,
                    "ewma_after_pct_per_usd": round(float(cons["effective_rate"]), 3),
                }
            )
        live_entries.sort(key=lambda item: str(item.get("ts") or ""), reverse=True)

    entries.reverse()
    max_entries = max(1, int(limit))
    kept_closed = entries[:max_entries]
    combined = live_entries + kept_closed
    combined.sort(
        key=lambda item: (
            str(item.get("ts") or ""),
            2 if item.get("source") == "live_inference" else (1 if not item.get("is_live_inference") else 0),
        ),
        reverse=True,
    )
    return combined[: max(max_entries, len(kept_closed) + min(len(live_entries), 60))]


_CONCURRENCY_CATEGORY_PRIORITY: dict[str, float] = {
    "plan_design": 1.00,
    "debug_fix": 0.95,
    "db_schema": 0.90,
    "backend_logic": 0.85,
    "ui_frontend": 0.80,
    "research_explore": 0.55,
    "test_verify": 0.45,
    "docs_config": 0.35,
    "git_release": 0.35,
    # Archetype fallbacks
    "planning": 0.95,
    "plan": 0.95,
    "review": 0.90,
    "debug": 0.90,
    "refactor": 0.85,
    "code_edit": 0.78,
    "research": 0.55,
    "ops": 0.40,
    "chat": 0.40,
}


def compute_pool_concurrency(
    conn: sqlite3.Connection,
    account_id: str,
    *,
    window_minutes: int = 15,
    now_iso: str | None = None,
    priority_chat_ids: set[str] | None = None,
) -> dict[str, object]:
    """Measure concurrent independent primary chats and active subagents/workers per pool,
    projecting combined pool velocity (%/h), in-flight quota reservation, Time-To-Exhaustion (TTE),
    and marginal priority actions across active chats.
    """
    now_dt = _parse_iso(now_iso) if now_iso else datetime.now(timezone.utc)
    if now_dt is None:
        now_dt = datetime.now(timezone.utc)
    cutoff_recent = (now_dt - timedelta(minutes=max(5, int(window_minutes)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    cutoff_inflight = (now_dt - timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    now_str = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    prio_set = priority_chat_ids or set()

    # Discover active primary chats & active subagent workers across both pools
    try:
        recent_rows = conn.execute(
            """
            SELECT
                t.conversation_id,
                COALESCE(s.is_subagent, 0) AS is_subagent,
                COALESCE(NULLIF(s.chat_title, ''), NULLIF(s.repo_name, ''), NULLIF(s.project_name, ''), '') AS chat_name,
                COALESCE(NULLIF(s.repo_name, ''), NULLIF(s.project_name, ''), '') AS project_scope,
                t.model_id,
                t.tier,
                COALESCE(NULLIF(t.task_category, ''), t.task_archetype, 'chat') AS cat_key,
                t.started_at,
                t.ended_at,
                t.usd_equivalent,
                t.context_after_tokens
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE t.account_id = ?
              AND (
                  COALESCE(t.ended_at, t.started_at) >= ?
                  OR (t.ended_at IS NULL AND t.started_at >= ?)
              )
            ORDER BY COALESCE(t.ended_at, t.started_at) DESC, t.task_seq DESC
            """,
            (account_id, cutoff_recent, cutoff_inflight),
        ).fetchall()
    except sqlite3.OperationalError:
        recent_rows = []

    # Latest active task per conversation_id
    latest_by_conv: dict[str, dict[str, object]] = {}
    inflight_convs: set[str] = set()
    for r in recent_rows:
        cid = str(r["conversation_id"] or "")
        if not cid:
            continue
        if r["ended_at"] is None:
            inflight_convs.add(cid)
        if cid in latest_by_conv:
            continue
        mid = str(r["model_id"] or "")
        low = mid.lower()
        pool = "claude_gpt" if ("claude" in low or "gpt" in low) else "gemini"
        latest_by_conv[cid] = {
            "conversation_id": cid,
            "is_subagent": bool(int(r["is_subagent"] or 0)),
            "chat_label": str(r["chat_name"] or "").strip() or f"Chat {cid[:8]}",
            "project_scope": str(r["project_scope"] or "").strip() or "Workspace avulso",
            "chat_short_id": cid[:8],
            "model_id": mid,
            "tier": str(r["tier"] or "unknown"),
            "pool": pool,
            "category": str(r["cat_key"] or "chat").lower(),
            "in_flight": cid in inflight_convs,
            "last_ts": str(r["ended_at"] or r["started_at"] or ""),
            "last_usd": float(r["usd_equivalent"] or 0.0),
            "context_tokens": int(r["context_after_tokens"] or 0),
        }

    # Supplement with recent step-level activity (catches active chats after account switch or mid-turn)
    if _has_steps_pricing_cols(conn):
        try:
            step_convs = conn.execute(
                """
                WITH ranked AS (
                    SELECT
                        sr.conversation_id,
                        sr.model_id,
                        sr.pool,
                        sr.ts,
                        ROW_NUMBER() OVER (PARTITION BY sr.conversation_id ORDER BY sr.ts DESC, sr.id DESC) AS rn
                    FROM steps_rollup sr
                    WHERE sr.account_id = ?
                      AND sr.ts >= ?
                      AND sr.ts <= ?
                ),
                totals AS (
                    SELECT
                        sr.conversation_id,
                        MAX(sr.ts) AS last_ts,
                        SUM(COALESCE(sr.step_usd, 0.0)) AS recent_usd
                    FROM steps_rollup sr
                    WHERE sr.account_id = ?
                      AND sr.ts >= ?
                      AND sr.ts <= ?
                    GROUP BY sr.conversation_id
                )
                SELECT
                    t.conversation_id,
                    COALESCE(s.is_subagent, 0) AS is_subagent,
                    COALESCE(NULLIF(s.chat_title, ''), NULLIF(s.repo_name, ''), NULLIF(s.project_name, ''), '') AS chat_name,
                    COALESCE(NULLIF(s.repo_name, ''), NULLIF(s.project_name, ''), '') AS project_scope,
                    r.model_id,
                    r.pool,
                    t.last_ts,
                    t.recent_usd
                FROM totals t
                JOIN ranked r ON r.conversation_id = t.conversation_id AND r.rn = 1
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                ORDER BY t.last_ts DESC
                """,
                (account_id, cutoff_recent, now_str, account_id, cutoff_recent, now_str),
            ).fetchall()
        except sqlite3.OperationalError:
            step_convs = []
        for sr in step_convs:
            cid = str(sr["conversation_id"] or "")
            if not cid or cid in latest_by_conv:
                continue
            mid = str(sr["model_id"] or "")
            low = mid.lower()
            pool = str(sr["pool"] or "") or ("claude_gpt" if ("claude" in low or "gpt" in low) else "gemini")
            latest_by_conv[cid] = {
                "conversation_id": cid,
                "is_subagent": bool(int(sr["is_subagent"] or 0)),
                "chat_label": str(sr["chat_name"] or "").strip() or f"Chat {cid[:8]}",
                "project_scope": str(sr["project_scope"] or "").strip() or "Workspace avulso",
                "chat_short_id": cid[:8],
                "model_id": mid,
                "tier": "T2" if "medium" in low or "low" in low else ("T1" if "high" in low or "opus" in low else "T3"),
                "pool": pool,
                "category": "code_edit",
                "in_flight": False,
                "last_ts": str(sr["last_ts"] or ""),
                "last_usd": float(sr["recent_usd"] or 0.0),
                "context_tokens": 0,
            }

    # Build per-pool concurrency & pacing telemetry
    pools_out: dict[str, dict[str, object]] = {}
    for pool in ("gemini", "claude_gpt"):
        primaries = [
            c for c in latest_by_conv.values()
            if c["pool"] == pool and not c["is_subagent"]
        ]
        workers = [
            c for c in latest_by_conv.values()
            if c["pool"] == pool and c["is_subagent"]
        ]
        n_primary = len(primaries)
        n_workers = len(workers)
        n_eff = round(n_primary + 0.5 * n_workers, 2)

        # Recent spend in window_minutes using step-level attribution
        cons_recent = _estimate_window_consumption(
            conn, account_id, pool, "5h", cutoff_recent, until_ts=now_str
        )
        recent_usd = float(cons_recent["usd"])
        recent_drop_pct = float(cons_recent["est_drop_pct"])
        eff_rate = float(cons_recent["effective_rate"])
        velocity_pct_per_hour = round(recent_drop_pct * (60.0 / max(5.0, float(window_minutes))), 2)

        # Estimate in-flight quota reservation for open tasks (ended_at IS NULL)
        inflight_count = sum(1 for c in primaries if c["in_flight"])
        avg_inflight_usd = (
            sum(max(0.08, float(c["last_usd"])) for c in primaries if c["in_flight"]) / inflight_count
            if inflight_count > 0
            else 0.0
        )
        inflight_reserved_pct = round(
            min(15.0, inflight_count * avg_inflight_usd * eff_rate * 0.5), 2
        )

        # Current 5h quota remaining & reset_time (with roll-over on expired snapshots)
        snap_row = conn.execute(
            """
            SELECT ts, remaining_fraction, reset_time
            FROM quota_snapshots
            WHERE account_id = ? AND pool = ? AND window_type = '5h'
            ORDER BY ts DESC, id DESC LIMIT 1
            """,
            (account_id, pool),
        ).fetchone()
        rem_pct: float | None = None
        reset_time: str | None = None
        if snap_row is not None:
            snap_ts = str(snap_row["ts"] or "")
            snap_dt = _parse_iso(snap_ts)
            snap_rem_pct = float(snap_row["remaining_fraction"]) * 100.0
            reset_time = str(snap_row["reset_time"] or "") or None
            reset_dt = _parse_iso(reset_time)
            win_delta = timedelta(hours=5)
            if reset_dt is not None and now_dt >= reset_dt:
                snap_rem_pct = 100.0
                snap_ts = reset_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                reset_time = None
            elif reset_dt is None and snap_dt is not None and (now_dt - snap_dt) >= win_delta:
                snap_rem_pct = 100.0
                snap_ts = (now_dt - win_delta).strftime("%Y-%m-%dT%H:%M:%SZ")
            cons_since_snap = _estimate_window_consumption(
                conn, account_id, pool, "5h", snap_ts, until_ts=now_str
            )
            rem_pct = round(max(0.0, min(100.0, snap_rem_pct - float(cons_since_snap["est_drop_pct"]))), 1)
        time_to_reset_min: int | None = None
        if reset_time:
            rt_dt = _parse_iso(reset_time)
            if rt_dt is not None:
                secs_left = (rt_dt - now_dt).total_seconds()
                if secs_left > 0:
                    time_to_reset_min = int(round(secs_left / 60.0))

        eff_rem_pct = (
            round(max(0.0, rem_pct - inflight_reserved_pct), 1)
            if rem_pct is not None
            else None
        )

        tte_min: int | None = None
        rho_conc: float | None = None
        if eff_rem_pct is not None and velocity_pct_per_hour > 0.1:
            tte_min = int(round((eff_rem_pct / velocity_pct_per_hour) * 60.0))
            if time_to_reset_min is not None and time_to_reset_min > 0:
                rho_conc = round(time_to_reset_min / max(1.0, float(tte_min)), 2)

        # Classify concurrency pressure status
        if eff_rem_pct is not None and eff_rem_pct <= 10.0:
            status = "critical"
        elif rho_conc is not None and rho_conc >= 1.35:
            status = "critical"
        elif rho_conc is not None and rho_conc >= 1.05:
            status = "pressure"
        elif n_primary >= 2 or (rho_conc is not None and rho_conc >= 0.85):
            status = "elevated"
        else:
            status = "calm"

        # Rank active chats by marginal priority & assign differentiated actions
        chat_items: list[dict[str, object]] = []
        for ch in primaries:
            cid = str(ch["conversation_id"])
            cat = str(ch["category"])
            base_prio = _CONCURRENCY_CATEGORY_PRIORITY.get(cat, 0.65)
            is_pinned_prio = cid in prio_set
            prio_score = round(1.25 if is_pinned_prio else base_prio, 2)
            tier = str(ch["tier"])
            under_pressure = status in ("pressure", "critical") or (
                n_primary >= 2 and eff_rem_pct is not None and eff_rem_pct < 35.0
            )
            if under_pressure:
                if prio_score >= 0.80:
                    action = (
                        "Manter (prioritário)"
                        if tier in ("T1", "T2")
                        else "Manter T3 (prioritário)"
                    )
                    action_tone = "ok"
                elif tier in ("T1", "T2"):
                    action = "Rebaixar p/ T3 (Hydrogen)"
                    action_tone = "warn"
                else:
                    action = "Manter econômico (T3)"
                    action_tone = "ok"
            else:
                action = "Alinhado"
                action_tone = "subtle"

            chat_items.append(
                {
                    **ch,
                    "priority_score": prio_score,
                    "is_priority_pinned": is_pinned_prio,
                    "recommended_action": action,
                    "action_tone": action_tone,
                }
            )
        chat_items.sort(key=lambda x: (float(x["priority_score"]), str(x["last_ts"])), reverse=True)

        pools_out[pool] = {
            "pool": pool,
            "active_primary_count": n_primary,
            "active_worker_count": n_workers,
            "effective_streams": n_eff,
            "inflight_count": inflight_count,
            "inflight_reserved_pct": inflight_reserved_pct,
            "recent_usd_15m": round(recent_usd, 4),
            "recent_drop_pct_15m": round(recent_drop_pct, 2),
            "velocity_pct_per_hour": velocity_pct_per_hour,
            "rem_5h_pct": rem_pct,
            "effective_rem_5h_pct": eff_rem_pct,
            "time_to_reset_min": time_to_reset_min,
            "tte_min": tte_min,
            "rho_conc": rho_conc,
            "status": status,
            "active_chats": chat_items,
        }

    # Analyze workspace isolation across active primary chats
    all_primaries = [
        c for c in latest_by_conv.values() if not c["is_subagent"]
    ]
    proj_counts: dict[str, int] = {}
    proj_display: dict[str, str] = {}
    for ch in all_primaries:
        raw_scope = str(ch.get("project_scope") or "").strip()
        if raw_scope and raw_scope != "Workspace avulso":
            p_key = raw_scope.lower()
            proj_counts[p_key] = proj_counts.get(p_key, 0) + 1
            proj_display.setdefault(p_key, raw_scope)
        else:
            # Chats without a known project/repo are treated as distinct isolated workspaces
            u_key = f"chat:{ch['chat_short_id']}"
            proj_counts[u_key] = 1
            proj_display[u_key] = str(ch.get("chat_label") or f"Chat {ch['chat_short_id']}")

    distinct_projects = [proj_display[k] for k in sorted(proj_counts.keys())]
    same_project_clusters = [
        {"project": proj_display[k], "count": cnt}
        for k, cnt in sorted(proj_counts.items())
        if cnt >= 2
    ]
    can_combine_in_orchestrator = bool(same_project_clusters)
    isolation_note: str | None = None
    if len(all_primaries) >= 2:
        if not same_project_clusters:
            proj_list_txt = ", ".join(distinct_projects[:4])
            if len(distinct_projects) > 4:
                proj_list_txt += f" +{len(distinct_projects) - 4}"
            isolation_note = (
                f"Projetos independentes ({proj_list_txt}): não combinar em um mesmo Orquestrador — "
                "gerencie a cota por chat (ajustando tier ou distribuindo entre pools)."
            )
        else:
            cl_txt = ", ".join(f"{c['project']} ({c['count']})" for c in same_project_clusters[:3])
            isolation_note = (
                f"Mesmo projeto com múltiplos chats ({cl_txt}): podem ser coordenados se forem etapas da mesma entrega."
            )
    workspace_isolation: dict[str, object] = {
        "distinct_project_count": len(distinct_projects),
        "distinct_projects": distinct_projects,
        "same_project_clusters": same_project_clusters,
        "can_combine_in_orchestrator": can_combine_in_orchestrator,
        "isolation_note": isolation_note,
    }

    # Cross-pool spillover hint
    gem = pools_out["gemini"]
    cla = pools_out["claude_gpt"]
    spillover_hint: str | None = None
    gem_pressured = gem["status"] in ("pressure", "critical") or (
        gem["rem_5h_pct"] is not None and float(gem["rem_5h_pct"]) < 25.0
    )
    cla_pressured = cla["status"] in ("pressure", "critical") or (
        cla["rem_5h_pct"] is not None and float(cla["rem_5h_pct"]) < 25.0
    )
    cla_free = cla["rem_5h_pct"] is None or float(cla["rem_5h_pct"]) >= 50.0
    gem_free = gem["rem_5h_pct"] is None or float(gem["rem_5h_pct"]) >= 50.0
    if gem_pressured and cla_free and not cla_pressured:
        if len(all_primaries) >= 2 and not can_combine_in_orchestrator:
            proj_txt = ", ".join(distinct_projects[:3])
            spillover_hint = (
                f"Pool Gemini sob pressão com projetos independentes ({proj_txt}): "
                "mova 1 dos chats para Claude/GPT (folga), mantendo cada projeto em seu próprio chat."
            )
        else:
            spillover_hint = (
                "Pool Gemini sob pressão enquanto Claude/GPT tem folga: "
                "considere mover tarefas críticas para Claude ou usar Orchestrator Cross-Pool neste chat."
            )
    elif cla_pressured and gem_free and not gem_pressured:
        spillover_hint = (
            "Pool Claude/GPT sob pressão enquanto Gemini tem folga: "
            "prefira Gemini 4 Neon/Hydrogen nos chats paralelos."
        )

    return {
        "ts": now_str,
        "account_id": account_id,
        "window_minutes": window_minutes,
        "total_active_primary": int(gem["active_primary_count"]) + int(cla["active_primary_count"]),
        "total_active_workers": int(gem["active_worker_count"]) + int(cla["active_worker_count"]),
        "pools": pools_out,
        "workspace_isolation": workspace_isolation,
        "spillover_hint": spillover_hint,
    }
