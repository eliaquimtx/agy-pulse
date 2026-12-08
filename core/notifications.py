from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from core.os_notify import dispatch_new_os_notifications
from core.paths import get_notification_state_path
from core.settings import DEFAULT_NOTIFICATION_SETTINGS, load_settings

_SP_TZ = timezone(timedelta(hours=-3))
_SEVERITY_ORDER = {"critical": 0, "warning": 1, "info": 2, "success": 3}


def _now_utc_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_hhmm(value: str, fallback: tuple[int, int]) -> int:
    try:
        h_str, m_str = str(value).strip().split(":")
        h, m = int(h_str), int(m_str)
        if 0 <= h <= 23 and 0 <= m <= 59:
            return h * 60 + m
    except (ValueError, AttributeError):
        pass
    return fallback[0] * 60 + fallback[1]


def is_quiet_hours_active(cfg: dict[str, Any], now: datetime | None = None) -> bool:
    if not bool(cfg.get("quietHoursEnabled", False)):
        return False
    ref = (now or datetime.now(timezone.utc)).astimezone(_SP_TZ)
    cur_min = ref.hour * 60 + ref.minute
    start_min = _parse_hhmm(str(cfg.get("quietHoursStart") or "22:00"), (22, 0))
    end_min = _parse_hhmm(str(cfg.get("quietHoursEnd") or "08:00"), (8, 0))
    if start_min == end_min:
        return False
    if start_min < end_min:
        return start_min <= cur_min < end_min
    return cur_min >= start_min or cur_min < end_min


def load_notification_state(settings_path: Path | None = None) -> dict[str, Any]:
    path = get_notification_state_path(settings_path)
    default_state: dict[str, Any] = {
        "dismissed": [],
        "read": [],
        "custom": [],
        "history": [],
        "os_notified_ids": [],
    }
    if not path.exists():
        return default_state
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return default_state
        return {
            "dismissed": [str(x) for x in raw.get("dismissed", []) if x][-200:],
            "read": [str(x) for x in raw.get("read", []) if x][-200:],
            "custom": [x for x in raw.get("custom", []) if isinstance(x, dict)][-20:],
            "history": [x for x in raw.get("history", []) if isinstance(x, dict)][-150:],
            "os_notified_ids": [str(x) for x in raw.get("os_notified_ids", []) if x][-200:],
        }
    except (OSError, json.JSONDecodeError):
        return default_state


def save_notification_state(
    state: dict[str, Any],
    settings_path: Path | None = None,
) -> dict[str, Any]:
    path = get_notification_state_path(settings_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "dismissed": [str(x) for x in state.get("dismissed", []) if x][-200:],
        "read": [str(x) for x in state.get("read", []) if x][-200:],
        "custom": [x for x in state.get("custom", []) if isinstance(x, dict)][-20:],
        "history": [x for x in state.get("history", []) if isinstance(x, dict)][-150:],
        "os_notified_ids": [str(x) for x in state.get("os_notified_ids", []) if x][-200:],
        "updatedAt": _now_utc_iso(),
    }
    fd, tmp_name = tempfile.mkstemp(prefix=".notif-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return payload


def _extract_notif_config(settings: dict[str, Any]) -> dict[str, Any]:
    raw = settings.get("notifications")
    base = json.loads(json.dumps(DEFAULT_NOTIFICATION_SETTINGS))
    if isinstance(raw, dict):
        for k, v in raw.items():
            if isinstance(v, dict) and isinstance(base.get(k), dict):
                base[k].update(v)
            else:
                base[k] = v
    return base


def _human_model(model_id: str) -> str:
    raw = str(model_id or "").strip()
    if not raw:
        return ""
    parts = [p for p in raw.replace("_", "-").split("-") if p]
    effort_tokens = {"low", "medium", "high", "xhigh"}
    if len(parts) >= 2 and parts[-1].lower() in effort_tokens:
        effort = parts[-1].capitalize()
        base = " ".join(p.capitalize() if p.isalpha() else p for p in parts[:-1])
        return f"{base} ({effort})"
    return " ".join(p.capitalize() if p.isalpha() else p for p in parts)


def _resolve_account_info(account_id: str | None, global_state: dict[str, Any]) -> dict[str, str] | None:
    aid = str(account_id or "").strip()
    if not aid:
        return None
    accounts_list = global_state.get("accounts")
    if isinstance(accounts_list, list):
        for a in accounts_list:
            if isinstance(a, dict) and str(a.get("id") or "") == aid:
                lbl = str(a.get("label") or a.get("name") or aid).strip()
                return {"id": aid, "label": lbl}
    return {"id": aid, "label": aid}


def _resolve_chat_info(
    conv_id: str | None,
    global_state: dict[str, Any],
) -> dict[str, Any] | None:
    cid = str(conv_id or "").strip()
    if not cid:
        return None
    short_id = cid[:8]
    meta: dict[str, Any] = {}
    meta_map = global_state.get("chat_meta_by_id")
    if isinstance(meta_map, dict) and isinstance(meta_map.get(cid), dict):
        meta = meta_map[cid]
    else:
        latest_chat = global_state.get("latest_chat")
        if (
            isinstance(latest_chat, dict)
            and str(latest_chat.get("conversation_id") or "").strip() == cid
            and isinstance(latest_chat.get("chat_meta"), dict)
        ):
            meta = latest_chat["chat_meta"]
        else:
            recent = global_state.get("recent_sessions")
            if isinstance(recent, list):
                for s in recent:
                    if isinstance(s, dict) and str(s.get("conversation_id") or "").strip() == cid:
                        meta = s
                        break
    title = str(meta.get("chat_title") or "").strip()
    project = str(meta.get("project_name") or "").strip()
    repo = str(meta.get("repo_name") or "").strip()
    label = str(meta.get("chat_label") or "").strip() or title or project or repo or f"Chat {short_id}"
    return {
        "conversation_id": cid,
        "short_id": short_id,
        "label": label,
        "chat_title": title,
        "project_name": project,
        "repo_name": repo,
    }


_NEVER_THROTTLE_CATEGORIES = frozenset({"quotaAnomaly", "quotaLow", "reworkLoopRisk"})


def compute_dismissal_throttles(
    history: list[dict[str, Any]],
    dismissed: set[str],
) -> set[str]:
    """Return non-critical categories dismissed > 75% over their last 10 history events."""
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for h in history:
        if not isinstance(h, dict):
            continue
        cat = str(h.get("category") or "").strip()
        if not cat or cat in _NEVER_THROTTLE_CATEGORIES:
            continue
        if str(h.get("severity") or "").lower() == "critical":
            continue
        by_cat.setdefault(cat, []).append(h)

    throttled: set[str] = set()
    for cat, events in by_cat.items():
        recent = events[-10:]
        if len(recent) < 10:
            continue
        dism_cnt = sum(
            1
            for e in recent
            if str(e.get("id") or "") in dismissed or str(e.get("status") or "") == "dismissed"
        )
        if (dism_cnt / len(recent)) > 0.75:
            throttled.add(cat)
    return throttled


def _collect_active_advisories(
    global_state: dict[str, Any],
    now_dt: datetime,
) -> list[dict[str, Any]]:
    by_chat = global_state.get("live_advisories_by_chat")
    candidates: list[dict[str, Any]] = []
    seen_cids: set[str] = set()
    if isinstance(by_chat, dict) and by_chat:
        for cid_key, adv in by_chat.items():
            if not isinstance(adv, dict) or not adv.get("should_notify"):
                continue
            cid = str(adv.get("conversation_id") or cid_key or "").strip()
            updated_raw = str(adv.get("ts") or adv.get("updated_at") or "").strip()
            if updated_raw:
                try:
                    upd_dt = datetime.fromisoformat(updated_raw.replace("Z", "+00:00"))
                    if (now_dt - upd_dt).total_seconds() > 6 * 3600:
                        continue
                except ValueError:
                    pass
            if cid and cid in seen_cids:
                continue
            if cid:
                seen_cids.add(cid)
            entry = dict(adv)
            if cid and not entry.get("conversation_id"):
                entry["conversation_id"] = cid
            candidates.append(entry)
    single = global_state.get("live_advisory")
    if isinstance(single, dict) and single.get("should_notify"):
        cid = str(single.get("conversation_id") or "").strip()
        if not cid or cid not in seen_cids:
            candidates.append(dict(single))
    return candidates


def build_notifications(
    global_state: dict[str, Any],
    settings: dict[str, Any] | None = None,
    settings_path: Path | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Generate structured app-grade notification cards from current telemetry state."""
    cfg_all = settings if settings is not None else load_settings(settings_path)
    notif_cfg = _extract_notif_config(cfg_all)
    enabled = bool(notif_cfg.get("enabled", True))
    cats = notif_cfg.get("categories") or {}
    thr = notif_cfg.get("thresholds") or {}
    quiet_active = is_quiet_hours_active(notif_cfg, now=now)

    persisted = load_notification_state(settings_path)
    dismissed = set(persisted.get("dismissed", []))
    read_ids = set(persisted.get("read", []))

    now_dt = now or datetime.now(timezone.utc)
    now_iso = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    items: list[dict[str, Any]] = []
    reactive_context_cids: set[str] = set()

    if enabled:
        # 1. Custom / test notifications
        for custom in persisted.get("custom", []):
            cid = str(custom.get("id") or "")
            if not cid or cid in dismissed:
                continue
            items.append(
                {
                    "id": cid,
                    "kind": str(custom.get("kind") or "reactive"),
                    "category": str(custom.get("category") or "info"),
                    "severity": str(custom.get("severity") or "info"),
                    "title": str(custom.get("title") or "Notificação Agy Pulse"),
                    "body": str(custom.get("body") or ""),
                    "timestamp": str(custom.get("timestamp") or now_iso),
                    "read": cid in read_ids,
                    "action": custom.get("action"),
                }
            )

        # 2. Quota post-exhaustion anomaly
        anomaly = global_state.get("pending_quota_anomaly") or global_state.get("quota_anomaly")
        if cats.get("quotaAnomaly", True) and isinstance(anomaly, dict):
            acc_id = str(anomaly.get("account_id") or global_state.get("active_account_id") or "acc-1")
            pool = str(anomaly.get("pool") or "gemini")
            win = str(anomaly.get("window_type") or "5h")
            ts_key = str(anomaly.get("exhausted_ts") or anomaly.get("detected_at") or "")[:19]
            aid = f"anomaly:{acc_id}:{pool}:{win}:{ts_key}" if ts_key else f"anomaly:{acc_id}:{pool}:{win}"
            if aid not in dismissed:
                items.append(
                    {
                        "id": aid,
                        "kind": "reactive",
                        "category": "quotaAnomaly",
                        "severity": "critical",
                        "title": f"Anomalia pós-esgotamento ({pool.upper()} {win})",
                        "body": str(anomaly.get("message") or "Nova tarefa executada após cota zerada. Confirme se houve troca de conta ou reset antecipado."),
                        "timestamp": str(anomaly.get("detected_at") or now_iso),
                        "read": aid in read_ids,
                        "action": {
                            "type": "resolve_anomaly",
                            "label": "Resolver Anomalia",
                            "payload": {"account_id": acc_id, "pool": pool, "window_type": win},
                        },
                    }
                )

        # 3. Quota low / critical (5h & weekly) + stale calibration
        quota_5h_warn = float(thr.get("quota5hWarnPct", 25))
        quota_5h_crit = float(thr.get("quota5hCriticalPct", 10))
        quota_wk_warn = float(thr.get("quotaWeeklyWarnPct", 20))
        stale_hours = float(thr.get("calibrationStaleHours", 12))

        active_acc = str(global_state.get("active_account_id") or "acc-1")
        live_quota = global_state.get("live_quota")

        # Normalize live_quota (list of account dicts with `windows`, or legacy pool dict)
        pool_entries: list[tuple[str, dict[str, Any]]] = []
        if isinstance(live_quota, list):
            acc_obj = next(
                (a for a in live_quota if isinstance(a, dict) and str(a.get("account_id")) == active_acc),
                live_quota[0] if live_quota and isinstance(live_quota[0], dict) else None,
            )
            if isinstance(acc_obj, dict):
                by_pool: dict[str, dict[str, Any]] = {}
                for w in acc_obj.get("windows") or []:
                    if not isinstance(w, dict) or not w.get("calibrated"):
                        continue
                    pk = str(w.get("pool") or "gemini")
                    entry = by_pool.setdefault(pk, {})
                    if w.get("window_type") == "5h":
                        entry["estimated_remaining_5h_pct"] = w.get("estimated_remaining_pct", w.get("snapshot_pct"))
                        entry["last_calibrated_at"] = w.get("snapshot_ts")
                    elif w.get("window_type") == "weekly":
                        entry["estimated_remaining_weekly_pct"] = w.get("estimated_remaining_pct", w.get("snapshot_pct"))
                        entry.setdefault("last_calibrated_at", w.get("snapshot_ts"))
                pool_entries = list(by_pool.items())
        elif isinstance(live_quota, dict):
            pool_entries = [(k, v) for k, v in live_quota.items() if isinstance(v, dict)]

        if pool_entries:
            for pool_key, q in pool_entries:
                pool_label = "Gemini" if pool_key == "gemini" else "Claude/GPT"
                rem_5h = q.get("estimated_remaining_5h_pct")
                rem_wk = q.get("estimated_remaining_weekly_pct")
                if cats.get("quotaLow", True) and rem_5h is not None:
                    rem_val = float(rem_5h)
                    if rem_val <= quota_5h_crit:
                        nid = f"quota-5h-crit:{active_acc}:{pool_key}:{int(rem_val // 2)}"
                        if nid not in dismissed:
                            items.append(
                                {
                                    "id": nid,
                                    "kind": "reactive",
                                    "category": "quotaLow",
                                    "severity": "critical",
                                    "title": f"Cota 5h crítica: {pool_label} em {rem_val:.0f}%",
                                    "body": f"Pool {pool_label} atingiu nível crítico (≤ {quota_5h_crit:.0f}%). Considere reduzir para T2/T3 ou trocar de conta.",
                                    "timestamp": str(q.get("last_calibrated_at") or now_iso),
                                    "read": nid in read_ids,
                                    "action": {
                                        "type": "calibrate",
                                        "label": "Calibrar Cota",
                                        "payload": {"pool": pool_key, "window_type": "5h"},
                                    },
                                }
                            )
                    elif rem_val <= quota_5h_warn:
                        nid = f"quota-5h-warn:{active_acc}:{pool_key}:{int(rem_val // 5)}"
                        if nid not in dismissed:
                            items.append(
                                {
                                    "id": nid,
                                    "kind": "reactive",
                                    "category": "quotaLow",
                                    "severity": "warning",
                                    "title": f"Cota 5h baixa: {pool_label} em {rem_val:.0f}%",
                                    "body": f"Pool {pool_label} abaixo de {quota_5h_warn:.0f}%. Priorize modelos mais econômicos ou alterne de conta.",
                                    "account": _resolve_account_info(active_acc, global_state),
                                    "timestamp": str(q.get("last_calibrated_at") or now_iso),
                                    "read": nid in read_ids,
                                    "action": {
                                        "type": "switch_tab",
                                        "label": "Ver Recomendações",
                                        "payload": {"tab": "rec"},
                                    },
                                }
                            )
                if cats.get("quotaLow", True) and rem_wk is not None:
                    wk_val = float(rem_wk)
                    if wk_val <= quota_wk_warn:
                        nid = f"quota-wk-warn:{active_acc}:{pool_key}:{int(wk_val // 5)}"
                        if nid not in dismissed:
                            items.append(
                                {
                                    "id": nid,
                                    "kind": "reactive",
                                    "category": "quotaLow",
                                    "severity": "warning",
                                    "title": f"Cota semanal baixa: {pool_label} em {wk_val:.0f}%",
                                    "body": f"Restante semanal estimado do pool {pool_label} abaixo de {quota_wk_warn:.0f}%.",
                                    "account": _resolve_account_info(active_acc, global_state),
                                    "timestamp": str(q.get("last_calibrated_at") or now_iso),
                                    "read": nid in read_ids,
                                    "action": {
                                        "type": "calibrate",
                                        "label": "Calibrar Semanal",
                                        "payload": {"pool": pool_key, "window_type": "weekly"},
                                    },
                                }
                            )

                # Calibration staleness check: prefer Page-Hinkley drift trigger, gentle 72h fallback if spend > $2.00
                drift_summary = global_state.get("drift_summary") if isinstance(global_state.get("drift_summary"), dict) else None
                if cats.get("calibrationStale", True):
                    if isinstance(drift_summary, dict):
                        q_drifts = [
                            d for d in (drift_summary.get("quota_drifts") or [])
                            if isinstance(d, dict) and str(d.get("pool") or "") == pool_key
                        ]
                        if q_drifts:
                            qd = q_drifts[0]
                            nid = f"cal-drift:{active_acc}:{pool_key}:{qd.get('window_type', '5h')}"
                            if nid not in dismissed:
                                items.append(
                                    {
                                        "id": nid,
                                        "kind": "reactive",
                                        "category": "calibrationStale",
                                        "severity": "warning",
                                        "title": f"Desvio de calibração em {pool_label}",
                                        "body": str(drift_summary.get("calibration_reason") or f"Erro sistemático detectado em {pool_label}; recalibre agora."),
                                        "timestamp": now_iso,
                                        "read": nid in read_ids,
                                        "action": {
                                            "type": "calibrate",
                                            "label": "Calibrar Agora",
                                            "payload": {"pool": pool_key, "window_type": str(qd.get("window_type") or "5h")},
                                        },
                                    }
                                )
                        else:
                            last_cal = q.get("last_calibrated_at")
                            spend_since = float(q.get("usd_since_snapshot") or 0.0)
                            if last_cal and spend_since > 2.0:
                                try:
                                    cal_dt = datetime.fromisoformat(str(last_cal).replace("Z", "+00:00"))
                                    age_h = (now_dt - cal_dt).total_seconds() / 3600.0
                                    if age_h >= 72.0:
                                        nid = f"cal-stale:{active_acc}:{pool_key}:{str(last_cal)[:10]}"
                                        if nid not in dismissed:
                                            items.append(
                                                {
                                                    "id": nid,
                                                    "kind": "reactive",
                                                    "category": "calibrationStale",
                                                    "severity": "info",
                                                    "title": f"Calibração de {pool_label} há {age_h:.0f}h",
                                                    "body": f"Mais de 72h e ${spend_since:.2f} gastos desde a última calibração de {pool_label}.",
                                                    "timestamp": str(last_cal),
                                                    "read": nid in read_ids,
                                                    "action": {
                                                        "type": "calibrate",
                                                        "label": "Calibrar Agora",
                                                        "payload": {"pool": pool_key, "window_type": "5h"},
                                                    },
                                                }
                                            )
                                except ValueError:
                                    pass
                    elif stale_hours > 0:
                        last_cal = q.get("last_calibrated_at")
                        if last_cal:
                            try:
                                cal_dt = datetime.fromisoformat(str(last_cal).replace("Z", "+00:00"))
                                age_h = (now_dt - cal_dt).total_seconds() / 3600.0
                                if age_h >= stale_hours:
                                    nid = f"cal-stale:{active_acc}:{pool_key}:{str(last_cal)[:10]}"
                                    if nid not in dismissed:
                                        items.append(
                                            {
                                                "id": nid,
                                                "kind": "reactive",
                                                "category": "calibrationStale",
                                                "severity": "info",
                                                "title": f"Calibração de {pool_label} há {age_h:.0f}h",
                                                "body": f"Registre a % restante atual de {pool_label} para manter o modelo de queima Ridge preciso.",
                                                "timestamp": str(last_cal),
                                                "read": nid in read_ids,
                                                "action": {
                                                    "type": "calibrate",
                                                    "label": "Calibrar Agora",
                                                    "payload": {"pool": pool_key, "window_type": "5h"},
                                                },
                                            }
                                        )
                            except ValueError:
                                pass

        # 4. Live advisory (model mismatch / overkill / underpowered) across active chats
        snoozed_chats = cfg_all.get("snoozedConversations")
        snoozed_set = set(snoozed_chats.keys()) if isinstance(snoozed_chats, dict) else set()
        if cats.get("modelMismatch", True):
            for advisory in _collect_active_advisories(global_state, now_dt):
                sev_raw = str(advisory.get("severity") or "info")
                sev = "warning" if sev_raw in ("overkill", "underpowered", "warning") else "info"
                full_cid = str(advisory.get("conversation_id") or "").strip()
                if full_cid and full_cid in snoozed_set:
                    continue
                conv = (full_cid or "live")[:12]
                rec_m = str(advisory.get("recommended_model_id") or "")
                rec_m_human = _human_model(rec_m)
                nid = f"advisory:{conv}:{sev_raw}:{rec_m}"
                if nid not in dismissed:
                    title = (
                        f"Sugestão de modelo: {rec_m_human}"
                        if rec_m_human
                        else "Sugestão de modelo para este chat"
                    )
                    chat_info = _resolve_chat_info(full_cid, global_state)
                    item_dict: dict[str, Any] = {
                        "id": nid,
                        "kind": "reactive",
                        "category": "modelMismatch",
                        "severity": sev,
                        "title": title,
                        "body": str(advisory.get("message") or ""),
                        "timestamp": str(advisory.get("ts") or advisory.get("updated_at") or now_iso),
                        "read": nid in read_ids,
                        "action": {
                            "type": "switch_tab",
                            "label": "Abrir Recomendações",
                            "payload": {"tab": "rec"},
                        },
                    }
                    if chat_info is not None:
                        item_dict["chat"] = chat_info
                    items.append(item_dict)

        # 5. Context window /compact threshold (covers 150k+ blind spot & all active chats)
        if cats.get("contextCompact", True):
            budget = max(1, int(cfg_all.get("contextBudgetTokens") or 256_000))
            warn_pct = float(thr.get("contextWarnPct", 75))
            threshold_tokens = min(150_000, int(budget * warn_pct / 100.0))
            ctx_candidates: list[tuple[str, int, str]] = []
            seen_ctx_cids: set[str] = set()
            latest_chat = global_state.get("latest_chat")
            if isinstance(latest_chat, dict):
                last_task = latest_chat.get("last_task")
                if not isinstance(last_task, dict):
                    lt_tasks = latest_chat.get("tasks")
                    if isinstance(lt_tasks, list) and lt_tasks and isinstance(lt_tasks[-1], dict):
                        last_task = lt_tasks[-1]
                lt_ctx = int((last_task or {}).get("context_after_tokens") or 0) if isinstance(last_task, dict) else 0
                lt_cid = str(latest_chat.get("conversation_id") or "").strip()
                lt_ts = str((last_task or {}).get("ended_at") or now_iso)
                if lt_ctx > 0:
                    ctx_candidates.append((lt_cid, lt_ctx, lt_ts))
                    if lt_cid:
                        seen_ctx_cids.add(lt_cid)
            preds_obj = global_state.get("predictions")
            if isinstance(preds_obj, dict):
                for beh in preds_obj.get("active_chats_behavior") or []:
                    if not isinstance(beh, dict):
                        continue
                    bcid = str(beh.get("conversation_id") or "").strip()
                    if bcid and bcid in seen_ctx_cids:
                        continue
                    bctx = int(beh.get("current_context_tokens") or 0)
                    if bctx > 0:
                        ctx_candidates.append((bcid, bctx, now_iso))
                        if bcid:
                            seen_ctx_cids.add(bcid)
            for full_cid, ctx_tokens, ctx_ts in ctx_candidates:
                ctx_pct = (ctx_tokens / budget) * 100.0
                if ctx_tokens >= threshold_tokens or ctx_pct >= warn_pct:
                    conv_id = (full_cid or "chat")[:12]
                    bucket = int(ctx_pct // 10) * 10
                    nid = f"context-compact:{conv_id}:{bucket}"
                    if nid not in dismissed:
                        chat_info = _resolve_chat_info(full_cid, global_state)
                        ctx_item: dict[str, Any] = {
                            "id": nid,
                            "kind": "reactive",
                            "category": "contextCompact",
                            "severity": "warning" if ctx_pct < 95 else "critical",
                            "title": f"Contexto em {round(ctx_tokens / 1000)}k ({ctx_pct:.0f}% do teto)",
                            "body": "Janela próxima do teto operacional. Use /compact ou abra um Novo Chat para evitar queima extra de cota.",
                            "timestamp": ctx_ts,
                            "read": nid in read_ids,
                            "action": {
                                "type": "switch_tab",
                                "label": "Ver Janela",
                                "payload": {"tab": "now"},
                            },
                        }
                        if chat_info is not None:
                            ctx_item["chat"] = chat_info
                        if full_cid:
                            reactive_context_cids.add(full_cid)
                        items.append(ctx_item)

        # 6. Model matrix TTL expired
        mmh = global_state.get("model_matrix_health")
        if cats.get("matrixExpired", False) and isinstance(mmh, dict) and mmh.get("ttl_expired"):
            nid = f"matrix-ttl:{mmh.get('days_old', 0)}"
            if nid not in dismissed:
                items.append(
                    {
                        "id": nid,
                        "kind": "reactive",
                        "category": "matrixExpired",
                        "severity": "info",
                        "title": f"Matriz de modelos com {mmh.get('days_old', '?')} dias",
                        "body": "A matriz local de preços/tiers passou do TTL. Você pode atualizar manualmente quando desejar.",
                        "timestamp": now_iso,
                        "read": nid in read_ids,
                        "action": {
                            "type": "switch_tab",
                            "label": "Configurações",
                            "payload": {"tab": "settings"},
                        },
                    }
                )

        # 6b. Model health drift (CUSUM quality or P90 latency drift)
        drift_summary_top = global_state.get("drift_summary")
        if cats.get("modelHealthDrift", True) and isinstance(drift_summary_top, dict):
            for qd in drift_summary_top.get("quality_drifts") or []:
                if not isinstance(qd, dict) or qd.get("status") != "drift_detected":
                    continue
                mid = str(qd.get("model_id") or "")
                nid = f"drift-quality:{mid}"
                if nid not in dismissed:
                    items.append(
                        {
                            "id": nid,
                            "kind": "reactive",
                            "category": "modelHealthDrift",
                            "severity": "warning",
                            "title": f"Queda de qualidade em {_human_model(mid) or mid}",
                            "body": f"Acerto recente caiu de {float(qd.get('baseline_quality') or 0) * 100:.0f}% para {float(qd.get('recent_quality') or 0) * 100:.0f}%.",
                            "timestamp": now_iso,
                            "read": nid in read_ids,
                            "action": {
                                "type": "switch_tab",
                                "label": "Ver Saúde",
                                "payload": {"tab": "diagnostics"},
                            },
                        }
                    )
            for ld in drift_summary_top.get("latency_drifts") or []:
                if not isinstance(ld, dict) or ld.get("status") != "drift_detected":
                    continue
                mid = str(ld.get("model_id") or "")
                nid = f"drift-latency:{mid}"
                if nid not in dismissed:
                    items.append(
                        {
                            "id": nid,
                            "kind": "reactive",
                            "category": "modelHealthDrift",
                            "severity": "warning",
                            "title": f"Lentidão em {_human_model(mid) or mid} ({ld.get('ratio', '?')}x)",
                            "body": f"Tempo recente em {ld.get('p90_recent_ms', '?')}ms vs normal de {ld.get('p90_baseline_ms', '?')}ms.",
                            "timestamp": now_iso,
                            "read": nid in read_ids,
                            "action": {
                                "type": "switch_tab",
                                "label": "Ver Saúde",
                                "payload": {"tab": "diagnostics"},
                            },
                        }
                    )

        # 7. Predictive notifications (kind="predictive") from global_state["predictions"]
        preds = global_state.get("predictions")
        if isinstance(preds, dict):
            active_acc = str(global_state.get("active_account_id") or "acc-1")
            runway_warn_pct = float(thr.get("runwayBreachProbWarnPct", 65))
            surplus_min_pct = float(thr.get("surplusMinPct", 20))
            surplus_max_h = float(thr.get("surplusMaxHoursToReset", 2.0))
            ctx_forecast_turns = int(thr.get("contextForecastTurns", 3))
            rework_warn_score = float(thr.get("reworkRiskWarnScore", 70))

            # 7a. quotaRunwayRisk
            if cats.get("quotaRunwayRisk", True):
                runway_pools = preds.get("runway_by_pool")
                if not isinstance(runway_pools, dict):
                    runway_pools = (preds.get("forecast") or {}).get("pools") if isinstance(preds.get("forecast"), dict) else {}
                if isinstance(runway_pools, dict):
                    for pool_key, pdata in runway_pools.items():
                        if not isinstance(pdata, dict):
                            continue
                        breach_prob = float(pdata.get("breach_prob_pct") or 0.0)
                        if breach_prob >= runway_warn_pct:
                            pool_label = "Gemini" if pool_key == "gemini" else "Claude/GPT"
                            sev = "critical" if breach_prob >= 85.0 else "warning"
                            bucket = int(breach_prob // 10) * 10
                            nid = f"pred-runway:{active_acc}:{pool_key}:{bucket}"
                            if nid not in dismissed:
                                p50_m = pdata.get("exhaust_minutes_p50")
                                if p50_m is None:
                                    p50_m = pdata.get("runway_p50_min")
                                eta_str = f" (~{int(round(float(p50_m)))} min P50)" if p50_m is not None else ""
                                items.append(
                                    {
                                        "id": nid,
                                        "kind": "predictive",
                                        "category": "quotaRunwayRisk",
                                        "severity": sev,
                                        "title": f"Risco de esgotar {pool_label} antes do reset{eta_str}",
                                        "body": f"Probabilidade estimada de {breach_prob:.0f}% de zerar a janela 5h no ritmo atual.",
                                        "account": _resolve_account_info(active_acc, global_state),
                                        "confidence_label": f"{round(breach_prob)}% risco",
                                        "timestamp": now_iso,
                                        "read": nid in read_ids,
                                        "action": {
                                            "type": "switch_tab",
                                            "label": "Abrir Previsões",
                                            "payload": {"tab": "predict"},
                                        },
                                    }
                                )

            # 7b. quotaSurplus
            if cats.get("quotaSurplus", True):
                pacing_obj = preds.get("pacing")
                pacing_pools: dict[str, Any] = {}
                if isinstance(pacing_obj, dict):
                    if isinstance(pacing_obj.get("surplus_by_pool"), dict):
                        pacing_pools = pacing_obj["surplus_by_pool"]
                    elif isinstance(pacing_obj.get("pools"), dict):
                        pacing_pools = pacing_obj["pools"]
                    elif isinstance(pacing_obj.get("by_pool"), dict):
                        pacing_pools = pacing_obj["by_pool"]
                for pool_key, pdata in pacing_pools.items():
                    if not isinstance(pdata, dict):
                        continue
                    raw_surplus = pdata.get("projected_remaining_at_reset_p50")
                    if raw_surplus is None:
                        raw_surplus = pdata.get("projected_surplus_pct", pdata.get("surplus_pct"))
                    surplus_pct = float(raw_surplus or 0.0)
                    hours_left = pdata.get("hours_to_reset")
                    if hours_left is None:
                        continue
                    hours_val = float(hours_left)
                    if surplus_pct >= surplus_min_pct and 0.0 < hours_val <= surplus_max_h:
                        pool_label = "Gemini" if pool_key == "gemini" else "Claude/GPT"
                        nid = f"pred-surplus:{active_acc}:{pool_key}:{int(surplus_pct // 10)}"
                        if nid not in dismissed:
                            items.append(
                                {
                                    "id": nid,
                                    "kind": "predictive",
                                    "category": "quotaSurplus",
                                    "severity": "info",
                                    "title": f"Sobra de cota em {pool_label}: ~{surplus_pct:.0f}%",
                                    "body": f"Faltam {hours_val:.1f}h para o reset com folga. Bom momento para tarefas complexas ou revisões.",
                                    "account": _resolve_account_info(active_acc, global_state),
                                    "confidence_label": f"{round(surplus_pct)}% sobra",
                                    "timestamp": now_iso,
                                    "read": nid in read_ids,
                                    "action": {
                                        "type": "switch_tab",
                                        "label": "Abrir Previsões",
                                        "payload": {"tab": "predict"},
                                    },
                                }
                            )

            # 7c & 7d. contextForecast & reworkLoopRisk per active chat
            chat_behaviors: list[dict[str, Any]] = []
            raw_behaviors = preds.get("active_chats_behavior")
            if isinstance(raw_behaviors, list):
                chat_behaviors = [b for b in raw_behaviors if isinstance(b, dict)]
            elif isinstance(preds.get("latest_chat_behavior"), dict):
                chat_behaviors = [preds["latest_chat_behavior"]]

            for beh in chat_behaviors:
                full_cid = str(beh.get("conversation_id") or "").strip()
                conv_short = (full_cid or "chat")[:12]
                chat_info = _resolve_chat_info(full_cid, global_state) if full_cid else None

                # 7c. contextForecast (never duplicate reactive contextCompact, and only when < 150k)
                if cats.get("contextForecast", True):
                    curr_ctx = int(beh.get("current_context_tokens") or 0)
                    turns_to_150k = beh.get("turns_to_150k")
                    if (
                        full_cid not in reactive_context_cids
                        and curr_ctx < 150_000
                        and turns_to_150k is not None
                    ):
                        turns_val = int(turns_to_150k)
                        if 1 <= turns_val <= ctx_forecast_turns:
                            nid = f"pred-ctx-forecast:{conv_short}:{turns_val}"
                            if nid not in dismissed:
                                item_cf: dict[str, Any] = {
                                    "id": nid,
                                    "kind": "predictive",
                                    "category": "contextForecast",
                                    "severity": "warning" if turns_val <= 2 else "info",
                                    "title": f"Compactar chat em ~{turns_val} turno(s)",
                                    "body": f"Contexto em {round(curr_ctx / 1000)}k tokens. Use /compact antes de cruzar 150k para evitar custo extra.",
                                    "confidence_label": f"~{turns_val} turnos",
                                    "timestamp": now_iso,
                                    "read": nid in read_ids,
                                    "action": {
                                        "type": "switch_tab",
                                        "label": "Abrir Previsões",
                                        "payload": {"tab": "predict", "conversation_id": full_cid},
                                    },
                                }
                                if chat_info is not None:
                                    item_cf["chat"] = chat_info
                                items.append(item_cf)

                # 7d. reworkLoopRisk
                if cats.get("reworkLoopRisk", True):
                    rework = beh.get("rework_loop")
                    if isinstance(rework, dict):
                        risk_score = float(rework.get("risk_score") or 0.0)
                        if risk_score >= rework_warn_score:
                            bucket = int(risk_score // 10) * 10
                            nid = f"pred-rework:{conv_short}:{bucket}"
                            if nid not in dismissed:
                                reasons = rework.get("reasons") or []
                                single_reason = str(rework.get("reason") or "").strip()
                                if isinstance(reasons, list) and reasons:
                                    reason_txt = "; ".join(str(r) for r in reasons[:2])
                                elif single_reason:
                                    reason_txt = single_reason
                                else:
                                    reason_txt = "Sinais de retrabalho detectados nas últimas interações."
                                item_rw: dict[str, Any] = {
                                    "id": nid,
                                    "kind": "predictive",
                                    "category": "reworkLoopRisk",
                                    "severity": "critical" if risk_score >= 80.0 else "warning",
                                    "title": f"Risco de loop de retrabalho ({round(risk_score)}/100)",
                                    "body": reason_txt,
                                    "confidence_label": f"{round(risk_score)}/100 risco",
                                    "timestamp": now_iso,
                                    "read": nid in read_ids,
                                    "action": {
                                        "type": "switch_tab",
                                        "label": "Abrir Previsões",
                                        "payload": {"tab": "predict", "conversation_id": full_cid},
                                    },
                                }
                                if chat_info is not None:
                                    item_rw["chat"] = chat_info
                                items.append(item_rw)

        # 8. Multi-account rotation alert (discrete)
        acc_rot = global_state.get("account_rotation")
        if (
            cats.get("accountRotation", True)
            and isinstance(acc_rot, dict)
            and acc_rot.get("should_notify_switch")
        ):
            rec_id = str(acc_rot.get("recommended_account_id") or "")
            rec_label = str(acc_rot.get("recommended_account_label") or rec_id)
            rec_pool = str(acc_rot.get("recommended_pool") or "gemini")
            nid = f"account-rotation:{rec_id}:{rec_pool}"
            if nid not in dismissed:
                items.append(
                    {
                        "id": nid,
                        "kind": "predictive",
                        "category": "accountRotation",
                        "severity": "warning" if acc_rot.get("all_gemini_exhausted") else "info",
                        "title": f"Rotação sugerida: {rec_label} ({rec_pool})",
                        "body": str(acc_rot.get("switch_reason") or "Melhor janela de cota disponível."),
                        "timestamp": now_iso,
                        "read": nid in read_ids,
                        "action": {
                            "type": "switch_tab",
                            "label": "Ver Contas",
                            "payload": {"tab": "accounts", "account_id": rec_id},
                        },
                    }
                )

    items.sort(key=lambda x: (_SEVERITY_ORDER.get(str(x.get("severity")), 9), str(x.get("timestamp") or "")))
    unread_count = sum(1 for x in items if not x.get("read"))
    reactive_unread_count = sum(1 for x in items if not x.get("read") and x.get("kind") != "predictive")
    predictive_unread_count = sum(1 for x in items if not x.get("read") and x.get("kind") == "predictive")

    # Persist newly seen notifications into chronological history (without churn when unchanged)
    history: list[dict[str, Any]] = list(persisted.get("history", []))
    throttled_categories = compute_dismissal_throttles(history, dismissed)
    toast_cats_raw = notif_cfg.get("toastCategories")
    toast_cats = set(toast_cats_raw) if isinstance(toast_cats_raw, list) else None
    for it in items:
        cat = str(it.get("category") or "")
        if cat in throttled_categories:
            it["throttled"] = True
            it["suppress_toast"] = True
        elif toast_cats is not None and cat not in toast_cats:
            it["suppress_toast"] = True
    by_hist_id = {str(h.get("id")): h for h in history if isinstance(h, dict) and h.get("id")}
    history_changed = False
    for it in items:
        iid = str(it.get("id") or "")
        if not iid:
            continue
        if iid not in by_hist_id:
            rec = {
                "id": iid,
                "kind": str(it.get("kind") or "reactive"),
                "category": it.get("category", "info"),
                "severity": it.get("severity", "info"),
                "title": it.get("title", ""),
                "body": it.get("body", ""),
                "timestamp": it.get("timestamp", now_iso),
                "sent_at": now_iso,
                "status": "read" if it.get("read") else "active",
            }
            if isinstance(it.get("chat"), dict):
                rec["chat"] = it["chat"]
            history.append(rec)
            by_hist_id[iid] = rec
            history_changed = True
    os_dispatched: list[str] = []
    if (
        enabled
        and not os.environ.get("PYTEST_CURRENT_TEST")
        and os.environ.get("AGY_PULSE_DISABLE_OS_NOTIFY") != "1"
    ):
        os_dispatched = dispatch_new_os_notifications(
            items,
            {"notifications": notif_cfg},
            persisted,
            quiet_active=quiet_active,
        )
    if history_changed or os_dispatched:
        persisted["history"] = history[-150:]
        try:
            save_notification_state(persisted, settings_path=settings_path)
        except OSError:
            pass

    history_out = list(reversed(history[-150:]))
    for h in history_out:
        hid = str(h.get("id") or "")
        if "kind" not in h:
            h["kind"] = "reactive"
        if hid in dismissed:
            h["status"] = "dismissed"
        elif hid in read_ids:
            h["status"] = "read"

    return {
        "enabled": enabled,
        "quiet_active": quiet_active,
        "unread_count": unread_count,
        "reactive_unread_count": reactive_unread_count,
        "predictive_unread_count": predictive_unread_count,
        "predictive_toast_policy": str(notif_cfg.get("predictiveToastPolicy") or "high_only"),
        "predictive_sound_enabled": bool(notif_cfg.get("predictiveSoundEnabled", False)),
        "total_count": len(items),
        "dismissed_count": len(dismissed),
        "items": items,
        "history": history_out,
        "history_count": len(history_out),
        "config": notif_cfg,
    }


def handle_notification_action(
    payload: dict[str, Any],
    settings_path: Path | None = None,
) -> dict[str, Any]:
    action = str(payload.get("action") or "").strip().lower()
    notif_id = str(payload.get("id") or "").strip()
    state = load_notification_state(settings_path)
    now_iso = _now_utc_iso()

    if action == "dismiss" and notif_id:
        if notif_id not in state["dismissed"]:
            state["dismissed"].append(notif_id)
        if notif_id not in state["read"]:
            state["read"].append(notif_id)
        state["custom"] = [c for c in state["custom"] if str(c.get("id")) != notif_id]
        for h in state["history"]:
            if str(h.get("id")) == notif_id:
                h["status"] = "dismissed"
                h["dismissed_at"] = now_iso
    elif action == "restore" and notif_id:
        state["dismissed"] = [d for d in state["dismissed"] if str(d) != notif_id]
        for h in state["history"]:
            if str(h.get("id")) == notif_id:
                h["status"] = "active"
                h.pop("dismissed_at", None)
    elif action in ("mark_read", "read") and notif_id:
        if notif_id not in state["read"]:
            state["read"].append(notif_id)
        for h in state["history"]:
            if str(h.get("id")) == notif_id and h.get("status") != "dismissed":
                h["status"] = "read"
    elif action == "mark_all_read":
        ids = payload.get("ids") or []
        if not ids:
            ids = [
                str(h.get("id") or "").strip()
                for h in state.get("history", [])
                if isinstance(h, dict) and h.get("status") != "dismissed" and h.get("id")
            ]
        for i in ids:
            sid = str(i).strip()
            if sid and sid not in state["read"]:
                state["read"].append(sid)
        read_set = set(state["read"])
        for h in state["history"]:
            if str(h.get("id")) in read_set and h.get("status") != "dismissed":
                h["status"] = "read"
    elif action in ("dismiss_all", "clear_all"):
        ids = payload.get("ids") or []
        if not ids:
            ids = [
                str(h.get("id") or "").strip()
                for h in state.get("history", [])
                if isinstance(h, dict) and h.get("status") != "dismissed" and h.get("id")
            ]
        custom_ids = [str(c.get("id") or "").strip() for c in state.get("custom", []) if isinstance(c, dict)]
        all_ids = {str(i).strip() for i in list(ids) + custom_ids if str(i).strip()}
        for sid in all_ids:
            if sid not in state["dismissed"]:
                state["dismissed"].append(sid)
            if sid not in state["read"]:
                state["read"].append(sid)
        state["custom"] = []
        for h in state["history"]:
            if str(h.get("id")) in all_ids:
                h["status"] = "dismissed"
                h["dismissed_at"] = now_iso
    elif action == "snooze_chat":
        conv_id = str(payload.get("conversation_id") or payload.get("id") or "").strip()
        if not conv_id:
            return {"ok": False, "error": "missing_conversation_id"}
        from core.settings import save_settings

        cfg_cur = load_settings(settings_path)
        snoozed = cfg_cur.get("snoozedConversations")
        if not isinstance(snoozed, dict):
            snoozed = {}
        snoozed[conv_id] = now_iso
        cfg_cur["snoozedConversations"] = snoozed
        save_settings(cfg_cur, settings_path)
        return {"ok": True, "action": action, "conversation_id": conv_id, "snoozedConversations": snoozed}
    elif action == "unsnooze_chat":
        conv_id = str(payload.get("conversation_id") or payload.get("id") or "").strip()
        if not conv_id:
            return {"ok": False, "error": "missing_conversation_id"}
        from core.paths import get_settings_path

        cfg_cur = load_settings(settings_path)
        snoozed = cfg_cur.get("snoozedConversations")
        if isinstance(snoozed, dict) and conv_id in snoozed:
            snoozed.pop(conv_id, None)
            cfg_cur["snoozedConversations"] = snoozed
            target = settings_path if settings_path is not None else get_settings_path()
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(cfg_cur, indent=2, ensure_ascii=False), encoding="utf-8")
        return {"ok": True, "action": action, "conversation_id": conv_id}
    elif action == "clear_dismissed":
        state["dismissed"] = []
    elif action == "clear_history":
        state["history"] = []
    elif action == "test":
        ts = now_iso
        tid = f"test:{int(datetime.now(timezone.utc).timestamp() * 1000)}"
        item = {
            "id": tid,
            "category": "info",
            "severity": "success",
            "title": "Notificação de Teste — Agy Pulse",
            "body": "Os cards de notificação estão ativos e sincronizados entre Dashboard, Side Panel e Popup.",
            "timestamp": ts,
            "action": {
                "type": "switch_tab",
                "label": "Abrir Config",
                "payload": {"tab": "settings"},
            },
        }
        state["custom"].append(item)
        state["history"].append(
            {
                "id": tid,
                "category": "info",
                "severity": "success",
                "title": item["title"],
                "body": item["body"],
                "timestamp": ts,
                "sent_at": ts,
                "status": "active",
            }
        )
    else:
        return {"ok": False, "error": f"unknown_action:{action}"}

    saved = save_notification_state(state, settings_path=settings_path)
    return {"ok": True, "action": action, "state": saved}
