from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import accounts, chat_meta, db, intent, paths, predictor, pricing, quota, settings, transcript


def _build_footer_markdown(summary: dict[str, object]) -> str:
    ctx = int(summary.get("context_after_tokens") or 0)
    usd = float(summary.get("usd_equivalent") or 0.0)
    saved = float(summary.get("savings_usd_vs_baseline") or 0.0)
    model_id = str(summary.get("model_id") or "unknown")
    tier = str(summary.get("tier") or "unknown")
    misses = int(summary.get("cache_miss_events") or 0)
    errs = int(summary.get("tool_error_count") or 0)

    alerts: list[str] = []
    if ctx >= 150_000:
        alerts.append(f"ctx {ctx // 1000}k")
    if misses > 0:
        alerts.append(f"cache-miss x{misses}")
    if errs >= 2:
        alerts.append(f"tool-err x{errs}")

    alert_str = f" | Alerts: {', '.join(alerts)}" if alerts else ""
    return (
        f"**Agy Pulse** · `{model_id}` ({tier}) · "
        f"ctx `{ctx:,}` · est `${usd:.4f}` (saved `${saved:.4f}`){alert_str}"
    )


def _handle_event(payload: dict[str, object]) -> dict[str, object]:
    event_name = str(payload.get("hookEventName") or "")
    conv_id = str(payload.get("conversationId") or "")
    transcript_raw = str(payload.get("transcriptPath") or "")
    cwd = str(payload.get("cwd") or "")
    project_name = Path(cwd).name if cwd else ""

    if not conv_id:
        return {}

    db_path = paths.get_db_path()
    if not db_path.exists():
        db.init_db(db_path)

    cfg = settings.load_settings()
    conn = db.connect(db_path)
    # O QUE FAZ: Checagem leve de migracao em DBs pre-existentes sem reabrir conexao no caminho rapido (<1ms)
    try:
        has_pred = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='prediction_runs'"
        ).fetchone()
        has_cat = any(
            str(r["name"]) == "task_category"
            for r in conn.execute("PRAGMA table_info(tasks)").fetchall()
        )
        if not has_pred or not has_cat:
            conn.close()
            db.init_db(db_path)
            conn = db.connect(db_path)
    except Exception:
        conn.close()
        db.init_db(db_path)
        conn = db.connect(db_path)
    try:
        account_id = accounts.get_active_account_id(conn)

        if event_name == "PreInvocation":
            raw_prompt = str(payload.get("lastUserInput") or "")
            curr_model = str(payload.get("modelName") or "")
            if raw_prompt and curr_model:
                latest_ctx_row = conn.execute(
                    "SELECT context_after_tokens FROM tasks WHERE conversation_id = ? "
                    "AND context_after_tokens > 0 ORDER BY task_seq DESC LIMIT 1",
                    (conv_id,),
                ).fetchone()
                if latest_ctx_row and int(latest_ctx_row["context_after_tokens"] or 0) > 0:
                    ctx_now = int(latest_ctx_row["context_after_tokens"])
                else:
                    sess_ctx_row = conn.execute(
                        "SELECT peak_context_tokens FROM sessions WHERE conversation_id = ?",
                        (conv_id,),
                    ).fetchone()
                    ctx_now = int(sess_ctx_row["peak_context_tokens"]) if sess_ctx_row else 0
                matrix = pricing.load_matrix()
                advisory = intent.evaluate_live_advisory(
                    conn=conn,
                    matrix=matrix,
                    current_model_id=curr_model,
                    prompt_text=raw_prompt,
                    context_tokens=ctx_now,
                    settings_cfg=cfg,
                    conversation_id=conv_id,
                )
                intent.save_live_advisory(advisory)
                # O QUE FAZ: Grava previsao rapida (Camada A, <5ms, sem rede/llm_refiner) para auto-validacao no Stop
                try:
                    seq_row = conn.execute(
                        "SELECT COALESCE(MAX(task_seq), 0) + 1 AS next_seq FROM tasks WHERE conversation_id = ?",
                        (conv_id,),
                    ).fetchone()
                    next_seq = int(seq_row["next_seq"] or 1) if seq_row else 1
                    predictor.record_pre_invocation_prediction(
                        conn=conn,
                        matrix=matrix,
                        conversation_id=conv_id,
                        task_seq=next_seq,
                        account_id=account_id,
                        prompt_text=raw_prompt,
                        model_id=curr_model,
                        context_tokens=ctx_now,
                        project_name=project_name,
                    )
                except Exception:
                    pass
                if advisory.get("should_notify"):
                    return {
                        "injectSteps": [
                            {
                                "systemMessage": {
                                    "systemMessage": "",
                                    "metadata": {
                                        "user_markdown": f"💡 **Agy Pulse:** {advisory['message']}"
                                    },
                                }
                            }
                        ]
                    }
            return {}

        if event_name in ("PostInvocation", "Stop") and transcript_raw:
            tr_path = Path(transcript_raw)
            matrix = pricing.load_matrix()
            baseline = str(cfg.get("baselineModelId") or "gemini-4-neon-high")
            summary = transcript.ingest_delta(
                conn=conn,
                conversation_id=conv_id,
                transcript_path=tr_path,
                matrix=matrix,
                baseline_model_id=baseline,
                account_id=account_id,
                project_name=project_name,
                finalize_task=(event_name == "Stop"),
            )

            # Step-aware Live Advisory: track checklist step transitions & KV-cache break-even
            try:
                curr_model = str(summary.get("model_id") or "")
                ctx_now = int(summary.get("context_after_tokens") or 0)
                if curr_model:
                    prev_adv = intent.load_live_advisory(conversation_id=conv_id)
                    step_adv = intent.evaluate_step_advisory(
                        conn=conn,
                        matrix=matrix,
                        conversation_id=conv_id,
                        current_model_id=curr_model,
                        context_tokens=ctx_now,
                        settings_cfg=cfg,
                        previous_advisory=prev_adv,
                    )
                    if step_adv is not None:
                        intent.save_live_advisory(step_adv)
            except Exception:
                pass

            if event_name == "Stop":
                # O QUE FAZ: Concilia prediction_runs aberta pelo par (conversation_id, task_seq) sem cruzar chats
                try:
                    t_seq = int(summary.get("task_seq") or 0)
                    if t_seq <= 0:
                        seq_row = conn.execute(
                            "SELECT MAX(task_seq) AS last_seq FROM tasks WHERE conversation_id = ?",
                            (conv_id,),
                        ).fetchone()
                        t_seq = int(seq_row["last_seq"] or 0) if seq_row and seq_row["last_seq"] is not None else 0
                    actual_usd = float(summary.get("usd_equivalent") or 0.0) + float(
                        summary.get("subagent_usd_equivalent") or 0.0
                    )
                    raw_q_delta = summary.get("quota_pct_delta")
                    if raw_q_delta is not None:
                        actual_q5h = float(raw_q_delta)
                    else:
                        spec = pricing.resolve_model(str(summary.get("model_id") or ""), matrix)
                        q_est = quota.estimate_task_quota_deltas(
                            conn, account_id, spec.pool, actual_usd, model_id=spec.model_id
                        )
                        actual_q5h = float(q_est.get("pct_5h") or 0.0)
                    predictor.reconcile_prediction_run(
                        conn=conn,
                        conversation_id=conv_id,
                        task_seq=t_seq,
                        actual_usd=actual_usd,
                        actual_quota_5h_pct=actual_q5h,
                        actual_steps=int(summary.get("inference_calls") or 0),
                        actual_duration_sec=float(summary.get("duration_sec") or 0.0),
                    )
                except Exception:
                    pass

                # Populate chat_title & repo_name lazily when still missing on session
                try:
                    s_meta = conn.execute(
                        "SELECT chat_title, repo_name FROM sessions WHERE conversation_id = ?",
                        (conv_id,),
                    ).fetchone()
                    cur_t = str(s_meta["chat_title"] or "").strip() if s_meta else ""
                    cur_r = str(s_meta["repo_name"] or "").strip() if s_meta else ""
                    new_t = cur_t or chat_meta.fetch_conversation_title(conv_id, timeout=0.08)
                    new_r = cur_r or (chat_meta.detect_repo_from_path(cwd) if cwd else "")
                    if not new_r and tr_path.is_file():
                        new_r = chat_meta.infer_repo_from_transcript(tr_path, max_lines=300)
                    if (new_t and new_t != cur_t) or (new_r and new_r != cur_r):
                        conn.execute(
                            "UPDATE sessions SET chat_title = COALESCE(NULLIF(?, ''), chat_title), "
                            "repo_name = COALESCE(NULLIF(?, ''), repo_name) WHERE conversation_id = ?",
                            (new_t, new_r, conv_id),
                        )
                        conn.commit()
                except Exception:
                    pass

                # Auto-detect quota exhaustion (0%) from official Stop hook error payload
                term_reason = str(payload.get("terminationReason") or "")
                err_text = str(payload.get("error") or "")
                q_err = quota.detect_quota_error_from_stop(
                    term_reason, err_text, str(summary.get("model_id") or "")
                )
                if q_err is not None:
                    quota.record_auto_exhaustion(
                        conn=conn,
                        account_id=account_id,
                        pool=q_err["pool"],
                        window_type=q_err["window_type"],
                        note=f"Auto-detected from Stop ({term_reason})",
                    )

                mode = str(cfg.get("inlineFooterMode") or "alerts_only")
                if mode == "off":
                    return {}
                ctx = int(summary.get("context_after_tokens") or 0)
                misses = int(summary.get("cache_miss_events") or 0)
                errs = int(summary.get("tool_error_count") or 0)
                should_emit = (
                    mode == "always"
                    or ctx >= 150_000
                    or misses > 0
                    or errs >= 2
                )
                if should_emit:
                    return {
                        "injectSteps": [
                            {
                                "systemMessage": {
                                    "systemMessage": "",
                                    "metadata": {
                                        "user_markdown": _build_footer_markdown(summary)
                                    },
                                }
                            }
                        ]
                    }
        return {}
    finally:
        conn.close()


def main() -> None:
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            print("{}")
            return
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            print("{}")
            return
        result = _handle_event(payload)
        print(json.dumps(result))
    except Exception:
        # Fail-safe: never block the agent loop on transient telemetry errors
        print("{}")


if __name__ == "__main__":
    main()
