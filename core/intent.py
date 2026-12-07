from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from core import bandit, decision_engine, paths, pricing, quota, taxonomy

# Structural regexes used strictly in-memory; raw prompt text is NEVER persisted.
_PLAN_RE = re.compile(
    r"(\bexecute\s+block\b|\bwriting[- ]plans\b|/plan\b|\bdesign\s+doc\b|\bplano\s+de\s+implementa|\bmacro[- ]fase\b|\btask\s+\d+\b|\barquitetura\b|\bspec\b)",
    re.IGNORECASE,
)
_REVIEW_RE = re.compile(
    r"(\bfinal\s+review\b|\bcode\s+review\b|\baudit|\brevis[aã]o\b|\bsecurity\b|\bseguran[cç]a\b|\brls\b)",
    re.IGNORECASE,
)
_DEBUG_RE = re.compile(
    r"(\btraceback\b|\bexception\b|\bstack\s*trace\b|\bdebug\b|\berror\b|\berro\b|\bfalha\b|\bcrash|\b403\b|\b500\b|\b404\b|\bfix\b|\bcorrig)",
    re.IGNORECASE,
)
_REFACTOR_RE = re.compile(
    r"(\brefactor|\brefator|\breestrutur|\bredesign|\bredesenh|\bmigrat)",
    re.IGNORECASE,
)
_UI_FEATURE_RE = re.compile(
    r"(\bui\b|\bcss\b|\bhtml\b|\bcomponent|\bmodal\b|\baba\b|\bbutton\b|\bbot[aã]o\b|\bfeature\b|\bnova\s+funcionalidade\b|\bimplement)",
    re.IGNORECASE,
)
_RESEARCH_RE = re.compile(
    r"(\bpesquis|\binvestig|\bverifiq|\bexpliq|\bcomo\s+funciona\b|\bsearch\b|\bresearch\b|\blist\b|\bcompare\b)",
    re.IGNORECASE,
)
_OPS_RE = re.compile(
    r"(\bgit\s+(status|commit|push|merge|rebase)\b|\bdeploy\b|\binstall\b|\bdocker\b|\bnpm\b|\bpnpm\b|\bpytest\b|\bunittest\b)",
    re.IGNORECASE,
)
_FILE_REF_RE = re.compile(
    r"[\w./\\-]+\.(?:py|ts|tsx|js|mjs|jsx|html|css|sql|json|md|ps1|sh|yaml|yml)\b",
    re.IGNORECASE,
)
_TIER_RANK: dict[str, int] = {"T4": 1, "T3": 2, "T2": 3, "T1": 4}
_LIGHT_STEP_CATS: frozenset[str] = frozenset({"test_verify", "git_release", "docs", "chat", "ops"})
_HIGH_STAKES_STEP_CATS: frozenset[str] = frozenset({"plan_design", "debug_fix", "db_schema", "security_audit", "backend_logic"})


def _recent_conversation_failures(
    conn: sqlite3.Connection,
    conversation_id: str,
    minutes: int = 30,
) -> int:
    cid = (conversation_id or "").strip()
    if not cid:
        return 0
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS n
            FROM tasks
            WHERE conversation_id = ?
              AND LOWER(COALESCE(outcome, '')) IN ('error', 'retry', 'aborted', 'failed')
              AND started_at >= datetime('now', ?)
            """,
            (cid, f"-{max(1, int(minutes))} minutes"),
        ).fetchone()
        return int(row["n"] or 0) if row is not None else 0
    except sqlite3.Error:
        return 0
_ARCHETYPE_LABELS_PT: dict[str, str] = {
    "code_edit": "edição de código",
    "debug": "depuração",
    "chat": "conversa rápida",
    "plan": "planejamento",
    "planning": "planejamento",
    "research": "pesquisa",
    "refactor": "refatoração",
    "review": "revisão",
    "ops": "operações/infra",
    "tests": "testes",
    "docs": "documentação",
    "quick_fix": "ajuste rápido",
}


def _human_model_name(model_id: str) -> str:
    raw = str(model_id or "").strip()
    if not raw:
        return "modelo sugerido"
    parts = [p for p in raw.replace("_", "-").split("-") if p]
    effort_tokens = {"low", "medium", "high", "xhigh"}
    if len(parts) >= 2 and parts[-1].lower() in effort_tokens:
        effort = parts[-1].capitalize()
        base = " ".join(p.capitalize() if p.isalpha() else p for p in parts[:-1])
        return f"{base} ({effort})"
    return " ".join(p.capitalize() if p.isalpha() else p for p in parts)


def _human_archetype_pt(archetype: str) -> str:
    key = str(archetype or "").strip().lower()
    return _ARCHETYPE_LABELS_PT.get(key, key.replace("_", " ") or "esta tarefa")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_advisory_path(custom_path: Path | None = None) -> Path:
    if custom_path is not None:
        return custom_path
    return paths.get_data_dir() / "live_advisory.json"


def extract_prompt_features(prompt_text: str) -> dict[str, object]:
    """Extract purely structural/categorical features from prompt text in memory (<2ms).

    NEVER returns or stores any substring of prompt_text.
    """
    text = (prompt_text or "").strip()
    n_chars = len(text)
    if n_chars < 140:
        len_bucket = "short"
    elif n_chars < 700:
        len_bucket = "medium"
    else:
        len_bucket = "long"

    has_plan = bool(_PLAN_RE.search(text))
    has_review = bool(_REVIEW_RE.search(text))
    has_debug = bool(_DEBUG_RE.search(text))
    has_refactor = bool(_REFACTOR_RE.search(text))
    has_ui_feat = bool(_UI_FEATURE_RE.search(text))
    has_research = bool(_RESEARCH_RE.search(text))
    has_ops = bool(_OPS_RE.search(text))
    file_refs = len(_FILE_REF_RE.findall(text))

    is_planned_block = bool(
        re.search(r"(\bexecute\s+block\b|\bblock\s+[a-z]\b|\btask\s+\d+\b)", text, re.IGNORECASE)
    )
    session_mode = "planned" if (is_planned_block or has_plan) else "adhoc"

    # Count distinct task signals to detect mixed-scope adhoc work (e.g., UI redesign + new feature)
    signals = sum(
        1 for flag in (has_debug, has_refactor, has_ui_feat, has_ops, has_research) if flag
    )
    is_mixed_scope = (session_mode == "adhoc") and (signals >= 2 or (has_refactor and has_ui_feat))

    if has_review and not is_planned_block:
        inferred = "review"
    elif has_plan and not is_planned_block:
        inferred = "plan"
    elif has_debug:
        inferred = "debug"
    elif has_refactor:
        inferred = "refactor"
    elif has_ui_feat or is_planned_block or file_refs >= 2:
        inferred = "code_edit"
    elif has_ops:
        inferred = "ops"
    elif has_research:
        inferred = "research"
    else:
        inferred = "chat"

    return {
        "char_len_bucket": len_bucket,
        "has_error_trace": has_debug,
        "file_ref_count": file_refs,
        "session_mode": session_mode,
        "is_mixed_scope": is_mixed_scope,
        "inferred_archetype": inferred,
    }


_MAX_STORED_ADVISORIES = 20


def _read_raw_advisory_store(target: Path) -> dict[str, object]:
    if not target.exists():
        return {"version": 2, "latest_conversation_id": "", "by_conversation": {}}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"version": 2, "latest_conversation_id": "", "by_conversation": {}}
        if isinstance(data.get("by_conversation"), dict):
            return data
        # Migrate legacy flat single-advisory dict into per-conversation map
        legacy_cid = str(data.get("conversation_id") or "_default")
        return {
            "version": 2,
            "latest_conversation_id": legacy_cid,
            "by_conversation": {legacy_cid: data},
        }
    except (OSError, json.JSONDecodeError):
        return {"version": 2, "latest_conversation_id": "", "by_conversation": {}}


def save_live_advisory(
    advisory: dict[str, object],
    advisory_path: Path | None = None,
) -> None:
    """Persist live advisory partitioned by conversation_id so concurrent chats never overwrite each other."""
    target = get_advisory_path(advisory_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    store = _read_raw_advisory_store(target)
    by_conv_raw = store.get("by_conversation")
    by_conv: dict[str, dict[str, object]] = (
        dict(by_conv_raw) if isinstance(by_conv_raw, dict) else {}
    )
    cid = str(advisory.get("conversation_id") or "").strip() or "_default"
    by_conv[cid] = dict(advisory)

    # Prune to most recent _MAX_STORED_ADVISORIES conversations by timestamp
    if len(by_conv) > _MAX_STORED_ADVISORIES:
        ordered = sorted(
            by_conv.items(),
            key=lambda kv: str(kv[1].get("ts") or "") if isinstance(kv[1], dict) else "",
            reverse=True,
        )
        by_conv = dict(ordered[:_MAX_STORED_ADVISORIES])

    payload = {
        "version": 2,
        "latest_conversation_id": cid,
        "by_conversation": by_conv,
    }
    fd, tmp_name = tempfile.mkstemp(prefix=".advisory-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_live_advisory(
    advisory_path: Path | None = None,
    conversation_id: str | None = None,
) -> dict[str, object] | None:
    """Load the live advisory for a specific conversation_id (or the latest updated chat if omitted)."""
    target = get_advisory_path(advisory_path)
    if not target.exists():
        return None
    store = _read_raw_advisory_store(target)
    by_conv = store.get("by_conversation")
    if not isinstance(by_conv, dict) or not by_conv:
        return None
    if conversation_id:
        entry = by_conv.get(str(conversation_id).strip())
        return dict(entry) if isinstance(entry, dict) else None
    latest_cid = str(store.get("latest_conversation_id") or "")
    if latest_cid and isinstance(by_conv.get(latest_cid), dict):
        return dict(by_conv[latest_cid])  # type: ignore[arg-type]
    # Fallback to most recent entry
    ordered = sorted(
        (v for v in by_conv.values() if isinstance(v, dict)),
        key=lambda item: str(item.get("ts") or ""),
        reverse=True,
    )
    return dict(ordered[0]) if ordered else None


def load_all_live_advisories(
    advisory_path: Path | None = None,
) -> dict[str, dict[str, object]]:
    """Return the full per-conversation map of stored live advisories."""
    target = get_advisory_path(advisory_path)
    if not target.exists():
        return {}
    store = _read_raw_advisory_store(target)
    by_conv = store.get("by_conversation")
    if not isinstance(by_conv, dict):
        return {}
    return {
        str(k): dict(v)
        for k, v in by_conv.items()
        if isinstance(v, dict)
    }


def evaluate_live_advisory(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    current_model_id: str,
    prompt_text: str,
    context_tokens: int,
    settings_cfg: dict[str, object],
    conversation_id: str = "",
) -> dict[str, object]:
    """Evaluate real-time model alignment for the active prompt while protecting KV prompt cache."""
    features = extract_prompt_features(prompt_text)
    archetype = str(features["inferred_archetype"])
    session_mode = str(features["session_mode"])
    is_mixed = bool(features["is_mixed_scope"])
    lam_profile = str(settings_cfg.get("lambdaProfile") or "balanced")
    notif_mode = str(settings_cfg.get("proactiveNotificationMode") or "strong_mismatch")
    de_res = decision_engine.recommend_decision(
        conn,
        matrix,
        prompt_text=prompt_text,
        conversation_id=conversation_id,
        current_model_id=current_model_id,
        context_tokens=context_tokens,
        settings_cfg=settings_cfg,
        surface="live_advisory",
    )
    is_continuation = bool(de_res.get("is_continuation"))
    snoozed = bool(de_res.get("snoozed"))
    viterbi_plan = de_res.get("viterbi_plan")

    rec = bandit.recommend_model(
        conn,
        task_archetype=archetype,
        context_tokens=context_tokens,
        matrix=matrix,
        lambda_profile=lam_profile,
        session_mode=session_mode,
        is_mixed_scope=is_mixed,
    )

    curr_spec = pricing.resolve_model(current_model_id, matrix)
    rec_model_id = str(rec.get("recommended_model_id") or "")
    rec_spec = pricing.resolve_model(rec_model_id, matrix)

    curr_rank = _TIER_RANK.get(curr_spec.tier, 0)
    rec_rank = _TIER_RANK.get(rec_spec.tier, 0)
    same_model = curr_spec.model_id == rec_spec.model_id

    # Cache-aware switching policy (Anti-Switching-Penalty)
    warm_cache = 25_000 <= context_tokens < 150_000
    over_compact = context_tokens >= 150_000

    severity = "aligned"
    action_reason = ""
    should_notify = False

    rec_name = _human_model_name(rec_spec.model_id)
    curr_name = _human_model_name(curr_spec.model_id)
    arch_lbl = _human_archetype_pt(archetype)

    recent_failures = _recent_conversation_failures(conn, conversation_id, minutes=30)

    if over_compact:
        severity = "compact_handoff"
        action_reason = (
            f"Contexto em {context_tokens // 1000}k tokens. "
            f"Abra um Novo Chat com {rec_name} para {arch_lbl} e evite custo extra de contexto longo."
        )
        should_notify = notif_mode != "off"
    elif not same_model and curr_rank > 0 and rec_rank > 0:
        if rec_rank > curr_rank and (rec_rank - curr_rank >= 1):
            tier_gap = rec_rank - curr_rank
            light_chat = archetype in ("chat", "ops") and curr_spec.tier in ("T1", "T2")
            marginal_warm = (
                warm_cache
                and tier_gap == 1
                and recent_failures == 0
                and archetype not in ("plan", "debug")
            )
            if light_chat:
                severity = "aligned"
                should_notify = False
            elif marginal_warm:
                severity = "keep_cache"
                action_reason = (
                    f"Chat aquecido ({context_tokens // 1000}k) — mantenha {curr_name} "
                    f"sem interromper a tarefa (para novas tarefas de {arch_lbl}, prefira {rec_name})."
                )
                should_notify = False
            else:
                severity = "underpowered"
                action_reason = (
                    f"Para {arch_lbl}, {curr_name} tem mais risco de retrabalho. "
                    f"Prefira {rec_name}."
                )
                should_notify = notif_mode != "off"
        elif curr_rank > rec_rank:
            if warm_cache and notif_mode != "always":
                severity = "keep_cache"
                action_reason = (
                    f"Chat aquecido ({context_tokens // 1000}k) — mantenha {curr_name} "
                    f"para aproveitar o cache (no próximo chat novo, use {rec_name})."
                )
                should_notify = False
            else:
                savings_pct = float(rec.get("estimated_savings_pct") or 0.0)
                if notif_mode == "always" or (
                    notif_mode == "strong_mismatch"
                    and (curr_rank - rec_rank >= 1)
                    and (savings_pct >= 30.0 or curr_spec.tier == "T1")
                ):
                    severity = "overkill"
                    action_reason = (
                        f"Para {arch_lbl}, {rec_name} entrega resultado equivalente "
                        f"economizando ~{savings_pct:.0f}% de cota em vez de {curr_name}."
                    )
                    should_notify = True

    if is_continuation:
        severity = "aligned"
        should_notify = False
        action_reason = "Continuação curta: mantendo modelo atual e intenção original."
    elif snoozed:
        should_notify = False

    active_acc = str(settings_cfg.get("activeAccountId") or "acc-1")
    quota_est = quota.estimate_task_quota_deltas(
        conn, active_acc, rec_spec.pool, 0.25
    )

    advisory: dict[str, object] = {
        "ts": _utc_now_iso(),
        "conversation_id": conversation_id,
        "current_model_id": curr_spec.model_id,
        "current_tier": curr_spec.tier,
        "recommended_model_id": rec_spec.model_id,
        "recommended_tier": rec_spec.tier,
        "recommended_pool": rec_spec.pool,
        "inferred_archetype": archetype,
        "session_mode": session_mode,
        "is_mixed_scope": is_mixed,
        "context_tokens": max(0, int(context_tokens)),
        "severity": severity,
        "should_notify": should_notify,
        "message": action_reason or str(rec.get("evidence_summary") or ""),
        "maturity": rec.get("maturity", "learning"),
        "confidence": rec.get("confidence", 0.0),
        "estimated_savings_pct": rec.get("estimated_savings_pct", 0.0),
        "quota_5h_per_025usd_pct": quota_est["pct_5h"],
        "viterbi_plan": viterbi_plan,
        "is_continuation": is_continuation,
        "snoozed": snoozed,
    }
    return advisory


def compute_kv_cache_breakeven(
    context_tokens: int,
    curr_spec: pricing.ModelSpec,
    rec_spec: pricing.ModelSpec,
    curr_unit_usd: float,
    rec_unit_usd: float,
    remaining_steps: int = 1,
    min_margin_usd: float = 0.05,
) -> dict[str, object]:
    """Compare KV-cache miss penalty of switching models mid-chat against expected savings over remaining steps.

    Switching models invalidates warm KV cache, forcing re-prefill of `context_tokens` at uncached input rate.
    Only worth switching for cost savings when:
        estimated_savings_usd > cache_miss_usd + safety_margin
    """
    ctx = max(0, int(context_tokens))
    rem = max(1, int(remaining_steps))

    # Below 15k tokens the prompt cache warm penalty is negligible
    if ctx < 15_000:
        cache_miss_usd = 0.0
    else:
        rec_delta_per_1m = max(0.0, float(rec_spec.input_per_1m) - float(rec_spec.cached_per_1m))
        cache_miss_usd = (ctx / 1_000_000.0) * rec_delta_per_1m

    # Estimate per-step USD from observed hierarchy arms; fallback to token-based heuristic if unpriced/zero
    est_curr = max(0.0, float(curr_unit_usd))
    est_rec = max(0.0, float(rec_unit_usd))
    if est_curr <= 0.0 and curr_spec.priced:
        est_curr = (max(ctx, 20_000) / 1_000_000.0) * float(curr_spec.cached_per_1m) + (
            2_500 / 1_000_000.0
        ) * float(curr_spec.output_per_1m)
    if est_rec <= 0.0 and rec_spec.priced:
        est_rec = (max(ctx, 20_000) / 1_000_000.0) * float(rec_spec.cached_per_1m) + (
            2_500 / 1_000_000.0
        ) * float(rec_spec.output_per_1m)

    per_step_savings = max(0.0, est_curr - est_rec)
    estimated_savings_usd = per_step_savings * rem
    margin_usd = max(float(min_margin_usd), cache_miss_usd * 0.15)
    net_benefit_usd = estimated_savings_usd - (cache_miss_usd + margin_usd)

    return {
        "context_tokens": ctx,
        "remaining_steps": rem,
        "curr_unit_usd": round(est_curr, 4),
        "rec_unit_usd": round(est_rec, 4),
        "cache_miss_usd": round(cache_miss_usd, 4),
        "margin_usd": round(margin_usd, 4),
        "estimated_savings_usd": round(estimated_savings_usd, 4),
        "net_benefit_usd": round(net_benefit_usd, 4),
        "worth_switching": bool(net_benefit_usd > 0.0),
    }


def get_active_checklist_step(
    conn: sqlite3.Connection,
    conversation_id: str,
) -> dict[str, object] | None:
    """Return the active (in_progress) or next pending checklist step for a conversation."""
    conv = (conversation_id or "").strip()
    if not conv:
        return None
    latest_row = conn.execute(
        "SELECT MAX(root_task_seq) AS max_seq FROM checklist_steps WHERE conversation_id = ?",
        (conv,),
    ).fetchone()
    if latest_row is None or latest_row["max_seq"] is None:
        return None
    latest_seq = int(latest_row["max_seq"])
    rows = conn.execute(
        """
        SELECT id, step_order, title, status, COALESCE(step_category, '') AS step_category
        FROM checklist_steps
        WHERE conversation_id = ? AND root_task_seq = ?
        ORDER BY step_order ASC
        """,
        (conv, latest_seq),
    ).fetchall()
    if not rows:
        return None

    items = [dict(r) for r in rows]
    total_steps = len(items)
    done_steps = sum(1 for r in items if str(r.get("status") or "").lower() == "done")
    remaining_items = [
        r for r in items if str(r.get("status") or "").lower() in ("in_progress", "pending")
    ]
    if not remaining_items:
        return None

    active = next(
        (r for r in remaining_items if str(r.get("status") or "").lower() == "in_progress"),
        remaining_items[0],
    )
    cat = str(active.get("step_category") or "").strip().lower()
    if not cat or cat not in taxonomy.CATEGORY_META:
        cat = taxonomy.classify_step_category(str(active.get("title") or ""))

    return {
        "checklist_step_id": int(active["id"]),
        "root_task_seq": latest_seq,
        "step_order": int(active["step_order"]),
        "title": str(active["title"] or ""),
        "status": str(active["status"] or "in_progress"),
        "step_category": cat,
        "step_label": taxonomy.category_meta(cat)["label"],
        "step_short_label": taxonomy.category_meta(cat)["short_label"],
        "remaining_steps": len(remaining_items),
        "done_steps": done_steps,
        "total_steps": total_steps,
    }


def evaluate_step_advisory(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    conversation_id: str,
    current_model_id: str,
    context_tokens: int,
    settings_cfg: dict[str, object],
    previous_advisory: dict[str, object] | None = None,
) -> dict[str, object] | None:
    """Evaluate step-aware live advisory using 3-level HierTS + KV-cache break-even math.

    Returns None if the conversation has no active/pending checklist steps.
    """
    active_step = get_active_checklist_step(conn, conversation_id)
    if active_step is None:
        return None

    step_cat = str(active_step["step_category"])
    step_title = str(active_step["title"])
    step_label = str(active_step["step_label"])
    rem_steps = int(active_step["remaining_steps"])
    lam_profile = str(settings_cfg.get("lambdaProfile") or "balanced")
    notif_mode = str(settings_cfg.get("proactiveNotificationMode") or "strong_mismatch")
    pool_pref = str(settings_cfg.get("poolPreference") or "gemini_first").strip().lower()
    snoozed = decision_engine._is_conversation_snoozed(conversation_id, settings_cfg)

    rem_rows = conn.execute(
        """
        SELECT step_order, title, status, step_category
        FROM checklist_steps
        WHERE conversation_id = ? AND status IN ('in_progress', 'pending')
        ORDER BY step_order ASC
        """,
        (conversation_id,),
    ).fetchall()
    viterbi_plan = decision_engine.optimize_checklist_models(
        conn,
        matrix,
        [dict(r) for r in rem_rows],
        current_model_id,
        context_tokens,
        pool_preference=pool_pref,
        lambda_profile=lam_profile,
    )

    rec = bandit.recommend_hierarchical(
        conn,
        matrix=matrix,
        scope_level="step_category",
        scope_key=step_cat,
        context_tokens=context_tokens,
        lambda_profile=lam_profile,
        min_tasks=10,
        pool_preference=pool_pref,
    )

    curr_spec = pricing.resolve_model(current_model_id, matrix)
    rec_model_id = str(rec.get("recommended_model_id") or "")
    rec_spec = pricing.resolve_model(rec_model_id, matrix)

    curr_rank = _TIER_RANK.get(curr_spec.tier, 0)
    rec_rank = _TIER_RANK.get(rec_spec.tier, 0)
    same_model = curr_spec.model_id == rec_spec.model_id

    # Lookup observed per-step USD & success rate for current & recommended models from rankings
    rankings = rec.get("rankings") if isinstance(rec.get("rankings"), list) else []
    curr_unit_usd = 0.0
    rec_unit_usd = float(rec.get("estimated_unit_usd") or 0.0)
    curr_sr_pct: float | None = None
    rec_sr_pct: float | None = None
    for r in rankings:
        if not isinstance(r, dict):
            continue
        mid_r = str(r.get("model_id") or "").lower()
        sr_val = r.get("success_rate_pct")
        if mid_r == curr_spec.model_id:
            curr_unit_usd = float(r.get("unit_usd") or 0.0)
            if sr_val is not None:
                curr_sr_pct = float(sr_val)
        if mid_r == rec_spec.model_id and sr_val is not None:
            rec_sr_pct = float(sr_val)

    sr_gap_pp = (
        round(rec_sr_pct - curr_sr_pct, 1)
        if (rec_sr_pct is not None and curr_sr_pct is not None)
        else 0.0
    )
    recent_failures = _recent_conversation_failures(conn, conversation_id, minutes=30)
    curr_name = _human_model_name(curr_spec.model_id)
    rec_name = _human_model_name(rec_spec.model_id)
    step_in_progress = str(active_step.get("status") or "").lower() == "in_progress"

    kv = compute_kv_cache_breakeven(
        context_tokens=context_tokens,
        curr_spec=curr_spec,
        rec_spec=rec_spec,
        curr_unit_usd=curr_unit_usd,
        rec_unit_usd=rec_unit_usd,
        remaining_steps=rem_steps,
    )

    over_compact = context_tokens >= 150_000
    severity = "aligned"
    should_notify = False
    action_reason = (
        f"Passo atual \"{step_title}\" ({step_label}): {curr_name} está alinhado "
        f"({rem_steps} passo(s) restante(s))."
    )

    if over_compact:
        severity = "compact_handoff"
        action_reason = (
            f"Contexto em {context_tokens // 1000}k no passo \"{step_title}\" ({step_label}). "
            f"Abra Novo Chat com {rec_name} para os {rem_steps} passo(s) restantes."
        )
        should_notify = notif_mode != "off"
    elif not same_model and curr_rank > 0 and rec_rank > 0:
        if rec_rank > curr_rank:
            # Guardrail: never suggest stopping an active light step (e.g. tests/git/docs) running on T2 to escalate to T1,
            # and never interrupt a mid-flight T2 step without real failures or a large accuracy gap on a high-stakes step.
            tier_gap = rec_rank - curr_rank
            if step_cat in _LIGHT_STEP_CATS and curr_spec.tier in ("T1", "T2"):
                severity = "aligned"
                should_notify = False
            elif tier_gap == 1 and recent_failures == 0 and not (
                step_cat in _HIGH_STAKES_STEP_CATS and sr_gap_pp >= 10.0 and context_tokens < 60_000
            ):
                severity = "keep_cache" if context_tokens >= 25_000 else "aligned"
                action_reason = (
                    f"Passo \"{step_title}\" ({step_label}): mantenha {curr_name} em andamento "
                    f"(trocar no meio do passo desperdiça cache sem ganho claro; se travar, suba para {rec_name})."
                )
                should_notify = False
            elif curr_spec.tier == "T3" and recent_failures == 0 and step_cat not in _HIGH_STAKES_STEP_CATS and sr_gap_pp < 10.0:
                severity = "aligned"
                should_notify = False
            else:
                severity = "underpowered"
                reason_hint = (
                    f"{recent_failures} falha(s) recente(s) neste chat"
                    if recent_failures >= 1
                    else f"diferença estimada de +{sr_gap_pp:.0f} pp no acerto de 1ª"
                    if sr_gap_pp >= 10.0
                    else "alta complexidade para o modelo atual"
                )
                action_reason = (
                    f"Passo \"{step_title}\" ({step_label}): {curr_name} ({reason_hint}); "
                    f"considere continuar com {rec_name}."
                )
                should_notify = notif_mode != "off"
        elif curr_rank > rec_rank:
            if rem_steps <= 1 and step_in_progress:
                severity = "keep_cache"
                action_reason = (
                    f"Último passo \"{step_title}\" em andamento — finalize com {curr_name} "
                    f"sem interromper o fluxo."
                )
                should_notify = False
            elif bool(kv["worth_switching"]) and bool(viterbi_plan.get("should_switch_now")):
                severity = "overkill"
                action_reason = (
                    f"Passo \"{step_title}\" ({step_label}): trocar para {rec_name} "
                    f"economiza ~${float(kv['estimated_savings_usd']):.2f} nos {rem_steps} passo(s) restantes "
                    f"(acima do cache miss ~${float(kv['cache_miss_usd']):.2f})."
                )
                should_notify = notif_mode != "off" and not snoozed
            else:
                severity = "keep_cache"
                action_reason = (
                    f"Passo \"{step_title}\" ({step_label}): mantenha {curr_name} — "
                    f"cache miss (~${float(kv['cache_miss_usd']):.2f} em {context_tokens // 1000}k) "
                    f"supera a economia est. (${float(kv['estimated_savings_usd']):.2f}) nos {rem_steps} passo(s) restantes "
                    f"(próximo chat limpo: {rec_name})."
                )
                should_notify = False

    if snoozed:
        should_notify = False

    prev_step_id = (
        int(previous_advisory.get("active_step_id") or 0)
        if isinstance(previous_advisory, dict)
        and str(previous_advisory.get("conversation_id") or "") == conversation_id
        else 0
    )
    step_changed = prev_step_id != int(active_step["checklist_step_id"])

    active_acc = str(settings_cfg.get("activeAccountId") or "acc-1")
    quota_est = quota.estimate_task_quota_deltas(conn, active_acc, rec_spec.pool, max(0.05, rec_unit_usd or 0.25))

    # Concurrency-aware Orchestrator / Cross-Pool / Anti-Swarm advisory (Phase C)
    conc_state = quota.compute_pool_concurrency(conn, active_acc)
    curr_pool_conc = (conc_state.get("pools") or {}).get(curr_spec.pool) or {}  # type: ignore[union-attr]
    rho_conc = curr_pool_conc.get("rho_conc")
    rem_5h = curr_pool_conc.get("rem_5h_pct")
    pool_status = str(curr_pool_conc.get("status") or "calm")
    spillover_hint = conc_state.get("spillover_hint")

    swarm_status = "safe"
    swarm_note = ""
    if pool_status in ("pressure", "critical") or (rho_conc is not None and float(rho_conc) >= 0.85) or (rem_5h is not None and float(rem_5h) < 35.0):
        swarm_status = "avoid"
        swarm_note = "Evite /swarm agora: pool sob pressão ou cota 5h < 35% (multiplicador de K streams + overhead de coordenação)."
    elif int(curr_pool_conc.get("active_primary_count") or 0) >= 2:
        swarm_status = "caution"
        swarm_note = "Atenção ao /swarm: já existem múltiplos chats concorrentes neste pool."

    orchestrator_hint: str | None = None
    if (
        rem_steps >= 3
        and step_cat in ("backend_logic", "ui_frontend", "db_schema", "debug_fix")
        and context_tokens < 150_000
        and curr_spec.tier in ("T1", "T2")
        and (pool_status in ("pressure", "critical") or spillover_hint)
    ):
        if spillover_hint:
            orchestrator_hint = (
                "Neste chat (vários passos restantes): use Orchestrator Cross-Pool "
                "(Claude Opus/Sonnet + Gemini Hydrogen) para aliviar o pool congestionado mantendo planejamento forte."
            )
        else:
            orchestrator_hint = (
                "Neste chat (vários passos restantes sob pressão de cota): "
                "use Orchestrator (Neon High + Hydrogen Low) para reduzir queima ~25-40%."
            )

    return {
        "ts": _utc_now_iso(),
        "conversation_id": conversation_id,
        "advisory_scope": "step_category",
        "active_step_id": active_step["checklist_step_id"],
        "active_step_title": step_title,
        "active_step_category": step_cat,
        "active_step_label": step_label,
        "active_step_short_label": active_step["step_short_label"],
        "remaining_steps": rem_steps,
        "done_steps": active_step["done_steps"],
        "total_steps": active_step["total_steps"],
        "step_changed": step_changed,
        "current_model_id": curr_spec.model_id,
        "current_tier": curr_spec.tier,
        "recommended_model_id": rec_spec.model_id,
        "recommended_tier": rec_spec.tier,
        "recommended_pool": rec_spec.pool,
        "inferred_archetype": str(taxonomy.category_meta(step_cat).get("default_archetype") or "code_edit"),
        "context_tokens": max(0, int(context_tokens)),
        "severity": severity,
        "should_notify": should_notify,
        "message": action_reason,
        "maturity": rec.get("maturity", "learning"),
        "confidence": rec.get("confidence", 0.0),
        "estimated_quota_5h_per_unit_pct": rec.get("estimated_quota_5h_per_unit_pct", 0.0),
        "quota_5h_per_025usd_pct": quota_est["pct_5h"],
        "kv_breakeven": kv,
        "explainability": rec.get("explainability"),
        "orchestrator_hint": orchestrator_hint,
        "swarm_advisory": {"status": swarm_status, "note": swarm_note},
        "spillover_hint": spillover_hint,
        "viterbi_plan": viterbi_plan,
        "is_continuation": False,
        "snoozed": snoozed,
    }
