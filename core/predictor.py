"""Predictive quota, cost, and chat-behavior engine for agy-pulse (Phase 4).

Pure Python stdlib + SQLite.
Layer A (structural + local TF-IDF k-NN) runs in <15ms with 0 tokens and zero
network imports, making it safe for PreInvocation/Stop hooks (<120ms budget).
Layer C (core/llm_refiner.py) is lazily imported ONLY when explicitly requested
outside hooks.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import unicodedata
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from core import accounts, bandit, db, decision_engine, doom_loop, intent, pricing, priors, quota, taxonomy

_LIST_ITEM_RE = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+\S+", re.MULTILINE)
_HIGH_SCOPE_RE = re.compile(
    r"\b(end[- ]to[- ]end|e2e|migra[cçr]\w*|toda\s+a\s+tela|plano\s+completo|"
    r"arquitetura\s+completa|full[- ]?stack|reescrev\w*|rewrite|todas\s+as\s+abas|"
    r"multi[- ]?conta|m[uú]ltiplos?\s+arquivos?|refactor\s+entire|all\s+surfaces)\b",
    re.IGNORECASE,
)
_WORD_RE = re.compile(r"[a-z0-9_]{2,}")

_STOPWORDS: frozenset[str] = frozenset(
    {
        "de", "da", "do", "das", "dos", "em", "no", "na", "nos", "nas", "para", "por",
        "com", "sem", "uma", "uns", "umas", "que", "como", "mais", "menos", "isso",
        "esta", "este", "esse", "essa", "pelo", "pela", "sobre", "entre", "apos",
        "the", "and", "for", "with", "from", "that", "this", "into", "your", "have",
        "will", "when", "then", "also", "only", "make", "need", "should", "must",
        "nao", "sim", "ser", "ter", "fazer", "criar", "adicionar", "atualizar",
        "add", "create", "update", "use", "using", "all", "new", "not", "are",
    }
)

_SCALE_MULTIPLIERS: dict[str, float] = {
    "S": 0.55,
    "M": 1.00,
    "L": 1.75,
    "XL": 2.85,
}
_SCALE_BASE_STEPS: dict[str, float] = {
    "S": 2.5,
    "M": 5.5,
    "L": 10.5,
    "XL": 18.0,
}
_MODE_COST_MULTIPLIERS: dict[str, float] = {
    "single": 1.00,
    "subagent": 1.25,
    "orchestrator": 1.45,
    "swarm": 2.15,
}
_MODE_SPEED_MULTIPLIERS: dict[str, float] = {
    "single": 1.00,
    "subagent": 0.85,
    "orchestrator": 0.78,
    "swarm": 0.62,
}
# Prior token profiles (input, cached, output) per category for cold-start (scale M)
_CATEGORY_TOKEN_PRIORS: dict[str, tuple[int, int, int, float]] = {
    # category: (cold_input_tokens, cached_tokens, output_tokens, default_duration_sec)
    "plan_design": (14_000, 65_000, 4_200, 95.0),
    "ui_frontend": (18_000, 90_000, 5_500, 125.0),
    "backend_logic": (16_000, 85_000, 4_800, 115.0),
    "db_schema": (12_000, 60_000, 3_600, 90.0),
    "deploy_infra": (13_000, 55_000, 3_200, 110.0),
    "test_verify": (11_000, 50_000, 2_800, 85.0),
    "git_release": (6_000, 25_000, 1_400, 45.0),
    "debug_fix": (20_000, 110_000, 4_500, 140.0),
}
_TIER_PRIOR_SUCCESS: dict[str, float] = {
    "T1": 92.0,
    "T2": 86.0,
    "T3": 74.0,
    "T4": 62.0,
    "unknown": 75.0,
}
_TIER_HOURLY_USD_PRIOR: dict[str, float] = {
    "T1": 2.8,
    "T2": 1.4,
    "T3": 0.45,
    "T4": 0.20,
    "unknown": 1.0,
}

_Z_85 = 1.0364333894937898
_Z_95 = 1.6448536269514722


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    raw = str(ts).strip()
    if not raw:
        return None
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            return dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        f = float(val)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(f):
        return default
    return f


def _clamp(val: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, _safe_float(val, lo)))


def _normal_cdf(z: float) -> float:
    if not math.isfinite(z):
        return 0.5
    return 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))


def _percentile(values: list[float], pct: float) -> float:
    clean = sorted(_safe_float(v, 0.0) for v in values if math.isfinite(_safe_float(v, float("nan"))))
    if not clean:
        return 0.0
    if len(clean) == 1:
        return clean[0]
    k = (len(clean) - 1) * _clamp(pct / 100.0, 0.0, 1.0)
    lo = int(math.floor(k))
    hi = min(len(clean) - 1, lo + 1)
    frac = k - lo
    return clean[lo] + (clean[hi] - clean[lo]) * frac


def _strip_accents_lower(text: str) -> str:
    raw = str(text or "").strip().lower()
    if not raw:
        return ""
    decomposed = unicodedata.normalize("NFKD", raw)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def _prompt_hash(prompt_text: str) -> str:
    normalized = " ".join(str(prompt_text or "").strip().lower().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


def _tokenize_ngrams(text: str) -> list[str]:
    norm = _strip_accents_lower(text)
    if not norm:
        return []
    words = [w for w in _WORD_RE.findall(norm) if w not in _STOPWORDS and not w.isdigit()]
    if not words:
        return []
    bigrams = [f"{words[i]}_{words[i + 1]}" for i in range(len(words) - 1)]
    return words + bigrams


# ---------------------------------------------------------------------------
# Approach D — Layer A (Structural + Local TF-IDF k-NN) & Hybrid Classifier
# ---------------------------------------------------------------------------


def extract_simulation_features(prompt_text: str) -> dict[str, Any]:
    """Extract purely structural/categorical features + S/M/L/XL scale + recommended mode (<2ms)."""
    text = str(prompt_text or "").strip()
    base = intent.extract_prompt_features(text)
    inferred_category = taxonomy.classify_task_category(text)

    n_chars = len(text)
    file_ref_count = int(base.get("file_ref_count") or 0)
    list_item_count = len(_LIST_ITEM_RE.findall(text))
    high_scope_hits = len(_HIGH_SCOPE_RE.findall(text))
    is_mixed_scope = bool(base.get("is_mixed_scope"))
    raw_arch = str(base.get("inferred_archetype") or "code_edit")
    inferred_archetype = "planning" if raw_arch == "plan" else raw_arch

    # Complexity score -> S / M / L / XL
    score = 0
    if n_chars >= 120:
        score += 1
    if n_chars >= 400:
        score += 1
    if n_chars >= 1000:
        score += 2
    if file_ref_count >= 1:
        score += 1
    if file_ref_count >= 3:
        score += 1
    if file_ref_count >= 5:
        score += 1
    if list_item_count >= 2:
        score += 1
    if list_item_count >= 4:
        score += 2
    if list_item_count >= 7:
        score += 2
    if is_mixed_scope:
        score += 1
    if high_scope_hits >= 1:
        score += 2
    if high_scope_hits >= 2:
        score += 1

    if score <= 1:
        scale = "S"
    elif score <= 3:
        scale = "M"
    elif score <= 6:
        scale = "L"
    else:
        scale = "XL"

    # Cost-effective execution mode recommendation (never swarm for S/M)
    if scale == "S":
        rec_mode = "single"
    elif scale == "M":
        rec_mode = "subagent" if (is_mixed_scope or file_ref_count >= 3) else "single"
    elif scale == "L":
        rec_mode = (
            "orchestrator"
            if (is_mixed_scope or list_item_count >= 4 or high_scope_hits >= 1)
            else "subagent"
        )
    else:  # XL
        rec_mode = (
            "swarm"
            if (list_item_count >= 6 and (is_mixed_scope or file_ref_count >= 4))
            else "orchestrator"
        )

    est_steps = round(
        _SCALE_BASE_STEPS[scale] + min(8.0, list_item_count * 0.7) + min(4.0, file_ref_count * 0.4),
        1,
    )

    return {
        "prompt_hash": _prompt_hash(text),
        "char_len_bucket": str(base.get("char_len_bucket") or "short"),
        "has_error_trace": bool(base.get("has_error_trace")),
        "file_ref_count": file_ref_count,
        "list_item_count": list_item_count,
        "high_scope_hits": high_scope_hits,
        "session_mode": str(base.get("session_mode") or "adhoc"),
        "is_mixed_scope": is_mixed_scope,
        "inferred_archetype": inferred_archetype,
        "inferred_category": inferred_category,
        "complexity_scale": scale,
        "recommended_mode": rec_mode,
        "estimated_steps_heuristic": est_steps,
    }


def find_similar_historical_tasks(
    conn: sqlite3.Connection,
    prompt_text: str,
    *,
    repo_name: str = "",
    project_name: str = "",
    category: str = "",
    top_k: int = 8,
) -> list[dict[str, Any]]:
    """Pure-Python TF-IDF cosine k-NN over up to 500 recent finished primary tasks (<10ms)."""
    query_tokens = _tokenize_ngrams(prompt_text)
    if not query_tokens:
        return []

    has_refined = False
    try:
        tbl = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_refined_labels'"
        ).fetchone()
        has_refined = tbl is not None
    except sqlite3.OperationalError:
        has_refined = False

    if has_refined:
        sql = """
            SELECT
                t.conversation_id,
                t.task_seq,
                t.prompt_preview,
                t.checklist_step_title,
                COALESCE(NULLIF(s.repo_name, ''), NULLIF(t.project_name, ''), '') AS repo_name,
                COALESCE(NULLIF(t.project_name, ''), NULLIF(s.project_name, ''), '') AS project_name,
                COALESCE(NULLIF(trl.refined_category, ''), NULLIF(t.task_category, ''), 'backend_logic') AS eff_category,
                COALESCE(NULLIF(trl.refined_archetype, ''), NULLIF(t.task_archetype, ''), 'code_edit') AS eff_archetype,
                COALESCE(trl.complexity_scale, '') AS refined_scale,
                CASE WHEN trl.conversation_id IS NOT NULL THEN 1 ELSE 0 END AS refined_by_llm,
                t.model_id,
                t.tier,
                t.execution_mode,
                t.usd_equivalent,
                t.subagent_usd_equivalent,
                t.quota_pct_delta,
                t.inference_calls,
                t.duration_sec
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            LEFT JOIN task_refined_labels trl
                ON trl.conversation_id = t.conversation_id AND trl.task_seq = t.task_seq
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND t.ended_at IS NOT NULL
            ORDER BY COALESCE(t.ended_at, t.started_at) DESC, t.id DESC
            LIMIT 500
        """
    else:
        sql = """
            SELECT
                t.conversation_id,
                t.task_seq,
                t.prompt_preview,
                t.checklist_step_title,
                COALESCE(NULLIF(s.repo_name, ''), NULLIF(t.project_name, ''), '') AS repo_name,
                COALESCE(NULLIF(t.project_name, ''), NULLIF(s.project_name, ''), '') AS project_name,
                COALESCE(NULLIF(t.task_category, ''), 'backend_logic') AS eff_category,
                COALESCE(NULLIF(t.task_archetype, ''), 'code_edit') AS eff_archetype,
                '' AS refined_scale,
                0 AS refined_by_llm,
                t.model_id,
                t.tier,
                t.execution_mode,
                t.usd_equivalent,
                t.subagent_usd_equivalent,
                t.quota_pct_delta,
                t.inference_calls,
                t.duration_sec
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND t.ended_at IS NOT NULL
            ORDER BY COALESCE(t.ended_at, t.started_at) DESC, t.id DESC
            LIMIT 500
        """

    try:
        rows = conn.execute(sql).fetchall()
    except sqlite3.OperationalError:
        return []

    if not rows:
        return []

    # Aggregate checklist_steps titles per conversation_id for richer matching
    step_titles_by_conv: dict[str, str] = {}
    try:
        cs_rows = conn.execute(
            """
            SELECT conversation_id, GROUP_CONCAT(title, ' ') AS titles
            FROM checklist_steps
            GROUP BY conversation_id
            """
        ).fetchall()
        for cr in cs_rows:
            step_titles_by_conv[str(cr["conversation_id"])] = str(cr["titles"] or "")
    except sqlite3.OperationalError:
        pass

    docs_tokens: list[tuple[sqlite3.Row, Counter[str]]] = []
    df: Counter[str] = Counter()

    for r in rows:
        cid = str(r["conversation_id"] or "")
        doc_text = " ".join(
            part
            for part in (
                str(r["prompt_preview"] or ""),
                str(r["checklist_step_title"] or ""),
                step_titles_by_conv.get(cid, "")[:300],
            )
            if part
        )
        toks = _tokenize_ngrams(doc_text)
        if not toks:
            continue
        tf = Counter(toks)
        docs_tokens.append((r, tf))
        for term in tf:
            df[term] += 1

    if not docs_tokens:
        return []

    n_docs = len(docs_tokens)
    q_tf = Counter(query_tokens)
    for term in q_tf:
        df[term] += 1

    def _idf(term: str) -> float:
        return math.log((n_docs + 2.0) / (df.get(term, 0) + 1.0)) + 1.0

    q_vec = {t: (1.0 + math.log(cnt)) * _idf(t) for t, cnt in q_tf.items()}
    q_norm = math.sqrt(sum(v * v for v in q_vec.values()))
    if q_norm <= 0.0:
        return []

    target_repo = _strip_accents_lower(repo_name or project_name)
    target_cat = str(category or "").strip().lower()

    scored: list[dict[str, Any]] = []
    for r, d_tf in docs_tokens:
        dot = 0.0
        d_norm_sq = 0.0
        for term, cnt in d_tf.items():
            w = (1.0 + math.log(cnt)) * _idf(term)
            d_norm_sq += w * w
            if term in q_vec:
                dot += w * q_vec[term]
        if dot <= 0.0 or d_norm_sq <= 0.0:
            continue
        raw_sim = dot / (q_norm * math.sqrt(d_norm_sq))
        boost = 1.0
        row_repo = _strip_accents_lower(str(r["repo_name"] or r["project_name"] or ""))
        if target_repo and row_repo and (target_repo == row_repo or target_repo in row_repo or row_repo in target_repo):
            boost *= 1.35
        row_cat = str(r["eff_category"] or "").strip().lower()
        if target_cat and row_cat == target_cat:
            boost *= 1.15
        eff_sim = min(1.0, raw_sim * boost)
        if eff_sim < 0.15:
            continue

        total_usd = _safe_float(r["usd_equivalent"], 0.0) + _safe_float(r["subagent_usd_equivalent"], 0.0)
        scored.append(
            {
                "conversation_id": str(r["conversation_id"]),
                "task_seq": int(r["task_seq"] or 0),
                "prompt_preview": str(r["prompt_preview"] or "")[:120],
                "repo_name": str(r["repo_name"] or ""),
                "category": row_cat or "backend_logic",
                "archetype": str(r["eff_archetype"] or "code_edit"),
                "complexity_scale": str(r["refined_scale"] or ""),
                "refined_by_llm": bool(int(r["refined_by_llm"] or 0)),
                "model_id": str(r["model_id"] or ""),
                "tier": str(r["tier"] or "unknown"),
                "execution_mode": str(r["execution_mode"] or "single"),
                "usd_equivalent": round(total_usd, 4),
                "quota_pct_delta": round(_safe_float(r["quota_pct_delta"], 0.0), 3),
                "inference_calls": max(1, int(r["inference_calls"] or 1)),
                "duration_sec": round(_safe_float(r["duration_sec"], 0.0), 1),
                "similarity": round(eff_sim, 3),
                "raw_similarity": round(raw_sim, 3),
            }
        )

    scored.sort(key=lambda item: (item["similarity"], item["raw_similarity"]), reverse=True)
    return scored[: max(1, int(top_k))]


def sanitize_simulation_attachments(
    raw_attachments: list[dict[str, Any]] | None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Validate multimodal attachments (max 4 files, 2MB/file, 4MB total, 200KB text).

    Returns (sanitized_payload_items, metadata_summary_only, estimated_tokens).
    Never persists raw base64/text content to SQLite.
    """
    if not isinstance(raw_attachments, list) or not raw_attachments:
        return [], [], 0
    sanitized: list[dict[str, Any]] = []
    summary: list[dict[str, Any]] = []
    total_bytes = 0
    total_tokens = 0
    for item in raw_attachments[:4]:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "anexo").strip()[:120] or "anexo"
        mime = str(item.get("mime") or item.get("type") or "").strip().lower()
        low_name = name.lower()
        b64 = str(item.get("data_base64") or item.get("dataBase64") or "").strip()
        if b64.startswith("data:") and ";base64," in b64:
            b64 = b64.split(";base64,", 1)[1].strip()
        txt_raw = item.get("text_content") if "text_content" in item else item.get("textContent")
        text_val = str(txt_raw) if isinstance(txt_raw, str) else ""

        kind = ""
        if mime in ("image/png", "image/jpeg", "image/webp", "image/gif"):
            kind = "image"
        elif mime == "application/pdf" or low_name.endswith(".pdf"):
            kind = "pdf"
            mime = "application/pdf"
        elif mime in ("text/markdown", "text/plain", "text/x-markdown") or low_name.endswith((".md", ".markdown", ".txt")):
            kind = "text"
            mime = mime or ("text/markdown" if low_name.endswith((".md", ".markdown")) else "text/plain")
        else:
            continue

        if kind in ("image", "pdf"):
            if not b64:
                continue
            size_bytes = int(item.get("size_bytes") or item.get("sizeBytes") or (len(b64) * 3 // 4))
            if size_bytes <= 0 or size_bytes > 2 * 1024 * 1024:
                continue
            est_tokens = 1024 if kind == "image" else max(600, min(12_000, size_bytes // 120))
        else:
            size_bytes = int(item.get("size_bytes") or item.get("sizeBytes") or len(text_val.encode("utf-8", errors="ignore")))
            if size_bytes > 200 * 1024:
                text_val = text_val[:200_000]
                size_bytes = len(text_val.encode("utf-8", errors="ignore"))
            est_tokens = max(20, (len(text_val) // 4) + 24)

        if total_bytes + size_bytes > 4 * 1024 * 1024:
            continue
        total_bytes += size_bytes
        total_tokens += est_tokens
        sanitized.append(
            {
                "name": name,
                "mime": mime,
                "kind": kind,
                "size_bytes": size_bytes,
                "data_base64": b64 if kind in ("image", "pdf") else "",
                "text_content": text_val if kind == "text" else "",
            }
        )
        summary.append(
            {
                "name": name,
                "mime": mime,
                "kind": kind,
                "size_bytes": size_bytes,
                "est_tokens": est_tokens,
            }
        )
    return sanitized, summary, total_tokens


def classify_prompt_hybrid(
    conn: sqlite3.Connection,
    prompt_text: str,
    *,
    project_name: str = "",
    repo_name: str = "",
    settings_cfg: dict[str, Any] | None = None,
    use_llm_refiner: bool = False,
    manual_override: dict[str, Any] | None = None,
    attachments: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Approach D classifier: Layer A (structural + TF-IDF k-NN) -> optional Layer C LLM -> optional manual override."""
    text_for_local = str(prompt_text or "")
    if attachments:
        extra_bits: list[str] = []
        for a in attachments:
            if a.get("kind") == "text" and a.get("text_content"):
                extra_bits.append(str(a["text_content"])[:4000])
            elif a.get("name"):
                extra_bits.append(str(a["name"]))
        if extra_bits:
            text_for_local = (text_for_local + "\n" + "\n".join(extra_bits)).strip()
    feats = extract_simulation_features(text_for_local)
    similar = find_similar_historical_tasks(
        conn,
        prompt_text,
        repo_name=repo_name,
        project_name=project_name,
        category=str(feats["inferred_category"]),
        top_k=8,
    )

    category = str(feats["inferred_category"])
    archetype = str(feats["inferred_archetype"])
    scale = str(feats["complexity_scale"])
    rec_mode = str(feats["recommended_mode"])
    est_steps = float(feats["estimated_steps_heuristic"])
    subtasks: list[str] = []
    rationale = ""

    # Blend strong k-NN consensus into local classification
    strong_neighbors = [n for n in similar if float(n["similarity"]) >= 0.35]
    if len(strong_neighbors) >= 2:
        cat_votes: dict[str, float] = {}
        for nb in strong_neighbors:
            w = float(nb["similarity"]) * (1.2 if nb.get("refined_by_llm") else 1.0)
            c = str(nb["category"])
            cat_votes[c] = cat_votes.get(c, 0.0) + w
        top_cat, top_w = max(cat_votes.items(), key=lambda kv: kv[1])
        total_w = sum(cat_votes.values())
        if total_w > 0 and (top_w / total_w) >= 0.65 and top_cat in taxonomy.CANONICAL_CATEGORIES:
            category = top_cat

    local_category = category
    local_archetype = archetype
    local_scale = scale
    local_steps = est_steps
    local_calibrated_from_ai = 0

    classifier_mode = "local_hybrid"
    refiner_status = "disabled"
    refiner_error = ""
    refiner_provider = ""
    refiner_model = ""
    refiner_effort = ""
    refiner_latency_ms = 0.0

    llm_cfg: dict[str, Any] = {}
    if isinstance(settings_cfg, dict):
        pred_cfg = settings_cfg.get("predictor")
        if isinstance(pred_cfg, dict) and isinstance(pred_cfg.get("llmRefiner"), dict):
            llm_cfg = dict(pred_cfg["llmRefiner"])

    if not use_llm_refiner:
        ai_cal = _apply_ai_calibration_to_local(
            conn,
            prompt_hash=str(feats["prompt_hash"]),
            local_category=category,
            local_archetype=archetype,
            local_scale=scale,
            local_steps=est_steps,
            local_mode=rec_mode,
        )
        if ai_cal.get("applied"):
            category = str(ai_cal["category"])
            archetype = str(ai_cal["archetype"])
            scale = str(ai_cal["scale"])
            rec_mode = str(ai_cal["mode"])
            est_steps = float(ai_cal["steps"])
            if ai_cal.get("subtasks"):
                subtasks = list(ai_cal["subtasks"])
            if ai_cal.get("rationale"):
                rationale = str(ai_cal["rationale"])
            classifier_mode = str(ai_cal.get("classifier_mode") or "local_hybrid")
            local_calibrated_from_ai = int(ai_cal.get("samples_used") or 0)

    if use_llm_refiner:
        if not llm_cfg.get("enabled", False):
            refiner_status = "disabled"
            refiner_error = "Refinador LLM desativado nas configurações."
        else:
            # Lazy import so hooks/collect.py never loads urllib/llm_refiner
            from core import llm_refiner

            ref_res = llm_refiner.refine_prompt_classification(
                prompt_text,
                project_name=project_name or repo_name,
                local_baseline=feats,
                cfg=llm_cfg,
                attachments=attachments,
            )
            refiner_provider = str(ref_res.get("provider") or llm_cfg.get("provider") or "")
            refiner_model = str(ref_res.get("model") or llm_cfg.get("model") or "")
            refiner_effort = str(ref_res.get("reasoning_effort") or llm_cfg.get("reasoningEffort") or "auto")
            refiner_latency_ms = _safe_float(ref_res.get("latency_ms"), 0.0)
            if ref_res.get("ok") and isinstance(ref_res.get("classification"), dict):
                cls = ref_res["classification"]
                category = str(cls["category"])
                archetype = str(cls["archetype"])
                scale = str(cls["complexity_scale"])
                rec_mode = str(cls["recommended_mode"])
                est_steps = float(cls["estimated_steps"])
                subtasks = list(cls.get("subtasks") or [])
                rationale = str(cls.get("rationale") or "")
                classifier_mode = "llm_refined"
                refiner_status = "ok"
            else:
                refiner_status = "fallback"
                refiner_error = str(ref_res.get("error") or "Fallback para classificação local.")

    # Optional manual override (1-click UI override)
    if isinstance(manual_override, dict) and manual_override:
        ov_applied = False
        ov_cat = str(manual_override.get("category") or "").strip().lower()
        if ov_cat in taxonomy.CANONICAL_CATEGORIES:
            category = ov_cat
            ov_applied = True
        ov_arch = str(manual_override.get("archetype") or "").strip().lower()
        if ov_arch:
            archetype = ov_arch
            ov_applied = True
        ov_scale = str(manual_override.get("complexity_scale") or "").strip().upper()
        if ov_scale in _SCALE_MULTIPLIERS:
            scale = ov_scale
            ov_applied = True
        ov_mode = str(manual_override.get("execution_mode") or "").strip().lower()
        if ov_mode in _MODE_COST_MULTIPLIERS:
            rec_mode = ov_mode
            ov_applied = True
        if ov_applied:
            classifier_mode = "manual_override"

    cat_meta = taxonomy.category_meta(category)
    return {
        "prompt_hash": str(feats["prompt_hash"]),
        "classifier_mode": classifier_mode,
        "inferred_category": category,
        "category_label": str(cat_meta.get("label") or category),
        "inferred_archetype": archetype,
        "complexity_scale": scale,
        "recommended_mode": rec_mode,
        "estimated_steps": round(est_steps, 1),
        "subtasks": subtasks,
        "rationale": rationale,
        "features": feats,
        "similar_tasks": similar,
        "refiner_status": refiner_status,
        "refiner_error": refiner_error,
        "refiner_fallback_reason": refiner_error if refiner_status == "fallback" else "",
        "refiner_provider": refiner_provider,
        "refiner_model": refiner_model,
        "refiner_effort": refiner_effort,
        "refiner_latency_ms": round(refiner_latency_ms, 2),
        "local_baseline": {
            "category": local_category,
            "archetype": local_archetype,
            "scale": local_scale,
            "steps": round(local_steps, 1),
        },
        "local_calibrated_from_ai_count": local_calibrated_from_ai,
    }


def _apply_ai_calibration_to_local(
    conn: sqlite3.Connection,
    *,
    prompt_hash: str,
    local_category: str,
    local_archetype: str,
    local_scale: str,
    local_steps: float,
    local_mode: str,
) -> dict[str, Any]:
    """Closed-loop AI -> Local calibration: reuse exact AI memory or Empirical Bayes step/scale priors."""
    try:
        # 1. Exact prompt_hash memory (0ms, 0 tokens)
        if prompt_hash:
            exact = conn.execute(
                """
                SELECT ai_category, ai_archetype, ai_scale, ai_mode, ai_steps, subtasks_json, rationale
                FROM ai_prompt_analyses
                WHERE prompt_hash = ? AND status = 'ok' AND COALESCE(user_rating, 0) >= 0
                ORDER BY user_rating DESC, id DESC
                LIMIT 1
                """,
                (prompt_hash,),
            ).fetchone()
            if exact is not None and str(exact["ai_category"] or "") in taxonomy.CANONICAL_CATEGORIES:
                try:
                    subs = json.loads(str(exact["subtasks_json"] or "[]"))
                except (ValueError, TypeError):
                    subs = []
                return {
                    "applied": True,
                    "classifier_mode": "ai_memory",
                    "category": str(exact["ai_category"]),
                    "archetype": str(exact["ai_archetype"] or local_archetype),
                    "scale": str(exact["ai_scale"] or local_scale),
                    "mode": str(exact["ai_mode"] or local_mode),
                    "steps": float(exact["ai_steps"] or local_steps),
                    "subtasks": subs if isinstance(subs, list) else [],
                    "rationale": str(exact["rationale"] or ""),
                    "samples_used": 1,
                }

        # 2. Online Empirical Bayes calibration from past validated AI analyses in same local_category
        rows = conn.execute(
            """
            SELECT local_scale, local_steps, ai_scale, ai_steps, user_rating
            FROM ai_prompt_analyses
            WHERE local_category = ? AND status = 'ok' AND COALESCE(user_rating, 0) >= 0
            ORDER BY id DESC
            LIMIT 40
            """,
            (local_category,),
        ).fetchall()
        if len(rows) < 2:
            return {"applied": False}

        w_sum = 0.0
        ratio_sum = 0.0
        scale_votes: dict[str, float] = {}
        same_scale_w = 0.0
        for r in rows:
            w = 1.6 if int(r["user_rating"] or 0) > 0 else 1.0
            ls = max(1.0, float(r["local_steps"] or 4.0))
            as_ = max(1.0, float(r["ai_steps"] or ls))
            ratio = _clamp(as_ / ls, 0.5, 2.5)
            w_sum += w
            ratio_sum += w * ratio
            if str(r["local_scale"] or "") == local_scale:
                same_scale_w += w
                sc_ai = str(r["ai_scale"] or local_scale)
                scale_votes[sc_ai] = scale_votes.get(sc_ai, 0.0) + w

        k_shrink = 4.0
        shrunk_ratio = (ratio_sum + k_shrink * 1.0) / (w_sum + k_shrink)
        cal_steps = _clamp(local_steps * shrunk_ratio, 1.0, 35.0)
        cal_scale = local_scale
        if same_scale_w >= 3.0 and scale_votes:
            best_sc, best_w = max(scale_votes.items(), key=lambda kv: kv[1])
            if best_sc in _SCALE_MULTIPLIERS and (best_w / same_scale_w) >= 0.60:
                cal_scale = best_sc
        return {
            "applied": True,
            "classifier_mode": "local_ai_calibrated",
            "category": local_category,
            "archetype": local_archetype,
            "scale": cal_scale,
            "mode": local_mode,
            "steps": cal_steps,
            "samples_used": len(rows),
        }
    except sqlite3.OperationalError:
        return {"applied": False}


def record_ai_prompt_analysis(
    conn: sqlite3.Connection,
    *,
    cls: dict[str, Any],
    project_name: str,
    recommended_model_id: str,
    priority_profile: str,
) -> int | None:
    """Persist an AI prompt analysis (no raw prompt text) for history & local self-calibration."""
    try:
        db._ensure_predictive_tables(conn)
        lb = cls.get("local_baseline") if isinstance(cls.get("local_baseline"), dict) else {}
        status = str(cls.get("refiner_status") or "fallback")
        if status == "disabled":
            return None
        cur = conn.execute(
            """
            INSERT INTO ai_prompt_analyses(
                created_at, prompt_hash, project_name, provider, model, latency_ms,
                status, error_text, local_category, local_archetype, local_scale, local_steps,
                ai_category, ai_archetype, ai_scale, ai_mode, ai_steps, ai_confidence,
                subtasks_json, rationale, recommended_model_id, priority_profile, user_rating
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
            """,
            (
                _utc_now_iso(),
                str(cls.get("prompt_hash") or ""),
                str(project_name or ""),
                str(cls.get("refiner_provider") or ""),
                str(cls.get("refiner_model") or ""),
                float(cls.get("refiner_latency_ms") or 0.0),
                status,
                str(cls.get("refiner_error") or "")[:240],
                str(lb.get("category") or cls.get("inferred_category") or ""),
                str(lb.get("archetype") or cls.get("inferred_archetype") or ""),
                str(lb.get("scale") or "M"),
                float(lb.get("steps") or 4.0),
                str(cls.get("inferred_category") or ""),
                str(cls.get("inferred_archetype") or ""),
                str(cls.get("complexity_scale") or "M"),
                str(cls.get("recommended_mode") or "single"),
                float(cls.get("estimated_steps") or 4.0),
                0.85 if status == "ok" else 0.0,
                json.dumps(list(cls.get("subtasks") or [])[:6], ensure_ascii=False),
                str(cls.get("rationale") or "")[:400],
                str(recommended_model_id or ""),
                str(priority_profile or "balanced"),
            ),
        )
        conn.commit()
        return int(cur.lastrowid) if cur.lastrowid is not None else None
    except sqlite3.OperationalError:
        return None


def list_ai_prompt_analyses(conn: sqlite3.Connection, *, limit: int = 40) -> dict[str, Any]:
    """Return recent AI prompt analyses and calibration summary stats."""
    try:
        db._ensure_predictive_tables(conn)
        rows = conn.execute(
            """
            SELECT * FROM ai_prompt_analyses
            ORDER BY id DESC
            LIMIT ?
            """,
            (max(1, min(100, int(limit))),),
        ).fetchall()
        stats_row = conn.execute(
            """
            SELECT
                COUNT(*) AS total,
                SUM(CASE WHEN status = 'ok' THEN 1 ELSE 0 END) AS ok_count,
                SUM(CASE WHEN status = 'ok' AND COALESCE(user_rating, 0) >= 0 THEN 1 ELSE 0 END) AS calibrating_count,
                SUM(CASE WHEN user_rating = 1 THEN 1 ELSE 0 END) AS positive_count,
                SUM(CASE WHEN user_rating = -1 THEN 1 ELSE 0 END) AS negative_count,
                COUNT(DISTINCT CASE WHEN status = 'ok' AND COALESCE(user_rating, 0) >= 0 THEN local_category END) AS calibrated_categories
            FROM ai_prompt_analyses
            """
        ).fetchone()
    except sqlite3.OperationalError:
        return {"items": [], "stats": {"total": 0, "ok_count": 0, "calibrating_count": 0, "positive_count": 0, "negative_count": 0, "calibrated_categories": 0}}

    items: list[dict[str, Any]] = []
    for r in rows:
        try:
            subs = json.loads(str(r["subtasks_json"] or "[]"))
        except (ValueError, TypeError):
            subs = []
        items.append(
            {
                "id": int(r["id"]),
                "created_at": str(r["created_at"]),
                "prompt_hash": str(r["prompt_hash"]),
                "project_name": str(r["project_name"] or ""),
                "provider": str(r["provider"] or ""),
                "model": str(r["model"] or ""),
                "latency_ms": float(r["latency_ms"] or 0.0),
                "status": str(r["status"] or "ok"),
                "error_text": str(r["error_text"] or ""),
                "local_category": str(r["local_category"] or ""),
                "local_scale": str(r["local_scale"] or "M"),
                "local_steps": float(r["local_steps"] or 4.0),
                "ai_category": str(r["ai_category"] or ""),
                "ai_category_label": str(taxonomy.category_meta(str(r["ai_category"] or "")).get("label") or r["ai_category"] or ""),
                "ai_archetype": str(r["ai_archetype"] or ""),
                "ai_scale": str(r["ai_scale"] or "M"),
                "ai_mode": str(r["ai_mode"] or "single"),
                "ai_steps": float(r["ai_steps"] or 4.0),
                "subtasks": subs if isinstance(subs, list) else [],
                "rationale": str(r["rationale"] or ""),
                "recommended_model_id": str(r["recommended_model_id"] or ""),
                "priority_profile": str(r["priority_profile"] or "balanced"),
                "user_rating": int(r["user_rating"] or 0),
            }
        )
    st = {
        "total": int((stats_row["total"] if stats_row else 0) or 0),
        "ok_count": int((stats_row["ok_count"] if stats_row else 0) or 0),
        "calibrating_count": int((stats_row["calibrating_count"] if stats_row else 0) or 0),
        "positive_count": int((stats_row["positive_count"] if stats_row else 0) or 0),
        "negative_count": int((stats_row["negative_count"] if stats_row else 0) or 0),
        "calibrated_categories": int((stats_row["calibrated_categories"] if stats_row else 0) or 0),
    }
    return {"items": items, "stats": st}


def rate_ai_prompt_analysis(conn: sqlite3.Connection, analysis_id: int, rating: int) -> dict[str, Any]:
    """Set user_rating (-1, 0, 1) on a recorded AI prompt analysis."""
    val = 1 if int(rating) > 0 else (-1 if int(rating) < 0 else 0)
    db._ensure_predictive_tables(conn)
    conn.execute(
        "UPDATE ai_prompt_analyses SET user_rating = ? WHERE id = ?",
        (val, int(analysis_id)),
    )
    conn.commit()
    return {"ok": True, "id": int(analysis_id), "user_rating": val}


# ---------------------------------------------------------------------------
# Internal Quota & Historical Helpers
# ---------------------------------------------------------------------------


def _get_live_pool_windows(
    conn: sqlite3.Connection, account_id: str
) -> dict[str, dict[str, dict[str, Any]]]:
    """Return {pool: {'5h': window_dict, 'weekly': window_dict}} for account_id."""
    accs = accounts.list_accounts(conn)
    target_accs = [a for a in accs if str(a.get("id")) == account_id]
    if not target_accs:
        target_accs = [
            {
                "id": account_id,
                "label": account_id,
                "color_token": "#2A9D8F",
                "plan_tier": "pro",
                "is_active": 1,
            }
        ]
    statuses = quota.compute_live_quota_status(conn, target_accs)
    out: dict[str, dict[str, dict[str, Any]]] = {"gemini": {}, "claude_gpt": {}}
    if statuses:
        for w in statuses[0].get("windows", []):
            if isinstance(w, dict):
                p = str(w.get("pool") or "gemini")
                wt = str(w.get("window_type") or "5h")
                out.setdefault(p, {})[wt] = w
    return out


def _category_historical_stats(
    conn: sqlite3.Connection,
    category: str,
    repo_name: str = "",
) -> dict[str, Any]:
    """Compute empirical USD, steps, duration distributions for a category (optionally repo-boosted)."""
    try:
        rows = conn.execute(
            """
            SELECT
                t.usd_equivalent + t.subagent_usd_equivalent AS total_usd,
                t.quota_pct_delta,
                t.inference_calls,
                t.duration_sec,
                t.model_id,
                t.tier,
                COALESCE(NULLIF(s.repo_name, ''), NULLIF(t.project_name, ''), '') AS repo_name
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND t.ended_at IS NOT NULL
              AND (t.task_category = ? OR t.task_archetype = ?)
              AND (t.usd_equivalent + t.subagent_usd_equivalent) > 0
            ORDER BY COALESCE(t.ended_at, t.started_at) DESC
            LIMIT 120
            """,
            (category, taxonomy.category_meta(category).get("default_archetype", "code_edit")),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []

    shipped_cat = (priors.load_shipped_priors().get("category_priors") or {}).get(category)
    if not rows:
        if isinstance(shipped_cat, dict):
            return {
                "count": 0,
                "repo_count": 0,
                "usd_p50": _safe_float(shipped_cat.get("p50_cost_usd")),
                "usd_p85": _safe_float(shipped_cat.get("p90_cost_usd")),
                "steps_p50": 3.0,
                "steps_p85": 6.0,
                "dur_p50": _safe_float(shipped_cat.get("p50_duration_sec")),
                "from_shipped_prior": True,
            }
        return {"count": 0, "usd_p50": 0.0, "usd_p85": 0.0, "steps_p50": 0.0, "steps_p85": 0.0, "dur_p50": 0.0}

    usds = [_safe_float(r["total_usd"]) for r in rows]
    steps = [max(1.0, _safe_float(r["inference_calls"], 1.0)) for r in rows]
    durs = [max(5.0, _safe_float(r["duration_sec"], 30.0)) for r in rows]

    # If repo has >= 3 matching rows, blend 60% repo + 40% global
    target_repo = _strip_accents_lower(repo_name)
    if target_repo:
        repo_rows = [
            r for r in rows if target_repo in _strip_accents_lower(str(r["repo_name"] or ""))
        ]
        if len(repo_rows) >= 3:
            r_usds = [_safe_float(r["total_usd"]) for r in repo_rows]
            r_steps = [max(1.0, _safe_float(r["inference_calls"], 1.0)) for r in repo_rows]
            r_durs = [max(5.0, _safe_float(r["duration_sec"], 30.0)) for r in repo_rows]
            return {
                "count": len(rows),
                "repo_count": len(repo_rows),
                "usd_p50": 0.6 * _percentile(r_usds, 50) + 0.4 * _percentile(usds, 50),
                "usd_p85": 0.6 * _percentile(r_usds, 85) + 0.4 * _percentile(usds, 85),
                "steps_p50": 0.6 * _percentile(r_steps, 50) + 0.4 * _percentile(steps, 50),
                "steps_p85": 0.6 * _percentile(r_steps, 85) + 0.4 * _percentile(steps, 85),
                "dur_p50": 0.6 * _percentile(r_durs, 50) + 0.4 * _percentile(durs, 50),
            }

    usd_p50 = _percentile(usds, 50)
    usd_p85 = _percentile(usds, 85)
    steps_p50 = _percentile(steps, 50)
    steps_p85 = _percentile(steps, 85)
    dur_p50 = _percentile(durs, 50)

    if len(rows) < 5 and isinstance(shipped_cat, dict):
        w_local = len(rows) / 5.0
        w_prior = 1.0 - w_local
        usd_p50 = w_local * usd_p50 + w_prior * _safe_float(shipped_cat.get("p50_cost_usd"), usd_p50)
        usd_p85 = w_local * usd_p85 + w_prior * _safe_float(shipped_cat.get("p90_cost_usd"), usd_p85)
        dur_p50 = w_local * dur_p50 + w_prior * _safe_float(shipped_cat.get("p50_duration_sec"), dur_p50)

    return {
        "count": len(rows),
        "repo_count": 0,
        "usd_p50": usd_p50,
        "usd_p85": usd_p85,
        "steps_p50": steps_p50,
        "steps_p85": steps_p85,
        "dur_p50": dur_p50,
    }


_HIGH_REASONING_CATEGORIES: frozenset[str] = frozenset(
    {"planning", "architecture", "refactor", "debugging", "security", "performance"}
)


def _complexity_success_delta(
    tier: str,
    effort: str,
    scale: str | None,
    category: str,
    estimated_steps: float | None = None,
) -> float:
    """Small Model Retry Tax: penalize lightweight tiers on large/high-reasoning tasks."""
    if not scale:
        return 0.0
    sc = str(scale).strip().upper()
    t = str(tier or "T2").strip().upper()
    eff = str(effort or "").strip().lower()
    is_complex_cat = str(category or "").strip().lower() in _HIGH_REASONING_CATEGORIES
    steps = float(estimated_steps or 4.0)
    many_steps = steps >= 10.0

    if t == "T4":
        base = {"S": 0.0, "M": -10.0, "L": -22.0, "XL": -30.0}.get(sc, -10.0)
        return base - (4.0 if is_complex_cat and sc != "S" else 0.0)
    if t == "T3":
        base = {"S": 2.0, "M": -4.0, "L": -14.0, "XL": -22.0}.get(sc, -4.0)
        if sc in ("M", "L", "XL") and is_complex_cat:
            base -= 4.0
        if sc in ("L", "XL") and many_steps:
            base -= 2.0
        return base
    if t == "T2":
        base = {"S": 0.0, "M": 1.0, "L": -1.5, "XL": -4.0}.get(sc, 0.0)
        if eff == "low" and sc in ("L", "XL") and (is_complex_cat or many_steps):
            base -= 3.0
        return base
    if t == "T1":
        base = {"S": 0.0, "M": 1.0, "L": 2.5, "XL": 3.5}.get(sc, 0.0)
        if is_complex_cat and sc in ("L", "XL"):
            base += 1.5
        return base
    return 0.0


def _model_success_posterior(
    conn: sqlite3.Connection,
    category: str,
    context_bucket: str,
    model_id: str,
    tier: str,
    *,
    scale: str | None = None,
    effort: str = "",
    estimated_steps: float | None = None,
    context_tokens: int = 0,
) -> float:
    """Empirical Bayes posterior success probability anchored on _TIER_PRIOR_SUCCESS.

    Bandit rows start with an uninformative Beta(1, 1) prior, so raw alpha/(alpha+beta)
    would penalize a low-sample T1 model with 2/2 successes down to ~73%. Subtracting the
    uninformative prior (alpha-1, beta-1) and shrinking toward the tier prior with k=6
    keeps small-sample T1 models accurate while still flagging genuine rework risks.
    """
    prior_pct = _TIER_PRIOR_SUCCESS.get(tier, 78.0)
    delta = _complexity_success_delta(tier, effort, scale, category, estimated_steps)

    # Horizon Cliff Gate (LiveBench 2.0 / SWE-sweep): Hydrogen excels on bounded S/M
    # coding execution, but degrades sharply on planning, dense debugging, security audits,
    # large/long horizons (scale L/XL or >=8 steps), or high context (>=100k).
    horizon_delta = 0.0
    if "hydrogen" in str(model_id or "").strip().lower():
        if category in ("plan_design", "debug_fix", "security_audit"):
            horizon_delta -= 12.0 if tier == "T3" else 8.0
        if (
            scale in ("L", "XL")
            or (estimated_steps is not None and float(estimated_steps) >= 8.0)
            or int(context_tokens or 0) >= 100_000
            or context_bucket in ("high", "100k_150k", "gt_150k")
        ):
            horizon_delta -= 7.0 if tier == "T3" else 5.0
        horizon_delta = max(-16.0, horizon_delta)

    effective_delta = delta + horizon_delta
    p0 = _clamp((prior_pct + effective_delta) / 100.0, 0.25, 0.98)
    k_prior = 6.0
    try:
        row = conn.execute(
            """
            SELECT alpha, beta, n_samples
            FROM bandit_hierarchy_state
            WHERE scope_key = ? AND context_bucket IN (?, 'all') AND model_id = ?
            ORDER BY CASE WHEN context_bucket = ? THEN 0 ELSE 1 END, n_samples DESC
            LIMIT 1
            """,
            (category, context_bucket, model_id, context_bucket),
        ).fetchone()
        if row is not None and int(row["n_samples"] or 0) > 0:
            n_samp = int(row["n_samples"] or 0)
            a = max(0.5, _safe_float(row["alpha"], 1.0))
            b = max(0.5, _safe_float(row["beta"], 1.0))
            if n_samp >= 10:
                raw_pct = (a / (a + b)) * 100.0
                return round(_clamp(raw_pct + effective_delta, 10.0, 99.0), 1)
            s_obs = max(0.0, a - 1.0)
            f_obs = max(0.0, b - 1.0)
            post = (s_obs + k_prior * p0) / (s_obs + f_obs + k_prior)
            return round(_clamp(post * 100.0, 15.0, 99.0), 1)
    except sqlite3.OperationalError:
        pass
    return round(_clamp(prior_pct + effective_delta, 15.0, 99.0), 1)


_EFFORT_OUTPUT_MULTIPLIERS: dict[str, float] = {
    "low": 0.72,
    "medium": 1.0,
    "high": 1.32,
    "xhigh": 1.68,
    "max": 1.80,
}


def _prior_usd_for_spec(
    spec: pricing.ModelSpec,
    category: str,
    scale: str,
    context_tokens: int,
) -> tuple[float, float]:
    """Compute cold-start USD and duration prior from model_catalog pricing + category token profile."""
    cold_in, cached_in, out_tok, base_dur = _CATEGORY_TOKEN_PRIORS.get(
        category, _CATEGORY_TOKEN_PRIORS["backend_logic"]
    )
    scale_mult = _SCALE_MULTIPLIERS.get(scale, 1.0)
    effort_mult = _EFFORT_OUTPUT_MULTIPLIERS.get(str(spec.effort or "").strip().lower(), 1.0)
    # Context inflation: larger active context adds cached prefill tokens per step
    ctx = max(0, int(context_tokens))
    extra_cached = max(0, ctx - 30_000) * 3.0
    usd = pricing.compute_cost_usd(
        spec,
        int(cold_in * scale_mult),
        int((cached_in + extra_cached) * scale_mult),
        int(out_tok * scale_mult * effort_mult),
    )
    if usd <= 0.0:
        # Fallback if model has 0 pricing in matrix
        usd = 0.08 * scale_mult * effort_mult
    dur = base_dur * (0.65 + 0.35 * scale_mult) * (0.85 + 0.15 * effort_mult)
    return usd, dur


# ---------------------------------------------------------------------------
# Front 2 — Pre-Flight Simulator (Prompt / Batch / +N Concurrent Chats)
# ---------------------------------------------------------------------------


def compute_conformal_multipliers(
    conn: sqlite3.Connection,
    category: str = "",
    *,
    window: int = 80,
) -> dict[str, Any]:
    """Finite-sample Conformalized Quantile Regression (CQR) multipliers over log-residuals."""
    prior = {
        "mult_p50": 1.0,
        "mult_p85": 1.45,
        "mult_p95": 1.95,
        "sample_count": 0,
        "method": "prior",
    }
    rows: list[sqlite3.Row] = []
    try:
        if category:
            rows = conn.execute(
                """
                SELECT pred_usd_p50, actual_usd
                FROM prediction_runs
                WHERE resolved_at IS NOT NULL
                  AND pred_usd_p50 > 0.001
                  AND actual_usd > 0.0001
                  AND inferred_category = ?
                ORDER BY resolved_at DESC, id DESC
                LIMIT ?
                """,
                (category, int(window)),
            ).fetchall()
        if len(rows) < 12:
            rows = conn.execute(
                """
                SELECT pred_usd_p50, actual_usd
                FROM prediction_runs
                WHERE resolved_at IS NOT NULL
                  AND pred_usd_p50 > 0.001
                  AND actual_usd > 0.0001
                ORDER BY resolved_at DESC, id DESC
                LIMIT ?
                """,
                (int(window),),
            ).fetchall()
    except sqlite3.OperationalError:
        return prior

    n = len(rows)
    if n < 12:
        prior["sample_count"] = n
        return prior

    log_res = sorted(
        math.log(max(1e-6, float(r["actual_usd"])) / max(1e-6, float(r["pred_usd_p50"])))
        for r in rows
    )

    def _cqr_q(alpha: float) -> float:
        idx = int(math.ceil(alpha * (n + 1))) - 1
        idx = max(0, min(n - 1, idx))
        return math.exp(log_res[idx])

    m50 = _clamp(_cqr_q(0.50), 0.35, 2.5)
    m85 = max(m50 * 1.05, _clamp(_cqr_q(0.85), 0.45, 3.5))
    m95 = max(m85 * 1.05, _clamp(_cqr_q(0.95), 0.55, 5.0))
    return {
        "mult_p50": round(m50, 4),
        "mult_p85": round(m85, 4),
        "mult_p95": round(m95, 4),
        "sample_count": n,
        "method": "cqr",
    }


def compute_circadian_hourly_profile(
    conn: sqlite3.Connection,
    account_id: str | None = None,
    *,
    days: int = 30,
) -> dict[str, Any]:
    """Compute expected quota burn per UTC-3 hour bucket (0..23) and peak hours from last N days."""
    tz_brt = timezone(timedelta(hours=-3))
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    buckets = [0.0] * 24
    seen_days: set[str] = set()
    try:
        params: list[Any] = [cutoff]
        acc_clause = ""
        if account_id:
            acc_clause = "AND account_id = ?"
            params.append(account_id)
        rows = conn.execute(
            f"""
            SELECT started_at, COALESCE(usd_equivalent, 0.0) AS usd
            FROM tasks
            WHERE started_at >= ?
              {acc_clause}
            """,
            params,
        ).fetchall()
        for r in rows:
            dt = _parse_iso(str(r["started_at"] or ""))
            if dt is None:
                continue
            local_dt = dt.astimezone(tz_brt)
            buckets[local_dt.hour] += max(0.0, float(r["usd"] or 0.0))
            seen_days.add(local_dt.strftime("%Y-%m-%d"))
    except sqlite3.OperationalError:
        pass

    n_days = max(1, len(seen_days))
    hourly_avg = [round(v / n_days, 4) for v in buckets]
    total_avg = sum(hourly_avg)
    if total_avg > 0.001:
        hourly_weights = [round((v / total_avg) * 24.0, 3) for v in hourly_avg]
        avg_w = 1.0
        peak_hours = [h for h, w in enumerate(hourly_weights) if w >= avg_w * 1.4]
    else:
        hourly_weights = [1.0] * 24
        peak_hours = []
    return {
        "hourly_burn_usd": hourly_avg,
        "hourly_weights": hourly_weights,
        "peak_hours": peak_hours,
        "sample_days": len(seen_days),
        "timezone": "UTC-3",
    }


def simulate_prompt(
    conn: sqlite3.Connection,
    matrix: dict[str, Any],
    *,
    prompt_text: str,
    account_id: str = "acc-1",
    project_name: str = "",
    repo_name: str = "",
    context_tokens: int = 0,
    execution_mode: str = "auto",
    current_model_id: str = "",
    use_llm_refiner: bool = False,
    manual_override: dict[str, Any] | None = None,
    attachments: list[dict[str, Any]] | None = None,
    settings_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pre-flight simulator comparing active non-dominated models and execution modes with quota impact."""
    sanitized_atts, att_summary, att_est_tokens = sanitize_simulation_attachments(attachments)
    effective_context_tokens = int(context_tokens or 0) + int(att_est_tokens or 0)
    cls = classify_prompt_hybrid(
        conn,
        prompt_text,
        project_name=project_name,
        repo_name=repo_name,
        settings_cfg=settings_cfg,
        use_llm_refiner=use_llm_refiner,
        manual_override=manual_override,
        attachments=sanitized_atts,
    )
    category = str(cls["inferred_category"])
    scale = str(cls["complexity_scale"])
    eff_mode = (
        str(cls["recommended_mode"])
        if execution_mode == "auto" or execution_mode not in _MODE_COST_MULTIPLIERS
        else execution_mode
    )
    similar = list(cls["similar_tasks"])
    hist = _category_historical_stats(conn, category, repo_name=repo_name or project_name)
    hist_count = int(hist["count"])

    live_windows = _get_live_pool_windows(conn, account_id)
    any_calibrated = any(
        bool(live_windows.get(p, {}).get("5h", {}).get("calibrated"))
        for p in ("gemini", "claude_gpt")
    )

    # Confidence calculation (Review Focus #1: cold-start <3 tasks or uncalibrated => confidence <= 0.35)
    if hist_count < 3 and len(similar) < 3:
        confidence = 0.22 + 0.04 * min(3, hist_count + len(similar))
        if not any_calibrated:
            confidence = min(confidence, 0.28)
        else:
            confidence = min(confidence, 0.35)
    else:
        base_conf = 0.42 + min(0.32, math.log1p(hist_count) * 0.09)
        if len(similar) >= 2:
            base_conf += min(0.14, float(similar[0]["similarity"]) * 0.16)
        if cls["classifier_mode"] == "llm_refined":
            base_conf += 0.08
        if not any_calibrated:
            base_conf = min(base_conf, 0.35)
        confidence = _clamp(base_conf, 0.15, 0.94)
    confidence = round(confidence, 2)

    # Empirical cost/steps adjustment ratio vs reference T2 prior
    eligible = bandit._active_eligible_models(matrix)
    if not eligible:
        # Fallback if matrix is minimal
        default_spec = pricing.resolve_model("gemini-4-neon-medium", matrix)
        eligible = {default_spec.model_id: default_spec}

    ref_spec = next(
        (s for s in eligible.values() if s.tier == "T2" and s.pool == "gemini"),
        next(iter(eligible.values())),
    )
    ref_prior_usd, _ = _prior_usd_for_spec(ref_spec, category, scale, effective_context_tokens)

    # Blend k-NN & historical observations to calibrate empirical scale factor
    emp_usds: list[float] = []
    emp_steps: list[float] = []
    emp_durs: list[float] = []
    for nb in similar[:5]:
        if float(nb["usd_equivalent"]) > 0:
            emp_usds.append(float(nb["usd_equivalent"]))
        emp_steps.append(float(nb["inference_calls"]))
        if float(nb["duration_sec"]) > 0:
            emp_durs.append(float(nb["duration_sec"]))

    if hist_count >= 3 and hist["usd_p50"] > 0:
        emp_usd_p50 = (
            0.55 * _percentile(emp_usds, 50) + 0.45 * float(hist["usd_p50"])
            if emp_usds
            else float(hist["usd_p50"])
        )
        emp_spread = max(1.25, min(2.4, float(hist["usd_p85"]) / max(0.005, float(hist["usd_p50"]))))
    elif emp_usds:
        emp_usd_p50 = _percentile(emp_usds, 50)
        emp_spread = 1.45
    else:
        emp_usd_p50 = ref_prior_usd
        emp_spread = 1.55

    emp_ratio = _clamp(emp_usd_p50 / max(0.005, ref_prior_usd), 0.45, 2.8)
    blend_w = _clamp((hist_count + len(similar)) / 10.0, 0.0, 0.75)

    base_steps = float(cls["estimated_steps"])
    if hist_count >= 3 and hist["steps_p50"] > 0:
        base_steps = (1.0 - blend_w) * base_steps + blend_w * float(hist["steps_p50"])
    elif emp_steps:
        base_steps = 0.6 * base_steps + 0.4 * _percentile(emp_steps, 50)

    ctx_bucket = bandit.context_bucket_for_tokens(effective_context_tokens)
    mode_cost_mult = _MODE_COST_MULTIPLIERS.get(eff_mode, 1.0)
    mode_speed_mult = _MODE_SPEED_MULTIPLIERS.get(eff_mode, 1.0)

    tier_order = {"T1": 1, "T2": 2, "T3": 3, "T4": 4, "unknown": 5}
    sorted_specs = sorted(
        eligible.values(),
        key=lambda s: (tier_order.get(s.tier, 5), 0 if s.pool == "gemini" else 1, s.input_per_1m),
    )

    cqr = compute_conformal_multipliers(conn, category)
    cqr_m50 = float(cqr["mult_p50"])
    cqr_m85 = float(cqr["mult_p85"])
    cqr_m95 = float(cqr["mult_p95"])

    model_rows: list[dict[str, Any]] = []
    for spec in sorted_specs:
        prior_usd, prior_dur = _prior_usd_for_spec(spec, category, scale, effective_context_tokens)
        raw_usd_p50 = prior_usd * ((1.0 - blend_w) + blend_w * emp_ratio) * mode_cost_mult
        raw_usd_p50 = max(0.001, _safe_float(raw_usd_p50, 0.05))
        if cqr["method"] == "cqr":
            usd_p50 = max(0.001, raw_usd_p50 * cqr_m50)
            usd_p85 = max(usd_p50 * 1.05, raw_usd_p50 * cqr_m85)
            usd_p95 = max(usd_p85 * 1.05, raw_usd_p50 * cqr_m95)
        else:
            usd_p50 = raw_usd_p50
            usd_p85 = usd_p50 * emp_spread
            sigma_usd = max(0.001, (usd_p85 - usd_p50) / _Z_85)
            usd_p95 = usd_p50 + _Z_95 * sigma_usd

        q50 = quota.estimate_task_quota_deltas(
            conn, account_id, spec.pool, usd_p50, model_id=spec.model_id, context_tokens=effective_context_tokens
        )
        q85 = quota.estimate_task_quota_deltas(
            conn, account_id, spec.pool, usd_p85, model_id=spec.model_id, context_tokens=effective_context_tokens
        )
        quota_5h_p50 = _safe_float(q50.get("pct_5h"), 0.0)
        quota_5h_p85 = max(quota_5h_p50, _safe_float(q85.get("pct_5h"), quota_5h_p50 * emp_spread))
        quota_weekly_p50 = _safe_float(q50.get("pct_weekly"), 0.0)

        w5 = live_windows.get(spec.pool, {}).get("5h", {})
        rem_5h = w5.get("estimated_remaining_pct")
        rem_after_p50: float | None = None
        rem_after_p85: float | None = None
        if rem_5h is not None:
            rem_f = _safe_float(rem_5h, 100.0)
            rem_after_p50 = round(max(0.0, rem_f - quota_5h_p50), 1)
            rem_after_p85 = round(max(0.0, rem_f - quota_5h_p85), 1)
            if rem_f - quota_5h_p50 <= 0.0 or (rem_f - quota_5h_p85 <= 0.0 and quota_5h_p85 >= 10.0):
                viability = "breach"
            elif rem_after_p85 <= 12.0 or rem_after_p50 <= 18.0:
                viability = "tight"
            else:
                viability = "safe"
        else:
            viability = "breach" if quota_5h_p85 >= 85.0 else ("tight" if quota_5h_p85 >= 45.0 else "safe")

        success_pct = _model_success_posterior(
            conn,
            category,
            ctx_bucket,
            spec.model_id,
            spec.tier,
            scale=scale,
            effort=spec.effort,
            estimated_steps=base_steps,
            context_tokens=effective_context_tokens,
        )
        dur_p50 = max(8.0, prior_dur * mode_speed_mult * (1.15 if spec.tier == "T1" else (0.75 if spec.tier == "T3" else 1.0)))

        model_rows.append(
            {
                "model_id": spec.model_id,
                "display_name": spec.display_name,
                "tier": spec.tier,
                "pool": spec.pool,
                "usd_p50": round(usd_p50, 4),
                "usd_p85": round(usd_p85, 4),
                "usd_p95": round(usd_p95, 4),
                "quota_5h_p50": round(quota_5h_p50, 2),
                "quota_5h_p85": round(quota_5h_p85, 2),
                "quota_weekly_p50": round(quota_weekly_p50, 2),
                "steps_p50": round(max(1.0, base_steps), 1),
                "duration_sec_p50": round(dur_p50, 1),
                "predicted_success_pct": success_pct,
                "remaining_5h_after_p50": rem_after_p50,
                "remaining_5h_after_p85": rem_after_p85,
                "viability": viability,
                "quota_source": str(q50.get("source") or "fallback"),
            }
        )

    # Pick recommended model using Cost-per-Resolved-Task utility honoring lambdaProfile & poolPreference
    cfg = settings_cfg if isinstance(settings_cfg, dict) else {}
    pool_pref = str(cfg.get("poolPreference") or "gemini_first").strip().lower()
    raw_profile = str(cfg.get("lambdaProfile") or "auto").strip().lower()
    speed_weight = 0.0
    auto_summary = ""

    if raw_profile == "auto":
        priority_profile = "auto"
        cost_weight = 0.24
        speed_weight = 0.05
        min_safe_acc = 81.0
        auto_reasons: list[str] = []

        # 1) Task complexity & category stakes
        if scale == "XL":
            cost_weight -= 0.10
            speed_weight = 0.02
            min_safe_acc = 86.0
            auto_reasons.append("tarefa muito complexa")
        elif scale == "L" or (category in ("plan_design", "debug_fix") and base_steps >= 8.0):
            cost_weight -= 0.06
            speed_weight = 0.03
            min_safe_acc = 84.0
            auto_reasons.append("alta complexidade")
        elif scale == "S" and category != "plan_design":
            cost_weight += 0.14
            speed_weight = 0.08
            min_safe_acc = 78.0
            auto_reasons.append("tarefa simples")
        else:
            auto_reasons.append("complexidade moderada")

        # 2) Chat context load (heavier context increases rot/retry risk on weaker models)
        if context_tokens >= 140_000:
            cost_weight -= 0.05
            min_safe_acc = max(min_safe_acc, 84.0)
            auto_reasons.append("chat cheio")

        # 3) Live quota headroom (lean frugal when quota is tight, allow precision when comfortable)
        pref_pool = "gemini" if pool_pref == "gemini_first" else "claude_gpt"
        pool_win = live_windows.get(pref_pool) or {}
        rem_candidates: list[float] = []
        for wk in ("5h", "weekly"):
            w_info = pool_win.get(wk) if isinstance(pool_win, dict) else None
            if isinstance(w_info, dict) and w_info.get("calibrated") and w_info.get("estimated_remaining_pct") is not None:
                rem_candidates.append(_safe_float(w_info.get("estimated_remaining_pct"), 100.0))
        if rem_candidates:
            min_rem = min(rem_candidates)
            if min_rem <= 20.0:
                cost_weight += 0.18
                auto_reasons.append(f"cota apertada ({min_rem:.0f}%)")
            elif min_rem <= 45.0:
                cost_weight += 0.06
                auto_reasons.append(f"cota moderada ({min_rem:.0f}%)")
            elif min_rem >= 75.0:
                cost_weight -= 0.04
                auto_reasons.append(f"cota com folga ({min_rem:.0f}%)")

        cost_weight = max(0.10, min(0.55, cost_weight))
        auto_summary = "Auto balanceou preço, acerto e velocidade (" + " · ".join(auto_reasons) + ")"
    elif raw_profile in ("frugal", "economic"):
        priority_profile = "frugal"
        cost_weight = 0.55
        min_safe_acc = 78.0
    elif raw_profile in ("quality", "max_quality"):
        priority_profile = "quality"
        cost_weight = 0.06
        min_safe_acc = 85.0
    else:
        priority_profile = "balanced"
        cost_weight = 0.22
        min_safe_acc = 80.0

    pool_candidates = (
        [m for m in model_rows if m["pool"] == "gemini" and m["viability"] != "breach"]
        if pool_pref == "gemini_first"
        else [m for m in model_rows if m["viability"] != "breach"]
    )
    if not pool_candidates:
        pool_candidates = [m for m in model_rows if m["viability"] != "breach"] or model_rows

    reliable_candidates = [m for m in pool_candidates if float(m["predicted_success_pct"]) >= min_safe_acc]
    scoring_pool = reliable_candidates or pool_candidates

    # Expected quota cost to succeed (Cost per Resolved Task with scale-aware retry tax)
    retry_tax_mult = {"S": 1.0, "M": 1.25, "L": 1.6, "XL": 2.0}.get(scale, 1.25)

    def _expected_cost(m: dict[str, Any]) -> float:
        p_ok = max(0.35, float(m["predicted_success_pct"]) / 100.0)
        base_q = max(0.05, float(m["quota_5h_p50"]))
        return base_q * (1.0 + ((1.0 - p_ok) / p_ok) * retry_tax_mult)

    max_exp_cost = max((_expected_cost(m) for m in scoring_pool), default=1.0)
    min_exp_cost = min((_expected_cost(m) for m in scoring_pool), default=0.1)
    cost_span = max(0.1, max_exp_cost - min_exp_cost)
    max_dur = max((float(m["duration_sec_p50"]) for m in scoring_pool), default=60.0)
    min_dur = min((float(m["duration_sec_p50"]) for m in scoring_pool), default=10.0)
    dur_span = max(5.0, max_dur - min_dur)

    def _utility(m: dict[str, Any]) -> float:
        acc_pct = float(m["predicted_success_pct"])
        acc_norm = acc_pct / 100.0
        cost_norm = (_expected_cost(m) - min_exp_cost) / cost_span
        score = acc_norm - cost_weight * cost_norm
        if priority_profile == "auto":
            speed_norm = (float(m["duration_sec_p50"]) - min_dur) / dur_span
            score -= speed_weight * speed_norm
            if acc_pct < min_safe_acc:
                score -= ((min_safe_acc - acc_pct) / 100.0) * 0.6
            rem_after = m.get("remaining_5h_after_p50")
            if rem_after is not None and float(rem_after) < 15.0:
                score -= 0.08
        return score

    recommended = max(scoring_pool, key=_utility)
    for m in model_rows:
        m["recommended"] = (m["model_id"] == recommended["model_id"])
        m["expected_quota_to_resolve_5h"] = round(_expected_cost(m), 2)

    # Execution mode comparison anchored on the recommended model
    rec_base_usd_p50 = float(recommended["usd_p50"]) / max(0.1, mode_cost_mult)
    rec_base_usd_p85 = float(recommended["usd_p85"]) / max(0.1, mode_cost_mult)
    rec_base_dur = float(recommended["duration_sec_p50"]) / max(0.1, mode_speed_mult)
    rec_pool = str(recommended["pool"])
    rec_model_id = str(recommended["model_id"])
    mode_rows: list[dict[str, Any]] = []
    for mode_key in ("single", "subagent", "orchestrator", "swarm"):
        cm = _MODE_COST_MULTIPLIERS[mode_key]
        sm = _MODE_SPEED_MULTIPLIERS[mode_key]
        m_usd_50 = rec_base_usd_p50 * cm
        m_usd_85 = rec_base_usd_p85 * cm
        mq50 = quota.estimate_task_quota_deltas(conn, account_id, rec_pool, m_usd_50, model_id=rec_model_id)
        mq85 = quota.estimate_task_quota_deltas(conn, account_id, rec_pool, m_usd_85, model_id=rec_model_id)
        mode_rows.append(
            {
                "mode": mode_key,
                "recommended": mode_key == eff_mode,
                "usd_p50": round(m_usd_50, 4),
                "usd_p85": round(m_usd_85, 4),
                "quota_5h_p50": round(_safe_float(mq50.get("pct_5h")), 2),
                "quota_5h_p85": round(_safe_float(mq85.get("pct_5h")), 2),
                "duration_sec_p50": round(max(8.0, rec_base_dur * sm), 1),
                "suitable": not (mode_key == "swarm" and scale in ("S", "M")),
            }
        )

    # KV-cache break-even when context >= 15k and current_model_id provided
    kv_breakeven: dict[str, Any] | None = None
    if context_tokens >= 15_000 and current_model_id:
        curr_spec = pricing.resolve_model(current_model_id, matrix)
        rec_spec = pricing.resolve_model(str(recommended["model_id"]), matrix)
        if curr_spec.model_id != rec_spec.model_id:
            curr_row = next((m for m in model_rows if m["model_id"] == curr_spec.model_id), None)
            curr_unit = float(curr_row["usd_p50"]) / max(1.0, base_steps) if curr_row else 0.0
            rec_unit = float(recommended["usd_p50"]) / max(1.0, base_steps)
            kv_breakeven = intent.compute_kv_cache_breakeven(
                context_tokens,
                curr_spec,
                rec_spec,
                curr_unit,
                rec_unit,
                remaining_steps=max(1, int(round(base_steps))),
            )

    quota_context = {
        p: {
            "calibrated": bool(live_windows.get(p, {}).get("5h", {}).get("calibrated")),
            "remaining_5h_pct": live_windows.get(p, {}).get("5h", {}).get("estimated_remaining_pct"),
            "remaining_weekly_pct": live_windows.get(p, {}).get("weekly", {}).get("estimated_remaining_pct"),
        }
        for p in ("gemini", "claude_gpt")
    }

    analysis_id = None
    if use_llm_refiner:
        analysis_id = record_ai_prompt_analysis(
            conn,
            cls=cls,
            project_name=project_name or repo_name,
            recommended_model_id=str(recommended["model_id"]),
            priority_profile=priority_profile,
        )

    return {
        "classification": {k: v for k, v in cls.items() if k != "similar_tasks"},
        "similar_tasks": similar,
        "priority_profile": priority_profile,
        "auto_summary": auto_summary,
        "analysis_id": analysis_id,
        "recommended_model_id": str(recommended["model_id"]),
        "recommended_model_name": str(recommended["display_name"]),
        "recommended_mode": eff_mode,
        "confidence": confidence,
        "calibrated": any_calibrated,
        "historical_sample_count": hist_count,
        "models": model_rows,
        "modes": mode_rows,
        "quota_context": quota_context,
        "kv_breakeven": kv_breakeven,
        "attachments_summary": att_summary,
        "attachments_est_tokens": att_est_tokens,
        "refiner_status": str(cls["refiner_status"]),
        "refiner_error": str(cls["refiner_error"]),
    }


def simulate_batch(
    conn: sqlite3.Connection,
    matrix: dict[str, Any],
    *,
    prompts: list[str],
    account_id: str = "acc-1",
    project_name: str = "",
    repo_name: str = "",
    context_tokens: int = 0,
    settings_cfg: dict[str, Any] | None = None,
    use_llm_refiner: bool = False,
) -> dict[str, Any]:
    """Simulate a batch/block of prompts combining P85 via variance sum (not naive P85 sum)."""
    clean_prompts = [str(p or "").strip() for p in prompts if str(p or "").strip()]
    if not clean_prompts:
        return {
            "count": 0,
            "items": [],
            "totals": {
                "usd_p50": 0.0,
                "usd_p85": 0.0,
                "usd_p95": 0.0,
                "naive_usd_p85_sum": 0.0,
                "quota_5h_p50": 0.0,
                "quota_5h_p85": 0.0,
                "quota_5h_p95": 0.0,
                "naive_quota_5h_p85_sum": 0.0,
                "duration_sec_p50": 0.0,
            },
            "pool_split_suggestion": [],
        }

    items: list[dict[str, Any]] = []
    sum_usd_50 = 0.0
    var_usd = 0.0
    naive_usd_85 = 0.0
    sum_q_50 = 0.0
    var_q = 0.0
    naive_q_85 = 0.0
    sum_dur = 0.0
    by_pool: dict[str, float] = {"gemini": 0.0, "claude_gpt": 0.0}

    for idx, p_text in enumerate(clean_prompts, start=1):
        sim = simulate_prompt(
            conn,
            matrix,
            prompt_text=p_text,
            account_id=account_id,
            project_name=project_name,
            repo_name=repo_name,
            context_tokens=context_tokens,
            settings_cfg=settings_cfg,
            use_llm_refiner=use_llm_refiner,
        )
        rec_id = str(sim["recommended_model_id"])
        rec_row = next((m for m in sim["models"] if m["model_id"] == rec_id), sim["models"][0])
        u50 = _safe_float(rec_row["usd_p50"])
        u85 = max(u50, _safe_float(rec_row["usd_p85"]))
        q50 = _safe_float(rec_row["quota_5h_p50"])
        q85 = max(q50, _safe_float(rec_row["quota_5h_p85"]))
        dur = _safe_float(rec_row["duration_sec_p50"])
        pool = str(rec_row["pool"])

        sigma_u = max(0.0, (u85 - u50) / _Z_85)
        sigma_q = max(0.0, (q85 - q50) / _Z_85)

        sum_usd_50 += u50
        var_usd += sigma_u * sigma_u
        naive_usd_85 += u85
        sum_q_50 += q50
        var_q += sigma_q * sigma_q
        naive_q_85 += q85
        sum_dur += dur
        by_pool[pool] = by_pool.get(pool, 0.0) + q50

        items.append(
            {
                "index": idx,
                "prompt_hash": str(sim["classification"]["prompt_hash"]),
                "category": str(sim["classification"]["inferred_category"]),
                "complexity_scale": str(sim["classification"]["complexity_scale"]),
                "recommended_model_id": rec_id,
                "recommended_mode": str(sim["recommended_mode"]),
                "pool": pool,
                "usd_p50": round(u50, 4),
                "usd_p85": round(u85, 4),
                "quota_5h_p50": round(q50, 2),
                "quota_5h_p85": round(q85, 2),
                "duration_sec_p50": round(dur, 1),
                "viability": str(rec_row["viability"]),
            }
        )

    total_sigma_u = math.sqrt(var_usd)
    total_sigma_q = math.sqrt(var_q)
    total_usd_p85 = sum_usd_50 + _Z_85 * total_sigma_u
    total_usd_p95 = sum_usd_50 + _Z_95 * total_sigma_u
    total_q_p85 = sum_q_50 + _Z_85 * total_sigma_q
    total_q_p95 = sum_q_50 + _Z_95 * total_sigma_q

    live_windows = _get_live_pool_windows(conn, account_id)
    suggestions: list[str] = []
    for p in ("gemini", "claude_gpt"):
        rem = live_windows.get(p, {}).get("5h", {}).get("estimated_remaining_pct")
        if rem is not None and by_pool.get(p, 0.0) > float(rem):
            other = "claude_gpt" if p == "gemini" else "gemini"
            suggestions.append(
                f"Pool {p} excede cota 5h restante ({by_pool[p]:.1f}% > {float(rem):.1f}%); "
                f"desloque tarefas de menor risco para {other} ou execute em blocos separados."
            )
    if not suggestions and len(items) >= 3:
        suggestions.append("Execute primeiro tarefas T1/planejamento com contexto limpo e depois tarefas T2/T3 em paralelo.")

    result = {
        "count": len(items),
        "items": items,
        "totals": {
            "usd_p50": round(sum_usd_50, 4),
            "usd_p85": round(total_usd_p85, 4),
            "usd_p95": round(total_usd_p95, 4),
            "naive_usd_p85_sum": round(naive_usd_85, 4),
            "quota_5h_p50": round(sum_q_50, 2),
            "quota_5h_p85": round(total_q_p85, 2),
            "quota_5h_p95": round(total_q_p95, 2),
            "naive_quota_5h_p85_sum": round(naive_q_85, 2),
            "duration_sec_p50": round(sum_dur, 1),
        },
        "by_pool_quota_5h_p50": {k: round(v, 2) for k, v in by_pool.items()},
        "pool_split_suggestion": suggestions,
    }
    try:
        from core import scheduler as _scheduler

        sch = _scheduler.compute_account_rotation_schedule(conn, settings_cfg)
        result["suggested_blocks"] = _scheduler.split_batch_into_blocks(result, schedule=sch, settings_cfg=settings_cfg)
    except Exception:
        result["suggested_blocks"] = []
    return result


def simulate_concurrency_what_if(
    conn: sqlite3.Connection,
    matrix: dict[str, Any],
    *,
    account_id: str = "acc-1",
    hypothetical_chats: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Recombine active chats with hypothetical (+N) chats and recompute Runway P50/P85 & breach_prob."""
    baseline = compute_quota_forecast(conn, account_id, matrix=matrix)
    hyps = [h for h in (hypothetical_chats or []) if isinstance(h, dict)]

    added_by_pool: dict[str, list[dict[str, Any]]] = {"gemini": [], "claude_gpt": []}
    for h in hyps:
        pool = str(h.get("pool") or "gemini").strip().lower()
        if pool not in ("gemini", "claude_gpt"):
            pool = "gemini"
        added_by_pool[pool].append(h)

    pools_result: dict[str, dict[str, Any]] = {}
    for pool in ("gemini", "claude_gpt"):
        base_p = dict(baseline["pools"][pool])
        base_mu = _safe_float(base_p.get("velocity_pct_per_hour_p50"), 0.0)
        base_p85 = _safe_float(base_p.get("velocity_pct_per_hour_p85"), base_mu)
        base_sigma = max(0.0, (base_p85 - base_mu) / _Z_85)

        extra_mu = 0.0
        extra_var = 0.0
        burn_rate, _ = quota._resolve_burn_rate(conn, account_id, pool, "5h")
        for h in added_by_pool[pool]:
            tier = str(h.get("tier") or "T2").upper()
            count = max(1, int(h.get("count") or 1))
            hourly_usd = _TIER_HOURLY_USD_PRIOR.get(tier, 1.0)
            chat_vel = hourly_usd * _safe_float(burn_rate, 4.0)
            for _ in range(count):
                extra_mu += chat_vel
                chat_sig = chat_vel * 0.35
                extra_var += chat_sig * chat_sig

        new_mu = base_mu + extra_mu
        new_sigma = math.sqrt(base_sigma * base_sigma + extra_var)
        new_v85 = new_mu + _Z_85 * new_sigma
        new_v95 = new_mu + _Z_95 * new_sigma

        rem_5h = base_p.get("remaining_5h_pct")
        hours_to_reset = base_p.get("hours_to_reset")
        ex_p50, ex_p85, ex_p95, breach_prob = _project_runway_metrics(
            rem_5h, hours_to_reset, new_mu, new_sigma
        )

        pools_result[pool] = {
            "pool": pool,
            "added_chats": sum(max(1, int(h.get("count") or 1)) for h in added_by_pool[pool]),
            "baseline_velocity_p50": round(base_mu, 2),
            "projected_velocity_p50": round(new_mu, 2),
            "projected_velocity_p85": round(new_v85, 2),
            "projected_velocity_p95": round(new_v95, 2),
            "baseline_exhaust_minutes_p50": base_p.get("exhaust_minutes_p50"),
            "projected_exhaust_minutes_p50": ex_p50,
            "projected_exhaust_minutes_p85": ex_p85,
            "projected_exhaust_minutes_p95": ex_p95,
            "baseline_breach_prob_pct": base_p.get("breach_prob_pct", 0.0),
            "projected_breach_prob_pct": breach_prob,
            "hours_to_reset": hours_to_reset,
        }

    return {
        "account_id": account_id,
        "hypothetical_chat_count": sum(max(1, int(h.get("count") or 1)) for h in hyps),
        "pools": pools_result,
    }


# ---------------------------------------------------------------------------
# Front 1 — Probabilistic Runway, Plan Burn-down & Dual Envelope (5h/Weekly)
# ---------------------------------------------------------------------------


def _project_runway_metrics(
    rem_5h_pct: float | None,
    hours_to_reset: float | None,
    vel_mu: float,
    vel_sigma: float,
    *,
    idle_minutes: float = 0.0,
) -> tuple[int | None, int | None, int | None, float]:
    if rem_5h_pct is None:
        return None, None, None, 0.0
    rem = max(0.0, _safe_float(rem_5h_pct, 0.0))
    decay = math.exp(-max(0.0, _safe_float(idle_minutes, 0.0)) / 20.0)
    mu = max(0.0, _safe_float(vel_mu, 0.0)) * decay
    sig = max(0.0, _safe_float(vel_sigma, 0.0)) * decay

    if rem <= 0.1:
        return 0, 0, 0, 99.0

    v50 = mu
    v85 = mu + _Z_85 * sig
    v95 = mu + _Z_95 * sig

    ex_p50 = int(round((rem / v50) * 60.0)) if v50 > 0.05 else None
    ex_p85 = int(round((rem / v85) * 60.0)) if v85 > 0.05 else None
    ex_p95 = int(round((rem / v95) * 60.0)) if v95 > 0.05 else None

    breach_prob = 0.0
    if hours_to_reset is not None and hours_to_reset > 0.0 and (mu > 0.05 or sig > 0.05):
        h = _safe_float(hours_to_reset, 0.0)
        exp_cons = max(0.01, mu * h)
        # Dispersion over horizon scales sublinearly with sqrt(max(h, 0.25))
        cons_std = max(1.0, sig * math.sqrt(max(h, 0.25)))
        # Log-Normal tail for positive skewed quota burn
        cv = cons_std / exp_cons
        sigma_ln = math.sqrt(math.log(1.0 + cv * cv))
        mu_ln = math.log(exp_cons) - 0.5 * sigma_ln * sigma_ln
        z = (mu_ln - math.log(max(0.01, rem))) / max(1e-6, sigma_ln)
        breach_prob = round(_clamp(_normal_cdf(z) * 100.0, 0.0, 99.5), 1)
    elif rem <= 5.0 and mu > 0.05:
        breach_prob = 90.0

    return ex_p50, ex_p85, ex_p95, breach_prob


def _compute_active_plans_burndown(
    conn: sqlite3.Connection,
    account_id: str,
    live_windows: dict[str, dict[str, dict[str, Any]]],
    now_dt: datetime,
) -> dict[str, Any]:
    """Compute per-chat burn-down of active checklist plans while preserving workspace isolation."""
    cutoff_2h = (now_dt - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        step_rows = conn.execute(
            """
            SELECT
                cs.conversation_id,
                cs.root_task_seq,
                cs.step_order,
                cs.title,
                cs.step_category,
                cs.status,
                cs.last_updated_at,
                COALESCE(NULLIF(s.chat_title, ''), NULLIF(s.repo_name, ''), NULLIF(s.project_name, ''), '') AS chat_label,
                COALESCE(NULLIF(s.repo_name, ''), NULLIF(s.project_name, ''), '') AS project_scope
            FROM checklist_steps cs
            LEFT JOIN sessions s ON s.conversation_id = cs.conversation_id
            WHERE cs.status IN ('in_progress', 'pending')
              AND cs.last_updated_at >= ?
              AND COALESCE(s.account_id, ?) = ?
              AND COALESCE(s.is_subagent, 0) = 0
            ORDER BY cs.conversation_id, cs.root_task_seq, cs.step_order, cs.id
            """,
            (cutoff_2h, account_id, account_id),
        ).fetchall()
    except sqlite3.OperationalError:
        step_rows = []

    if not step_rows:
        return {
            "active_plans": [],
            "distinct_projects": [],
            "shared_orchestrator_eligible": False,
            "pool_combined_remaining_pct_p50": {"gemini": 0.0, "claude_gpt": 0.0},
            "pool_combined_remaining_pct_p85": {"gemini": 0.0, "claude_gpt": 0.0},
        }

    # Group pending/in_progress steps by conversation_id
    by_conv: dict[str, list[sqlite3.Row]] = {}
    for sr in step_rows:
        cid = str(sr["conversation_id"])
        by_conv.setdefault(cid, []).append(sr)

    # Cache historical per-category step cost (quota 5h %)
    cat_pct_cache: dict[tuple[str, str, str], tuple[float, float]] = {}

    def _step_quota_pct(cat: str, pool: str, model_id: str = "") -> tuple[float, float]:
        key = (cat, pool, model_id)
        if key in cat_pct_cache:
            return cat_pct_cache[key]
        hist = _category_historical_stats(conn, cat)
        if hist["count"] >= 3 and hist["usd_p50"] > 0:
            # Per-step is roughly 1/3 of a full task
            step_u50 = max(0.02, float(hist["usd_p50"]) / max(1.0, float(hist["steps_p50"]) * 0.5))
            step_u85 = max(step_u50 * 1.35, float(hist["usd_p85"]) / max(1.0, float(hist["steps_p50"]) * 0.5))
        else:
            cold, cached, out_t, _ = _CATEGORY_TOKEN_PRIORS.get(cat, _CATEGORY_TOKEN_PRIORS["backend_logic"])
            step_u50 = max(0.25, (cold * 0.45 * 2.5 + cached * 0.6 * 0.5 + out_t * 0.5 * 10.0) / 1_000_000.0)
            step_u85 = step_u50 * 1.45
        q50 = quota.estimate_task_quota_deltas(conn, account_id, pool, step_u50, model_id=model_id or None)
        q85 = quota.estimate_task_quota_deltas(conn, account_id, pool, step_u85, model_id=model_id or None)
        p50 = max(1.2, _safe_float(q50.get("pct_5h"), 1.5))
        p85 = max(p50 * 1.25, _safe_float(q85.get("pct_5h"), p50 * 1.4))
        cat_pct_cache[key] = (p50, p85)
        return p50, p85

    plans_out: list[dict[str, Any]] = []
    pool_sum_50: dict[str, float] = {"gemini": 0.0, "claude_gpt": 0.0}
    pool_var: dict[str, float] = {"gemini": 0.0, "claude_gpt": 0.0}
    distinct_projects: list[str] = []
    seen_proj_keys: set[str] = set()

    for cid, rows in by_conv.items():
        # Detect latest pool for this conversation
        t_row = conn.execute(
            "SELECT model_id FROM tasks WHERE conversation_id = ? ORDER BY task_seq DESC LIMIT 1",
            (cid,),
        ).fetchone()
        mid = str(t_row["model_id"] or "").lower() if t_row else ""
        pool = "claude_gpt" if ("claude" in mid or "gpt" in mid) else "gemini"

        rem_5h = live_windows.get(pool, {}).get("5h", {}).get("estimated_remaining_pct")
        rem_f = _safe_float(rem_5h, 100.0) if rem_5h is not None else None

        chat_label = str(rows[0]["chat_label"] or "").strip() or f"Chat {cid[:8]}"
        proj_scope = str(rows[0]["project_scope"] or "").strip() or f"Workspace:{cid[:8]}"
        p_key = proj_scope.lower()
        if p_key not in seen_proj_keys:
            seen_proj_keys.add(p_key)
            distinct_projects.append(proj_scope)

        cum_p50 = 0.0
        plan_var = 0.0
        exhausts_at_step: dict[str, Any] | None = None
        steps_detail: list[dict[str, Any]] = []

        for idx, sr in enumerate(rows, start=1):
            cat = str(sr["step_category"] or "").strip() or taxonomy.classify_step_category(str(sr["title"] or ""))
            sp50, sp85 = _step_quota_pct(cat, pool, mid)
            sig = max(0.0, (sp85 - sp50) / _Z_85)
            cum_p50 += sp50
            plan_var += sig * sig
            cum_p85 = cum_p50 + _Z_85 * math.sqrt(plan_var)
            if exhausts_at_step is None and rem_f is not None and cum_p50 >= rem_f:
                exhausts_at_step = {
                    "step_index": idx,
                    "step_order": int(sr["step_order"] or idx),
                    "title": str(sr["title"] or ""),
                    "step_category": cat,
                    "cumulative_pct_p50": round(cum_p50, 2),
                }
            steps_detail.append(
                {
                    "step_order": int(sr["step_order"] or idx),
                    "title": str(sr["title"] or ""),
                    "step_category": cat,
                    "status": str(sr["status"] or "pending"),
                    "est_quota_5h_p50": round(sp50, 2),
                    "est_quota_5h_p85": round(sp85, 2),
                    "cumulative_pct_p50": round(cum_p50, 2),
                    "cumulative_pct_p85": round(cum_p85, 2),
                }
            )

        total_p85 = cum_p50 + _Z_85 * math.sqrt(plan_var)
        pool_sum_50[pool] = pool_sum_50.get(pool, 0.0) + cum_p50
        pool_var[pool] = pool_var.get(pool, 0.0) + plan_var

        plans_out.append(
            {
                "conversation_id": cid,
                "chat_label": chat_label,
                "project_scope": proj_scope,
                "pool": pool,
                "remaining_steps_count": len(steps_detail),
                "total_remaining_plan_pct_p50": round(cum_p50, 2),
                "total_remaining_plan_pct_p85": round(total_p85, 2),
                "exhausts_at_step": exhausts_at_step,
                "steps": steps_detail,
            }
        )

    # Review Focus #3: NEVER suggest shared orchestrator across distinct projects
    shared_orch_eligible = len(plans_out) >= 2 and len(distinct_projects) <= 1

    return {
        "active_plans": plans_out,
        "distinct_projects": distinct_projects,
        "shared_orchestrator_eligible": shared_orch_eligible,
        "pool_combined_remaining_pct_p50": {k: round(v, 2) for k, v in pool_sum_50.items()},
        "pool_combined_remaining_pct_p85": {
            k: round(pool_sum_50[k] + _Z_85 * math.sqrt(pool_var[k]), 2) for k in ("gemini", "claude_gpt")
        },
    }


def compute_quota_forecast(
    conn: sqlite3.Connection,
    account_id: str = "acc-1",
    matrix: dict[str, Any] | None = None,
    *,
    now_iso: str | None = None,
) -> dict[str, Any]:
    """Compute probabilistic 5h/weekly runway (P50/P85/P95), breach probability, dual envelope & plan burn-down."""
    now_dt = _parse_iso(now_iso) if now_iso else datetime.now(timezone.utc)
    if now_dt is None:
        now_dt = datetime.now(timezone.utc)
    now_str = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    live_windows = _get_live_pool_windows(conn, account_id)
    conc = quota.compute_pool_concurrency(conn, account_id, window_minutes=15, now_iso=now_str)
    conc_pools = conc.get("pools") if isinstance(conc.get("pools"), dict) else {}

    cutoff_60m = (now_dt - timedelta(minutes=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cutoff_7d = (now_dt - timedelta(days=7)).strftime("%Y-%m-%dT%H:%M:%SZ")

    pools_out: dict[str, dict[str, Any]] = {}
    for pool in ("gemini", "claude_gpt"):
        w5 = live_windows.get(pool, {}).get("5h", {})
        ww = live_windows.get(pool, {}).get("weekly", {})
        cp = conc_pools.get(pool, {}) if isinstance(conc_pools.get(pool), dict) else {}

        rem_5h = w5.get("estimated_remaining_pct")
        rem_weekly = ww.get("estimated_remaining_pct")
        calibrated_5h = bool(w5.get("calibrated"))
        calibrated_weekly = bool(ww.get("calibrated"))

        # Velocity from 15m concurrency + 60m window
        vel_15m = _safe_float(cp.get("velocity_pct_per_hour"), 0.0)
        cons_60m = quota._estimate_window_consumption(
            conn, account_id, pool, "5h", cutoff_60m, until_ts=now_str
        )
        vel_60m = _safe_float(cons_60m.get("est_drop_pct"), 0.0)

        # Context inflation factor from active chats on this pool
        active_chats = cp.get("active_chats") if isinstance(cp.get("active_chats"), list) else []
        max_ctx = max((int(c.get("context_tokens") or 0) for c in active_chats if isinstance(c, dict)), default=0)
        ctx_inflation = 1.0 + _clamp((max_ctx - 80_000) / 400_000.0, 0.0, 0.35)

        if vel_15m > 0.05 and vel_60m > 0.05:
            vel_mu = (0.6 * vel_15m + 0.4 * vel_60m) * ctx_inflation
            vel_sigma = max(vel_mu * 0.28, abs(vel_15m - vel_60m) * 0.55)
        elif vel_15m > 0.05:
            vel_mu = vel_15m * ctx_inflation
            vel_sigma = vel_mu * 0.38
        elif vel_60m > 0.05:
            vel_mu = vel_60m * ctx_inflation
            vel_sigma = vel_mu * 0.35
        else:
            vel_mu = 0.0
            vel_sigma = 0.0

        # Hours to 5h reset
        hours_to_reset: float | None = None
        reset_time = w5.get("reset_time")
        if reset_time:
            rt_dt = _parse_iso(str(reset_time))
            if rt_dt is not None:
                secs = (rt_dt - now_dt).total_seconds()
                hours_to_reset = round(max(0.0, secs / 3600.0), 2)
        elif calibrated_5h and w5.get("reset_source") != "awaiting_first_drop" and w5.get("snapshot_ts"):
            snap_dt = _parse_iso(str(w5["snapshot_ts"]))
            if snap_dt is not None:
                elapsed_h = max(0.0, (now_dt - snap_dt).total_seconds() / 3600.0)
                if elapsed_h < 5.0:
                    hours_to_reset = round(5.0 - elapsed_h, 2)

        # Estimate idle_minutes when no active chats are running on this pool
        idle_minutes = 0.0
        if int(cp.get("active_primary_count") or 0) == 0 and int(cp.get("active_worker_count") or 0) == 0:
            last_ts_60 = cons_60m.get("last_task_ts")
            if last_ts_60:
                lt_dt = _parse_iso(str(last_ts_60))
                if lt_dt is not None:
                    idle_minutes = max(0.0, (now_dt - lt_dt).total_seconds() / 60.0)

        ex_p50, ex_p85, ex_p95, breach_prob = _project_runway_metrics(
            rem_5h, hours_to_reset, vel_mu, vel_sigma, idle_minutes=idle_minutes
        )

        # Weekly envelope projection (last 7 days weighted daily rate)
        cons_7d = quota._estimate_window_consumption(
            conn, account_id, pool, "weekly", cutoff_7d, until_ts=now_str
        )
        drop_7d = _safe_float(cons_7d.get("est_drop_pct"), 0.0)
        # Blend 7d average daily rate with current 60m velocity extrapolated lightly (4 active hours/day)
        burn_w, _ = quota._resolve_burn_rate(conn, account_id, pool, "weekly")
        burn_5, _ = quota._resolve_burn_rate(conn, account_id, pool, "5h")
        ratio_w_to_5 = _safe_float(burn_w, 0.8) / max(0.1, _safe_float(burn_5, 4.0))
        daily_from_7d = drop_7d / 7.0
        daily_from_now = vel_mu * ratio_w_to_5 * 3.0
        weekly_daily_rate = max(daily_from_7d, 0.7 * daily_from_7d + 0.3 * daily_from_now)

        weekly_hours_to_reset: float | None = None
        if ww.get("reset_time"):
            wrt = _parse_iso(str(ww["reset_time"]))
            if wrt is not None:
                weekly_hours_to_reset = round(max(0.0, (wrt - now_dt).total_seconds() / 3600.0), 2)
        elif calibrated_weekly and ww.get("reset_source") != "awaiting_first_drop" and ww.get("snapshot_ts"):
            wsdt = _parse_iso(str(ww["snapshot_ts"]))
            if wsdt is not None:
                elapsed_h = max(0.0, (now_dt - wsdt).total_seconds() / 3600.0)
                if elapsed_h < 168.0:
                    weekly_hours_to_reset = round(168.0 - elapsed_h, 2)

        weekly_days_to_exhaust: float | None = None
        weekly_breach_prob = 0.0
        if rem_weekly is not None:
            rw = max(0.0, _safe_float(rem_weekly, 0.0))
            if rw <= 0.1:
                weekly_days_to_exhaust = 0.0
                weekly_breach_prob = 99.0
            elif weekly_daily_rate > 0.05:
                weekly_days_to_exhaust = round(rw / weekly_daily_rate, 2)
                if weekly_hours_to_reset is not None and weekly_hours_to_reset > 0:
                    rem_days = weekly_hours_to_reset / 24.0
                    exp_w = weekly_daily_rate * rem_days
                    w_std = max(2.0, exp_w * 0.25)
                    weekly_breach_prob = round(_clamp(_normal_cdf((exp_w - rw) / w_std) * 100.0, 0.0, 99.5), 1)

        # Dual-envelope binding constraint
        if not calibrated_5h and not calibrated_weekly:
            binding = "none"
        elif weekly_breach_prob >= 60.0 and weekly_breach_prob > breach_prob:
            binding = "weekly"
        elif breach_prob >= 45.0 or (rem_5h is not None and _safe_float(rem_5h, 100.0) <= 20.0):
            binding = "5h"
        elif rem_weekly is not None and _safe_float(rem_weekly, 100.0) <= 20.0:
            binding = "weekly"
        else:
            binding = "none"

        pools_out[pool] = {
            "pool": pool,
            "calibrated_5h": calibrated_5h,
            "calibrated_weekly": calibrated_weekly,
            "remaining_5h_pct": rem_5h,
            "remaining_weekly_pct": rem_weekly,
            "velocity_pct_per_hour_p50": round(vel_mu, 2),
            "velocity_pct_per_hour_p85": round(vel_mu + _Z_85 * vel_sigma, 2),
            "velocity_pct_per_hour_p95": round(vel_mu + _Z_95 * vel_sigma, 2),
            "context_inflation_factor": round(ctx_inflation, 3),
            "exhaust_minutes_p50": ex_p50,
            "exhaust_minutes_p85": ex_p85,
            "exhaust_minutes_p95": ex_p95,
            "hours_to_reset": hours_to_reset,
            "breach_prob_pct": breach_prob,
            "weekly_daily_rate_pct": round(weekly_daily_rate, 2),
            "weekly_days_to_exhaust_p50": weekly_days_to_exhaust,
            "weekly_hours_to_reset": weekly_hours_to_reset,
            "weekly_breach_prob_pct": weekly_breach_prob,
            "binding_constraint": binding,
            "active_primary_count": int(cp.get("active_primary_count") or 0),
            "active_worker_count": int(cp.get("active_worker_count") or 0),
        }

    burndown = _compute_active_plans_burndown(conn, account_id, live_windows, now_dt)
    circadian = compute_circadian_hourly_profile(conn, account_id)
    any_cal = any(p["calibrated_5h"] or p["calibrated_weekly"] for p in pools_out.values())

    return {
        "account_id": account_id,
        "generated_at": now_str,
        "calibrated": any_cal,
        "confidence": 0.72 if any_cal else 0.25,
        "pools": pools_out,
        "plan_burndown": burndown,
        "circadian_profile": circadian,
    }


# ---------------------------------------------------------------------------
# Front 3 — Chat Behavior Forecast (/compact curve, Rework Loop, KV Break-even)
# ---------------------------------------------------------------------------


def compute_chat_behavior_forecast(
    conn: sqlite3.Connection,
    conversation_id: str,
    matrix: dict[str, Any] | None = None,
    *,
    context_budget: int = 256_000,
) -> dict[str, Any]:
    """Predict turns until /compact zone, rework loop risk score (0..100), and KV-cache break-even."""
    try:
        rows = conn.execute(
            """
            SELECT
                task_seq, model_id, tier, task_archetype, task_category,
                input_tokens, cache_read_tokens, output_tokens,
                context_before_tokens, context_after_tokens, context_delta_tokens,
                inference_calls, tool_calls, tool_error_count,
                inference_to_tool_ratio, user_correction_flag, usd_equivalent
            FROM tasks
            WHERE conversation_id = ?
            ORDER BY task_seq ASC
            """,
            (conversation_id,),
        ).fetchall()
    except sqlite3.OperationalError:
        rows = []

    if not rows:
        return {
            "conversation_id": conversation_id,
            "has_data": False,
            "current_context_tokens": 0,
            "avg_growth_per_turn": 0,
            "turns_to_150k": None,
            "turns_to_180k": None,
            "projected_extra_cost_pct_after_150k": 0.0,
            "rework_loop": {
                "risk_score": 0,
                "status": "ok",
                "reason": "Sem histórico suficiente neste chat.",
                "signals": {},
            },
            "kv_breakeven": None,
        }

    latest = rows[-1]
    curr_ctx = max(0, int(latest["context_after_tokens"] or 0))

    # Weighted average of positive context_delta_tokens (recent turns weighted higher)
    pos_deltas = [
        int(r["context_delta_tokens"] or 0)
        for r in rows
        if int(r["context_delta_tokens"] or 0) > 0
    ]
    if pos_deltas:
        recent_deltas = pos_deltas[-6:]
        weights = [i + 1 for i in range(len(recent_deltas))]
        avg_growth = int(round(sum(d * w for d, w in zip(recent_deltas, weights)) / sum(weights)))
    else:
        avg_growth = 0

    def _turns_to(threshold: int) -> int | None:
        if curr_ctx >= threshold:
            return 0
        if avg_growth <= 0:
            return None
        return max(1, int(math.ceil((threshold - curr_ctx) / float(avg_growth))))

    turns_to_150k = _turns_to(150_000)
    turns_to_180k = _turns_to(180_000)
    # Extra cost % per turn after 150k vs 60k baseline (prefill scales linearly with context)
    projected_extra_pct = round(max(0.0, ((max(curr_ctx, 150_000) - 60_000) / 60_000.0) * 45.0), 1)

    # Rework loop detector
    curr_cat = str(latest["task_category"] or "").strip() or taxonomy.classify_task_category(
        "", archetypes=[str(latest["task_archetype"] or "code_edit")]
    )
    hist = _category_historical_stats(conn, curr_cat)
    p85_steps = max(6.0, float(hist["steps_p85"]) if hist["count"] >= 3 else 10.0)

    recent_window = rows[-4:]
    total_steps_recent = sum(max(1, int(r["inference_calls"] or 1)) for r in recent_window)
    total_tool_calls = sum(max(0, int(r["tool_calls"] or 0)) for r in recent_window)
    total_tool_errors = sum(max(0, int(r["tool_error_count"] or 0)) for r in recent_window)
    correction_hits = sum(1 for r in recent_window if int(r["user_correction_flag"] or 0) > 0)
    avg_inf_ratio = sum(_safe_float(r["inference_to_tool_ratio"], 0.0) for r in recent_window) / max(1, len(recent_window))

    step_ratio = total_steps_recent / p85_steps
    err_rate = total_tool_errors / max(1, total_tool_calls) if total_tool_calls > 0 else (0.25 if total_tool_errors > 0 else 0.0)

    score = 0.0
    reasons: list[str] = []
    if step_ratio >= 1.0:
        pts = min(35.0, (step_ratio - 0.8) * 30.0)
        score += pts
        reasons.append(f"{total_steps_recent} inferências recentes ({step_ratio:.1f}× P85 da categoria)")
    if total_tool_errors >= 2 or err_rate >= 0.25:
        pts = min(30.0, err_rate * 55.0 + total_tool_errors * 4.0)
        score += pts
        reasons.append(f"{total_tool_errors} erros de ferramenta ({err_rate * 100:.0f}%)")
    if correction_hits >= 1:
        pts = min(25.0, correction_hits * 15.0)
        score += pts
        reasons.append(f"{correction_hits} correção(ões) do usuário")
    if avg_inf_ratio >= 2.2:
        pts = min(15.0, (avg_inf_ratio - 1.8) * 10.0)
        score += pts
        reasons.append(f"alta razão inferência/ferramenta ({avg_inf_ratio:.1f}×)")

    risk_score = int(round(_clamp(score, 0.0, 100.0)))
    if risk_score >= 70:
        loop_status = "loop_risk"
    elif risk_score >= 45:
        loop_status = "watch"
    else:
        loop_status = "ok"

    reason_text = "; ".join(reasons) if reasons else "Fluxo de passos e ferramentas dentro do P85 esperado."

    # Optional KV-cache break-even if matrix provided & context >= 15k
    kv_be: dict[str, Any] | None = None
    if matrix is not None and curr_ctx >= 15_000 and latest["model_id"]:
        curr_spec = pricing.resolve_model(str(latest["model_id"]), matrix)
        eligible = bandit._active_eligible_models(matrix)
        cheaper = [
            s for s in eligible.values()
            if s.pool == curr_spec.pool and s.model_id != curr_spec.model_id and s.input_per_1m < curr_spec.input_per_1m
        ]
        if cheaper:
            cheaper.sort(key=lambda s: s.input_per_1m)
            rem_steps_est = max(2, int(round(p85_steps * 0.5)))
            inf_calls = max(1, int(latest["inference_calls"] or 1))
            curr_unit_usd = _safe_float(latest["usd_equivalent"], 0.0) / inf_calls
            in_tok = max(0, int(latest["input_tokens"] or 0))
            cache_tok = max(0, int(latest["cache_read_tokens"] or 0))
            out_tok = max(0, int(latest["output_tokens"] or 0))
            if in_tok + cache_tok + out_tok > 0:
                alt_total_usd = pricing.compute_cost_usd(
                    cheaper[0], in_tok, cache_tok, out_tok
                )
                rec_unit_usd = alt_total_usd / inf_calls
            else:
                price_ratio = cheaper[0].input_per_1m / max(0.01, curr_spec.input_per_1m)
                rec_unit_usd = curr_unit_usd * price_ratio
            kv_be = intent.compute_kv_cache_breakeven(
                curr_ctx,
                curr_spec,
                cheaper[0],
                curr_unit_usd,
                rec_unit_usd,
                remaining_steps=rem_steps_est,
            )

    chat_title = conversation_id[:8]
    try:
        srow = conn.execute(
            "SELECT chat_title, repo_name, project_name FROM sessions WHERE conversation_id = ?",
            (conversation_id,),
        ).fetchone()
        if srow is not None:
            chat_title = (
                str(srow["chat_title"] or "").strip()
                or str(srow["repo_name"] or "").strip()
                or str(srow["project_name"] or "").strip()
                or conversation_id[:8]
            )
    except sqlite3.OperationalError:
        pass

    # Wire rework_loop to unified doom_loop detector when available
    dl = doom_loop.detect_doom_loop(conn, conversation_id)
    dl_score = int(dl.get("risk_score") or 0)
    if dl_score > risk_score:
        risk_score = dl_score
        dl_status = str(dl.get("status") or "ok")
        loop_status = "loop_risk" if dl_status == "doom_loop" else dl_status
        if dl.get("reason"):
            reason_text = str(dl["reason"])

    return {
        "conversation_id": conversation_id,
        "title": chat_title,
        "has_data": True,
        "current_context_tokens": curr_ctx,
        "context_budget": int(context_budget),
        "avg_growth_per_turn": avg_growth,
        "turns_to_150k": turns_to_150k,
        "turns_to_180k": turns_to_180k,
        "projected_extra_cost_pct_after_150k": projected_extra_pct,
        "rework_loop": {
            "risk_score": risk_score,
            "status": loop_status,
            "reason": reason_text,
            "signals": {
                "recent_steps": total_steps_recent,
                "category_p85_steps": round(p85_steps, 1),
                "tool_errors": total_tool_errors,
                "tool_error_rate_pct": round(err_rate * 100.0, 1),
                "user_corrections": correction_hits,
                "inference_to_tool_ratio": round(avg_inf_ratio, 2),
                "doom_loop_signals": dl.get("signals", {}),
            },
        },
        "kv_breakeven": kv_be,
    }


# ---------------------------------------------------------------------------
# Front 4 — Optimal Pacing ("Use or Lose"), Multi-Account Spillover & Profiles
# ---------------------------------------------------------------------------


def compute_pacing_and_spillover(
    conn: sqlite3.Connection,
    account_id: str,
    forecast: dict[str, Any],
    settings_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Detect 'Use or Lose' surplus before reset and recommend optimal multi-account/pool spillover."""
    thresholds: dict[str, Any] = {}
    if isinstance(settings_cfg, dict):
        notif = settings_cfg.get("notifications")
        if isinstance(notif, dict) and isinstance(notif.get("thresholds"), dict):
            thresholds = notif["thresholds"]

    surplus_min_pct = _safe_float(thresholds.get("surplusMinPct"), 20.0)
    surplus_max_hours = _safe_float(thresholds.get("surplusMaxHoursToReset"), 2.0)
    pool_pref = str((settings_cfg or {}).get("poolPreference") or "gemini_first")

    pools_fc = forecast.get("pools") if isinstance(forecast.get("pools"), dict) else {}
    surplus_by_pool: dict[str, dict[str, Any]] = {}

    for pool in ("gemini", "claude_gpt"):
        p_info = pools_fc.get(pool, {}) if isinstance(pools_fc.get(pool), dict) else {}
        rem_5h = p_info.get("remaining_5h_pct")
        h_reset = p_info.get("hours_to_reset")
        vel = _safe_float(p_info.get("velocity_pct_per_hour_p50"), 0.0)
        weekly_breach = _safe_float(p_info.get("weekly_breach_prob_pct"), 0.0)
        rem_weekly = p_info.get("remaining_weekly_pct")
        weekly_tight = weekly_breach >= 50.0 or (
            rem_weekly is not None and _safe_float(rem_weekly, 100.0) <= 25.0
        )

        proj_rem: float | None = None
        is_surplus = False
        if rem_5h is not None and h_reset is not None:
            h_f = _safe_float(h_reset, 0.0)
            proj_rem = round(max(0.0, _safe_float(rem_5h, 0.0) - vel * h_f), 1)
            if 0.0 < h_f <= surplus_max_hours and proj_rem >= surplus_min_pct and not weekly_tight:
                if not (pool == "claude_gpt" and pool_pref == "gemini_first"):
                    is_surplus = True

        surplus_by_pool[pool] = {
            "pool": pool,
            "surplus_alert": is_surplus,
            "projected_remaining_at_reset_p50": proj_rem,
            "hours_to_reset": h_reset,
            "message": (
                f"Sobra estimada de {proj_rem:.0f}% no pool {pool} com reset em {h_reset:.1f}h — aproveite para tarefas T1/T2."
                if is_surplus and proj_rem is not None and h_reset is not None
                else ""
            ),
        }

    # Multi-account / cross-pool spillover recommendation
    all_accs = accounts.list_accounts(conn)
    all_statuses = quota.compute_live_quota_status(conn, all_accs)

    candidates: list[dict[str, Any]] = []
    for st in all_statuses:
        aid = str(st.get("account_id") or "")
        alabel = str(st.get("label") or aid)
        for w in st.get("windows", []):
            if not isinstance(w, dict) or w.get("window_type") != "5h":
                continue
            rem = w.get("estimated_remaining_pct")
            if rem is None:
                continue
            candidates.append(
                {
                    "account_id": aid,
                    "account_label": alabel,
                    "pool": str(w.get("pool") or "gemini"),
                    "remaining_5h_pct": _safe_float(rem, 0.0),
                    "is_current_account": aid == account_id,
                }
            )

    # Check if any pool on active account is tight or breaching
    pressured_pools = [
        p
        for p in ("gemini", "claude_gpt")
        if (
            _safe_float(pools_fc.get(p, {}).get("breach_prob_pct"), 0.0) >= 55.0
            or (
                pools_fc.get(p, {}).get("remaining_5h_pct") is not None
                and _safe_float(pools_fc.get(p, {}).get("remaining_5h_pct"), 100.0) <= 25.0
            )
        )
    ]

    spillover: dict[str, Any] = {
        "needed": bool(pressured_pools),
        "pressured_pools": pressured_pools,
        "recommended_target_account_id": None,
        "recommended_target_label": None,
        "recommended_target_pool": None,
        "target_remaining_pct": None,
        "reason": "Cotas atuais confortáveis; spillover não necessário.",
    }

    if candidates:
        # Exclude pressured (account_id, pool) pairs
        viable = [
            c
            for c in candidates
            if not (c["is_current_account"] and c["pool"] in pressured_pools)
            and c["remaining_5h_pct"] >= 30.0
        ]
        if viable:
            # Prefer highest remaining_5h_pct (slight tie-break for staying on same account's other pool)
            best = max(
                viable,
                key=lambda c: (c["remaining_5h_pct"] + (5.0 if c["is_current_account"] else 0.0)),
            )
            spillover["recommended_target_account_id"] = best["account_id"]
            spillover["recommended_target_label"] = best["account_label"]
            spillover["recommended_target_pool"] = best["pool"]
            spillover["target_remaining_pct"] = round(best["remaining_5h_pct"], 1)
            if pressured_pools:
                spillover["reason"] = (
                    f"Pool {', '.join(pressured_pools)} sob pressão na conta atual; "
                    f"rotear para {best['account_label']} / {best['pool']} ({best['remaining_5h_pct']:.0f}% livre)."
                )
            else:
                spillover["reason"] = (
                    f"Melhor reserva disponível: {best['account_label']} / {best['pool']} "
                    f"({best['remaining_5h_pct']:.0f}% livre)."
                )

    return {
        "account_id": account_id,
        "surplus_by_pool": surplus_by_pool,
        "spillover": spillover,
    }


def compute_project_cost_profiles(
    conn: sqlite3.Connection,
    account_id: str | None = None,
    *,
    days: int = 60,
) -> list[dict[str, Any]]:
    """Aggregate typical cost/quota profiles by (repo_name, category) over the last N days."""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    has_refined = (
        conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='task_refined_labels'"
        ).fetchone()
        is not None
    )

    params: list[Any] = [cutoff]
    acc_clause = ""
    if account_id:
        acc_clause = "AND t.account_id = ?"
        params.append(account_id)

    cat_expr = (
        "COALESCE(NULLIF(trl.refined_category, ''), NULLIF(t.task_category, ''), 'backend_logic')"
        if has_refined
        else "COALESCE(NULLIF(t.task_category, ''), 'backend_logic')"
    )
    join_trl = (
        "LEFT JOIN task_refined_labels trl ON trl.conversation_id = t.conversation_id AND trl.task_seq = t.task_seq"
        if has_refined
        else ""
    )

    try:
        rows = conn.execute(
            f"""
            SELECT
                COALESCE(NULLIF(s.repo_name, ''), NULLIF(t.project_name, ''), 'Sem Projeto') AS repo_name,
                {cat_expr} AS category,
                t.tier,
                t.usd_equivalent + t.subagent_usd_equivalent AS total_usd,
                t.quota_pct_delta,
                t.inference_calls
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            {join_trl}
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND t.ended_at IS NOT NULL
              AND COALESCE(t.ended_at, t.started_at) >= ?
              {acc_clause}
            """,
            params,
        ).fetchall()
    except sqlite3.OperationalError:
        return []

    groups: dict[tuple[str, str], list[sqlite3.Row]] = {}
    for r in rows:
        key = (str(r["repo_name"]), str(r["category"]))
        groups.setdefault(key, []).append(r)

    profiles: list[dict[str, Any]] = []
    for (repo, cat), items in groups.items():
        usds = [_safe_float(i["total_usd"]) for i in items]
        quotas = [_safe_float(i["quota_pct_delta"]) for i in items]
        steps = [max(1.0, _safe_float(i["inference_calls"], 1.0)) for i in items]
        t2_usds = [_safe_float(i["total_usd"]) for i in items if str(i["tier"]) == "T2"]
        t3_usds = [_safe_float(i["total_usd"]) for i in items if str(i["tier"]) == "T3"]

        t2_p50 = round(_percentile(t2_usds, 50), 4) if t2_usds else None
        t3_p50 = round(_percentile(t3_usds, 50), 4) if t3_usds else None
        t3_sav_pct: float | None = None
        if t2_p50 and t3_p50 is not None and t2_p50 > 0:
            t3_sav_pct = round(((t2_p50 - t3_p50) / t2_p50) * 100.0, 1)

        profiles.append(
            {
                "repo_name": repo,
                "category": cat,
                "category_label": taxonomy.category_meta(cat).get("short_label", cat),
                "n_tasks": len(items),
                "p50_quota_5h_pct": round(_percentile(quotas, 50), 2),
                "p85_quota_5h_pct": round(_percentile(quotas, 85), 2),
                "p50_usd": round(_percentile(usds, 50), 4),
                "avg_steps": round(sum(steps) / len(steps), 1),
                "t2_vs_t3": {
                    "t2_p50_usd": t2_p50,
                    "t3_p50_usd": t3_p50,
                    "t3_savings_pct": t3_sav_pct,
                },
            }
        )

    profiles.sort(key=lambda p: (int(p["n_tasks"]), float(p["p50_usd"])), reverse=True)
    return profiles


# ---------------------------------------------------------------------------
# Front 5 — Continuous Self-Validation (record / reconcile / accuracy)
# ---------------------------------------------------------------------------


def record_prediction_run(conn: sqlite3.Connection, run_data: dict[str, Any]) -> int:
    """Persist a prediction run metadata row (<2ms). NEVER stores raw prompt text."""
    db._ensure_predictive_tables(conn)
    now_iso = str(run_data.get("created_at") or _utc_now_iso())

    # Guardrail: never persist raw prompt text; derive hash if caller accidentally passes prompt_text
    prompt_hash = str(run_data.get("prompt_hash") or "").strip()[:16]
    if not prompt_hash and run_data.get("prompt_text"):
        prompt_hash = _prompt_hash(str(run_data["prompt_text"]))

    cur = conn.execute(
        """
        INSERT INTO prediction_runs(
            created_at, source, classifier_mode, prompt_hash,
            conversation_id, task_seq, turn_fingerprint, account_id, project_name, repo_name,
            pool, model_id, execution_mode,
            inferred_archetype, inferred_category, complexity_scale, context_tokens,
            pred_usd_p50, pred_usd_p85, pred_quota_5h_p50, pred_quota_5h_p85,
            pred_quota_weekly_p50, pred_steps_p50, pred_duration_sec_p50, confidence
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            now_iso,
            str(run_data.get("source") or "pre_invocation"),
            str(run_data.get("classifier_mode") or "local_hybrid"),
            prompt_hash,
            str(run_data.get("conversation_id") or ""),
            int(run_data.get("task_seq") or 0),
            str(run_data.get("turn_fingerprint") or ""),
            str(run_data.get("account_id") or "acc-1"),
            str(run_data.get("project_name") or ""),
            str(run_data.get("repo_name") or ""),
            str(run_data.get("pool") or "gemini"),
            str(run_data.get("model_id") or ""),
            str(run_data.get("execution_mode") or "single"),
            str(run_data.get("inferred_archetype") or "code_edit"),
            str(run_data.get("inferred_category") or "backend_logic"),
            str(run_data.get("complexity_scale") or "M"),
            max(0, int(run_data.get("context_tokens") or 0)),
            round(_safe_float(run_data.get("pred_usd_p50")), 6),
            round(_safe_float(run_data.get("pred_usd_p85")), 6),
            round(_safe_float(run_data.get("pred_quota_5h_p50")), 4),
            round(_safe_float(run_data.get("pred_quota_5h_p85")), 4),
            round(_safe_float(run_data.get("pred_quota_weekly_p50")), 4),
            round(_safe_float(run_data.get("pred_steps_p50"), 1.0), 2),
            round(_safe_float(run_data.get("pred_duration_sec_p50")), 2),
            round(_clamp(_safe_float(run_data.get("confidence")), 0.0, 1.0), 3),
        ),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def record_pre_invocation_prediction(
    conn: sqlite3.Connection,
    matrix: dict[str, Any],
    *,
    conversation_id: str,
    task_seq: int,
    account_id: str,
    prompt_text: str,
    model_id: str,
    context_tokens: int = 0,
    project_name: str = "",
    repo_name: str = "",
    turn_fingerprint: str = "",
) -> int:
    """Fast (<5ms) Layer-A-only prediction logger for PreInvocation hook (zero network imports)."""
    feats = extract_simulation_features(prompt_text)
    spec = pricing.resolve_model(model_id, matrix)
    category = str(feats["inferred_category"])
    scale = str(feats["complexity_scale"])
    prior_usd, prior_dur = _prior_usd_for_spec(spec, category, scale, context_tokens)
    usd_p50 = max(0.001, prior_usd)
    usd_p85 = usd_p50 * 1.45
    q50 = quota.estimate_task_quota_deltas(conn, account_id, spec.pool, usd_p50, model_id=spec.model_id)
    q85 = quota.estimate_task_quota_deltas(conn, account_id, spec.pool, usd_p85, model_id=spec.model_id)

    return record_prediction_run(
        conn,
        {
            "source": "pre_invocation",
            "classifier_mode": "local_hybrid",
            "prompt_hash": str(feats["prompt_hash"]),
            "conversation_id": conversation_id,
            "task_seq": task_seq,
            "turn_fingerprint": turn_fingerprint,
            "account_id": account_id,
            "project_name": project_name,
            "repo_name": repo_name,
            "pool": spec.pool,
            "model_id": spec.model_id,
            "execution_mode": str(feats["recommended_mode"]),
            "inferred_archetype": str(feats["inferred_archetype"]),
            "inferred_category": category,
            "complexity_scale": scale,
            "context_tokens": context_tokens,
            "pred_usd_p50": usd_p50,
            "pred_usd_p85": usd_p85,
            "pred_quota_5h_p50": _safe_float(q50.get("pct_5h")),
            "pred_quota_5h_p85": _safe_float(q85.get("pct_5h")),
            "pred_quota_weekly_p50": _safe_float(q50.get("pct_weekly")),
            "pred_steps_p50": _safe_float(feats["estimated_steps_heuristic"], 1.0),
            "pred_duration_sec_p50": prior_dur,
            "confidence": 0.55 if str(q50.get("source")) != "fallback" else 0.30,
        },
    )


def reconcile_prediction_run(
    conn: sqlite3.Connection,
    *,
    conversation_id: str,
    task_seq: int,
    actual_usd: float,
    actual_quota_5h_pct: float,
    actual_steps: int,
    actual_duration_sec: float,
    turn_fingerprint: str = "",
) -> bool:
    """Reconcile an open prediction_run with actual Stop telemetry (<2ms) without crossing chats."""
    db._ensure_predictive_tables(conn)
    cid = str(conversation_id or "").strip()
    if not cid:
        return False

    row = None
    fp = str(turn_fingerprint or "").strip()
    if fp:
        row = conn.execute(
            """
            SELECT id, pred_quota_5h_p50, pred_quota_5h_p85
            FROM prediction_runs
            WHERE conversation_id = ? AND turn_fingerprint = ? AND resolved_at IS NULL
            ORDER BY id DESC
            LIMIT 1
            """,
            (cid, fp),
        ).fetchone()

    if row is None:
        row = conn.execute(
            """
            SELECT id, pred_quota_5h_p50, pred_quota_5h_p85
            FROM prediction_runs
            WHERE conversation_id = ? AND task_seq = ? AND resolved_at IS NULL
            ORDER BY id DESC
            LIMIT 1
            """,
            (cid, int(task_seq)),
        ).fetchone()

    if row is None:
        # Fallback: latest open row for this exact conversation_id in the last 60 minutes
        cutoff_60m = (datetime.now(timezone.utc) - timedelta(minutes=60)).strftime(
            "%Y-%m-%dT%H:%M:%SZ"
        )
        row = conn.execute(
            """
            SELECT id, pred_quota_5h_p50, pred_quota_5h_p85
            FROM prediction_runs
            WHERE conversation_id = ? AND resolved_at IS NULL AND created_at >= ?
            ORDER BY id DESC
            LIMIT 1
            """,
            (cid, cutoff_60m),
        ).fetchone()

    if row is None:
        return False

    pred_q50 = _safe_float(row["pred_quota_5h_p50"], 0.0)
    pred_q85 = max(pred_q50, _safe_float(row["pred_quota_5h_p85"], pred_q50))
    act_q = max(0.0, _safe_float(actual_quota_5h_pct, 0.0))
    abs_err = abs(pred_q50 - act_q)
    within_p85 = 1 if act_q <= (pred_q85 + 1e-6) else 0

    conn.execute(
        """
        UPDATE prediction_runs
        SET resolved_at = ?,
            actual_usd = ?,
            actual_quota_5h_pct = ?,
            actual_steps = ?,
            actual_duration_sec = ?,
            abs_error_quota_5h = ?,
            within_p85 = ?
        WHERE id = ?
        """,
        (
            _utc_now_iso(),
            round(max(0.0, _safe_float(actual_usd, 0.0)), 6),
            round(act_q, 4),
            max(0, int(actual_steps or 0)),
            round(max(0.0, _safe_float(actual_duration_sec, 0.0)), 2),
            round(abs_err, 4),
            within_p85,
            int(row["id"]),
        ),
    )
    conn.commit()
    return True


def compute_prediction_accuracy(
    conn: sqlite3.Connection,
    days: int = 30,
) -> dict[str, Any]:
    """Compute MAE, P85 coverage, classifier-mode comparison, and last 15 reconciled runs."""
    db._ensure_predictive_tables(conn)
    cutoff = (datetime.now(timezone.utc) - timedelta(days=max(1, int(days)))).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    rows = conn.execute(
        """
        SELECT *
        FROM prediction_runs
        WHERE resolved_at IS NOT NULL AND created_at >= ?
        ORDER BY resolved_at DESC, id DESC
        """,
        (cutoff,),
    ).fetchall()

    pending_row = conn.execute(
        "SELECT COUNT(*) AS c FROM prediction_runs WHERE resolved_at IS NULL AND created_at >= ?",
        (cutoff,),
    ).fetchone()
    pending_count = int(pending_row["c"]) if pending_row is not None else 0

    if not rows:
        return {
            "days": int(days),
            "resolved_count": 0,
            "pending_count": pending_count,
            "mae_quota_5h_pp": None,
            "mae_usd": None,
            "p85_coverage_pct": None,
            "by_classifier_mode": {},
            "recent_runs": [],
        }

    q_errs = [_safe_float(r["abs_error_quota_5h"]) for r in rows]
    usd_errs = [
        abs(_safe_float(r["pred_usd_p50"]) - _safe_float(r["actual_usd"]))
        for r in rows
    ]
    within_hits = sum(1 for r in rows if int(r["within_p85"] or 0) == 1)

    by_mode_raw: dict[str, list[sqlite3.Row]] = {}
    for r in rows:
        mode = str(r["classifier_mode"] or "local_hybrid")
        by_mode_raw.setdefault(mode, []).append(r)

    by_mode: dict[str, dict[str, Any]] = {}
    for mode, m_rows in by_mode_raw.items():
        mq = [_safe_float(r["abs_error_quota_5h"]) for r in m_rows]
        mu = [abs(_safe_float(r["pred_usd_p50"]) - _safe_float(r["actual_usd"])) for r in m_rows]
        mw = sum(1 for r in m_rows if int(r["within_p85"] or 0) == 1)
        by_mode[mode] = {
            "count": len(m_rows),
            "mae_quota_5h_pp": round(sum(mq) / len(mq), 2),
            "mae_usd": round(sum(mu) / len(mu), 4),
            "p85_coverage_pct": round((mw / len(m_rows)) * 100.0, 1),
        }

    recent_runs = [
        {
            "id": int(r["id"]),
            "created_at": str(r["created_at"]),
            "resolved_at": str(r["resolved_at"]),
            "classifier_mode": str(r["classifier_mode"]),
            "conversation_id": str(r["conversation_id"]),
            "task_seq": int(r["task_seq"]),
            "repo_name": str(r["repo_name"] or r["project_name"] or ""),
            "pool": str(r["pool"]),
            "model_id": str(r["model_id"]),
            "inferred_category": str(r["inferred_category"]),
            "complexity_scale": str(r["complexity_scale"]),
            "pred_quota_5h_p50": round(_safe_float(r["pred_quota_5h_p50"]), 2),
            "pred_quota_5h_p85": round(_safe_float(r["pred_quota_5h_p85"]), 2),
            "actual_quota_5h_pct": round(_safe_float(r["actual_quota_5h_pct"]), 2),
            "abs_error_quota_5h": round(_safe_float(r["abs_error_quota_5h"]), 2),
            "within_p85": bool(int(r["within_p85"] or 0)),
        }
        for r in rows[:15]
    ]

    return {
        "days": int(days),
        "resolved_count": len(rows),
        "pending_count": pending_count,
        "mae_quota_5h_pp": round(sum(q_errs) / len(q_errs), 2),
        "mae_usd": round(sum(usd_errs) / len(usd_errs), 4),
        "p85_coverage_pct": round((within_hits / len(rows)) * 100.0, 1),
        "by_classifier_mode": by_mode,
        "recent_runs": recent_runs,
    }
