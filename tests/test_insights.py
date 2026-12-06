from core import insights


def test_insights_detects_overkill_context_runway_and_idle_pool():
    state = {
        "active_account_id": "acc-1",
        "accounts": [
            {"id": "acc-1", "name": "Rafaela"},
            {"id": "acc-2", "name": "Eliaquim"},
        ],
        "live_quota": [
            {
                "account_id": "acc-1",
                "windows": [
                    {
                        "pool": "gemini",
                        "window_type": "5h",
                        "calibrated": True,
                        "estimated_remaining_pct": 34.0,
                        "reset_remaining_sec": 12000,
                    },
                    {
                        "pool": "claude_gpt",
                        "window_type": "5h",
                        "calibrated": True,
                        "estimated_remaining_pct": 100.0,
                        "reset_source": "awaiting_first_drop",
                    },
                ],
            },
            {
                "account_id": "acc-2",
                "windows": [
                    {
                        "pool": "gemini",
                        "window_type": "5h",
                        "calibrated": True,
                        "estimated_remaining_pct": 88.0,
                    },
                ],
            },
        ],
        "live_advisory": {
            "should_notify": True,
            "severity": "overkill",
            "recommended_model_id": "gemini-4-neon-low",
            "message": "Troque para Neon Low",
        },
        "predictions": {
            "runway_by_pool": {
                "gemini": {"breach_prob_pct": 78.0, "exhaust_minutes_p50": 95.0}
            },
            "active_chats_behavior": [
                {
                    "conversation_id": "c1",
                    "title": "worktree_dev_setup",
                    "current_context_tokens": 120000,
                    "turns_to_150k": 3,
                    "rework_loop": {"risk_score": 20},
                }
            ],
        },
        "latest_chat": {
            "conversation_id": "c1",
            "last_task": {"context_after_tokens": 120000},
        },
    }
    items = insights.build_actionable_insights(state)
    cats = [it["category"] for it in items]
    assert "overkill_model" in cats
    assert "chat_context_pressure" in cats
    assert "idle_pool_or_surplus" in cats or "runway_shortfall" in cats
    assert len(items) <= 4
    for it in items:
        assert not any(
            j in (it["title"] + it["body"])
            for j in ("HierTS", "BwK", "MAE", "EWMA", "P85")
        )


def test_insights_returns_positive_fallback_and_handles_100pct_uncalibrated_safely():
    state = {
        "active_account_id": "acc-3",
        "accounts": [{"id": "acc-3", "name": "Tx"}],
        "live_quota": [
            {
                "account_id": "acc-3",
                "windows": [
                    {
                        "pool": "gemini",
                        "window_type": "5h",
                        "calibrated": False,
                        "estimated_remaining_pct": 100.0,
                        "reset_source": "awaiting_first_drop",
                    }
                ],
            }
        ],
        "predictions": {},
        "latest_chat": {},
    }
    items = insights.build_actionable_insights(state)
    assert len(items) == 1
    assert items[0]["severity"] == "ok"
    assert "NaN" not in items[0]["body"] and "None" not in items[0]["body"]
