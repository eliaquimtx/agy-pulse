from __future__ import annotations

import json
import math
import random
import sqlite3
from datetime import datetime, timezone

from core import orchestration, pricing, priors, quota, taxonomy

LAMBDA_PROFILES: dict[str, float] = {
    "auto": 0.42,
    "frugal": 0.72,
    "economic": 0.72,
    "balanced": 0.48,
    "quality": 0.15,
    "max_quality": 0.15,
}

_AUTO_HIGH_STAKES_KEYS: frozenset[str] = frozenset({
    "plan",
    "review",
    "plan_design",
    "architecture",
    "security",
    "debug_fix",
})

_AUTO_LIGHT_KEYS: frozenset[str] = frozenset({
    "chat",
    "ops",
    "research",
    "docs_config",
})


def _resolve_effective_lambda(
    profile: str,
    *,
    scope_key: str = "",
    context_tokens: int = 0,
    bwk_windows: dict[str, dict[str, object]] | None = None,
) -> float:
    """Resolve cost-vs-accuracy lambda; for 'auto', adapts to task stakes, context load, and quota headroom."""
    base = LAMBDA_PROFILES.get(profile, LAMBDA_PROFILES["balanced"])
    if profile != "auto":
        return base

    lam = base
    key = str(scope_key or "").strip().lower()
    if key in _AUTO_HIGH_STAKES_KEYS:
        lam -= 0.12
    elif key in _AUTO_LIGHT_KEYS:
        lam += 0.14

    ctx = max(0, int(context_tokens or 0))
    if ctx >= 150_000:
        lam -= 0.08
    elif ctx >= 80_000:
        lam -= 0.04

    if isinstance(bwk_windows, dict):
        rem_vals: list[float] = []
        for pool_win in bwk_windows.values():
            if not isinstance(pool_win, dict):
                continue
            for wk in ("5h", "weekly"):
                w_obj = pool_win.get(wk)
                if isinstance(w_obj, dict) and w_obj.get("calibrated"):
                    rv = w_obj.get("estimated_remaining_pct")
                    if rv is not None:
                        try:
                            rem_vals.append(float(rv))
                        except (TypeError, ValueError):
                            pass
        if rem_vals:
            min_rem = min(rem_vals)
            if min_rem <= 15.0:
                lam += 0.18
            elif min_rem <= 30.0:
                lam += 0.10
            elif min_rem >= 75.0:
                lam -= 0.05

    return round(max(0.15, min(0.72, lam)), 3)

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


ARCHETYPE_ALIASES: dict[str, str] = {
    "planning": "plan",
}


def normalize_archetype(arch: object, default: str = "chat") -> str:
    raw = str(arch or "").strip().lower()
    if not raw:
        return default
    return ARCHETYPE_ALIASES.get(raw, raw)


def context_bucket_for_tokens(context_tokens: int) -> str:
    tokens = max(0, int(context_tokens))
    if tokens < 60_000:
        return "small"
    if tokens < 150_000:
        return "medium"
    if tokens < 250_000:
        return "large"
    return "xlarge"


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
    parsed = orchestration.parse_composite_arm(model_id)
    if parsed is not None:
        if parsed["kind"] == "orchestrator":
            p_spec = pricing.resolve_model(parsed["planner"], matrix)
            e_spec = pricing.resolve_model(parsed["executor"], matrix)
            return bool(
                p_spec.priced
                and e_spec.priced
                and p_spec.status in ("active", "restricted")
                and e_spec.status in ("active", "restricted")
            )
        return parsed["kind"] == "swarm"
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
    if task.get("semantic_correction_flag") is not None:
        user_corrected = bool(int(task.get("semantic_correction_flag") or 0))
    else:
        user_corrected = bool(int(task.get("user_correction_flag") or 0))
    extra = _parse_extra(task.get("extra_json"))
    exec_outcome = str(extra.get("exec_outcome") or "unknown")
    if exec_outcome == "tdd_pass":
        tool_errors = max(0, int(extra.get("non_tdd_tool_errors") or 0))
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
    elif exec_outcome in ("pass", "tdd_pass") and not user_corrected:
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
            t.execution_mode,
            t.orchestrator_profile,
            t.extra_json,
            t.prompt_preview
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
        archetype = normalize_archetype(item.get("task_archetype"), default="chat")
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
    _update_hierarchy_state(
        conn,
        parsed_rows=parsed_rows,
        checklist_ratings=checklist_ratings,
        prompt_ratings=prompt_ratings,
        latest_ts=latest_ts,
        matrix=matrix,
        gamma=gamma,
        now_iso=now_iso,
    )
    return len(arms)


_HIER_SHRINKAGE_KAPPA = 6.0


def _update_hierarchy_state(
    conn: sqlite3.Connection,
    parsed_rows: list[tuple[dict[str, object], datetime | None]],
    checklist_ratings: dict[int, int],
    prompt_ratings: dict[tuple[str, int], int],
    latest_ts: datetime | None,
    matrix: dict[str, object],
    gamma: float,
    now_iso: str,
) -> int:
    """Populate bandit_hierarchy_state across L1 (task_category), L2 (step_category), and L3 (archetype)."""
    from core import transcript as _tr_mod

    # Ensure checklist_steps.step_category and tasks.task_category are populated lazily if missing
    uncat_steps = conn.execute(
        "SELECT COUNT(*) AS c FROM checklist_steps WHERE COALESCE(step_category, '') = ''"
    ).fetchone()
    uncat_tasks = conn.execute(
        "SELECT COUNT(*) AS c FROM tasks WHERE COALESCE(task_category, '') = ''"
    ).fetchone()
    if (uncat_steps and int(uncat_steps["c"]) > 0) or (uncat_tasks and int(uncat_tasks["c"]) > 0):
        _tr_mod.backfill_taxonomy_categories(conn, force=False)

    # Load step_category map for checklist_steps and task_category map for tasks
    step_cat_by_id: dict[int, str] = {
        int(r["id"]): str(r["step_category"] or "backend_logic")
        for r in conn.execute("SELECT id, step_category FROM checklist_steps").fetchall()
    }
    task_cat_by_key: dict[tuple[str, int], str] = {}
    for r in conn.execute(
        "SELECT conversation_id, task_seq, task_category FROM tasks WHERE COALESCE(task_category, '') != ''"
    ).fetchall():
        task_cat_by_key[(str(r["conversation_id"]), int(r["task_seq"]))] = str(r["task_category"])

    active_acc_row = conn.execute("SELECT id FROM accounts WHERE is_active = 1 LIMIT 1").fetchone()
    active_acc_id = str(active_acc_row["id"]) if active_acc_row else "acc-1"

    hier: dict[tuple[str, str, str, str], dict[str, float | int | str]] = {}

    def _accumulate(
        scope_level: str,
        scope_key: str,
        context_bucket: str,
        model_id: str,
        tier: str,
        success: float,
        obs_weight: float,
        cost_usd: float,
        quota_5h_pct: float,
        is_direct_vote: bool,
        is_inherited_vote: bool,
        steps_in_unit: float = 1.0,
        turns_in_unit: float = 1.0,
    ) -> None:
        key = (scope_level, scope_key, context_bucket, model_id)
        st = hier.get(key)
        if st is None:
            hier[key] = {
                "tier": tier,
                "alpha": 1.0 + success * obs_weight,
                "beta": 1.0 + (1.0 - success) * obs_weight,
                "n_samples": 1,
                "n_direct_votes": 1 if is_direct_vote else 0,
                "n_inherited_votes": 1 if is_inherited_vote else 0,
                "ewma_cost_usd": cost_usd,
                "ewma_quota_5h_pct": quota_5h_pct,
                "avg_steps_per_unit": steps_in_unit,
                "avg_turns_per_unit": turns_in_unit,
            }
        else:
            st["alpha"] = 1.0 + (float(st["alpha"]) - 1.0) * gamma + success * obs_weight
            st["beta"] = 1.0 + (float(st["beta"]) - 1.0) * gamma + (1.0 - success) * obs_weight
            st["n_samples"] = int(st["n_samples"]) + 1
            if is_direct_vote:
                st["n_direct_votes"] = int(st["n_direct_votes"]) + 1
            if is_inherited_vote:
                st["n_inherited_votes"] = int(st["n_inherited_votes"]) + 1
            st["ewma_cost_usd"] = gamma * float(st["ewma_cost_usd"]) + (1.0 - gamma) * cost_usd
            st["ewma_quota_5h_pct"] = gamma * float(st["ewma_quota_5h_pct"]) + (1.0 - gamma) * quota_5h_pct
            n_cur = int(st["n_samples"])
            st["avg_steps_per_unit"] = (
                (float(st["avg_steps_per_unit"]) * (n_cur - 1) + steps_in_unit) / n_cur
            )
            st["avg_turns_per_unit"] = (
                (float(st["avg_turns_per_unit"]) * (n_cur - 1) + turns_in_unit) / n_cur
            )

    # Accumulators for L2 (checklist step units) and L1 (whole root task units)
    step_units: dict[tuple[str, int, int], list[tuple[dict[str, object], datetime | None, float, str, float, float]]] = {}
    root_units: dict[tuple[str, int], list[tuple[dict[str, object], datetime | None, float, str, float, float]]] = {}

    for item, ts in parsed_rows:
        model_id = str(item.get("model_id") or "").strip().lower()
        if not model_id:
            continue
        archetype = normalize_archetype(item.get("task_archetype"), default="chat")
        bucket = context_bucket_for_tokens(int(item.get("context_after_tokens") or 0))
        spec = pricing.resolve_model(model_id, matrix)
        tier = str(item.get("tier") or "").strip().upper()
        if tier not in ("T1", "T2", "T3", "T4"):
            tier = spec.tier if spec.tier in ("T1", "T2", "T3", "T4") else "unknown"

        eff_rating, rating_src = resolve_effective_rating(item, checklist_ratings, prompt_ratings)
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
        q_info = quota.estimate_task_quota_deltas(conn, active_acc_id, spec.pool, raw_cost, model_id=model_id)
        q_pct = float(q_info.get("pct_5h") or 0.0)

        age_days = 0.0
        if latest_ts is not None and ts is not None:
            age_days = max(0.0, (latest_ts - ts).total_seconds() / 86400.0)
        time_weight = 0.5 ** (age_days / _HALF_LIFE_DAYS)
        vote_mult = 1.0 if rating_src == "direct" else (0.65 if rating_src in ("checklist", "prompt") else 0.85)
        obs_w = time_weight * vote_mult
        turns = max(1, int(item.get("inference_calls") or 1))

        # Level 3: archetype (both context-specific bucket and 'all')
        for bkt in (bucket, "all"):
            _accumulate(
                "archetype",
                archetype,
                bkt,
                model_id,
                tier,
                success,
                obs_w,
                raw_cost,
                q_pct,
                is_direct_vote=(rating_src == "direct"),
                is_inherited_vote=(rating_src in ("checklist", "prompt")),
                steps_in_unit=1.0,
                turns_in_unit=float(turns),
            )
            # Composite arm (Phase C): record Orchestrator / Swarm arm alongside individual model
            exec_mode = str(item.get("execution_mode") or "single").strip().lower()
            orch_prof = str(item.get("orchestrator_profile") or "").strip().lower()
            if exec_mode in ("orchestrator", "swarm") and orchestration.is_composite_arm(orch_prof):
                comp_tier = "ORCH" if exec_mode == "orchestrator" else "SWARM"
                _accumulate(
                    "archetype",
                    archetype,
                    bkt,
                    orch_prof,
                    comp_tier,
                    success,
                    obs_w,
                    raw_cost,
                    q_pct,
                    is_direct_vote=(rating_src == "direct"),
                    is_inherited_vote=(rating_src in ("checklist", "prompt")),
                    steps_in_unit=1.0,
                    turns_in_unit=float(turns),
                )

        conv_id = str(item.get("conversation_id") or "")
        tseq = int(item.get("task_seq") or 0)
        rseq = int(item.get("root_task_seq") or 0) or tseq
        cs_id = item.get("checklist_step_id")
        if cs_id is not None:
            step_units.setdefault((conv_id, rseq, int(cs_id)), []).append(
                (item, ts, success, rating_src, raw_cost, q_pct)
            )
        root_units.setdefault((conv_id, rseq), []).append(
            (item, ts, success, rating_src, raw_cost, q_pct)
        )

    # Supplement Level 2 step_units from steps_rollup.checklist_step_id so multi-step continuous turns
    # (where 1 task covers N checklist steps) also feed real per-step cost/model/votes into HierTS L2
    try:
        sr_step_rows = conn.execute(
            """
            SELECT
                sr.conversation_id,
                cs.root_task_seq,
                sr.checklist_step_id,
                LOWER(TRIM(sr.model_id)) AS model_id,
                COUNT(*) AS calls,
                COALESCE(SUM(sr.step_usd), 0.0) AS usd,
                COALESCE(SUM(sr.tool_error), 0) AS errs,
                MAX(sr.ts) AS last_ts
            FROM steps_rollup sr
            JOIN checklist_steps cs ON cs.id = sr.checklist_step_id
            LEFT JOIN sessions s ON s.conversation_id = sr.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND sr.checklist_step_id IS NOT NULL
              AND TRIM(sr.model_id) != ''
            GROUP BY sr.conversation_id, cs.root_task_seq, sr.checklist_step_id, LOWER(TRIM(sr.model_id))
            """
        ).fetchall()
        for srr in sr_step_rows:
            ukey = (str(srr["conversation_id"]), int(srr["root_task_seq"]), int(srr["checklist_step_id"]))
            if ukey in step_units:
                continue
            mid_s = str(srr["model_id"] or "")
            u_usd = float(srr["usd"] or 0.0)
            spec_s = pricing.resolve_model(mid_s, matrix)
            q_s = float(quota.estimate_task_quota_deltas(conn, active_acc_id, spec_s.pool, u_usd, model_id=mid_s).get("pct_5h") or 0.0)
            errs_s = int(srr["errs"] or 0)
            succ_s = max(0.25, 1.0 - min(0.45, 0.15 * errs_s))
            ts_s = _parse_iso_utc(str(srr["last_ts"] or ""))
            step_units.setdefault(ukey, []).append(
                ({"model_id": mid_s, "orchestrator_profile": ""}, ts_s, succ_s, "implicit", u_usd, q_s)
            )
    except sqlite3.OperationalError:
        pass

    # Level 2: checklist step categories (aggregated per checklist step unit)
    for (conv_id, rseq, cs_id), entries in sorted(
        step_units.items(),
        key=lambda kv: max((e[1] for e in kv[1] if e[1] is not None), default=datetime.min.replace(tzinfo=timezone.utc)),
    ):
        step_cat = step_cat_by_id.get(cs_id, "backend_logic")
        usd_by_model: dict[str, float] = {}
        total_usd = 0.0
        total_q = 0.0
        latest_unit_ts: datetime | None = None
        for it, ts, _s, _rsrc, r_usd, r_q in entries:
            mid = str(it.get("model_id") or "").strip().lower()
            usd_by_model[mid] = usd_by_model.get(mid, 0.0) + max(0.0001, r_usd)
            total_usd += r_usd
            total_q += r_q
            if ts is not None and (latest_unit_ts is None or ts > latest_unit_ts):
                latest_unit_ts = ts
        dom_model = max(usd_by_model.items(), key=lambda kv: kv[1])[0]
        spec = pricing.resolve_model(dom_model, matrix)
        tier = spec.tier if spec.tier in ("T1", "T2", "T3", "T4") else "unknown"

        direct_step_rating = checklist_ratings.get(cs_id)
        inherited_prompt_rating = prompt_ratings.get((conv_id, rseq))
        if direct_step_rating in (1, -1):
            unit_success = 0.96 if direct_step_rating > 0 else 0.04
            vote_mult = 1.0
            is_dir, is_inh = True, False
        elif inherited_prompt_rating in (1, -1):
            unit_success = 0.90 if inherited_prompt_rating > 0 else 0.10
            vote_mult = 0.65
            is_dir, is_inh = False, True
        else:
            unit_success = sum(e[2] for e in entries) / max(1, len(entries))
            vote_mult = 0.85
            is_dir, is_inh = False, False

        age_days = 0.0
        if latest_ts is not None and latest_unit_ts is not None:
            age_days = max(0.0, (latest_ts - latest_unit_ts).total_seconds() / 86400.0)
        obs_w = (0.5 ** (age_days / _HALF_LIFE_DAYS)) * vote_mult

        _accumulate(
            "step_category",
            step_cat,
            "all",
            dom_model,
            tier,
            unit_success,
            obs_w,
            total_usd,
            total_q,
            is_direct_vote=is_dir,
            is_inherited_vote=is_inh,
            steps_in_unit=1.0,
            turns_in_unit=float(len(entries)),
        )
        # Composite arm accumulation at L2 (step_category)
        comp_profiles = [
            str(it.get("orchestrator_profile") or "").strip().lower()
            for it, *_ in entries
            if orchestration.is_composite_arm(str(it.get("orchestrator_profile") or ""))
        ]
        if comp_profiles:
            dom_comp = max(set(comp_profiles), key=comp_profiles.count)
            comp_tier = "ORCH" if dom_comp.startswith("orch:") else "SWARM"
            _accumulate(
                "step_category",
                step_cat,
                "all",
                dom_comp,
                comp_tier,
                unit_success,
                obs_w,
                total_usd,
                total_q,
                is_direct_vote=is_dir,
                is_inherited_vote=is_inh,
                steps_in_unit=1.0,
                turns_in_unit=float(len(entries)),
            )

    # Level 1: whole root task categories (aggregated per (conversation_id, root_task_seq))
    for (conv_id, rseq), entries in sorted(
        root_units.items(),
        key=lambda kv: max((e[1] for e in kv[1] if e[1] is not None), default=datetime.min.replace(tzinfo=timezone.utc)),
    ):
        first_item = entries[0][0]
        t_cat = task_cat_by_key.get((conv_id, int(first_item.get("task_seq") or rseq)), "")
        if not t_cat:
            t_cat = taxonomy.classify_task_category(
                str(first_item.get("prompt_preview") or ""),
                archetypes=[str(e[0].get("task_archetype") or "") for e in entries],
            )
        usd_by_model = {}
        total_usd = 0.0
        total_q = 0.0
        distinct_steps: set[int] = set()
        latest_unit_ts = None
        for it, ts, _s, _rsrc, r_usd, r_q in entries:
            mid = str(it.get("model_id") or "").strip().lower()
            usd_by_model[mid] = usd_by_model.get(mid, 0.0) + max(0.0001, r_usd)
            total_usd += r_usd
            total_q += r_q
            if it.get("checklist_step_id") is not None:
                distinct_steps.add(int(it["checklist_step_id"]))
            if ts is not None and (latest_unit_ts is None or ts > latest_unit_ts):
                latest_unit_ts = ts
        dom_model = max(usd_by_model.items(), key=lambda kv: kv[1])[0]
        spec = pricing.resolve_model(dom_model, matrix)
        tier = spec.tier if spec.tier in ("T1", "T2", "T3", "T4") else "unknown"

        direct_prompt_rating = prompt_ratings.get((conv_id, rseq))
        if direct_prompt_rating in (1, -1):
            unit_success = 0.96 if direct_prompt_rating > 0 else 0.04
            vote_mult = 1.0
            is_dir = True
        else:
            unit_success = sum(e[2] for e in entries) / max(1, len(entries))
            vote_mult = 0.85
            is_dir = False

        age_days = 0.0
        if latest_ts is not None and latest_unit_ts is not None:
            age_days = max(0.0, (latest_ts - latest_unit_ts).total_seconds() / 86400.0)
        obs_w = (0.5 ** (age_days / _HALF_LIFE_DAYS)) * vote_mult

        _accumulate(
            "task_category",
            t_cat,
            "all",
            dom_model,
            tier,
            unit_success,
            obs_w,
            total_usd,
            total_q,
            is_direct_vote=is_dir,
            is_inherited_vote=False,
            steps_in_unit=float(max(1, len(distinct_steps))),
            turns_in_unit=float(len(entries)),
        )
        # Composite arm accumulation at L1 (task_category)
        comp_profiles_l1 = [
            str(it.get("orchestrator_profile") or "").strip().lower()
            for it, *_ in entries
            if orchestration.is_composite_arm(str(it.get("orchestrator_profile") or ""))
        ]
        if comp_profiles_l1:
            dom_comp_l1 = max(set(comp_profiles_l1), key=comp_profiles_l1.count)
            comp_tier_l1 = "ORCH" if dom_comp_l1.startswith("orch:") else "SWARM"
            _accumulate(
                "task_category",
                t_cat,
                "all",
                dom_comp_l1,
                comp_tier_l1,
                unit_success,
                obs_w,
                total_usd,
                total_q,
                is_direct_vote=is_dir,
                is_inherited_vote=False,
                steps_in_unit=float(max(1, len(distinct_steps))),
                turns_in_unit=float(len(entries)),
            )

    conn.execute("DELETE FROM bandit_hierarchy_state")
    conn.executemany(
        """
        INSERT INTO bandit_hierarchy_state(
            scope_level, scope_key, context_bucket, tier, model_id,
            alpha, beta, n_samples, n_direct_votes, n_inherited_votes,
            ewma_cost_usd, ewma_quota_5h_pct, avg_steps_per_unit, avg_turns_per_unit,
            updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            (
                sl,
                sk,
                cb,
                str(st["tier"]),
                mid,
                round(float(st["alpha"]), 6),
                round(float(st["beta"]), 6),
                int(st["n_samples"]),
                int(st["n_direct_votes"]),
                int(st["n_inherited_votes"]),
                round(float(st["ewma_cost_usd"]), 6),
                round(float(st["ewma_quota_5h_pct"]), 4),
                round(float(st["avg_steps_per_unit"]), 2),
                round(float(st["avg_turns_per_unit"]), 2),
                now_iso,
            )
            for (sl, sk, cb, mid), st in hier.items()
        ],
    )
    conn.commit()
    return len(hier)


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
    bucket_rows = (
        conn.execute(
            """
            SELECT tier, model_id, alpha, beta, ewma_cost_usd, ewma_duration_sec, sample_count
            FROM bandit_state
            WHERE task_archetype = ? AND context_bucket = ?
            """,
            (archetype, bucket),
        ).fetchall()
        if agg_rows
        else []
    )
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
            w_b = bn / (bn + 6.0)
            w_c = bn / (bn + 8.0)
            agg_a = max(1.0, float(item["alpha"] or 1.0))
            agg_b = max(1.0, float(item["beta"] or 1.0))
            agg_mean = agg_a / max(0.01, agg_a + agg_b)
            b_a = max(1.0, float(b["alpha"] or 1.0))
            b_b = max(1.0, float(b["beta"] or 1.0))
            b_mean = b_a / max(0.01, b_a + b_b)
            shrunk_mean = max(0.01, min(0.99, w_b * b_mean + (1.0 - w_b) * agg_mean))
            n_eff = max(2.0, (b_a + b_b - 2.0) + (1.0 - w_b) * min(12.0, max(0.0, agg_a + agg_b - 2.0)))
            item["alpha"] = 1.0 + shrunk_mean * n_eff
            item["beta"] = 1.0 + (1.0 - shrunk_mean) * n_eff
            item["ewma_cost_usd"] = (
                w_c * float(b["ewma_cost_usd"] or 0.0)
                + (1.0 - w_c) * float(item["ewma_cost_usd"] or 0.0)
            )
            item["context_bucket"] = bucket
        blended.append(item)

    # Blend shipped warm-start priors when local observations are below _COLD_START_MIN_SAMPLES
    shipped_arms = priors.load_shipped_priors().get("bandit_arms") or []
    if shipped_arms:
        shipped_by_model: dict[str, dict[str, object]] = {}
        for sa in shipped_arms:
            if str(sa.get("archetype") or "") != archetype:
                continue
            mid = str(sa.get("model_id") or "")
            if not mid:
                continue
            sa_bucket = str(sa.get("context_bucket") or "all")
            if sa_bucket == bucket or mid not in shipped_by_model:
                shipped_by_model[mid] = sa

        local_by_model = {str(item["model_id"]): item for item in blended}
        local_total_n = sum(int(item.get("sample_count") or 0) for item in blended)
        for mid, sa in shipped_by_model.items():
            sa_alpha = max(1.0, float(sa.get("alpha") or 1.0))
            sa_beta = max(1.0, float(sa.get("beta") or 1.0))
            sa_cost = max(0.0, float(sa.get("avg_cost_usd") or 0.0))
            sa_dur = max(0.0, float(sa.get("avg_duration_sec") or 0.0))
            sa_weight = max(0.0, float(sa.get("weight") or (sa_alpha + sa_beta - 2.0)))
            local_item = local_by_model.get(mid)
            if local_item is None:
                if local_total_n >= _COLD_START_MIN_SAMPLES:
                    continue
                scale = max(0.0, 1.0 - (local_total_n / float(_COLD_START_MIN_SAMPLES)))
                blended.append(
                    {
                        "task_archetype": archetype,
                        "context_bucket": str(sa.get("context_bucket") or bucket),
                        "tier": str(sa.get("tier") or ""),
                        "model_id": mid,
                        "alpha": 1.0 + (sa_alpha - 1.0) * scale,
                        "beta": 1.0 + (sa_beta - 1.0) * scale,
                        "ewma_cost_usd": sa_cost,
                        "ewma_duration_sec": sa_dur,
                        "sample_count": 0,
                        "is_shipped_prior": True,
                    }
                )
            else:
                local_n = int(local_item.get("sample_count") or 0)
                if local_n < _COLD_START_MIN_SAMPLES:
                    scale = max(0.0, 1.0 - (local_n / float(_COLD_START_MIN_SAMPLES)))
                    local_item["alpha"] = float(local_item.get("alpha") or 1.0) + (sa_alpha - 1.0) * scale
                    local_item["beta"] = float(local_item.get("beta") or 1.0) + (sa_beta - 1.0) * scale
                    eff_w = sa_weight * scale
                    if local_n + eff_w > 0:
                        local_item["ewma_cost_usd"] = (
                            float(local_item.get("ewma_cost_usd") or 0.0) * local_n + sa_cost * eff_w
                        ) / (local_n + eff_w)
                        local_item["ewma_duration_sec"] = (
                            float(local_item.get("ewma_duration_sec") or 0.0) * local_n + sa_dur * eff_w
                        ) / (local_n + eff_w)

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
    archetype = normalize_archetype(task_archetype, default="code_edit")
    bucket = context_bucket_for_tokens(context_tokens)
    profile = lambda_profile if lambda_profile in LAMBDA_PROFILES else "balanced"
    lam = _resolve_effective_lambda(profile, scope_key=archetype, context_tokens=context_tokens)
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

    # Primal-Dual BwK Shadow Price: read active account's remaining 5h quota + reset_time per pool
    _, bwk_state_by_pool = _active_bwk_state_by_pool(conn)
    rem_5h_by_pool: dict[str, float | None] = {
        pool: (float(st["rem_pct"]) if st.get("rem_pct") is not None else None)
        for pool, st in bwk_state_by_pool.items()
    }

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

        # Primal-Dual BwK Shadow Price with Time-to-Reset Pacer
        pool_bwk = bwk_state_by_pool.get(arm_pool) or {}
        pacer = compute_bwk_pacer(
            rem_pct=pool_bwk.get("rem_pct"),  # type: ignore[arg-type]
            reset_time=pool_bwk.get("reset_time"),  # type: ignore[arg-type]
            concurrency_n=int(pool_bwk.get("concurrency_n") or 1),
            velocity_pct_per_hour=pool_bwk.get("velocity_pct_per_hour"),  # type: ignore[arg-type]
            inflight_reserved_pct=float(pool_bwk.get("inflight_reserved_pct") or 0.0),
        )
        lam_eff = lam * float(pacer["pressure"])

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


def _load_hierarchy_arms(
    conn: sqlite3.Connection,
    scope_level: str,
    scope_key: str,
    context_bucket: str = "all",
) -> dict[str, dict[str, object]]:
    rows = conn.execute(
        """
        SELECT scope_level, scope_key, context_bucket, tier, model_id,
               alpha, beta, n_samples, n_direct_votes, n_inherited_votes,
               ewma_cost_usd, ewma_quota_5h_pct, avg_steps_per_unit, avg_turns_per_unit
        FROM bandit_hierarchy_state
        WHERE scope_level = ? AND scope_key = ? AND context_bucket = ?
        """,
        (scope_level, scope_key, context_bucket),
    ).fetchall()
    result = {str(r["model_id"]): dict(r) for r in rows}
    local_total_n = sum(int(v.get("n_samples") or 0) for v in result.values())
    shipped_h = priors.load_shipped_priors().get("hierarchy_arms") or []
    for sa in shipped_h:
        if (
            str(sa.get("level") or "") != scope_level
            or str(sa.get("key") or "") != scope_key
            or str(sa.get("context_bucket") or "all") != context_bucket
        ):
            continue
        mid = str(sa.get("model_id") or "")
        if not mid:
            continue
        sa_alpha = max(1.0, float(sa.get("alpha") or 1.0))
        sa_beta = max(1.0, float(sa.get("beta") or 1.0))
        sa_cost = max(0.0, float(sa.get("avg_cost_usd") or 0.0))
        sa_quota = max(0.0, float(sa.get("avg_quota_pct") or 0.0))
        sa_weight = max(0.0, float(sa.get("weight") or (sa_alpha + sa_beta - 2.0)))
        local_item = result.get(mid)
        if local_item is None:
            if local_total_n >= _COLD_START_MIN_SAMPLES:
                continue
            scale = max(0.0, 1.0 - (local_total_n / float(_COLD_START_MIN_SAMPLES)))
            result[mid] = {
                "scope_level": scope_level,
                "scope_key": scope_key,
                "context_bucket": context_bucket,
                "tier": str(sa.get("tier") or ""),
                "model_id": mid,
                "alpha": 1.0 + (sa_alpha - 1.0) * scale,
                "beta": 1.0 + (sa_beta - 1.0) * scale,
                "n_samples": 0,
                "n_direct_votes": 0,
                "n_inherited_votes": 0,
                "ewma_cost_usd": sa_cost,
                "ewma_quota_5h_pct": sa_quota,
                "avg_steps_per_unit": 0.0,
                "avg_turns_per_unit": 0.0,
                "is_shipped_prior": True,
            }
        else:
            local_n = int(local_item.get("n_samples") or 0)
            if local_n < _COLD_START_MIN_SAMPLES:
                scale = max(0.0, 1.0 - (local_n / float(_COLD_START_MIN_SAMPLES)))
                local_item["alpha"] = float(local_item.get("alpha") or 1.0) + (sa_alpha - 1.0) * scale
                local_item["beta"] = float(local_item.get("beta") or 1.0) + (sa_beta - 1.0) * scale
                eff_w = sa_weight * scale
                if local_n + eff_w > 0:
                    local_item["ewma_cost_usd"] = (
                        float(local_item.get("ewma_cost_usd") or 0.0) * local_n + sa_cost * eff_w
                    ) / (local_n + eff_w)
                    local_item["ewma_quota_5h_pct"] = (
                        float(local_item.get("ewma_quota_5h_pct") or 0.0) * local_n + sa_quota * eff_w
                    ) / (local_n + eff_w)
    return result


def _active_bwk_state_by_pool(
    conn: sqlite3.Connection,
) -> tuple[str, dict[str, dict[str, object]]]:
    """Read active account's 5h remaining quota & reset_time per pool."""
    active_acc_row = conn.execute("SELECT id FROM accounts WHERE is_active = 1 LIMIT 1").fetchone()
    active_acc_id = str(active_acc_row["id"]) if active_acc_row else "acc-1"
    state: dict[str, dict[str, object]] = {
        "gemini": {"rem_pct": None, "reset_time": None, "snapshot_ts": None, "rem_weekly_pct": None, "reset_weekly": None},
        "claude_gpt": {"rem_pct": None, "reset_time": None, "snapshot_ts": None, "rem_weekly_pct": None, "reset_weekly": None},
    }
    try:
        from core import accounts as _acc_mod

        active_accs = [a for a in _acc_mod.list_accounts(conn) if a.get("id") == active_acc_id]
        live_q = quota.compute_live_quota_status(conn, active_accs) if active_accs else []
        for acc_q in live_q:
            if acc_q.get("account_id") == active_acc_id:
                for w in acc_q.get("windows") or []:  # type: ignore[union-attr]
                    if w.get("calibrated"):
                        pool_key = str(w.get("pool") or "")
                        if pool_key in state:
                            if w.get("window_type") == "5h":
                                state[pool_key]["rem_pct"] = float(
                                    w.get("estimated_remaining_pct", w.get("snapshot_pct", 100.0))
                                )
                                state[pool_key]["reset_time"] = w.get("reset_time")
                                state[pool_key]["snapshot_ts"] = w.get("snapshot_ts")
                            elif w.get("window_type") == "weekly":
                                state[pool_key]["rem_weekly_pct"] = float(
                                    w.get("estimated_remaining_pct", w.get("snapshot_pct", 100.0))
                                )
                                state[pool_key]["reset_weekly"] = w.get("reset_time")
        conc = quota.compute_pool_concurrency(conn, active_acc_id)
        conc_pools = conc.get("pools") if isinstance(conc, dict) else {}
        if isinstance(conc_pools, dict):
            for p_name in ("gemini", "claude_gpt"):
                cp = conc_pools.get(p_name)
                if isinstance(cp, dict):
                    entry = state.setdefault(p_name, {})
                    entry["concurrency_n"] = int(cp.get("active_primary_count") or 0)
                    entry["effective_streams"] = float(cp.get("effective_streams") or 0.0)
                    entry["velocity_pct_per_hour"] = float(cp.get("velocity_pct_per_hour") or 0.0)
                    entry["inflight_reserved_pct"] = float(cp.get("inflight_reserved_pct") or 0.0)
                    entry["tte_min"] = cp.get("tte_min")
                    entry["rho_conc"] = cp.get("rho_conc")
    except Exception:
        pass
    return active_acc_id, state


def compute_bwk_pacer(
    rem_pct: float | None,
    reset_time: str | None = None,
    now_dt: datetime | None = None,
    window_hours: float = 5.0,
    *,
    concurrency_n: int = 1,
    velocity_pct_per_hour: float | None = None,
    inflight_reserved_pct: float = 0.0,
) -> dict[str, object]:
    """Primal-Dual BwK pacer (Balseiro et al. / ParetoBandit style) factoring remaining 5h quota,
    time-to-reset, concurrent independent chats (N_pool), in-flight reservation, and projected TTE.

    - R_eff = max(0, rem_pct - inflight_reserved_pct) / 100
    - T = fraction of 5h window remaining in [0, 1]
    - pace_ratio p = (1 - R_eff) / max(0.15, 1 - T)
    - When velocity_pct_per_hour > 0: TTE = (R_eff * 100) / velocity_pct_per_hour, rho_conc = T_reset / TTE
    - Effective pace = max(pace_ratio, rho_conc), amplifying shadow price under multi-chat saturation.
    """
    n_conc = max(1, int(concurrency_n or 1))
    vel = float(velocity_pct_per_hour) if (velocity_pct_per_hour is not None and float(velocity_pct_per_hour) > 0.0) else None
    inflight = max(0.0, float(inflight_reserved_pct or 0.0))

    if rem_pct is None:
        return {
            "pressure": 1.0,
            "rem_pct": None,
            "time_to_reset_min": None,
            "time_rem_fraction": None,
            "pace_ratio": None,
            "pacer_mode": "uncalibrated",
            "concurrency_n": n_conc,
            "velocity_pct_per_hour": vel,
            "tte_min": None,
            "rho_conc": None,
            "inflight_reserved_pct": round(inflight, 2),
        }

    raw_rem = max(0.0, min(100.0, float(rem_pct)))
    eff_rem_pct = max(0.0, raw_rem - inflight)
    r_clamped = eff_rem_pct / 100.0
    now_utc = now_dt or datetime.now(timezone.utc)
    reset_dt = _parse_iso_utc(reset_time) if reset_time else None
    win_sec = max(300.0, float(window_hours) * 3600.0)

    tte_min: int | None = None
    if vel is not None and vel > 0.1:
        tte_min = int(round((eff_rem_pct / vel) * 60.0))

    if reset_dt is not None:
        secs_left = (reset_dt - now_utc).total_seconds()
        if secs_left <= 0.0:
            return {
                "pressure": 1.0,
                "rem_pct": round(raw_rem, 1),
                "time_to_reset_min": 0,
                "time_rem_fraction": 0.0,
                "pace_ratio": 0.0,
                "pacer_mode": "window_reset",
                "concurrency_n": n_conc,
                "velocity_pct_per_hour": round(vel, 2) if vel is not None else None,
                "tte_min": tte_min,
                "rho_conc": None,
                "inflight_reserved_pct": round(inflight, 2),
            }
        t_rem = max(0.0, min(1.0, secs_left / win_sec))
        elapsed_frac = max(0.15, 1.0 - t_rem)
        pace_ratio = (1.0 - r_clamped) / elapsed_frac
        mins_left = int(round(secs_left / 60.0))

        rho_conc: float | None = None
        if tte_min is not None and mins_left > 0:
            rho_conc = round(mins_left / max(1.0, float(tte_min)), 2)

        eff_pace = max(pace_ratio, rho_conc) if rho_conc is not None else pace_ratio
        conc_boost = 1.0 + 0.12 * min(3, n_conc - 1) if (n_conc >= 2 and eff_pace > 1.0) else 1.0

        if t_rem < 0.15 and r_clamped >= 0.20 and (rho_conc is None or rho_conc < 1.0):
            # Surplus quota about to expire: relax shadow price to unlock stronger models.
            relax = 0.35 * min(1.0, r_clamped / 0.40)
            pressure = max(0.65, 1.0 - relax)
            mode = "surplus_near_reset"
        elif r_clamped <= 0.10:
            pressure = min(3.5, max(2.2, (1.0 + 0.85 * eff_pace) * conc_boost))
            mode = "critical"
        elif rho_conc is not None and rho_conc > 1.05 and n_conc >= 2:
            pressure = min(3.5, (1.0 + 0.70 * (eff_pace - 1.0)) * conc_boost)
            mode = "concurrent_pressure"
        elif eff_pace > 1.05:
            pressure = min(3.0, 1.0 + 0.65 * (eff_pace - 1.0))
            mode = "ahead_of_pace"
        elif r_clamped < 0.35:
            pressure = min(3.0, (1.0 + 0.50 * ((0.35 - r_clamped) / 0.35)) * conc_boost)
            mode = "caution"
        else:
            pressure = 1.0
            mode = "on_pace"

        return {
            "pressure": round(pressure, 3),
            "rem_pct": round(raw_rem, 1),
            "time_to_reset_min": mins_left,
            "time_rem_fraction": round(t_rem, 3),
            "pace_ratio": round(pace_ratio, 2),
            "pacer_mode": mode,
            "concurrency_n": n_conc,
            "velocity_pct_per_hour": round(vel, 2) if vel is not None else None,
            "tte_min": tte_min,
            "rho_conc": rho_conc,
            "inflight_reserved_pct": round(inflight, 2),
        }

    # Fallback when reset_time is not recorded: smooth scarcity curve below 80% remaining
    conc_boost = 1.0 + 0.10 * min(3, n_conc - 1) if n_conc >= 2 else 1.0
    if r_clamped < 0.80:
        pressure = min(3.2, (1.0 + 1.5 * ((0.80 - r_clamped) / 0.80)) * conc_boost)
        mode = "concurrent_pressure" if n_conc >= 2 else "quota_only"
    else:
        pressure = 1.0
        mode = "quota_only"
    return {
        "pressure": round(pressure, 3),
        "rem_pct": round(raw_rem, 1),
        "time_to_reset_min": None,
        "time_rem_fraction": None,
        "pace_ratio": None,
        "pacer_mode": mode,
        "concurrency_n": n_conc,
        "velocity_pct_per_hour": round(vel, 2) if vel is not None else None,
        "tte_min": tte_min,
        "rho_conc": None,
        "inflight_reserved_pct": round(inflight, 2),
    }


def compute_concurrent_bwk_pacer(
    rem_pct: float | None,
    reset_time: str | None = None,
    *,
    concurrency_n: int = 1,
    velocity_pct_per_hour: float | None = None,
    inflight_reserved_pct: float = 0.0,
    now_dt: datetime | None = None,
    window_hours: float = 5.0,
) -> dict[str, object]:
    """Explicit alias for concurrent BwK pacing with TTE and in-flight quota reservation."""
    return compute_bwk_pacer(
        rem_pct=rem_pct,
        reset_time=reset_time,
        now_dt=now_dt,
        window_hours=window_hours,
        concurrency_n=concurrency_n,
        velocity_pct_per_hour=velocity_pct_per_hour,
        inflight_reserved_pct=inflight_reserved_pct,
    )


def _active_bwk_rem_by_pool(conn: sqlite3.Connection) -> tuple[str, dict[str, float | None]]:
    active_acc_id, st = _active_bwk_state_by_pool(conn)
    return active_acc_id, {
        k: (float(v["rem_pct"]) if v.get("rem_pct") is not None else None)
        for k, v in st.items()
    }


def compute_dual_envelope_bwk_pacer(
    rem_5h_pct: float | None,
    reset_5h: str | None,
    rem_weekly_pct: float | None,
    reset_weekly: str | None,
    *,
    weekly_breach_prob: float = 0.0,
    now_dt: datetime | None = None,
    concurrency_n: int = 1,
    velocity_pct_per_hour: float | None = None,
    inflight_reserved_pct: float = 0.0,
) -> dict[str, object]:
    """Dual-Envelope BwK pacer combining 5h and weekly quota envelopes."""
    p5 = compute_bwk_pacer(
        rem_pct=rem_5h_pct,
        reset_time=reset_5h,
        now_dt=now_dt,
        window_hours=5.0,
        concurrency_n=concurrency_n,
        velocity_pct_per_hour=velocity_pct_per_hour,
        inflight_reserved_pct=inflight_reserved_pct,
    )
    pw = compute_bwk_pacer(
        rem_pct=rem_weekly_pct,
        reset_time=reset_weekly,
        now_dt=now_dt,
        window_hours=168.0,
    )
    p_5h = float(p5["pressure"])
    p_wk = float(pw["pressure"])
    pressure = max(p_5h, 1.15 * p_wk)
    breach_p = max(0.0, float(weekly_breach_prob or 0.0))
    weekly_tight = breach_p >= 35.0 or (rem_weekly_pct is not None and float(rem_weekly_pct) <= 30.0)
    if breach_p >= 35.0:
        pressure = max(pressure, 1.0 + (breach_p / 100.0) * 1.2)
    pacer_mode = str(p5["pacer_mode"])
    if pacer_mode == "surplus_near_reset" and weekly_tight:
        pacer_mode = "weekly_constrained"
        pressure = max(pressure, 1.5)
    elif weekly_tight and rem_weekly_pct is not None and float(rem_weekly_pct) <= 25.0:
        pressure = max(pressure, 1.5)

    return {
        "pressure": round(pressure, 3),
        "rem_pct": p5["rem_pct"],
        "rem_weekly_pct": pw["rem_pct"],
        "time_to_reset_min": p5["time_to_reset_min"],
        "time_rem_fraction": p5["time_rem_fraction"],
        "pace_ratio": p5["pace_ratio"],
        "pacer_mode": pacer_mode,
        "weekly_pressure": round(p_wk, 3),
        "weekly_breach_prob": round(breach_p, 1),
        "weekly_tight": bool(weekly_tight),
        "pacer_5h": p5,
        "pacer_weekly": pw,
    }


def log_policy_decision(
    conn: sqlite3.Connection,
    payload: dict[str, object],
) -> int:
    """Persist an OPE propensity record into policy_logs."""
    ts = str(payload.get("ts") or _utc_now_iso())
    conv_id = str(payload.get("conversation_id") or "")
    task_seq = int(payload.get("task_seq") or 0)
    scope_key = str(payload.get("scope_key") or "backend_logic")
    chosen_model_id = str(payload.get("chosen_model_id") or "")
    recommended_model_id = str(payload.get("recommended_model_id") or chosen_model_id)
    propensity_chosen = max(
        0.0001,
        min(1.0, float(payload.get("propensity_chosen") or payload.get("propensity") or 1.0)),
    )
    propensity_rec = max(
        0.0001,
        min(1.0, float(payload.get("propensity_rec") or payload.get("propensity") or 1.0)),
    )
    score_rec = float(payload.get("score_rec") or 0.0)
    reward_actual = (
        float(payload["reward_actual"])
        if payload.get("reward_actual") is not None
        else None
    )
    cur = conn.execute(
        """
        INSERT INTO policy_logs (
            ts, conversation_id, task_seq, scope_key,
            chosen_model_id, recommended_model_id,
            propensity_chosen, propensity_rec, score_rec, reward_actual
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ts,
            conv_id,
            task_seq,
            scope_key,
            chosen_model_id,
            recommended_model_id,
            propensity_chosen,
            propensity_rec,
            score_rec,
            reward_actual,
        ),
    )
    conn.commit()
    return int(cur.lastrowid or 0)


def recommend_hierarchical(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    scope_level: str = "step_category",
    scope_key: str = "backend_logic",
    context_tokens: int = 0,
    lambda_profile: str = "balanced",
    min_tasks: int = 10,
    *,
    bwk_state_override: tuple[str, dict[str, dict[str, object]]] | None = None,
    tier_priors_override: dict[str, tuple[float, float]] | None = None,
    skip_refresh: bool = False,
    pool_preference: str = "gemini_first",
    risk_level: str = "normal",
    exploration_seed: int | None = None,
) -> dict[str, object]:
    """Recommend a model at L1 (task_category), L2 (step_category), or L3 (archetype)
    using Hierarchical Empirical Bayes Shrinkage (HierTS) + BwK shadow pricing.
    """
    level = scope_level if scope_level in ("task_category", "step_category", "archetype") else "step_category"
    key = str(scope_key or "").strip().lower()
    if level in ("task_category", "step_category") and key not in taxonomy.CATEGORY_META:
        key = "backend_logic"
    if level == "archetype":
        key = normalize_archetype(key, default="code_edit")

    bucket = context_bucket_for_tokens(context_tokens) if level == "archetype" else "all"
    profile = lambda_profile if lambda_profile in LAMBDA_PROFILES else "balanced"
    bwk_win = bwk_state_override[1] if (bwk_state_override and len(bwk_state_override) > 1) else None
    lam = _resolve_effective_lambda(
        profile,
        scope_key=key,
        context_tokens=context_tokens,
        bwk_windows=bwk_win,
    )

    total_tasks, latest_task_ts = _count_primary_tasks_and_latest(conn)
    if not skip_refresh:
        hier_cnt_row = conn.execute("SELECT COUNT(*) AS c FROM bandit_hierarchy_state").fetchone()
        hier_empty = int(hier_cnt_row["c"] or 0) == 0 if hier_cnt_row else True
        if total_tasks > 0 and (hier_empty or _bandit_state_needs_refresh(conn, total_tasks, latest_task_ts)):
            update_bandit_state(conn, matrix)

    meta = taxonomy.category_meta(key) if level != "archetype" else {
        "label": key,
        "short_label": key,
        "description": "",
        "default_archetype": key,
    }
    default_arch = str(meta.get("default_archetype") or "code_edit")
    default_tier = ARCHETYPE_DEFAULT_TIER.get(default_arch, "T2")
    unit_label = (
        "tarefa inteira"
        if level == "task_category"
        else ("passo do checklist" if level == "step_category" else "execução/arquétipo")
    )

    # Load direct arms + hierarchical parent chain for Empirical Bayes shrinkage
    direct_arms = _load_hierarchy_arms(conn, level, key, bucket)
    parent_arms: dict[str, dict[str, object]] = {}
    parent_label = ""
    if level == "archetype":
        if bucket != "all":
            parent_arms = _load_hierarchy_arms(conn, "archetype", key, "all")
            parent_label = f"Arquétipo {key} (todos contextos)"
    elif level == "step_category":
        parent_arms = _load_hierarchy_arms(conn, "task_category", key, "all")
        parent_label = f"Tarefa {meta['short_label']}"
        if not parent_arms:
            parent_arms = _load_hierarchy_arms(conn, "archetype", default_arch, "all")
            parent_label = f"Arquétipo {default_arch}"
    else:  # task_category
        parent_arms = _load_hierarchy_arms(conn, "step_category", key, "all")
        parent_label = f"Passos {meta['short_label']}"
        if not parent_arms:
            parent_arms = _load_hierarchy_arms(conn, "archetype", default_arch, "all")
            parent_label = f"Arquétipo {default_arch}"

    grandparent_arms = _load_hierarchy_arms(conn, "archetype", default_arch, "all")
    candidate_set = {
        mid
        for mid in (set(direct_arms.keys()) | set(parent_arms.keys()) | set(grandparent_arms.keys()))
        if _is_model_eligible(mid, matrix)
    }
    if bwk_state_override is not None:
        active_acc_id, bwk_state_by_pool = bwk_state_override
    else:
        active_acc_id, bwk_state_by_pool = _active_bwk_state_by_pool(conn)

    pool_pref = str(pool_preference or "gemini_first").strip().lower()
    gem_rem = (bwk_state_by_pool.get("gemini") or {}).get("rem_pct")
    all_gemini_exhausted = gem_rem is not None and float(gem_rem) < 10.0

    def _is_claude_arm(mid: str) -> bool:
        comp = orchestration.parse_composite_arm(mid)
        if comp is not None and comp["kind"] == "orchestrator":
            p_spec = pricing.resolve_model(comp["planner"], matrix)
            e_spec = pricing.resolve_model(comp["executor"], matrix)
            return p_spec.pool == "claude_gpt" or e_spec.pool == "claude_gpt"
        if comp is not None:
            return False
        return pricing.resolve_model(mid, matrix).pool == "claude_gpt"

    # Phase C: Inject canonical Orchestrator composite arms for Empirical Bayes warm-start
    # on multi-step categories so Orchestrators compete directly on the Pareto frontier
    _MULTISTEP_CATS = {"backend_logic", "ui_frontend", "db_schema", "debug_fix", "code_edit", "refactor"}
    if key in _MULTISTEP_CATS:
        warm_orchs = [
            "orch:gemini-4-neon-high+gemini-4-hydrogen-high",
            "orch:gemini-4-neon-high+gemini-4-hydrogen-low",
        ]
        if pool_pref != "gemini_first" or all_gemini_exhausted:
            warm_orchs.append("orch:claude-opus-5.5-high+gemini-4-hydrogen-high")
            warm_orchs.append("orch:claude-opus-5.5-high+gemini-4-hydrogen-low")
        for warm_orch in warm_orchs:
            if _is_model_eligible(warm_orch, matrix):
                candidate_set.add(warm_orch)

    if pool_pref == "gemini_first" and not all_gemini_exhausted:
        filtered_set = {mid for mid in candidate_set if not _is_claude_arm(mid)}
        if filtered_set:
            candidate_set = filtered_set

    candidate_ids = sorted(candidate_set)

    if total_tasks < min_tasks or not candidate_ids:
        prior_tier, prior_model = _prior_model_for_tier(default_tier, matrix)
        prior_spec = pricing.resolve_model(prior_model, matrix)
        return {
            "mode": "prior",
            "maturity": "learning",
            "scope_level": level,
            "scope_key": key,
            "scope_label": meta["label"],
            "unit_label": unit_label,
            "context_bucket": bucket,
            "lambda_profile": profile,
            "recommended_tier": prior_tier,
            "recommended_model_id": prior_model,
            "recommended_pool": prior_spec.pool,
            "confidence": 0.0,
            "arm_samples": 0,
            "estimated_quota_5h_per_unit_pct": 0.0,
            "estimated_unit_usd": 0.0,
            "evidence_summary": f"Prior da model-matrix ({prior_model}) — sem observações elegíveis para {meta['label']}.",
            "rankings": [],
            "is_exploration": False,
            "exploration_reason": "",
            "dual_bwk": {},
            "pool_policy_applied": pool_pref,
            "logged_propensity": 1.0,
            "explainability": {
                "scope_level": level,
                "scope_key": key,
                "scope_label": meta["label"],
                "unit_label": unit_label,
                "direct_samples": 0,
                "direct_votes": 0,
                "inherited_votes": 0,
                "direct_success_pct": None,
                "parent_source": "Prior global (model-matrix)",
                "parent_shrinkage_pct": 100,
                "parent_success_pct": None,
                "bwk_pressure": 1.0,
                "bwk_rem_5h_pct": None,
                "avg_steps_per_unit": 1.0,
                "avg_turns_per_unit": 1.0,
                "summary_bullets": [
                    f"Ainda não há amostras suficientes em {meta['label']}; usando prior seguro {prior_model} ({prior_tier})."
                ],
            },
        }

    tier_priors = tier_priors_override if tier_priors_override is not None else _tier_aggregate_priors(conn)

    # Pre-calculate effective quota per unit across candidates to normalize BwK penalty
    # Supports single models, same-pool Orchestrators, and cross-pool Orchestrators!
    raw_costs: dict[str, tuple[float, float, str, dict[str, object]]] = {}
    arm_meta_map: dict[str, dict[str, object]] = {}
    all_single_arms = {**grandparent_arms, **parent_arms, **direct_arms}
    for mid in candidate_ids:
        d_arm = direct_arms.get(mid)
        p_arm = parent_arms.get(mid) or grandparent_arms.get(mid)
        comp = orchestration.parse_composite_arm(mid)
        if comp is not None and comp["kind"] == "orchestrator":
            p_spec = pricing.resolve_model(comp["planner"], matrix)
            e_spec = pricing.resolve_model(comp["executor"], matrix)
            is_cross = p_spec.pool != e_spec.pool
            obs_usd = (
                float(d_arm["ewma_cost_usd"])
                if (d_arm and float(d_arm.get("ewma_cost_usd") or 0.0) > 0.0)
                else (float(p_arm.get("ewma_cost_usd") or 0.0) if p_arm else 0.0)
            )
            if obs_usd <= 0.0:
                # Empirical Bayes warm-start cost: 30% Planner + 70% Executor + dual KV-cache tax
                p_ref = all_single_arms.get(p_spec.model_id)
                e_ref = all_single_arms.get(e_spec.model_id)
                p_usd_ref = float(p_ref.get("ewma_cost_usd") or 0.0) if p_ref else 0.0
                if p_usd_ref <= 0.0:
                    p_usd_ref = max(0.05, float(p_spec.input_per_1m) * 0.05 + float(p_spec.output_per_1m) * 0.01)
                e_usd_ref = float(e_ref.get("ewma_cost_usd") or 0.0) if e_ref else 0.0
                if e_usd_ref <= 0.0:
                    ratio = max(0.12, float(e_spec.input_per_1m) / max(0.01, float(p_spec.input_per_1m)))
                    e_usd_ref = p_usd_ref * ratio
                ctx_warm = max(10_000, min(80_000, int(context_tokens or 30_000)))
                dual_tax = (ctx_warm / 1_000_000.0) * max(0.0, float(e_spec.input_per_1m) - float(e_spec.cached_per_1m))
                unit_usd = round(0.30 * p_usd_ref + 0.70 * e_usd_ref + dual_tax, 4)
            else:
                unit_usd = obs_usd
            # Cross-pool quota calculation: 30% planner pool + 70% executor pool
            # Use common pool burn rate (omit model_id) so per-model Ridge noise never
            # inverts relative API cost ($1.50 Hydrogen vs $3.00 Neon) within the same pool.
            q_p = quota.estimate_task_quota_deltas(conn, active_acc_id, p_spec.pool, unit_usd * 0.30)
            q_e = quota.estimate_task_quota_deltas(conn, active_acc_id, e_spec.pool, unit_usd * 0.70)
            q_pct = round(float(q_p.get("pct_5h") or 0.0) + float(q_e.get("pct_5h") or 0.0), 4)
            if q_pct <= 0.0 and d_arm:
                q_pct = float(d_arm.get("ewma_quota_5h_pct") or 0.0)
            eff_q = (
                float(q_p.get("pct_5h") or 0.0) * _POOL_QUOTA_MULTIPLIER.get(p_spec.pool, 1.0)
                + float(q_e.get("pct_5h") or 0.0) * _POOL_QUOTA_MULTIPLIER.get(e_spec.pool, 1.0)
            )
            if eff_q <= 0.0:
                eff_q = unit_usd
            q_info = {**q_e, "pct_5h": q_pct, "planner_pct_5h": float(q_p.get("pct_5h") or 0.0), "executor_pct_5h": float(q_e.get("pct_5h") or 0.0)}
            raw_costs[mid] = (unit_usd, eff_q, e_spec.pool, q_info)
            arm_meta_map[mid] = {
                "arm_kind": "orchestrator",
                "tier": "ORCH",
                "display_label": orchestration.format_orchestrator_label(mid),
                "planner_id": p_spec.model_id,
                "executor_id": e_spec.model_id,
                "planner_pool": p_spec.pool,
                "executor_pool": e_spec.pool,
                "is_cross_pool": is_cross,
            }
        elif comp is not None and comp["kind"] == "swarm":
            unit_usd = (
                float(d_arm["ewma_cost_usd"])
                if (d_arm and float(d_arm.get("ewma_cost_usd") or 0.0) > 0.0)
                else (float(p_arm.get("ewma_cost_usd") or 0.0) if p_arm else 1.50)
            )
            q_info = quota.estimate_task_quota_deltas(conn, active_acc_id, "gemini", unit_usd)
            q_pct = float(q_info.get("pct_5h") or 0.0)
            raw_costs[mid] = (unit_usd, q_pct if q_pct > 0.0 else unit_usd, "gemini", q_info)
            arm_meta_map[mid] = {
                "arm_kind": "swarm",
                "tier": "SWARM",
                "display_label": orchestration.format_orchestrator_label(mid),
                "is_cross_pool": False,
            }
        else:
            spec = pricing.resolve_model(mid, matrix)
            unit_usd = (
                float(d_arm["ewma_cost_usd"])
                if (d_arm and float(d_arm.get("ewma_cost_usd") or 0.0) > 0.0)
                else float(p_arm.get("ewma_cost_usd") or 0.0) if p_arm else 0.0
            )
            # Use common pool burn rate (omit model_id) when ranking models inside the
            # same pool so unit_usd faithfully reflects API pricing without Ridge inversion.
            q_info = quota.estimate_task_quota_deltas(conn, active_acc_id, spec.pool, unit_usd)
            q_pct = float(q_info.get("pct_5h") or 0.0)
            if q_pct <= 0.0 and d_arm:
                q_pct = float(d_arm.get("ewma_quota_5h_pct") or 0.0)
            mult = _POOL_QUOTA_MULTIPLIER.get(spec.pool, 1.0)
            eff_q = (q_pct if q_pct > 0.0 else unit_usd) * mult
            raw_costs[mid] = (unit_usd, eff_q, spec.pool, q_info)
            arm_meta_map[mid] = {
                "arm_kind": "single",
                "tier": spec.tier if spec.tier in ("T1", "T2", "T3", "T4") else "T2",
                "display_label": mid,
                "is_cross_pool": False,
            }

    quota_scale_ref = max(2.0, max((v[1] for v in raw_costs.values()), default=0.0))

    scored_rows: list[dict[str, object]] = []
    for mid in candidate_ids:
        a_meta = arm_meta_map[mid]
        arm_kind = str(a_meta["arm_kind"])
        arm_tier = str(a_meta["tier"])
        d_arm = direct_arms.get(mid)
        p_arm = parent_arms.get(mid)
        gp_arm = grandparent_arms.get(mid)

        d_n = int(d_arm["n_samples"]) if d_arm else 0
        d_alpha = float(d_arm["alpha"]) if d_arm else 1.0
        d_beta = float(d_arm["beta"]) if d_arm else 1.0
        d_direct_votes = int(d_arm["n_direct_votes"]) if d_arm else 0
        d_inherited_votes = int(d_arm["n_inherited_votes"]) if d_arm else 0
        d_mean = (d_alpha / (d_alpha + d_beta)) if d_n > 0 else None

        # Parent prior mean mu_parent (HierTS Empirical Bayes)
        used_parent_src = parent_label
        if p_arm and int(p_arm.get("n_samples") or 0) > 0:
            pa, pb = float(p_arm["alpha"]), float(p_arm["beta"])
            mu_parent = pa / max(0.01, pa + pb)
        elif gp_arm and int(gp_arm.get("n_samples") or 0) > 0:
            ga, gb = float(gp_arm["alpha"]), float(gp_arm["beta"])
            mu_parent = ga / max(0.01, ga + gb)
            used_parent_src = f"Arquétipo {default_arch}"
        elif arm_kind == "orchestrator":
            # Empirical Bayes warm-start: inherit ~96% of Planner's observed reliability
            pl_id = str(a_meta.get("planner_id") or "")
            pl_arm = all_single_arms.get(pl_id)
            if pl_arm and int(pl_arm.get("n_samples") or 0) > 0:
                pla, plb = float(pl_arm["alpha"]), float(pl_arm["beta"])
                mu_parent = max(0.55, min(0.96, 0.96 * (pla / max(0.01, pla + plb))))
                used_parent_src = f"Warm-start Planner ({pl_id})"
            else:
                tp_mean, _tp_cost = tier_priors.get("T1", (0.85, 1.0))
                mu_parent = max(0.35, min(0.96, 0.96 * float(tp_mean)))
                used_parent_src = "Prior Orchestrator (Empirical Bayes)"
        else:
            tp_mean, _tp_cost = tier_priors.get(arm_tier, (0.82, 0.5))
            mu_parent = max(0.35, min(0.96, float(tp_mean)))
            used_parent_src = f"Prior Tier {arm_tier}"

        w_parent = _HIER_SHRINKAGE_KAPPA / (d_n + _HIER_SHRINKAGE_KAPPA)
        # Blend direct evidence with shrunk parent pseudo-counts
        alpha_eff = (d_alpha - 1.0) + 1.0 + w_parent * mu_parent * _HIER_SHRINKAGE_KAPPA
        beta_eff = (d_beta - 1.0) + 1.0 + w_parent * (1.0 - mu_parent) * _HIER_SHRINKAGE_KAPPA
        post_mean = alpha_eff / max(0.01, alpha_eff + beta_eff)
        post_var = (alpha_eff * beta_eff) / (
            ((alpha_eff + beta_eff) ** 2) * (alpha_eff + beta_eff + 1.0)
        )
        post_std = math.sqrt(max(0.0, post_var))
        conservative_success = max(0.0, post_mean - 0.5 * post_std)

        unit_usd, eff_q, arm_pool, q_info = raw_costs[mid]
        q_pct = float(q_info.get("pct_5h") or 0.0)
        if arm_kind == "orchestrator" and bool(a_meta.get("is_cross_pool")):
            p_pool = str(a_meta.get("planner_pool") or "claude_gpt")
            e_pool = str(a_meta.get("executor_pool") or "gemini")
            p_bwk = bwk_state_by_pool.get(p_pool) or {}
            e_bwk = bwk_state_by_pool.get(e_pool) or {}
            p_pacer = compute_dual_envelope_bwk_pacer(
                rem_5h_pct=p_bwk.get("rem_pct"),  # type: ignore[arg-type]
                reset_5h=p_bwk.get("reset_time"),  # type: ignore[arg-type]
                rem_weekly_pct=p_bwk.get("rem_weekly_pct"),  # type: ignore[arg-type]
                reset_weekly=p_bwk.get("reset_weekly"),  # type: ignore[arg-type]
                concurrency_n=int(p_bwk.get("concurrency_n") or 1),
                velocity_pct_per_hour=p_bwk.get("velocity_pct_per_hour"),  # type: ignore[arg-type]
                inflight_reserved_pct=float(p_bwk.get("inflight_reserved_pct") or 0.0),
            )
            e_pacer = compute_dual_envelope_bwk_pacer(
                rem_5h_pct=e_bwk.get("rem_pct"),  # type: ignore[arg-type]
                reset_5h=e_bwk.get("reset_time"),  # type: ignore[arg-type]
                rem_weekly_pct=e_bwk.get("rem_weekly_pct"),  # type: ignore[arg-type]
                reset_weekly=e_bwk.get("reset_weekly"),  # type: ignore[arg-type]
                concurrency_n=int(e_bwk.get("concurrency_n") or 1),
                velocity_pct_per_hour=e_bwk.get("velocity_pct_per_hour"),  # type: ignore[arg-type]
                inflight_reserved_pct=float(e_bwk.get("inflight_reserved_pct") or 0.0),
            )
            bwk_pressure = round(0.30 * float(p_pacer["pressure"]) + 0.70 * float(e_pacer["pressure"]), 3)
            pacer = e_pacer
        else:
            pool_bwk = bwk_state_by_pool.get(arm_pool) or {}
            pacer = compute_dual_envelope_bwk_pacer(
                rem_5h_pct=pool_bwk.get("rem_pct"),  # type: ignore[arg-type]
                reset_5h=pool_bwk.get("reset_time"),  # type: ignore[arg-type]
                rem_weekly_pct=pool_bwk.get("rem_weekly_pct"),  # type: ignore[arg-type]
                reset_weekly=pool_bwk.get("reset_weekly"),  # type: ignore[arg-type]
                concurrency_n=int(pool_bwk.get("concurrency_n") or 1),
                velocity_pct_per_hour=pool_bwk.get("velocity_pct_per_hour"),  # type: ignore[arg-type]
                inflight_reserved_pct=float(pool_bwk.get("inflight_reserved_pct") or 0.0),
            )
            bwk_pressure = float(pacer["pressure"])
        rem_b = pacer["rem_pct"]
        # When quota is still comfortable (>= 50% left), cap BwK cost pressure so
        # early burst pacing does not force T3 small models onto complex tasks.
        eff_bwk_pressure = bwk_pressure
        if rem_b is not None and float(rem_b) >= 50.0 and eff_bwk_pressure > 1.20:
            eff_bwk_pressure = 1.20
        lam_eff = lam * eff_bwk_pressure
        norm_cost = eff_q / quota_scale_ref

        avg_steps = float(d_arm["avg_steps_per_unit"]) if d_arm else (float(p_arm["avg_steps_per_unit"]) if p_arm else 1.0)
        avg_turns = float(d_arm["avg_turns_per_unit"]) if d_arm else (float(p_arm["avg_turns_per_unit"]) if p_arm else 1.0)

        # Domain suitability, Horizon Cliff Gate & cold-arm guardrails:
        # 1) Prevent T3 fast/small models from winning high-reasoning/architecture/coding
        #    categories purely via low micro-step cost.
        # 2) Horizon Cliff Gate (LiveBench 2.0 / SWE-sweep): Hydrogen excels on bounded
        #    well-specified execution, but degrades sharply on planning, dense debugging,
        #    security audits, long multi-step horizons (>=8 steps), or high context (>=100k).
        tier_mismatch_penalty = 0.0
        _COMPLEX_COGNITIVE_KEYS = {"plan_design", "plan", "debug_fix", "debug", "db_schema", "security_audit"}
        _PRODUCTION_CODE_KEYS = {"backend_logic", "ui_frontend", "deploy_infra", "code_edit", "refactor"}
        if arm_tier == "T3":
            has_strong_t3_proof = d_n >= 10 and (d_mean is not None and d_mean >= 0.88)
            has_good_t3_proof = d_n >= 8 and (d_mean is not None and d_mean >= 0.86)
            if key in _COMPLEX_COGNITIVE_KEYS and not has_strong_t3_proof:
                tier_mismatch_penalty = 0.06 if profile == "frugal" else 0.18
            elif key in _PRODUCTION_CODE_KEYS and level != "step_category" and not has_good_t3_proof:
                tier_mismatch_penalty = 0.03 if profile == "frugal" else 0.12

        horizon_cliff_penalty = 0.0
        if arm_kind == "single":
            arm_spec = pricing.resolve_model(mid, matrix)
            is_hydrogen = arm_spec.model_family == "gemini-4-hydrogen" or "hydrogen" in mid.lower()
            if is_hydrogen:
                if key in ("plan_design", "plan", "security_audit"):
                    # Planning/auditing rarely triggers tool-call errors (markdown output),
                    # so never let low technical error rate override the Horizon Cliff Gate.
                    horizon_cliff_penalty = (
                        0.38 if arm_tier == "T3" else (0.36 if profile == "frugal" else 0.28)
                    )
                elif key in ("debug_fix", "debug", "review"):
                    horizon_cliff_penalty = 0.16 if arm_tier == "T3" else 0.10
                if int(context_tokens or 0) >= 100_000 or avg_steps >= 8.0:
                    horizon_cliff_penalty = max(
                        horizon_cliff_penalty,
                        0.16 if arm_tier == "T3" else 0.10,
                    )

        cold_arm_penalty = 0.08 if (d_n == 0 and key in (_COMPLEX_COGNITIVE_KEYS | _PRODUCTION_CODE_KEYS)) else 0.0
        score = (
            conservative_success
            - lam_eff * norm_cost
            - tier_mismatch_penalty
            - horizon_cliff_penalty
            - cold_arm_penalty
        )

        q_per_resolved = round(q_pct / max(0.20, post_mean), 3) if q_pct > 0 else 0.0

        is_fallback_only = bool(pool_pref == "gemini_first" and all_gemini_exhausted and _is_claude_arm(mid))
        ctx_norm_factor = max(0.2, float(context_tokens or 50_000) / 100_000.0)
        cost_per_100k_ctx = round(unit_usd / ctx_norm_factor, 4)

        scored_rows.append(
            {
                "model_id": mid,
                "display_label": str(a_meta["display_label"]),
                "arm_kind": arm_kind,
                "is_cross_pool": bool(a_meta.get("is_cross_pool", False)),
                "tier": arm_tier,
                "pool": arm_pool,
                "score": round(score, 4),
                "posterior_success_rate": round(post_mean, 4),
                "success_rate_pct": round(post_mean * 100.0, 1),
                "direct_samples": d_n,
                "direct_votes": d_direct_votes,
                "inherited_votes": d_inherited_votes,
                "direct_success_pct": round(d_mean * 100.0, 1) if d_mean is not None else None,
                "parent_source": used_parent_src,
                "parent_shrinkage_pct": int(round(w_parent * 100.0)),
                "parent_success_pct": round(mu_parent * 100.0, 1),
                "bwk_pressure": round(bwk_pressure, 2),
                "bwk_rem_5h_pct": rem_b,
                "bwk_time_to_reset_min": pacer["time_to_reset_min"],
                "bwk_pace_ratio": pacer["pace_ratio"],
                "bwk_pacer_mode": pacer["pacer_mode"],
                "effective_lambda": round(lam_eff, 3),
                "unit_usd": round(unit_usd, 3),
                "cost_per_100k_ctx": cost_per_100k_ctx,
                "quota_5h_per_unit_pct": round(q_pct, 3),
                "quota_5h_per_resolved_unit_pct": q_per_resolved,
                "avg_steps_per_unit": round(avg_steps, 1),
                "avg_turns_per_unit": round(avg_turns, 1),
                "has_direct": 1 if d_n >= 2 else 0,
                "is_warm_start": d_n == 0 and arm_kind == "orchestrator",
                "horizon_cliff_penalty": round(horizon_cliff_penalty, 3),
                "fallback_only": is_fallback_only,
                "_alpha_eff": alpha_eff,
                "_beta_eff": beta_eff,
                "_dual_bwk": pacer,
            }
        )

    # Mark Pareto-optimal arms (Cost X = quota_5h_per_unit_pct or unit_usd; Quality Y = success_rate_pct)
    compute_pareto_frontier(scored_rows)

    # Shrinkage-weighted ranking (eliminates hard has_direct starvation)
    scored_rows.sort(
        key=lambda r: float(r["score"]) + (0.02 if int(r["has_direct"]) else 0.0),
        reverse=True,
    )
    best = scored_rows[0]

    # Risk-Stratified Thompson Sampling (epsilon=0.10 on low-risk tasks for arms with < 8 samples)
    is_exploration = False
    exploration_reason = ""
    logged_propensity = 1.0
    risk_norm = str(risk_level or "normal").strip().lower()
    _HIGH_RISK_KEYS = {"deploy_infra", "db_schema", "security_audit"}
    under_explored = [
        r for r in scored_rows
        if int(r["direct_samples"]) < 8 and not bool(r.get("is_warm_start"))
    ]
    if risk_norm == "low" and key not in _HIGH_RISK_KEYS and under_explored:
        rng = random.Random(exploration_seed) if exploration_seed is not None else random
        if rng.random() < 0.10:
            picked = max(
                under_explored,
                key=lambda r: rng.betavariate(
                    max(0.1, float(r.get("_alpha_eff") or 1.0)),
                    max(0.1, float(r.get("_beta_eff") or 1.0)),
                ),
            )
            best = picked
            is_exploration = True
            exploration_reason = "risk_stratified_ts_low_risk"
            logged_propensity = round(0.10 / max(1, len(under_explored)), 4)
        else:
            logged_propensity = 0.90

    best_dual_bwk = dict(best.get("_dual_bwk") or {})
    for r in scored_rows:
        r.pop("_alpha_eff", None)
        r.pop("_beta_eff", None)
        r.pop("_dual_bwk", None)
    best_n = int(best["direct_samples"])
    maturity = _maturity_for_samples(best_n)
    confidence = round(min(1.0, best_n / 12.0), 3) if best_n > 0 else 0.15

    bullets: list[str] = []
    if best_n > 0:
        vote_txt = (
            f" · {best['direct_votes']} voto(s) direto(s)"
            if int(best["direct_votes"]) > 0
            else (f" · {best['inherited_votes']} voto(s) herdado(s)" if int(best["inherited_votes"]) > 0 else "")
        )
        bullets.append(
            f"Evidência direta ({unit_label}): {best_n} amostra(s) · {best['direct_success_pct']}% acerto{vote_txt}"
        )
    else:
        bullets.append(f"Evidência direta ({unit_label}): 0 amostras — herdando integralmente do nível pai")
    bullets.append(
        f"Shrinkage HierTS (κ={int(_HIER_SHRINKAGE_KAPPA)}): {best['parent_shrinkage_pct']}% de peso de {best['parent_source']} ({best['parent_success_pct']}% acerto)"
    )
    if best["bwk_rem_5h_pct"] is not None:
        t_min = best.get("bwk_time_to_reset_min")
        pace_r = best.get("bwk_pace_ratio")
        p_mode = str(best.get("bwk_pacer_mode") or "")
        if t_min is not None:
            hrs, mins = divmod(int(t_min), 60)
            t_lbl = f"{hrs}h{mins:02d}" if hrs > 0 else f"{mins}min"
            extra = (
                " · folga perto do reset (liberando modelos fortes)"
                if p_mode == "surplus_near_reset"
                else (f" · ritmo {pace_r}x" if pace_r is not None else "")
            )
            bullets.append(
                f"Pacer BwK: {best['bwk_pressure']}x (cota 5h {best['bwk_rem_5h_pct']}% · {t_lbl} até reset{extra} · λ_eff={best['effective_lambda']})"
            )
        else:
            bullets.append(
                f"Pressão BwK: {best['bwk_pressure']}x (cota 5h restante {best['bwk_rem_5h_pct']}% · λ_eff={best['effective_lambda']})"
            )
    else:
        bullets.append(f"Pressão BwK: 1.0x (perfil {profile} · λ={lam:.2f})")

    if level == "task_category":
        scope_note = f" (média {best['avg_steps_per_unit']:.1f} passos · {best['avg_turns_per_unit']:.1f} execuções)"
    elif level == "step_category":
        scope_note = f" (média {best['avg_turns_per_unit']:.1f} execuções/passo)"
    else:
        scope_note = ""

    evidence_summary = (
        f"Para {unit_label} de {meta['label']}{scope_note}: {best['model_id']} ({best['tier']}) — "
        f"{best['success_rate_pct']}% acerto combinado, ~{float(best['quota_5h_per_unit_pct']):.2f}% cota 5h "
        f"(${float(best['unit_usd']):.2f})."
    )

    return {
        "mode": "bandit",
        "maturity": maturity,
        "scope_level": level,
        "scope_key": key,
        "scope_label": meta["label"],
        "unit_label": unit_label,
        "context_bucket": bucket,
        "lambda_profile": profile,
        "recommended_tier": best["tier"],
        "recommended_model_id": best["model_id"],
        "recommended_pool": best["pool"],
        "confidence": confidence,
        "arm_samples": best_n,
        "estimated_quota_5h_per_unit_pct": best["quota_5h_per_unit_pct"],
        "estimated_quota_5h_per_resolved_unit_pct": best["quota_5h_per_resolved_unit_pct"],
        "estimated_unit_usd": best["unit_usd"],
        "avg_steps_per_unit": best["avg_steps_per_unit"],
        "avg_turns_per_unit": best["avg_turns_per_unit"],
        "evidence_summary": evidence_summary,
        "is_exploration": is_exploration,
        "exploration_reason": exploration_reason,
        "dual_bwk": best_dual_bwk,
        "pool_policy_applied": pool_pref,
        "logged_propensity": logged_propensity,
        "category_total_samples": sum(int(r["direct_samples"]) for r in scored_rows),
        "rankings": scored_rows[:8],
        "pareto_points": [
            {
                "model_id": r["model_id"],
                "display_label": r["display_label"],
                "arm_kind": r["arm_kind"],
                "tier": r["tier"],
                "pool": r["pool"],
                "is_cross_pool": r["is_cross_pool"],
                "is_pareto_optimal": r["is_pareto_optimal"],
                "is_warm_start": r.get("is_warm_start", False),
                "cost_quota_5h_pct": r["quota_5h_per_unit_pct"],
                "cost_usd": r["unit_usd"],
                "success_rate_pct": r["success_rate_pct"],
                "direct_samples": r["direct_samples"],
                "score": r["score"],
            }
            for r in scored_rows[:12]
        ],
        "explainability": {
            "scope_level": level,
            "scope_key": key,
            "scope_label": meta["label"],
            "unit_label": unit_label,
            "direct_samples": best_n,
            "direct_votes": best["direct_votes"],
            "inherited_votes": best["inherited_votes"],
            "direct_success_pct": best["direct_success_pct"],
            "parent_source": best["parent_source"],
            "parent_shrinkage_pct": best["parent_shrinkage_pct"],
            "parent_success_pct": best["parent_success_pct"],
            "bwk_pressure": best["bwk_pressure"],
            "bwk_rem_5h_pct": best["bwk_rem_5h_pct"],
            "bwk_time_to_reset_min": best["bwk_time_to_reset_min"],
            "bwk_pace_ratio": best["bwk_pace_ratio"],
            "bwk_pacer_mode": best["bwk_pacer_mode"],
            "avg_steps_per_unit": best["avg_steps_per_unit"],
            "avg_turns_per_unit": best["avg_turns_per_unit"],
            "summary_bullets": bullets,
        },
    }


def compute_pareto_frontier(scored_rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Mark each candidate arm with `is_pareto_optimal` (minimizing cost, maximizing success_rate_pct)
    and return the Pareto-optimal subset ordered by ascending cost.
    """
    for r in scored_rows:
        r["is_pareto_optimal"] = False
    if not scored_rows:
        return []

    def _cost(r: dict[str, object]) -> float:
        q = float(r.get("quota_5h_per_unit_pct") or 0.0)
        return q if q > 0.0 else float(r.get("unit_usd") or 0.0)

    def _qual(r: dict[str, object]) -> float:
        return float(r.get("success_rate_pct") or 0.0)

    frontier: list[dict[str, object]] = []
    for i, a in enumerate(scored_rows):
        ca, qa = _cost(a), _qual(a)
        dominated = False
        for j, b in enumerate(scored_rows):
            if i == j:
                continue
            cb, qb = _cost(b), _qual(b)
            if cb <= ca and qb >= qa and (cb < ca or qb > qa):
                dominated = True
                break
        if not dominated:
            a["is_pareto_optimal"] = True
            frontier.append(a)
    frontier.sort(key=_cost)
    return frontier


def _compute_orchestrator_summary(conn: sqlite3.Connection) -> dict[str, object]:
    """Summarize observed Orchestrator / Swarm / Workflow usage and net counterfactual savings."""
    try:
        rows = conn.execute(
            """
            SELECT execution_mode, orchestrator_profile, usd_equivalent, extra_json
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
            """
        ).fetchall()
    except sqlite3.OperationalError:
        return {"counts": {}, "profiles": [], "total_orch_net_savings_usd": 0.0, "total_dual_cache_tax_usd": 0.0}

    counts: dict[str, int] = {}
    prof_stats: dict[str, dict[str, object]] = {}
    total_net_sav = 0.0
    total_cache_tax = 0.0
    for r in rows:
        mode = str(r["execution_mode"] or "single")
        counts[mode] = counts.get(mode, 0) + 1
        prof = str(r["orchestrator_profile"] or "")
        if mode != "single" and prof:
            ps = prof_stats.setdefault(
                prof,
                {
                    "profile": prof,
                    "label": orchestration.format_orchestrator_label(prof),
                    "mode": mode,
                    "tasks": 0,
                    "total_usd": 0.0,
                    "net_savings_usd": 0.0,
                    "dual_cache_tax_usd": 0.0,
                },
            )
            ps["tasks"] = int(ps["tasks"]) + 1
            ps["total_usd"] = round(float(ps["total_usd"]) + float(r["usd_equivalent"] or 0.0), 4)
            ex = _parse_extra(r["extra_json"])
            orch = ex.get("orchestration") if isinstance(ex.get("orchestration"), dict) else {}
            if isinstance(orch, dict):
                ns = float(orch.get("orchestrator_net_savings_usd") or 0.0)
                dt = float(orch.get("dual_cache_tax_usd") or 0.0)
                total_net_sav += ns
                total_cache_tax += dt
                ps["net_savings_usd"] = round(float(ps["net_savings_usd"]) + ns, 4)
                ps["dual_cache_tax_usd"] = round(float(ps["dual_cache_tax_usd"]) + dt, 4)

    profiles = sorted(prof_stats.values(), key=lambda x: int(x["tasks"]), reverse=True)
    return {
        "counts": counts,
        "profiles": profiles[:8],
        "total_orch_net_savings_usd": round(total_net_sav, 4),
        "total_dual_cache_tax_usd": round(total_cache_tax, 4),
    }


def build_hierarchical_guide(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
    lambda_profile: str = "balanced",
    context_tokens: int = 0,
) -> dict[str, object]:
    """Build 3-level recommendation summaries + Pareto frontier + Orchestrator summary for Recomendações tab."""
    total_tasks, latest_task_ts = _count_primary_tasks_and_latest(conn)
    hier_cnt_row = conn.execute("SELECT COUNT(*) AS c FROM bandit_hierarchy_state").fetchone()
    hier_empty = int(hier_cnt_row["c"] or 0) == 0 if hier_cnt_row else True
    if total_tasks > 0 and (hier_empty or _bandit_state_needs_refresh(conn, total_tasks, latest_task_ts)):
        update_bandit_state(conn, matrix)

    shared_bwk = _active_bwk_state_by_pool(conn)
    shared_priors = _tier_aggregate_priors(conn)

    task_guide = [
        recommend_hierarchical(
            conn, matrix, scope_level="task_category", scope_key=cat,
            context_tokens=context_tokens, lambda_profile=lambda_profile,
            bwk_state_override=shared_bwk, tier_priors_override=shared_priors, skip_refresh=True,
        )
        for cat in taxonomy.CANONICAL_CATEGORIES
    ]
    step_guide = [
        recommend_hierarchical(
            conn, matrix, scope_level="step_category", scope_key=cat,
            context_tokens=context_tokens, lambda_profile=lambda_profile,
            bwk_state_override=shared_bwk, tier_priors_override=shared_priors, skip_refresh=True,
        )
        for cat in taxonomy.CANONICAL_CATEGORIES
    ]
    archetypes = ("plan", "review", "code_edit", "debug", "refactor", "ops", "research", "chat")
    arch_guide = [
        recommend_hierarchical(
            conn, matrix, scope_level="archetype", scope_key=arch,
            context_tokens=context_tokens, lambda_profile=lambda_profile,
            bwk_state_override=shared_bwk, tier_priors_override=shared_priors, skip_refresh=True,
        )
        for arch in archetypes
    ]
    task_guide.sort(key=lambda r: int(r.get("category_total_samples") or r.get("arm_samples") or 0), reverse=True)
    step_guide.sort(key=lambda r: int(r.get("category_total_samples") or r.get("arm_samples") or 0), reverse=True)
    return {
        "task_categories": task_guide,
        "step_categories": step_guide,
        "archetypes": arch_guide,
        "category_meta": taxonomy.CATEGORY_META,
        "orchestrator_summary": _compute_orchestrator_summary(conn),
    }
