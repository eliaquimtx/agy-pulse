from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

# Append plugin root (never prepend at index 0) so local `mcp/` directory
# cannot shadow the third-party `mcp` SDK installed in `.venv`.
_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT) not in sys.path:
    sys.path.append(str(_PLUGIN_ROOT))

from core import db, decision_engine, os_notify, paths, pricing, queries, settings, taxonomy, updater

APP_URI = "ui://agy-pulse/dashboard.html"
APP_MIME_TYPE = "text/html;profile=mcp-app"
APP_RESOURCE_META: dict[str, Any] = {"ui": {"prefersBorder": False}}

GLOBAL_DASHBOARD_META: dict[str, Any] = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "global", "title": "Agy Pulse"},
        ]
    },
}

APP_ONLY_META: dict[str, Any] = {"ui": {"visibility": ["app"]}}

_ARCHETYPE_DEFAULT_TIER: dict[str, str] = {
    "plan": "T1",
    "review": "T1",
    "debug": "T2",
    "code_edit": "T2",
    "refactor": "T2",
    "ops": "T3",
    "research": "T4",
    "chat": "T3",
}

_REFRESH_MODELS_PROMPT = (
    "Execute the --refresh-models protocol described in "
    "skills/model-cost-router/references/refresh-models-protocol.md: "
    "verify current model availability, pricing, workload-split Pareto frontier "
    "(Artificial Analysis + Terminal-Bench + practical coding leaderboards like aicodingdaily.com/leaderboard "
    "+ tool-call error rates + local HierTS telemetry), and persist via "
    "agy-pulse_telemetry:update_model_matrix (or update both "
    "skills/model-cost-router/references/model-matrix.md and "
    "skills/model-cost-router/references/model-matrix.json in lockstep)."
)


def read_dashboard_html(ui_dir: Path | None = None) -> str:
    target = (ui_dir or (_PLUGIN_ROOT / "ui")) / "dashboard.html"
    if target.exists():
        return target.read_text(encoding="utf-8")
    return (
        "<!doctype html><html><head><meta charset='utf-8'><title>Agy Pulse</title></head>"
        "<body><h1>Agy Pulse Global Dashboard</h1><p>Dashboard UI pending Block D.</p></body></html>"
    )


def open_dashboard(
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Entrypoint for the global sidebar MCP App. Handles {} input and stays < 1 MiB."""
    state = queries.get_global_state(db_path=db_path, settings_path=settings_path)
    kpis = state["kpis"]
    return {
        "summary": {
            "active_account_id": state["active_account_id"],
            "total_tasks": kpis["total_tasks"],  # type: ignore[index]
            "total_sessions": kpis["total_sessions"],  # type: ignore[index]
            "total_active_hours": kpis["total_active_hours"],  # type: ignore[index]
            "total_usd_equivalent": kpis["total_usd_equivalent"],  # type: ignore[index]
            "total_savings_usd": kpis["total_savings_usd"],  # type: ignore[index]
            "avg_cache_hit_ratio": kpis["avg_cache_hit_ratio"],  # type: ignore[index]
        },
        "model_matrix_health": state["model_matrix_health"],
        "hint": "Call app_get_dashboard to load full timeline, accounts, and archetype datasets.",
    }


def get_usage_summary(
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    state = queries.get_global_state(db_path=db_path, settings_path=settings_path)
    return {
        "kpis": state["kpis"],
        "active_account_id": state["active_account_id"],
        "accounts": state["accounts"],
        "active_hours": state["active_hours"],
        "autonomy": state["autonomy"],
        "model_matrix_health": state["model_matrix_health"],
    }


def audit_session(
    conversation_id: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    state = queries.get_chat_state(
        conversation_id=conversation_id or None,
        db_path=db_path,
        settings_path=settings_path,
    )
    return {
        "conversation_id": state["conversation_id"],
        "active_account_id": state["active_account_id"],
        "session": state["session"],
        "totals": state["totals"],
        "last_task": state["last_task"],
        "task_count": len(state["tasks"]),  # type: ignore[arg-type]
    }


def get_recommendation(
    task_archetype: str = "code_edit",
    tier: str = "",
    context_tokens: int = 0,
    lambda_profile: str = "",
    category: str = "",
    current_model_id: str = "",
    force_prior: bool = False,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Unified recommendation using HierTS + model-matrix prior fallback."""
    matrix = pricing.load_matrix()
    tiers_cfg = matrix.get("tiers", {})
    archetype = (task_archetype or "code_edit").strip().lower() or "code_edit"
    cat = (category or "").strip().lower()
    pinned_tier = (tier or "").strip().upper()

    if force_prior or (pinned_tier in ("T1", "T2", "T3", "T4") and db_path is None and not cat):
        resolved_tier = pinned_tier if pinned_tier in ("T1", "T2", "T3", "T4") else _ARCHETYPE_DEFAULT_TIER.get(archetype, "T2")
        tier_info = tiers_cfg.get(resolved_tier, {}) if isinstance(tiers_cfg, dict) else {}
        primary_id = str(tier_info.get("primary") if isinstance(tier_info, dict) else "") or "gemini-4-neon-low"
        spec = pricing.resolve_model(primary_id, matrix)
        escalation = (
            list(tier_info.get("escalation", []))
            if isinstance(tier_info, dict) and isinstance(tier_info.get("escalation"), list)
            else []
        )
        return {
            "source": "model-matrix",
            "phase": 3,
            "mode": "prior",
            "task_archetype": archetype,
            "category": cat,
            "tier": resolved_tier,
            "recommended_tier": resolved_tier,
            "role": str(tier_info.get("role", "")) if isinstance(tier_info, dict) else "",
            "recommended_model": spec.model_id,
            "recommended_model_id": spec.model_id,
            "recommended_pool": spec.pool,
            "display_name": spec.display_name,
            "escalation": escalation,
            "context_tokens": max(0, int(context_tokens)),
            "context_bucket": "small",
            "context_window": spec.context_window,
            "lambda_profile": lambda_profile or "balanced",
            "confidence": 0.0,
            "evidence_summary": "Model-matrix prior",
            "estimated_savings_pct": 0.0,
            "cold_start_candidate": None,
            "orchestrator_alternative": None,
            "rankings": [],
            "observed_tasks": 0,
            "min_tasks": 25,
            "pricing_per_1m": {
                "input": spec.input_per_1m,
                "cached": spec.cached_per_1m,
                "output": spec.output_per_1m,
            },
            "matrix_health": pricing.check_matrix_health(matrix),
        }

    resolved_cat = cat or taxonomy._ARCHETYPE_TO_CATEGORY.get(archetype, "backend_logic")
    req_payload: dict[str, object] = {
        "task_archetype": archetype,
        "context_tokens": max(0, int(context_tokens)),
        "lambda_profile": lambda_profile,
        "scope_level": "task_category",
        "scope_key": resolved_cat,
    }

    bandit_rec = queries.handle_get_recommendation(
        req_payload,
        db_path=db_path,
        settings_path=settings_path,
    )
    resolved = queries.resolve_single_model_from_hierts(
        bandit_rec,
        matrix,
        tier_filter=pinned_tier if pinned_tier in ("T1", "T2", "T3", "T4") else "",
    )
    resolved_tier = str(resolved.get("recommended_tier") or _ARCHETYPE_DEFAULT_TIER.get(archetype, "T2"))
    if resolved_tier not in ("T1", "T2", "T3", "T4"):
        resolved_tier = _ARCHETYPE_DEFAULT_TIER.get(archetype, "T2")
    tier_info = tiers_cfg.get(resolved_tier, {}) if isinstance(tiers_cfg, dict) else {}
    primary_id = str(resolved.get("recommended_model_id") or "gemini-4-neon-low")
    mode = str(resolved.get("mode") or "prior")
    source = "bandit" if mode == "bandit" else "model-matrix"

    switch_advisory: dict[str, Any] | None = None
    cur_mid = (current_model_id or "").strip()
    if cur_mid:
        cfg = settings.load_settings(settings_path)
        pool_pref = str(cfg.get("poolPreference") or "gemini_first").strip().lower()
        eff_lam = str(lambda_profile or cfg.get("lambdaProfile") or "balanced").strip().lower()
        db.init_db(db_path)
        conn = db.connect(db_path)
        try:
            switch_advisory = decision_engine.optimize_checklist_models(
                conn,
                matrix,
                [{"step_category": resolved_cat}],
                current_model_id=cur_mid,
                context_tokens=max(0, int(context_tokens)),
                pool_preference=pool_pref,
                lambda_profile=eff_lam,
                hierts_winners={resolved_cat: primary_id},
            )
        finally:
            conn.close()

    escalation = (
        list(tier_info.get("escalation", []))
        if isinstance(tier_info, dict) and isinstance(tier_info.get("escalation"), list)
        else []
    )
    spec = pricing.resolve_model(primary_id, matrix)

    return {
        "source": source,
        "phase": 3,
        "mode": mode,
        "task_archetype": archetype,
        "category": resolved_cat,
        "current_model_id": cur_mid,
        "switch_advisory": switch_advisory,
        "tier": resolved_tier,
        "recommended_tier": resolved_tier,
        "role": str(tier_info.get("role", "")) if isinstance(tier_info, dict) else "",
        "recommended_model": spec.model_id,
        "recommended_model_id": spec.model_id,
        "recommended_pool": spec.pool,
        "display_name": spec.display_name,
        "escalation": escalation,
        "context_tokens": max(0, int(context_tokens)),
        "context_bucket": bandit_rec.get("context_bucket", "small"),
        "context_window": spec.context_window,
        "lambda_profile": bandit_rec.get("lambda_profile", "balanced"),
        "confidence": resolved.get("confidence", 0.0),
        "evidence_summary": bandit_rec.get("evidence_summary", ""),
        "estimated_savings_pct": resolved.get("estimated_savings_pct", 0.0),
        "cold_start_candidate": bandit_rec.get("cold_start_candidate"),
        "orchestrator_alternative": resolved.get("orchestrator_alternative"),
        "rankings": bandit_rec.get("rankings", []),
        "observed_tasks": bandit_rec.get("observed_tasks", 0),
        "min_tasks": bandit_rec.get("min_tasks", 25),
        "pricing_per_1m": {
            "input": spec.input_per_1m,
            "cached": spec.cached_per_1m,
            "output": spec.output_per_1m,
        },
        "matrix_health": pricing.check_matrix_health(matrix),
    }


def sync_catalog(
    source_url: str = "",
    raw_payload: dict[str, Any] | list[Any] | None = None,
) -> dict[str, Any]:
    """On-demand reviewable diff against pydantic/genai-prices (never mutates model-matrix.json)."""
    matrix = pricing.load_matrix()
    models = matrix.get("models", {})
    url = (source_url or "").strip() or pricing.GENAI_PRICES_URL
    try:
        diff = pricing.fetch_genai_prices_diff(
            matrix,
            source_url=url,
            raw_payload=raw_payload,
        )
        return {
            "status": "preview_ready",
            "synced": False,
            "model_count": len(models) if isinstance(models, dict) else 0,
            "model_matrix_health": pricing.check_matrix_health(matrix),
            "diff": diff,
            "message": (
                f"Reviewable diff ready: {len(diff['added'])} added, "
                f"{len(diff['price_changes'])} price changes, "
                f"{diff['unchanged_count']} unchanged. Call app_apply_price_sync to apply."
            ),
        }
    except (urllib.error.URLError, OSError, json.JSONDecodeError, ValueError) as exc:
        return {
            "status": "fetch_failed",
            "synced": False,
            "model_count": len(models) if isinstance(models, dict) else 0,
            "model_matrix_health": pricing.check_matrix_health(matrix),
            "error": str(exc),
            "message": "Could not fetch genai-prices; local model-matrix.json remains unchanged.",
        }


# --- App-only tools (hidden from LLM context) ---------------------------------


def app_get_dashboard(
    conversation_id: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.get_global_state(
        db_path=db_path,
        settings_path=settings_path,
        conversation_id=conversation_id or None,
    )


def app_switch_account(
    target_account_id: str,
    exhausted_window: str = "",
    pool: str = "gemini",
    note: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_switch_account(
        {
            "target_account_id": target_account_id,
            "exhausted_window": exhausted_window or None,
            "pool": pool,
            "note": note,
        },
        db_path=db_path,
        settings_path=settings_path,
    )


def app_upsert_account(
    account_id: str,
    label: str,
    color_token: str = "",
    plan_tier: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_upsert_account(
        {
            "account_id": account_id,
            "label": label,
            "color_token": color_token,
            "plan_tier": plan_tier,
        },
        db_path=db_path,
    )


def app_calibrate_quota(
    account_id: str = "",
    pool: str = "gemini",
    window_type: str = "5h",
    remaining_fraction: float = 1.0,
    reset_time: str = "",
    reset_only: bool = False,
    db_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_calibrate_quota(
        {
            "account_id": account_id,
            "pool": pool,
            "window_type": window_type,
            "remaining_fraction": remaining_fraction,
            "reset_time": reset_time or None,
            "reset_only": reset_only,
        },
        db_path=db_path,
    )


def app_update_settings(
    patch: dict[str, Any],
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_update_settings(patch, settings_path=settings_path)


def get_routing_profile(
    project_name: str = "",
    lambda_profile: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Batch empirical routing profile for writing-plans, brainstorming, and model-cost-router."""
    return queries.get_routing_profile(
        {"project_name": project_name, "lambda_profile": lambda_profile},
        db_path=db_path,
        settings_path=settings_path,
    )


def get_planning_context(
    project_name: str = "",
    categories: str | list[str] = "",
    steps: str | list[dict[str, Any]] = "",
    current_model_id: str = "",
    context_tokens: int = 0,
    days: int = 30,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """1-shot unified planning context (HierTS + Viterbi + adjustments + friction + context rot + quota)."""
    parsed_cats: list[str] = []
    if isinstance(categories, list):
        parsed_cats = [str(c).strip() for c in categories if str(c).strip()]
    elif isinstance(categories, str) and categories.strip():
        raw_c = categories.strip()
        if raw_c.startswith("["):
            try:
                loaded_c = json.loads(raw_c)
                if isinstance(loaded_c, list):
                    parsed_cats = [str(c).strip() for c in loaded_c if str(c).strip()]
            except json.JSONDecodeError:
                parsed_cats = [c.strip() for c in raw_c.split(",") if c.strip()]
        else:
            parsed_cats = [c.strip() for c in raw_c.split(",") if c.strip()]

    parsed_steps: list[dict[str, Any]] = []
    if isinstance(steps, list):
        parsed_steps = [s for s in steps if isinstance(s, dict)]
    elif isinstance(steps, str) and steps.strip():
        try:
            loaded_s = json.loads(steps.strip())
            if isinstance(loaded_s, list):
                parsed_steps = [s for s in loaded_s if isinstance(s, dict)]
        except json.JSONDecodeError:
            parsed_steps = []

    return queries.get_planning_context(
        {
            "project_name": project_name,
            "categories": parsed_cats,
            "steps": parsed_steps,
            "current_model_id": current_model_id,
            "context_tokens": max(0, int(context_tokens)),
            "days": max(1, int(days)),
        },
        db_path=db_path,
        settings_path=settings_path,
    )


def get_model_matrix(
    include_legacy: bool = False,
    days: int = 60,
    force_aa: bool = False,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Return active model matrix enriched with live empirical telemetry, context rot ceilings, and HierTS winners."""
    return queries.get_enriched_model_matrix(
        {
            "include_legacy": bool(include_legacy),
            "days": max(1, int(days)),
            "force_aa": bool(force_aa),
        },
        db_path=db_path,
        settings_path=settings_path,
    )


def update_model_matrix(
    matrix_json: str | dict[str, Any] = "",
    markdown_summary: str = "",
    reset_to_default: bool = False,
) -> dict[str, Any]:
    """Validate and save an OTA-safe user model matrix override, or reset to the bundled release matrix."""
    if reset_to_default:
        return queries.handle_reset_model_matrix({})
    if isinstance(matrix_json, dict):
        parsed_matrix = matrix_json
    elif isinstance(matrix_json, str) and matrix_json.strip():
        try:
            parsed_matrix = json.loads(matrix_json)
        except json.JSONDecodeError as exc:
            return {"ok": False, "errors": [f"Invalid JSON: {exc}"], "warnings": []}
    else:
        return {"ok": False, "errors": ["matrix_json is required unless reset_to_default=True"], "warnings": []}
    return queries.handle_update_model_matrix(
        {"matrix": parsed_matrix, "markdown_summary": markdown_summary}
    )


def app_get_model_matrix(
    include_legacy: bool = False,
    days: int = 60,
    force_aa: bool = False,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return get_model_matrix(
        include_legacy=include_legacy,
        days=days,
        force_aa=force_aa,
        db_path=db_path,
        settings_path=settings_path,
    )


def app_reset_model_matrix() -> dict[str, Any]:
    return queries.handle_reset_model_matrix({})


def app_get_update_status() -> dict[str, Any]:
    return updater.get_update_status(force=False)


def app_check_update(force: bool = True) -> dict[str, Any]:
    return updater.get_update_status(force=bool(force))


def app_apply_update(zip_url: str = "") -> dict[str, Any]:
    return updater.apply_release_update(zip_url=str(zip_url or ""))


def app_test_os_notification(
    title: str = "Agy Pulse",
    body: str = "Notificação nativa de teste do sistema operacional.",
    sound_preset: str = "double",
    sound_volume: float = 0.55,
    play_sound: bool = True,
) -> dict[str, Any]:
    return os_notify.send_os_notification(
        str(title or "Agy Pulse"),
        str(body or "Notificação nativa de teste do sistema operacional."),
        sound_preset=str(sound_preset or "double"),
        sound_volume=float(sound_volume),
        play_sound=bool(play_sound),
    )


def app_get_recommendation(
    task_archetype: str = "code_edit",
    context_tokens: int = 0,
    lambda_profile: str = "",
    session_mode: str = "planned",
    is_mixed_scope: bool = False,
    scope_level: str = "",
    scope_key: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_get_recommendation(
        {
            "task_archetype": task_archetype,
            "context_tokens": context_tokens,
            "lambda_profile": lambda_profile,
            "session_mode": session_mode,
            "is_mixed_scope": is_mixed_scope,
            "scope_level": scope_level,
            "scope_key": scope_key,
        },
        db_path=db_path,
        settings_path=settings_path,
    )


def app_explore_tasks(
    period: str = "30d",
    account_id: str = "",
    project_name: str = "",
    model_id: str = "",
    tier: str = "",
    pool: str = "",
    task_archetype: str = "",
    task_query: str = "",
    errors_only: bool = False,
    limit: int = 50,
    offset: int = 0,
    db_path: Path | None = None,
) -> dict[str, Any]:
    return queries.query_tasks_explorer(
        {
            "period": period,
            "account_id": account_id,
            "project_name": project_name,
            "model_id": model_id,
            "tier": tier,
            "pool": pool,
            "task_archetype": task_archetype,
            "task_query": task_query,
            "errors_only": errors_only,
            "limit": limit,
            "offset": offset,
        },
        db_path=db_path,
    )


def app_long_term_analytics(
    horizon: str = "12m",
    db_path: Path | None = None,
) -> dict[str, Any]:
    return queries.get_long_term_analytics({"horizon": horizon}, db_path=db_path)


def app_resolve_quota_anomaly(
    resolution: str,
    account_id: str = "",
    pool: str = "gemini",
    window_type: str = "5h",
    target_account_id: str = "",
    since_ts: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_resolve_quota_anomaly(
        {
            "resolution": resolution,
            "account_id": account_id,
            "pool": pool,
            "window_type": window_type,
            "target_account_id": target_account_id,
            "since_ts": since_ts,
        },
        db_path=db_path,
        settings_path=settings_path,
    )


def app_task_feedback(
    task_id: int = 0,
    rating: int = 0,
    scope_level: str = "task",
    conversation_id: str = "",
    root_task_seq: int = 0,
    checklist_step_id: int = 0,
    db_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_task_feedback(
        {
            "scope_level": scope_level,
            "task_id": task_id,
            "rating": rating,
            "conversation_id": conversation_id,
            "root_task_seq": root_task_seq,
            "checklist_step_id": checklist_step_id,
        },
        db_path=db_path,
    )


def app_preview_price_sync(
    source_url: str = "",
    raw_payload: dict[str, Any] | list[Any] | None = None,
) -> dict[str, Any]:
    return queries.handle_preview_price_sync(
        {
            "source_url": source_url,
            "raw_payload": raw_payload,
        }
    )


def app_apply_price_sync(
    updates: list[dict[str, Any]],
    matrix_json_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_apply_price_sync(
        {"updates": updates},
        matrix_json_path=matrix_json_path,
    )


def app_run_rollup(
    cutoff_iso: str = "",
    days: int = 90,
    db_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_run_rollup(
        {"cutoff_iso": cutoff_iso, "days": days},
        db_path=db_path,
    )


def app_toggle_popup(runtime_state_path: Path | None = None) -> dict[str, Any]:
    rt_path = runtime_state_path or paths.get_runtime_state_path()
    if not rt_path.exists():
        return {"ok": False, "error": "sidecar_not_running"}
    try:
        rt = json.loads(rt_path.read_text(encoding="utf-8"))
        base_url = str(rt.get("url") or "").rstrip("/")
        if not base_url and rt.get("port"):
            base_url = f"http://127.0.0.1:{int(rt['port'])}"
        if not base_url:
            return {"ok": False, "error": "invalid_runtime_state"}
        req = urllib.request.Request(
            f"{base_url}/api/popup/toggle",
            data=b"{}",
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def app_get_sync_version(
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Return lightweight (<1ms) cross-process sync fingerprint for live Dashboard refresh."""
    return paths.get_sync_stamp(db_path=db_path, settings_path=settings_path)


def app_notification_action(
    action: str,
    id: str = "",
    ids: list[str] | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_notification_action(
        {"action": action, "id": id, "ids": ids or []},
        settings_path=settings_path,
    )


def app_delete_calibration(
    snapshot_id: int,
    db_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_delete_calibration(
        {"snapshot_id": snapshot_id},
        db_path=db_path,
    )


def app_reload_plugin() -> dict[str, Any]:
    """Hot-reload all core.* Python modules in topological order without dropping the MCP session."""
    import importlib
    from datetime import datetime, timezone

    order = [
        "core.paths",
        "core.settings",
        "core.db",
        "core.pricing",
        "core.counterfactual",
        "core.taxonomy",
        "core.accounts",
        "core.orchestration",
        "core.quota",
        "core.transcript",
        "core.bandit",
        "core.intent",
        "core.llm_refiner",
        "core.predictor",
        "core.notifications",
        "core.queries",
    ]
    reloaded: list[str] = []
    errors: list[str] = []
    for mod_name in order:
        mod = sys.modules.get(mod_name)
        if mod is not None:
            try:
                importlib.reload(mod)
                reloaded.append(mod_name)
            except Exception as exc:
                errors.append(f"{mod_name}: {exc}")
    global paths, pricing, queries
    paths = sys.modules.get("core.paths", paths)
    pricing = sys.modules.get("core.pricing", pricing)
    queries = sys.modules.get("core.queries", queries)
    return {
        "ok": len(errors) == 0,
        "reloaded_count": len(reloaded),
        "reloaded_modules": reloaded,
        "errors": errors,
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def app_start_model_refresh(project_id: str = "") -> dict[str, Any]:
    """Return the copyable --refresh-models prompt without auto-spawning background chats."""
    _ = project_id
    return {
        "started": False,
        "reason": "manual_trigger_only",
        "fallbackPrompt": pricing.build_refresh_models_prompt(),
    }


def simulate_prompt_cost(
    prompt_text: str,
    project_name: str = "",
    context_tokens: int = 0,
    execution_mode: str = "auto",
    use_llm_refiner: bool = False,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Pre-flight cost, quota (%5h / %weekly), and model recommendation simulator."""
    return queries.handle_simulate_prompt(
        {
            "prompt_text": prompt_text,
            "project_name": project_name,
            "context_tokens": context_tokens,
            "execution_mode": execution_mode,
            "use_llm_refiner": use_llm_refiner,
        },
        db_path=db_path,
        settings_path=settings_path,
    )


def get_quota_forecast(
    account_id: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Return probabilistic quota runway (P50/P85/P95), burn-down, and pacing forecast."""
    overview = queries.get_prediction_overview(
        {"account_id": account_id} if account_id else {},
        db_path=db_path,
        settings_path=settings_path,
    )
    acc_rot: dict[str, Any] = {}
    drift_sum: dict[str, Any] = {}
    try:
        acc_rot = queries.get_account_schedule(db_path=db_path, settings_path=settings_path)
    except Exception:
        pass
    try:
        from core import db as _db, drift as _drift

        _db.init_db(db_path)
        _conn = _db.connect(db_path)
        try:
            acc_id = account_id or str(overview.get("account_id") or "acc-1")
            drift_sum = _drift.compute_drift_summary(_conn, account_id=acc_id)
        finally:
            _conn.close()
    except Exception:
        pass
    return {
        "account_id": overview.get("account_id"),
        "forecast": overview.get("forecast"),
        "pacing": overview.get("pacing"),
        "accuracy": overview.get("accuracy"),
        "account_rotation": acc_rot,
        "drift_summary": drift_sum,
    }


def get_diagnostics(
    topic: str = "summary",
    days: int = 30,
    conversation_id: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """Compact telemetry diagnostics report (topics: summary, waste, context, rot, friction, circadian, ope, drift, schedule)."""
    full = queries.get_diagnostics_overview(
        {"days": days, "conversation_id": conversation_id},
        db_path=db_path,
        settings_path=settings_path,
    )
    t = str(topic or "summary").strip().lower()
    topic_map = {
        "waste": "waste_anatomy",
        "context": "context_tax",
        "context_action": "context_action",
        "rot": "context_rot",
        "autopsies": "session_autopsies",
        "friction": "repo_friction",
        "circadian": "delivery_and_circadian",
        "workflows": "repetitive_workflows",
        "tools": "tool_hygiene",
        "ope": "counterfactual_scoreboard",
        "drift": "drift",
        "schedule": "schedule",
    }
    if t in topic_map and topic_map[t] in full:
        val = full[topic_map[t]]
        return val if isinstance(val, dict) else {"topic": t, "items": val}
    return full


def app_get_diagnostics(
    days: int = 30,
    conversation_id: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.get_diagnostics_overview(
        {"days": days, "conversation_id": conversation_id},
        db_path=db_path,
        settings_path=settings_path,
    )


def app_get_account_schedule(
    horizon_hours: int = 12,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.get_account_schedule(
        {"horizon_hours": horizon_hours},
        db_path=db_path,
        settings_path=settings_path,
    )


def app_snooze_chat(
    conversation_id: str,
    snooze: bool = True,
    hours: int = 4,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    return queries.handle_snooze_chat(
        {"conversation_id": conversation_id, "snooze": snooze, "hours": hours},
        settings_path=settings_path,
    )


def app_get_prediction_overview(
    account_id: str = "",
    conversation_id: str = "",
    days: int = 30,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """App-only full prediction overview for the Dashboard Previsoes tab."""
    return queries.get_prediction_overview(
        {
            "account_id": account_id,
            "conversation_id": conversation_id,
            "days": days,
        },
        db_path=db_path,
        settings_path=settings_path,
    )


def app_simulate_prompt(
    prompt_text: str = "",
    project_name: str = "",
    repo_name: str = "",
    context_tokens: int = 0,
    execution_mode: str = "auto",
    current_model_id: str = "",
    use_llm_refiner: bool = False,
    priority_profile: str = "",
    refiner_model: str = "",
    refiner_effort: str = "",
    attachments: list[dict[str, Any]] | None = None,
    manual_override: dict[str, Any] | None = None,
    mode: str = "single",
    prompts: list[str] | None = None,
    items: list[Any] | None = None,
    hypothetical_chats: list[dict[str, Any]] | None = None,
    extra_chats: int | None = None,
    pool: str = "gemini",
    tier: str = "",
    category: str = "",
    model_id: str = "",
    account_id: str = "",
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """App-only simulator supporting single prompt, batch, and +N concurrency what-if."""
    payload: dict[str, object] = {
        "prompt_text": prompt_text,
        "project_name": project_name,
        "repo_name": repo_name,
        "context_tokens": context_tokens,
        "execution_mode": execution_mode,
        "current_model_id": current_model_id,
        "use_llm_refiner": use_llm_refiner,
        "priority_profile": priority_profile,
        "refiner_model": refiner_model,
        "refiner_effort": refiner_effort,
        "mode": mode,
        "pool": pool,
        "tier": tier,
        "category": category,
        "model_id": model_id,
        "account_id": account_id,
    }
    if manual_override is not None:
        payload["manual_override"] = manual_override
    if attachments is not None:
        payload["attachments"] = attachments
    if prompts is not None:
        payload["prompts"] = prompts
    if items is not None:
        payload["items"] = items
    if hypothetical_chats is not None:
        payload["hypothetical_chats"] = hypothetical_chats
    if extra_chats is not None:
        payload["extra_chats"] = extra_chats
    return queries.handle_simulate_prompt(
        payload,
        db_path=db_path,
        settings_path=settings_path,
    )


def app_test_llm_refiner(
    provider: str = "",
    endpoint: str = "",
    base_url: str = "",
    mode: str = "",
    model: str = "",
    api_key: str = "",
    api_key_env_var: str = "",
    timeout_sec: float | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """App-only connection test for the opt-in Layer C LLM refiner."""
    override: dict[str, object] = {}
    if provider:
        override["provider"] = provider
    if endpoint:
        override["endpoint"] = endpoint
    elif base_url:
        override["endpoint"] = base_url
    if mode:
        override["mode"] = mode
    if model:
        override["model"] = model
    if api_key:
        override["apiKey"] = api_key
    if api_key_env_var:
        override["apiKeyEnvVar"] = api_key_env_var
    if timeout_sec is not None:
        override["timeoutSec"] = timeout_sec
    return queries.handle_test_llm_refiner(override, settings_path=settings_path)


def app_refine_history(
    limit: int = 20,
    db_path: Path | None = None,
    settings_path: Path | None = None,
) -> dict[str, Any]:
    """App-only batch semantic refinement of recent historical tasks."""
    return queries.handle_refine_history(
        {"limit": limit},
        db_path=db_path,
        settings_path=settings_path,
    )


def app_list_ai_analyses(
    limit: int = 40,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """App-only list of persisted AI prompt analyses and local calibration stats."""
    return queries.handle_ai_analyses_list({"limit": limit}, db_path=db_path)


def app_rate_ai_analysis(
    id: int = 0,
    rating: int = 0,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """App-only user rating (-1, 0, 1) on an AI prompt analysis."""
    return queries.handle_rate_ai_analysis({"id": id, "rating": rating}, db_path=db_path)


# Declarative tool metadata registry used both by FastMCP registration and unit tests.
TOOL_SPECS: dict[str, dict[str, Any]] = {
    "open_dashboard": {
        "title": "Agy Pulse",
        "meta": GLOBAL_DASHBOARD_META,
        "handler": open_dashboard,
    },
    "get_usage_summary": {
        "title": "Get Usage Summary",
        "meta": {},
        "handler": get_usage_summary,
    },
    "audit_session": {
        "title": "Audit Session",
        "meta": {},
        "handler": audit_session,
    },
    "get_recommendation": {
        "title": "Get Model Recommendation",
        "meta": {},
        "handler": get_recommendation,
    },
    "get_routing_profile": {
        "title": "Get Empirical Routing Profile",
        "meta": {},
        "handler": get_routing_profile,
    },
    "get_planning_context": {
        "title": "Get Unified Planning Context",
        "meta": {},
        "handler": get_planning_context,
    },
    "get_model_matrix": {
        "title": "Get Enriched Model Matrix",
        "meta": {},
        "handler": get_model_matrix,
    },
    "update_model_matrix": {
        "title": "Update User Model Matrix",
        "meta": {},
        "handler": update_model_matrix,
    },
    "sync_catalog": {
        "title": "Sync Model Catalog",
        "meta": {},
        "handler": sync_catalog,
    },
    "app_get_dashboard": {
        "title": "App Get Dashboard",
        "meta": APP_ONLY_META,
        "handler": app_get_dashboard,
    },
    "app_switch_account": {
        "title": "App Switch Account",
        "meta": APP_ONLY_META,
        "handler": app_switch_account,
    },
    "app_upsert_account": {
        "title": "App Upsert Account",
        "meta": APP_ONLY_META,
        "handler": app_upsert_account,
    },
    "app_calibrate_quota": {
        "title": "App Calibrate Quota",
        "meta": APP_ONLY_META,
        "handler": app_calibrate_quota,
    },
    "app_update_settings": {
        "title": "App Update Settings",
        "meta": APP_ONLY_META,
        "handler": app_update_settings,
    },
    "app_toggle_popup": {
        "title": "App Toggle Popup",
        "meta": APP_ONLY_META,
        "handler": app_toggle_popup,
    },
    "app_start_model_refresh": {
        "title": "App Start Model Refresh",
        "meta": APP_ONLY_META,
        "handler": app_start_model_refresh,
    },
    "app_get_recommendation": {
        "title": "App Get Recommendation",
        "meta": APP_ONLY_META,
        "handler": app_get_recommendation,
    },
    "app_preview_price_sync": {
        "title": "App Preview Price Sync",
        "meta": APP_ONLY_META,
        "handler": app_preview_price_sync,
    },
    "app_apply_price_sync": {
        "title": "App Apply Price Sync",
        "meta": APP_ONLY_META,
        "handler": app_apply_price_sync,
    },
    "app_run_rollup": {
        "title": "App Run 90-Day Rollup",
        "meta": APP_ONLY_META,
        "handler": app_run_rollup,
    },
    "app_reload_plugin": {
        "title": "App Reload Plugin",
        "meta": APP_ONLY_META,
        "handler": app_reload_plugin,
    },
    "app_explore_tasks": {
        "title": "App Explore Tasks",
        "meta": APP_ONLY_META,
        "handler": app_explore_tasks,
    },
    "app_long_term_analytics": {
        "title": "App Long-Term Analytics",
        "meta": APP_ONLY_META,
        "handler": app_long_term_analytics,
    },
    "app_resolve_quota_anomaly": {
        "title": "App Resolve Quota Anomaly",
        "meta": APP_ONLY_META,
        "handler": app_resolve_quota_anomaly,
    },
    "app_task_feedback": {
        "title": "App Record Task Feedback",
        "meta": APP_ONLY_META,
        "handler": app_task_feedback,
    },
    "app_get_sync_version": {
        "title": "App Get Sync Version",
        "meta": APP_ONLY_META,
        "handler": app_get_sync_version,
    },
    "app_notification_action": {
        "title": "App Notification Action",
        "meta": APP_ONLY_META,
        "handler": app_notification_action,
    },
    "app_delete_calibration": {
        "title": "App Delete Calibration Snapshot",
        "meta": APP_ONLY_META,
        "handler": app_delete_calibration,
    },
    "simulate_prompt_cost": {
        "title": "Simulate Prompt Cost",
        "meta": {},
        "handler": simulate_prompt_cost,
    },
    "get_quota_forecast": {
        "title": "Get Quota Forecast",
        "meta": {},
        "handler": get_quota_forecast,
    },
    "app_get_prediction_overview": {
        "title": "App Get Prediction Overview",
        "meta": APP_ONLY_META,
        "handler": app_get_prediction_overview,
    },
    "app_simulate_prompt": {
        "title": "App Simulate Prompt",
        "meta": APP_ONLY_META,
        "handler": app_simulate_prompt,
    },
    "app_test_llm_refiner": {
        "title": "App Test LLM Refiner",
        "meta": APP_ONLY_META,
        "handler": app_test_llm_refiner,
    },
    "app_refine_history": {
        "title": "App Refine History",
        "meta": APP_ONLY_META,
        "handler": app_refine_history,
    },
    "app_get_model_matrix": {
        "title": "App Get Model Matrix",
        "meta": APP_ONLY_META,
        "handler": app_get_model_matrix,
    },
    "app_reset_model_matrix": {
        "title": "App Reset Model Matrix",
        "meta": APP_ONLY_META,
        "handler": app_reset_model_matrix,
    },
    "app_get_update_status": {
        "title": "App Get Update Status",
        "meta": APP_ONLY_META,
        "handler": app_get_update_status,
    },
    "app_check_update": {
        "title": "App Check Update",
        "meta": APP_ONLY_META,
        "handler": app_check_update,
    },
    "app_apply_update": {
        "title": "App Apply Update",
        "meta": APP_ONLY_META,
        "handler": app_apply_update,
    },
    "app_test_os_notification": {
        "title": "App Test OS Notification",
        "meta": APP_ONLY_META,
        "handler": app_test_os_notification,
    },
}


def build_fastmcp_server() -> Any:
    """Instantiate and configure the FastMCP stdio server using mcp==2.3.0."""
    # Ensure plugin root does not shadow site-packages `mcp` during import.
    root_str = str(_PLUGIN_ROOT)
    removed = False
    if root_str in sys.path:
        sys.path.remove(root_str)
        removed = True
    try:
        try:
            from mcp.server.mcpserver import MCPServer as _ServerCls  # type: ignore[import-not-found]
        except ImportError:
            from mcp.server.fastmcp import FastMCP as _ServerCls  # type: ignore[import-not-found]
    finally:
        if removed:
            sys.path.append(root_str)

    server = _ServerCls("agy-pulse")

    @server.resource(
        APP_URI,
        name="Agy Pulse Global Dashboard",
        mime_type=APP_MIME_TYPE,
        meta=APP_RESOURCE_META,
    )
    def _dashboard_resource() -> str:
        return read_dashboard_html()

    @server.tool(
        name="open_dashboard",
        title="Agy Pulse",
        meta=GLOBAL_DASHBOARD_META,
    )
    def _tool_open_dashboard() -> dict[str, Any]:
        return open_dashboard()

    @server.tool(name="get_usage_summary", title="Get Usage Summary")
    def _tool_get_usage_summary() -> dict[str, Any]:
        return get_usage_summary()

    @server.tool(name="audit_session", title="Audit Session")
    def _tool_audit_session(conversation_id: str = "") -> dict[str, Any]:
        return audit_session(conversation_id=conversation_id)

    @server.tool(name="get_recommendation", title="Get Model Recommendation")
    def _tool_get_recommendation(
        task_archetype: str = "code_edit",
        tier: str = "",
        context_tokens: int = 0,
        lambda_profile: str = "",
        category: str = "",
        current_model_id: str = "",
        force_prior: bool = False,
    ) -> dict[str, Any]:
        return get_recommendation(
            task_archetype=task_archetype,
            tier=tier,
            context_tokens=context_tokens,
            lambda_profile=lambda_profile,
            category=category,
            current_model_id=current_model_id,
            force_prior=force_prior,
        )

    @server.tool(name="get_routing_profile", title="Get Empirical Routing Profile")
    def _tool_get_routing_profile(
        project_name: str = "",
        lambda_profile: str = "",
    ) -> dict[str, Any]:
        return get_routing_profile(
            project_name=project_name,
            lambda_profile=lambda_profile,
        )

    @server.tool(name="get_planning_context", title="Get Unified Planning Context")
    def _tool_get_planning_context(
        project_name: str = "",
        categories: str = "",
        steps: str = "",
        current_model_id: str = "",
        context_tokens: int = 0,
        days: int = 30,
    ) -> dict[str, Any]:
        return get_planning_context(
            project_name=project_name,
            categories=categories,
            steps=steps,
            current_model_id=current_model_id,
            context_tokens=context_tokens,
            days=days,
        )

    @server.tool(name="get_model_matrix", title="Get Enriched Model Matrix")
    def _tool_get_model_matrix(
        include_legacy: bool = False,
        days: int = 60,
    ) -> dict[str, Any]:
        return get_model_matrix(include_legacy=include_legacy, days=days)

    @server.tool(name="update_model_matrix", title="Update User Model Matrix")
    def _tool_update_model_matrix(
        matrix_json: str = "",
        markdown_summary: str = "",
        reset_to_default: bool = False,
    ) -> dict[str, Any]:
        return update_model_matrix(
            matrix_json=matrix_json,
            markdown_summary=markdown_summary,
            reset_to_default=reset_to_default,
        )

    @server.tool(name="sync_catalog", title="Sync Model Catalog")
    def _tool_sync_catalog() -> dict[str, Any]:
        return sync_catalog()

    @server.tool(name="app_get_dashboard", meta=APP_ONLY_META)
    def _tool_app_get_dashboard(conversation_id: str = "") -> dict[str, Any]:
        return app_get_dashboard(conversation_id=conversation_id)

    @server.tool(name="app_switch_account", meta=APP_ONLY_META)
    def _tool_app_switch_account(
        target_account_id: str,
        exhausted_window: str = "",
        pool: str = "gemini",
        note: str = "",
    ) -> dict[str, Any]:
        return app_switch_account(
            target_account_id=target_account_id,
            exhausted_window=exhausted_window,
            pool=pool,
            note=note,
        )

    @server.tool(name="app_upsert_account", meta=APP_ONLY_META)
    def _tool_app_upsert_account(
        account_id: str,
        label: str,
        color_token: str = "",
        plan_tier: str = "",
    ) -> dict[str, Any]:
        return app_upsert_account(
            account_id=account_id,
            label=label,
            color_token=color_token,
            plan_tier=plan_tier,
        )

    @server.tool(name="app_calibrate_quota", meta=APP_ONLY_META)
    def _tool_app_calibrate_quota(
        account_id: str = "",
        pool: str = "gemini",
        window_type: str = "5h",
        remaining_fraction: float = 1.0,
        reset_time: str = "",
        reset_only: bool = False,
    ) -> dict[str, Any]:
        return app_calibrate_quota(
            account_id=account_id,
            pool=pool,
            window_type=window_type,
            remaining_fraction=remaining_fraction,
            reset_time=reset_time,
            reset_only=reset_only,
        )

    @server.tool(name="app_update_settings", meta=APP_ONLY_META)
    def _tool_app_update_settings(patch: dict[str, Any]) -> dict[str, Any]:
        return app_update_settings(patch=patch)

    @server.tool(name="app_toggle_popup", meta=APP_ONLY_META)
    def _tool_app_toggle_popup() -> dict[str, Any]:
        return app_toggle_popup()

    @server.tool(name="app_start_model_refresh", meta=APP_ONLY_META)
    def _tool_app_start_model_refresh(project_id: str = "") -> dict[str, Any]:
        return app_start_model_refresh(project_id=project_id)

    @server.tool(name="app_get_recommendation", meta=APP_ONLY_META)
    def _tool_app_get_recommendation(
        task_archetype: str = "code_edit",
        context_tokens: int = 0,
        lambda_profile: str = "",
        session_mode: str = "planned",
        is_mixed_scope: bool = False,
        scope_level: str = "",
        scope_key: str = "",
    ) -> dict[str, Any]:
        return app_get_recommendation(
            task_archetype=task_archetype,
            context_tokens=context_tokens,
            lambda_profile=lambda_profile,
            session_mode=session_mode,
            is_mixed_scope=is_mixed_scope,
            scope_level=scope_level,
            scope_key=scope_key,
        )

    @server.tool(name="app_explore_tasks", meta=APP_ONLY_META)
    def _tool_app_explore_tasks(
        period: str = "30d",
        account_id: str = "",
        project_name: str = "",
        model_id: str = "",
        tier: str = "",
        pool: str = "",
        task_archetype: str = "",
        task_query: str = "",
        errors_only: bool = False,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        return app_explore_tasks(
            period=period,
            account_id=account_id,
            project_name=project_name,
            model_id=model_id,
            tier=tier,
            pool=pool,
            task_archetype=task_archetype,
            task_query=task_query,
            errors_only=errors_only,
            limit=limit,
            offset=offset,
        )

    @server.tool(name="app_long_term_analytics", meta=APP_ONLY_META)
    def _tool_app_long_term_analytics(horizon: str = "12m") -> dict[str, Any]:
        return app_long_term_analytics(horizon=horizon)

    @server.tool(name="app_get_sync_version", meta=APP_ONLY_META)
    def _tool_app_get_sync_version() -> dict[str, Any]:
        return app_get_sync_version()

    @server.tool(name="app_notification_action", meta=APP_ONLY_META)
    def _tool_app_notification_action(
        action: str,
        id: str = "",
        ids: list[str] | None = None,
    ) -> dict[str, Any]:
        return app_notification_action(action=action, id=id, ids=ids)

    @server.tool(name="app_delete_calibration", meta=APP_ONLY_META)
    def _tool_app_delete_calibration(snapshot_id: int) -> dict[str, Any]:
        return app_delete_calibration(snapshot_id=snapshot_id)

    @server.tool(name="app_resolve_quota_anomaly", meta=APP_ONLY_META)
    def _tool_app_resolve_quota_anomaly(
        resolution: str,
        account_id: str = "",
        pool: str = "gemini",
        window_type: str = "5h",
        target_account_id: str = "",
        since_ts: str = "",
    ) -> dict[str, Any]:
        return app_resolve_quota_anomaly(
            resolution=resolution,
            account_id=account_id,
            pool=pool,
            window_type=window_type,
            target_account_id=target_account_id,
            since_ts=since_ts,
        )

    @server.tool(name="app_task_feedback", meta=APP_ONLY_META)
    def _tool_app_task_feedback(
        task_id: int = 0,
        rating: int = 0,
        scope_level: str = "task",
        conversation_id: str = "",
        root_task_seq: int = 0,
        checklist_step_id: int = 0,
    ) -> dict[str, Any]:
        return app_task_feedback(
            task_id=task_id,
            rating=rating,
            scope_level=scope_level,
            conversation_id=conversation_id,
            root_task_seq=root_task_seq,
            checklist_step_id=checklist_step_id,
        )

    @server.tool(name="app_preview_price_sync", meta=APP_ONLY_META)
    def _tool_app_preview_price_sync(source_url: str = "") -> dict[str, Any]:
        return app_preview_price_sync(source_url=source_url)

    @server.tool(name="app_apply_price_sync", meta=APP_ONLY_META)
    def _tool_app_apply_price_sync(updates: list[dict[str, Any]]) -> dict[str, Any]:
        return app_apply_price_sync(updates=updates)

    @server.tool(name="app_run_rollup", meta=APP_ONLY_META)
    def _tool_app_run_rollup(cutoff_iso: str = "", days: int = 90) -> dict[str, Any]:
        return app_run_rollup(cutoff_iso=cutoff_iso, days=days)

    @server.tool(name="app_reload_plugin", meta=APP_ONLY_META)
    def _tool_app_reload_plugin() -> dict[str, Any]:
        return app_reload_plugin()

    @server.tool(name="simulate_prompt_cost", title="Simulate Prompt Cost")
    def _tool_simulate_prompt_cost(
        prompt_text: str,
        project_name: str = "",
        context_tokens: int = 0,
        execution_mode: str = "auto",
        use_llm_refiner: bool = False,
    ) -> dict[str, Any]:
        return simulate_prompt_cost(
            prompt_text=prompt_text,
            project_name=project_name,
            context_tokens=context_tokens,
            execution_mode=execution_mode,
            use_llm_refiner=use_llm_refiner,
        )

    @server.tool(name="get_quota_forecast", title="Get Quota Forecast")
    def _tool_get_quota_forecast(account_id: str = "") -> dict[str, Any]:
        return get_quota_forecast(account_id=account_id)

    @server.tool(name="app_get_prediction_overview", meta=APP_ONLY_META)
    def _tool_app_get_prediction_overview(
        account_id: str = "",
        conversation_id: str = "",
        days: int = 30,
    ) -> dict[str, Any]:
        return app_get_prediction_overview(
            account_id=account_id,
            conversation_id=conversation_id,
            days=days,
        )

    @server.tool(name="app_simulate_prompt", meta=APP_ONLY_META)
    def _tool_app_simulate_prompt(
        prompt_text: str = "",
        project_name: str = "",
        repo_name: str = "",
        context_tokens: int = 0,
        execution_mode: str = "auto",
        current_model_id: str = "",
        use_llm_refiner: bool = False,
        priority_profile: str = "",
        refiner_model: str = "",
        refiner_effort: str = "",
        attachments: list[dict[str, Any]] | None = None,
        manual_override: dict[str, Any] | None = None,
        mode: str = "single",
        prompts: list[str] | None = None,
        items: list[Any] | None = None,
        hypothetical_chats: list[dict[str, Any]] | None = None,
        extra_chats: int | None = None,
        pool: str = "gemini",
        tier: str = "",
        category: str = "",
        model_id: str = "",
        account_id: str = "",
    ) -> dict[str, Any]:
        return app_simulate_prompt(
            prompt_text=prompt_text,
            project_name=project_name,
            repo_name=repo_name,
            context_tokens=context_tokens,
            execution_mode=execution_mode,
            current_model_id=current_model_id,
            use_llm_refiner=use_llm_refiner,
            priority_profile=priority_profile,
            refiner_model=refiner_model,
            refiner_effort=refiner_effort,
            attachments=attachments,
            manual_override=manual_override,
            mode=mode,
            prompts=prompts,
            items=items,
            hypothetical_chats=hypothetical_chats,
            extra_chats=extra_chats,
            pool=pool,
            tier=tier,
            category=category,
            model_id=model_id,
            account_id=account_id,
        )

    @server.tool(name="app_test_llm_refiner", meta=APP_ONLY_META)
    def _tool_app_test_llm_refiner(
        provider: str = "",
        endpoint: str = "",
        base_url: str = "",
        mode: str = "",
        model: str = "",
        api_key: str = "",
        api_key_env_var: str = "",
        timeout_sec: float | None = None,
    ) -> dict[str, Any]:
        return app_test_llm_refiner(
            provider=provider,
            endpoint=endpoint,
            base_url=base_url,
            mode=mode,
            model=model,
            api_key=api_key,
            api_key_env_var=api_key_env_var,
            timeout_sec=timeout_sec,
        )

    @server.tool(name="app_refine_history", meta=APP_ONLY_META)
    def _tool_app_refine_history(limit: int = 20) -> dict[str, Any]:
        return app_refine_history(limit=limit)

    @server.tool(name="app_list_ai_analyses", meta=APP_ONLY_META)
    def _tool_app_list_ai_analyses(limit: int = 40) -> dict[str, Any]:
        return app_list_ai_analyses(limit=limit)

    @server.tool(name="app_rate_ai_analysis", meta=APP_ONLY_META)
    def _tool_app_rate_ai_analysis(id: int, rating: int) -> dict[str, Any]:
        return app_rate_ai_analysis(id=id, rating=rating)

    @server.tool(name="get_diagnostics")
    def _tool_get_diagnostics(topic: str = "summary", days: int = 30, conversation_id: str = "") -> dict[str, Any]:
        return get_diagnostics(topic=topic, days=days, conversation_id=conversation_id)

    @server.tool(name="app_get_diagnostics", meta=APP_ONLY_META)
    def _tool_app_get_diagnostics(days: int = 30, conversation_id: str = "") -> dict[str, Any]:
        return app_get_diagnostics(days=days, conversation_id=conversation_id)

    @server.tool(name="app_get_account_schedule", meta=APP_ONLY_META)
    def _tool_app_get_account_schedule(horizon_hours: int = 12) -> dict[str, Any]:
        return app_get_account_schedule(horizon_hours=horizon_hours)

    @server.tool(name="app_snooze_chat", meta=APP_ONLY_META)
    def _tool_app_snooze_chat(conversation_id: str, snooze: bool = True, hours: int = 4) -> dict[str, Any]:
        return app_snooze_chat(conversation_id=conversation_id, snooze=snooze, hours=hours)

    @server.tool(name="app_get_model_matrix", meta=APP_ONLY_META)
    def _tool_app_get_model_matrix(
        include_legacy: bool = False,
        days: int = 60,
        force_aa: bool = False,
    ) -> dict[str, Any]:
        return app_get_model_matrix(include_legacy=include_legacy, days=days, force_aa=force_aa)

    @server.tool(name="app_reset_model_matrix", meta=APP_ONLY_META)
    def _tool_app_reset_model_matrix() -> dict[str, Any]:
        return app_reset_model_matrix()

    @server.tool(name="app_get_update_status", meta=APP_ONLY_META)
    def _tool_app_get_update_status() -> dict[str, Any]:
        return app_get_update_status()

    @server.tool(name="app_check_update", meta=APP_ONLY_META)
    def _tool_app_check_update(force: bool = True) -> dict[str, Any]:
        return app_check_update(force=force)

    @server.tool(name="app_apply_update", meta=APP_ONLY_META)
    def _tool_app_apply_update(zip_url: str = "") -> dict[str, Any]:
        return app_apply_update(zip_url=zip_url)

    @server.tool(name="app_test_os_notification", meta=APP_ONLY_META)
    def _tool_app_test_os_notification(
        title: str = "Agy Pulse",
        body: str = "Notificação nativa de teste do sistema operacional.",
        sound_preset: str = "double",
        sound_volume: float = 0.55,
        play_sound: bool = True,
    ) -> dict[str, Any]:
        return app_test_os_notification(
            title=title,
            body=body,
            sound_preset=sound_preset,
            sound_volume=sound_volume,
            play_sound=play_sound,
        )

    return server


def _maybe_reexec_in_venv() -> int | None:
    """When launched via system Python (because Antigravity expands ${PLUGIN_ROOT} in args, not command),
    transparently delegate stdio to the plugin-local .venv interpreter."""
    if os.environ.get("AGY_PULSE_IN_VENV") == "1":
        return None
    venv_py = (
        _PLUGIN_ROOT / ".venv" / "Scripts" / "python.exe"
        if sys.platform == "win32"
        else _PLUGIN_ROOT / ".venv" / "bin" / "python"
    )
    if not venv_py.is_file():
        return None
    try:
        if Path(sys.executable).resolve() == venv_py.resolve():
            return None
    except OSError:
        pass
    import subprocess

    env = {**os.environ, "AGY_PULSE_IN_VENV": "1"}
    proc = subprocess.run([str(venv_py), str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
    return int(proc.returncode)


if __name__ == "__main__":
    delegated_rc = _maybe_reexec_in_venv()
    if delegated_rc is not None:
        raise SystemExit(delegated_rc)
    build_fastmcp_server().run()
