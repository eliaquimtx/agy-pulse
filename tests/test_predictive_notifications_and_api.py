from __future__ import annotations

import importlib.util
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from core import db, notifications, queries
from hooks import collect


def _load_local_mcp_server():
    path = Path(__file__).resolve().parents[1] / "mcp" / "server.py"
    spec = importlib.util.spec_from_file_location("agy_pulse_mcp_server", path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


mcp_server = _load_local_mcp_server()


def _now_iso(offset_min: int = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=offset_min)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def test_notifications_separate_reactive_and_predictive_across_all_10_categories(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    now_dt = datetime.now(timezone.utc)
    stale_ts = (now_dt - timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M:%SZ")

    global_state = {
        "active_account_id": "acc-1",
        "pending_quota_anomaly": {
            "account_id": "acc-1",
            "pool": "gemini",
            "window_type": "5h",
            "message": "Nova tarefa apos 0%",
            "detected_at": _now_iso(),
        },
        "live_quota": [
            {
                "account_id": "acc-1",
                "windows": [
                    {
                        "pool": "gemini",
                        "window_type": "5h",
                        "calibrated": True,
                        "estimated_remaining_pct": 8.0,
                        "snapshot_ts": stale_ts,
                    },
                    {
                        "pool": "gemini",
                        "window_type": "weekly",
                        "calibrated": True,
                        "estimated_remaining_pct": 15.0,
                        "snapshot_ts": stale_ts,
                    },
                ],
            }
        ],
        "live_advisory": {
            "should_notify": True,
            "severity": "overkill",
            "conversation_id": "conv-reactive-1",
            "recommended_model_id": "gemini-4-hydrogen-low",
            "message": "Use T3",
            "updated_at": _now_iso(),
        },
        "latest_chat": {
            "conversation_id": "conv-reactive-ctx",
            "last_task": {
                "context_after_tokens": 210_000,
                "ended_at": _now_iso(),
            },
        },
        "model_matrix_health": {"ttl_expired": True, "days_old": 45},
        "predictions": {
            "runway_by_pool": {
                "gemini": {
                    "breach_prob_pct": 88.0,
                    "runway_p50_min": 42.0,
                }
            },
            "pacing": {
                "pools": {
                    "claude_gpt": {
                        "projected_surplus_pct": 40.0,
                        "hours_to_reset": 1.2,
                    }
                }
            },
            "active_chats_behavior": [
                {
                    "conversation_id": "conv-pred-1",
                    "current_context_tokens": 115_000,
                    "turns_to_150k": 2,
                    "rework_loop": {
                        "risk_score": 82.0,
                        "reasons": ["3 erros consecutivos de tool"],
                    },
                }
            ],
        },
    }

    cfg = {
        "contextBudgetTokens": 256_000,
        "notifications": {
            "enabled": True,
            "predictiveToastPolicy": "high_only",
            "predictiveSoundEnabled": False,
            "categories": {
                "quotaAnomaly": True,
                "quotaLow": True,
                "calibrationStale": True,
                "modelMismatch": True,
                "contextCompact": True,
                "matrixExpired": True,
                "quotaRunwayRisk": True,
                "quotaSurplus": True,
                "contextForecast": True,
                "reworkLoopRisk": True,
            },
        },
    }

    out = notifications.build_notifications(
        global_state, settings=cfg, settings_path=settings_path, now=now_dt
    )
    by_cat = {item["category"]: item for item in out["items"]}

    reactive_cats = {
        "quotaAnomaly",
        "quotaLow",
        "calibrationStale",
        "modelMismatch",
        "contextCompact",
        "matrixExpired",
    }
    predictive_cats = {
        "quotaRunwayRisk",
        "quotaSurplus",
        "contextForecast",
        "reworkLoopRisk",
    }

    for cat in reactive_cats:
        assert cat in by_cat, f"Missing reactive category {cat}"
        assert by_cat[cat]["kind"] == "reactive"

    for cat in predictive_cats:
        assert cat in by_cat, f"Missing predictive category {cat}"
        assert by_cat[cat]["kind"] == "predictive"

    assert by_cat["quotaRunwayRisk"]["severity"] == "critical"
    assert by_cat["quotaRunwayRisk"]["confidence_label"] == "88% risco"
    assert by_cat["quotaSurplus"]["severity"] == "info"
    assert by_cat["reworkLoopRisk"]["severity"] == "critical"

    assert out["reactive_unread_count"] >= 6
    assert out["predictive_unread_count"] == 4
    assert out["predictive_toast_policy"] == "high_only"
    assert out["predictive_sound_enabled"] is False
    assert all("kind" in h for h in out["history"])


def test_context_forecast_does_not_duplicate_reactive_context_compact(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    conv_id = "conv-shared-ctx"
    global_state = {
        "active_account_id": "acc-1",
        "latest_chat": {
            "conversation_id": conv_id,
            "last_task": {"context_after_tokens": 200_000, "ended_at": _now_iso()},
        },
        "predictions": {
            "active_chats_behavior": [
                {
                    "conversation_id": conv_id,
                    "current_context_tokens": 140_000,
                    "turns_to_150k": 1,
                    "rework_loop": {"risk_score": 10.0, "reasons": []},
                }
            ]
        },
    }
    cfg = {
        "contextBudgetTokens": 256_000,
        "notifications": {
            "enabled": True,
            "predictiveToastPolicy": "never",
            "categories": {
                "contextCompact": True,
                "contextForecast": True,
                "reworkLoopRisk": False,
            },
        },
    }
    out = notifications.build_notifications(
        global_state, settings=cfg, settings_path=settings_path
    )
    cats = [it["category"] for it in out["items"]]
    assert "contextCompact" in cats
    assert "contextForecast" not in cats
    assert out["predictive_toast_policy"] == "never"


def test_hooks_pre_invocation_and_stop_reconcile_concurrent_chats_under_120ms(
    tmp_path: Path, monkeypatch
) -> None:
    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"
    db.init_db(db_path)

    monkeypatch.setattr("core.paths.get_db_path", lambda: db_path)
    monkeypatch.setattr("core.paths.get_settings_path", lambda: settings_path)

    # Guardrail: llm_refiner must NOT be imported by hooks/collect.py
    sys.modules.pop("core.llm_refiner", None)

    tr_a = tmp_path / "chat_a.jsonl"
    tr_b = tmp_path / "chat_b.jsonl"
    tr_a.write_text("", encoding="utf-8")
    tr_b.write_text("", encoding="utf-8")

    t0 = time.perf_counter()
    collect._handle_event(
        {
            "hookEventName": "PreInvocation",
            "conversationId": "conv-A",
            "modelName": "gemini-4-neon-low",
            "lastUserInput": "Refactor core/db.py and add unit tests for migration",
            "cwd": str(tmp_path),
        }
    )
    collect._handle_event(
        {
            "hookEventName": "PreInvocation",
            "conversationId": "conv-B",
            "modelName": "gemini-4-hydrogen-low",
            "lastUserInput": "Fix typo in README.md",
            "cwd": str(tmp_path),
        }
    )
    pre_ms = (time.perf_counter() - t0) * 1000.0
    assert pre_ms < 120.0, f"PreInvocation took {pre_ms:.1f}ms (> 120ms)"
    assert "core.llm_refiner" not in sys.modules

    # Stub transcript.ingest_delta to return deterministic summaries for out-of-order Stops
    def fake_ingest_delta(conn, conversation_id, **kwargs):
        if conversation_id == "conv-B":
            return {
                "task_seq": 1,
                "model_id": "gemini-4-hydrogen-low",
                "usd_equivalent": 0.02,
                "quota_pct_delta": 0.15,
                "inference_calls": 2,
                "duration_sec": 4.0,
                "context_after_tokens": 12_000,
                "cache_miss_events": 0,
                "tool_error_count": 0,
            }
        return {
            "task_seq": 1,
            "model_id": "gemini-4-neon-low",
            "usd_equivalent": 0.35,
            "quota_pct_delta": 1.25,
            "inference_calls": 7,
            "duration_sec": 18.0,
            "context_after_tokens": 45_000,
            "cache_miss_events": 0,
            "tool_error_count": 0,
        }

    monkeypatch.setattr("core.transcript.ingest_delta", fake_ingest_delta)
    monkeypatch.setattr("core.chat_meta.fetch_conversation_title", lambda *a, **k: "")

    t1 = time.perf_counter()
    # Stop B finishes before Stop A (out-of-order concurrent chats)
    collect._handle_event(
        {
            "hookEventName": "Stop",
            "conversationId": "conv-B",
            "transcriptPath": str(tr_b),
            "cwd": str(tmp_path),
        }
    )
    collect._handle_event(
        {
            "hookEventName": "Stop",
            "conversationId": "conv-A",
            "transcriptPath": str(tr_a),
            "cwd": str(tmp_path),
        }
    )
    stop_ms = (time.perf_counter() - t1) * 1000.0
    assert stop_ms < 120.0, f"Stop took {stop_ms:.1f}ms (> 120ms)"

    conn = db.connect(db_path)
    try:
        rows = conn.execute(
            "SELECT conversation_id, task_seq, actual_usd, actual_quota_5h_pct, actual_steps, resolved_at "
            "FROM prediction_runs ORDER BY conversation_id"
        ).fetchall()
    finally:
        conn.close()

    assert len(rows) == 2
    by_conv = {r["conversation_id"]: dict(r) for r in rows}
    assert by_conv["conv-A"]["resolved_at"] is not None
    assert abs(float(by_conv["conv-A"]["actual_usd"]) - 0.35) < 1e-6
    assert int(by_conv["conv-A"]["actual_steps"]) == 7

    assert by_conv["conv-B"]["resolved_at"] is not None
    assert abs(float(by_conv["conv-B"]["actual_usd"]) - 0.02) < 1e-6
    assert int(by_conv["conv-B"]["actual_steps"]) == 2


def test_mcp_predictive_tools_and_queries_cli(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"
    db.init_db(db_path)

    # Public MCP tools
    sim = mcp_server.simulate_prompt_cost(
        prompt_text="Implement new REST endpoint and unit tests",
        project_name="agy-pulse",
        context_tokens=20_000,
        db_path=db_path,
        settings_path=settings_path,
    )
    assert "recommended_model_id" in sim
    assert "models" in sim

    fc = mcp_server.get_quota_forecast(db_path=db_path, settings_path=settings_path)
    assert "forecast" in fc
    assert "pacing" in fc

    # App-only MCP tools
    ov = mcp_server.app_get_prediction_overview(db_path=db_path, settings_path=settings_path)
    assert "forecast" in ov and "accuracy" in ov

    app_sim = mcp_server.app_simulate_prompt(
        mode="concurrency",
        extra_chats=2,
        pool="gemini",
        db_path=db_path,
        settings_path=settings_path,
    )
    assert "pools" in app_sim and app_sim.get("hypothetical_chat_count") == 2

    # Registered in TOOL_SPECS
    for name in (
        "simulate_prompt_cost",
        "get_quota_forecast",
        "app_get_prediction_overview",
        "app_simulate_prompt",
        "app_test_llm_refiner",
        "app_refine_history",
    ):
        assert name in mcp_server.TOOL_SPECS

    # get_global_state includes predictions summary
    gs = queries.get_global_state(db_path=db_path, settings_path=settings_path)
    assert isinstance(gs.get("predictions"), dict)
    assert "runway_by_pool" in gs["predictions"]

    # Batch mode (both prompts list and items list) & manual_override in single mode
    batch_res = mcp_server.app_simulate_prompt(
        mode="batch",
        prompts=["Criar tabela SQLite", "Atualizar UI React"],
        project_name="agy-pulse",
        db_path=db_path,
        settings_path=settings_path,
    )
    assert batch_res.get("count") == 2
    assert "totals" in batch_res and "items" in batch_res

    single_ov = mcp_server.app_simulate_prompt(
        mode="single",
        prompt_text="Ajuste pequeno",
        manual_override={"category": "db_schema", "complexity_scale": "XL", "execution_mode": "subagent"},
        db_path=db_path,
        settings_path=settings_path,
    )
    assert single_ov["classification"]["inferred_category"] == "db_schema"
    assert single_ov["classification"]["complexity_scale"] == "XL"
    assert single_ov["classification"]["recommended_mode"] == "subagent"
    assert single_ov["classification"]["classifier_mode"] == "manual_override"

    # test-refiner forwards endpoint cleanly and never throws on offline endpoint
    tr = mcp_server.app_test_llm_refiner(
        provider="ollama",
        endpoint="http://127.0.0.1:19999",
        timeout_sec=0.5,
        settings_path=settings_path,
    )
    assert isinstance(tr, dict) and tr.get("ok") is False

    # FastMCP server actually registers all 6 predictive tools
    srv = mcp_server.build_fastmcp_server()
    registered = set(getattr(srv, "_tool_manager")._tools.keys())
    for name in (
        "simulate_prompt_cost",
        "get_quota_forecast",
        "app_get_prediction_overview",
        "app_simulate_prompt",
        "app_test_llm_refiner",
        "app_refine_history",
    ):
        assert name in registered, f"{name} not registered in FastMCP server"


def test_predictive_notifications_match_real_predictor_payload_shapes(tmp_path: Path) -> None:
    """Verify notifications.py reads exact keys emitted by core/predictor.py."""
    from core import settings as settings_mod

    settings_path = tmp_path / "settings.json"
    cfg = settings_mod.load_settings(settings_path)
    global_state = {
        "active_account_id": "acc-1",
        "predictions": {
            "runway_by_pool": {
                "gemini": {
                    "breach_prob_pct": 88.0,
                    "exhaust_minutes_p50": 95.0,
                }
            },
            "pacing": {
                "surplus_by_pool": {
                    "claude_gpt": {
                        "surplus_alert": True,
                        "projected_remaining_at_reset_p50": 42.0,
                        "hours_to_reset": 1.2,
                        "message": "Sobra estimada",
                    }
                }
            },
            "active_chats_behavior": [
                {
                    "conversation_id": "conv-real-shape",
                    "current_context_tokens": 115_000,
                    "turns_to_150k": 2,
                    "rework_loop": {
                        "risk_score": 82,
                        "status": "loop_risk",
                        "reason": "8 inferências recentes (2.1× P85); 3 erros de ferramenta",
                    },
                }
            ],
        },
    }
    res = notifications.build_notifications(global_state, settings=cfg, settings_path=settings_path)
    by_cat = {it["category"]: it for it in res["items"]}
    assert "quotaRunwayRisk" in by_cat and "~95 min P50" in by_cat["quotaRunwayRisk"]["title"]
    assert "quotaSurplus" in by_cat and "42%" in by_cat["quotaSurplus"]["title"]
    assert "contextForecast" in by_cat
    assert "reworkLoopRisk" in by_cat and "8 inferências recentes" in by_cat["reworkLoopRisk"]["body"]


def test_live_advisory_expires_after_6h_using_ts_key(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    now = datetime.now(timezone.utc)
    stale_ts = (now - timedelta(hours=7)).strftime("%Y-%m-%dT%H:%M:%SZ")
    global_state = {
        "active_account_id": "acc-1",
        "live_advisories_by_chat": {
            "conv-stale": {
                "conversation_id": "conv-stale",
                "should_notify": True,
                "ts": stale_ts,
                "severity": "warn",
                "title": "Trocar modelo",
                "message": "Advisory antigo",
            }
        },
    }
    res = notifications.build_notifications(global_state, settings_path=settings_path, now=now)
    cats = [it["category"] for it in res["items"]]
    assert "modelMismatch" not in cats


def test_context_alert_covers_150k_to_192k_and_secondary_active_chats(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    now = datetime.now(timezone.utc)
    global_state = {
        "active_account_id": "acc-1",
        "latest_chat": {
            "conversation_id": "conv-small",
            "last_task": {"context_after_tokens": 40_000, "ended_at": _now_iso()},
        },
        "predictions": {
            "active_chats_behavior": [
                {
                    "conversation_id": "conv-secondary-165k",
                    "title": "Chat Secundário",
                    "current_context_tokens": 165_000,
                    "turns_to_150k": 0,
                    "rework_loop": {"risk_score": 0, "status": "ok"},
                }
            ]
        },
    }
    cfg = {
        "contextBudgetTokens": 256_000,
        "notifications": {
            "enabled": True,
            "categories": {"contextCompact": True, "contextForecast": True},
            "thresholds": {"contextWarnPct": 75},
        },
    }
    res = notifications.build_notifications(global_state, settings=cfg, settings_path=settings_path, now=now)
    ctx_items = [it for it in res["items"] if it["category"] == "contextCompact"]
    assert len(ctx_items) >= 1
    assert any("conv-seconda" in it["id"] for it in ctx_items)


def test_quota_anomaly_id_includes_timestamp_so_new_anomaly_is_not_suppressed(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    now = datetime.now(timezone.utc)
    state_t1 = {
        "active_account_id": "acc-1",
        "pending_quota_anomaly": {
            "account_id": "acc-1",
            "pool": "gemini",
            "window_type": "5h",
            "exhausted_ts": "2026-12-06T10:00:00Z",
            "message": "Anomalia 1",
        },
    }
    r1 = notifications.build_notifications(state_t1, settings_path=settings_path, now=now)
    anom1 = next(it for it in r1["items"] if it["category"] == "quotaAnomaly")
    notifications.handle_notification_action({"action": "dismiss", "id": anom1["id"]}, settings_path=settings_path)

    state_t2 = {
        "active_account_id": "acc-1",
        "pending_quota_anomaly": {
            "account_id": "acc-1",
            "pool": "gemini",
            "window_type": "5h",
            "exhausted_ts": "2026-12-06T16:00:00Z",
            "message": "Anomalia 2",
        },
    }
    r2 = notifications.build_notifications(state_t2, settings_path=settings_path, now=now)
    anom2_list = [it for it in r2["items"] if it["category"] == "quotaAnomaly"]
    assert len(anom2_list) == 1
    assert anom2_list[0]["id"] != anom1["id"]


def test_notification_actions_support_restore_and_mark_all_read_without_ids(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    now = datetime.now(timezone.utc)
    state = {
        "active_account_id": "acc-1",
        "pending_quota_anomaly": {
            "account_id": "acc-1",
            "pool": "gemini",
            "window_type": "5h",
            "exhausted_ts": "2026-12-06T12:00:00Z",
            "message": "Anomalia teste",
        },
    }
    r1 = notifications.build_notifications(state, settings_path=settings_path, now=now)
    aid = r1["items"][0]["id"]

    # Dismiss then restore
    notifications.handle_notification_action({"action": "dismiss", "id": aid}, settings_path=settings_path)
    r_dis = notifications.build_notifications(state, settings_path=settings_path, now=now)
    assert all(it["id"] != aid for it in r_dis["items"])

    notifications.handle_notification_action({"action": "restore", "id": aid}, settings_path=settings_path)
    r_rest = notifications.build_notifications(state, settings_path=settings_path, now=now)
    assert any(it["id"] == aid for it in r_rest["items"])

    # mark_all_read without ids marks all active/history items as read
    notifications.handle_notification_action({"action": "mark_all_read"}, settings_path=settings_path)
    r_read = notifications.build_notifications(state, settings_path=settings_path, now=now)
    assert all(it["read"] is True for it in r_read["items"])
