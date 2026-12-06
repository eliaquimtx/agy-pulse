from __future__ import annotations

import json
import math
import random
import sqlite3
from datetime import datetime, timezone

from core import pricing, quota

LAMBDA_PROFILES: dict[str, float] = {
    "economic": 0.60,
    "balanced": 0.35,
    "max_quality": 0.15,
}

ARCHETYPE_DEFAULT_TIER: dict[str, str] = {
    "plan": "T1",
    "review": "T1",
    "debug": "T2",
    "code_edit": "T2",
    "refactor": "T2",
    "ops": "T3",
    "research": "T4",
    "chat": "T3",
}

_HALF_LIFE_DAYS = 21.0
_COLD_START_MIN_SAMPLES = 10
_COLD_START_PSEUDO_COUNT = 3.0
_POOL_QUOTA_MULTIPLIER: dict[str, float] = {
    "gemini": 1.0,
    "claude_gpt": 1.45,
}
_LEGACY_COLD_START_PREFIXES: tuple[str, ...] = (
    "gemini-2.",
    "gemini-3.",
    "gemini-3-",
)


def context_bucket_for_tokens(context_tokens: int) -> str:
    tokens = max(0, int(context_tokens))
    if tokens < 60_000:
        return "small"
    if tokens < 150_000:
        return "medium"
    return "large"


def _parse_iso_utc(raw: object) -> datetime | None:
    if not raw:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _is_model_eligible(model_id: str, matrix: dict[str, object]) -> bool:
    spec = pricing.resolve_model(model_id, matrix)
    if not spec.priced:
        return False
    if spec.status not in ("active", "restricted"):
        return False
    if spec.pareto_dominated:
        return False
    return True


def _active_eligible_models(matrix: dict[str, object]) -> dict[str, pricing.ModelSpec]:
    models = matrix.get("models")
    eligible: dict[str, pricing.ModelSpec] = {}
    if not isinstance(models, dict):
        return eligible
    for mid in models:
        spec = pricing.resolve_model(str(mid), matrix)
        if spec.priced and spec.status == "active" and not spec.pareto_dominated:
            eligible[spec.model_id] = spec
    return eligible


def _prior_model_for_tier(tier: str, matrix: dict[str, object]) -> tuple[str, str]:
    resolved_tier = tier if tier in ("T1", "T2", "T3", "T4") else "T2"
    tiers_cfg = matrix.get("tiers")
    if isinstance(tiers_cfg, dict):
        tier_info = tiers_cfg.get(resolved_tier)
        if isinstance(tier_info, dict):
            primary = str(tier_info.get("primary") or "").strip().lower()
            if primary and _is_model_eligible(primary, matrix):
                return resolved_tier, primary
            escalation = tier_info.get("escalation")
            if isinstance(escalation, list):
                for cand in escalation:
                    cid = str(cand).strip().lower()
                    if cid and _is_model_eligible(cid, matrix):
                        return resolved_tier, cid

    eligible = _active_eligible_models(matrix)
    for spec in eligible.values():
        if spec.tier == resolved_tier:
            return resolved_tier, spec.model_id
    if eligible:
        first_spec = next(iter(eligible.values()))
        return first_spec.tier, first_spec.model_id
    return resolved_tier, "gemini-4-neon-low"


def _parse_extra(raw: object) -> dict[str, object]:
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            return {}
    return {}


def load_hierarchical_feedback_maps(
    conn: sqlite3.Connection,
) -> tuple[dict[int, int], dict[tuple[str, int], int]]:
    """Return (checklist_ratings_by_step_id, prompt_ratings_by_conv_root)."""
    checklist_ratings: dict[int, int] = {}
    prompt_ratings: dict[tuple[str, int], int] = {}
    try:
        rows = conn.execute(
            """
            SELECT scope_level, conversation_id, root_task_seq, checklist_step_id, rating
            FROM hierarchical_feedback
            WHERE rating IN (1, -1)
            """
        ).fetchall()
    except sqlite3.OperationalError:
        return checklist_ratings, prompt_ratings

    for r in rows:
        scope = str(r["scope_level"] or "").strip().lower()
        rating = int(r["rating"])
        if scope == "checklist":
            sid = int(r["checklist_step_id"] or 0)
            if sid > 0:
                checklist_ratings[sid] = rating
        elif scope == "prompt":
            cid = str(r["conversation_id"] or "")
            rseq = int(r["root_task_seq"] or 0)
            if cid and rseq > 0:
                prompt_ratings[(cid, rseq)] = rating
    return checklist_ratings, prompt_ratings


def resolve_effective_rating(
    task: dict[str, object],
    checklist_ratings: dict[int, int] | None = None,
    prompt_ratings: dict[tuple[str, int], int] | None = None,
) -> tuple[int | None, str]:
    """Resolve hierarchical rating with strict specificity precedence:
    Level 3 (direct task/archetype) > Level 2 (checklist step) > Level 1 (prompt/task group) > implicit.
    """
    extra = _parse_extra(task.get("extra_json"))
    direct = extra.get("user_rating")
    if direct in (1, "1", True):
        return 1, "direct"
    if direct in (-1, "-1", False):
        return -1, "direct"

    if checklist_ratings:
        raw_sid = task.get("checklist_step_id")
        if raw_sid is not None:
            try:
                sid = int(raw_sid)
            except (TypeError, ValueError):
                sid = 0
            if sid > 0 and sid in checklist_ratings:
                return int(checklist_ratings[sid]), "checklist"

    if prompt_ratings:
        cid = str(task.get("conversation_id") or "")
        rseq = int(task.get("root_task_seq") or task.get("task_seq") or 0)
        if cid and rseq > 0 and (cid, rseq) in prompt_ratings:
            return int(prompt_ratings[(cid, rseq)]), "prompt"

    return None, "implicit"


def compute_task_reward(
    task: dict[str, object],
    max_cost_ref: float,
    lam: float,
    *,
    effective_rating: int | None = None,
    rating_source: str | None = None,
) -> tuple[float, float]:
    """Compute (estimated_success_0_1, pareto_reward) using execution, implicit & hierarchical signals."""
    tool_errors = max(0, int(task.get("tool_error_count") or 0))
    user_corrected = bool(int(task.get("user_correction_flag") or 0))
    extra = _parse_extra(task.get("extra_json"))
    exec_outcome = str(extra.get("exec_outcome") or "unknown")
    file_thrash = max(0, int(extra.get("file_thrash") or 0))
    user_rating = effective_rating if effective_rating is not None else extra.get("user_rating")
    src = rating_source or ("direct" if extra.get("user_rating") in (1, -1, "1", "-1", True, False) else "implicit")

    success = 1.0
    if user_corrected:
        success -= 0.40
    if tool_errors > 0:
        success -= min(0.45, 0.15 * tool_errors)
    if exec_outcome == "fail":
        success -= 0.35
    elif exec_outcome == "pass" and not user_corrected:
        success = min(1.0, success + 0.10)
    if file_thrash >= 3:
        success -= min(0.25, 0.08 * (file_thrash - 2))

    # Hierarchical explicit rating overrides noisy heuristics (direct > checklist > prompt)
    pos_floor = 0.95 if src == "direct" else (0.90 if src == "checklist" else 0.88)
    neg_ceil = 0.15 if src == "direct" else (0.22 if src == "checklist" else 0.25)
    if user_rating in (1, "1", True):
        success = max(success, pos_floor)
    elif user_rating in (-1, "-1", False):
        success = min(success, neg_ceil)

    success = max(0.0, min(1.0, success))

    cost = max(
        0.0,
        float(task.get("usd_equivalent") or 0.0)
        + float(task.get("subagent_usd_equivalent") or 0.0),
    )
    norm_cost = min(1.0, cost / max_cost_ref) if max_cost_ref > 0.0 else 0.0
    pareto_reward = max(0.0, min(1.0, success - float(lam) * norm_cost))
    return round(success, 6), round(pareto_reward, 6)


def record_task_feedback(
    conn: sqlite3.Connection,
    task_id: int,
    rating: int,
) -> dict[str, object]:
    """Record or clear 1-click user rating (+1, -1, or 0 to clear) in tasks.extra_json."""
    if rating not in (1, -1, 0):
        raise ValueError("rating must be 1, -1, or 0")
    row = conn.execute("SELECT extra_json FROM tasks WHERE id = ?", (int(task_id),)).fetchone()
    if row is None:
        raise ValueError(f"Task {task_id} not found")
    extra = _parse_extra(row["extra_json"])
    if rating == 0:
        extra.pop("user_rating", None)
        extra.pop("user_rating_at", None)
    else:
        extra["user_rating"] = int(rating)
        extra["user_rating_at"] = _utc_now_iso()
    with conn:
        conn.execute(
            "UPDATE tasks SET extra_json = ?, user_correction_flag = CASE WHEN ? = -1 THEN 1 ELSE user_correction_flag END WHERE id = ?",
            (json.dumps(extra), int(rating), int(task_id)),
        )
        # Invalidate bandit_state so next recommendation reflects the feedback
        conn.execute("DELETE FROM bandit_state")
    return {
        "ok": True,
        "scope_level": "task",
        "task_id": int(task_id),
        "rating": int(rating),
    }


def record_hierarchical_feedback(
    conn: sqlite3.Connection,
    scope_level: str,
    rating: int,
    *,
    task_id: int = 0,
    conversation_id: str = "",
    root_task_seq: int = 0,
    checklist_step_id: int = 0,
) -> dict[str, object]:
    """Record or clear feedback at Level 3 ('task'), Level 2 ('checklist'), or Level 1 ('prompt')."""
    scope = str(scope_level or "task").strip().lower()
    if rating not in (1, -1, 0):
        raise ValueError("rating must be 1, -1, or 0")

    if scope == "task":
        return record_task_feedback(conn, int(task_id), int(rating))

    if scope == "checklist":
        sid = int(checklist_step_id or 0)
        if sid <= 0:
            raise ValueError("checklist_step_id is required for scope_level='checklist'")
        row = conn.execute(
            "SELECT conversation_id, root_task_seq FROM checklist_steps WHERE id = ?",
            (sid,),
        ).fetchone()
        if row is None:
            raise ValueError(f"Checklist step {sid} not found")
        cid = str(row["conversation_id"])
        rseq = int(row["root_task_seq"])
        with conn:
            if rating == 0:
                conn.execute(
                    "DELETE FROM hierarchical_feedback "
                    "WHERE scope_level = 'checklist' AND conversation_id = ? AND root_task_seq = ? AND checklist_step_id = ?",
                    (cid, rseq, sid),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO hierarchical_feedback(
                        scope_level, conversation_id, root_task_seq, checklist_step_id, rating, updated_at
                    ) VALUES ('checklist', ?, ?, ?, ?, ?)
                    ON CONFLICT(scope_level, conversation_id, root_task_seq, checklist_step_id) DO UPDATE SET
                        rating = excluded.rating,
                        updated_at = excluded.updated_at
                    """,
                    (cid, rseq, sid, int(rating), _utc_now_iso()),
                )
            conn.execute("DELETE FROM bandit_state")
        return {
            "ok": True,
            "scope_level": "checklist",
            "conversation_id": cid,
            "root_task_seq": rseq,
            "checklist_step_id": sid,
            "rating": int(rating),
        }

    if scope == "prompt":
        cid = str(conversation_id or "").strip()
        rseq = int(root_task_seq or 0)
        if not cid or rseq <= 0:
            raise ValueError("conversation_id and root_task_seq are required for scope_level='prompt'")
        with conn:
            if rating == 0:
                conn.execute(
                    "DELETE FROM hierarchical_feedback "
                    "WHERE scope_level = 'prompt' AND conversation_id = ? AND root_task_seq = ? AND checklist_step_id = 0",
                    (cid, rseq),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO hierarchical_feedback(
                        scope_level, conversation_id, root_task_seq, checklist_step_id, rating, updated_at
                    ) VALUES ('prompt', ?, ?, 0, ?, ?)
                    ON CONFLICT(scope_level, conversation_id, root_task_seq, checklist_step_id) DO UPDATE SET
                        rating = excluded.rating,
                        updated_at = excluded.updated_at
                    """,
                    (cid, rseq, int(rating), _utc_now_iso()),
                )
            conn.execute("DELETE FROM bandit_state")
        return {
            "ok": True,
            "scope_level": "prompt",
            "conversation_id": cid,
            "root_task_seq": rseq,
            "rating": int(rating),
        }

    raise ValueError(f"Unsupported scope_level: {scope}")


def update_bandit_state(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    gamma: float = 0.95,
) -> int:
    """Recompute discounted EWMA Beta posteriors in bandit_state (excluding subagent sessions)."""
    rows = conn.execute(
        """
        SELECT
            t.conversation_id,
            t.task_seq,
            t.root_task_seq,
            t.checklist_step_id,
            t.task_archetype,
            t.context_after_tokens,
            t.model_id,
            t.tier,
            t.inference_calls,
            t.tool_error_count,
            t.user_correction_flag,
            t.usd_equivalent,
            t.subagent_usd_equivalent,
            t.duration_sec,
            t.started_at,
            t.ended_at,
            t.extra_json
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
        ORDER BY COALESCE(t.ended_at, t.started_at) ASC, t.id ASC
        """
    ).fetchall()

    if not rows:
        conn.execute("DELETE FROM bandit_state")
        conn.commit()
        return 0

    checklist_ratings, prompt_ratings = load_hierarchical_feedback_maps(conn)

    parsed_rows: list[tuple[dict[str, object], datetime | None]] = []
    latest_ts: datetime | None = None
    for row in rows:
        item = dict(row)
        ts = _parse_iso_utc(item.get("ended_at") or item.get("started_at"))
        if ts is not None and (latest_ts is None or ts > latest_ts):
            latest_ts = ts
        parsed_rows.append((item, ts))

    # Group observations chronologically per (task_archetype, context_bucket, tier, model_id).
    arms: dict[tuple[str, str, str, str], dict[str, float | int]] = {}
    for item, ts in parsed_rows:
        model_id = str(item.get("model_id") or "").strip().lower()
        if not model_id:
            continue
        archetype = str(item.get("task_archetype") or "chat").strip().lower() or "chat"
        bucket = context_bucket_for_tokens(int(item.get("context_after_tokens") or 0))
        spec = pricing.resolve_model(model_id, matrix)
        tier = str(item.get("tier") or "").strip().upper()
        if tier not in ("T1", "T2", "T3", "T4"):
            tier = spec.tier if spec.tier in ("T1", "T2", "T3", "T4") else "unknown"

        eff_rating, rating_src = resolve_effective_rating(
            item, checklist_ratings, prompt_ratings
        )
        success, _ = compute_task_reward(
            item,
            max_cost_ref=1.0,
            lam=0.0,
            effective_rating=eff_rating,
            rating_source=rating_src,
        )
        raw_cost = max(
            0.0,
            float(item.get("usd_equivalent") or 0.0)
            + float(item.get("subagent_usd_equivalent") or 0.0),
        )
        # Normalize cost per inference turn so multi-turn tasks don't bias cost comparisons.
        turns = max(1, int(item.get("inference_calls") or 0))
        cost = raw_cost / turns
        duration = max(0.0, float(item.get("duration_sec") or 0.0)) / turns

        age_days = 0.0
        if latest_ts is not None and ts is not None:
            age_days = max(0.0, (latest_ts - ts).total_seconds() / 86400.0)
        time_weight = 0.5 ** (age_days / _HALF_LIFE_DAYS)

        key = (archetype, bucket, tier, model_id)
        state = arms.get(key)
        if state is None:
            arms[key] = {
                "alpha": 1.0 + success * time_weight,
                "beta": 1.0 + (1.0 - success) * time_weight,
                "ewma_cost_usd": cost,
                "ewma_duration_sec": duration,
                "sample_count": 1,
            }
        else:
            state["alpha"] = (
                1.0 + (float(state["alpha"]) - 1.0) * gamma + success * time_weight
            )
            state["beta"] = (
                1.0 + (float(state["beta"]) - 1.0) * gamma + (1.0 - success) * time_weight
            )
            state["ewma_cost_usd"] = (
                gamma * float(state["ewma_cost_usd"]) + (1.0 - gamma) * cost
            )
            state["ewma_duration_sec"] = (
                gamma * float(state["ewma_duration_sec"]) + (1.0 - gamma) * duration
            )
            state["sample_count"] = int(state["sample_count"]) + 1

    now_iso = _utc_now_iso()
    conn.execute("DELETE FROM bandit_state")
    conn.executemany(
        """
        INSERT INTO bandit_state(
            task_archetype, context_bucket, tier, model_id,
            alpha, beta, ewma_cost_usd, ewma_duration_sec, sample_count, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                arch,
                bucket,
                tier,
                mid,
                round(float(st["alpha"]), 6),
                round(float(st["beta"]), 6),
                round(float(st["ewma_cost_usd"]), 6),
                round(float(st["ewma_duration_sec"]), 3),
                int(st["sample_count"]),
                now_iso,
            )
            for (arch, bucket, tier, mid), st in arms.items()
        ],
    )
    conn.commit()
    return len(arms)


def _count_primary_tasks_and_latest(conn: sqlite3.Connection) -> tuple[int, str]:
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS c,
            COALESCE(MAX(COALESCE(t.ended_at, t.started_at)), '') AS latest_ts
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND TRIM(COALESCE(t.model_id, '')) != ''
        """
    ).fetchone()
    if row is None:
        return 0, ""
    return int(row["c"]), str(row["latest_ts"] or "")


def _bandit_state_needs_refresh(
    conn: sqlite3.Connection,
    expected_tasks: int,
    latest_task_ts: str,
) -> bool:
    row = conn.execute(
        """
        SELECT
            COUNT(*) AS arm_count,
            COALESCE(SUM(sample_count), 0) AS total_samples,
            COALESCE(MAX(updated_at), '') AS max_updated_at
        FROM bandit_state
        """
    ).fetchone()
    if row is None or int(row["arm_count"]) == 0:
        return expected_tasks > 0
    if int(row["total_samples"]) != expected_tasks:
        return True
    if latest_task_ts and str(row["max_updated_at"] or "") < latest_task_ts:
        return True
    return False


def _load_arms_for_query(
    conn: sqlite3.Connection,
    archetype: str,
    bucket: str,
) -> list[dict[str, object]]:
    """Load archetype-wide arms with empirical-Bayes shrinkage toward the specific context bucket when N_bucket >= 8."""
    agg_rows = conn.execute(
        """
        SELECT
            task_archetype,
            'all' AS context_bucket,
            tier,
            model_id,
            1.0 + SUM(alpha - 1.0) AS alpha,
            1.0 + SUM(beta - 1.0) AS beta,
            SUM(ewma_cost_usd * sample_count) / NULLIF(SUM(sample_count), 0) AS ewma_cost_usd,
            SUM(ewma_duration_sec * sample_count) / NULLIF(SUM(sample_count), 0) AS ewma_duration_sec,
            SUM(sample_count) AS sample_count
        FROM bandit_state
        WHERE task_archetype = ?
        GROUP BY task_archetype, tier, model_id
        """,
        (archetype,),
    ).fetchall()
    if not agg_rows:
        return []

    bucket_rows = conn.execute(
        """
        SELECT tier, model_id, alpha, beta, ewma_cost_usd, ewma_duration_sec, sample_count
        FROM bandit_state
        WHERE task_archetype = ? AND context_bucket = ?
        """,
        (archetype, bucket),
    ).fetchall()
    by_model_bucket = {
        (str(r["tier"]), str(r["model_id"])): dict(r) for r in bucket_rows
    }

    blended: list[dict[str, object]] = []
    for r in agg_rows:
        item = dict(r)
        key = (str(item["tier"]), str(item["model_id"]))
        b = by_model_bucket.get(key)
        if b is not None and int(b.get("sample_count") or 0) >= 8:
            bn = float(b["sample_count"])
            w = bn / (bn + 8.0)
            item["ewma_cost_usd"] = (
                w * float(b["ewma_cost_usd"] or 0.0)
                + (1.0 - w) * float(item["ewma_cost_usd"] or 0.0)
            )
            item["context_bucket"] = bucket
        blended.append(item)
    return blended


def _tier_aggregate_priors(
    conn: sqlite3.Connection,
) -> dict[str, tuple[float, float]]:
    """Return {tier: (mean_success, mean_cost_usd)} across observed bandit_state rows."""
    rows = conn.execute(
        """
        SELECT
            tier,
            SUM(alpha - 1.0) AS s_pos,
            SUM(beta - 1.0) AS s_neg,
            SUM(ewma_cost_usd * sample_count) / NULLIF(SUM(sample_count), 0) AS avg_cost,
            SUM(sample_count) AS total_n
        FROM bandit_state
        GROUP BY tier
        """
    ).fetchall()
    result: dict[str, tuple[float, float]] = {}
    for r in rows:
        tier = str(r["tier"] or "")
        s_pos = max(0.0, float(r["s_pos"] or 0.0))
        s_neg = max(0.0, float(r["s_neg"] or 0.0))
        denom = s_pos + s_neg
        mean_success = (s_pos / denom) if denom > 0.0 else 0.75
        avg_cost = max(0.0, float(r["avg_cost"] or 0.0))
        if tier and int(r["total_n"] or 0) > 0:
            result[tier] = (mean_success, avg_cost)
    return result


def _maturity_for_samples(arm_samples: int) -> str:
    if arm_samples >= 8:
        return "reliable"
    if arm_samples >= 3:
        return "partial"
    return "learning"


def recommend_model(
    conn: sqlite3.Connection,
    task_archetype: str,
    context_tokens: int,
    matrix: dict[str, object],
    lambda_profile: str = "balanced",
    min_tasks: int = 25,
    rng_seed: int | None = None,
    session_mode: str = "planned",
    is_mixed_scope: bool = False,
) -> dict[str, object]:
    """Recommend an active non-dominated model using Discounted Thompson Sampling."""
    archetype = (task_archetype or "code_edit").strip().lower() or "code_edit"
    bucket = context_bucket_for_tokens(context_tokens)
    profile = lambda_profile if lambda_profile in LAMBDA_PROFILES else "balanced"
    lam = LAMBDA_PROFILES[profile]
    mode_norm = "adhoc" if session_mode == "adhoc" else "planned"
    default_tier = "T2" if (mode_norm == "adhoc" and is_mixed_scope) else ARCHETYPE_DEFAULT_TIER.get(archetype, "T2")
    total_tasks, latest_task_ts = _count_primary_tasks_and_latest(conn)

    if total_tasks < min_tasks:
        prior_tier, prior_model = _prior_model_for_tier(default_tier, matrix)
        prior_spec = pricing.resolve_model(prior_model, matrix)
        return {
            "mode": "prior",
            "maturity": "learning",
            "session_mode": mode_norm,
            "is_mixed_scope": bool(is_mixed_scope),
            "task_archetype": archetype,
            "context_bucket": bucket,
            "lambda_profile": profile,
            "recommended_tier": prior_tier,
            "recommended_model_id": prior_model,
            "recommended_pool": prior_spec.pool,
            "confidence": 0.0,
            "arm_samples": 0,
            "evidence_summary": (
                f"Prior from model-matrix ({total_tasks}/{min_tasks} primary tasks collected)."
            ),
            "estimated_savings_pct": 0.0,
            "estimated_quota_5h_per_turn_pct": 0.0,
            "cold_start_candidate": None,
            "rankings": [],
            "observed_tasks": total_tasks,
            "min_tasks": min_tasks,
        }

    # Keep bandit_state synchronized whenever new primary tasks have arrived.
    if _bandit_state_needs_refresh(conn, total_tasks, latest_task_ts):
        update_bandit_state(conn, matrix)

    raw_arms = _load_arms_for_query(conn, archetype, bucket)
    eligible_arms = [
        arm for arm in raw_arms if _is_model_eligible(str(arm["model_id"]), matrix)
    ]

    if not eligible_arms:
        prior_tier, prior_model = _prior_model_for_tier(default_tier, matrix)
        prior_spec = pricing.resolve_model(prior_model, matrix)
        return {
            "mode": "prior",
            "maturity": "learning",
            "session_mode": mode_norm,
            "is_mixed_scope": bool(is_mixed_scope),
            "task_archetype": archetype,
            "context_bucket": bucket,
            "lambda_profile": profile,
            "recommended_tier": prior_tier,
            "recommended_model_id": prior_model,
            "recommended_pool": prior_spec.pool,
            "confidence": 0.0,
            "arm_samples": 0,
            "evidence_summary": (
                f"Sem observações elegíveis para {archetype}/{bucket}; usando prior da model-matrix ({prior_model})."
            ),
            "estimated_savings_pct": 0.0,
            "estimated_quota_5h_per_turn_pct": 0.0,
            "cold_start_candidate": None,
            "rankings": [],
            "observed_tasks": total_tasks,
            "min_tasks": min_tasks,
        }

    active_acc_row = conn.execute("SELECT id FROM accounts WHERE is_active = 1 LIMIT 1").fetchone()
    active_acc_id = str(active_acc_row["id"]) if active_acc_row else "acc-1"

    # Load whole-task cost & clamped active duration per model for this archetype
    task_stats_rows = conn.execute(
        """
        SELECT
            LOWER(TRIM(t.model_id)) AS mid,
            AVG(t.usd_equivalent + COALESCE(t.subagent_usd_equivalent, 0.0)) AS avg_task_usd,
            AVG(MIN(1800.0, MAX(15.0, COALESCE(t.duration_sec, 60.0)))) AS avg_task_dur_sec
        FROM tasks t
        LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
        WHERE COALESCE(s.is_subagent, 0) = 0
          AND LOWER(TRIM(COALESCE(t.task_archetype, 'chat'))) = ?
        GROUP BY LOWER(TRIM(t.model_id))
        """,
        (archetype,),
    ).fetchall()
    whole_task_by_model: dict[str, tuple[float, float]] = {
        str(r["mid"]): (float(r["avg_task_usd"] or 0.0), float(r["avg_task_dur_sec"] or 60.0))
        for r in task_stats_rows
        if r["mid"]
    }

    # Primal-Dual BwK Shadow Price: read active account's remaining 5h quota per pool
    rem_5h_by_pool: dict[str, float | None] = {"gemini": None, "claude_gpt": None}
    try:
        from core import accounts as _acc_mod

        live_q = quota.compute_live_quota_status(conn, _acc_mod.list_accounts(conn))
        for acc_q in live_q:
            if acc_q.get("account_id") == active_acc_id:
                for w in acc_q.get("windows") or []:  # type: ignore[union-attr]
                    if w.get("window_type") == "5h" and w.get("calibrated"):
                        rem_5h_by_pool[str(w.get("pool"))] = float(
                            w.get("estimated_remaining_pct", w.get("snapshot_pct", 100.0))
                        )
    except Exception:
        pass

    # Evaluate each arm using real calibrated % 5h quota per turn & per whole task.
    def _effective_cost(arm: dict[str, object]) -> tuple[float, float, str, dict[str, object], float, dict[str, object], float]:
        mid = str(arm["model_id"])
        spec = pricing.resolve_model(mid, matrix)
        raw_c = max(0.0, float(arm.get("ewma_cost_usd") or 0.0))
        q_info = quota.estimate_task_quota_deltas(conn, active_acc_id, spec.pool, raw_c, model_id=mid)
        q_pct = float(q_info["pct_5h"] or 0.0)
        mult = _POOL_QUOTA_MULTIPLIER.get(spec.pool, 1.0)
        eff_q = (q_pct if q_pct > 0.0 else raw_c) * mult

        avg_t_usd, avg_t_dur = whole_task_by_model.get(mid, (raw_c, max(15.0, float(arm.get("ewma_duration_sec") or 60.0))))
        if avg_t_usd <= 0.0:
            avg_t_usd = raw_c
        q_task_info = quota.estimate_task_quota_deltas(conn, active_acc_id, spec.pool, avg_t_usd, model_id=mid)
        return raw_c, eff_q, spec.pool, q_info, avg_t_usd, q_task_info, avg_t_dur

    max_cost_ref = max(
        (_effective_cost(arm)[1] for arm in eligible_arms),
        default=0.0,
    )
    tier_priors = _tier_aggregate_priors(conn)

    # Risk-adjusted conservative score (Beta LCB) + BwK Dynamic Shadow Price λ_eff based on remaining 5h quota.
    has_proven_arm = any(int(a.get("sample_count") or 0) >= 3 for a in eligible_arms)
    quota_scale_ref = max(2.0, max_cost_ref)

    scored: list[tuple[int, float, dict[str, object], float, float, float, float, str, dict[str, object], float, dict[str, object], float, float]] = []
    observed_counts: dict[str, int] = {}
    for arm in eligible_arms:
        mid = str(arm["model_id"])
        arm_tier = str(arm.get("tier") or "")
        alpha = max(0.01, float(arm.get("alpha") or 1.0))
        beta = max(0.01, float(arm.get("beta") or 1.0))
        raw_cost, eff_cost, arm_pool, q_info, avg_t_usd, q_task_info, avg_t_dur = _effective_cost(arm)
        sample_n = int(arm.get("sample_count") or 0)
        observed_counts[mid] = sample_n

        # Hierarchical shrinkage: gentle Tier prior when < 10 samples
        if sample_n < _COLD_START_MIN_SAMPLES and arm_tier in tier_priors:
            tier_mean, _ = tier_priors[arm_tier]
            n0 = 3.0 if sample_n < 3 else 2.0
            alpha = alpha + tier_mean * n0
            beta = beta + (1.0 - tier_mean) * n0

        mean_success = alpha / (alpha + beta)
        post_std = math.sqrt((alpha * beta) / (((alpha + beta) ** 2) * (alpha + beta + 1.0)))
        conservative_success = max(0.0, mean_success - 0.85 * post_std)

        # Primal-Dual BwK Shadow Price: scales λ up when remaining 5h quota drops below 50%
        rem_b = rem_5h_by_pool.get(arm_pool)
        if rem_b is not None and rem_b < 50.0:
            scarcity = max(0.0, min(1.0, (50.0 - rem_b) / 50.0))
            lam_eff = lam * (1.0 + 1.2 * scarcity)
        else:
            lam_eff = lam

        # Cost per resolved turn in real % of 5h quota, anchored to >= 2.0% so tiny diffs don't distort accuracy
        resolved_quota_cost = eff_cost / max(0.25, mean_success)
        norm_cost = (resolved_quota_cost / quota_scale_ref) if quota_scale_ref > 0.0 else 0.0
        long_ctx_penalty = 0.12 if (bucket == "large" and arm_tier in ("T3", "T4")) else 0.0
        mixed_penalty = 0.12 if (mode_norm == "adhoc" and is_mixed_scope and arm_tier in ("T3", "T4")) else 0.0
        pareto_score = conservative_success - lam_eff * norm_cost - long_ctx_penalty - mixed_penalty
        proven_flag = 1 if (not has_proven_arm or sample_n >= 3) else 0
        scored.append(
            (proven_flag, pareto_score, arm, mean_success, conservative_success, raw_cost, eff_cost, arm_pool, q_info, avg_t_usd, q_task_info, avg_t_dur, lam_eff)
        )

    scored.sort(key=lambda item: (item[0], item[1], item[3], -item[6]), reverse=True)
    _, _, best_arm, best_mean_success, best_cons_success, best_raw_cost, best_eff_cost, best_pool, best_quota_turn, best_task_usd, best_quota_task, best_task_dur, best_lam_eff = scored[0]
    best_model = str(best_arm["model_id"])
    best_tier = str(best_arm["tier"])
    best_n = int(best_arm.get("sample_count") or 0)

    if max_cost_ref > 0.0:
        estimated_savings_pct = round(
            max(0.0, (max_cost_ref - best_eff_cost) / max_cost_ref * 100.0), 1
        )
    else:
        estimated_savings_pct = 0.0

    confidence = round(min(0.99, best_n / (best_n + 5.0)), 3)
    maturity = _maturity_for_samples(best_n)

    def _cycle_metrics(q_task_pct: float, succ_rate: float, dur_sec: float, rem_pct: float | None) -> tuple[float, float, float, float | None]:
        q_res_task = round(q_task_pct / max(0.25, succ_rate), 2)
        res_per_cycle = round(100.0 / max(0.05, q_res_task), 1) if q_task_pct >= 0.05 else 0.0
        autonomy_h = round((100.0 / max(0.05, q_task_pct)) * (dur_sec / 3600.0), 1) if q_task_pct >= 0.05 else 0.0
        rem_tasks = round(rem_pct / max(0.05, q_task_pct), 1) if (rem_pct is not None and q_task_pct >= 0.05) else None
        return q_res_task, res_per_cycle, autonomy_h, rem_tasks

    best_q_task_pct = float(best_quota_task["pct_5h"] or 0.0)
    best_rem_b = rem_5h_by_pool.get(best_pool)
    best_q_res_task, best_res_cycle, best_auton_h, best_rem_tasks = _cycle_metrics(
        best_q_task_pct, best_cons_success, best_task_dur, best_rem_b
    )

    rankings: list[dict[str, object]] = []
    for _, p_score, arm, m_succ, c_succ, r_cost, e_cost, a_pool, q_arm, t_usd, q_t_arm, t_dur, a_lam in scored[:5]:
        n_obs = int(arm.get("sample_count") or 0)
        q5_turn = float(q_arm["pct_5h"] or 0.0)
        q5_task = float(q_t_arm["pct_5h"] or 0.0)
        eff_q_resolved = round(q5_turn / max(0.1, m_succ), 3)
        q_res_task, res_cycle, auton_h, rem_tasks = _cycle_metrics(
            q5_task, c_succ, t_dur, rem_5h_by_pool.get(a_pool)
        )
        rankings.append(
            {
                "model_id": str(arm["model_id"]),
                "tier": str(arm["tier"]),
                "pool": a_pool,
                "sample_count": n_obs,
                "maturity": _maturity_for_samples(n_obs),
                "success_rate_pct": round(m_succ * 100.0, 1),
                "conservative_success_pct": round(c_succ * 100.0, 1),
                "ewma_cost_per_turn_usd": round(r_cost, 4),
                "ewma_cost_per_task_usd": round(t_usd, 3),
                "quota_5h_per_turn_pct": q5_turn,
                "quota_5h_per_task_pct": q5_task,
                "quota_5h_per_resolved_task_pct": q_res_task,
                "resolved_tasks_per_5h_cycle": res_cycle,
                "autonomy_hours_per_5h_cycle": auton_h,
                "remaining_tasks_now": rem_tasks,
                "quota_source": q_arm["source"],
                "quota_source_label": q_arm["source_label"],
                "quota_is_estimated": q_arm["is_estimated"],
                "effective_quota_per_resolved_pct": eff_q_resolved,
                "effective_cost_ratio": round(
                    (e_cost / max_cost_ref) if max_cost_ref > 0.0 else 0.0, 3
                ),
                "score": round(p_score, 4),
                "confidence": round(min(0.99, n_obs / (n_obs + 5.0)), 3),
            }
        )

    # Identify a stable, deterministic optional test candidate (< 10 observations in this archetype).
    stable_seed = rng_seed if rng_seed is not None else (abs(hash((archetype, total_tasks))) & 0xFFFFFFFF)
    rng = random.Random(stable_seed)
    eligible_catalog = _active_eligible_models(matrix)
    cold_candidates: list[tuple[float, str, int]] = []
    for mid, spec in eligible_catalog.items():
        if mid == best_model:
            continue
        if mid.startswith(_LEGACY_COLD_START_PREFIXES):
            continue
        obs_n = observed_counts.get(mid, 0)
        if obs_n >= _COLD_START_MIN_SAMPLES:
            continue
        if spec.tier not in tier_priors and spec.tier != best_tier:
            continue
        tier_mean, tier_cost = tier_priors.get(spec.tier, (best_mean_success, best_raw_cost))
        alpha_cs = 1.0 + tier_mean * _COLD_START_PSEUDO_COUNT
        beta_cs = 1.0 + (1.0 - tier_mean) * _COLD_START_PSEUDO_COUNT
        cs_sample = rng.betavariate(alpha_cs, beta_cs)
        q_cs = quota.estimate_task_quota_deltas(conn, active_acc_id, spec.pool, tier_cost, model_id=mid)
        norm_cs_cost = (float(q_cs["pct_5h"] or 0.0) / max_cost_ref) if max_cost_ref > 0.0 else 0.0
        tier_bonus = 0.05 if spec.tier == best_tier else 0.0
        cs_score = cs_sample - lam * norm_cs_cost + tier_bonus
        cold_candidates.append((cs_score, mid, obs_n))

    cold_candidates.sort(key=lambda item: item[0], reverse=True)
    cold_start_candidate = cold_candidates[0][1] if cold_candidates else None
    cold_start_samples = cold_candidates[0][2] if cold_candidates else 0
    cold_start_reason = (
        f"Tem apenas {cold_start_samples} tarefa(s) registrada(s) em '{archetype}'. "
        f"Testar ocasionalmente ajuda o motor a confirmar se gasta menos cota sem perder acerto."
        if cold_start_candidate
        else None
    )

    q_src_lbl = str(best_quota_task.get("source_label") or "Estimado")
    pool_note = " [Pool Claude — cota semanal restrita]" if best_pool == "claude_gpt" else ""
    mode_tag = "Avulso/Misto" if (mode_norm == "adhoc" and is_mixed_scope) else ("Avulso" if mode_norm == "adhoc" else "Plano")
    bwk_note = (
        f" · BwK ativo (cota restante {best_rem_b:.0f}% → ~{best_rem_tasks:.0f} tarefas restantes)"
        if (best_rem_b is not None and best_rem_tasks is not None)
        else ""
    )
    evidence_summary = (
        f"Melhor equilíbrio ({profile}, {mode_tag}): {best_model} ({best_tier}){pool_note} "
        f"para {archetype} — {best_n} tarefas, {best_mean_success * 100:.0f}% acerto, "
        f"~{best_q_task_pct:.2f}% da cota 5h/tarefa (~{best_q_res_task:.2f}%/acerto · "
        f"~{best_res_cycle:.0f} acertos e ~{best_auton_h:.1f}h por ciclo) [{q_src_lbl}] "
        f"(ref. API: ${best_task_usd:.2f}/tarefa · ${best_raw_cost:.3f}/turno){bwk_note}."
    )

    return {
        "mode": "bandit",
        "maturity": maturity,
        "session_mode": mode_norm,
        "is_mixed_scope": bool(is_mixed_scope),
        "task_archetype": archetype,
        "context_bucket": bucket,
        "lambda_profile": profile,
        "effective_lambda": round(best_lam_eff, 3),
        "remaining_quota_pct": round(best_rem_b, 1) if best_rem_b is not None else None,
        "recommended_tier": best_tier,
        "recommended_model_id": best_model,
        "recommended_pool": best_pool,
        "confidence": confidence,
        "arm_samples": best_n,
        "evidence_summary": evidence_summary,
        "estimated_savings_pct": estimated_savings_pct,
        "estimated_quota_5h_per_turn_pct": best_quota_turn["pct_5h"],
        "estimated_quota_5h_per_task_pct": best_q_task_pct,
        "estimated_quota_5h_per_resolved_task_pct": best_q_res_task,
        "estimated_task_usd": round(best_task_usd, 3),
        "resolved_tasks_per_5h_cycle": best_res_cycle,
        "autonomy_hours_per_5h_cycle": best_auton_h,
        "remaining_tasks_now": best_rem_tasks,
        "quota_source": best_quota_task["source"],
        "quota_source_label": q_src_lbl,
        "quota_is_estimated": best_quota_task["is_estimated"],
        "cold_start_candidate": cold_start_candidate,
        "cold_start_samples": cold_start_samples,
        "cold_start_reason": cold_start_reason,
        "rankings": rankings,
        "observed_tasks": total_tasks,
        "min_tasks": min_tasks,
    }
