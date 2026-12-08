from __future__ import annotations

import json
import sqlite3
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from core import drift, quota, scheduler

_UTC_MINUS_3 = timezone(timedelta(hours=-3))
_DEFAULT_SAFE_CEILING = 150_000


def _cutoff_iso(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val) if val is not None else default
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val) if val is not None else default
    except (TypeError, ValueError):
        return default


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def compute_context_tax(
    conn: sqlite3.Connection,
    context_report: dict[str, Any] | None = None,
    *,
    days: int = 30,
) -> dict[str, Any]:
    """1. Context Tax: fixed Turn-0 overhead (MCP tools + rules + system) & recurring cost."""
    cr = context_report if isinstance(context_report, dict) else {}
    sections = cr.get("sections") if isinstance(cr.get("sections"), dict) else {}
    mcp_toks = _safe_int(sections.get("mcp_tools") or cr.get("mcp_tools_tokens"), 0)
    rules_toks = _safe_int(sections.get("rules") or cr.get("rules_tokens"), 0)
    sys_toks = _safe_int(sections.get("system") or cr.get("system_tokens"), 0)
    tool_out_toks = _safe_int(sections.get("tool_outputs") or cr.get("tool_outputs_tokens"), 0)
    total_toks = _safe_int(cr.get("total_tokens"), mcp_toks + rules_toks + sys_toks + tool_out_toks)
    fixed_toks = mcp_toks + rules_toks + sys_toks

    since = _cutoff_iso(days)
    row = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(usd_equivalent), 0.0) AS usd FROM tasks WHERE started_at >= ?",
        (since,),
    ).fetchone()
    task_count = _safe_int(row["n"] if row else 0)
    total_usd = _safe_float(row["usd"] if row else 0.0)

    fixed_share = (fixed_toks / total_toks) if total_toks > 0 else 0.0
    est_tax_usd = round(total_usd * min(0.5, fixed_share), 4)
    return {
        "has_context_report": bool(cr),
        "turn0_fixed_tokens": fixed_toks,
        "mcp_tools_tokens": mcp_toks,
        "rules_tokens": rules_toks,
        "system_tokens": sys_toks,
        "tool_outputs_tokens": tool_out_toks,
        "total_tokens": total_toks,
        "fixed_share_pct": round(fixed_share * 100.0, 1),
        "est_period_tax_usd": est_tax_usd,
        "tasks_in_period": task_count,
    }


def compute_context_rot_curves(
    conn: sqlite3.Connection,
    *,
    days: int = 60,
) -> dict[str, Any]:
    """3. Context Rot Curves: tool-normalized error rate by context bucket per model + empirical safe ceiling."""
    since = _cutoff_iso(days)
    rows = conn.execute(
        """
        SELECT model_id, context_after_tokens, tool_calls, tool_error_count, semantic_correction_flag, usd_equivalent
        FROM tasks
        WHERE started_at >= ? AND COALESCE(model_id, '') != ''
        """,
        (since,),
    ).fetchall()

    buckets = [
        ("0-50k", 0, 50_000),
        ("50k-100k", 50_000, 100_000),
        ("100k-150k", 100_000, 150_000),
        ("150k-200k", 150_000, 200_000),
        ("200k+", 200_000, 10_000_000),
    ]
    # Tuple per task: (ctx_tokens, tool_calls, tool_errors, is_rework)
    by_model: dict[str, dict[str, list[tuple[int, int, int, int]]]] = defaultdict(lambda: defaultdict(list))
    for r in rows:
        mid = str(r["model_id"])
        ctx = _safe_int(r["context_after_tokens"], 0)
        t_calls = max(1, _safe_int(r["tool_calls"], 0))
        t_errs = max(0, _safe_int(r["tool_error_count"], 0))
        rework = 1 if (t_errs >= 3 or _safe_int(r["semantic_correction_flag"]) > 0) else 0
        for label, lo, hi in buckets:
            if lo <= ctx < hi:
                by_model[mid][label].append((ctx, t_calls, t_errs, rework))
                break

    models_out: dict[str, Any] = {}
    for mid, bmap in by_model.items():
        curve: list[dict[str, Any]] = []
        total_n = 0
        safe_ceiling = _DEFAULT_SAFE_CEILING
        base_rate: float | None = None
        for label, lo, hi in buckets:
            pts = bmap.get(label, [])
            n = len(pts)
            total_n += n
            sum_tools = sum(tc for _, tc, _, _ in pts)
            sum_errs = sum(te for _, _, te, _ in pts)
            sum_rework = sum(rw for _, _, _, rw in pts)
            err_rate = (sum_errs / sum_tools) if sum_tools > 0 else 0.0
            rework_rate = (sum_rework / n) if n > 0 else 0.0
            if base_rate is None and n >= 2:
                base_rate = err_rate
            if n >= 3 and base_rate is not None and err_rate >= max(0.08, base_rate * 1.8) and lo >= 100_000:
                safe_ceiling = min(safe_ceiling, lo)
            curve.append(
                {
                    "bucket": label,
                    "samples": n,
                    "tool_calls": sum_tools,
                    "tool_errors": sum_errs,
                    "error_rate_pct": round(err_rate * 100.0, 2),
                    "rework_rate_pct": round(rework_rate * 100.0, 1),
                }
            )
        if total_n < 6:
            safe_ceiling = _DEFAULT_SAFE_CEILING
        models_out[mid] = {
            "total_samples": total_n,
            "empirical_safe_ceiling_tokens": safe_ceiling,
            "buckets": curve,
        }

    return {
        "days": days,
        "metric": "errors_per_100_tool_calls",
        "default_safe_ceiling_tokens": _DEFAULT_SAFE_CEILING,
        "models": models_out,
    }


def advise_context_action(
    conn: sqlite3.Connection,
    conversation_id: str,
    context_report: dict[str, Any] | None = None,
    matrix: dict[str, Any] | None = None,
    *,
    remaining_steps: int | None = None,
    model_id: str = "",
) -> dict[str, Any]:
    """2. Compact vs New Chat vs Continue ROI advisor."""
    cr = context_report if isinstance(context_report, dict) else {}
    sections = cr.get("sections") if isinstance(cr.get("sections"), dict) else {}
    total_toks = _safe_int(cr.get("total_tokens"), 0)
    tool_out_toks = _safe_int(sections.get("tool_outputs") or cr.get("tool_outputs_tokens"), 0)

    compaction_count = 0
    if conversation_id:
        srow = conn.execute(
            "SELECT compaction_count FROM sessions WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        if srow:
            compaction_count = _safe_int(srow["compaction_count"], 0)

    if remaining_steps is None:
        if conversation_id:
            crow = conn.execute(
                "SELECT COUNT(*) AS n FROM checklist_steps WHERE conversation_id = ? AND status IN ('pending', 'in_progress')",
                (conversation_id,),
            ).fetchone()
            rem_steps = _safe_int(crow["n"] if crow else 0, 0)
        else:
            rem_steps = 0
    else:
        rem_steps = max(0, int(remaining_steps))

    rot = compute_context_rot_curves(conn)
    ceiling = _DEFAULT_SAFE_CEILING
    if model_id and model_id in rot["models"]:
        ceiling = _safe_int(rot["models"][model_id]["empirical_safe_ceiling_tokens"], _DEFAULT_SAFE_CEILING)

    tool_share = (tool_out_toks / total_toks) if total_toks > 0 else 0.0
    action = "continue"
    reason = "Contexto dentro da faixa segura ou tarefa quase concluída."
    handoff_snippet = ""

    if total_toks >= ceiling and rem_steps > 1:
        if compaction_count >= 2:
            action = "new_chat"
            reason = (
                f"Contexto em {round(total_toks / 1000)}k tokens com {compaction_count} compactações prévias "
                f"e {rem_steps} passos restantes; abra novo chat para evitar degradação."
            )
            handoff_snippet = (
                f"Continuando conversa {conversation_id or 'atual'} ({rem_steps} passos restantes). "
                "Leia o estado atual dos arquivos modificados e prossiga diretamente sem reexplorar o histórico."
            )
        elif tool_share > 0.50:
            action = "compact"
            reason = (
                f"Contexto em {round(total_toks / 1000)}k tokens ({round(tool_share * 100)}% outputs de ferramentas) "
                f"com {rem_steps} passos restantes; /compact recupera espaço mantendo cache."
            )
        else:
            action = "new_chat"
            reason = (
                f"Contexto em {round(total_toks / 1000)}k tokens acima do teto empírico ({round(ceiling / 1000)}k) "
                f"com {rem_steps} passos restantes."
            )
            handoff_snippet = (
                f"Continuando conversa {conversation_id or 'atual'} em chat limpo ({rem_steps} passos restantes)."
            )

    return {
        "action": action,
        "reason": reason,
        "total_tokens": total_toks,
        "safe_ceiling_tokens": ceiling,
        "compaction_count": compaction_count,
        "remaining_steps": rem_steps,
        "tool_outputs_share_pct": round(tool_share * 100.0, 1),
        "handoff_snippet": handoff_snippet,
    }


def _pool_for_model(model_id: str) -> str:
    low = str(model_id or "").lower()
    if any(tok in low for tok in ("claude", "gpt", "o1", "o3", "o4")):
        return "claude_gpt"
    return "gemini"


def _build_hist_rate_lookup(conn: sqlite3.Connection) -> tuple[dict[tuple[str, str], float], list[str], str]:
    """Return {(account_id, pool): hist_pct_per_usd_5h}, plan_tiers_present, and human plan label."""
    rate_cache: dict[tuple[str, str], float] = {}
    plans_seen: list[str] = []
    for row in conn.execute("SELECT id, plan_tier FROM accounts ORDER BY id").fetchall():
        aid = str(row["id"])
        pt = str(row["plan_tier"] or "pro").strip().lower()
        if pt not in plans_seen:
            plans_seen.append(pt)
        for pool in ("gemini", "claude_gpt"):
            r, _, _ = quota.get_historical_pct_per_usd(conn, aid, pool, "5h")
            rate_cache[(aid, pool)] = float(r)
    label_map = {"free": "Free", "pro": "Pro", "team": "Team", "ultra": "Ultra"}
    plan_label = " + ".join(label_map.get(p, p.capitalize()) for p in plans_seen) if plans_seen else "Pro"
    return rate_cache, plans_seen, plan_label


def compute_waste_anatomy(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
) -> dict[str, Any]:
    """4. Waste Anatomy: 6 slices summing to 100% + per-task (account, plan, pool) quota % + top 2 recovery tips."""
    since = _cutoff_iso(days)
    rows = conn.execute(
        """
        SELECT account_id, model_id, usd_equivalent, context_after_tokens, tool_error_count,
               semantic_correction_flag, edited_files_json, tier, task_archetype, extra_json
        FROM tasks
        WHERE started_at >= ?
        """,
        (since,),
    ).fetchall()
    rate_map, _plans_seen, plan_label = _build_hist_rate_lookup(conn)
    fallback_rate = next(iter(rate_map.values()), 3.2)

    def _task_rate(aid: str, mid: str) -> float:
        return rate_map.get((aid, _pool_for_model(mid)), fallback_rate)

    total_usd = sum(_safe_float(r["usd_equivalent"]) for r in rows)
    total_q = sum(
        _safe_float(r["usd_equivalent"]) * _task_rate(str(r["account_id"] or ""), str(r["model_id"] or ""))
        for r in rows
    )
    if total_usd <= 0.0:
        empty_slices = [
            {"key": k, "label": lbl, "usd": 0.0, "quota_pct_5h": 0.0, "pct": 0.0}
            for k, lbl in (
                ("productive", "Trabalho produtivo"),
                ("long_context", "Contexto >200k"),
                ("rework_errors", "Retrabalho / erros"),
                ("file_thrash", "Thrash de arquivos"),
                ("cache_miss", "Cache miss"),
                ("over_tiering", "Over-tiering"),
            )
        ]
        return {
            "days": days,
            "total_usd": 0.0,
            "waste_usd": 0.0,
            "total_quota_pct_5h": 0.0,
            "waste_quota_pct_5h": 0.0,
            "plan_label": plan_label,
            "slices": empty_slices,
            "recovery_tips": [],
        }

    cache_miss_rows = conn.execute(
        """
        SELECT s.account_id, sr.model_id, COALESCE(SUM(sr.step_usd), 0.0) AS usd
        FROM steps_rollup sr
        LEFT JOIN sessions s ON s.conversation_id = sr.conversation_id
        WHERE sr.ts >= ? AND sr.cache_miss = 1
        GROUP BY s.account_id, sr.model_id
        """,
        (since,),
    ).fetchall()
    raw_cache_miss = sum(_safe_float(r["usd"]) for r in cache_miss_rows)
    raw_cache_miss_q = sum(
        _safe_float(r["usd"]) * _task_rate(str(r["account_id"] or ""), str(r["model_id"] or ""))
        for r in cache_miss_rows
    )

    long_ctx = 0.0
    long_ctx_q = 0.0
    rework = 0.0
    rework_q = 0.0
    thrash = 0.0
    thrash_q = 0.0
    over_tier = 0.0
    over_tier_q = 0.0
    for r in rows:
        u = _safe_float(r["usd_equivalent"])
        q = u * _task_rate(str(r["account_id"] or ""), str(r["model_id"] or ""))
        if _safe_int(r["context_after_tokens"]) > 200_000:
            long_ctx += u * 0.25
            long_ctx_q += q * 0.25
        if _safe_int(r["tool_error_count"]) > 0 or _safe_int(r["semantic_correction_flag"]) > 0:
            rework += u * 0.20
            rework_q += q * 0.20
        thr_cnt = 0
        try:
            ex = json.loads(str(r["extra_json"] or "{}"))
            if isinstance(ex, dict):
                thr_cnt = _safe_int(ex.get("file_thrash_count"), 0)
        except (ValueError, TypeError):
            pass
        if thr_cnt == 0:
            try:
                ef = json.loads(str(r["edited_files_json"] or "{}"))
                if isinstance(ef, dict):
                    thr_cnt = max((_safe_int(v) for v in ef.values()), default=0)
            except (ValueError, TypeError):
                pass
        if thr_cnt >= 3:
            thrash += u * 0.15
            thrash_q += q * 0.15
        if str(r["tier"] or "").upper() == "T1" and str(r["task_archetype"] or "") in ("tests", "docs", "quick_fix"):
            over_tier += u * 0.20
            over_tier_q += q * 0.20

    cache_miss = min(raw_cache_miss, total_usd * 0.35)
    cm_ratio = (cache_miss / raw_cache_miss) if raw_cache_miss > 0.0 else 0.0
    cache_miss_q = raw_cache_miss_q * cm_ratio

    waste_raw = long_ctx + rework + thrash + cache_miss + over_tier
    waste_raw_q = long_ctx_q + rework_q + thrash_q + cache_miss_q + over_tier_q
    if waste_raw > total_usd * 0.90:
        scale = (total_usd * 0.90) / waste_raw
        long_ctx *= scale
        rework *= scale
        thrash *= scale
        cache_miss *= scale
        over_tier *= scale
        long_ctx_q *= scale
        rework_q *= scale
        thrash_q *= scale
        cache_miss_q *= scale
        over_tier_q *= scale
        waste_raw = long_ctx + rework + thrash + cache_miss + over_tier
        waste_raw_q = long_ctx_q + rework_q + thrash_q + cache_miss_q + over_tier_q

    productive = max(0.0, total_usd - waste_raw)
    productive_q = max(0.0, total_q - waste_raw_q)
    raw_slices = [
        ("productive", "Trabalho produtivo", productive, productive_q),
        ("long_context", "Contexto >200k", long_ctx, long_ctx_q),
        ("rework_errors", "Retrabalho / erros", rework, rework_q),
        ("file_thrash", "Thrash de arquivos", thrash, thrash_q),
        ("cache_miss", "Cache miss", cache_miss, cache_miss_q),
        ("over_tiering", "Over-tiering", over_tier, over_tier_q),
    ]
    slices = [
        {
            "key": k,
            "label": lbl,
            "usd": round(u, 4),
            "quota_pct_5h": round(q_val, 1),
            "pct": round((u / total_usd) * 100.0, 1),
        }
        for k, lbl, u, q_val in raw_slices
    ]
    # Normalize rounding drift on the largest slice so sum == 100.0
    diff = round(100.0 - sum(s["pct"] for s in slices), 1)
    if slices and abs(diff) <= 0.5:
        slices[0]["pct"] = round(slices[0]["pct"] + diff, 1)

    tip_map = {
        "long_context": "Use /compact ou novo chat antes de cruzar 150k–200k tokens para evitar tarifa de contexto longo.",
        "rework_errors": "Especifique critérios de aceitação e rode testes focalizados antes de editar em lote.",
        "file_thrash": "Planeje alterações estruturais antes de editar repetidamente o mesmo arquivo.",
        "cache_miss": "Evite trocar de modelo no meio de conversas longas; agrupe tarefas do mesmo tier.",
        "over_tiering": "Roteie testes, docs e ajustes simples para T3 (Hydrogen) em vez de T1.",
    }
    ranked_waste = sorted(
        [(k, u) for k, _, u, _ in raw_slices if k != "productive" and u > 0.0],
        key=lambda kv: kv[1],
        reverse=True,
    )
    tips = [tip_map[k] for k, _ in ranked_waste[:2] if k in tip_map]

    return {
        "days": days,
        "total_usd": round(total_usd, 4),
        "waste_usd": round(waste_raw, 4),
        "total_quota_pct_5h": round(total_q, 1),
        "waste_quota_pct_5h": round(waste_raw_q, 1),
        "plan_label": plan_label,
        "slices": slices,
        "recovery_tips": tips,
    }


def compute_session_autopsies(
    conn: sqlite3.Connection,
    *,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """5. Session Autopsies: top costliest sessions with root-cause tags."""
    rows = conn.execute(
        """
        SELECT s.conversation_id, s.last_active_at,
               COALESCE(SUM(t.usd_equivalent), 0.0) AS total_usd,
               COUNT(t.id) AS task_count,
               MAX(COALESCE(t.context_after_tokens, s.peak_context_tokens, 0)) AS peak_ctx,
               SUM(COALESCE(t.tool_error_count, 0)) AS total_errors
        FROM sessions s
        LEFT JOIN tasks t ON t.conversation_id = s.conversation_id
        GROUP BY s.conversation_id
        HAVING total_usd > 0.0
        ORDER BY total_usd DESC
        LIMIT ?
        """,
        (max(1, int(limit)),),
    ).fetchall()

    cids = [str(r["conversation_id"]) for r in rows if r["conversation_id"]]
    meta_by_cid: dict[str, dict[str, Any]] = {}
    if cids:
        try:
            meta_by_cid = quota.get_chats_agent_metadata(conn, cids)
        except Exception:
            meta_by_cid = {}

    out: list[dict[str, Any]] = []
    for r in rows:
        cid = str(r["conversation_id"])
        meta = meta_by_cid.get(cid) or {}
        chat_title = str(meta.get("chat_title") or "").strip()
        project_name = str(meta.get("project_name") or "").strip()
        repo_name = str(meta.get("repo_name") or "").strip()
        chat_label = str(meta.get("chat_label") or chat_title or project_name or f"Chat {cid[:8]}").strip()
        tags: list[str] = []
        if _safe_int(r["peak_ctx"]) > 200_000:
            tags.append("context_over_200k")
        if _safe_int(r["total_errors"]) >= 3:
            tags.append("high_tool_errors")
        out.append(
            {
                "conversation_id": cid,
                "chat_title": chat_title,
                "chat_label": chat_label,
                "repo_name": repo_name,
                "project_name": project_name,
                "last_active_at": str(r["last_active_at"] or ""),
                "total_usd": round(_safe_float(r["total_usd"]), 4),
                "task_count": _safe_int(r["task_count"]),
                "peak_context_tokens": _safe_int(r["peak_ctx"]),
                "total_errors": _safe_int(r["total_errors"]),
                "tags": tags,
            }
        )
    return out


def compute_repo_friction_heatmap(
    conn: sqlite3.Connection,
    *,
    days: int = 60,
    limit: int = 15,
    project_name: str | None = None,
) -> list[dict[str, Any]]:
    """6. Repo Friction Heatmap: files ranked by thrash + errors + spend."""
    since = _cutoff_iso(days)
    proj = str(project_name or "").strip()
    proj_lower = proj.lower()
    filter_by_path = False
    if proj:
        rows = conn.execute(
            """
            SELECT edited_files_json, usd_equivalent, tool_error_count, extra_json
            FROM tasks
            WHERE started_at >= ? AND COALESCE(edited_files_json, '') != '' AND COALESCE(project_name, '') = ?
            """,
            (since, proj),
        ).fetchall()
        if not rows:
            filter_by_path = True
            rows = conn.execute(
                """
                SELECT edited_files_json, usd_equivalent, tool_error_count, extra_json
                FROM tasks
                WHERE started_at >= ? AND COALESCE(edited_files_json, '') != ''
                """,
                (since,),
            ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT edited_files_json, usd_equivalent, tool_error_count, extra_json
            FROM tasks
            WHERE started_at >= ? AND COALESCE(edited_files_json, '') != ''
            """,
            (since,),
        ).fetchall()

    stats: dict[str, dict[str, float]] = defaultdict(lambda: {"touches": 0.0, "errors": 0.0, "thrash": 0.0, "usd": 0.0})
    for r in rows:
        try:
            raw_files = json.loads(str(r["edited_files_json"]))
        except (ValueError, TypeError):
            continue
        if isinstance(raw_files, dict):
            file_items = [(str(k).strip(), max(1, _safe_int(v, 1))) for k, v in raw_files.items() if str(k).strip()]
        elif isinstance(raw_files, list):
            file_items = [(str(fp).strip(), 1) for fp in raw_files if str(fp or "").strip()]
        else:
            continue
        if filter_by_path and proj_lower:
            file_items = [
                (fp, cnt)
                for fp, cnt in file_items
                if proj_lower in [seg.lower() for seg in fp.replace("\\", "/").split("/") if seg]
            ]
        if not file_items:
            continue
        share = 1.0 / len(file_items)
        u = _safe_float(r["usd_equivalent"]) * share
        err = _safe_int(r["tool_error_count"])
        for fstr, cnt in file_items:
            st = stats[fstr]
            st["touches"] += cnt
            st["errors"] += err
            st["thrash"] += max(0, cnt - 1)
            st["usd"] += u

    ranked = []
    for fp, st in stats.items():
        score = st["touches"] * 2.0 + st["thrash"] * 3.0 + st["errors"] * 4.0 + st["usd"] * 5.0
        ranked.append(
            {
                "file_path": fp,
                "touches": int(st["touches"]),
                "errors": int(st["errors"]),
                "thrash_events": int(st["thrash"]),
                "est_usd": round(st["usd"], 4),
                "friction_score": round(score, 1),
            }
        )
    ranked.sort(key=lambda x: x["friction_score"], reverse=True)
    return ranked[: max(1, int(limit))]


def compute_delivery_and_circadian(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
) -> dict[str, Any]:
    """7. Delivery (SPACE) metrics + 24h UTC-3 circadian heatmap + session fatigue."""
    since = _cutoff_iso(days)
    rows = conn.execute(
        """
        SELECT started_at, usd_equivalent, duration_sec, tool_error_count, extra_json
        FROM tasks
        WHERE started_at >= ?
        """,
        (since,),
    ).fetchall()

    hourly_usd = [0.0] * 24
    hourly_tasks = [0] * 24
    hourly_errors = [0] * 24
    total_usd = 0.0
    total_dur = 0.0
    commits = 0
    for r in rows:
        u = _safe_float(r["usd_equivalent"])
        total_usd += u
        total_dur += _safe_float(r["duration_sec"])
        try:
            ex = json.loads(str(r["extra_json"] or "{}"))
            if isinstance(ex, dict) and ex.get("committed"):
                commits += 1
        except (ValueError, TypeError):
            pass
        dt = _parse_iso(r["started_at"])
        if dt is not None:
            h = dt.astimezone(_UTC_MINUS_3).hour
            hourly_usd[h] += u
            hourly_tasks[h] += 1
            if _safe_int(r["tool_error_count"]) > 0:
                hourly_errors[h] += 1

    circadian_24h = [
        {
            "hour_local": h,
            "tasks": hourly_tasks[h],
            "usd": round(hourly_usd[h], 4),
            "error_rate_pct": round((hourly_errors[h] / hourly_tasks[h]) * 100.0, 1) if hourly_tasks[h] else 0.0,
        }
        for h in range(24)
    ]

    cost_per_commit = round(total_usd / commits, 4) if commits > 0 else 0.0
    avg_dur = round(total_dur / len(rows), 1) if rows else 0.0
    return {
        "days": days,
        "space": {
            "total_tasks": len(rows),
            "committed_tasks": commits,
            "commit_rate_pct": round((commits / len(rows)) * 100.0, 1) if rows else 0.0,
            "cost_per_commit_usd": cost_per_commit,
            "avg_task_duration_sec": avg_dur,
        },
        "circadian_24h": circadian_24h,
        "current_session_fatigue": {"level": "low", "score": 0.0},
    }


def mine_repetitive_workflows(
    conn: sqlite3.Connection,
    *,
    days: int = 60,
    min_occurrences: int = 3,
) -> list[dict[str, Any]]:
    """8. Repetitive Workflow Miner: recurring prompt_hash or normalized prompt_preview patterns."""
    since = _cutoff_iso(days)
    rows = conn.execute(
        """
        SELECT task_archetype, task_category, project_name, prompt_preview, usd_equivalent, extra_json
        FROM tasks
        WHERE started_at >= ?
        """,
        (since,),
    ).fetchall()

    grouped: dict[str, dict[str, Any]] = {}
    for r in rows:
        ph = ""
        label = ""
        try:
            ex = json.loads(str(r["extra_json"] or "{}"))
            if isinstance(ex, dict):
                ph = str(ex.get("prompt_hash") or "").strip()
        except (ValueError, TypeError):
            pass
        preview = " ".join(str(r["prompt_preview"] or "").strip().split())
        if not ph and len(preview) >= 15:
            low = preview.lower()
            if low.startswith("<voice_instructions>") or low.startswith("<talker_agent_context>"):
                continue
            norm_key = low[:60]
            ph = f"prev:{norm_key}"
            label = preview[:72]
        elif ph:
            label = preview[:72] if preview else f"Padrão {ph[:10]}"
        if not ph:
            continue
        g = grouped.setdefault(
            ph,
            {
                "prompt_hash": ph,
                "label": label or f"Padrão {ph[:10]}",
                "archetype": str(r["task_archetype"] or r["task_category"] or "general"),
                "occurrences": 0,
                "total_usd": 0.0,
            },
        )
        g["occurrences"] += 1
        g["total_usd"] += _safe_float(r["usd_equivalent"])
        if label and (not g["label"] or g["label"].startswith("Padrão ")):
            g["label"] = label

    out = [
        {
            "prompt_hash": g["prompt_hash"],
            "label": g["label"],
            "archetype": g["archetype"],
            "occurrences": g["occurrences"],
            "total_usd": round(g["total_usd"], 4),
            "suggestion": "Candidato a virar skill ou comando reutilizável.",
        }
        for g in grouped.values()
        if g["occurrences"] >= max(2, int(min_occurrences))
    ]
    out.sort(key=lambda x: (x["occurrences"], x["total_usd"]), reverse=True)
    return out[:10]


def compute_tool_hygiene(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
) -> dict[str, Any]:
    """9. Tool Hygiene: error rates and spend by tool_name."""
    since = _cutoff_iso(days)
    rows = conn.execute(
        """
        SELECT COALESCE(tool_name, 'unknown') AS tool_name,
               COUNT(*) AS calls,
               SUM(COALESCE(tool_error, 0)) AS errors,
               COALESCE(SUM(step_usd), 0.0) AS usd
        FROM steps_rollup
        WHERE ts >= ? AND COALESCE(tool_name, '') != ''
        GROUP BY tool_name
        ORDER BY errors DESC, calls DESC
        LIMIT 15
        """,
        (since,),
    ).fetchall()

    total_calls = sum(_safe_int(r["calls"]) for r in rows)
    total_errors = sum(_safe_int(r["errors"]) for r in rows)
    tools = [
        {
            "tool_name": str(r["tool_name"]),
            "calls": _safe_int(r["calls"]),
            "errors": _safe_int(r["errors"]),
            "error_rate_pct": round((_safe_int(r["errors"]) / max(1, _safe_int(r["calls"]))) * 100.0, 1),
            "usd": round(_safe_float(r["usd"]), 4),
        }
        for r in rows
    ]
    return {
        "days": days,
        "total_tool_calls": total_calls,
        "total_tool_errors": total_errors,
        "overall_error_rate_pct": round((total_errors / max(1, total_calls)) * 100.0, 1) if total_calls else 0.0,
        "tools": tools,
    }


def compute_counterfactual_scoreboard(
    conn: sqlite3.Connection,
    *,
    days: int = 30,
) -> dict[str, Any]:
    """10. Counterfactual OPE Scoreboard (Doubly Robust estimate + adherence)."""
    since = _cutoff_iso(days)
    rows = conn.execute(
        """
        SELECT p.chosen_model_id, p.recommended_model_id, p.propensity_chosen,
               p.propensity_rec, p.score_rec, p.reward_actual,
               COALESCE(t.usd_equivalent, 0.0) AS task_usd
        FROM policy_logs p
        LEFT JOIN tasks t
          ON t.conversation_id = p.conversation_id AND t.task_seq = p.task_seq
        WHERE p.ts >= ?
        """,
        (since,),
    ).fetchall()

    if not rows:
        # Fallback to historical tasks baseline savings when policy_logs has not accumulated yet
        t_rows = conn.execute(
            """
            SELECT model_id, baseline_model_id, COALESCE(usd_equivalent, 0.0) AS usd,
                   COALESCE(savings_usd_vs_baseline, 0.0) AS sav
            FROM tasks
            WHERE started_at >= ? AND COALESCE(usd_equivalent, 0.0) > 0.0
            """,
            (since,),
        ).fetchall()
        if not t_rows:
            return {
                "days": days,
                "samples": 0,
                "source": "empty",
                "adherence_pct": 0.0,
                "observed_usd": 0.0,
                "pulse_policy_est_usd": 0.0,
                "est_savings_usd": 0.0,
            }
        n_t = len(t_rows)
        obs_usd = sum(_safe_float(r["usd"]) for r in t_rows)
        saved_usd = sum(max(0.0, _safe_float(r["sav"])) for r in t_rows)
        baseline_usd = obs_usd + saved_usd
        efficient_n = sum(
            1
            for r in t_rows
            if _safe_float(r["sav"]) > 0.0
            or (str(r["model_id"] or "") != str(r["baseline_model_id"] or ""))
        )
        return {
            "days": days,
            "samples": n_t,
            "source": "historical_baseline",
            "adherence_pct": round((efficient_n / max(1, n_t)) * 100.0, 1),
            "observed_usd": round(baseline_usd, 4),
            "pulse_policy_est_usd": round(obs_usd, 4),
            "est_savings_usd": round(saved_usd, 4),
        }

    n = len(rows)
    followed_n = 0
    obs_usd = 0.0
    dr_terms: list[float] = []
    for r in rows:
        chosen = str(r["chosen_model_id"] or "")
        rec = str(r["recommended_model_id"] or "")
        followed = bool(chosen and rec and chosen == rec)
        if followed:
            followed_n += 1
        c_obs = _safe_float(r["task_usd"], 0.0)
        if c_obs <= 0.0 and r["reward_actual"] is not None:
            c_obs = abs(_safe_float(r["reward_actual"], 0.0))
        obs_usd += c_obs
        c_hat = c_obs * (0.85 if not followed else 1.0)
        p = max(0.05, min(1.0, _safe_float(r["propensity_chosen"], 0.5)))
        f = 1.0 if followed else 0.0
        dr = c_hat + (f / p) * (c_obs - c_hat)
        dr_terms.append(max(0.0, dr))

    pulse_est = sum(dr_terms)
    savings = round(max(0.0, obs_usd - pulse_est), 4)
    return {
        "days": days,
        "samples": n,
        "adherence_pct": round((followed_n / n) * 100.0, 1),
        "observed_usd": round(obs_usd, 4),
        "pulse_policy_est_usd": round(pulse_est, 4),
        "est_savings_usd": savings,
    }


def build_diagnostics_overview(
    conn: sqlite3.Connection,
    *,
    account_id: str = "acc-1",
    conversation_id: str = "",
    context_report: dict[str, Any] | None = None,
    days: int = 30,
    settings_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Aggregate all 10 diagnostic reports plus drift seismograph, account rotation, and per-plan quota % equivalents."""
    rate_5h, rate_src, _plan_tier = quota.get_historical_pct_per_usd(conn, account_id, "gemini", "5h")
    rate_5h_f = max(0.0, float(rate_5h or 0.0))
    rate_map, plans_seen, plan_label = _build_hist_rate_lookup(conn)

    def _to_q(usd_val: Any, acc_override: str = "", pool: str = "gemini") -> float:
        r = rate_map.get((acc_override or account_id, pool), rate_5h_f)
        return round(max(0.0, _safe_float(usd_val, 0.0)) * r, 1)

    ctx_tax = compute_context_tax(conn, context_report, days=days)
    ctx_tax["est_period_tax_quota_pct_5h"] = _to_q(ctx_tax.get("est_period_tax_usd"))

    waste = compute_waste_anatomy(conn, days=days)

    autopsies = compute_session_autopsies(conn, limit=10)
    sess_acc_map = {
        str(r["conversation_id"]): str(r["account_id"] or account_id)
        for r in conn.execute("SELECT conversation_id, account_id FROM sessions").fetchall()
    }
    for a in autopsies:
        s_acc = sess_acc_map.get(str(a.get("conversation_id") or ""), account_id)
        a["quota_pct_5h"] = _to_q(a.get("total_usd"), acc_override=s_acc)

    dc = compute_delivery_and_circadian(conn, days=days)
    if isinstance(dc.get("space"), dict):
        dc["space"]["cost_per_commit_quota_pct_5h"] = _to_q(dc["space"].get("cost_per_commit_usd"))

    hygiene = compute_tool_hygiene(conn, days=days)
    for t in hygiene.get("tools") or []:
        if isinstance(t, dict):
            t["quota_pct_5h"] = _to_q(t.get("usd"))

    ope = compute_counterfactual_scoreboard(conn, days=days)
    ope["observed_quota_pct_5h"] = _to_q(ope.get("observed_usd"))
    ope["pulse_policy_est_quota_pct_5h"] = _to_q(ope.get("pulse_policy_est_usd"))
    ope["est_savings_quota_pct_5h"] = _to_q(ope.get("est_savings_usd"))

    return {
        "days": days,
        "account_id": account_id,
        "conversation_id": conversation_id,
        "quota_rate_5h_pct_per_usd": round(rate_5h_f, 4),
        "quota_rate_source": rate_src,
        "quota_plan_tiers": plans_seen,
        "quota_plan_label": plan_label,
        "context_tax": ctx_tax,
        "context_action": advise_context_action(conn, conversation_id, context_report),
        "context_rot": compute_context_rot_curves(conn, days=max(days, 60)),
        "waste_anatomy": waste,
        "session_autopsies": autopsies,
        "repo_friction": compute_repo_friction_heatmap(conn, days=max(days, 60), limit=15),
        "delivery_and_circadian": dc,
        "repetitive_workflows": mine_repetitive_workflows(conn, days=max(days, 60)),
        "tool_hygiene": hygiene,
        "counterfactual_scoreboard": ope,
        "drift": drift.compute_drift_summary(conn, account_id=account_id),
        "schedule": scheduler.compute_account_rotation_schedule(conn, settings_cfg),
    }
