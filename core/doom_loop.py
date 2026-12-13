from __future__ import annotations

import json
import sqlite3

from . import pricing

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
        SELECT task_seq, root_task_seq, model_id, task_archetype, output_tokens,
               tool_error_count, context_after_tokens, extra_json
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
            "current_model_id": "",
            "task_archetype": "",
            "context_tokens": 0,
            "step_count": 0,
            "total_output_tokens": 0,
            "signals": {
                "identical_error_streak": 0,
                "edit_fail_oscillation": 0,
                "search_spin_steps": 0,
                "search_spin_tokens": 0,
                "context_pressure_ratio": 0.0,
                "checklist_stagnation_steps": 0,
                "file_thrash": 0,
                "tool_errors": 0,
                "horizon_cliff": False,
                "overthinking_burn": False,
                "total_output_tokens": 0,
            },
        }

    task_seq = int(task_row["task_seq"])
    root_task_seq = int(task_row["root_task_seq"] or task_seq)
    current_model_id = str(task_row["model_id"] or "").strip().lower()
    task_archetype = str(task_row["task_archetype"] or "").strip().lower()
    task_output_tokens = int(task_row["output_tokens"] or 0)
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
    step_output_tokens = 0

    for st in steps:
        tname = str(st["tool_name"] or "")
        terr = int(st["tool_error"] or 0)
        inp = int(st["input_tokens"] or 0)
        out = int(st["output_tokens"] or 0)
        step_output_tokens += out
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

    # 6. Horizon Cliff (workhorse Hydrogen degrading on long open/debug horizons — LiveBench/SWE-sweep)
    total_output_tokens = max(step_output_tokens, task_output_tokens)
    is_hydrogen = "hydrogen" in current_model_id
    is_hydrogen_high = is_hydrogen and ("high" in current_model_id)
    horizon_cliff = bool(
        is_hydrogen
        and (
            (len(steps) >= 8 and tool_errors >= 2)
            or (max_ctx_tokens >= 100_000 and tool_errors >= 1)
            or (task_archetype == "debug" and effective_osc >= 2 and tool_errors >= 1)
        )
    )
    if horizon_cliff:
        pts = 25
        score += pts
        pattern_scores["horizon_cliff"] = pts
        reasons.append("modelo economico em horizonte longo/debug sem convergencia")

    # 7. Overthinking burn (Hydrogen high/xhigh burning excess output/thinking tokens without converging)
    overthinking_burn = bool(
        is_hydrogen_high
        and total_output_tokens >= 18_000
        and (tool_errors >= 1 or max_spin_steps >= 4 or stagnation_steps >= 6)
    )
    if overthinking_burn:
        pts = 20
        score += pts
        pattern_scores["overthinking_burn"] = pts
        reasons.append(
            f"overthinking detectado ({total_output_tokens:,} tokens de output/thinking sem progresso)"
        )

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
        "current_model_id": current_model_id,
        "task_archetype": task_archetype,
        "context_tokens": max_ctx_tokens,
        "step_count": len(steps),
        "total_output_tokens": total_output_tokens,
        "signals": {
            "identical_error_streak": max_err_streak,
            "edit_fail_oscillation": effective_osc,
            "search_spin_steps": max_spin_steps,
            "search_spin_tokens": max_spin_tokens,
            "context_pressure_ratio": ctx_ratio,
            "checklist_stagnation_steps": stagnation_steps,
            "file_thrash": file_thrash,
            "tool_errors": tool_errors,
            "horizon_cliff": horizon_cliff,
            "overthinking_burn": overthinking_burn,
            "total_output_tokens": total_output_tokens,
        },
    }


def resolve_escalation_target(
    current_model_id: str,
    matrix: dict[str, object] | None = None,
    *,
    dominant_pattern: str = "none",
    task_archetype: str = "",
    context_tokens: int = 0,
    empirical_ctx_ceiling: int = 180_000,
) -> dict[str, object]:
    """Compute the Verifier-Aware escalation target model and KV-cache-safe handoff mode."""
    cur = str(current_model_id or "").strip().lower()
    pat = str(dominant_pattern or "none").strip().lower()
    arch = str(task_archetype or "").strip().lower()
    ctx = max(0, int(context_tokens or 0))
    mat = matrix if isinstance(matrix, dict) else pricing.load_matrix()

    # Ordered escalation candidates by current model + failure regime
    if not cur or "hydrogen-low" in cur:
        if arch in ("debug", "plan", "review") or pat in ("horizon_cliff", "search_spin") or ctx >= 80_000:
            candidates = ["gemini-4-neon-medium", "gemini-4-neon-low", "gemini-4-neon-high"]
            rationale = "horizonte longo ou debugging denso exige raciocinio mais profundo que Hydrogen Low"
        else:
            candidates = ["gemini-4-hydrogen-high", "gemini-4-neon-low", "gemini-4-neon-medium"]
            rationale = "escalacao economica de Hydrogen Low para execucao de maior precisao"
    elif "hydrogen" in cur:
        if arch in ("plan", "review") or pat in ("search_spin", "checklist_stagnation"):
            candidates = ["gemini-4-neon-high", "gemini-4-neon-medium"]
            rationale = "Hydrogen atingiu limite de horizonte/busca; Neon High lidera bug-finding e arquitetura"
        else:
            candidates = ["gemini-4-neon-medium", "gemini-4-neon-high"]
            rationale = "Hydrogen entrou em loop/overthinking; Neon Medium oferece maior taxa de resolucao em debug"
    elif "neon-low" in cur:
        if arch in ("plan", "review") or pat in ("search_spin", "checklist_stagnation"):
            candidates = ["gemini-4-neon-high", "gemini-4-neon-medium"]
            rationale = "escalacao de Neon Low para Neon High para destravar causa-raiz"
        else:
            candidates = ["gemini-4-neon-medium", "gemini-4-neon-high"]
            rationale = "escalacao de Neon Low para Neon Medium para quebrar o ciclo de erro"
    elif "neon-medium" in cur:
        candidates = ["gemini-4-neon-high", "gemini-4-neon-xhigh", "gemini-4-carbon-high"]
        rationale = "Neon High lidera bug-finding e diagnostico de causa-raiz profunda"
    elif "neon-high" in cur:
        candidates = ["gemini-4-neon-xhigh", "gemini-4-carbon-high"]
        rationale = "deadlock em Neon High exige teto maximo de raciocinio (Neon Xhigh ou Carbon High)"
    elif "neon-xhigh" in cur:
        candidates = ["gemini-4-carbon-high"]
        rationale = "deadlock critico apos Neon Xhigh: ultima escalacao disponivel (Carbon High)"
    elif "claude-sonnet" in cur:
        candidates = ["gemini-4-neon-high", "claude-opus-5-5-high"]
        rationale = "escalacao para modelo de revisao profunda para encerrar o loop"
    else:
        candidates = ["gemini-4-neon-medium", "gemini-4-neon-high"]
        rationale = "escalacao padrao para diagnostico cirurgico de causa-raiz"

    chosen_id = ""
    chosen_display = ""
    chosen_tier = "T2"
    for cand in candidates:
        spec = pricing.resolve_model(cand, mat)
        if spec.priced and spec.status == "active" and not spec.pareto_dominated and spec.model_id != cur:
            chosen_id = spec.model_id
            chosen_display = spec.display_name
            chosen_tier = spec.tier
            break

    if not chosen_id:
        fallback = pricing.resolve_model("gemini-4-neon-high", mat)
        chosen_id = fallback.model_id
        chosen_display = fallback.display_name
        chosen_tier = fallback.tier

    switching_model = bool(chosen_id and chosen_id != cur)
    ctx_ratio = ctx / max(1, int(empirical_ctx_ceiling))
    prefer_new_chat = bool(switching_model or ctx >= 100_000 or ctx_ratio >= 0.65)
    handoff_mode = "new_chat_preferred" if prefer_new_chat else "compact_or_new_chat"

    return {
        "current_model_id": cur,
        "target_model_id": chosen_id,
        "target_display_name": chosen_display,
        "target_tier": chosen_tier,
        "switching_model": switching_model,
        "handoff_mode": handoff_mode,
        "prefer_new_chat": prefer_new_chat,
        "rationale": rationale,
    }


def build_circuit_breaker_injection(
    loop_result: dict[str, object],
    *,
    agent_nudge_enabled: bool = True,
    matrix: dict[str, object] | None = None,
    project_name: str = "",
) -> dict[str, object] | None:
    """Build Antigravity hook injectSteps payload for critical doom loops with Stop & Escalate Handoff (zero emojis)."""
    if not loop_result.get("trigger_circuit_breaker"):
        return None

    score = int(loop_result.get("risk_score") or 0)
    pattern = str(loop_result.get("dominant_pattern") or "loop")
    reasons = loop_result.get("reasons")
    reason_text = "; ".join(str(r) for r in reasons) if isinstance(reasons, list) and reasons else pattern

    escalation = resolve_escalation_target(
        str(loop_result.get("current_model_id") or ""),
        matrix=matrix,
        dominant_pattern=pattern,
        task_archetype=str(loop_result.get("task_archetype") or ""),
        context_tokens=int(loop_result.get("context_tokens") or 0),
    )
    target_name = str(escalation["target_display_name"])
    target_id = str(escalation["target_model_id"])
    target_tier = str(escalation["target_tier"])
    rationale = str(escalation["rationale"])
    prefer_new_chat = bool(escalation["prefer_new_chat"])

    handoff_hint = (
        "Abra um Novo Chat (evita cold prefill caro sobre logs de erro) ou rode /compact antes de trocar"
        if prefer_new_chat
        else "Rode /compact ou abra um Novo Chat antes de continuar"
    )
    proj_tag = f" | Projeto: {project_name}" if project_name else ""

    user_markdown = (
        f"[agy-pulse] Circuit Breaker acionado (risco {score}/100): {reason_text}. "
        f"Sugestao de escalacao: **{target_name}** (`{target_tier}` — {rationale}). "
        f"{handoff_hint}.{proj_tag}"
    )
    if agent_nudge_enabled:
        system_message = (
            f"[agy-pulse Stop & Escalate] Loop critico ou perda de convergencia detectada (risco {score}/100: {reason_text}). "
            "INTERROMPA imediatamente novas tool calls de tentativa e erro. "
            "Responda ao usuario agora contendo obrigatoriamente: "
            "(1) diagnostico objetivo do problema/erro que travou e lista dos arquivos tocados; "
            f"(2) recomendacao de escalar para {target_name} ({target_id}, {target_tier} — {rationale}); "
            "(3) um bloco `text` copiavel pronto para colar em um Novo Chat "
            "(ou logo apos rodar `/compact` nesta conversa, caso o usuario prefira manter a thread) "
            "contendo workspace/branch, objetivo, progresso ja validado, erro exato e arquivos relevantes."
        )
    else:
        system_message = ""

    return {
        "injectSteps": [
            {
                "systemMessage": {
                    "systemMessage": system_message,
                    "metadata": {
                        "user_markdown": user_markdown,
                        "escalation": escalation,
                    },
                }
            }
        ]
    }
