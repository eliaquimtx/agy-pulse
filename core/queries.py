from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure plugin root is on sys.path when executed as a standalone script.
_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

from core import (
    accounts,
    bandit,
    db,
    decision_engine,
    diagnostics,
    insights,
    intent,
    notifications,
    orchestration,
    os_notify,
    paths,
    predictor,
    pricing,
    quota,
    settings,
    taxonomy,
    transcript,
    updater,
)


def _infer_pool(model_id: str) -> str:
    low = (model_id or "").lower()
    return "claude_gpt" if ("claude" in low or "gpt" in low) else "gemini"


def _enrich_tasks_with_quota(
    conn: object,
    tasks_rows: list[dict[str, object]],
    default_account_id: str,
) -> float:
    total_sav_quota = 0.0
    for t in tasks_rows:
        acc_id = str(t.get("account_id") or default_account_id)
        mid = str(t.get("model_id") or "")
        pool = _infer_pool(mid)
        usd = float(t.get("usd_equivalent") or 0.0)
        sav_usd = float(t.get("savings_usd_vs_baseline") or 0.0)
        q_cost = quota.estimate_task_quota_deltas(conn, acc_id, pool, usd, model_id=mid)  # type: ignore[arg-type]
        q_sav = quota.estimate_task_quota_deltas(conn, acc_id, pool, max(0.0, sav_usd), model_id=mid)  # type: ignore[arg-type]
        t["quota_pct_5h"] = q_cost["pct_5h"]
        t["quota_pct_weekly"] = q_cost["pct_weekly"]
        t["quota_rate_source"] = q_cost["source"]
        t["quota_source_label"] = q_cost["source_label"]
        t["quota_is_estimated"] = q_cost["is_estimated"]
        t["savings_quota_pct_5h"] = q_sav["pct_5h"]
        total_sav_quota += float(q_sav["pct_5h"] or 0.0)
    return round(total_sav_quota, 2)


def _attach_effective_prompts(
    conn: sqlite3.Connection,
    rows: list[dict[str, object]],
) -> None:
    """Populate effective_prompt, prompt_inherited, and parent_task_seq for continuation tasks."""
    if not rows:
        return
    need_cids: set[str] = set()
    for r in rows:
        own = str(r.get("prompt_preview") or "").strip()
        if own:
            r["effective_prompt"] = own
            r["prompt_inherited"] = False
            r["parent_task_seq"] = None
        else:
            r["effective_prompt"] = ""
            r["prompt_inherited"] = False
            r["parent_task_seq"] = None
            cid = str(r.get("conversation_id") or "")
            if cid:
                need_cids.add(cid)

    if not need_cids:
        return

    cids = sorted(need_cids)
    ph = ",".join("?" for _ in cids)
    prompt_rows = conn.execute(
        f"""
        SELECT conversation_id, task_seq, prompt_preview
        FROM tasks
        WHERE conversation_id IN ({ph})
          AND prompt_preview IS NOT NULL AND prompt_preview != ''
        ORDER BY conversation_id, task_seq ASC
        """,
        cids,
    ).fetchall()

    by_conv: dict[str, list[tuple[int, str]]] = {}
    for pr in prompt_rows:
        by_conv.setdefault(str(pr["conversation_id"]), []).append(
            (int(pr["task_seq"]), str(pr["prompt_preview"]).strip())
        )

    for r in rows:
        if r.get("effective_prompt"):
            continue
        cid = str(r.get("conversation_id") or "")
        c_list = by_conv.get(cid)
        if not c_list:
            continue
        tseq = int(r.get("task_seq") or 0)
        parent_seq: int | None = None
        parent_prompt = ""
        for seq, ptxt in c_list:
            if seq <= tseq:
                parent_seq = seq
                parent_prompt = ptxt
            else:
                break
        if not parent_prompt:
            # Fallback to earliest prompt in the same chat if task_seq ordering was offset
            parent_seq, parent_prompt = c_list[0]
        if parent_prompt:
            r["effective_prompt"] = parent_prompt
            r["prompt_inherited"] = True
            r["parent_task_seq"] = parent_seq


def get_chat_state(
    conversation_id: str | None = None,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    cfg = settings.load_settings(settings_path)
    conn = db.connect(db_path)
    try:
        resolved_id = (conversation_id or "").strip() or None
        if not resolved_id:
            resolved_id = transcript.get_latest_primary_conversation_id(conn)

        acc_list = accounts.list_accounts(conn)
        active_acc_id = accounts.get_active_account_id(conn)
        active_acc = next(
            (a for a in acc_list if a["id"] == active_acc_id),
            acc_list[0] if acc_list else None,
        )

        session_row = None
        tasks_rows: list[dict[str, object]] = []
        steps_rows: list[dict[str, object]] = []

        if resolved_id:
            s_row = conn.execute(
                "SELECT * FROM sessions WHERE conversation_id = ?",
                (resolved_id,),
            ).fetchone()
            session_row = dict(s_row) if s_row is not None else None

            t_rows = conn.execute(
                "SELECT * FROM tasks WHERE conversation_id = ? ORDER BY task_seq ASC",
                (resolved_id,),
            ).fetchall()
            tasks_rows = [dict(r) for r in t_rows]

            st_rows = conn.execute(
                "SELECT * FROM steps_rollup WHERE conversation_id = ? "
                "ORDER BY step_index ASC LIMIT 200",
                (resolved_id,),
            ).fetchall()
            steps_rows = [dict(r) for r in st_rows]

        total_savings_quota_pct_5h = _enrich_tasks_with_quota(conn, tasks_rows, active_acc_id)
        _attach_effective_prompts(conn, tasks_rows)

        total_input = sum(int(t.get("input_tokens") or 0) for t in tasks_rows)
        total_cache = sum(int(t.get("cache_read_tokens") or 0) for t in tasks_rows)
        total_output = sum(int(t.get("output_tokens") or 0) for t in tasks_rows)
        total_usd = round(
            sum(
                float(t.get("usd_equivalent") or 0.0)
                + float(t.get("subagent_usd_equivalent") or 0.0)
                for t in tasks_rows
            ),
            6,
        )
        total_savings = round(
            sum(float(t.get("savings_usd_vs_baseline") or 0.0) for t in tasks_rows), 6
        )
        denom = total_input + total_cache
        avg_cache_hit = round(total_cache / denom, 4) if denom > 0 else 0.0
        peak_ctx = (
            int(session_row["peak_context_tokens"])
            if session_row is not None
            else max(
                (int(t.get("context_after_tokens") or 0) for t in tasks_rows),
                default=0,
            )
        )

        matrix = pricing.load_matrix()
        last_model_id = str(tasks_rows[-1].get("model_id") or "") if tasks_rows else ""
        model_spec = pricing.resolve_model(last_model_id, matrix) if last_model_id else None
        model_context_window = (
            model_spec.context_window if model_spec is not None and model_spec.priced else 1_048_576
        )

        chat_meta = (
            quota.get_chats_agent_metadata(conn, [resolved_id]).get(resolved_id)
            if resolved_id
            else None
        )
        step_advisory = None
        if resolved_id and last_model_id:
            try:
                last_ctx = int(tasks_rows[-1].get("context_after_tokens") or peak_ctx or 0)
                step_advisory = intent.evaluate_step_advisory(
                    conn=conn,
                    matrix=matrix,
                    conversation_id=resolved_id,
                    current_model_id=last_model_id,
                    context_tokens=last_ctx,
                    settings_cfg=cfg,
                )
            except Exception:
                step_advisory = None

        chat_live_advisory = intent.load_live_advisory(conversation_id=resolved_id) if resolved_id else None
        pool_concurrency = quota.compute_pool_concurrency(conn, active_acc_id)

        behavior_forecast = None
        if resolved_id:
            try:
                behavior_forecast = predictor.compute_chat_behavior_forecast(
                    conn, resolved_id, matrix=matrix
                )
            except Exception:
                behavior_forecast = None

        return {
            "conversation_id": resolved_id,
            "chat_meta": chat_meta,
            "step_advisory": step_advisory,
            "live_advisory": chat_live_advisory,
            "behavior_forecast": behavior_forecast,
            "pool_concurrency": pool_concurrency,
            "session": session_row,
            "active_account_id": active_acc_id,
            "active_account": active_acc,
            "accounts": acc_list,
            "tasks": tasks_rows,
            "last_task": tasks_rows[-1] if tasks_rows else None,
            "steps": steps_rows,
            "totals": {
                "task_count": len(tasks_rows),
                "total_input_tokens": total_input,
                "total_cache_read_tokens": total_cache,
                "total_output_tokens": total_output,
                "total_usd_equivalent": total_usd,
                "total_savings_usd": total_savings,
                "total_savings_quota_pct_5h": total_savings_quota_pct_5h,
                "avg_cache_hit_ratio": avg_cache_hit,
                "peak_context_tokens": peak_ctx,
            },
            "model_context_window": model_context_window,
            "context_compact_target_tokens": 150_000,
            "context_budget_tokens": int(cfg.get("contextBudgetTokens") or 256_000),
            "settings": settings.sanitize_settings_for_ui(cfg),
        }
    finally:
        conn.close()


def get_global_state(
    db_path: Path | None = None,
    settings_path: Path | None = None,
    conversation_id: str | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    cfg = settings.load_settings(settings_path)
    idle_cutoff = int(cfg.get("idleCutoffMinutes") or 10)
    matrix = pricing.load_matrix()
    matrix_health = pricing.check_matrix_health(matrix)

    conn = db.connect(db_path)
    try:
        acc_list = accounts.list_accounts(conn)
        active_acc_id = accounts.get_active_account_id(conn)
        active_hours = accounts.compute_active_work_hours(
            conn, idle_cutoff_minutes=idle_cutoff
        )
        autonomy = accounts.compute_quota_autonomy_stats(
            conn, idle_cutoff_minutes=idle_cutoff
        )

        kpi_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total_tasks,
                COALESCE(SUM(t.usd_equivalent + t.subagent_usd_equivalent), 0.0) AS total_usd,
                COALESCE(SUM(t.savings_usd_vs_baseline), 0.0) AS total_savings,
                COALESCE(SUM(t.input_tokens), 0) AS total_input,
                COALESCE(SUM(t.cache_read_tokens), 0) AS total_cache,
                COALESCE(SUM(t.output_tokens), 0) AS total_output,
                COALESCE(SUM(t.subagent_count), 0) AS total_subagents,
                COALESCE(SUM(t.subagent_usd_equivalent), 0.0) AS total_subagent_usd,
                COALESCE(SUM(CASE WHEN t.tool_error_count = 0 AND t.user_correction_flag = 0 THEN 1 ELSE 0 END), 0) AS first_pass_tasks
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
            """
        ).fetchone()

        rollup_totals = conn.execute(
            """
            SELECT
                COALESCE(SUM(task_count), 0) AS r_tasks,
                COALESCE(SUM(total_usd_equivalent), 0.0) AS r_usd,
                COALESCE(SUM(total_savings_usd), 0.0) AS r_savings,
                COALESCE(SUM(total_input_tokens), 0) AS r_input,
                COALESCE(SUM(total_cache_read_tokens), 0) AS r_cache
            FROM monthly_rollups
            """
        ).fetchone()

        raw_tasks = int(kpi_row["total_tasks"]) if kpi_row else 0
        rolled_tasks = int(rollup_totals["r_tasks"]) if rollup_totals else 0
        total_tasks = raw_tasks + rolled_tasks
        total_input = (int(kpi_row["total_input"]) if kpi_row else 0) + (
            int(rollup_totals["r_input"]) if rollup_totals else 0
        )
        total_cache = (int(kpi_row["total_cache"]) if kpi_row else 0) + (
            int(rollup_totals["r_cache"]) if rollup_totals else 0
        )
        first_pass_tasks = int(kpi_row["first_pass_tasks"]) if kpi_row else 0
        cache_denom = total_input + total_cache

        session_count_row = conn.execute(
            "SELECT COUNT(*) AS c FROM sessions WHERE is_subagent = 0"
        ).fetchone()
        total_sessions = int(session_count_row["c"]) if session_count_row else 0

        total_usd = (float(kpi_row["total_usd"]) if kpi_row else 0.0) + (
            float(rollup_totals["r_usd"]) if rollup_totals else 0.0
        )
        total_savings = (float(kpi_row["total_savings"]) if kpi_row else 0.0) + (
            float(rollup_totals["r_savings"]) if rollup_totals else 0.0
        )

        # Estimate total savings in 5h quota % without the single-task 100% clamp
        sav_usd_pos = max(0.0, total_savings)
        if sav_usd_pos > 0.0:
            unit_q = quota.estimate_task_quota_deltas(conn, active_acc_id, "gemini", 1.0)
            sav_quota_pct_5h = round(sav_usd_pos * float(unit_q.get("pct_5h") or 0.0), 2)
        else:
            sav_quota_pct_5h = 0.0
        kpis = {
            "total_tasks": total_tasks,
            "raw_tasks": raw_tasks,
            "first_pass_tasks": first_pass_tasks,
            "idle_cutoff_minutes": idle_cutoff,
            "total_sessions": total_sessions,
            "total_active_hours": active_hours["total_hours"],
            "total_usd_equivalent": round(total_usd, 6),
            "total_savings_usd": round(total_savings, 6),
            "total_savings_quota_pct_5h": sav_quota_pct_5h,
            "avg_cache_hit_ratio": round(total_cache / cache_denom, 4)
            if cache_denom > 0
            else 0.0,
            "first_pass_rate": round(first_pass_tasks / raw_tasks, 4)
            if raw_tasks > 0
            else 1.0,
            "total_subagent_count": int(kpi_row["total_subagents"]) if kpi_row else 0,
            "total_subagent_usd": round(float(kpi_row["total_subagent_usd"]), 6)
            if kpi_row
            else 0.0,
        }

        ev_rows = conn.execute(
            "SELECT id, ts, account_id, event_type, pool, note "
            "FROM account_events ORDER BY ts ASC, id ASC"
        ).fetchall()
        events = [dict(r) for r in ev_rows]

        snap_rows = conn.execute(
            """
            SELECT q.*
            FROM quota_snapshots q
            INNER JOIN (
                SELECT account_id, pool, window_type, MAX(id) AS max_id
                FROM quota_snapshots
                GROUP BY account_id, pool, window_type
            ) latest ON q.id = latest.max_id
            ORDER BY q.account_id, q.pool, q.window_type
            """
        ).fetchall()
        latest_snapshots = [dict(r) for r in snap_rows]

        arch_rows = conn.execute(
            """
            SELECT
                t.task_archetype,
                t.model_id,
                t.tier,
                COUNT(*) AS task_count,
                SUM(CASE WHEN t.tool_error_count = 0 AND t.user_correction_flag = 0 THEN 1 ELSE 0 END) AS first_pass_tasks,
                ROUND(AVG(t.usd_equivalent + t.subagent_usd_equivalent), 6) AS avg_usd,
                ROUND(AVG((t.usd_equivalent + t.subagent_usd_equivalent) / MAX(1, t.inference_calls)), 6) AS avg_usd_per_turn,
                ROUND(AVG(t.quota_pct_delta), 3) AS avg_quota_5h_pct,
                ROUND(AVG(t.duration_sec), 2) AS avg_duration_sec,
                ROUND(AVG(t.tool_error_count), 2) AS avg_tool_errors,
                ROUND(AVG(t.cache_hit_ratio), 4) AS avg_cache_hit_ratio
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
            GROUP BY t.task_archetype, t.model_id, t.tier
            ORDER BY task_count DESC, t.task_archetype ASC
            """
        ).fetchall()
        archetype_matrix = []
        for r in arch_rows:
            item = dict(r)
            n_t = max(1, int(item.get("task_count") or 0))
            fp_t = int(item.get("first_pass_tasks") or 0)
            fp_rate = round(fp_t / n_t, 4)
            mid = str(item.get("model_id") or "")
            pool = _infer_pool(mid)
            q_task = quota.estimate_task_quota_deltas(
                conn, active_acc_id, pool, float(item.get("avg_usd") or 0.0), model_id=mid
            )
            q_turn = quota.estimate_task_quota_deltas(
                conn, active_acc_id, pool, float(item.get("avg_usd_per_turn") or 0.0), model_id=mid
            )
            item["first_pass_tasks"] = fp_t
            item["first_pass_rate"] = fp_rate
            item["avg_quota_5h_pct"] = q_task["pct_5h"]
            item["avg_quota_5h_per_turn_pct"] = q_turn["pct_5h"]
            item["quota_source"] = q_task["source"]
            item["quota_source_label"] = q_task["source_label"]
            item["quota_is_estimated"] = q_task["is_estimated"]
            item["effective_quota_per_resolved_pct"] = round(
                float(q_task["pct_5h"] or 0.0) / max(0.1, fp_rate), 2
            )
            archetype_matrix.append(item)

        recent_sess_rows = conn.execute(
            """
            SELECT
                s.conversation_id,
                s.account_id,
                s.project_name,
                s.compaction_count,
                s.peak_context_tokens,
                s.last_active_at,
                COUNT(t.id) AS task_count,
                COALESCE(SUM(COALESCE(t.usd_equivalent, 0.0) + COALESCE(t.subagent_usd_equivalent, 0.0)), 0.0) AS total_usd,
                COALESCE(SUM(t.savings_usd_vs_baseline), 0.0) AS total_savings
            FROM sessions s
            LEFT JOIN tasks t ON t.conversation_id = s.conversation_id
            WHERE s.is_subagent = 0
            GROUP BY s.conversation_id
            ORDER BY s.last_active_at DESC
            LIMIT 30
            """
        ).fetchall()
        recent_sessions = [dict(r) for r in recent_sess_rows]
        if recent_sessions:
            rs_ids = [str(r["conversation_id"]) for r in recent_sessions if r.get("conversation_id")]
            rs_meta_map = quota.get_chats_agent_metadata(conn, rs_ids)
            for r in recent_sessions:
                cid = str(r.get("conversation_id") or "")
                meta = rs_meta_map.get(cid) or {}
                r["chat_short_id"] = meta.get("chat_short_id") or cid[:8]
                r["chat_title"] = meta.get("chat_title") or ""
                r["chat_label"] = meta.get("chat_label") or r["chat_short_id"]
                if not r.get("project_name") and meta.get("project_name"):
                    r["project_name"] = meta.get("project_name")
                r["repo_name"] = meta.get("repo_name") or ""

        requested_conv_id = (conversation_id or "").strip()
        latest_conv_id = requested_conv_id or transcript.get_latest_primary_conversation_id(conn)
        latest_chat: dict[str, object] = {
            "conversation_id": latest_conv_id,
            "session": None,
            "tasks": [],
            "totals": {
                "task_count": 0,
                "total_usd_equivalent": 0.0,
                "total_savings_usd": 0.0,
                "avg_cache_hit_ratio": 0.0,
                "peak_context_tokens": 0,
            },
            "model_context_window": 1_048_576,
            "context_compact_target_tokens": 150_000,
            "context_budget_tokens": int(cfg.get("contextBudgetTokens") or 256_000),
        }
        if latest_conv_id:
            ls_row = conn.execute(
                "SELECT * FROM sessions WHERE conversation_id = ?",
                (latest_conv_id,),
            ).fetchone()
            lt_rows = [
                dict(r)
                for r in conn.execute(
                    "SELECT * FROM tasks WHERE conversation_id = ? ORDER BY task_seq ASC",
                    (latest_conv_id,),
                ).fetchall()
            ]
            lt_in = sum(int(t.get("input_tokens") or 0) for t in lt_rows)
            lt_cache = sum(int(t.get("cache_read_tokens") or 0) for t in lt_rows)
            lt_denom = lt_in + lt_cache
            lt_last_model = str(lt_rows[-1].get("model_id") or "") if lt_rows else ""
            lt_spec = pricing.resolve_model(lt_last_model, matrix) if lt_last_model else None
            lt_model_window = (
                lt_spec.context_window if lt_spec is not None and lt_spec.priced else 1_048_576
            )
            lt_sav_quota = _enrich_tasks_with_quota(conn, lt_rows, active_acc_id)
            lt_meta = quota.get_chats_agent_metadata(conn, [latest_conv_id]).get(latest_conv_id)
            latest_chat = {
                "conversation_id": latest_conv_id,
                "chat_meta": lt_meta,
                "session": dict(ls_row) if ls_row is not None else None,
                "tasks": lt_rows[-10:],
                "totals": {
                    "task_count": len(lt_rows),
                    "total_usd_equivalent": round(
                        sum(
                            float(t.get("usd_equivalent") or 0.0)
                            + float(t.get("subagent_usd_equivalent") or 0.0)
                            for t in lt_rows
                        ),
                        6,
                    ),
                    "total_savings_usd": round(
                        sum(
                            float(t.get("savings_usd_vs_baseline") or 0.0)
                            for t in lt_rows
                        ),
                        6,
                    ),
                    "total_savings_quota_pct_5h": lt_sav_quota,
                    "avg_cache_hit_ratio": round(lt_cache / lt_denom, 4)
                    if lt_denom > 0
                    else 0.0,
                    "peak_context_tokens": int(ls_row["peak_context_tokens"])
                    if ls_row is not None
                    else 0,
                },
                "model_context_window": lt_model_window,
                "context_compact_target_tokens": 150_000,
                "context_budget_tokens": int(cfg.get("contextBudgetTokens") or 256_000),
            }

        live_quota = quota.compute_live_quota_status(conn, acc_list)
        calibration_history = quota.get_calibration_history(conn, limit=50)
        inference_accuracy_summary = quota.compute_inference_accuracy_summary(calibration_history)
        model_burn_rates = {
            "gemini": quota.estimate_model_burn_rates(conn, active_acc_id, "gemini", "5h"),
            "claude_gpt": quota.estimate_model_burn_rates(conn, active_acc_id, "claude_gpt", "5h"),
        }
        pending_quota_anomaly = quota.detect_post_exhaustion_anomaly(conn, active_acc_id)
        pool_concurrency = quota.compute_pool_concurrency(conn, active_acc_id)
        target_adv_cid = str(latest_chat.get("conversation_id") or "").strip() or None
        live_advisory = (
            intent.load_live_advisory(conversation_id=target_adv_cid)
            or intent.load_live_advisory()
        )
        live_advisories_by_chat = intent.load_all_live_advisories()
        adv_cids: list[str] = []
        if target_adv_cid:
            adv_cids.append(target_adv_cid)
        if isinstance(live_advisory, dict):
            c_adv = str(live_advisory.get("conversation_id") or "").strip()
            if c_adv:
                adv_cids.append(c_adv)
        if isinstance(live_advisories_by_chat, dict):
            for c_key, c_val in live_advisories_by_chat.items():
                cid_cand = str(
                    (c_val.get("conversation_id") if isinstance(c_val, dict) else None)
                    or c_key
                    or ""
                ).strip()
                if cid_cand:
                    adv_cids.append(cid_cand)
        chat_meta_by_id = quota.get_chats_agent_metadata(conn, adv_cids) if adv_cids else {}

        rollup_rows = conn.execute(
            """
            SELECT month_key, account_id, model_id, task_archetype,
                   task_count, total_input_tokens, total_cache_read_tokens,
                   total_output_tokens, total_usd_equivalent,
                   total_savings_usd, total_duration_sec
            FROM monthly_rollups
            ORDER BY month_key DESC, task_count DESC
            LIMIT 100
            """
        ).fetchall()
        monthly_rollups = [dict(r) for r in rollup_rows]

        lambda_profile = str(cfg.get("lambdaProfile") or "balanced")
        # Pick the user's latest or dominant observed archetype so Bandit activates on real data.
        rec_archetype = "code_edit"
        lt_list = latest_chat.get("tasks")
        if isinstance(lt_list, list) and lt_list:
            last_arch = str(lt_list[-1].get("task_archetype") or "").strip().lower()
            if last_arch:
                rec_archetype = last_arch
        elif archetype_matrix:
            dom_arch = str(archetype_matrix[0].get("task_archetype") or "").strip().lower()
            if dom_arch:
                rec_archetype = dom_arch

        ctx_for_rec = int(latest_chat["totals"]["peak_context_tokens"] or 0)  # type: ignore[index]
        if isinstance(lt_list, list) and lt_list:
            last_ctx_after = int(lt_list[-1].get("context_after_tokens") or 0)
            if last_ctx_after > 0:
                ctx_for_rec = last_ctx_after
        recommendation = bandit.recommend_model(
            conn,
            task_archetype=rec_archetype,
            context_tokens=ctx_for_rec,
            matrix=matrix,
            lambda_profile=lambda_profile,
        )

        # Precompute automatic overview map across key archetypes for zero-click Recommendations tab
        archetype_guide: list[dict[str, object]] = []
        for arch_name in ("plan", "code_edit", "debug", "refactor", "ops", "research", "chat"):
            a_rec = bandit.recommend_model(
                conn,
                task_archetype=arch_name,
                context_tokens=50_000,
                matrix=matrix,
                lambda_profile=lambda_profile,
                rng_seed=17,
            )
            archetype_guide.append(
                {
                    "task_archetype": arch_name,
                    "mode": a_rec["mode"],
                    "maturity": a_rec.get("maturity", "learning"),
                    "recommended_model_id": a_rec["recommended_model_id"],
                    "recommended_tier": a_rec["recommended_tier"],
                    "recommended_pool": a_rec.get("recommended_pool", "gemini"),
                    "arm_samples": a_rec.get("arm_samples", 0),
                    "confidence": a_rec.get("confidence", 0.0),
                    "estimated_savings_pct": a_rec.get("estimated_savings_pct", 0.0),
                    "estimated_quota_5h_per_turn_pct": a_rec.get("estimated_quota_5h_per_turn_pct", 0.0),
                    "estimated_quota_5h_per_task_pct": a_rec.get("estimated_quota_5h_per_task_pct", 0.0),
                    "estimated_task_usd": a_rec.get("estimated_task_usd", 0.0),
                    "resolved_tasks_per_5h_cycle": a_rec.get("resolved_tasks_per_5h_cycle", 0.0),
                    "autonomy_hours_per_5h_cycle": a_rec.get("autonomy_hours_per_5h_cycle", 0.0),
                    "quota_is_estimated": a_rec.get("quota_is_estimated", True),
                }
            )

        hierarchical_guide = bandit.build_hierarchical_guide(
            conn,
            matrix=matrix,
            lambda_profile=lambda_profile,
            context_tokens=ctx_for_rec,
        )

        # Compact predictive summary for Agora KPIs, HUD, and predictive notifications
        predictions_summary: dict[str, object] = {}
        try:
            q_forecast = predictor.compute_quota_forecast(
                conn, matrix=matrix, account_id=active_acc_id
            )
            pacing_info = predictor.compute_pacing_and_spillover(
                conn, account_id=active_acc_id, forecast=q_forecast, settings_cfg=cfg
            )
            latest_cid = (
                str(latest_chat.get("conversation_id") or "").strip()
                if isinstance(latest_chat, dict)
                else ""
            )
            latest_behavior = (
                predictor.compute_chat_behavior_forecast(conn, latest_cid, matrix=matrix)
                if latest_cid
                else None
            )
            active_behaviors: list[dict[str, object]] = []
            seen_b_cids: set[str] = set()
            if isinstance(latest_behavior, dict) and latest_cid:
                active_behaviors.append(latest_behavior)
                seen_b_cids.add(latest_cid)
            if isinstance(pool_concurrency, dict):
                for ac in pool_concurrency.get("active_chats") or []:
                    if not isinstance(ac, dict):
                        continue
                    acid = str(ac.get("conversation_id") or "").strip()
                    if acid and acid not in seen_b_cids and len(active_behaviors) < 5:
                        seen_b_cids.add(acid)
                        try:
                            beh = predictor.compute_chat_behavior_forecast(conn, acid, matrix=matrix)
                            if not beh.get("title"):
                                beh["title"] = (
                                    str(ac.get("chat_title") or ac.get("repo_name") or ac.get("project_name") or acid[:8]).strip()
                                )
                            active_behaviors.append(beh)
                        except Exception:
                            pass
            acc_summary = predictor.compute_prediction_accuracy(conn, days=30)
            burndown_obj = q_forecast.get("plan_burndown") if isinstance(q_forecast.get("plan_burndown"), dict) else {}
            predictions_summary = {
                "forecast": q_forecast,
                "runway_by_pool": q_forecast.get("pools") or {},
                "active_plans_burndown": burndown_obj.get("active_plans") or [],
                "pacing": pacing_info,
                "latest_chat_behavior": latest_behavior,
                "active_chats_behavior": active_behaviors,
                "accuracy": {
                    "resolved_count": acc_summary.get("resolved_count", 0),
                    "mae_quota_5h_pp": acc_summary.get("mae_quota_5h_pp"),
                    "mae_quota_5h_pct": acc_summary.get("mae_quota_5h_pp"),
                    "p85_coverage_pct": acc_summary.get("p85_coverage_pct"),
                },
            }
        except Exception:
            predictions_summary = {}

        global_payload: dict[str, object] = {
            "kpis": kpis,
            "accounts": acc_list,
            "active_account_id": active_acc_id,
            "active_hours": active_hours,
            "timeline": {
                "blocks": active_hours["timeline_blocks"],
                "events": events,
            },
            "autonomy": autonomy,
            "quota_snapshots": latest_snapshots,
            "live_quota": live_quota,
            "calibration_history": calibration_history,
            "inference_accuracy_summary": inference_accuracy_summary,
            "model_burn_rates": model_burn_rates,
            "pending_quota_anomaly": pending_quota_anomaly,
            "pool_concurrency": pool_concurrency,
            "live_advisory": live_advisory,
            "live_advisories_by_chat": live_advisories_by_chat,
            "chat_meta_by_id": chat_meta_by_id,
            "archetype_matrix": archetype_matrix,
            "archetype_guide": archetype_guide,
            "hierarchical_guide": hierarchical_guide,
            "monthly_rollups": monthly_rollups,
            "recommendation": recommendation,
            "recent_sessions": recent_sessions,
            "latest_chat": latest_chat,
            "predictions": predictions_summary,
            "model_matrix_health": matrix_health,
            "plugin_version": updater.get_installed_version(),
            "tiers": matrix.get("tiers", {}),
            "models": matrix.get("models", {}),
            "settings": settings.sanitize_settings_for_ui(cfg),
        }
        global_payload["insights"] = insights.build_actionable_insights(global_payload)
        global_payload["notifications"] = notifications.build_notifications(
            global_payload,
            settings=cfg,
            settings_path=settings_path,
        )
        return global_payload
    finally:
        conn.close()


def handle_switch_account(
    payload: dict[str, object],
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    target_id = str(
        payload.get("target_account_id") or payload.get("account_id") or ""
    ).strip()
    if not target_id:
        raise ValueError("target_account_id is required")

    exhausted_window = payload.get("exhausted_window")
    exhausted_str = str(exhausted_window) if exhausted_window else None
    pool = str(payload.get("pool") or "gemini")
    note = str(payload.get("note") or "")
    ts = str(payload["ts"]) if payload.get("ts") else None

    conn = db.connect(db_path)
    try:
        result = accounts.switch_account(
            conn,
            target_account_id=target_id,
            exhausted_window=exhausted_str,
            pool=pool,
            note=note,
            ts=ts,
        )
        acc_list = accounts.list_accounts(conn)
    finally:
        conn.close()

    settings.save_settings({"activeAccountId": target_id}, settings_path)
    return {
        "switch": result,
        "accounts": acc_list,
        "active_account_id": target_id,
    }


def handle_upsert_account(
    payload: dict[str, object],
    db_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    account_id = str(payload.get("id") or payload.get("account_id") or "").strip()
    label = str(payload.get("label") or "").strip()
    if not account_id or not label:
        raise ValueError("account_id and label are required")

    conn = db.connect(db_path)
    try:
        existing = conn.execute(
            "SELECT color_token, plan_tier FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        raw_color = str(payload.get("color_token") or "").strip()
        raw_tier = str(payload.get("plan_tier") or "").strip()
        color_token = raw_color or (str(existing["color_token"]) if existing else "#2A9D8F")
        plan_tier = raw_tier or (str(existing["plan_tier"]) if existing else "pro")
        acc = accounts.upsert_account(conn, account_id, label, color_token, plan_tier)
        acc_list = accounts.list_accounts(conn)
    finally:
        conn.close()
    return {"account": acc, "accounts": acc_list}


def handle_calibrate_quota(
    payload: dict[str, object],
    db_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        account_id = (
            str(payload.get("account_id") or "").strip()
            or accounts.get_active_account_id(conn)
        )
        pool = str(payload.get("pool") or "gemini")
        window_type = str(payload.get("window_type") or "5h")
        raw_reset = payload.get("reset_time") or payload.get("reset_in")
        reset_time = str(raw_reset).strip() if raw_reset else None
        ts = str(payload["ts"]) if payload.get("ts") else None

        if bool(payload.get("reset_only")):
            snap = quota.update_latest_reset_time(
                conn,
                account_id=account_id,
                pool=pool,
                window_type=window_type,
                reset_time=reset_time,
                ts=ts,
            )
            return {"snapshot": snap}

        if "remaining_fraction" in payload:
            rem = float(payload["remaining_fraction"])  # type: ignore[arg-type]
        elif "remaining_pct" in payload:
            rem = float(payload["remaining_pct"]) / 100.0  # type: ignore[arg-type]
        else:
            raise ValueError("remaining_fraction or remaining_pct is required")

        source = str(payload.get("source") or "manual_calibration")

        snap = quota.record_snapshot(
            conn,
            account_id=account_id,
            pool=pool,
            window_type=window_type,
            remaining_fraction=rem,
            source=source,
            reset_time=reset_time,
            ts=ts,
        )
        return {"snapshot": snap}
    finally:
        conn.close()


def handle_delete_calibration(
    payload: dict[str, object],
    db_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    raw_id = payload.get("snapshot_id") or payload.get("id")
    if raw_id is None:
        raise ValueError("snapshot_id is required")
    conn = db.connect(db_path)
    try:
        return quota.delete_calibration_snapshot(conn, int(raw_id))  # type: ignore[arg-type]
    finally:
        conn.close()


def handle_update_settings(
    payload: dict[str, object],
    settings_path: Path | None = None,
) -> dict[str, object]:
    updated = settings.save_settings(payload, settings_path)
    if isinstance(payload, dict) and "predictor" in payload:
        try:
            from core import llm_refiner
            llm_refiner.clear_refiner_cache()
        except Exception:
            pass
    return {"settings": settings.sanitize_settings_for_ui(updated)}


def handle_notification_action(
    payload: dict[str, object],
    settings_path: Path | None = None,
) -> dict[str, object]:
    return notifications.handle_notification_action(payload, settings_path=settings_path)


def handle_accounts_list(db_path: Path | None = None) -> dict[str, object]:
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        return {
            "accounts": accounts.list_accounts(conn),
            "active_account_id": accounts.get_active_account_id(conn),
        }
    finally:
        conn.close()


def handle_get_recommendation(
    payload: dict[str, object],
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    cfg = settings.load_settings(settings_path)
    matrix = pricing.load_matrix()
    archetype = str(payload.get("task_archetype") or "code_edit").strip().lower()
    context_tokens = int(payload.get("context_tokens") or 0)
    lambda_profile = str(
        payload.get("lambda_profile") or cfg.get("lambdaProfile") or "balanced"
    ).strip().lower()
    pool_pref = str(
        payload.get("pool_preference") or cfg.get("poolPreference") or "gemini_first"
    ).strip().lower()
    min_tasks = int(payload.get("min_tasks") or 25)
    refresh_state = bool(payload.get("refresh_state", False))
    session_mode = str(payload.get("session_mode") or "planned").strip().lower()
    is_mixed_scope = bool(payload.get("is_mixed_scope", False))
    scope_level = str(payload.get("scope_level") or payload.get("scopeLevel") or "").strip().lower()
    scope_key = str(payload.get("scope_key") or payload.get("scopeKey") or "").strip().lower()

    conn = db.connect(db_path)
    try:
        if refresh_state:
            bandit.update_bandit_state(conn, matrix)
        if scope_level in ("task_category", "step_category", "archetype"):
            return bandit.recommend_hierarchical(
                conn,
                matrix=matrix,
                scope_level=scope_level,
                scope_key=scope_key or archetype,
                context_tokens=context_tokens,
                lambda_profile=lambda_profile,
                pool_preference=pool_pref,
            )
        return bandit.recommend_model(
            conn,
            task_archetype=archetype,
            context_tokens=context_tokens,
            matrix=matrix,
            lambda_profile=lambda_profile,
            min_tasks=min_tasks,
            session_mode=session_mode,
            is_mixed_scope=is_mixed_scope,
        )
    finally:
        conn.close()


def handle_preview_price_sync(
    payload: dict[str, object],
    matrix_json_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    matrix = pricing.load_matrix(matrix_json_path=matrix_json_path)
    source_url = str(payload.get("source_url") or pricing.GENAI_PRICES_URL).strip()
    raw_payload = payload.get("raw_payload")
    diff = pricing.fetch_genai_prices_diff(
        matrix,
        source_url=source_url,
        raw_payload=raw_payload if isinstance(raw_payload, (dict, list)) else None,
    )
    if raw_payload is None:
        cfg = settings.load_settings(settings_path)
        aa_key = settings.resolve_artificial_analysis_api_key(cfg)
        aa_res = pricing.fetch_artificial_analysis_benchmarks(
            aa_key,
            force=bool(payload.get("force_aa", False)),
        )
        aa_models = aa_res.get("models") if isinstance(aa_res.get("models"), list) else []
        if aa_models:
            for group_key in ("price_changes", "antigravity_up_to_date", "added"):
                items = diff.get(group_key)
                if not isinstance(items, list):
                    continue
                for item in items:
                    if not isinstance(item, dict):
                        continue
                    bm = pricing.match_artificial_analysis_benchmark(
                        str(item.get("model_id") or ""),
                        str(item.get("display_name") or ""),
                        aa_models,
                    )
                    if bm:
                        item["intelligence_index"] = bm.get("intelligence_index")
                        item["coding_index"] = bm.get("coding_index")
                        if bm.get("est_cost_per_task_usd") is not None:
                            item["est_cost_per_task_usd"] = bm.get("est_cost_per_task_usd")
        diff["aa_status"] = {
            "configured": bool(aa_key),
            "ok": bool(aa_res.get("ok")),
            "model_count": int(aa_res.get("model_count") or 0),
            "intelligence_index_version": aa_res.get("intelligence_index_version"),
            "error": aa_res.get("error"),
            "retry_after_sec": int(aa_res.get("retry_after_sec") or 0),
        }
    return diff


def handle_apply_price_sync(
    payload: dict[str, object],
    matrix_json_path: Path | None = None,
) -> dict[str, object]:
    updates = payload.get("updates")
    if not isinstance(updates, list):
        raise ValueError("updates must be a list of price update objects")
    if matrix_json_path is not None:
        target_path = matrix_json_path
    else:
        target_path = paths.get_user_matrix_path()
        if not target_path.exists():
            active = pricing.load_matrix()
            clean = {str(k): v for k, v in active.items() if not str(k).startswith("_")}
            pricing._atomic_write_text(
                target_path,
                json.dumps(clean, indent=2, ensure_ascii=False) + "\n",
            )
    return pricing.apply_price_updates(target_path, updates)


def handle_run_rollup(
    payload: dict[str, object],
    db_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    cutoff_iso = str(payload.get("cutoff_iso") or "").strip()
    if not cutoff_iso:
        days = max(1, int(payload.get("days") or 90))
        cutoff_dt = datetime.now(timezone.utc) - timedelta(days=days)
        cutoff_iso = cutoff_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    conn = db.connect(db_path)
    try:
        result = db.run_90d_rollup(conn, cutoff_iso)
        return {"cutoff_iso": cutoff_iso, **result}
    finally:
        conn.close()


def handle_resolve_quota_anomaly(
    payload: dict[str, object],
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    resolution = str(payload.get("resolution") or "").strip()
    pool = str(payload.get("pool") or "gemini").strip()
    window_type = str(payload.get("window_type") or "5h").strip()
    target_account_id = str(payload.get("target_account_id") or "").strip() or None
    since_ts = str(payload.get("since_ts") or "").strip() or None

    conn = db.connect(db_path)
    try:
        account_id = (
            str(payload.get("account_id") or "").strip()
            or accounts.get_active_account_id(conn)
        )
        res = quota.resolve_quota_anomaly(
            conn,
            account_id=account_id,
            resolution=resolution,
            pool=pool,
            window_type=window_type,
            target_account_id=target_account_id,
            since_ts=since_ts,
        )
        if resolution == "switch_account" and res.get("target_account_id"):
            settings.save_settings(
                {"activeAccountId": str(res["target_account_id"])}, settings_path
            )
        return res
    finally:
        conn.close()


def handle_task_feedback(
    payload: dict[str, object],
    db_path: Path | None = None,
) -> dict[str, object]:
    db.init_db(db_path)
    scope_level = str(payload.get("scope_level") or "task").strip().lower()
    task_id = int(payload.get("task_id") or 0)
    rating = int(payload.get("rating") or 0)
    conversation_id = str(payload.get("conversation_id") or "").strip()
    root_task_seq = int(payload.get("root_task_seq") or 0)
    checklist_step_id = int(payload.get("checklist_step_id") or 0)
    conn = db.connect(db_path)
    try:
        return bandit.record_hierarchical_feedback(
            conn,
            scope_level,
            rating,
            task_id=task_id,
            conversation_id=conversation_id,
            root_task_seq=root_task_seq,
            checklist_step_id=checklist_step_id,
        )
    finally:
        conn.close()


def query_tasks_explorer(
    payload: dict[str, object],
    db_path: Path | None = None,
) -> dict[str, object]:
    """Filterable task explorer supporting period, account, project, model, tier, pool, archetype, errors, task_query, and 3-level hierarchy."""
    db.init_db(db_path)
    period = str(payload.get("period") or "30d").strip().lower()
    account_id = str(payload.get("account_id") or "").strip()
    project_name = str(payload.get("project_name") or "").strip()
    model_id = str(payload.get("model_id") or "").strip().lower()
    tier = str(payload.get("tier") or "").strip().upper()
    pool = str(payload.get("pool") or "").strip().lower()
    archetype = str(payload.get("task_archetype") or "").strip().lower()
    task_query = str(payload.get("task_query") or "").strip().lower()
    errors_only = bool(payload.get("errors_only", False))
    limit = max(1, min(200, int(payload.get("limit") or 50)))
    offset = max(0, int(payload.get("offset") or 0))

    where: list[str] = ["COALESCE(s.is_subagent, 0) = 0"]
    params: list[object] = []

    now_utc = datetime.now(timezone.utc)
    if period == "today":
        sp_tz = timezone(timedelta(hours=-3))
        sp_midnight = datetime.now(sp_tz).replace(hour=0, minute=0, second=0, microsecond=0)
        cutoff = sp_midnight.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        where.append("COALESCE(t.ended_at, t.started_at) >= ?")
        params.append(cutoff)
    elif period in ("7d", "30d", "90d"):
        days = int(period[:-1])
        cutoff = (now_utc - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        where.append("COALESCE(t.ended_at, t.started_at) >= ?")
        params.append(cutoff)

    if account_id:
        where.append("t.account_id = ?")
        params.append(account_id)
    if project_name:
        where.append("COALESCE(t.project_name, '') = ?")
        params.append(project_name)
    if model_id:
        where.append("LOWER(t.model_id) = ?")
        params.append(model_id)
    if tier:
        where.append("UPPER(t.tier) = ?")
        params.append(tier)
    if pool == "claude_gpt":
        where.append("(LOWER(t.model_id) LIKE '%claude%' OR LOWER(t.model_id) LIKE '%gpt%')")
    elif pool == "gemini":
        where.append("(LOWER(t.model_id) NOT LIKE '%claude%' AND LOWER(t.model_id) NOT LIKE '%gpt%')")
    if archetype:
        where.append("LOWER(t.task_archetype) = ?")
        params.append(archetype)
    if errors_only:
        where.append("(t.tool_error_count > 0 OR t.user_correction_flag = 1)")

    where_sql = " AND ".join(where)

    conn = db.connect(db_path)
    try:
        # Lazy one-time backfill of root_task_seq & update_steps checklists for existing DBs
        needs_bf = conn.execute(
            "SELECT 1 FROM tasks WHERE COALESCE(root_task_seq, 0) = 0 LIMIT 1"
        ).fetchone()
        if needs_bf is not None:
            transcript.backfill_checklist_steps(conn)

        try:
            transcript.backfill_task_adjustments(conn, max_conversations=25)
        except Exception:
            pass

        checklist_ratings, prompt_ratings = bandit.load_hierarchical_feedback_maps(conn)

        all_rows = [
            dict(r)
            for r in conn.execute(
                f"""
                SELECT
                    t.id, t.conversation_id, t.task_seq, t.root_task_seq,
                    t.checklist_step_id, t.checklist_step_title,
                    t.account_id,
                    t.started_at, t.ended_at, t.duration_sec,
                    t.model_id, t.tier, t.task_archetype, t.project_name,
                    t.prompt_preview,
                    t.input_tokens, t.cache_read_tokens, t.output_tokens,
                    t.cache_hit_ratio, t.context_after_tokens,
                    t.inference_calls, t.tool_calls, t.tool_error_count,
                    t.user_correction_flag, t.semantic_correction_flag,
                    t.usd_equivalent, t.subagent_count, t.subagent_usd_equivalent,
                    t.savings_usd_vs_baseline, t.quota_pct_delta, t.quota_source, t.extra_json
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE {where_sql}
                ORDER BY COALESCE(t.ended_at, t.started_at) DESC, t.id DESC
                """,
                params,
            ).fetchall()
        ]

        total_count = len(all_rows)
        per_turn_costs: list[float] = []
        total_usd = 0.0
        total_savings = 0.0
        total_q5h = 0.0
        total_qwk = 0.0
        total_dur_sec = 0.0
        first_pass = 0

        chat_meta_map = quota.get_chats_agent_metadata(
            conn, [str(r.get("conversation_id") or "") for r in all_rows]
        )
        active_acc_fallback = accounts.get_active_account_id(conn)
        unit_q_cache: dict[tuple[str, str], dict[str, object]] = {}

        def _get_unit_q(acc_id_val: str, model_val: str) -> tuple[str, dict[str, object]]:
            pool_val = _infer_pool(model_val)
            ckey = (acc_id_val or active_acc_fallback, pool_val)
            cached = unit_q_cache.get(ckey)
            if cached is None:
                cached = quota.estimate_task_quota_deltas(
                    conn, ckey[0], pool_val, 1.0, model_id=model_val
                )
                unit_q_cache[ckey] = cached
            return pool_val, cached

        enriched: list[dict[str, object]] = []
        total_savings_q5h = 0.0
        for r in all_rows:
            usd = float(r.get("usd_equivalent") or 0.0) + float(r.get("subagent_usd_equivalent") or 0.0)
            turns = max(1, int(r.get("inference_calls") or 0))
            per_turn = round(usd / turns, 4)
            per_turn_costs.append(per_turn)
            total_usd += usd
            sav_usd = float(r.get("savings_usd_vs_baseline") or 0.0)
            total_savings += sav_usd
            total_dur_sec += float(r.get("duration_sec") or 0.0)
            extra_obj: dict[str, object] = {}
            if r.get("extra_json"):
                try:
                    p = json.loads(str(r["extra_json"]))
                    if isinstance(p, dict):
                        extra_obj = p
                except json.JSONDecodeError:
                    pass
            # Normalize quota % consistently with the current calibrated account/pool rate
            # so tasks in the same account & pool always have proportional USD <-> quota %.
            task_acc = str(r.get("account_id") or active_acc_fallback)
            task_model = str(r.get("model_id") or "")
            task_pool, unit_q = _get_unit_q(task_acc, task_model)
            unit_5h = float(unit_q.get("pct_5h") or 0.0)
            unit_wk = float(unit_q.get("pct_weekly") or 0.0)
            if usd > 0.0 and unit_5h > 0.0:
                q5 = usd * unit_5h
                qwk = usd * unit_wk
            else:
                q5 = float(r.get("quota_pct_delta") or 0.0)
                qwk = float(extra_obj.get("quota_pct_weekly_delta") or 0.0)
            sav_q5 = (sav_usd * unit_5h) if (sav_usd > 0.0 and unit_5h > 0.0) else 0.0
            total_savings_q5h += sav_q5
            usd_per_1pct = round(1.0 / unit_5h, 3) if unit_5h > 0.0 else 0.0
            total_q5h += q5
            total_qwk += qwk
            if int(r.get("tool_error_count") or 0) == 0 and int(r.get("user_correction_flag") or 0) == 0:
                first_pass += 1
            cid = str(r.get("conversation_id") or "")
            cmeta = chat_meta_map.get(cid) or {}
            rseq = int(r.get("root_task_seq") or r.get("task_seq") or 0)
            csid = int(r["checklist_step_id"]) if r.get("checklist_step_id") is not None else None
            eff_rating, rating_src = bandit.resolve_effective_rating(
                r, checklist_ratings, prompt_ratings
            )
            task_adjs: list[dict[str, object]] = []
            raw_adjs = extra_obj.get("adjustments")
            if isinstance(raw_adjs, list):
                for item in raw_adjs:
                    if isinstance(item, dict) and item.get("type"):
                        atype = str(item.get("type"))
                        meta = transcript.ADJUSTMENT_CATALOG.get(
                            atype, transcript.ADJUSTMENT_CATALOG["tool_error_other"]
                        )
                        cause_k = str(item.get("cause") or meta["cause"])
                        task_adjs.append(
                            {
                                "type": atype,
                                "label": str(item.get("label") or meta["label"]),
                                "cause": cause_k,
                                "cause_label": transcript.CAUSE_LABELS.get(cause_k, "Modelo"),
                                "tool": str(item.get("tool") or ""),
                                "count": max(1, int(item.get("count") or 1)),
                                "hint": str(item.get("hint") or ""),
                                "tip": meta["tip"],
                            }
                        )
            t_errs = int(r.get("tool_error_count") or 0)
            if t_errs > 0 and not task_adjs:
                meta = transcript.ADJUSTMENT_CATALOG["tool_error_other"]
                task_adjs.append(
                    {
                        "type": "tool_error_other",
                        "label": meta["label"],
                        "cause": meta["cause"],
                        "cause_label": transcript.CAUSE_LABELS.get(meta["cause"], "Modelo"),
                        "tool": "",
                        "count": t_errs,
                        "hint": "Sem log detalhado no transcript local",
                        "tip": meta["tip"],
                    }
                )
            if int(r.get("user_correction_flag") or 0) > 0 or int(r.get("semantic_correction_flag") or 0) > 0:
                meta = transcript.ADJUSTMENT_CATALOG["user_correction"]
                task_adjs.append(
                    {
                        "type": "user_correction",
                        "label": meta["label"],
                        "cause": meta["cause"],
                        "cause_label": transcript.CAUSE_LABELS.get(meta["cause"], "Instrução / Prompt"),
                        "tool": "",
                        "count": 1,
                        "hint": (
                            "Follow-up semântico de correção detectado"
                            if int(r.get("semantic_correction_flag") or 0) > 0
                            else "Turno seguinte pediu correção no mesmo assunto"
                        ),
                        "tip": meta["tip"],
                    }
                )
            if bool(extra_obj.get("file_backtrack")) or int(extra_obj.get("file_thrash") or 0) >= 3:
                meta = transcript.ADJUSTMENT_CATALOG["file_rework"]
                thrash_n = int(extra_obj.get("file_thrash") or 0)
                task_adjs.append(
                    {
                        "type": "file_rework",
                        "label": meta["label"],
                        "cause": meta["cause"],
                        "cause_label": transcript.CAUSE_LABELS.get(meta["cause"], "Modelo"),
                        "tool": "edit_file",
                        "count": max(1, thrash_n),
                        "hint": f"Mesmo arquivo editado {thrash_n}x na mesma tarefa" if thrash_n >= 3 else "Volta/reversão no mesmo arquivo",
                        "tip": meta["tip"],
                    }
                )
            enriched.append(
                {
                    **r,
                    "root_task_seq": rseq,
                    "checklist_step_id": csid,
                    "checklist_step_title": str(r.get("checklist_step_title") or ""),
                    "chat_short_id": cmeta.get("chat_short_id", cid[:8]),
                    "chat_title": cmeta.get("chat_title", ""),
                    "project_name": str(r.get("project_name") or cmeta.get("project_name") or ""),
                    "repo_name": cmeta.get("repo_name", ""),
                    "chat_label": cmeta.get("chat_label", f"Chat {cid[:8]}" if cid else "—"),
                    "has_subagents": bool(cmeta.get("has_subagents", False)),
                    "subagent_count": int(cmeta.get("subagent_count") or 0),
                    "task_subagent_count": int(r.get("subagent_count") or 0),
                    "task_subagent_models": [],
                    "models_sequence": [str(r.get("model_id") or "")] if r.get("model_id") else [],
                    "distinct_model_count": 1 if r.get("model_id") else 0,
                    "agent_mode": str(cmeta.get("agent_mode") or "single"),
                    "subagent_models": list(cmeta.get("subagent_models") or []),
                    "total_usd": round(usd, 4),
                    "usd_per_turn": per_turn,
                    "quota_pct_5h": round(q5, 3),
                    "quota_pct_weekly": round(qwk, 3),
                    "savings_quota_pct_5h": round(sav_q5, 3),
                    "quota_pool": task_pool,
                    "quota_usd_per_1pct": usd_per_1pct,
                    "exec_outcome": extra_obj.get("exec_outcome", "unknown"),
                    "user_rating": extra_obj.get("user_rating"),
                    "checklist_rating": checklist_ratings.get(csid) if csid else None,
                    "prompt_rating": prompt_ratings.get((cid, rseq)),
                    "effective_rating": eff_rating,
                    "rating_source": rating_src,
                    "adjustments": task_adjs,
                }
            )

        _attach_effective_prompts(conn, enriched)

        if task_query:
            enriched = [
                row
                for row in enriched
                if (
                    task_query in str(row.get("effective_prompt") or "").lower()
                    or task_query in str(row.get("prompt_preview") or "").lower()
                    or task_query in str(row.get("checklist_step_title") or "").lower()
                    or task_query in str(row.get("chat_title") or "").lower()
                    or task_query in str(row.get("chat_label") or "").lower()
                    or task_query in str(row.get("conversation_id") or "").lower()
                    or task_query in str(row.get("task_archetype") or "").lower()
                )
            ]
            total_count = len(enriched)
            per_turn_costs = sorted(float(r.get("usd_per_turn") or 0.0) for r in enriched)
            total_usd = sum(float(r.get("total_usd") or 0.0) for r in enriched)
            total_savings = sum(float(r.get("savings_usd_vs_baseline") or 0.0) for r in enriched)
            total_q5h = sum(float(r.get("quota_pct_5h") or 0.0) for r in enriched)
            total_qwk = sum(float(r.get("quota_pct_weekly") or 0.0) for r in enriched)
            total_dur_sec = sum(float(r.get("duration_sec") or 0.0) for r in enriched)
            first_pass = sum(
                1
                for r in enriched
                if int(r.get("tool_error_count") or 0) == 0
                and int(r.get("user_correction_flag") or 0) == 0
            )

        per_turn_costs.sort()
        median_per_turn = (
            per_turn_costs[len(per_turn_costs) // 2] if per_turn_costs else 0.0
        )
        avg_per_turn = (
            round(sum(per_turn_costs) / len(per_turn_costs), 4)
            if per_turn_costs
            else 0.0
        )

        # Facets for UI filter dropdowns
        projects = sorted(
            {
                str(r["project_name"])
                for r in conn.execute(
                    "SELECT DISTINCT project_name FROM tasks WHERE project_name IS NOT NULL AND project_name != ''"
                )
            }
        )
        models = sorted(
            {
                str(r["model_id"])
                for r in conn.execute(
                    "SELECT DISTINCT model_id FROM tasks WHERE model_id IS NOT NULL AND model_id != ''"
                )
            }
        )
        archetypes = sorted(
            {
                str(r["task_archetype"])
                for r in conn.execute(
                    "SELECT DISTINCT task_archetype FROM tasks WHERE task_archetype IS NOT NULL AND task_archetype != ''"
                )
            }
        )

        page_rows = enriched[offset : offset + limit]
        if page_rows:
            # 1) Exact model transition sequence per task from steps_rollup
            page_cids = sorted({str(r.get("conversation_id") or "") for r in page_rows if r.get("conversation_id")})
            if page_cids:
                ph = ",".join("?" for _ in page_cids)
                step_rows = conn.execute(
                    f"""
                    SELECT conversation_id, task_seq, model_id
                    FROM steps_rollup
                    WHERE conversation_id IN ({ph}) AND model_id IS NOT NULL AND model_id != ''
                    ORDER BY conversation_id, task_seq, step_index ASC, id ASC
                    """,
                    page_cids,
                ).fetchall()
                seq_map: dict[tuple[str, int], list[str]] = {}
                for sr in step_rows:
                    key = (str(sr["conversation_id"]), int(sr["task_seq"]))
                    mid = str(sr["model_id"])
                    lst = seq_map.setdefault(key, [])
                    if not lst or lst[-1] != mid:
                        lst.append(mid)

                # 2) Subagent sessions with timestamps to match per-task vs other-turn
                sub_time_rows = conn.execute(
                    f"""
                    SELECT
                        s.parent_conversation_id AS parent_id,
                        s.conversation_id AS sub_id,
                        COALESCE(MIN(t.started_at), s.last_active_at) AS sub_ts,
                        GROUP_CONCAT(DISTINCT NULLIF(t.model_id, '')) AS sub_models
                    FROM sessions s
                    LEFT JOIN tasks t ON t.conversation_id = s.conversation_id
                    WHERE s.is_subagent = 1 AND s.parent_conversation_id IN ({ph})
                    GROUP BY s.parent_conversation_id, s.conversation_id
                    """,
                    page_cids,
                ).fetchall()
                subs_by_parent: dict[str, list[dict[str, object]]] = {}
                for sr in sub_time_rows:
                    pid = str(sr["parent_id"] or "")
                    smods = [m for m in str(sr["sub_models"] or "").split(",") if m]
                    subs_by_parent.setdefault(pid, []).append(
                        {"sub_id": str(sr["sub_id"]), "ts": str(sr["sub_ts"] or ""), "models": smods}
                    )

                for row in page_rows:
                    cid = str(row.get("conversation_id") or "")
                    tseq = int(row.get("task_seq") or 0)
                    seq = seq_map.get((cid, tseq))
                    if seq:
                        row["models_sequence"] = seq
                        row["distinct_model_count"] = len(set(seq))

                    t_start = str(row.get("started_at") or "")
                    t_end = str(row.get("ended_at") or t_start)
                    matched_subs: set[str] = set()
                    matched_models: set[str] = set()
                    if t_start and cid in subs_by_parent:
                        for sb in subs_by_parent[cid]:
                            sts = str(sb["ts"] or "")
                            if sts and t_start <= sts <= t_end:
                                matched_subs.add(str(sb["sub_id"]))
                                for sm in sb["models"]:  # type: ignore[union-attr]
                                    matched_models.add(str(sm))
                    t_sub_cnt = max(int(row.get("task_subagent_count") or 0), len(matched_subs))
                    row["task_subagent_count"] = t_sub_cnt
                    row["task_subagent_models"] = sorted(matched_models)

            pass

        # Build 3-level hierarchy: Level 1 (Prompt/Task group) -> Level 2 (Checklist steps) -> Level 3 (Archetype executions)
        group_order: list[tuple[str, int]] = []
        grouped_tasks: dict[tuple[str, int], list[dict[str, object]]] = {}
        for row in enriched:
            gk = (str(row.get("conversation_id") or ""), int(row.get("root_task_seq") or row.get("task_seq") or 0))
            if gk not in grouped_tasks:
                group_order.append(gk)
                grouped_tasks[gk] = []
            grouped_tasks[gk].append(row)

        # Fetch checklist_steps metadata for all visible groups
        vis_cids = sorted({cid for cid, _ in group_order if cid})
        cs_meta_by_group: dict[tuple[str, int], list[dict[str, object]]] = {}
        cs_by_id: dict[int, dict[str, object]] = {}
        if vis_cids:
            ph_c = ",".join("?" for _ in vis_cids)
            for csr in conn.execute(
                f"""
                SELECT id, conversation_id, root_task_seq, step_order, title, step_category, status, first_seen_at, last_updated_at
                FROM checklist_steps
                WHERE conversation_id IN ({ph_c})
                ORDER BY root_task_seq ASC, step_order ASC, id ASC
                """,
                vis_cids,
            ).fetchall():
                d = dict(csr)
                cs_by_id[int(d["id"])] = d
                cs_meta_by_group.setdefault(
                    (str(d["conversation_id"]), int(d["root_task_seq"])), []
                ).append(d)

        # Preload step-level rollup metrics (calls, USD, models, tools/archetype) per checklist_step_id
        # so multi-step continuous turns show exact per-step consumption and archetype instead of 0.00%
        all_cs_ids = sorted(
            {int(cm["id"]) for c_list in cs_meta_by_group.values() for cm in c_list if cm.get("id")}
        )
        step_rollup_by_csid: dict[int, dict[str, object]] = {}
        if all_cs_ids:
            try:
                ph_cs = ",".join("?" for _ in all_cs_ids)
                sr_agg_rows = conn.execute(
                    f"""
                    SELECT
                        sr.checklist_step_id,
                        sr.model_id,
                        sr.tool_name,
                        sr.step_usd,
                        sr.tool_error
                    FROM steps_rollup sr
                    WHERE sr.checklist_step_id IN ({ph_cs})
                    """,
                    all_cs_ids,
                ).fetchall()
                tmp_by_cs: dict[int, dict[str, object]] = {}
                for srr in sr_agg_rows:
                    csid_k = int(srr["checklist_step_id"])
                    st_b = tmp_by_cs.setdefault(
                        csid_k,
                        {"calls": 0, "usd": 0.0, "model_usd": {}, "tools": {}, "errors": 0},
                    )
                    st_b["calls"] = int(st_b["calls"]) + 1
                    u_s = float(srr["step_usd"] or 0.0)
                    st_b["usd"] = float(st_b["usd"]) + u_s
                    st_b["errors"] = int(st_b["errors"]) + int(srr["tool_error"] or 0)
                    m_s = str(srr["model_id"] or "").strip()
                    if m_s:
                        mu = st_b["model_usd"]
                        mu[m_s] = float(mu.get(m_s, 0.0)) + max(0.0001, u_s)  # type: ignore[index]
                    tn_s = str(srr["tool_name"] or "").strip()
                    if tn_s and tn_s not in ("update_steps", "update_focus"):
                        tc_d = st_b["tools"]
                        tc_d[tn_s] = int(tc_d.get(tn_s, 0)) + 1  # type: ignore[index]
                for csid_k, st_b in tmp_by_cs.items():
                    mu = st_b["model_usd"]  # type: ignore[assignment]
                    sorted_models = [
                        k for k, _ in sorted(mu.items(), key=lambda kv: kv[1], reverse=True)  # type: ignore[union-attr]
                    ]
                    arch_step = transcript.classify_archetype(
                        st_b["tools"], int(st_b["errors"])  # type: ignore[arg-type]
                    )
                    step_rollup_by_csid[csid_k] = {
                        "calls": int(st_b["calls"]),
                        "usd": round(float(st_b["usd"]), 4),
                        "models": sorted_models,
                        "archetype": arch_step,
                    }
            except sqlite3.OperationalError:
                step_rollup_by_csid = {}

        active_account_id = accounts.get_active_account_id(conn)
        groups: list[dict[str, object]] = []
        for gk in group_order[offset : offset + max(1, limit)]:
            cid, rseq = gk
            g_tasks = grouped_tasks[gk]
            # Sort executions chronologically newest-first or oldest-first inside group (oldest-first reads like a timeline)
            g_tasks_chrono = sorted(g_tasks, key=lambda x: (int(x.get("task_seq") or 0), int(x.get("id") or 0)))
            lead = g_tasks[0]  # newest for timestamp
            prompt_title = ""
            for gt in g_tasks_chrono:
                ep = str(gt.get("effective_prompt") or gt.get("prompt_preview") or "").strip()
                if ep:
                    prompt_title = ep
                    break
            if not prompt_title:
                prompt_title = str(lead.get("chat_title") or lead.get("chat_label") or f"Tarefa #{rseq}")

            p_rating = prompt_ratings.get(gk)
            g_usd = round(sum(float(x.get("total_usd") or 0.0) for x in g_tasks), 4)
            g_q5 = round(sum(float(x.get("quota_pct_5h") or 0.0) for x in g_tasks), 3)
            g_qw = round(sum(float(x.get("quota_pct_weekly") or 0.0) for x in g_tasks), 3)
            g_models = list(dict.fromkeys(str(x.get("model_id") or "") for x in g_tasks_chrono if x.get("model_id")))
            g_tiers = list(dict.fromkeys(str(x.get("tier") or "") for x in g_tasks_chrono if x.get("tier")))
            g_archs = list(dict.fromkeys(str(x.get("task_archetype") or "") for x in g_tasks_chrono if x.get("task_archetype")))

            # Bucket tasks into checklist steps vs unassigned
            tasks_by_step: dict[int, list[dict[str, object]]] = {}
            unassigned: list[dict[str, object]] = []
            for gt in g_tasks_chrono:
                sid = gt.get("checklist_step_id")
                if sid is not None and int(sid) > 0:
                    tasks_by_step.setdefault(int(sid), []).append(gt)
                else:
                    unassigned.append(gt)

            # Detect whether this group has step-level rollup breakdown across multiple checklist steps
            group_cs_rows = cs_meta_by_group.get(gk, [])
            group_has_step_rollups = sum(
                1 for cm in group_cs_rows if int(step_rollup_by_csid.get(int(cm["id"]), {}).get("calls") or 0) > 0
            ) >= 1 and len(group_cs_rows) >= 2 and len(g_tasks) < len(group_cs_rows)
            group_sr_total_usd = sum(
                float(step_rollup_by_csid.get(int(cm["id"]), {}).get("usd") or 0.0)
                for cm in group_cs_rows
            )

            # Build Level 2 nodes preserving step_order (include defined steps even if 0 direct tasks matched filters only when no archetype/error filter narrows them)
            step_nodes: list[dict[str, object]] = []
            seen_sids: set[int] = set()
            for cmeta_row in group_cs_rows:
                sid = int(cmeta_row["id"])
                s_tasks = tasks_by_step.get(sid, [])
                sr_info = step_rollup_by_csid.get(sid)
                has_sr = bool(sr_info and int(sr_info.get("calls") or 0) > 0)
                if not s_tasks and (archetype or errors_only or model_id or tier or task_query):
                    continue
                seen_sids.add(sid)
                c_rating = checklist_ratings.get(sid)
                s_eff = c_rating if c_rating in (1, -1) else p_rating
                s_src = "direct" if c_rating in (1, -1) else ("prompt" if p_rating in (1, -1) else "implicit")
                step_cat = str(cmeta_row.get("step_category") or "").strip().lower()
                if not step_cat:
                    step_cat = taxonomy.classify_step_category(str(cmeta_row.get("title") or ""))
                fallback_arch = str(taxonomy.category_meta(step_cat).get("default_archetype") or "code_edit")

                if has_sr and (not s_tasks or group_has_step_rollups):
                    s_usd = float(sr_info["usd"])  # type: ignore[index]
                    # Distribute group's exact 5h/weekly quota proportionally by real step_usd
                    if group_sr_total_usd > 0.0001 and g_q5 > 0.0:
                        share = s_usd / group_sr_total_usd
                        s_q5 = round(g_q5 * share, 3)
                        s_qw = round(g_qw * share, 3)
                    else:
                        dom_m = (sr_info["models"][0] if sr_info["models"] else (g_models[0] if g_models else ""))  # type: ignore[index]
                        qd = quota.estimate_task_quota_deltas(conn, str(lead.get("account_id") or active_account_id), _infer_pool(dom_m), s_usd, model_id=dom_m)
                        s_q5 = float(qd["pct_5h"])
                        s_qw = float(qd["pct_weekly"])
                    s_models = list(sr_info["models"])  # type: ignore[index]
                    sr_arch = str(sr_info["archetype"] or "chat")  # type: ignore[index]
                    s_archs = [sr_arch if sr_arch != "chat" else fallback_arch]
                    s_calls = int(sr_info["calls"])  # type: ignore[index]
                    s_task_cnt = len(s_tasks) if s_tasks else 0
                else:
                    s_usd = round(sum(float(x.get("total_usd") or 0.0) for x in s_tasks), 4)
                    s_q5 = round(sum(float(x.get("quota_pct_5h") or 0.0) for x in s_tasks), 3)
                    s_qw = round(sum(float(x.get("quota_pct_weekly") or 0.0) for x in s_tasks), 3)
                    s_models = list(dict.fromkeys(str(x.get("model_id") or "") for x in s_tasks if x.get("model_id")))
                    s_archs = list(dict.fromkeys(str(x.get("task_archetype") or "") for x in s_tasks if x.get("task_archetype"))) or [fallback_arch]
                    s_calls = int(sr_info["calls"]) if has_sr else sum(int(x.get("inference_calls") or 1) for x in s_tasks)  # type: ignore[index]
                    s_task_cnt = len(s_tasks)

                step_nodes.append(
                    {
                        "checklist_step_id": sid,
                        "step_order": int(cmeta_row.get("step_order") or 0),
                        "title": str(cmeta_row.get("title") or ""),
                        "step_category": step_cat,
                        "status": str(cmeta_row.get("status") or "pending"),
                        "task_count": s_task_cnt,
                        "step_calls": s_calls,
                        "total_usd": s_usd,
                        "quota_pct_5h": s_q5,
                        "quota_pct_weekly": s_qw,
                        "models": s_models,
                        "archetypes": s_archs,
                        "checklist_rating": c_rating,
                        "effective_rating": s_eff,
                        "rating_source": s_src,
                        "tasks": s_tasks,
                    }
                )
            for sid, s_tasks in tasks_by_step.items():
                if sid in seen_sids:
                    continue
                c_rating = checklist_ratings.get(sid)
                s_eff = c_rating if c_rating in (1, -1) else p_rating
                s_src = "direct" if c_rating in (1, -1) else ("prompt" if p_rating in (1, -1) else "implicit")
                step_nodes.append(
                    {
                        "checklist_step_id": sid,
                        "step_order": 999,
                        "title": str(s_tasks[0].get("checklist_step_title") or f"Passo #{sid}"),
                        "status": "done",
                        "task_count": len(s_tasks),
                        "total_usd": round(sum(float(x.get("total_usd") or 0.0) for x in s_tasks), 4),
                        "quota_pct_5h": round(sum(float(x.get("quota_pct_5h") or 0.0) for x in s_tasks), 3),
                        "quota_pct_weekly": round(sum(float(x.get("quota_pct_weekly") or 0.0) for x in s_tasks), 3),
                        "models": list(dict.fromkeys(str(x.get("model_id") or "") for x in s_tasks if x.get("model_id"))),
                        "archetypes": list(dict.fromkeys(str(x.get("task_archetype") or "") for x in s_tasks if x.get("task_archetype"))),
                        "checklist_rating": c_rating,
                        "effective_rating": s_eff,
                        "rating_source": s_src,
                        "tasks": s_tasks,
                    }
                )

            g_adjs_raw: list[dict[str, object]] = []
            for x in g_tasks:
                x_adjs = x.get("adjustments")
                if isinstance(x_adjs, list):
                    g_adjs_raw.extend(x_adjs)
            g_adjs_merged = transcript.merge_adjustments([], g_adjs_raw, max_items=8)
            for item in g_adjs_merged:
                atype = str(item.get("type") or "tool_error_other")
                meta = transcript.ADJUSTMENT_CATALOG.get(
                    atype, transcript.ADJUSTMENT_CATALOG["tool_error_other"]
                )
                cause_k = str(item.get("cause") or meta["cause"])
                item["cause_label"] = transcript.CAUSE_LABELS.get(cause_k, "Modelo")
                item["tip"] = meta["tip"]

            groups.append(
                {
                    "group_key": f"{cid}:{rseq}",
                    "conversation_id": cid,
                    "root_task_seq": rseq,
                    "chat_short_id": lead.get("chat_short_id", cid[:8]),
                    "chat_title": lead.get("chat_title", ""),
                    "chat_label": lead.get("chat_label", ""),
                    "project_name": lead.get("project_name", ""),
                    "repo_name": lead.get("repo_name", ""),
                    "prompt_title": prompt_title,
                    "started_at": g_tasks_chrono[0].get("started_at"),
                    "ended_at": lead.get("ended_at") or lead.get("started_at"),
                    "task_count": len(g_tasks),
                    "checklist_count": len(step_nodes),
                    "total_usd": g_usd,
                    "quota_pct_5h": g_q5,
                    "quota_pct_weekly": g_qw,
                    "quota_pool": lead.get("quota_pool", "gemini"),
                    "quota_usd_per_1pct": lead.get("quota_usd_per_1pct", 0.0),
                    "tool_error_count": sum(int(x.get("tool_error_count") or 0) for x in g_tasks),
                    "user_correction_flag": int(any(int(x.get("user_correction_flag") or 0) > 0 for x in g_tasks)),
                    "subagent_count": max((int(x.get("subagent_count") or 0) for x in g_tasks), default=0),
                    "models": g_models,
                    "tiers": g_tiers,
                    "archetypes": g_archs,
                    "prompt_rating": p_rating,
                    "effective_rating": p_rating,
                    "rating_source": "direct" if p_rating in (1, -1) else "implicit",
                    "checklist_steps": step_nodes,
                    "unassigned_tasks": unassigned,
                    "adjustments": g_adjs_merged,
                }
            )

        adjustment_insights = _aggregate_adjustment_rows(enriched, limit_types=8)

        return {
            "summary": {
                "total_tasks": total_count,
                "total_groups": len(group_order),
                "total_usd": round(total_usd, 4),
                "total_savings_usd": round(total_savings, 4),
                "total_savings_quota_pct_5h": round(total_savings_q5h, 2),
                "total_quota_5h_pct": round(total_q5h, 2),
                "total_quota_weekly_pct": round(total_qwk, 2),
                "total_hours": round(total_dur_sec / 3600.0, 2),
                "first_pass_rate": round(first_pass / total_count, 4) if total_count else 1.0,
                "avg_usd_per_turn": avg_per_turn,
                "median_usd_per_turn": round(median_per_turn, 4),
            },
            "facets": {
                "projects": projects,
                "models": models,
                "archetypes": archetypes,
            },
            "adjustment_insights": adjustment_insights,
            "total": total_count,
            "total_groups": len(group_order),
            "offset": offset,
            "limit": limit,
            "rows": page_rows,
            "groups": groups,
        }
    finally:
        conn.close()


def get_long_term_analytics(
    payload: dict[str, object],
    db_path: Path | None = None,
) -> dict[str, object]:
    """Unified long-term monthly analytics merging raw tasks + monthly_rollups + account_events."""
    db.init_db(db_path)
    horizon = str(payload.get("horizon") or "12m").strip().lower()
    now_utc = datetime.now(timezone.utc)
    cutoff_month = ""
    if horizon == "30d":
        cutoff_month = (now_utc - timedelta(days=31)).strftime("%Y-%m")
    elif horizon in ("90d", "3m"):
        cutoff_month = (now_utc - timedelta(days=92)).strftime("%Y-%m")
    elif horizon == "6m":
        cutoff_month = (now_utc - timedelta(days=185)).strftime("%Y-%m")
    elif horizon == "12m":
        cutoff_month = (now_utc - timedelta(days=366)).strftime("%Y-%m")

    conn = db.connect(db_path)
    try:
        matrix = pricing.load_matrix()
        months_map: dict[str, dict[str, object]] = {}

        def _ensure_month(mk: str) -> dict[str, object]:
            if mk not in months_map:
                months_map[mk] = {
                    "month_key": mk,
                    "task_count": 0,
                    "first_pass_tasks": 0,
                    "raw_tasks_for_fp": 0,
                    "total_usd": 0.0,
                    "total_savings_usd": 0.0,
                    "total_hours": 0.0,
                    "hours_by_account": {},
                    "tier_counts": {"T1": 0, "T2": 0, "T3": 0, "T4": 0, "other": 0},
                    "pool_counts": {"gemini": 0, "claude_gpt": 0},
                    "exhaustions_5h": 0,
                    "exhaustions_weekly": 0,
                }
            return months_map[mk]

        # 1. Raw tasks (primary only)
        raw_rows = conn.execute(
            """
            SELECT
                substr(COALESCE(t.ended_at, t.started_at), 1, 7) AS mk,
                t.account_id, t.model_id, t.tier,
                t.duration_sec, t.usd_equivalent, t.subagent_usd_equivalent,
                t.savings_usd_vs_baseline, t.tool_error_count, t.user_correction_flag
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
            """
        ).fetchall()
        for r in raw_rows:
            mk = str(r["mk"] or "")
            if not mk or (cutoff_month and mk < cutoff_month):
                continue
            m = _ensure_month(mk)
            m["task_count"] = int(m["task_count"]) + 1
            m["raw_tasks_for_fp"] = int(m["raw_tasks_for_fp"]) + 1
            if int(r["tool_error_count"] or 0) == 0 and int(r["user_correction_flag"] or 0) == 0:
                m["first_pass_tasks"] = int(m["first_pass_tasks"]) + 1
            usd = float(r["usd_equivalent"] or 0.0) + float(r["subagent_usd_equivalent"] or 0.0)
            m["total_usd"] = float(m["total_usd"]) + usd
            m["total_savings_usd"] = float(m["total_savings_usd"]) + float(r["savings_usd_vs_baseline"] or 0.0)
            hrs = max(0.0, float(r["duration_sec"] or 0.0)) / 3600.0
            m["total_hours"] = float(m["total_hours"]) + hrs
            h_acc = m["hours_by_account"]
            assert isinstance(h_acc, dict)
            aid = str(r["account_id"] or "acc-1")
            h_acc[aid] = round(float(h_acc.get(aid, 0.0)) + hrs, 3)

            spec = pricing.resolve_model(str(r["model_id"] or ""), matrix)
            tier_k = str(r["tier"] or spec.tier).upper()
            tc = m["tier_counts"]
            assert isinstance(tc, dict)
            tc[tier_k if tier_k in ("T1", "T2", "T3", "T4") else "other"] += 1
            pc = m["pool_counts"]
            assert isinstance(pc, dict)
            pc[spec.pool if spec.pool in ("gemini", "claude_gpt") else "gemini"] += 1

        # 2. Rolled-up historical months (> 90d)
        roll_rows = conn.execute("SELECT * FROM monthly_rollups").fetchall()
        for r in roll_rows:
            mk = str(r["month_key"] or "")
            if not mk or (cutoff_month and mk < cutoff_month):
                continue
            m = _ensure_month(mk)
            cnt = int(r["task_count"] or 0)
            m["task_count"] = int(m["task_count"]) + cnt
            m["total_usd"] = float(m["total_usd"]) + float(r["total_usd_equivalent"] or 0.0)
            m["total_savings_usd"] = float(m["total_savings_usd"]) + float(r["total_savings_usd"] or 0.0)
            hrs = max(0.0, float(r["total_duration_sec"] or 0.0)) / 3600.0
            m["total_hours"] = float(m["total_hours"]) + hrs
            h_acc = m["hours_by_account"]
            assert isinstance(h_acc, dict)
            aid = str(r["account_id"] or "acc-1")
            h_acc[aid] = round(float(h_acc.get(aid, 0.0)) + hrs, 3)

            spec = pricing.resolve_model(str(r["model_id"] or ""), matrix)
            tc = m["tier_counts"]
            assert isinstance(tc, dict)
            tc[spec.tier if spec.tier in ("T1", "T2", "T3", "T4") else "other"] += cnt
            pc = m["pool_counts"]
            assert isinstance(pc, dict)
            pc[spec.pool if spec.pool in ("gemini", "claude_gpt") else "gemini"] += cnt

        # 3. Exhaustion events by month
        ev_rows = conn.execute(
            """
            SELECT substr(ts, 1, 7) AS mk, event_type
            FROM account_events
            WHERE event_type IN ('quota_exhausted_5h', 'quota_exhausted_weekly')
            """
        ).fetchall()
        for r in ev_rows:
            mk = str(r["mk"] or "")
            if not mk or (cutoff_month and mk < cutoff_month):
                continue
            m = _ensure_month(mk)
            if r["event_type"] == "quota_exhausted_weekly":
                m["exhaustions_weekly"] = int(m["exhaustions_weekly"]) + 1
            else:
                m["exhaustions_5h"] = int(m["exhaustions_5h"]) + 1

        ordered = []
        for mk in sorted(months_map.keys()):
            m = months_map[mk]
            raw_n = int(m["raw_tasks_for_fp"])
            fp_rate = round(int(m["first_pass_tasks"]) / raw_n, 4) if raw_n > 0 else 1.0
            ordered.append(
                {
                    "month_key": mk,
                    "task_count": int(m["task_count"]),
                    "total_usd": round(float(m["total_usd"]), 4),
                    "total_savings_usd": round(float(m["total_savings_usd"]), 4),
                    "total_hours": round(float(m["total_hours"]), 2),
                    "hours_by_account": m["hours_by_account"],
                    "tier_counts": m["tier_counts"],
                    "pool_counts": m["pool_counts"],
                    "first_pass_rate": fp_rate,
                    "exhaustions_5h": int(m["exhaustions_5h"]),
                    "exhaustions_weekly": int(m["exhaustions_weekly"]),
                }
            )

        tot_tasks = sum(int(m["task_count"]) for m in ordered)
        tot_usd = round(sum(float(m["total_usd"]) for m in ordered), 4)
        tot_sav = round(sum(float(m["total_savings_usd"]) for m in ordered), 4)
        tot_hrs = round(sum(float(m["total_hours"]) for m in ordered), 2)
        tot_raw_fp = sum(int(months_map[m["month_key"]]["raw_tasks_for_fp"]) for m in ordered)
        tot_fp = sum(int(months_map[m["month_key"]]["first_pass_tasks"]) for m in ordered)
        tot_fp_rate = round(tot_fp / tot_raw_fp, 4) if tot_raw_fp > 0 else 1.0

        return {
            "horizon": horizon,
            "months": ordered,
            "totals": {
                "total_tasks": tot_tasks,
                "total_usd": tot_usd,
                "total_savings_usd": tot_sav,
                "total_hours": tot_hrs,
                "first_pass_rate": tot_fp_rate,
            },
            "accounts": accounts.list_accounts(conn),
        }
    finally:
        conn.close()


def resolve_single_model_from_hierts(
    rec: dict[str, object],
    matrix: dict[str, object],
    tier_filter: str = "",
) -> dict[str, object]:
    """Extract the highest-scoring single model from a HierTS result, unwrapping composite orch:/swarm: arms."""
    rankings = rec.get("rankings")
    tier_req = str(tier_filter or "").strip().upper()
    orchestrator_alt: dict[str, object] | None = None
    best_single: dict[str, object] | None = None

    if isinstance(rankings, list):
        for item in rankings:
            if not isinstance(item, dict):
                continue
            mid = str(item.get("model_id") or "").strip()
            if not mid:
                continue
            if orchestration.is_composite_arm(mid):
                if orchestrator_alt is None:
                    parsed = orchestration.parse_composite_arm(mid)
                    if parsed and parsed.get("kind") == "orchestrator":
                        orchestrator_alt = {
                            "arm_id": mid,
                            "planner_model_id": parsed["planner"],
                            "executor_model_id": parsed["executor"],
                            "score": float(item.get("score") or 0.0),
                            "n_obs": int(item.get("n_obs") or 0),
                            "label": orchestration.format_orchestrator_label(mid),
                        }
                continue
            spec = pricing.resolve_model(mid, matrix)
            item_tier = str(item.get("tier") or spec.tier or "T2").upper()
            if tier_req and item_tier != tier_req:
                continue
            if best_single is None:
                best_single = {
                    "model_id": spec.model_id or mid,
                    "tier": item_tier,
                    "pool": str(item.get("pool") or spec.pool or "gemini"),
                    "score": float(item.get("score") or 0.0),
                    "n_obs": int(item.get("n_obs") or 0),
                }

    if best_single is None:
        raw_rec_id = str(rec.get("recommended_model_id") or "").strip()
        if raw_rec_id and not orchestration.is_composite_arm(raw_rec_id):
            spec = pricing.resolve_model(raw_rec_id, matrix)
            if not tier_req or spec.tier.upper() == tier_req:
                best_single = {
                    "model_id": spec.model_id or raw_rec_id,
                    "tier": spec.tier,
                    "pool": spec.pool,
                    "score": float(rec.get("confidence") or 0.0),
                    "n_obs": int(rec.get("n_obs") or 0),
                }
        elif raw_rec_id and orchestration.is_composite_arm(raw_rec_id) and orchestrator_alt is None:
            parsed = orchestration.parse_composite_arm(raw_rec_id)
            if parsed and parsed.get("kind") == "orchestrator":
                orchestrator_alt = {
                    "arm_id": raw_rec_id,
                    "planner_model_id": parsed["planner"],
                    "executor_model_id": parsed["executor"],
                    "score": float(rec.get("confidence") or 0.0),
                    "n_obs": int(rec.get("n_obs") or 0),
                    "label": orchestration.format_orchestrator_label(raw_rec_id),
                }

    if best_single is None:
        tiers_cfg = matrix.get("tiers") if isinstance(matrix.get("tiers"), dict) else {}
        fallback_tier = tier_req if tier_req in ("T1", "T2", "T3", "T4") else str(rec.get("recommended_tier") or "T2").upper()
        t_entry = tiers_cfg.get(fallback_tier) if isinstance(tiers_cfg, dict) else {}
        fb_mid = str(t_entry.get("primary") or "gemini-4-neon-low") if isinstance(t_entry, dict) else "gemini-4-neon-low"
        spec = pricing.resolve_model(fb_mid, matrix)
        best_single = {
            "model_id": spec.model_id or fb_mid,
            "tier": spec.tier,
            "pool": spec.pool,
            "score": 0.0,
            "n_obs": 0,
        }

    return {
        "mode": str(rec.get("mode") or "prior"),
        "maturity": str(rec.get("maturity") or "learning"),
        "recommended_model_id": best_single["model_id"],
        "recommended_tier": best_single["tier"],
        "recommended_pool": best_single["pool"],
        "confidence": float(rec.get("confidence") or 0.0),
        "n_obs": int(best_single.get("n_obs") or rec.get("n_obs") or 0),
        "estimated_quota_5h_per_turn_pct": float(rec.get("estimated_quota_5h_per_turn_pct") or 0.0),
        "estimated_savings_pct": float(rec.get("estimated_savings_pct") or 0.0),
        "orchestrator_alternative": orchestrator_alt,
    }


def _aggregate_adjustment_rows(
    rows: list[dict[str, object]],
    *,
    limit_types: int = 8,
) -> dict[str, object]:
    adj_type_agg: dict[str, dict[str, object]] = {}
    cause_occ: dict[str, int] = {"model": 0, "instruction": 0, "environment": 0, "infra": 0}
    adjusted_task_count = 0
    total_adj_occurrences = 0
    for row in rows:
        adjs = row.get("adjustments")
        if not isinstance(adjs, list) or not adjs:
            continue
        adjusted_task_count += 1
        seen_types_in_task: set[str] = set()
        for a in adjs:
            if not isinstance(a, dict):
                continue
            atype = str(a.get("type") or "tool_error_other")
            cnt = max(1, int(a.get("count") or 1))
            meta = transcript.ADJUSTMENT_CATALOG.get(
                atype, transcript.ADJUSTMENT_CATALOG["tool_error_other"]
            )
            cause_k = str(a.get("cause") or meta["cause"])
            cause_occ[cause_k] = cause_occ.get(cause_k, 0) + cnt
            total_adj_occurrences += cnt
            entry = adj_type_agg.get(atype)
            if entry is None:
                entry = {
                    "type": atype,
                    "label": str(a.get("label") or meta["label"]),
                    "cause": cause_k,
                    "cause_label": transcript.CAUSE_LABELS.get(cause_k, "Modelo"),
                    "tip": meta["tip"],
                    "count": 0,
                    "tasks_affected": 0,
                    "sample_hints": [],
                }
                adj_type_agg[atype] = entry
            entry["count"] = int(entry["count"]) + cnt
            if atype not in seen_types_in_task:
                entry["tasks_affected"] = int(entry["tasks_affected"]) + 1
                seen_types_in_task.add(atype)
            hint_s = str(a.get("hint") or "").strip()
            hints_list = entry["sample_hints"]
            if hint_s and isinstance(hints_list, list) and hint_s not in hints_list and len(hints_list) < 2:
                hints_list.append(hint_s)

    sorted_all = sorted(
        adj_type_agg.values(),
        key=lambda x: (-int(x["count"]), -int(x["tasks_affected"])),
    )
    for item in sorted_all:
        item["pct_of_adjusted"] = (
            round((int(item["tasks_affected"]) / adjusted_task_count) * 100.0, 1)
            if adjusted_task_count > 0
            else 0.0
        )
        item["pct_of_occurrences"] = (
            round((int(item["count"]) / total_adj_occurrences) * 100.0, 1)
            if total_adj_occurrences > 0
            else 0.0
        )

    top_adj_types = sorted_all[: max(1, int(limit_types))]
    by_cause = [
        {
            "cause": ck,
            "label": transcript.CAUSE_LABELS.get(ck, ck),
            "count": cnt,
            "pct": round((cnt / total_adj_occurrences) * 100.0, 1) if total_adj_occurrences > 0 else 0.0,
        }
        for ck, cnt in sorted(cause_occ.items(), key=lambda kv: -kv[1])
        if cnt > 0
    ]
    return {
        "total_adjusted_tasks": adjusted_task_count,
        "total_occurrences": total_adj_occurrences,
        "top_types": top_adj_types,
        "by_cause": by_cause,
        "instruction_guardrails": [x for x in sorted_all if x["cause"] == "instruction"][:limit_types],
        "model_warnings": [x for x in sorted_all if x["cause"] == "model"][:limit_types],
        "non_prompt_counts": {
            "environment": int(cause_occ.get("environment", 0)),
            "infra": int(cause_occ.get("infra", 0)),
        },
    }


def compute_adjustment_insights(
    conn: sqlite3.Connection,
    *,
    project_name: str = "",
    period: str = "30d",
    limit_types: int = 8,
) -> dict[str, object]:
    """Query adjustments for a project (falling back to global if sparse/missing)."""
    days_map = {"7d": 7, "14d": 14, "30d": 30, "60d": 60, "90d": 90}
    days = days_map.get(str(period or "30d").lower(), 30)
    since_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()

    def _fetch_rows(proj: str) -> list[dict[str, object]]:
        if proj:
            sql = """
                SELECT t.extra_json
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.project_name = ?
                  AND t.started_at >= ?
                  AND COALESCE(t.extra_json, '') != ''
            """
            raw_rows = conn.execute(sql, (proj, since_iso)).fetchall()
        else:
            sql = """
                SELECT t.extra_json
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0
                  AND t.started_at >= ?
                  AND COALESCE(t.extra_json, '') != ''
            """
            raw_rows = conn.execute(sql, (since_iso,)).fetchall()
        parsed_rows: list[dict[str, object]] = []
        for r in raw_rows:
            try:
                extra = json.loads(str(r["extra_json"] or "{}"))
                adjs = extra.get("adjustments") if isinstance(extra, dict) else None
                if isinstance(adjs, list) and adjs:
                    parsed_rows.append({"adjustments": adjs})
            except (json.JSONDecodeError, TypeError, ValueError):
                continue
        return parsed_rows

    scope = "global"
    proj_clean = str(project_name or "").strip()
    rows: list[dict[str, object]] = []
    if proj_clean:
        rows = _fetch_rows(proj_clean)
        if rows:
            scope = "project"
        else:
            rows = _fetch_rows("")
            scope = "global_fallback"
    else:
        rows = _fetch_rows("")

    agg = _aggregate_adjustment_rows(rows, limit_types=limit_types)
    agg["scope"] = scope
    agg["project_name"] = proj_clean
    agg["period"] = period
    return agg


def _category_to_archetype_map() -> dict[str, str]:
    archetypes = ("plan", "review", "code_edit", "debug", "refactor", "ops", "research", "chat")
    return {
        arch: taxonomy._ARCHETYPE_TO_CATEGORY.get(arch, "backend_logic")
        for arch in archetypes
    }


def _prior_model_for_category(category: str, matrix: dict[str, object]) -> tuple[str, str]:
    default_tier = decision_engine._STEP_REQUIRED_TIER.get(category, "T2")
    tiers_cfg = matrix.get("tiers") if isinstance(matrix.get("tiers"), dict) else {}
    t_entry = tiers_cfg.get(default_tier) if isinstance(tiers_cfg, dict) else {}
    primary_id = (
        str(t_entry.get("primary") or "gemini-4-neon-low")
        if isinstance(t_entry, dict)
        else "gemini-4-neon-low"
    )
    return default_tier, primary_id


def get_enriched_model_matrix(
    payload: dict[str, object],
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    """Return active model matrix enriched with live empirical telemetry, context rot ceilings, and HierTS winners."""
    db.init_db(db_path)
    cfg = settings.load_settings(settings_path)
    matrix = pricing.load_matrix()
    include_legacy = bool(payload.get("include_legacy", False))
    days = max(1, min(365, int(payload.get("days") or 60)))
    since_iso = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    lambda_profile = str(payload.get("lambda_profile") or cfg.get("lambdaProfile") or "balanced").strip().lower()
    pool_pref = str(payload.get("pool_preference") or cfg.get("poolPreference") or "gemini_first").strip().lower()

    conn = db.connect(db_path)
    try:
        # 1. Empirical SQL aggregates per model_id
        sql_rows = conn.execute(
            """
            SELECT
                t.model_id AS model_id,
                COUNT(*) AS tasks_observed,
                ROUND(AVG(CASE
                    WHEN COALESCE(t.tool_error_count, 0) = 0
                     AND COALESCE(t.user_correction_flag, 0) = 0
                     AND COALESCE(t.semantic_correction_flag, 0) = 0
                    THEN 100.0 ELSE 0.0
                END), 1) AS first_pass_rate_pct,
                ROUND(AVG(COALESCE(t.quota_pct_delta, 0.0)), 3) AS avg_quota_5h_pct,
                ROUND(AVG(COALESCE(t.usd_equivalent, 0.0)), 4) AS avg_cost_usd,
                ROUND(AVG(COALESCE(t.duration_sec, 0.0)), 1) AS avg_duration_sec
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND t.started_at >= ?
            GROUP BY t.model_id
            """,
            (since_iso,),
        ).fetchall()
        emp_by_model: dict[str, dict[str, object]] = {}
        for r in sql_rows:
            mid = str(r["model_id"] or "").strip().lower()
            if not mid:
                continue
            emp_by_model[mid] = {
                "tasks_observed": int(r["tasks_observed"] or 0),
                "first_pass_rate_pct": float(r["first_pass_rate_pct"] or 0.0),
                "avg_quota_5h_pct": float(r["avg_quota_5h_pct"] or 0.0),
                "avg_cost_usd": float(r["avg_cost_usd"] or 0.0),
                "avg_duration_sec": float(r["avg_duration_sec"] or 0.0),
            }

        # 2. Context rot safe ceilings per model
        rot_ceilings: dict[str, int | None] = {}
        try:
            rot_data = diagnostics.compute_context_rot_curves(conn, days=days)
            models_rot = rot_data.get("models", {}) if isinstance(rot_data, dict) else {}
            if isinstance(models_rot, dict):
                for mid_k, info in models_rot.items():
                    if isinstance(info, dict):
                        ceil_v = info.get("empirical_safe_ceiling_tokens")
                        if ceil_v is not None:
                            rot_ceilings[str(mid_k).lower()] = int(ceil_v)
        except Exception:
            pass

        # 3. Live HierTS winners across all 8 canonical categories
        winners_by_model: dict[str, list[str]] = {}
        winners_by_category: dict[str, str] = {}
        for cat in taxonomy.CANONICAL_CATEGORIES:
            rec = bandit.recommend_hierarchical(
                conn,
                matrix=matrix,
                scope_level="task_category",
                scope_key=cat,
                context_tokens=50_000,
                lambda_profile=lambda_profile,
                pool_preference=pool_pref,
            )
            resolved = resolve_single_model_from_hierts(rec, matrix)
            w_mid = str(resolved["recommended_model_id"]).lower()
            winners_by_model.setdefault(w_mid, []).append(cat)
            winners_by_category[cat] = str(resolved["recommended_model_id"])

        # 4. Build enriched models list (+ optional cached Artificial Analysis benchmarks)
        aa_key = settings.resolve_artificial_analysis_api_key(cfg)
        aa_res = pricing.fetch_artificial_analysis_benchmarks(
            aa_key,
            force=bool(payload.get("force_aa", False)),
        )
        aa_models = aa_res.get("models") if isinstance(aa_res.get("models"), list) else []
        models_raw = matrix.get("models") if isinstance(matrix.get("models"), dict) else {}
        enriched_models: list[dict[str, object]] = []
        for mid, entry in models_raw.items():
            if not isinstance(entry, dict):
                continue
            status = str(entry.get("status") or "active").lower()
            if not include_legacy and status in ("legacy", "deprecated"):
                continue
            mid_l = str(mid).lower()
            emp = emp_by_model.get(mid_l, {})
            in_p = float(entry.get("input_per_1m") or 0.0)
            c_p = float(entry.get("cached_per_1m") or 0.0)
            out_p = float(entry.get("output_per_1m") or 0.0)
            aa_bm = pricing.match_artificial_analysis_benchmark(
                str(mid),
                str(entry.get("display_name") or mid),
                aa_models,
            )
            ref_task_usd = pricing._estimate_reference_task_cost_usd(in_p, out_p, c_p)
            enriched_models.append(
                {
                    "model_id": str(mid),
                    "display_name": str(entry.get("display_name") or mid),
                    "model_family": str(entry.get("model_family") or ""),
                    "provider": pricing._infer_provider_group(str(mid)),
                    "effort": str(entry.get("effort") or "medium"),
                    "tier": str(entry.get("tier") or "T2"),
                    "pool": str(entry.get("pool") or _infer_pool(str(mid))),
                    "input_per_1m": in_p,
                    "cached_per_1m": c_p,
                    "output_per_1m": out_p,
                    "ref_cost_per_task_usd": (
                        aa_bm.get("est_cost_per_task_usd")
                        if (aa_bm and aa_bm.get("est_cost_per_task_usd") is not None)
                        else ref_task_usd
                    ),
                    "context_window": int(entry.get("context_window") or 0),
                    "status": status,
                    "pareto_dominated": bool(entry.get("pareto_dominated", False)),
                    "benchmarks": {
                        "intelligence_index": aa_bm.get("intelligence_index") if aa_bm else None,
                        "coding_index": aa_bm.get("coding_index") if aa_bm else None,
                        "agentic_index": aa_bm.get("agentic_index") if aa_bm else None,
                        "aa_slug": aa_bm.get("slug") if aa_bm else "",
                    },
                    "empirical": {
                        "tasks_observed": int(emp.get("tasks_observed") or 0),
                        "first_pass_rate_pct": float(emp.get("first_pass_rate_pct") or 0.0),
                        "avg_quota_5h_pct": float(emp.get("avg_quota_5h_pct") or 0.0),
                        "avg_cost_usd": float(emp.get("avg_cost_usd") or 0.0),
                        "avg_duration_sec": float(emp.get("avg_duration_sec") or 0.0),
                        "empirical_safe_ceiling_tokens": rot_ceilings.get(mid_l),
                        "bandit_winning_categories": winners_by_model.get(mid_l, []),
                    },
                }
            )

        # 5. Build tiers_comparison T1..T4 (Prior vs Live HierTS winners)
        tiers_raw = matrix.get("tiers") if isinstance(matrix.get("tiers"), dict) else {}
        tiers_comparison: dict[str, dict[str, object]] = {}
        for t_key in ("T1", "T2", "T3", "T4"):
            t_cfg = tiers_raw.get(t_key) if isinstance(tiers_raw.get(t_key), dict) else {}
            p_mid = str(t_cfg.get("primary") or "")
            p_emp = emp_by_model.get(p_mid.lower(), {})
            mapped_cats = [
                cat for cat in taxonomy.CANONICAL_CATEGORIES
                if decision_engine._STEP_REQUIRED_TIER.get(cat, "T2") == t_key
            ]
            divergent_winners: list[dict[str, str]] = [
                {"category": cat, "model_id": winners_by_category[cat]}
                for cat in mapped_cats
                if winners_by_category.get(cat, "").lower() != p_mid.lower()
            ]
            tiers_comparison[t_key] = {
                "role": str(t_cfg.get("role") or ""),
                "primary": p_mid,
                "escalation": list(t_cfg.get("escalation") or []),
                "diverges_from_prior": bool(divergent_winners),
                "bandit_divergences": divergent_winners,
                "primary_empirical": {
                    "tasks_observed": int(p_emp.get("tasks_observed") or 0),
                    "first_pass_rate_pct": float(p_emp.get("first_pass_rate_pct") or 0.0),
                    "avg_quota_5h_pct": float(p_emp.get("avg_quota_5h_pct") or 0.0),
                    "avg_cost_usd": float(p_emp.get("avg_cost_usd") or 0.0),
                },
            }

        health = pricing.check_matrix_health(matrix)
        safe_bench = settings.sanitize_settings_for_ui(cfg).get("benchmarks", {})
        return {
            "source": health["source"],
            "health": health,
            "days": days,
            "models": enriched_models,
            "tiers_comparison": tiers_comparison,
            "aa_status": {
                "configured": bool(aa_key),
                "has_saved_key": bool(safe_bench.get("hasArtificialAnalysisKey")) if isinstance(safe_bench, dict) else False,
                "key_hint": str(safe_bench.get("artificialAnalysisApiKeyHint") or "") if isinstance(safe_bench, dict) else "",
                "env_present": bool(safe_bench.get("artificialAnalysisEnvPresent")) if isinstance(safe_bench, dict) else False,
                "ok": bool(aa_res.get("ok")),
                "cached": bool(aa_res.get("cached")),
                "model_count": int(aa_res.get("model_count") or 0),
                "intelligence_index_version": aa_res.get("intelligence_index_version"),
                "fetched_at": str(aa_res.get("fetched_at") or ""),
                "error": aa_res.get("error"),
                "retry_after_sec": int(aa_res.get("retry_after_sec") or 0),
            },
            "refresh_prompt": pricing.build_refresh_models_prompt(),
        }
    finally:
        conn.close()


def get_planning_context(
    payload: dict[str, object],
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    """1-shot unified planning payload combining HierTS, Viterbi DP, adjustments, friction, context rot & quota."""
    db.init_db(db_path)
    cfg = settings.load_settings(settings_path)
    matrix = pricing.load_matrix()

    project_name = str(payload.get("project_name") or "").strip()
    lambda_profile = str(payload.get("lambda_profile") or cfg.get("lambdaProfile") or "balanced").strip().lower()
    pool_pref = str(payload.get("pool_preference") or cfg.get("poolPreference") or "gemini_first").strip().lower()
    current_model_id = str(payload.get("current_model_id") or "").strip()
    context_tokens = max(0, int(payload.get("context_tokens") or 0))
    days = max(1, min(180, int(payload.get("days") or 30)))

    raw_cats = payload.get("categories")
    if isinstance(raw_cats, list) and raw_cats:
        categories = [str(c).strip().lower() for c in raw_cats if str(c).strip()]
    else:
        categories = list(taxonomy.CANONICAL_CATEGORIES)

    raw_steps = payload.get("steps")
    steps: list[dict[str, object]] = []
    if isinstance(raw_steps, list):
        for s in raw_steps:
            if not isinstance(s, dict):
                continue
            norm = dict(s)
            if not norm.get("step_category") and norm.get("category"):
                norm["step_category"] = norm["category"]
            steps.append(norm)

    conn = db.connect(db_path)
    try:
        routing_by_category: dict[str, dict[str, object]] = {}
        hierts_winners: dict[str, str] = {}
        for cat in categories:
            rec = bandit.recommend_hierarchical(
                conn,
                matrix=matrix,
                scope_level="task_category",
                scope_key=cat,
                context_tokens=context_tokens or 50_000,
                lambda_profile=lambda_profile,
                pool_preference=pool_pref,
            )
            resolved = resolve_single_model_from_hierts(rec, matrix)
            _, prior_mid = _prior_model_for_category(cat, matrix)
            resolved["prior_model_id"] = prior_mid
            resolved["diverges_from_prior"] = (
                str(resolved["recommended_model_id"]).lower() != prior_mid.lower()
            )
            routing_by_category[cat] = resolved
            hierts_winners[cat] = str(resolved["recommended_model_id"])

        viterbi_plan: dict[str, object] | None = None
        if steps:
            viterbi_plan = decision_engine.optimize_checklist_models(
                conn,
                matrix,
                steps,
                current_model_id=current_model_id,
                context_tokens=context_tokens,
                pool_preference=pool_pref,
                lambda_profile=lambda_profile,
                hierts_winners=hierts_winners,
            )

        adj_insights = compute_adjustment_insights(
            conn,
            project_name=project_name,
            period=f"{days}d",
            limit_types=8,
        )

        repo_friction: list[dict[str, object]] = []
        try:
            hm = diagnostics.compute_repo_friction_heatmap(
                conn,
                days=days,
                limit=5,
                project_name=project_name or None,
            )
            if isinstance(hm, list):
                repo_friction = hm[:5]
        except Exception:
            pass

        rot_ceilings: dict[str, int] = {}
        default_safe_ceiling = 150_000
        try:
            rot = diagnostics.compute_context_rot_curves(conn, days=max(days, 60))
            if isinstance(rot, dict):
                default_safe_ceiling = int(rot.get("default_safe_ceiling_tokens") or 150_000)
                models_rot = rot.get("models")
                if isinstance(models_rot, dict):
                    for mid_k, info in models_rot.items():
                        if isinstance(info, dict) and info.get("empirical_safe_ceiling_tokens") is not None:
                            rot_ceilings[str(mid_k)] = int(info["empirical_safe_ceiling_tokens"])
        except Exception:
            pass

        quota_headroom: dict[str, object] = {}
        try:
            acc_row = conn.execute("SELECT id FROM accounts WHERE is_active = 1 LIMIT 1").fetchone()
            active_acc_id = str(acc_row["id"]) if acc_row else str(cfg.get("activeAccountId") or "acc-1")
            quota_headroom = predictor.compute_quota_forecast(conn, active_acc_id, matrix)
        except Exception:
            pass

        health = pricing.check_matrix_health(matrix)
        return {
            "engine": "unified_hierts_viterbi",
            "project_name": project_name,
            "lambda_profile": lambda_profile,
            "pool_preference": pool_pref,
            "matrix_source": health["source"],
            "routing_by_category": routing_by_category,
            "viterbi_plan": viterbi_plan,
            "adjustment_insights": adj_insights,
            "repo_friction_hotspots": repo_friction,
            "context_rot_ceilings": rot_ceilings,
            "default_safe_ceiling_tokens": default_safe_ceiling,
            "quota_headroom": quota_headroom,
            "matrix_health": health,
        }
    finally:
        conn.close()


def handle_update_model_matrix(payload: dict[str, object]) -> dict[str, object]:
    matrix_payload = payload.get("matrix") or payload.get("matrix_payload")
    if not isinstance(matrix_payload, dict):
        return {"ok": False, "errors": ["matrix payload must be a JSON object"], "warnings": []}
    md_summary = str(payload.get("markdown_summary") or "")
    return pricing.save_user_matrix(matrix_payload, markdown_summary=md_summary)


def handle_reset_model_matrix(_payload: dict[str, object] | None = None) -> dict[str, object]:
    return pricing.reset_user_matrix()


def get_routing_profile(
    payload: dict[str, object],
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    """Batch empirical routing profile for skills (writing-plans, brainstorming, model-cost-router)."""
    db.init_db(db_path)
    cfg = settings.load_settings(settings_path)
    matrix = pricing.load_matrix()
    project_name = str(payload.get("project_name") or "").strip()
    lambda_profile = str(payload.get("lambda_profile") or cfg.get("lambdaProfile") or "balanced").strip().lower()
    pool_pref = str(payload.get("pool_preference") or cfg.get("poolPreference") or "gemini_first").strip().lower()

    conn = db.connect(db_path)
    try:
        by_category: dict[str, dict[str, object]] = {}
        for cat in taxonomy.CANONICAL_CATEGORIES:
            rec = bandit.recommend_hierarchical(
                conn,
                matrix=matrix,
                scope_level="task_category",
                scope_key=cat,
                context_tokens=50_000,
                lambda_profile=lambda_profile,
                pool_preference=pool_pref,
            )
            by_category[cat] = resolve_single_model_from_hierts(rec, matrix)

        by_archetype: dict[str, dict[str, object]] = {}
        for arch, cat in _category_to_archetype_map().items():
            by_archetype[arch] = dict(by_category[cat])

        project_insights: dict[str, object] = {}
        if project_name:
            p_row = conn.execute(
                """
                SELECT
                    COUNT(*) AS tasks,
                    ROUND(AVG(t.tool_error_count), 2) AS avg_errors,
                    ROUND(AVG(CASE WHEN t.context_after_tokens >= 130000 THEN t.tool_error_count END), 2) AS high_ctx_errors,
                    ROUND(AVG(t.quota_pct_delta), 3) AS avg_quota_5h_pct
                FROM tasks t
                LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
                WHERE COALESCE(s.is_subagent, 0) = 0 AND t.project_name = ?
                """,
                (project_name,),
            ).fetchone()
            if p_row is not None:
                project_insights = {
                    "project_name": project_name,
                    "tasks": int(p_row["tasks"] or 0),
                    "avg_tool_errors": float(p_row["avg_errors"] or 0.0),
                    "high_context_avg_errors": float(p_row["high_ctx_errors"] or 0.0),
                    "avg_quota_5h_pct_per_task": float(p_row["avg_quota_5h_pct"] or 0.0),
                }

        return {
            "lambda_profile": lambda_profile,
            "by_category": by_category,
            "by_archetype": by_archetype,
            "project_insights": project_insights,
            "model_matrix_health": pricing.check_matrix_health(matrix),
        }
    finally:
        conn.close()


def get_prediction_overview(
    payload: dict[str, object] | None = None,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    req = payload or {}
    cfg = settings.load_settings(settings_path)
    matrix = pricing.load_matrix()
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        acc_id = str(req.get("account_id") or "").strip() or accounts.get_active_account_id(conn)
        conv_id = str(req.get("conversation_id") or "").strip()
        if not conv_id:
            row = conn.execute(
                "SELECT conversation_id FROM sessions WHERE COALESCE(is_subagent, 0) = 0 ORDER BY last_active_at DESC LIMIT 1"
            ).fetchone()
            conv_id = str(row["conversation_id"]) if row else ""
        days = int(req.get("days") or 30)
        forecast = predictor.compute_quota_forecast(conn, matrix=matrix, account_id=acc_id)
        pacing = predictor.compute_pacing_and_spillover(
            conn, account_id=acc_id, forecast=forecast, settings_cfg=cfg
        )
        profiles = predictor.compute_project_cost_profiles(conn, days=days)
        accuracy = predictor.compute_prediction_accuracy(conn, days=days)
        chat_behavior = (
            predictor.compute_chat_behavior_forecast(conn, conv_id, matrix=matrix)
            if conv_id
            else None
        )
        proj_rows = conn.execute(
            """
            SELECT DISTINCT COALESCE(NULLIF(TRIM(repo_name), ''), NULLIF(TRIM(project_name), '')) AS pname
            FROM sessions
            WHERE COALESCE(NULLIF(TRIM(repo_name), ''), NULLIF(TRIM(project_name), '')) IS NOT NULL
            ORDER BY last_active_at DESC
            LIMIT 30
            """
        ).fetchall()
        projects = [str(r["pname"]) for r in proj_rows if r["pname"]]
        llm_cfg = (cfg.get("predictor") or {}).get("llmRefiner") or {}
        return {
            "account_id": acc_id,
            "conversation_id": conv_id,
            "forecast": forecast,
            "pacing": pacing,
            "chat_behavior": chat_behavior,
            "project_profiles": profiles,
            "projects": projects,
            "accuracy": accuracy,
            "llm_refiner_config": llm_cfg,
        }
    finally:
        conn.close()


def handle_simulate_prompt(
    payload: dict[str, object],
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    cfg = dict(settings.load_settings(settings_path))
    req_profile = str(payload.get("priority_profile") or payload.get("lambda_profile") or "").strip().lower()
    if req_profile in ("auto", "frugal", "economic", "balanced", "quality", "max_quality"):
        cfg["lambdaProfile"] = req_profile
    req_ref_model = str(payload.get("refiner_model") or "").strip()
    req_ref_effort = str(payload.get("refiner_effort") or "").strip().lower()
    req_ref_provider = str(payload.get("refiner_provider") or "").strip().lower()
    if req_ref_model or req_ref_effort or req_ref_provider:
        pred_raw = cfg.get("predictor")
        pred_cfg: dict[str, object] = dict(pred_raw) if isinstance(pred_raw, dict) else {}
        ref_raw = pred_cfg.get("llmRefiner")
        ref_cfg: dict[str, object] = dict(ref_raw) if isinstance(ref_raw, dict) else {}
        if req_ref_provider:
            ref_cfg["provider"] = req_ref_provider
        if req_ref_model:
            ref_cfg["model"] = req_ref_model
        if req_ref_effort:
            ref_cfg["reasoningEffort"] = req_ref_effort
        pred_cfg["llmRefiner"] = ref_cfg
        cfg["predictor"] = pred_cfg
    matrix = pricing.load_matrix()
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        acc_id = str(payload.get("account_id") or "").strip() or accounts.get_active_account_id(conn)
        mode = str(payload.get("mode") or "single").strip().lower()
        project_name = str(payload.get("project_name") or "").strip()
        repo_name = str(payload.get("repo_name") or project_name).strip()
        context_tokens = int(payload.get("context_tokens") or 0)
        use_llm = bool(payload.get("use_llm_refiner", payload.get("use_llm", False)))
        raw_prompt = str(payload.get("prompt_text") or payload.get("prompt") or "")

        if mode == "batch" or isinstance(payload.get("prompts"), list) or isinstance(payload.get("items"), list):
            raw_list = payload.get("prompts") if isinstance(payload.get("prompts"), list) else payload.get("items")
            prompts_list: list[str] = []
            if isinstance(raw_list, list):
                for entry in raw_list:
                    if isinstance(entry, str) and entry.strip():
                        prompts_list.append(entry.strip())
                    elif isinstance(entry, dict):
                        txt = str(entry.get("prompt_text") or entry.get("prompt") or entry.get("text") or "").strip()
                        if txt:
                            prompts_list.append(txt)
            elif raw_prompt.strip():
                prompts_list = [ln.strip() for ln in raw_prompt.splitlines() if ln.strip()]
            return predictor.simulate_batch(
                conn,
                matrix=matrix,
                prompts=prompts_list,
                account_id=acc_id,
                project_name=project_name,
                repo_name=repo_name,
                context_tokens=context_tokens,
                settings_cfg=cfg,
                use_llm_refiner=use_llm,
            )
        if mode == "concurrency" or payload.get("extra_chats") is not None or isinstance(payload.get("hypothetical_chats"), list):
            hyps = payload.get("hypothetical_chats")
            if not isinstance(hyps, list) or not hyps:
                n_extra = max(1, min(12, int(payload.get("extra_chats") or 1)))
                pool = str(payload.get("pool") or "gemini")
                tier = str(payload.get("tier") or "T2")
                category = str(payload.get("category") or "backend_logic")
                model_id = str(payload.get("model_id") or "")
                hyps = [
                    {"pool": pool, "tier": tier, "category": category, "model_id": model_id}
                    for _ in range(n_extra)
                ]
            return predictor.simulate_concurrency_what_if(
                conn,
                matrix=matrix,
                account_id=acc_id,
                hypothetical_chats=hyps,
            )
        manual_override = payload.get("manual_override")
        override_dict = manual_override if isinstance(manual_override, dict) else None
        raw_attachments = payload.get("attachments")
        att_list = raw_attachments if isinstance(raw_attachments, list) else None
        return predictor.simulate_prompt(
            conn,
            matrix=matrix,
            prompt_text=raw_prompt,
            account_id=acc_id,
            project_name=project_name,
            repo_name=repo_name,
            context_tokens=context_tokens,
            execution_mode=str(payload.get("execution_mode") or "auto"),
            current_model_id=str(payload.get("current_model_id") or ""),
            use_llm_refiner=use_llm,
            manual_override=override_dict,
            attachments=att_list,
            settings_cfg=cfg,
        )
    finally:
        conn.close()


def handle_test_llm_refiner(
    payload: dict[str, object] | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    from core import llm_refiner

    cfg = settings.load_settings(settings_path)
    base_refiner = dict((cfg.get("predictor") or {}).get("llmRefiner") or {})
    if isinstance(payload, dict):
        override = payload.get("llmRefiner") if isinstance(payload.get("llmRefiner"), dict) else payload
        for k in ("enabled", "mode", "provider", "endpoint", "model", "reasoningEffort", "apiKeyEnvVar", "apiKey", "timeoutSec"):
            if k in override and override[k] not in (None, ""):
                base_refiner[k] = override[k]
        if override.get("api_key") and not override.get("apiKey"):
            base_refiner["apiKey"] = override["api_key"]
        if override.get("api_key_env_var") and not override.get("apiKeyEnvVar"):
            base_refiner["apiKeyEnvVar"] = override["api_key_env_var"]
        if override.get("baseUrl") and not override.get("endpoint"):
            base_refiner["endpoint"] = override["baseUrl"]
    return llm_refiner.test_refiner_connection(base_refiner)


def handle_ai_analyses_list(
    payload: dict[str, object] | None = None,
    db_path: Path | None = None,
) -> dict[str, object]:
    limit = int((payload or {}).get("limit") or 40)
    conn = db.connect(db_path)
    try:
        return predictor.list_ai_prompt_analyses(conn, limit=limit)
    finally:
        conn.close()


def handle_rate_ai_analysis(
    payload: dict[str, object] | None = None,
    db_path: Path | None = None,
) -> dict[str, object]:
    body = payload if isinstance(payload, dict) else {}
    analysis_id = int(body.get("id") or body.get("analysis_id") or 0)
    rating = int(body.get("rating") or 0)
    if analysis_id <= 0:
        return {"ok": False, "error": "ID de análise inválido."}
    conn = db.connect(db_path)
    try:
        return predictor.rate_ai_prompt_analysis(conn, analysis_id, rating)
    finally:
        conn.close()


def handle_refine_history(
    payload: dict[str, object] | None = None,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    from core import llm_refiner

    req = payload or {}
    cfg = settings.load_settings(settings_path)
    refiner_cfg = dict((cfg.get("predictor") or {}).get("llmRefiner") or {})
    limit = int(req.get("limit") or 20)
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        return llm_refiner.refine_recent_tasks_batch(conn, refiner_cfg, limit=limit)
    finally:
        conn.close()


def get_diagnostics_overview(
    payload: dict[str, object] | None = None,
    *,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    from core import diagnostics

    req = payload if isinstance(payload, dict) else {}
    cfg = settings.load_settings(settings_path)
    days = max(1, int(req.get("days") or 30))
    conv_id = str(req.get("conversation_id") or "").strip()
    ctx_report = req.get("context_report") if isinstance(req.get("context_report"), dict) else None

    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        acc_id = str(req.get("account_id") or "").strip() or accounts.get_active_account_id(conn)
        return diagnostics.build_diagnostics_overview(
            conn,
            account_id=acc_id,
            conversation_id=conv_id,
            context_report=ctx_report,
            days=days,
            settings_cfg=cfg,
        )
    finally:
        conn.close()


def get_account_schedule(
    payload: dict[str, object] | None = None,
    *,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, object]:
    from core import scheduler

    req = payload if isinstance(payload, dict) else {}
    cfg = settings.load_settings(settings_path)
    horizon = max(1, int(req.get("horizon_hours") or 12))
    db.init_db(db_path)
    conn = db.connect(db_path)
    try:
        return scheduler.compute_account_rotation_schedule(conn, cfg, horizon_hours=horizon)
    finally:
        conn.close()


def handle_snooze_chat(
    payload: dict[str, object] | None = None,
    *,
    settings_path: Path | None = None,
) -> dict[str, object]:
    req = payload if isinstance(payload, dict) else {}
    cid = str(req.get("conversation_id") or "").strip()
    if not cid:
        return {"ok": False, "error": "conversation_id is required"}
    snooze = bool(req.get("snooze", True))
    hours = max(1, int(req.get("hours") or 4))
    cfg = settings.load_settings(settings_path)
    snoozed_raw = cfg.get("snoozedConversations")
    snoozed_map: dict[str, object] = dict(snoozed_raw) if isinstance(snoozed_raw, dict) else {}
    if snooze:
        until_iso = (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
        snoozed_map[cid] = until_iso
    else:
        snoozed_map[cid] = ""
        until_iso = None
    settings.save_settings({"snoozedConversations": snoozed_map}, settings_path)
    return {"ok": True, "conversation_id": cid, "snoozed": snooze, "until_iso": until_iso}


def _parse_cli_payload(argv: list[str]) -> dict[str, object]:
    if len(argv) < 3:
        return {}
    raw = argv[2]
    if raw == "-":
        raw = sys.stdin.read()
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("JSON payload must be an object")
    return parsed


def _dispatch_query(cmd: str, payload: dict[str, object]) -> object:
    if cmd == "chat-state":
        conv_id = str(payload.get("conversation_id") or "") or None
        return get_chat_state(conversation_id=conv_id)
    if cmd == "global-state":
        conv_id = str(payload.get("conversation_id") or "") or None
        return get_global_state(conversation_id=conv_id)
    if cmd == "switch-account":
        return handle_switch_account(payload)
    if cmd == "upsert-account":
        return handle_upsert_account(payload)
    if cmd == "calibrate-quota":
        return handle_calibrate_quota(payload)
    if cmd == "delete-calibration":
        return handle_delete_calibration(payload)
    if cmd == "update-settings":
        return handle_update_settings(payload)
    if cmd == "accounts-list":
        return handle_accounts_list()
    if cmd == "recommendation":
        return handle_get_recommendation(payload)
    if cmd == "preview-price-sync":
        return handle_preview_price_sync(payload)
    if cmd == "apply-price-sync":
        return handle_apply_price_sync(payload)
    if cmd == "run-rollup":
        return handle_run_rollup(payload)
    if cmd == "explore":
        return query_tasks_explorer(payload)
    if cmd == "long-term":
        return get_long_term_analytics(payload)
    if cmd == "routing-profile":
        return get_routing_profile(payload)
    if cmd == "model-matrix":
        return get_enriched_model_matrix(payload)
    if cmd == "model-matrix-reset":
        return handle_reset_model_matrix(payload)
    if cmd == "model-matrix-update":
        return handle_update_model_matrix(payload)
    if cmd == "planning-context":
        return get_planning_context(payload)
    if cmd == "resolve-quota-anomaly":
        return handle_resolve_quota_anomaly(payload)
    if cmd == "task-feedback":
        return handle_task_feedback(payload)
    if cmd == "notification-action":
        return handle_notification_action(payload)
    if cmd == "predict-overview":
        return get_prediction_overview(payload)
    if cmd == "predict-simulate":
        return handle_simulate_prompt(payload)
    if cmd == "predict-test-refiner":
        return handle_test_llm_refiner(payload)
    if cmd == "predict-refine-history":
        return handle_refine_history(payload)
    if cmd == "predict-ai-analyses":
        return handle_ai_analyses_list(payload)
    if cmd == "predict-rate-ai-analysis":
        return handle_rate_ai_analysis(payload)
    if cmd == "diagnostics":
        return get_diagnostics_overview(payload)
    if cmd == "scheduler":
        return get_account_schedule(payload)
    if cmd == "snooze-chat":
        return handle_snooze_chat(payload)
    if cmd == "update-status":
        return updater.get_update_status(force=bool(payload.get("force", False)))
    if cmd == "update-check":
        return updater.get_update_status(force=True)
    if cmd == "update-apply":
        zip_url = str(payload.get("zip_url") or payload.get("zipUrl") or "").strip() or None
        return updater.apply_release_update(zip_url=zip_url)
    if cmd == "test-os-notify":
        return os_notify.send_os_notification(
            str(payload.get("title") or "Agy Pulse"),
            str(payload.get("body") or "Notificação nativa de teste do sistema operacional."),
            sound_preset=str(payload.get("soundPreset") or payload.get("sound_preset") or "double"),
            sound_volume=float(payload.get("soundVolume") if payload.get("soundVolume") is not None else payload.get("sound_volume", 0.55)),
            play_sound=(payload.get("playSound") is not False and payload.get("play_sound") is not False),
        )
    raise ValueError(f"Unknown command: {cmd}")


def _run_worker_loop() -> int:
    """Persistent NDJSON stdin/stdout worker eliminating cold Python boot per request."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        req_id: object = None
        try:
            req = json.loads(line)
            if not isinstance(req, dict):
                raise ValueError("Worker request must be a JSON object")
            req_id = req.get("id")
            cmd = str(req.get("cmd") or "").strip()
            payload = req.get("payload")
            if not isinstance(payload, dict):
                payload = {}
            result = _dispatch_query(cmd, payload)
            resp: dict[str, object] = {"id": req_id, "ok": True, "result": result}
        except Exception as exc:
            resp = {"id": req_id, "ok": False, "error": str(exc)}
        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv
    if len(args) < 2:
        sys.stderr.write("Usage: python core/queries.py <cmd> [json-args]\n")
        return 2

    cmd = args[1].strip()
    if cmd == "worker":
        return _run_worker_loop()
    try:
        payload = _parse_cli_payload(args)
        out = _dispatch_query(cmd, payload)
    except Exception as exc:
        sys.stdout.write(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 1

    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
