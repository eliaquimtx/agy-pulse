from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Ensure plugin root is on sys.path when executed as a standalone script.
_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT))

from core import accounts, bandit, db, pricing, quota, settings, transcript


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
        if resolved_id:
            row = conn.execute(
                "SELECT conversation_id FROM sessions WHERE conversation_id = ?",
                (resolved_id,),
            ).fetchone()
            if row is None:
                fallback = transcript.get_latest_primary_conversation_id(conn)
                if fallback is not None:
                    resolved_id = fallback
        else:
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

        total_input = sum(int(t.get("input_tokens") or 0) for t in tasks_rows)
        total_cache = sum(int(t.get("cache_read_tokens") or 0) for t in tasks_rows)
        total_output = sum(int(t.get("output_tokens") or 0) for t in tasks_rows)
        total_usd = round(
            sum(float(t.get("usd_equivalent") or 0.0) for t in tasks_rows), 6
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

        return {
            "conversation_id": resolved_id,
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
                "avg_cache_hit_ratio": avg_cache_hit,
                "peak_context_tokens": peak_ctx,
            },
            "model_context_window": model_context_window,
            "context_compact_target_tokens": 150_000,
            "context_budget_tokens": int(cfg.get("contextBudgetTokens") or 256_000),
            "settings": cfg,
        }
    finally:
        conn.close()


def get_global_state(
    db_path: Path | None = None,
    settings_path: Path | None = None,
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

        kpis = {
            "total_tasks": total_tasks,
            "total_sessions": total_sessions,
            "total_active_hours": active_hours["total_hours"],
            "total_usd_equivalent": round(total_usd, 6),
            "total_savings_usd": round(total_savings, 6),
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
                ROUND(AVG(t.usd_equivalent + t.subagent_usd_equivalent), 6) AS avg_usd,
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
        archetype_matrix = [dict(r) for r in arch_rows]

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
                COALESCE(SUM(t.usd_equivalent), 0.0) AS total_usd,
                COALESCE(SUM(t.savings_usd_vs_baseline), 0.0) AS total_savings
            FROM sessions s
            LEFT JOIN tasks t ON t.conversation_id = s.conversation_id
            WHERE s.is_subagent = 0
            GROUP BY s.conversation_id
            ORDER BY s.last_active_at DESC
            LIMIT 15
            """
        ).fetchall()
        recent_sessions = [dict(r) for r in recent_sess_rows]

        latest_conv_id = transcript.get_latest_primary_conversation_id(conn)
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
            latest_chat = {
                "conversation_id": latest_conv_id,
                "session": dict(ls_row) if ls_row is not None else None,
                "tasks": lt_rows[-10:],
                "totals": {
                    "task_count": len(lt_rows),
                    "total_usd_equivalent": round(
                        sum(float(t.get("usd_equivalent") or 0.0) for t in lt_rows), 6
                    ),
                    "total_savings_usd": round(
                        sum(
                            float(t.get("savings_usd_vs_baseline") or 0.0)
                            for t in lt_rows
                        ),
                        6,
                    ),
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

        recommendation = bandit.recommend_model(
            conn,
            task_archetype=rec_archetype,
            context_tokens=int(latest_chat["totals"]["peak_context_tokens"] or 0),  # type: ignore[index]
            matrix=matrix,
            lambda_profile=lambda_profile,
        )

        return {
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
            "archetype_matrix": archetype_matrix,
            "monthly_rollups": monthly_rollups,
            "recommendation": recommendation,
            "recent_sessions": recent_sessions,
            "latest_chat": latest_chat,
            "model_matrix_health": matrix_health,
            "tiers": matrix.get("tiers", {}),
            "models": matrix.get("models", {}),
            "settings": cfg,
        }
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
    color_token = str(payload.get("color_token") or "#2A9D8F").strip()
    plan_tier = str(payload.get("plan_tier") or "pro").strip()
    if not account_id or not label:
        raise ValueError("account_id and label are required")

    conn = db.connect(db_path)
    try:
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
        if "remaining_fraction" in payload:
            rem = float(payload["remaining_fraction"])  # type: ignore[arg-type]
        elif "remaining_pct" in payload:
            rem = float(payload["remaining_pct"]) / 100.0  # type: ignore[arg-type]
        else:
            raise ValueError("remaining_fraction or remaining_pct is required")

        reset_time = str(payload["reset_time"]) if payload.get("reset_time") else None
        source = str(payload.get("source") or "manual_calibration")
        ts = str(payload["ts"]) if payload.get("ts") else None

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


def handle_update_settings(
    payload: dict[str, object],
    settings_path: Path | None = None,
) -> dict[str, object]:
    updated = settings.save_settings(payload, settings_path)
    return {"settings": updated}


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
    min_tasks = int(payload.get("min_tasks") or 25)
    refresh_state = bool(payload.get("refresh_state", False))

    conn = db.connect(db_path)
    try:
        if refresh_state:
            bandit.update_bandit_state(conn, matrix)
        return bandit.recommend_model(
            conn,
            task_archetype=archetype,
            context_tokens=context_tokens,
            matrix=matrix,
            lambda_profile=lambda_profile,
            min_tasks=min_tasks,
        )
    finally:
        conn.close()


def handle_preview_price_sync(
    payload: dict[str, object],
    matrix_json_path: Path | None = None,
) -> dict[str, object]:
    matrix = pricing.load_matrix(matrix_json_path=matrix_json_path)
    source_url = str(payload.get("source_url") or pricing.GENAI_PRICES_URL).strip()
    raw_payload = payload.get("raw_payload")
    return pricing.fetch_genai_prices_diff(
        matrix,
        source_url=source_url,
        raw_payload=raw_payload if isinstance(raw_payload, (dict, list)) else None,
    )


def handle_apply_price_sync(
    payload: dict[str, object],
    matrix_json_path: Path | None = None,
) -> dict[str, object]:
    updates = payload.get("updates")
    if not isinstance(updates, list):
        raise ValueError("updates must be a list of price update objects")
    target_path = (
        matrix_json_path if matrix_json_path is not None else pricing._default_matrix_path()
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


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv
    if len(args) < 2:
        sys.stderr.write("Usage: python core/queries.py <cmd> [json-args]\n")
        return 2

    cmd = args[1].strip()
    try:
        payload = _parse_cli_payload(args)
        if cmd == "chat-state":
            conv_id = str(payload.get("conversation_id") or "") or None
            out = get_chat_state(conversation_id=conv_id)
        elif cmd == "global-state":
            out = get_global_state()
        elif cmd == "switch-account":
            out = handle_switch_account(payload)
        elif cmd == "upsert-account":
            out = handle_upsert_account(payload)
        elif cmd == "calibrate-quota":
            out = handle_calibrate_quota(payload)
        elif cmd == "update-settings":
            out = handle_update_settings(payload)
        elif cmd == "accounts-list":
            out = handle_accounts_list()
        elif cmd == "recommendation":
            out = handle_get_recommendation(payload)
        elif cmd == "preview-price-sync":
            out = handle_preview_price_sync(payload)
        elif cmd == "apply-price-sync":
            out = handle_apply_price_sync(payload)
        elif cmd == "run-rollup":
            out = handle_run_rollup(payload)
        else:
            raise ValueError(f"Unknown command: {cmd}")
    except Exception as exc:
        sys.stdout.write(json.dumps({"error": str(exc)}, ensure_ascii=False))
        return 1

    sys.stdout.write(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
