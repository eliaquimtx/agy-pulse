from __future__ import annotations

import base64
import json
from pathlib import Path
from unittest import mock

from core import db, llm_refiner, notifications, predictor, pricing, queries, settings


def test_default_gemini_model_and_effort_detection() -> None:
    assert llm_refiner._PROVIDER_DEFAULTS["gemini_api"]["model"] == "gemini-3.5-flash-lite"

    cap_g3 = llm_refiner.detect_model_effort_support("gemini_api", "gemini-3.5-flash-lite")
    assert cap_g3["supports_effort"] is True
    assert "low" in cap_g3["effort_levels"]

    cap_o3 = llm_refiner.detect_model_effort_support("openai", "o3-mini")
    assert cap_o3["supports_effort"] is True

    cap_plain = llm_refiner.detect_model_effort_support("openai", "gpt-4o-mini")
    assert cap_plain["supports_effort"] is False


def test_sanitize_simulation_attachments_limits_and_privacy() -> None:
    tiny_png = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 200).decode("ascii")
    tiny_pdf = base64.b64encode(b"%PDF-1.4\n" + b"1" * 12000).decode("ascii")
    raw = [
        {"name": "screen.png", "mime": "image/png", "size_bytes": 208, "data_base64": tiny_png},
        {"name": "spec.pdf", "mime": "application/pdf", "size_bytes": 12009, "data_base64": tiny_pdf},
        {"name": "notes.md", "mime": "text/markdown", "size_bytes": 400, "text_content": "# Title\n" + "a" * 392},
        {"name": "bad.exe", "mime": "application/octet-stream", "size_bytes": 50, "data_base64": tiny_png},
        {"name": "too_big.png", "mime": "image/png", "size_bytes": 3 * 1024 * 1024, "data_base64": tiny_png},
        {"name": "extra1.txt", "mime": "text/plain", "size_bytes": 20, "text_content": "hello"},
        {"name": "extra2.txt", "mime": "text/plain", "size_bytes": 20, "text_content": "overflow"},
    ]
    sanitized, summary, est_tokens = predictor.sanitize_simulation_attachments(raw)
    # Only first 4 input slots are inspected; bad.exe is rejected => 3 valid items
    assert len(sanitized) == 3
    assert len(summary) == 3
    assert est_tokens > 1600
    for item in summary:
        assert "data_base64" not in item
        assert "text_content" not in item
        assert set(item.keys()) == {"name", "mime", "kind", "size_bytes", "est_tokens"}


def test_gemini_multimodal_payload_thought_filter_and_400_fallback() -> None:
    tiny_png = base64.b64encode(b"\x89PNG\r\n\x1a\n1234").decode("ascii")
    atts = llm_refiner._sanitize_refiner_attachments(
        [{"name": "ui.png", "mime": "image/png", "size_bytes": 12, "data_base64": tiny_png}]
    )
    cfg = llm_refiner._normalize_cfg(
        {
            "provider": "gemini_api",
            "model": "gemini-3.5-flash-lite",
            "reasoningEffort": "low",
            "apiKey": "AIzaFakeKeyForUnitTest123456",
        }
    )

    seen_payloads: list[dict] = []

    def fake_http(url, *, payload=None, headers=None, timeout_sec=15.0):
        seen_payloads.append(json.loads(json.dumps(payload)))
        if len(seen_payloads) == 1:
            return None, "HTTP 400: unsupported inlineData"
        return (
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {"text": "internal chain of thought", "thought": True},
                                {"text": '{"category":"ui_frontend","archetype":"ui_tweak","complexity_scale":"S","recommended_mode":"single","estimated_steps":3}'},
                            ]
                        }
                    }
                ]
            },
            None,
        )

    with mock.patch.object(llm_refiner, "_http_json_request", side_effect=fake_http):
        out, err = llm_refiner._call_gemini_api(cfg, "sys", "usr", atts)
    assert err is None
    assert out is not None and "ui_frontend" in out
    assert "internal chain of thought" not in out
    # First call sent inlineData, second fell back to text-only
    assert any("inlineData" in p for p in seen_payloads[0]["contents"][0]["parts"])
    assert not any("inlineData" in p for p in seen_payloads[1]["contents"][0]["parts"])


def test_snooze_chat_writes_and_prunes_snoozed_conversations(tmp_path: Path) -> None:
    sp = tmp_path / "settings.json"
    res_on = queries.handle_snooze_chat(
        {"conversation_id": "conv-snooze-1", "snooze": True, "hours": 4},
        settings_path=sp,
    )
    assert res_on["ok"] is True
    assert res_on["until_iso"] is not None
    loaded = settings.load_settings(sp)
    assert "conv-snooze-1" in loaded["snoozedConversations"]
    assert "snoozedChats" not in loaded

    res_off = queries.handle_snooze_chat(
        {"conversation_id": "conv-snooze-1", "snooze": False},
        settings_path=sp,
    )
    assert res_off["ok"] is True
    assert res_off["until_iso"] is None
    loaded_after = settings.load_settings(sp)
    assert "conv-snooze-1" not in loaded_after["snoozedConversations"]


def test_update_settings_clears_refiner_cache_and_simulate_honors_overrides(tmp_path: Path) -> None:
    db_path = tmp_path / "t.db"
    sp = tmp_path / "s.json"
    db.init_db(db_path)

    llm_refiner._REFINER_CACHE[("h", "gemini_api", "m", "gemini_api", "", "auto")] = (1.0, {"category": "ui_frontend"})
    queries.handle_update_settings(
        {"predictor": {"llmRefiner": {"provider": "gemini_api", "model": "gemini-3.5-flash-lite", "reasoningEffort": "low"}}},
        settings_path=sp,
    )
    assert len(llm_refiner._REFINER_CACHE) == 0

    tiny_md = "# Spec\nAdd drag and drop support to the simulator prompt box."
    res_no_att = queries.handle_simulate_prompt(
        {"prompt_text": "Improve simulator box", "context_tokens": 10_000},
        db_path=db_path,
        settings_path=sp,
    )
    res_with_att = queries.handle_simulate_prompt(
        {
            "prompt_text": "Improve simulator box",
            "context_tokens": 10_000,
            "attachments": [
                {"name": "spec.md", "mime": "text/markdown", "size_bytes": len(tiny_md), "text_content": tiny_md},
                {"name": "shot.png", "mime": "image/png", "size_bytes": 1200, "data_base64": base64.b64encode(b"x" * 1200).decode("ascii")},
            ],
        },
        db_path=db_path,
        settings_path=sp,
    )
    assert res_no_att["attachments_est_tokens"] == 0
    assert res_with_att["attachments_est_tokens"] > 1024
    assert len(res_with_att["attachments_summary"]) == 2
    assert all("data_base64" not in a and "text_content" not in a for a in res_with_att["attachments_summary"])


def test_dismiss_all_notifications_clears_active_alerts(tmp_path: Path) -> None:
    sp = tmp_path / "settings.json"
    notifications.save_notification_state(
        {
            "dismissed": [],
            "read": [],
            "custom": [{"id": "custom-1", "title": "Teste", "body": "Body", "severity": "info", "category": "quotaLow"}],
            "history": [],
        },
        settings_path=sp,
    )
    res = notifications.handle_notification_action(
        {"action": "dismiss_all", "ids": ["alert-1", "alert-2"]},
        settings_path=sp,
    )
    assert res["ok"] is True
    st = notifications.load_notification_state(sp)
    assert "alert-1" in st["dismissed"]
    assert "alert-2" in st["dismissed"]
    assert st["custom"] == []
