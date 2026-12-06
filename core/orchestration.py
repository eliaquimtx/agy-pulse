from __future__ import annotations

import json
import re
import sqlite3
from typing import Any

from core import pricing

_COORDINATION_TOOLS = frozenset({"swarm", "read_board", "post_message", "swarm_wait"})
_PLAN_HANDOFF_TOOLS = frozenset({"exit_plan_mode", "enter_plan_mode"})
_SWARM_SENDER_RE = re.compile(r"\bsender=([0-9a-fA-F-]{8,36})\b")
_SWARM_BOARD_RE = re.compile(r"(\[swarm\]|recorded on the board as #\d+|new board message)", re.IGNORECASE)
_TEAMWORK_RE = re.compile(r"(/teamwork\b|teamwork\s+session)", re.IGNORECASE)


def is_composite_arm(arm_id: str) -> bool:
    low = (arm_id or "").strip().lower()
    return low.startswith("orch:") or low.startswith("swarm:")


def parse_composite_arm(arm_id: str) -> dict[str, str] | None:
    """Parse 'orch:<planner>+<executor>' or 'swarm:<role>' into structured components."""
    raw = (arm_id or "").strip().lower()
    if raw.startswith("orch:"):
        body = raw[5:]
        if "+" in body:
            planner, executor = body.split("+", 1)
            planner = planner.strip()
            executor = executor.strip()
            if planner and executor:
                return {"kind": "orchestrator", "planner": planner, "executor": executor}
    if raw.startswith("swarm:"):
        return {"kind": "swarm", "role": raw[6:].strip() or "coordinator"}
    return None


def format_orchestrator_label(profile: str) -> str:
    parsed = parse_composite_arm(profile)
    if not parsed:
        return profile
    if parsed["kind"] == "orchestrator":
        return f"Orchestrator ({parsed['planner']} → {parsed['executor']})"
    if parsed["kind"] == "swarm":
        return f"Swarm ({parsed['role']})"
    return profile


def _normalize_arm_model(model_id: str, matrix: dict[str, object]) -> str:
    spec = pricing.resolve_model(model_id, matrix)
    return spec.model_id or (model_id or "").strip().lower()


def classify_execution_from_steps(
    step_records: list[dict[str, Any]],
    tool_counts: dict[str, int],
    *,
    matrix: dict[str, object],
    system_hints: str = "",
    prompt_preview: str = "",
) -> dict[str, object]:
    """Detect execution_mode (single | orchestrator | swarm | workflow | teamwork),
    canonical orchestrator_profile, and exact cost decomposition (Planner vs Executor,
    handoffs, dual KV-cache tax, coordination overhead, and counterfactual net savings).
    """
    tools_lower = {str(k).strip().lower(): int(v) for k, v in (tool_counts or {}).items()}
    hints_text = f"{system_hints or ''}\n{prompt_preview or ''}"

    # 1) Detect Swarm coordinator or worker
    has_swarm_coord_tool = "swarm" in tools_lower
    has_swarm_board_tools = bool(
        {"read_board", "post_message", "swarm_wait"} & set(tools_lower.keys())
    )
    has_swarm_hint = bool(_SWARM_BOARD_RE.search(hints_text))
    sender_m = _SWARM_SENDER_RE.search(hints_text)
    swarm_parent_id = sender_m.group(1) if sender_m else ""

    # 2) Detect Dynamic Workflow & Teamwork
    has_workflow_tool = "run_workflow" in tools_lower
    has_teamwork_hint = bool(_TEAMWORK_RE.search(hints_text))

    # 3) Inspect step-level models and handoffs
    has_plan_handoff = bool(_PLAN_HANDOFF_TOOLS & set(tools_lower.keys()))
    legacy_orch_models = False
    model_stats: dict[str, dict[str, Any]] = {}
    handoff_count = 0
    prev_mid = ""
    seen_models: set[str] = set()
    dual_cache_tax_usd = 0.0
    coordination_overhead_usd = 0.0
    total_usd = 0.0
    first_model_before_exit = ""
    saw_exit_plan = False

    for st in step_records:
        raw_mid = str(st.get("model_id") or "").strip().lower()
        if not raw_mid:
            continue
        if "orchestrator" in raw_mid or "worker-agy" in raw_mid:
            legacy_orch_models = True
        spec = pricing.resolve_model(raw_mid, matrix)
        norm_mid = spec.model_id or raw_mid
        inp = max(0, int(st.get("input_tokens") or 0))
        cr = max(0, int(st.get("cache_read_tokens") or 0))
        out = max(0, int(st.get("output_tokens") or 0))
        s_usd = float(st.get("step_usd") or 0.0)
        if s_usd <= 0.0 and (inp > 0 or cr > 0 or out > 0):
            s_usd = pricing.compute_cost_usd(spec, inp, cr, out)
        total_usd += s_usd

        st_tools = [str(t).strip().lower() for t in (st.get("tool_names") or []) if t]
        if st_tools and set(st_tools).issubset(_COORDINATION_TOOLS):
            coordination_overhead_usd += s_usd
        if "exit_plan_mode" in st_tools:
            if not first_model_before_exit:
                first_model_before_exit = norm_mid
            saw_exit_plan = True
        if "enter_plan_mode" in st_tools:
            has_plan_handoff = True

        if prev_mid and norm_mid != prev_mid:
            handoff_count += 1
            # Cold prefill tax on first entry into secondary model (2nd KV-cache warm-up)
            if norm_mid not in seen_models and cr == 0 and inp >= 5_000:
                delta_rate = max(0.0, float(spec.input_per_1m) - float(spec.cached_per_1m))
                dual_cache_tax_usd += (inp / 1_000_000.0) * delta_rate

        seen_models.add(norm_mid)
        prev_mid = norm_mid

        ms = model_stats.setdefault(
            norm_mid,
            {
                "model_id": norm_mid,
                "spec": spec,
                "steps": 0,
                "usd": 0.0,
                "input_tokens": 0,
                "cache_read_tokens": 0,
                "output_tokens": 0,
            },
        )
        ms["steps"] += 1
        ms["usd"] += s_usd
        ms["input_tokens"] += inp
        ms["cache_read_tokens"] += cr
        ms["output_tokens"] += out

    distinct_models = list(model_stats.keys())

    # Determine execution_mode priority: swarm > workflow > teamwork > orchestrator > single
    if has_swarm_coord_tool or has_swarm_board_tools or has_swarm_hint:
        role = "coordinator" if has_swarm_coord_tool else "worker"
        return {
            "execution_mode": "swarm",
            "orchestrator_profile": f"swarm:{role}",
            "role": role,
            "swarm_parent_conversation_id": swarm_parent_id,
            "coordination_overhead_usd": round(coordination_overhead_usd, 6),
            "coordination_overhead_pct": round((coordination_overhead_usd / total_usd) * 100.0, 1)
            if total_usd > 0.0001
            else 0.0,
            "handoff_count": handoff_count,
            "dual_cache_tax_usd": round(dual_cache_tax_usd, 6),
            "distinct_models": distinct_models,
        }

    if has_workflow_tool:
        return {
            "execution_mode": "workflow",
            "orchestrator_profile": "workflow:dynamic",
            "coordination_overhead_usd": round(coordination_overhead_usd, 6),
            "handoff_count": handoff_count,
            "dual_cache_tax_usd": round(dual_cache_tax_usd, 6),
            "distinct_models": distinct_models,
        }

    if has_teamwork_hint:
        return {
            "execution_mode": "teamwork",
            "orchestrator_profile": "teamwork:session",
            "coordination_overhead_usd": round(coordination_overhead_usd, 6),
            "handoff_count": handoff_count,
            "dual_cache_tax_usd": round(dual_cache_tax_usd, 6),
            "distinct_models": distinct_models,
        }

    is_orchestrator = (
        (has_plan_handoff and len(distinct_models) >= 2)
        or (legacy_orch_models and len(distinct_models) >= 1)
        or (len(distinct_models) >= 2 and handoff_count >= 1)
    )

    if is_orchestrator and len(distinct_models) >= 2:
        # Rank models by capability/tier/effort/cost: Planner is the model before exit_plan_mode
        # or the stronger/higher-effort model (prevents low+high inversion when base pricing ties)
        _tier_ord = {"T1": 4, "T2": 3, "T3": 2, "T4": 1}
        _eff_ord = {"xhigh": 4, "high": 3, "medium": 2, "low": 1}
        if first_model_before_exit and first_model_before_exit in model_stats:
            planner_id = first_model_before_exit
        else:
            planner_id = max(
                distinct_models,
                key=lambda m: (
                    _tier_ord.get(str(model_stats[m]["spec"].tier), 0),
                    float(model_stats[m]["spec"].input_per_1m),
                    _eff_ord.get(str(model_stats[m]["spec"].effort).lower(), 0),
                    float(model_stats[m]["spec"].output_per_1m),
                ),
            )
        exec_candidates = [m for m in distinct_models if m != planner_id]
        executor_id = max(
            exec_candidates,
            key=lambda m: (int(model_stats[m]["steps"]), float(model_stats[m]["usd"])),
        )

        planner_spec = model_stats[planner_id]["spec"]
        executor_spec = model_stats[executor_id]["spec"]
        planner_usd = float(model_stats[planner_id]["usd"])
        executor_usd = sum(float(model_stats[m]["usd"]) for m in exec_candidates)
        planner_steps = int(model_stats[planner_id]["steps"])
        executor_steps = sum(int(model_stats[m]["steps"]) for m in exec_candidates)
        total_steps = max(1, planner_steps + executor_steps)

        # Counterfactual: what would this exact task have cost if ALL steps ran on the Planner model?
        usd_if_planner_only = 0.0
        for st in step_records:
            inp = max(0, int(st.get("input_tokens") or 0))
            cr = max(0, int(st.get("cache_read_tokens") or 0))
            out = max(0, int(st.get("output_tokens") or 0))
            if inp > 0 or cr > 0 or out > 0:
                usd_if_planner_only += pricing.compute_cost_usd(planner_spec, inp, cr, out)

        net_savings_usd = round(usd_if_planner_only - total_usd, 6)
        profile = f"orch:{planner_id}+{executor_id}"
        return {
            "execution_mode": "orchestrator",
            "orchestrator_profile": profile,
            "planner_model_id": planner_id,
            "executor_model_id": executor_id,
            "planner_pool": planner_spec.pool,
            "executor_pool": executor_spec.pool,
            "is_cross_pool": planner_spec.pool != executor_spec.pool,
            "planner_usd": round(planner_usd, 6),
            "executor_usd": round(executor_usd, 6),
            "planner_steps": planner_steps,
            "executor_steps": executor_steps,
            "planner_share_pct": round((planner_steps / total_steps) * 100.0, 1),
            "executor_share_pct": round((executor_steps / total_steps) * 100.0, 1),
            "handoff_count": handoff_count,
            "dual_cache_tax_usd": round(dual_cache_tax_usd, 6),
            "usd_if_planner_only": round(usd_if_planner_only, 6),
            "orchestrator_net_savings_usd": net_savings_usd,
            "saw_exit_plan_mode": saw_exit_plan,
            "distinct_models": distinct_models,
        }

    if legacy_orch_models and distinct_models:
        p_id = distinct_models[0]
        return {
            "execution_mode": "orchestrator",
            "orchestrator_profile": f"orch:{p_id}+worker",
            "planner_model_id": p_id,
            "executor_model_id": "worker",
            "handoff_count": handoff_count,
            "dual_cache_tax_usd": round(dual_cache_tax_usd, 6),
            "distinct_models": distinct_models,
        }

    return {
        "execution_mode": "single",
        "orchestrator_profile": "",
        "handoff_count": 0,
        "dual_cache_tax_usd": 0.0,
        "distinct_models": distinct_models,
    }


def backfill_steps_and_orchestration(
    conn: sqlite3.Connection,
    matrix: dict[str, object],
) -> dict[str, int]:
    """Idempotently backfill steps_rollup (step_usd, pool, account_id) and tasks
    (execution_mode, orchestrator_profile, extra_json.orchestration) from existing DB rows.
    """
    steps_updated = 0
    tasks_updated = 0

    # 1) Backfill steps_rollup pricing & pool
    rows = conn.execute(
        """
        SELECT
            sr.id, sr.model_id, sr.input_tokens, sr.cache_read_tokens, sr.output_tokens,
            COALESCE(NULLIF(sr.account_id, ''), t.account_id, s.account_id, 'acc-1') AS acc_id
        FROM steps_rollup sr
        LEFT JOIN tasks t ON t.conversation_id = sr.conversation_id AND t.task_seq = sr.task_seq
        LEFT JOIN sessions s ON s.conversation_id = sr.conversation_id
        WHERE sr.step_usd = 0.0
          AND (sr.input_tokens > 0 OR sr.cache_read_tokens > 0 OR sr.output_tokens > 0)
        """
    ).fetchall()
    if rows:
        updates: list[tuple[float, str, str, int]] = []
        for r in rows:
            mid = str(r["model_id"] or "")
            spec = pricing.resolve_model(mid, matrix)
            usd = round(
                pricing.compute_cost_usd(
                    spec,
                    int(r["input_tokens"] or 0),
                    int(r["cache_read_tokens"] or 0),
                    int(r["output_tokens"] or 0),
                ),
                6,
            )
            updates.append((usd, spec.pool, str(r["acc_id"] or "acc-1"), int(r["id"])))
        with conn:
            conn.executemany(
                "UPDATE steps_rollup SET step_usd = ?, pool = ?, account_id = ? WHERE id = ?",
                updates,
            )
        steps_updated = len(updates)

    # 2) Backfill tasks execution_mode & orchestrator_profile from steps_rollup
    cand_tasks = conn.execute(
        """
        SELECT DISTINCT t.id, t.conversation_id, t.task_seq, t.prompt_preview, t.extra_json
        FROM tasks t
        WHERE t.execution_mode = 'single'
          AND (
              LOWER(t.model_id) LIKE '%orchestrator%'
              OR LOWER(t.model_id) LIKE '%worker-agy%'
              OR EXISTS (
                  SELECT 1 FROM steps_rollup sr
                  WHERE sr.conversation_id = t.conversation_id
                    AND sr.task_seq = t.task_seq
                    AND (
                        LOWER(COALESCE(sr.tool_name, '')) IN ('exit_plan_mode', 'enter_plan_mode', 'swarm', 'read_board', 'post_message', 'swarm_wait', 'run_workflow')
                        OR LOWER(sr.model_id) LIKE '%orchestrator%'
                        OR LOWER(sr.model_id) LIKE '%worker-agy%'
                    )
              )
              OR (
                  SELECT COUNT(DISTINCT LOWER(TRIM(sr.model_id)))
                  FROM steps_rollup sr
                  WHERE sr.conversation_id = t.conversation_id
                    AND sr.task_seq = t.task_seq
                    AND TRIM(sr.model_id) != ''
              ) >= 2
          )
        """
    ).fetchall()

    for t in cand_tasks:
        st_rows = conn.execute(
            """
            SELECT model_id, input_tokens, cache_read_tokens, output_tokens, step_usd, tool_name
            FROM steps_rollup
            WHERE conversation_id = ? AND task_seq = ?
            ORDER BY step_index ASC
            """,
            (str(t["conversation_id"]), int(t["task_seq"])),
        ).fetchall()
        step_recs: list[dict[str, Any]] = []
        t_counts: dict[str, int] = {}
        for sr in st_rows:
            tn = str(sr["tool_name"] or "").strip()
            if tn:
                t_counts[tn] = t_counts.get(tn, 0) + 1
            step_recs.append(
                {
                    "model_id": str(sr["model_id"] or ""),
                    "input_tokens": int(sr["input_tokens"] or 0),
                    "cache_read_tokens": int(sr["cache_read_tokens"] or 0),
                    "output_tokens": int(sr["output_tokens"] or 0),
                    "step_usd": float(sr["step_usd"] or 0.0),
                    "tool_names": [tn] if tn else [],
                }
            )
        orch_info = classify_execution_from_steps(
            step_recs,
            t_counts,
            matrix=matrix,
            prompt_preview=str(t["prompt_preview"] or ""),
        )
        mode = str(orch_info.get("execution_mode") or "single")
        prof = str(orch_info.get("orchestrator_profile") or "")
        if mode == "single":
            continue
        extra: dict[str, Any] = {}
        if t["extra_json"]:
            try:
                parsed = json.loads(str(t["extra_json"]))
                if isinstance(parsed, dict):
                    extra = parsed
            except json.JSONDecodeError:
                extra = {}
        extra["orchestration"] = orch_info
        with conn:
            conn.execute(
                "UPDATE tasks SET execution_mode = ?, orchestrator_profile = ?, extra_json = ? WHERE id = ?",
                (mode, prof, json.dumps(extra), int(t["id"])),
            )
        tasks_updated += 1

    return {"steps_updated": steps_updated, "tasks_updated": tasks_updated}
