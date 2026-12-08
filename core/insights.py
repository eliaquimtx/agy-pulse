"""Actionable human-friendly insights synthesizer for Agy-Pulse.

Translates raw telemetry (live_advisory, live_quota, predictions,
pool_concurrency, latest_chat, archetype_guide) into up to 4 clear,
jargon-free Portuguese recommendations with direct UI actions.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

Severity = Literal["danger", "warn", "pred", "ok"]

_SEVERITY_RANK: dict[str, int] = {
    "danger": 0,
    "warn": 1,
    "pred": 2,
    "ok": 3,
}


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        num = float(val)
        if num != num:  # NaN guard
            return default
        return num
    except (TypeError, ValueError):
        return default


def _safe_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _fmt_duration_short(minutes: float) -> str:
    mins = max(1, int(round(minutes)))
    hours, rem = divmod(mins, 60)
    if hours <= 0:
        return f"~{rem}min"
    if rem == 0:
        return f"~{hours}h"
    return f"~{hours}h {rem:02d}min"


def _fmt_tokens_k(tokens: int) -> str:
    if tokens >= 1000:
        return f"{round(tokens / 1000)}k"
    return str(max(0, tokens))


def _pretty_model_name(model_id: str) -> str:
    raw = (model_id or "").strip()
    if not raw:
        return "um modelo mais leve"
    cleaned = raw.replace("_", "-").split("/")[-1]
    parts = [p for p in cleaned.split("-") if p]
    return " ".join(p.upper() if p in ("gpt", "oss") else p.capitalize() for p in parts)


def _find_active_windows(state: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    active_id = str(state.get("active_account_id") or "").strip()
    live_quota = state.get("live_quota")
    if not isinstance(live_quota, list):
        return {}, []

    active_windows: dict[str, dict[str, Any]] = {}
    other_accounts: list[dict[str, Any]] = []
    for entry in live_quota:
        if not isinstance(entry, dict):
            continue
        acc_id = str(entry.get("account_id") or "").strip()
        wins = entry.get("windows") if isinstance(entry.get("windows"), list) else []
        if acc_id == active_id:
            for w in wins:
                if isinstance(w, dict) and str(w.get("window_type") or "5h") == "5h":
                    pool = str(w.get("pool") or "").strip()
                    if pool:
                        active_windows[pool] = w
        else:
            other_accounts.append(entry)
    return active_windows, other_accounts


def _account_name_map(state: dict[str, Any]) -> dict[str, str]:
    accounts = state.get("accounts")
    if not isinstance(accounts, list):
        return {}
    out: dict[str, str] = {}
    for acc in accounts:
        if isinstance(acc, dict):
            aid = str(acc.get("id") or "").strip()
            name = str(acc.get("label") or acc.get("name") or aid or "Outra conta").strip()
            if aid:
                out[aid] = name
    return out


def _is_advisory_fresh(advisory: dict[str, Any], max_age_minutes: int = 20) -> bool:
    if str(advisory.get("status") or "").strip().lower() == "committed":
        return False
    raw_ts = advisory.get("ts")
    if not raw_ts:
        return True
    text = str(raw_ts).strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        age_sec = (datetime.now(timezone.utc) - dt).total_seconds()
        return age_sec <= max_age_minutes * 60.0
    except ValueError:
        return True


def build_actionable_insights(
    state: dict[str, Any],
    max_items: int = 4,
) -> list[dict[str, Any]]:
    """Synthesize up to `max_items` human-readable insights from global state."""
    if not isinstance(state, dict):
        state = {}

    settings_obj = state.get("settings") if isinstance(state.get("settings"), dict) else {}
    pool_pref = str(settings_obj.get("poolPreference") or "balanced").strip().lower() if "poolPreference" in settings_obj else "balanced"

    candidates: list[dict[str, Any]] = []
    active_windows, other_accounts = _find_active_windows(state)
    acc_names = _account_name_map(state)

    # 1. Overkill / Underpowered model detection (live_advisory with 20m TTL)
    advisory = state.get("live_advisory")
    if isinstance(advisory, dict) and advisory.get("should_notify") and _is_advisory_fresh(advisory):
        sev_raw = str(advisory.get("severity") or "").lower()
        rec_model = _pretty_model_name(str(advisory.get("recommended_model_id") or ""))
        if sev_raw in ("overkill", "warn", "warning", "danger"):
            candidates.append(
                {
                    "id": "insight-overkill-model",
                    "severity": "danger" if sev_raw == "danger" else "warn",
                    "category": "overkill_model",
                    "badge": "Modelo pesado demais",
                    "metric": rec_model,
                    "title": f"Você pode economizar trocando para {rec_model}",
                    "body": (
                        f"A tarefa atual não exige o modelo mais caro. Usar {rec_model} "
                        "entrega o mesmo resultado consumindo bem menos da sua cota."
                    ),
                    "action_label": "Ver guia de modelos",
                    "action_target": "tab:planejar:models",
                }
            )
        elif sev_raw == "underpowered":
            candidates.append(
                {
                    "id": "insight-underpowered-model",
                    "severity": "warn",
                    "category": "underpowered_model",
                    "badge": "Modelo abaixo do ideal",
                    "metric": rec_model,
                    "title": f"Considere subir para {rec_model} para evitar retrabalho",
                    "body": (
                        f"A tarefa atual indica complexidade acima do modelo em uso. "
                        f"Subir para {rec_model} reduz retries e acelera a conclusão."
                    ),
                    "action_label": "Ver guia de modelos",
                    "action_target": "tab:planejar:models",
                }
            )

    # 2. Chat context pressure (predictions.active_chats_behavior or latest_chat)
    predictions = state.get("predictions") if isinstance(state.get("predictions"), dict) else {}
    active_chats = predictions.get("active_chats_behavior")
    if not isinstance(active_chats, list):
        active_chats = []

    pressure_chat: dict[str, Any] | None = None
    for chat in active_chats:
        if not isinstance(chat, dict):
            continue
        ctx_tokens = _safe_int(chat.get("current_context_tokens"), 0)
        turns_to_150k = chat.get("turns_to_150k")
        if ctx_tokens >= 100_000 or (turns_to_150k is not None and _safe_int(turns_to_150k, 99) <= 5):
            pressure_chat = chat
            break

    if pressure_chat is None:
        latest_chat = state.get("latest_chat")
        if isinstance(latest_chat, dict):
            last_task = latest_chat.get("last_task") if isinstance(latest_chat.get("last_task"), dict) else {}
            ctx_after = _safe_int(last_task.get("context_after_tokens"), 0)
            if ctx_after >= 100_000:
                pressure_chat = {
                    "title": str(latest_chat.get("conversation_id") or "chat atual")[:24],
                    "current_context_tokens": ctx_after,
                    "turns_to_150k": None,
                }

    if pressure_chat is not None:
        ctx_tokens = _safe_int(pressure_chat.get("current_context_tokens"), 0)
        turns_left = pressure_chat.get("turns_to_150k")
        chat_title = str(pressure_chat.get("title") or "Chat atual").strip() or "Chat atual"
        is_critical = ctx_tokens >= 140_000 or (turns_left is not None and _safe_int(turns_left, 99) <= 2)
        turns_hint = (
            f" Deve atingir o limite ideal em ~{_safe_int(turns_left, 1)} turnos."
            if turns_left is not None and _safe_int(turns_left, 99) <= 8
            else ""
        )
        candidates.append(
            {
                "id": "insight-chat-context",
                "severity": "danger" if is_critical else "warn",
                "category": "chat_context_pressure",
                "badge": "Chat ficando longo",
                "metric": _fmt_tokens_k(ctx_tokens),
                "title": f"Compacte o chat '{chat_title}' para evitar gasto extra",
                "body": (
                    f"O histórico já chegou a {_fmt_tokens_k(ctx_tokens)} tokens.{turns_hint} "
                    "Rodar /compact ou abrir um novo chat mantém o custo baixo."
                ),
                "action_label": "Ver contexto do chat",
                "action_target": "scroll:hoje-chat",
            }
        )

    # 3. Runway shortfall before reset
    runway_by_pool = predictions.get("runway_by_pool")
    if isinstance(runway_by_pool, dict):
        for pool_key, label in (("gemini", "Gemini"), ("claude_gpt", "Claude / GPT")):
            rw = runway_by_pool.get(pool_key)
            win = active_windows.get(pool_key)
            if not isinstance(rw, dict):
                continue
            breach_prob = _safe_float(rw.get("breach_prob_pct"), 0.0)
            exhaust_min = _safe_float(rw.get("exhaust_minutes_p50"), 0.0)
            rem_pct = _safe_float(win.get("estimated_remaining_pct"), 100.0) if isinstance(win, dict) else 100.0
            if breach_prob >= 55.0 or (exhaust_min > 0 and exhaust_min <= 90.0 and rem_pct <= 45.0):
                dur_txt = _fmt_duration_short(exhaust_min) if exhaust_min > 0 else "pouco tempo"
                candidates.append(
                    {
                        "id": f"insight-runway-{pool_key}",
                        "severity": "danger" if breach_prob >= 75.0 or rem_pct <= 20.0 else "pred",
                        "category": "runway_shortfall",
                        "badge": "Cota acabando antes da hora",
                        "metric": dur_txt,
                        "title": f"{label} pode zerar em {dur_txt} no ritmo atual",
                        "body": (
                            f"Mantendo a velocidade de agora, o pool {label} tende a acabar antes "
                            "da renovação. Vale reduzir o peso dos modelos ou alternar de conta."
                        ),
                        "action_label": "Ver previsão do ciclo",
                        "action_target": "tab:planejar:runway",
                    }
                )
                break

    # 4. Idle pool or surplus on another account
    gem_win = active_windows.get("gemini")
    cg_win = active_windows.get("claude_gpt")
    gem_raw = gem_win.get("estimated_remaining_pct") if isinstance(gem_win, dict) else None
    cg_raw = cg_win.get("estimated_remaining_pct") if isinstance(cg_win, dict) else None
    gem_pct = _safe_float(gem_raw, 100.0) if gem_raw is not None else None
    cg_pct = _safe_float(cg_raw, 100.0) if cg_raw is not None else None

    idle_pool_emitted = False
    if gem_pct is not None and cg_pct is not None:
        if gem_pct <= 45.0 and cg_pct >= 85.0 and pool_pref != "gemini_first":
            idle_pool_emitted = True
            candidates.append(
                {
                    "id": "insight-idle-claude-gpt",
                    "severity": "pred",
                    "category": "idle_pool_or_surplus",
                    "badge": "Folga parada",
                    "metric": f"{round(cg_pct)}% livre",
                    "title": "Seu pool Claude / GPT está praticamente intacto",
                    "body": (
                        f"Enquanto Gemini está em {round(gem_pct)}%, Claude / GPT ainda tem "
                        f"{round(cg_pct)}% disponível. Use esse espaço para aliviar a conta atual."
                    ),
                    "action_label": "Focar em Claude / GPT",
                    "action_target": "pool:claude_gpt",
                }
            )
        elif cg_pct <= 45.0 and gem_pct >= 85.0:
            idle_pool_emitted = True
            candidates.append(
                {
                    "id": "insight-idle-gemini",
                    "severity": "pred",
                    "category": "idle_pool_or_surplus",
                    "badge": "Folga parada",
                    "metric": f"{round(gem_pct)}% livre",
                    "title": "Seu pool Gemini está com bastante folga",
                    "body": (
                        f"Claude / GPT caiu para {round(cg_pct)}%, mas Gemini segue com "
                        f"{round(gem_pct)}% livre. Direcione tarefas rotineiras para Gemini."
                    ),
                    "action_label": "Focar em Gemini",
                    "action_target": "pool:gemini",
                }
            )
    if not idle_pool_emitted and other_accounts and (gem_pct is not None and gem_pct <= 40.0):
        best_acc_name = ""
        best_pct = 0.0
        for other in other_accounts:
            aid = str(other.get("account_id") or "")
            for w in other.get("windows") or []:
                if isinstance(w, dict) and str(w.get("pool") or "") == "gemini":
                    p = _safe_float(w.get("estimated_remaining_pct"), 0.0)
                    if p > best_pct:
                        best_pct = p
                        best_acc_name = acc_names.get(aid, "outra conta")
        if best_pct >= 75.0 and best_acc_name:
            candidates.append(
                {
                    "id": "insight-surplus-account",
                    "severity": "pred",
                    "category": "idle_pool_or_surplus",
                    "badge": "Outra conta livre",
                    "metric": f"{round(best_pct)}%",
                    "title": f"A conta {best_acc_name} tem {round(best_pct)}% de cota pronta",
                    "body": (
                        "Quando a conta atual apertar, você já tem margem confortável em "
                        f"{best_acc_name} para continuar sem interrupções."
                    ),
                    "action_label": "Gerenciar contas",
                    "action_target": "tab:contas",
                }
            )

    # 5. Rework loop or high concurrency
    rework_hit: dict[str, Any] | None = None
    for chat in active_chats:
        if not isinstance(chat, dict):
            continue
        rw_loop = chat.get("rework_loop")
        if isinstance(rw_loop, dict) and _safe_float(rw_loop.get("risk_score"), 0.0) >= 60.0:
            rework_hit = chat
            break

    concurrency = state.get("pool_concurrency")
    active_count = (
        _safe_int(
            concurrency.get("total_active_primary")
            if concurrency.get("total_active_primary") is not None
            else concurrency.get("active_chat_count"),
            0,
        )
        if isinstance(concurrency, dict)
        else 0
    )

    if rework_hit is not None:
        title = str(rework_hit.get("title") or "chat atual").strip() or "chat atual"
        candidates.append(
            {
                "id": "insight-rework-loop",
                "severity": "warn",
                "category": "rework_or_concurrency",
                "badge": "Retrabalho detectado",
                "metric": "Atenção",
                "title": f"Muitas tentativas seguidas em '{title}'",
                "body": (
                    "O agente repetiu ajustes parecidos nos últimos turnos. Vale pausar, "
                    "revisar o objetivo ou subir um nível de modelo para resolver de primeira."
                ),
                "action_label": "Simular outro modelo",
                "action_target": "tab:planejar",
            }
        )
    elif active_count >= 3:
        candidates.append(
            {
                "id": "insight-high-concurrency",
                "severity": "warn",
                "category": "rework_or_concurrency",
                "badge": "Vários chats juntos",
                "metric": f"{active_count} ativos",
                "title": f"{active_count} chats estão consumindo a mesma conta ao mesmo tempo",
                "body": (
                    "Rodar muitos agentes em paralelo acelera o consumo da janela de 5 horas. "
                    "Finalize ou pause os chats secundários se quiser esticar a autonomia."
                ),
                "action_label": "Ver contas e ritmo",
                "action_target": "tab:contas",
            }
        )

    # 6. Account rotation / context action recommendations if present in state
    acc_rot = state.get("account_rotation")
    if isinstance(acc_rot, dict) and acc_rot.get("should_rotate"):
        target_label = str(acc_rot.get("target_account_label") or acc_rot.get("target_account_id") or "outra conta")
        candidates.append(
            {
                "id": "insight-account-rotation",
                "severity": "warn",
                "category": "account_rotation",
                "badge": "Rotação de conta",
                "metric": target_label,
                "title": f"Alterne para a conta {target_label} para manter o ritmo",
                "body": str(acc_rot.get("reason") or f"A conta {target_label} tem mais folga disponível agora."),
                "action_label": "Trocar conta",
                "action_target": "tab:contas",
            }
        )

    ctx_act = state.get("context_action")
    if isinstance(ctx_act, dict) and ctx_act.get("action") in ("compact", "new_chat"):
        candidates.append(
            {
                "id": "insight-context-action",
                "severity": "warn",
                "category": "context_action",
                "badge": "Ação de contexto",
                "metric": str(ctx_act.get("action")),
                "title": str(ctx_act.get("title") or "Ajuste o contexto do chat"),
                "body": str(ctx_act.get("reason") or "Compactar ou iniciar um novo chat reduz o custo por turno."),
                "action_label": "Ver contexto",
                "action_target": "scroll:hoje-chat",
            }
        )

    # Sort by severity rank and cap to max_items
    candidates.sort(key=lambda item: _SEVERITY_RANK.get(str(item.get("severity")), 9))
    result = candidates[: max(1, int(max_items))]

    if not result:
        return [
            {
                "id": "insight-balanced-usage",
                "severity": "ok",
                "category": "balanced_usage",
                "badge": "Ritmo saudável",
                "metric": "Tudo certo",
                "title": "Seu uso de cota está equilibrado agora",
                "body": (
                    "Nenhum desperdício ou risco de esgotamento detectado no momento. "
                    "Continue no ritmo atual e acompanhe a renovação automática das contas."
                ),
                "action_label": "Simular próxima tarefa",
                "action_target": "tab:planejar",
            }
        ]

    return result
