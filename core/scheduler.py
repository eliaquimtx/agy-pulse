from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from core import accounts, quota

_EXHAUSTED_5H_PCT = 15.0
_EXHAUSTED_WEEKLY_PCT = 10.0
_CLEAN_CONTEXT_CEILING = 140_000


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def _fmt_iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _safe_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val) if val is not None else default
    except (TypeError, ValueError):
        return default


def _account_pool_snapshot(
    live_acc: dict[str, Any] | None,
    pool: str,
    now_dt: datetime,
) -> dict[str, Any]:
    w5: dict[str, Any] = {}
    ww: dict[str, Any] = {}
    windows = live_acc.get("windows") if isinstance(live_acc, dict) else None
    if isinstance(windows, list):
        for w in windows:
            if not isinstance(w, dict) or str(w.get("pool") or "") != pool:
                continue
            wtype = str(w.get("window_type") or "")
            if wtype == "5h":
                w5 = w
            elif wtype == "weekly":
                ww = w

    rem_5h = w5.get("estimated_remaining_pct")
    rem_w = ww.get("estimated_remaining_pct")
    reset_5h_iso = w5.get("reset_time") or w5.get("reset_at_iso")
    reset_5h_dt = _parse_iso(reset_5h_iso)
    hours_to_reset: float | None = None
    if reset_5h_dt is not None:
        hours_to_reset = max(0.0, (reset_5h_dt - now_dt).total_seconds() / 3600.0)

    rem_5h_f = _safe_float(rem_5h, 100.0) if rem_5h is not None else 100.0
    rem_w_f = _safe_float(rem_w, 100.0) if rem_w is not None else 100.0
    usable = rem_5h_f > _EXHAUSTED_5H_PCT and rem_w_f > _EXHAUSTED_WEEKLY_PCT
    return {
        "pool": pool,
        "calibrated": bool(w5.get("calibrated")),
        "rem_5h": round(rem_5h_f, 1),
        "rem_weekly": round(rem_w_f, 1),
        "reset_5h_iso": str(reset_5h_iso) if reset_5h_iso else None,
        "hours_to_reset": round(hours_to_reset, 2) if hours_to_reset is not None else None,
        "usable": usable,
    }


def _score_candidate(snap: dict[str, Any]) -> float:
    """Prioritize accounts with an active, soon-to-expire 5h window (staggered reset),
    preserving unstarted 100% accounts and weekly headroom."""
    if not snap["usable"]:
        return -1e6
    rem_5h = float(snap["rem_5h"])
    rem_w = float(snap["rem_weekly"])
    h_reset = snap["hours_to_reset"]

    # Active staggered window expiring soon gets strong priority so quota isn't wasted on reset
    if h_reset is not None and 0.05 <= h_reset <= 5.0:
        urgency = max(0.0, (5.0 - h_reset) / 5.0)
        return 200.0 + urgency * 120.0 + rem_5h * 0.8 + rem_w * 0.3

    # Otherwise prefer highest remaining 5h + weekly headroom
    return 100.0 + rem_5h * 0.6 + rem_w * 0.4


def compute_account_rotation_schedule(
    conn: sqlite3.Connection,
    settings_cfg: dict[str, Any] | None = None,
    *,
    now_iso: str | None = None,
    horizon_hours: int = 12,
) -> dict[str, Any]:
    """Compute a 12h multi-account rotation plan honoring poolPreference and staggered 5h resets."""
    cfg = settings_cfg or {}
    now_dt = _parse_iso(now_iso) or datetime.now(timezone.utc)
    pool_pref = str(cfg.get("poolPreference") or "gemini_first").strip().lower()
    accts = accounts.list_accounts(conn)
    if not accts:
        accts = [{"id": "acc-1", "label": "Conta 1", "is_active": 1}]

    active_id = str(cfg.get("activeAccountId") or "").strip()
    if not active_id or not any(str(a["id"]) == active_id for a in accts):
        active_id = accounts.get_active_account_id(conn)

    label_by_id = {str(a["id"]): str(a.get("label") or a["id"]) for a in accts}

    live_list = quota.compute_live_quota_status(conn, accts)
    live_by_id = {str(item.get("account_id") or item.get("id") or ""): item for item in live_list if isinstance(item, dict)}

    gemini_snaps: dict[str, dict[str, Any]] = {}
    claude_snaps: dict[str, dict[str, Any]] = {}
    for a in accts:
        aid = str(a["id"])
        live_acc = live_by_id.get(aid)
        gemini_snaps[aid] = _account_pool_snapshot(live_acc, "gemini", now_dt)
        claude_snaps[aid] = _account_pool_snapshot(live_acc, "claude_gpt", now_dt)

    usable_gemini = [aid for aid, s in gemini_snaps.items() if s["usable"]]
    all_gemini_exhausted = len(usable_gemini) == 0

    if pool_pref == "claude_first":
        usable_claude = [aid for aid, s in claude_snaps.items() if s["usable"]]
        if usable_claude:
            rec_pool = "claude_gpt"
            rec_id = max(usable_claude, key=lambda aid: _score_candidate(claude_snaps[aid]))
            reason = f"Preferência claude_first: {label_by_id[rec_id]} tem {claude_snaps[rec_id]['rem_5h']:.0f}% na janela 5h."
        elif usable_gemini:
            rec_pool = "gemini"
            rec_id = max(usable_gemini, key=lambda aid: _score_candidate(gemini_snaps[aid]))
            reason = f"Claude esgotado; usando {label_by_id[rec_id]} (Gemini {gemini_snaps[rec_id]['rem_5h']:.0f}%)."
        else:
            rec_pool = "gemini"
            rec_id = active_id
            reason = "Todas as contas estão com janela 5h baixa; aguarde o próximo reset."
    else:
        # Default: gemini_first (Claude/GPT unlocked only as last resort when ALL accounts exhausted Gemini)
        if usable_gemini:
            rec_pool = "gemini"
            rec_id = max(usable_gemini, key=lambda aid: _score_candidate(gemini_snaps[aid]))
            rec_snap = gemini_snaps[rec_id]
            act_snap = gemini_snaps.get(active_id, {})
            if rec_id != active_id:
                if rec_snap["hours_to_reset"] is not None and rec_snap["hours_to_reset"] <= 3.0:
                    reason = (
                        f"Troque para {label_by_id[rec_id]} (Gemini {rec_snap['rem_5h']:.0f}%, reset em "
                        f"{rec_snap['hours_to_reset']:.1f}h) para aproveitar a janela antes do reset "
                        f"(atual {label_by_id.get(active_id, active_id)}: {act_snap.get('rem_5h', 0):.0f}%)."
                    )
                else:
                    reason = (
                        f"Troque para {label_by_id[rec_id]} (Gemini {rec_snap['rem_5h']:.0f}% restante vs "
                        f"{act_snap.get('rem_5h', 0):.0f}% na conta atual)."
                    )
            else:
                reason = f"Mantenha {label_by_id[rec_id]} (Gemini {rec_snap['rem_5h']:.0f}% restante)."
        else:
            usable_claude = [aid for aid, s in claude_snaps.items() if s["usable"]]
            if usable_claude:
                rec_pool = "claude_gpt"
                rec_id = max(usable_claude, key=lambda aid: _score_candidate(claude_snaps[aid]))
                reason = (
                    f"Fallback de último recurso: Gemini esgotado em todas as contas; "
                    f"use Claude/GPT em {label_by_id[rec_id]} ({claude_snaps[rec_id]['rem_5h']:.0f}% restante)."
                )
            else:
                rec_pool = "gemini"
                rec_id = active_id
                reason = "Gemini e Claude/GPT esgotados em todas as contas; aguarde o próximo reset 5h."

    # Decide if we should notify the user to switch
    act_gem = gemini_snaps.get(active_id, {})
    should_notify = False
    switch_at_iso: str | None = None
    if rec_id != active_id:
        if not act_gem.get("usable", True) or (rec_pool == "gemini" and gemini_snaps[rec_id]["hours_to_reset"] is not None):
            should_notify = True
            switch_at_iso = _fmt_iso(now_dt)
    elif all_gemini_exhausted and rec_pool == "claude_gpt":
        should_notify = True
        switch_at_iso = _fmt_iso(now_dt)

    # Build simple staggered timeline blocks over horizon_hours
    timeline_blocks: list[dict[str, Any]] = []
    cursor = now_dt
    end_dt = now_dt + timedelta(hours=max(1, int(horizon_hours)))
    ordered_ids = sorted(
        [str(a["id"]) for a in accts],
        key=lambda aid: _score_candidate(gemini_snaps[aid] if rec_pool == "gemini" else claude_snaps[aid]),
        reverse=True,
    )
    block_hours = max(2.0, horizon_hours / max(1, len(ordered_ids)))
    for aid in ordered_ids:
        if cursor >= end_dt:
            break
        snap = gemini_snaps[aid] if rec_pool == "gemini" else claude_snaps[aid]
        dur_h = min(block_hours, (end_dt - cursor).total_seconds() / 3600.0)
        if snap["hours_to_reset"] is not None and 0.25 <= snap["hours_to_reset"] < dur_h:
            dur_h = float(snap["hours_to_reset"])
        blk_end = min(end_dt, cursor + timedelta(hours=dur_h))
        timeline_blocks.append(
            {
                "account_id": aid,
                "account_label": label_by_id.get(aid, aid),
                "pool": rec_pool,
                "start_iso": _fmt_iso(cursor),
                "end_iso": _fmt_iso(blk_end),
                "rem_5h_pct": snap["rem_5h"],
                "rem_weekly_pct": snap["rem_weekly"],
                "reset_5h_iso": snap["reset_5h_iso"],
            }
        )
        cursor = blk_end

    return {
        "active_account_id": active_id,
        "recommended_account_id": rec_id,
        "recommended_account_label": label_by_id.get(rec_id, rec_id),
        "recommended_pool": rec_pool,
        "should_notify_switch": should_notify,
        "switch_at_iso": switch_at_iso,
        "switch_reason": reason,
        "timeline_blocks": timeline_blocks,
        "all_gemini_exhausted": all_gemini_exhausted,
    }


def split_batch_into_blocks(
    batch_sim: dict[str, Any],
    schedule: dict[str, Any] | None = None,
    settings_cfg: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Group batch items into clean-chat blocks (<= 140k ctx, homogeneous tier, handoff prompt)."""
    items = batch_sim.get("items") if isinstance(batch_sim, dict) else None
    if not isinstance(items, list) or not items:
        return []

    sch = schedule or {}
    default_acc = str(sch.get("recommended_account_id") or (settings_cfg or {}).get("activeAccountId") or "acc-1")
    default_label = str(sch.get("recommended_account_label") or default_acc)
    default_pool = str(sch.get("recommended_pool") or "gemini")

    def _infer_tier(item: dict[str, Any]) -> str:
        t = str(item.get("tier") or "").strip().upper()
        if t in ("T1", "T2", "T3", "T4"):
            return t
        mid = str(item.get("recommended_model_id") or "").lower()
        if "argon" in mid or "opus" in mid:
            return "T1"
        if "hydrogen" in mid or "haiku" in mid or "flash-lite" in mid:
            return "T3"
        return "T2"

    def _est_ctx(item: dict[str, Any]) -> int:
        raw = item.get("est_context_tokens")
        if raw is not None:
            return max(5_000, int(raw))
        scale = str(item.get("complexity_scale") or "M").upper()
        return {"S": 25_000, "M": 45_000, "L": 65_000, "XL": 85_000}.get(scale, 45_000)

    blocks: list[dict[str, Any]] = []
    cur_tier: str | None = None
    cur_items: list[dict[str, Any]] = []
    cur_ctx = 0

    def _flush() -> None:
        nonlocal cur_tier, cur_items, cur_ctx
        if not cur_items:
            return
        blk_idx = len(blocks) + 1
        idxs = [int(it.get("index") or i + 1) for i, it in enumerate(cur_items)]
        usd = round(sum(_safe_float(it.get("usd_p50")) for it in cur_items), 4)
        q5 = round(sum(_safe_float(it.get("quota_5h_p50")) for it in cur_items), 2)
        model_id = str(cur_items[0].get("recommended_model_id") or "")
        pool = str(cur_items[0].get("pool") or default_pool)
        handoff = (
            f"Bloco {blk_idx} ({cur_tier} · {model_id} · conta {default_label}/{pool}): "
            f"execute itens {idxs} em chat limpo (~{round(cur_ctx / 1000)}k ctx est., ~{q5:.1f}% cota 5h)."
        )
        blocks.append(
            {
                "block_index": blk_idx,
                "tier": cur_tier,
                "recommended_model_id": model_id,
                "account_id": default_acc,
                "account_label": default_label,
                "pool": pool,
                "item_indices": idxs,
                "item_count": len(cur_items),
                "est_context_tokens": cur_ctx,
                "est_usd_p50": usd,
                "est_quota_5h_p50": q5,
                "handoff_text": handoff,
            }
        )
        cur_tier = None
        cur_items = []
        cur_ctx = 0

    for item in items:
        if not isinstance(item, dict):
            continue
        tier = _infer_tier(item)
        ctx = _est_ctx(item)
        if cur_items and (tier != cur_tier or cur_ctx + ctx > _CLEAN_CONTEXT_CEILING):
            _flush()
        cur_tier = tier
        cur_items.append(item)
        cur_ctx += ctx
    _flush()

    return blocks
