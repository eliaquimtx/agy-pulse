"""Unified DecisionEngine with exact Viterbi Checklist DP and breakpoint guards."""

from __future__ import annotations

import re
import sqlite3
from datetime import datetime, timezone

from core import bandit, pricing, quota, taxonomy

_TIER_RANK: dict[str, int] = {"T1": 4, "T2": 3, "T3": 2, "T4": 1}

_CONTINUATION_RE = re.compile(
    r"^(sim|ok|okay|aprovo|aprovado|pode|prossiga|continue|continuar|vai|fechado|"
    r"beleza|segue|go|yes|proceed|approved|lgtm|perfeito|isso|exato|manda|bora|"
    r"confirmo|faz isso|executa|execute|pode seguir|manda ver|concordo|de acordo)"
    r"[\s,!.\-]*$",
    re.IGNORECASE,
)

_NEW_TASK_VERBS_RE = re.compile(
    r"\b(implemente|implement|crie|create|refatore|refactor|corrija|fix|debug|"
    r"investigue|investigate|build|construa|adicione|add|migre|migrate|audite|audit)\b",
    re.IGNORECASE,
)

_STEP_REQUIRED_TIER: dict[str, str] = {
    "plan_design": "T1",
    "code_review": "T1",
    "security_audit": "T1",
    "deploy_infra": "T1",
    "db_schema": "T2",
    "backend_logic": "T2",
    "ui_frontend": "T2",
    "debug_fix": "T2",
    "refactor": "T2",
    "code_edit": "T2",
    "docs_writing": "T3",
    "test_verify": "T3",
    "git_release": "T3",
    "research_explore": "T3",
    "quick_qa": "T4",
}

_FALLBACK_QUOTA_PCT_PER_USD = 4.0


def is_short_continuation(prompt_text: str, task_seq: int) -> bool:
    """Return True if prompt_text is a brief approval/continuation on an ongoing chat."""
    if int(task_seq or 0) <= 1:
        return False
    text = str(prompt_text or "").strip()
    if not text:
        return True
    if _NEW_TASK_VERBS_RE.search(text):
        return False
    if _CONTINUATION_RE.match(text):
        return True
    words = text.split()
    if len(words) <= 4 and len(text) <= 32:
        return True
    return False


def _is_conversation_snoozed(conversation_id: str, settings_cfg: dict[str, object] | None) -> bool:
    if not conversation_id or not isinstance(settings_cfg, dict):
        return False
    snoozed = settings_cfg.get("snoozedConversations")
    if not isinstance(snoozed, dict):
        return False
    raw = snoozed.get(conversation_id)
    if not raw:
        return False
    text = str(raw).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        until_dt = datetime.fromisoformat(text)
        if until_dt.tzinfo is None:
            until_dt = until_dt.replace(tzinfo=timezone.utc)
        return until_dt > datetime.now(timezone.utc)
    except ValueError:
        return False


def _usd_to_quota_pct(
    conn: sqlite3.Connection,
    account_id: str,
    pool: str,
    usd: float,
    model_id: str,
) -> float:
    if usd <= 0.0:
        return 0.0
    try:
        q = quota.estimate_task_quota_deltas(conn, account_id, pool, usd, model_id=model_id)
        pct = float(q.get("pct_5h") or 0.0)
        if pct > 0.0:
            return pct
    except Exception:
        pass
    return usd * _FALLBACK_QUOTA_PCT_PER_USD


def _candidate_models_for_dp(
    matrix: dict[str, object],
    current_model_id: str,
    pool_preference: str,
    extra_models: list[str] | None = None,
) -> list[str]:
    tiers = matrix.get("tiers") if isinstance(matrix, dict) else {}
    models: list[str] = []
    if isinstance(tiers, dict):
        for t in ("T1", "T2", "T3", "T4"):
            entry = tiers.get(t)
            if isinstance(entry, dict):
                primary = str(entry.get("primary") or "").strip()
                if primary:
                    spec = pricing.resolve_model(primary, matrix)
                    if spec.priced and (pool_preference != "gemini_first" or spec.pool != "claude_gpt"):
                        if primary not in models:
                            models.append(primary)
                if t == "T2":
                    esc_list = entry.get("escalation")
                    if isinstance(esc_list, list):
                        for esc in esc_list:
                            em_id = str(esc or "").strip()
                            if em_id and em_id not in models:
                                spec = pricing.resolve_model(em_id, matrix)
                                if (
                                    spec.priced
                                    and spec.status == "active"
                                    and not spec.pareto_dominated
                                    and (pool_preference != "gemini_first" or spec.pool != "claude_gpt")
                                ):
                                    models.append(em_id)
    for extra in (extra_models or []):
        em = str(extra or "").strip()
        if em and em not in models:
            spec = pricing.resolve_model(em, matrix)
            if spec.priced and (pool_preference != "gemini_first" or spec.pool != "claude_gpt"):
                models.append(em)
    cur = str(current_model_id or "").strip()
    if cur and cur not in models:
        models.insert(0, cur)
    return models or [cur or "gemini-4-neon-low"]


def optimize_checklist_models(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    steps: list[dict[str, object]],
    current_model_id: str,
    context_tokens: int,
    *,
    avg_delta_ctx: int = 12_000,
    pool_preference: str = "gemini_first",
    lambda_profile: str = "balanced",
    warm_models: set[str] | None = None,
    hierts_winners: dict[str, str] | None = None,
) -> dict[str, object]:
    """Exact Bellman/Viterbi DP O(K * |M|^2) over remaining checklist steps.

    Accounts for per-step execution quota cost, KV-cache miss switch cost,
    dual-cache discount (0.15x), tier-reliability mismatch penalty, and hysteresis margin.
    """
    cold_start = not str(current_model_id or "").strip()
    cur_mid = str(current_model_id or "").strip() or "gemini-4-neon-low"
    winners_map = {
        str(k).strip().lower(): str(v).strip()
        for k, v in (hierts_winners or {}).items()
        if str(k).strip() and str(v).strip()
    }
    if not steps:
        return {
            "optimal_sequence": [],
            "stay_cost_pct": 0.0,
            "optimal_cost_pct": 0.0,
            "net_savings_pct": 0.0,
            "should_switch_now": False,
            "recommended_model_id": "" if cold_start else cur_mid,
            "reason": "no_remaining_steps",
        }

    active_acc_row = conn.execute("SELECT id FROM accounts WHERE is_active = 1 LIMIT 1").fetchone()
    account_id = str(active_acc_row["id"]) if active_acc_row else "acc-1"

    candidates = _candidate_models_for_dp(
        matrix,
        "" if cold_start else cur_mid,
        pool_preference,
        extra_models=list(winners_map.values()),
    )
    specs = {m: pricing.resolve_model(m, matrix) for m in candidates}
    warm_set = set(warm_models or set())
    if not cold_start:
        warm_set.add(cur_mid)

    k_len = len(steps)
    step_cats = [str(s.get("step_category") or "backend_logic").strip().lower() for s in steps]

    def _step_cost(mid: str, step_cat: str, ctx: int) -> float:
        spec = specs[mid]
        # Typical checklist step takes ~3 turns (cached read + delta input + output)
        turns_per_step = 3.0
        cached_usd = (max(0, ctx) / 1_000_000.0) * float(spec.cached_per_1m) * turns_per_step
        delta_usd = (max(1000, avg_delta_ctx) / 1_000_000.0) * float(spec.input_per_1m) * turns_per_step
        out_usd = (3_000 / 1_000_000.0) * float(spec.output_per_1m) * turns_per_step
        base_pct = _usd_to_quota_pct(conn, account_id, spec.pool, cached_usd + delta_usd + out_usd, mid)

        is_hierts_winner = winners_map.get(step_cat) == mid
        req_tier = _STEP_REQUIRED_TIER.get(step_cat, "T2")
        m_rank = _TIER_RANK.get(spec.tier, 3)
        req_rank = _TIER_RANK.get(req_tier, 3)
        mismatch_penalty = 0.0
        if not is_hierts_winner and m_rank < req_rank:
            # Penalize underpowered model heavily so DP avoids unsafe downgrades
            mismatch_penalty = 3.5 * (req_rank - m_rank)
        # Horizon Cliff Gate: Hydrogen excels on bounded execution but degrades on
        # long open-ended horizons (>=8 steps), high context (>=100k), or dense debug/plan.
        horizon_penalty = 0.0
        if spec.model_family == "gemini-4-hydrogen":
            if (
                step_cat in ("plan_design", "security_audit")
                or k_len >= 8
                or ctx >= 100_000
                or (not is_hierts_winner and step_cat == "debug_fix")
            ):
                horizon_penalty = 1.25
        tie_breaker = -0.85 if is_hierts_winner else 0.0
        return base_pct + mismatch_penalty + horizon_penalty + tie_breaker

    def _switch_cost(prev_mid: str, next_mid: str, ctx: int) -> float:
        if prev_mid == next_mid:
            return 0.0
        spec = specs[next_mid]
        miss_usd = (max(0, ctx) / 1_000_000.0) * max(0.0, float(spec.input_per_1m) - float(spec.cached_per_1m))
        pct = _usd_to_quota_pct(conn, account_id, spec.pool, miss_usd, next_mid)
        if next_mid in warm_set:
            pct *= 0.15
        return pct

    # Cost of staying on current_model_id for all K steps (0.0 on cold start)
    stay_cost = (
        0.0
        if cold_start
        else sum(
            _step_cost(cur_mid, step_cats[k], context_tokens + k * avg_delta_ctx)
            for k in range(k_len)
        )
    )

    # DP tables: dp[k][m] = min cost to complete steps 0..k ending on model m
    dp: list[dict[str, float]] = []
    back: list[dict[str, str]] = []

    ctx0 = max(0, int(context_tokens))
    dp0: dict[str, float] = {}
    back0: dict[str, str] = {}
    for m in candidates:
        sw0 = 0.0 if cold_start else _switch_cost(cur_mid, m, ctx0)
        dp0[m] = sw0 + _step_cost(m, step_cats[0], ctx0)
        back0[m] = "" if cold_start else cur_mid
    dp.append(dp0)
    back.append(back0)

    for k in range(1, k_len):
        ctx_k = ctx0 + k * avg_delta_ctx
        dp_k: dict[str, float] = {}
        back_k: dict[str, str] = {}
        for m in candidates:
            s_cost = _step_cost(m, step_cats[k], ctx_k)
            best_prev = candidates[0]
            best_val = float("inf")
            for prev_m in candidates:
                val = dp[k - 1][prev_m] + _switch_cost(prev_m, m, ctx_k) + s_cost
                if val < best_val:
                    best_val = val
                    best_prev = prev_m
            dp_k[m] = best_val
            back_k[m] = best_prev
        dp.append(dp_k)
        back.append(back_k)

    # Backtrack optimal sequence
    last_best = min(candidates, key=lambda m: dp[k_len - 1][m])
    opt_cost = dp[k_len - 1][last_best]
    seq = [""] * k_len
    cur_m = last_best
    for k in range(k_len - 1, -1, -1):
        seq[k] = cur_m
        cur_m = back[k][cur_m]

    first_rec = seq[0]
    if cold_start:
        return {
            "optimal_sequence": seq,
            "stay_cost_pct": 0.0,
            "optimal_cost_pct": round(max(0.0, opt_cost), 4),
            "net_savings_pct": 0.0,
            "should_switch_now": False,
            "recommended_model_id": first_rec,
            "reason": "viterbi_cold_start_optimal",
        }

    first_switch_cost = _switch_cost(cur_mid, first_rec, ctx0)
    net_savings = max(0.0, stay_cost - opt_cost)
    hysteresis_margin = max(0.4, 0.15 * first_switch_cost)
    should_switch = bool(first_rec != cur_mid and net_savings > hysteresis_margin)

    if should_switch:
        reason = f"viterbi_switch_saves_{net_savings:.2f}pct_5h"
    elif first_rec != cur_mid:
        reason = f"hysteresis_hold_savings_{net_savings:.2f}_below_{hysteresis_margin:.2f}"
    else:
        reason = "viterbi_stay_optimal"

    return {
        "optimal_sequence": seq,
        "stay_cost_pct": round(stay_cost, 4),
        "optimal_cost_pct": round(opt_cost, 4),
        "net_savings_pct": round(net_savings, 4),
        "should_switch_now": should_switch,
        "recommended_model_id": first_rec if should_switch else cur_mid,
        "reason": reason,
    }


def recommend_decision(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    *,
    prompt_text: str = "",
    conversation_id: str = "",
    current_model_id: str = "",
    context_tokens: int = 0,
    scope_level: str = "auto",
    scope_key: str = "",
    scale: str = "M",
    settings_cfg: dict[str, object] | None = None,
    surface: str = "sidepanel",
) -> dict[str, object]:
    """Unified recommendation & advisory engine (single source of truth)."""
    cfg = settings_cfg if isinstance(settings_cfg, dict) else {}
    pool_pref = str(cfg.get("poolPreference") or "gemini_first").strip().lower()
    lambda_profile = str(cfg.get("lambdaProfile") or "balanced").strip().lower()
    snoozed = _is_conversation_snoozed(conversation_id, cfg)

    cur_mid = str(current_model_id or "").strip()
    cur_spec = pricing.resolve_model(cur_mid, matrix) if cur_mid else None
    cur_tier = cur_spec.tier if (cur_spec and cur_spec.tier in _TIER_RANK) else "T2"
    ctx_window = int(getattr(cur_spec, "context_window", 1_000_000) or 1_000_000)

    # Query conversation state (task_seq, root category, recent errors, remaining checklist steps)
    next_task_seq = 1
    root_cat = ""
    recent_errors = 0
    remaining_steps: list[dict[str, object]] = []
    if conversation_id:
        t_rows = conn.execute(
            """
            SELECT task_seq, task_category, tool_error_count
            FROM tasks
            WHERE conversation_id = ?
            ORDER BY task_seq ASC
            """,
            (conversation_id,),
        ).fetchall()
        if t_rows:
            next_task_seq = int(t_rows[-1]["task_seq"] or 0) + 1
            root_cat = str(t_rows[0]["task_category"] or "").strip().lower()
            recent_errors = sum(int(r["tool_error_count"] or 0) for r in t_rows[-2:])

        s_rows = conn.execute(
            """
            SELECT step_order, title, status, step_category
            FROM checklist_steps
            WHERE conversation_id = ? AND status IN ('in_progress', 'pending')
            ORDER BY step_order ASC
            """,
            (conversation_id,),
        ).fetchall()
        remaining_steps = [dict(r) for r in s_rows]

    # 1. Short continuation guard -> inherit root intent, never nag
    is_cont = is_short_continuation(prompt_text, next_task_seq)
    if is_cont:
        eff_key = scope_key or root_cat or "backend_logic"
        return {
            "severity": "aligned",
            "should_notify": False,
            "recommended_model_id": cur_mid or "gemini-4-neon-low",
            "recommended_tier": cur_tier,
            "current_model_id": cur_mid,
            "current_tier": cur_tier,
            "scope_level": "task_category" if scope_level == "auto" else scope_level,
            "scope_key": eff_key,
            "is_continuation": True,
            "snoozed": snoozed,
            "viterbi_plan": None,
            "bandit_rec": None,
            "pool_policy_applied": pool_pref,
            "reason": "short_continuation_inherited_root_intent",
        }

    # 2. Classify scope if not explicitly provided
    eff_level = scope_level
    eff_key = str(scope_key or "").strip().lower()
    if not eff_key:
        if remaining_steps:
            eff_key = str(remaining_steps[0].get("step_category") or "backend_logic").strip().lower()
            if eff_level == "auto":
                eff_level = "step_category"
        elif prompt_text:
            eff_key = taxonomy.classify_task_category(prompt_text)
            if eff_level == "auto":
                eff_level = "task_category"
        else:
            eff_key = root_cat or "backend_logic"
            if eff_level == "auto":
                eff_level = "task_category"
    elif eff_level == "auto":
        eff_level = "step_category"

    # 3. Context / compact handoff check (suppress on last checklist step unless >=85% window)
    rem_count = len(remaining_steps)
    compact_threshold = 140_000
    if context_tokens >= compact_threshold:
        if not (rem_count == 1 and context_tokens < int(0.85 * ctx_window)):
            return {
                "severity": "compact_handoff",
                "should_notify": not snoozed,
                "recommended_model_id": cur_mid or "gemini-4-neon-low",
                "recommended_tier": cur_tier,
                "current_model_id": cur_mid,
                "current_tier": cur_tier,
                "scope_level": eff_level,
                "scope_key": eff_key,
                "is_continuation": False,
                "snoozed": snoozed,
                "viterbi_plan": None,
                "bandit_rec": None,
                "pool_policy_applied": pool_pref,
                "reason": "context_above_compact_threshold",
            }

    # 4. Bandit hierarchical recommendation
    bandit_rec = bandit.recommend_hierarchical(
        conn,
        matrix,
        scope_level=eff_level,
        scope_key=eff_key,
        context_tokens=context_tokens,
        lambda_profile=lambda_profile,
        pool_preference=pool_pref,
    )
    rec_mid = str(bandit_rec.get("recommended_model_id") or cur_mid or "gemini-4-neon-low")
    rec_tier = str(bandit_rec.get("recommended_tier") or "T2")

    # 5. Viterbi DP check when checklist steps are active
    viterbi_plan: dict[str, object] | None = None
    if remaining_steps and cur_mid:
        viterbi_plan = optimize_checklist_models(
            conn,
            matrix,
            remaining_steps,
            cur_mid,
            context_tokens,
            pool_preference=pool_pref,
            lambda_profile=lambda_profile,
        )

    cur_rank = _TIER_RANK.get(cur_tier, 3)
    rec_rank = _TIER_RANK.get(rec_tier, 3)

    severity = "aligned"
    should_notify = False
    reason = "aligned"

    if cur_rank < rec_rank:
        # Warm-cache zero-errors guard against spurious underpowered alerts
        if context_tokens >= 25_000 and recent_errors == 0 and len(prompt_text.strip()) < 300:
            severity = "aligned"
            should_notify = False
            reason = "warm_cache_zero_errors_guard"
        else:
            severity = "underpowered"
            should_notify = not snoozed
            reason = "model_below_recommended_tier"
    elif cur_rank > rec_rank:
        if viterbi_plan is not None and not bool(viterbi_plan.get("should_switch_now")):
            severity = "aligned"
            should_notify = False
            reason = str(viterbi_plan.get("reason") or "viterbi_hold")
        else:
            severity = "overkill"
            should_notify = not snoozed
            reason = "model_above_recommended_tier"

    return {
        "severity": severity,
        "should_notify": should_notify,
        "recommended_model_id": rec_mid,
        "recommended_tier": rec_tier,
        "current_model_id": cur_mid,
        "current_tier": cur_tier,
        "scope_level": eff_level,
        "scope_key": eff_key,
        "is_continuation": False,
        "snoozed": snoozed,
        "viterbi_plan": viterbi_plan,
        "bandit_rec": bandit_rec,
        "pool_policy_applied": pool_pref,
        "reason": reason,
    }
