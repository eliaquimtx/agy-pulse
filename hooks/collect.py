from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core import accounts, db, intent, paths, pricing, quota, settings, transcript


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

            if event_name == "Stop":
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
