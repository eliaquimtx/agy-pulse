from __future__ import annotations

import json
import time
from pathlib import Path
from unittest import mock

from core import db, notifications, settings
from hooks import collect


def test_preinvocation_dedup_20_calls_concurrent_chats_and_no_model_switch_spam(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"
    state_path = tmp_path / "runtime_state.json"
    db.init_db(db_path)

    cfg = settings.load_settings(settings_path)
    cfg["stopEscalateNudgeEnabled"] = True
    with (
        mock.patch.object(collect.paths, "get_db_path", return_value=db_path),
        mock.patch.object(collect.settings, "load_settings", return_value=cfg),
        mock.patch.object(collect.paths, "get_state_path", return_value=state_path, create=True),
        mock.patch.object(collect.intent, "save_live_advisory", return_value=None),
    ):
        # Warm up once
        payload_a = {
            "hookEventName": "PreInvocation",
            "conversationId": "conv-A",
            "lastUserInput": "Read core/settings.py and summarize it",
            "modelName": "claude-opus-4-6-thinking",
            "cwd": str(tmp_path),
        }
        payload_b = {
            "hookEventName": "PreInvocation",
            "conversationId": "conv-B",
            "lastUserInput": "List files in core/",
            "modelName": "claude-opus-4-6-thinking",
            "cwd": str(tmp_path),
        }
        res_a0 = collect._handle_event(payload_a)
        assert res_a0 == {}
        res_b0 = collect._handle_event(payload_b)
        assert res_b0 == {}

        t0 = time.perf_counter()
        for _ in range(19):
            assert collect._handle_event(payload_a) == {}
            assert collect._handle_event(payload_b) == {}
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        avg_ms = elapsed_ms / 38.0

    conn = db.connect(db_path)
    try:
        cnt_a = conn.execute(
            "SELECT COUNT(*) FROM prediction_runs WHERE conversation_id = 'conv-A'"
        ).fetchone()[0]
        cnt_b = conn.execute(
            "SELECT COUNT(*) FROM prediction_runs WHERE conversation_id = 'conv-B'"
        ).fetchone()[0]
        assert cnt_a == 1
        assert cnt_b == 1
    finally:
        conn.close()
    assert avg_ms < 25.0


def test_preinvocation_circuit_breaker_fires_on_critical_doom_loop_and_respects_cooldown(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"
    state_path = tmp_path / "runtime_state.json"
    db.init_db(db_path)

    conn = db.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO tasks(conversation_id, task_seq, started_at, model_id, task_archetype, tool_error_count)
            VALUES ('conv-loop', 1, '2026-12-07T10:00:00Z', 'gemini-4-neon-low', 'debug', 3)
            """
        )
        for i in range(1, 4):
            conn.execute(
                """
                INSERT INTO steps_rollup(
                    conversation_id, task_seq, step_index, ts, model_id,
                    input_tokens, output_tokens, context_tokens, tool_name, tool_error
                ) VALUES ('conv-loop', 1, ?, '2026-12-07T10:00:05Z', 'gemini-4-neon-low', 2000, 200, 12000, 'run_command', 1)
                """,
                (i,),
            )
        conn.commit()
    finally:
        conn.close()

    cfg = settings.load_settings(settings_path)
    cfg["stopEscalateNudgeEnabled"] = True
    with (
        mock.patch.object(collect.paths, "get_db_path", return_value=db_path),
        mock.patch.object(collect.settings, "load_settings", return_value=cfg),
        mock.patch.object(collect.paths, "get_state_path", return_value=state_path, create=True),
        mock.patch.object(collect.intent, "save_live_advisory", return_value=None),
    ):
        payload = {
            "hookEventName": "PreInvocation",
            "conversationId": "conv-loop",
            "lastUserInput": "Try again",
            "modelName": "gemini-4-neon-low",
            "cwd": str(tmp_path),
        }
        res1 = collect._handle_event(payload)
        assert "injectSteps" in res1
        msg = res1["injectSteps"][0]["systemMessage"]
        assert "Circuit Breaker" in msg["metadata"]["user_markdown"]
        assert "💡" not in msg["metadata"]["user_markdown"]
        assert msg["systemMessage"] != ""

        # Immediate next PreInvocation in same conv -> cooldown active => {}
        res2 = collect._handle_event(payload)
        assert res2 == {}


def test_stop_reconciles_full_task_totals_and_suppresses_tdd_and_last_step_compact(tmp_path: Path) -> None:
    db_path = tmp_path / "telemetry.db"
    settings_path = tmp_path / "settings.json"
    state_path = tmp_path / "runtime_state.json"
    db.init_db(db_path)

    tr = tmp_path / "tr_tdd.jsonl"
    events = [
        {"step_index": 0, "type": "USER_INPUT", "content": "Implement feature Y", "created_at": "2026-12-07T10:00:00Z"},
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-low",
            "input_tokens": 1000,
            "output_tokens": 100,
            "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest tests/test_y.py"}}],
            "created_at": "2026-12-07T10:00:02Z",
        },
        {"step_index": 2, "type": "TOOL_RESULT", "is_error": True, "content": "FAILED tests/test_y.py", "created_at": "2026-12-07T10:00:04Z"},
        {
            "step_index": 3,
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-low",
            "input_tokens": 1100,
            "output_tokens": 100,
            "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest tests/test_y.py"}}],
            "created_at": "2026-12-07T10:00:05Z",
        },
        {"step_index": 4, "type": "TOOL_RESULT", "is_error": True, "content": "FAILED tests/test_y.py", "created_at": "2026-12-07T10:00:06Z"},
        {
            "step_index": 5,
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-low",
            "input_tokens": 1200,
            "output_tokens": 100,
            "tool_calls": [{"name": "edit_file", "arguments": {"Path": "core/y.py"}}],
            "created_at": "2026-12-07T10:00:08Z",
        },
        {
            "step_index": 6,
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-low",
            "input_tokens": 1300,
            "output_tokens": 100,
            "tool_calls": [{"name": "run_command", "arguments": {"CommandLine": "pytest tests/test_y.py"}}],
            "created_at": "2026-12-07T10:00:10Z",
        },
        {"step_index": 7, "type": "TOOL_RESULT", "is_error": False, "content": "1 passed", "created_at": "2026-12-07T10:00:12Z"},
    ]
    tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

    cfg = settings.load_settings(settings_path)
    cfg["inlineFooterMode"] = "alerts_only"
    with (
        mock.patch.object(collect.paths, "get_db_path", return_value=db_path),
        mock.patch.object(collect.settings, "load_settings", return_value=cfg),
        mock.patch.object(collect.paths, "get_state_path", return_value=state_path, create=True),
        mock.patch.object(collect.intent, "save_live_advisory", return_value=None),
    ):
        res = collect._handle_event(
            {
                "hookEventName": "Stop",
                "conversationId": "conv-tdd-stop",
                "transcriptPath": str(tr),
                "cwd": str(tmp_path),
            }
        )
        # tdd_pass with 0 non-TDD errors should NOT emit error alert in alerts_only mode
        assert res == {}


def test_notification_dismissal_throttling_and_chat_snooze(tmp_path: Path) -> None:
    settings_path = tmp_path / "settings.json"
    cfg = settings.load_settings(settings_path)
    settings.save_settings(cfg, settings_path)

    # 8 dismissed out of last 10 'modelMismatch' history entries -> throttled
    history = []
    dismissed: set[str] = set()
    for i in range(10):
        nid = f"advisory:conv-{i}:overkill:gemini-4-hydrogen-medium"
        history.append({"id": nid, "category": "modelMismatch", "severity": "warning"})
        if i < 8:
            dismissed.add(nid)

    # 9 dismissed out of 10 'quotaAnomaly' (critical) -> NEVER throttled
    for i in range(10):
        nid = f"quota-anomaly-{i}"
        history.append({"id": nid, "category": "quotaAnomaly", "severity": "critical"})
        if i < 9:
            dismissed.add(nid)

    throttled = notifications.compute_dismissal_throttles(history, dismissed)
    assert "modelMismatch" in throttled
    assert "quotaAnomaly" not in throttled

    # Test snooze_chat action persists and filters modelMismatch for that conv_id
    res_snooze = notifications.handle_notification_action(
        {"action": "snooze_chat", "conversation_id": "conv-snooze-1"},
        settings_path=settings_path,
    )
    assert res_snooze["ok"] is True
    loaded_cfg = settings.load_settings(settings_path)
    assert "conv-snooze-1" in loaded_cfg["snoozedConversations"]

    global_state = {
        "live_advisories_by_chat": {
            "conv-snooze-1": {
                "conversation_id": "conv-snooze-1",
                "should_notify": True,
                "severity": "overkill",
                "recommended_model_id": "gemini-4-hydrogen-medium",
                "message": "Switch model",
            },
            "conv-active-2": {
                "conversation_id": "conv-active-2",
                "should_notify": True,
                "severity": "overkill",
                "recommended_model_id": "gemini-4-hydrogen-medium",
                "message": "Switch model",
            },
        }
    }
    out = notifications.build_notifications(global_state, settings_path=settings_path)
    mm_items = [it for it in out["items"] if it["category"] == "modelMismatch"]
    assert len(mm_items) == 1
    assert "conv-active-" in mm_items[0]["id"]

    # Unsnooze restores it
    res_unsnooze = notifications.handle_notification_action(
        {"action": "unsnooze_chat", "conversation_id": "conv-snooze-1"},
        settings_path=settings_path,
    )
    assert res_unsnooze["ok"] is True
    assert "conv-snooze-1" not in settings.load_settings(settings_path)["snoozedConversations"]
