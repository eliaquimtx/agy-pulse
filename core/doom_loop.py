from __future__ import annotations

import json
import sqlite3

_EDIT_TOOLS = frozenset(
    {
        "edit_file",
        "write_file",
        "write_to_file",
        "replace_file_content",
        "multi_replace_file_content",
        "replace_symbol_body",
        "replace_content",
        "insert_after_symbol",
        "insert_before_symbol",
    }
)
_READ_SEARCH_TOOLS = frozenset(
    {
        "read_file",
        "view_file",
        "grep_search",
        "find_by_name",
        "list_dir",
        "search_web",
        "find_symbol",
        "get_symbols_overview",
        "codegraph_explore",
    }
)


def _bare_tool_name(name: str) -> str:
    raw = str(name or "").strip()
    if ":" in raw:
        return raw.rsplit(":", 1)[-1]
    return raw


def detect_doom_loop(
    conn: sqlite3.Connection,
    conversation_id: str,
    *,
    empirical_ctx_ceiling: int = 180_000,
) -> dict[str, object]:
    """Evaluate step-level doom-loop risk strictly over the current (latest) task."""
    task_row = conn.execute(
        """
        SELECT task_seq, root_task_seq, tool_error_count, context_after_tokens, extra_json
        FROM tasks
        WHERE conversation_id = ?
        ORDER BY task_seq DESC
        LIMIT 1
        """,
        (conversation_id,),
    ).fetchone()

    if task_row is None:
        return {
            "risk_score": 0,
            "status": "ok",
            "trigger_circuit_breaker": False,
            "dominant_pattern": "none",
            "reasons": [],
            "signals": {
                "identical_error_streak": 0,
                "edit_fail_oscillation": 0,
                "search_spin_steps": 0,
                "search_spin_tokens": 0,
                "context_pressure_ratio": 0.0,
                "checklist_stagnation_steps": 0,
                "file_thrash": 0,
                "tool_errors": 0,
            },
        }

    task_seq = int(task_row["task_seq"])
    root_task_seq = int(task_row["root_task_seq"] or task_seq)
    extra: dict[str, object] = {}
    try:
        parsed = json.loads(str(task_row["extra_json"] or "{}"))
        if isinstance(parsed, dict):
            extra = parsed
    except (json.JSONDecodeError, TypeError, ValueError):
        pass

    file_thrash = int(extra.get("file_thrash") or 0)
    steps = conn.execute(
        """
        SELECT step_index, tool_name, tool_error, input_tokens, output_tokens, context_tokens, checklist_step_id
        FROM steps_rollup
        WHERE conversation_id = ? AND task_seq = ?
        ORDER BY step_index ASC, id ASC
        """,
        (conversation_id, task_seq),
    ).fetchall()

    # 1. Identical error streak (consecutive steps with same tool_name and tool_error=1)
    max_err_streak = 0
    cur_streak = 0
    prev_err_tool: str | None = None
    step_tool_errors = 0
    max_ctx_tokens = int(task_row["context_after_tokens"] or 0)

    # 2. Edit-fail oscillation (edit -> error -> edit cycles)
    osc_cycles = 0
    saw_edit = False
    saw_err_after_edit = False

    # 3. Search spin (consecutive read/search steps with 0 edits and high token burn)
    cur_spin_steps = 0
    cur_spin_tokens = 0
    max_spin_steps = 0
    max_spin_tokens = 0

    for st in steps:
        tname = str(st["tool_name"] or "")
        terr = int(st["tool_error"] or 0)
        inp = int(st["input_tokens"] or 0)
        out = int(st["output_tokens"] or 0)
        ctx = int(st["context_tokens"] or 0)
        if ctx > max_ctx_tokens:
            max_ctx_tokens = ctx

        if terr > 0:
            step_tool_errors += 1
            if tname and tname == prev_err_tool:
                cur_streak += 1
            else:
                cur_streak = 1
                prev_err_tool = tname or "__err__"
            if cur_streak > max_err_streak:
                max_err_streak = cur_streak
            if saw_edit:
                saw_err_after_edit = True
        else:
            cur_streak = 0
            prev_err_tool = None

        bare = _bare_tool_name(tname)
        if bare in _EDIT_TOOLS:
            if saw_err_after_edit:
                osc_cycles += 1
                saw_err_after_edit = False
            saw_edit = True
            cur_spin_steps = 0
            cur_spin_tokens = 0
        elif bare in _READ_SEARCH_TOOLS:
            cur_spin_steps += 1
            cur_spin_tokens += inp + out
            if cur_spin_steps > max_spin_steps:
                max_spin_steps = cur_spin_steps
                max_spin_tokens = cur_spin_tokens
        else:
            if terr == 0:
                cur_spin_steps = 0
                cur_spin_tokens = 0

    tool_errors = max(step_tool_errors, int(task_row["tool_error_count"] or 0))
    effective_osc = max(osc_cycles, file_thrash - 1 if (file_thrash >= 3 and tool_errors >= 1) else 0)

    # 4. Context pressure ratio against empirical ceiling
    ceiling = max(1, int(empirical_ctx_ceiling))
    ctx_ratio = round(max_ctx_tokens / ceiling, 3)

    # 5. Checklist stagnation (steps spent on same active checklist_step_id without completion)
    stagnation_steps = 0
    active_cs = conn.execute(
        """
        SELECT id FROM checklist_steps
        WHERE conversation_id = ? AND root_task_seq = ? AND status = 'in_progress'
        ORDER BY step_order ASC
        LIMIT 1
        """,
        (conversation_id, root_task_seq),
    ).fetchone()
    if active_cs is not None:
        cs_id = int(active_cs["id"])
        stagnation_steps = sum(1 for st in steps if st["checklist_step_id"] == cs_id)

    # Score aggregation
    score = 0
    reasons: list[str] = []
    pattern_scores: dict[str, int] = {}

    if max_err_streak >= 3:
        pts = 75 + min(20, (max_err_streak - 3) * 10)
        score += pts
        pattern_scores["identical_error_streak"] = pts
        reasons.append(f"{max_err_streak} erros consecutivos na mesma ferramenta")
    elif max_err_streak == 2:
        score += 30
        pattern_scores["identical_error_streak"] = 30
        reasons.append("2 erros consecutivos na mesma ferramenta")

    if effective_osc >= 3 and tool_errors >= 2:
        pts = 75
        score = max(score, pts)
        pattern_scores["edit_fail_oscillation"] = pts
        reasons.append(f"oscilacao edit-erro ({effective_osc} ciclos, file_thrash={file_thrash})")
    elif effective_osc >= 2 and tool_errors >= 1:
        pts = 45
        score += pts
        pattern_scores["edit_fail_oscillation"] = pts
        reasons.append(f"oscilacao edit-erro ({effective_osc} ciclos)")

    if max_spin_steps >= 6 and max_spin_tokens >= 20_000:
        pts = 25
        score += pts
        pattern_scores["search_spin"] = pts
        reasons.append(f"espiral de leitura ({max_spin_steps} passos, {max_spin_tokens:,} tokens sem edicao)")

    if ctx_ratio >= 0.85:
        pts = 20
        score += pts
        pattern_scores["context_pressure"] = pts
        reasons.append(f"contexto em {int(ctx_ratio * 100)}% do teto empirico")

    if stagnation_steps >= 10:
        pts = 15
        score += pts
        pattern_scores["checklist_stagnation"] = pts
        reasons.append(f"etapa de checklist estagnada ha {stagnation_steps} passos")

    risk_score = min(100, score)
    trigger_cb = (
        risk_score >= 75
        or max_err_streak >= 3
        or (effective_osc >= 3 and tool_errors >= 2)
    )
    if trigger_cb:
        risk_score = max(risk_score, 75)
        status = "critical_loop"
    elif risk_score >= 45:
        status = "watch"
    else:
        status = "ok"

    dominant_pattern = (
        max(pattern_scores.items(), key=lambda kv: kv[1])[0]
        if pattern_scores
        else "none"
    )

    return {
        "risk_score": risk_score,
        "status": status,
        "trigger_circuit_breaker": trigger_cb,
        "dominant_pattern": dominant_pattern,
        "reasons": reasons,
        "signals": {
            "identical_error_streak": max_err_streak,
            "edit_fail_oscillation": effective_osc,
            "search_spin_steps": max_spin_steps,
            "search_spin_tokens": max_spin_tokens,
            "context_pressure_ratio": ctx_ratio,
            "checklist_stagnation_steps": stagnation_steps,
            "file_thrash": file_thrash,
            "tool_errors": tool_errors,
        },
    }


def build_circuit_breaker_injection(
    loop_result: dict[str, object],
    *,
    agent_nudge_enabled: bool = True,
) -> dict[str, object] | None:
    """Build Antigravity hook injectSteps payload for critical doom loops (zero emojis)."""
    if not loop_result.get("trigger_circuit_breaker"):
        return None

    score = int(loop_result.get("risk_score") or 0)
    pattern = str(loop_result.get("dominant_pattern") or "loop")
    reasons = loop_result.get("reasons")
    reason_text = "; ".join(str(r) for r in reasons) if isinstance(reasons, list) and reasons else pattern

    user_markdown = (
        f"[agy-pulse] Circuit Breaker acionado (risco {score}/100): {reason_text}. "
        "Recomenda-se pausar, revisar a causa raiz ou trocar de estrategia antes de novas tentativas."
    )
    system_message = (
        f"[agy-pulse Circuit Breaker] Loop critico detectado ({reason_text}). "
        "Pare de repetir a mesma abordagem. Diagnostique a causa raiz a partir do ultimo erro ou peca esclarecimento ao usuario."
        if agent_nudge_enabled
        else ""
    )

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": system_message,
                    "metadata": {
                        "user_markdown": user_markdown,
                    },
                }
            }
        ]
    }
