from __future__ import annotations

import json
import os
import re
import sqlite3
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from core import bandit, paths, pricing, quota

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


def save_live_advisory(
    advisory: dict[str, object],
    advisory_path: Path | None = None,
) -> None:
    target = get_advisory_path(advisory_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".advisory-", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(advisory, fh, ensure_ascii=False)
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_live_advisory(advisory_path: Path | None = None) -> dict[str, object] | None:
    target = get_advisory_path(advisory_path)
    if not target.exists():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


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

    if over_compact:
        severity = "compact_handoff"
        action_reason = (
            f"Contexto em {context_tokens // 1000}k (zona /compact). "
            f"Abra Novo Chat usando {rec_spec.model_id} ({rec_spec.tier}) para {archetype}."
        )
        should_notify = notif_mode != "off"
    elif not same_model and curr_rank > 0 and rec_rank > 0:
        if rec_rank > curr_rank and (rec_rank - curr_rank >= 1):
            # Under-powered model risking Small Model Retry Tax
            severity = "underpowered"
            action_reason = (
                f"Tarefa detectada como {archetype} ({session_mode}); "
                f"{curr_spec.model_id} ({curr_spec.tier}) tem risco de retries. "
                f"Recomendado: {rec_spec.model_id} ({rec_spec.tier})."
            )
            should_notify = notif_mode != "off"
        elif curr_rank > rec_rank:
            if warm_cache and notif_mode != "always":
                severity = "keep_cache"
                action_reason = (
                    f"Chat quente ({context_tokens // 1000}k) — mantenha {curr_spec.model_id} "
                    f"para preservar o cache (próximo chat limpo: {rec_spec.model_id})."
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
                        f"Para {archetype} ({session_mode}), {rec_spec.model_id} ({rec_spec.tier}) "
                        f"entrega resultado equivalente economizando ~{savings_pct:.0f}% de custo/cota "
                        f"em vez de {curr_spec.model_id} ({curr_spec.tier})."
                    )
                    should_notify = True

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
    }
    return advisory
