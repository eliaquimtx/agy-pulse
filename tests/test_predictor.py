from __future__ import annotations

import io
import json
import math
import os
import sqlite3
import tempfile
import urllib.error
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from unittest import mock

import pytest

from core import db, llm_refiner, predictor, pricing, settings


def _iso(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_conn(tmp_path: Path) -> sqlite3.Connection:
    db_path = tmp_path / "telemetry.db"
    db.init_db(db_path)
    return db.connect(db_path)


def _load_matrix() -> dict[str, Any]:
    return pricing.load_matrix()


def _assert_all_finite(obj: Any) -> None:
    if isinstance(obj, float):
        assert math.isfinite(obj), f"Non-finite float detected: {obj}"
    elif isinstance(obj, dict):
        for v in obj.values():
            _assert_all_finite(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_all_finite(item)


class _FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


def test_db_schema_and_predictive_settings_defaults(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    try:
        tables = {
            str(r["name"])
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        assert "prediction_runs" in tables
        assert "task_refined_labels" in tables
        indexes = {
            str(r["name"])
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
        }
        assert "idx_pred_runs_conv_seq" in indexes
        assert "idx_pred_runs_created" in indexes
        assert "idx_pred_runs_resolved" in indexes
    finally:
        conn.close()

    sp = tmp_path / "settings.json"
    cfg = settings.load_settings(sp)
    notif = cfg["notifications"]
    assert isinstance(notif, dict)
    for cat in ("quotaRunwayRisk", "quotaSurplus", "contextForecast", "reworkLoopRisk"):
        assert notif["categories"][cat] is True
    assert notif["predictiveToastPolicy"] == "high_only"
    assert notif["predictiveSoundEnabled"] is False
    assert notif["thresholds"]["runwayBreachProbWarnPct"] == 65
    assert notif["thresholds"]["surplusMinPct"] == 20
    assert notif["thresholds"]["surplusMaxHoursToReset"] == 2.0
    assert notif["thresholds"]["contextForecastTurns"] == 3
    assert notif["thresholds"]["reworkRiskWarnScore"] == 70

    pred_cfg = cfg["predictor"]["llmRefiner"]
    assert pred_cfg["enabled"] is False
    assert pred_cfg["provider"] == "ollama"
    assert pred_cfg["apiKeyEnvVar"] == "GEMINI_API_KEY"


def test_extract_simulation_features_scales_s_m_l_xl() -> None:
    f_s = predictor.extract_simulation_features("Corrigir typo no botão salvar.")
    assert f_s["complexity_scale"] == "S"
    assert f_s["recommended_mode"] == "single"

    f_m = predictor.extract_simulation_features(
        "Atualizar endpoint /api/quota em core/queries.py e adicionar validação de payload "
        "com tratamento de erro amigável para o cliente."
    )
    assert f_m["complexity_scale"] == "M"
    assert f_m["recommended_mode"] in ("single", "subagent")
    assert f_m["recommended_mode"] != "swarm"

    f_l = predictor.extract_simulation_features(
        "Implementar novo módulo de relatório em core/queries.py, ui/pulse_app.js e ui/dashboard.html:\n"
        "- Criar agregação semanal\n"
        "- Adicionar tabela comparativa\n"
        "- Persistir filtros em settings.json\n"
        "- Adicionar testes automatizados"
    )
    assert f_l["complexity_scale"] in ("L", "XL")
    assert f_l["recommended_mode"] in ("subagent", "orchestrator")

    f_xl = predictor.extract_simulation_features(
        "Refatoração end-to-end e migração completa de toda a tela e arquitetura completa em "
        "core/db.py, core/queries.py, core/notifications.py, sidecars/hud/main.mjs, ui/pulse_app.js e ui/dashboard.html:\n"
        "1. Migrar schema SQLite e índices\n"
        "2. Criar motor de predição e calibrar priors\n"
        "3. Integrar hooks PreInvocation e Stop\n"
        "4. Atualizar notificações reativas e preditivas\n"
        "5. Expor rotas no sidecar e tools no MCP\n"
        "6. Atualizar todas as abas na UI (aux, hud, dashboard)\n"
        "7. Escrever suíte de testes unitários e E2E\n"
        + ("Detalhes técnicos adicionais sobre contratos de dados e validações. " * 15)
    )
    assert f_xl["complexity_scale"] == "XL"
    assert f_xl["recommended_mode"] in ("orchestrator", "swarm")
    assert len(f_xl["prompt_hash"]) == 12


def test_knn_tfidf_prioritizes_same_repo_and_similar_terms(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    now = _iso(datetime.now(timezone.utc))
    try:
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, repo_name, last_active_at) VALUES (?, ?, ?, ?, ?)",
            ("c-same", "acc-1", "AramTermos", "AramTermos", now),
        )
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, repo_name, last_active_at) VALUES (?, ?, ?, ?, ?)",
            ("c-other", "acc-1", "OutroRepo", "OutroRepo", now),
        )
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, repo_name, last_active_at) VALUES (?, ?, ?, ?, ?)",
            ("c-unrel", "acc-1", "AramTermos", "AramTermos", now),
        )
        # Same terms, same repo
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, started_at, ended_at, duration_sec,
                model_id, tier, usd_equivalent, quota_pct_delta, inference_calls,
                task_category, task_archetype, project_name, prompt_preview
            ) VALUES (?, 1, 'acc-1', ?, ?, 90.0, 'gemini-4-neon-medium', 'T2', 0.45, 3.2, 6,
                      'db_schema', 'code_edit', 'AramTermos', 'Migrar schema SQLite do AramTermos com indices e backfill')
            """,
            ("c-same", now, now),
        )
        # Same terms, different repo
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, started_at, ended_at, duration_sec,
                model_id, tier, usd_equivalent, quota_pct_delta, inference_calls,
                task_category, task_archetype, project_name, prompt_preview
            ) VALUES (?, 1, 'acc-1', ?, ?, 80.0, 'gemini-4-neon-medium', 'T2', 0.40, 2.8, 5,
                      'db_schema', 'code_edit', 'OutroRepo', 'Migrar schema SQLite com indices e backfill')
            """,
            ("c-other", now, now),
        )
        # Unrelated task
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, started_at, ended_at, duration_sec,
                model_id, tier, usd_equivalent, quota_pct_delta, inference_calls,
                task_category, task_archetype, project_name, prompt_preview
            ) VALUES (?, 1, 'acc-1', ?, ?, 30.0, 'gemini-4-hydrogen-low', 'T3', 0.05, 0.4, 2,
                      'ui_frontend', 'code_edit', 'AramTermos', 'Ajustar cor do icone de tema escuro no footer')
            """,
            ("c-unrel", now, now),
        )
        conn.commit()

        neighbors = predictor.find_similar_historical_tasks(
            conn,
            "Migrar schema SQLite do AramTermos e criar indices novos",
            repo_name="AramTermos",
            category="db_schema",
        )
        assert len(neighbors) >= 2
        assert neighbors[0]["conversation_id"] == "c-same"
        assert neighbors[0]["similarity"] > neighbors[1]["similarity"]
    finally:
        conn.close()


def test_simulate_prompt_cold_start_no_snapshots_never_nan(tmp_path: Path) -> None:
    """Review Focus #1: empty DB / no quota_snapshots => graceful priors, confidence <= 0.35, no NaN/Inf."""
    conn = _make_conn(tmp_path)
    matrix = _load_matrix()
    try:
        sim = predictor.simulate_prompt(
            conn,
            matrix,
            prompt_text="Criar novo endpoint REST em core/queries.py para listar previsões",
            account_id="acc-1",
            project_name="agy-pulse",
        )
        _assert_all_finite(sim)
        assert sim["calibrated"] is False
        assert sim["confidence"] <= 0.35
        assert len(sim["models"]) >= 2
        assert len(sim["modes"]) == 4
        # Ensure JSON serialization succeeds with strict allow_nan=False
        json.dumps(sim, allow_nan=False)
    finally:
        conn.close()


def test_simulate_prompt_compares_models_and_modes_with_quota_impact(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    matrix = _load_matrix()
    now = datetime.now(timezone.utc)
    try:
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-1', 'gemini', '5h', 0.40, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(minutes=10)), _iso(now + timedelta(hours=3))),
        )
        conn.commit()

        sim = predictor.simulate_prompt(
            conn,
            matrix,
            prompt_text="Refatorar dashboard UI em ui/pulse_app.js e ui/dashboard.html com novos gráficos",
            account_id="acc-1",
            project_name="agy-pulse",
            context_tokens=45_000,
            current_model_id="gemini-4-neon-high",
        )
        _assert_all_finite(sim)
        assert sim["calibrated"] is True
        gem_models = [m for m in sim["models"] if m["pool"] == "gemini"]
        assert len(gem_models) >= 2
        for m in gem_models:
            assert m["usd_p50"] <= m["usd_p85"] <= m["usd_p95"]
            assert m["remaining_5h_after_p50"] is not None
            assert m["remaining_5h_after_p85"] is not None
            assert m["viability"] in ("safe", "tight", "breach")
        assert sim["kv_breakeven"] is not None
        assert "worth_switching" in sim["kv_breakeven"]
    finally:
        conn.close()


def test_simulate_batch_uses_variance_sum_not_naive_p85_sum(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    matrix = _load_matrix()
    try:
        prompts = [
            "Criar tabela prediction_runs em core/db.py com índices",
            "Implementar core/llm_refiner.py com fallback automático",
            "Criar testes em tests/test_predictor.py e rodar pytest",
        ]
        res = predictor.simulate_batch(conn, matrix, prompts=prompts, account_id="acc-1")
        _assert_all_finite(res)
        assert res["count"] == 3
        totals = res["totals"]
        assert totals["usd_p50"] > 0
        assert totals["usd_p85"] > totals["usd_p50"]
        # Variance sum MUST be strictly less than naive sum of individual P85s for n >= 2
        assert totals["usd_p85"] < totals["naive_usd_p85_sum"]
        assert totals["quota_5h_p85"] < totals["naive_quota_5h_p85_sum"]
    finally:
        conn.close()


def test_llm_refiner_valid_json_and_fallback_on_timeout_or_missing_env(tmp_path: Path) -> None:
    """Review Focus #2: valid JSON works & caches; timeout/HTTP500/missing env gracefully falls back."""
    llm_refiner.clear_refiner_cache()
    conn = _make_conn(tmp_path)
    matrix = _load_matrix()
    try:
        valid_llm_json = json.dumps(
            {
                "category": "db_schema",
                "archetype": "code_edit",
                "complexity_scale": "L",
                "recommended_mode": "orchestrator",
                "estimated_steps": 9,
                "subtasks": ["Criar DDL", "Adicionar índices", "Rodar testes"],
                "confidence": 0.88,
                "rationale": "Migração estrutural de banco com múltiplas etapas.",
            }
        )
        fake_ollama_resp = {"message": {"content": valid_llm_json}}
        cfg_ollama = {
            "enabled": True,
            "provider": "ollama",
            "endpoint": "http://127.0.0.1:11434",
            "model": "qwen2.5:3b",
            "timeoutSec": 2.0,
        }

        with mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(fake_ollama_resp)) as m_open:
            r1 = llm_refiner.refine_prompt_classification(
                "Migrar tabela de usuários", project_name="AramTermos", cfg=cfg_ollama
            )
            assert r1["ok"] is True
            assert r1["cached"] is False
            assert r1["classification"]["category"] == "db_schema"
            assert r1["classification"]["complexity_scale"] == "L"

            # Second identical call hits SHA-256 LRU cache without another HTTP call
            r2 = llm_refiner.refine_prompt_classification(
                "Migrar tabela de usuários", project_name="AramTermos", cfg=cfg_ollama
            )
            assert r2["ok"] is True
            assert r2["cached"] is True
            assert m_open.call_count == 1

        # Timeout fallback via simulate_prompt
        llm_refiner.clear_refiner_cache()
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            sim = predictor.simulate_prompt(
                conn,
                matrix,
                prompt_text="Criar script de backup SQLite",
                account_id="acc-1",
                use_llm_refiner=True,
                settings_cfg={"predictor": {"llmRefiner": cfg_ollama}},
            )
            assert sim["refiner_status"] == "fallback"
            assert "Timeout" in sim["refiner_error"]
            assert sim["classification"]["classifier_mode"] == "local_hybrid"
            assert len(sim["models"]) >= 1

        # Missing GEMINI_API_KEY env var fallback (never raises, never leaks secrets)
        cfg_gemini = {
            "enabled": True,
            "provider": "gemini_api",
            "model": "gemini-2.5-flash",
            "apiKeyEnvVar": "NON_EXISTENT_TEST_KEY_9999",
            "timeoutSec": 2.0,
        }
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("NON_EXISTENT_TEST_KEY_9999", None)
            res_missing = llm_refiner.refine_prompt_classification(
                "Corrigir bug no login", cfg=cfg_gemini
            )
            assert res_missing["ok"] is False
            assert res_missing["fallback"] is True
            assert "NON_EXISTENT_TEST_KEY_9999" in res_missing["error"]

        # Malformed JSON fallback
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_FakeHTTPResponse({"message": {"content": "not valid json at all"}}),
        ):
            res_bad = llm_refiner.refine_prompt_classification("Outro prompt qualquer", cfg=cfg_ollama)
            assert res_bad["ok"] is False
            assert res_bad["fallback"] is True

        # HTTP 500 fallback
        http_err = urllib.error.HTTPError("http://127.0.0.1:11434/api/chat", 500, "Server Error", {}, io.BytesIO(b"err"))
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            res_500 = llm_refiner.refine_prompt_classification("Mais um prompt", cfg=cfg_ollama)
            assert res_500["ok"] is False
            assert res_500["fallback"] is True
            assert "500" in res_500["error"]
    finally:
        conn.close()


def test_quota_forecast_runway_p50_p85_breach_prob_and_weekly_envelope(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    now = datetime.now(timezone.utc)
    try:
        # 5h snapshot at 30% remaining, reset in 3 hours
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-1', 'gemini', '5h', 0.30, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(minutes=20)), _iso(now + timedelta(hours=3))),
        )
        # Weekly snapshot at 15% remaining, reset in 4 days
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-1', 'gemini', 'weekly', 0.15, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(hours=2)), _iso(now + timedelta(days=4))),
        )
        # Heavy recent step spend in last 10 min driving high burn velocity
        for idx in range(4):
            conn.execute(
                """
                INSERT INTO steps_rollup(
                    conversation_id, task_seq, step_index, ts, model_id,
                    input_tokens, output_tokens, context_tokens, step_usd, pool, account_id
                ) VALUES ('c-fast', 1, ?, ?, 'gemini-4-neon-high', 40000, 4000, 120000, 2.50, 'gemini', 'acc-1')
                """,
                (idx + 1, _iso(now - timedelta(minutes=8 - idx * 2))),
            )
        conn.commit()

        fc = predictor.compute_quota_forecast(conn, "acc-1", now_iso=_iso(now))
        _assert_all_finite(fc)
        gem = fc["pools"]["gemini"]
        assert gem["calibrated_5h"] is True
        assert gem["velocity_pct_per_hour_p50"] > 0.0
        assert gem["exhaust_minutes_p50"] is not None
        assert gem["exhaust_minutes_p85"] is not None
        assert gem["exhaust_minutes_p95"] is not None
        assert gem["exhaust_minutes_p95"] <= gem["exhaust_minutes_p85"] <= gem["exhaust_minutes_p50"]
        assert gem["breach_prob_pct"] > 50.0
        assert gem["binding_constraint"] in ("5h", "weekly")
    finally:
        conn.close()


def test_plan_burndown_identifies_exhausting_step_preserving_workspace_isolation(tmp_path: Path) -> None:
    """Review Focus #3: parallel chats from distinct projects sum in pool but stay isolated (no shared orchestrator)."""
    conn = _make_conn(tmp_path)
    now = datetime.now(timezone.utc)
    now_s = _iso(now)
    try:
        # Tight 5h quota: only 4% left on gemini
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-1', 'gemini', '5h', 0.04, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(minutes=5)), _iso(now + timedelta(hours=2))),
        )
        # Two distinct projects running in parallel
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, repo_name, chat_title, last_active_at) VALUES ('c-proj-a', 'acc-1', 'Alpha', 'Alpha', 'Alpha Feature', ?)",
            (now_s,),
        )
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, repo_name, chat_title, last_active_at) VALUES ('c-proj-b', 'acc-1', 'Beta', 'Beta', 'Beta Fix', ?)",
            (now_s,),
        )
        for i, title in enumerate(["Migrar schema DB", "Criar API backend", "Atualizar UI dashboard", "Rodar testes E2E"], start=1):
            conn.execute(
                """
                INSERT INTO checklist_steps(
                    conversation_id, root_task_seq, step_order, title, normalized_title,
                    step_category, status, first_seen_at, last_updated_at
                ) VALUES ('c-proj-a', 1, ?, ?, ?, 'backend_logic', ?, ?, ?)
                """,
                (i, title, title.lower(), "in_progress" if i == 1 else "pending", now_s, now_s),
            )
        for i, title in enumerate(["Investigar bug auth", "Corrigir middleware"], start=1):
            conn.execute(
                """
                INSERT INTO checklist_steps(
                    conversation_id, root_task_seq, step_order, title, normalized_title,
                    step_category, status, first_seen_at, last_updated_at
                ) VALUES ('c-proj-b', 1, ?, ?, ?, 'debug_fix', 'pending', ?, ?)
                """,
                (i, title, title.lower(), now_s, now_s),
            )
        conn.commit()

        fc = predictor.compute_quota_forecast(conn, "acc-1", now_iso=now_s)
        bd = fc["plan_burndown"]
        assert len(bd["active_plans"]) == 2
        assert len(bd["distinct_projects"]) == 2
        # NEVER suggest shared orchestrator across distinct projects
        assert bd["shared_orchestrator_eligible"] is False

        plan_a = next(p for p in bd["active_plans"] if p["conversation_id"] == "c-proj-a")
        plan_b = next(p for p in bd["active_plans"] if p["conversation_id"] == "c-proj-b")
        assert plan_a["exhausts_at_step"] is not None
        assert bd["pool_combined_remaining_pct_p50"]["gemini"] == pytest.approx(
            plan_a["total_remaining_plan_pct_p50"] + plan_b["total_remaining_plan_pct_p50"], abs=0.05
        )
    finally:
        conn.close()


def test_chat_behavior_forecast_compact_turns_and_rework_loop_score(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    matrix = _load_matrix()
    now = _iso(datetime.now(timezone.utc))
    try:
        # Insert 4 turns growing context by 15k per turn (currently 120k -> 2 turns to 150k, 4 turns to 180k)
        # with high inference calls, tool errors, and user corrections => high rework risk
        for seq in range(1, 5):
            ctx_before = 60_000 + (seq - 1) * 15_000
            ctx_after = ctx_before + 15_000
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, started_at, ended_at,
                    model_id, tier, task_archetype, task_category,
                    context_before_tokens, context_after_tokens, context_delta_tokens,
                    inference_calls, tool_calls, tool_error_count,
                    inference_to_tool_ratio, user_correction_flag, usd_equivalent
                ) VALUES ('c-loop', ?, 'acc-1', ?, ?, 'gemini-4-neon-high', 'T1', 'debug', 'debug_fix',
                          ?, ?, 15000, 8, 6, 3, 2.8, ?, 0.65)
                """,
                (seq, now, now, ctx_before, ctx_after, 1 if seq >= 3 else 0),
            )
        conn.commit()

        beh = predictor.compute_chat_behavior_forecast(conn, "c-loop", matrix=matrix)
        _assert_all_finite(beh)
        assert beh["has_data"] is True
        assert beh["current_context_tokens"] == 120_000
        assert beh["avg_growth_per_turn"] == 15_000
        assert beh["turns_to_150k"] == 2
        assert beh["turns_to_180k"] == 4
        assert beh["rework_loop"]["risk_score"] >= 70
        assert beh["rework_loop"]["status"] == "loop_risk"
        assert beh["kv_breakeven"] is not None
    finally:
        conn.close()


def test_pacing_surplus_use_or_lose_and_multiacccount_spillover(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    now = datetime.now(timezone.utc)
    try:
        # acc-1 gemini: 75% remaining with reset in 1.2h and 0 velocity => Use or Lose surplus!
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-1', 'gemini', '5h', 0.75, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(minutes=10)), _iso(now + timedelta(hours=1, minutes=12))),
        )
        # acc-1 claude_gpt: only 10% remaining => pressured
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-1', 'claude_gpt', '5h', 0.10, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(minutes=10)), _iso(now + timedelta(hours=4))),
        )
        # acc-2 claude_gpt: 92% remaining => best spillover target
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-2', 'claude_gpt', '5h', 0.92, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(minutes=5)), _iso(now + timedelta(hours=4))),
        )
        conn.commit()

        fc = predictor.compute_quota_forecast(conn, "acc-1", now_iso=_iso(now))
        cfg = settings.load_settings(tmp_path / "settings.json")
        pacing = predictor.compute_pacing_and_spillover(conn, "acc-1", fc, cfg)
        _assert_all_finite(pacing)

        assert pacing["surplus_by_pool"]["gemini"]["surplus_alert"] is True
        assert pacing["surplus_by_pool"]["gemini"]["projected_remaining_at_reset_p50"] >= 70.0
        assert pacing["spillover"]["needed"] is True
        assert "claude_gpt" in pacing["spillover"]["pressured_pools"]
        assert pacing["spillover"]["recommended_target_account_id"] == "acc-2"
        assert pacing["spillover"]["recommended_target_pool"] == "claude_gpt"
    finally:
        conn.close()


def test_prediction_runs_record_reconcile_and_accuracy_mae_p85(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    try:
        # Record 2 runs (one local_hybrid, one llm_refined) ensuring raw prompt text is NEVER stored
        secret_prompt = "SUPER_SECRET_RAW_PROMPT_TEXT_NEVER_STORE"
        id1 = predictor.record_prediction_run(
            conn,
            {
                "classifier_mode": "local_hybrid",
                "prompt_text": secret_prompt,
                "conversation_id": "c-val-1",
                "task_seq": 1,
                "model_id": "gemini-4-neon-medium",
                "pred_usd_p50": 0.40,
                "pred_usd_p85": 0.60,
                "pred_quota_5h_p50": 3.0,
                "pred_quota_5h_p85": 4.5,
                "confidence": 0.65,
            },
        )
        id2 = predictor.record_prediction_run(
            conn,
            {
                "classifier_mode": "llm_refined",
                "prompt_hash": "abcdef123456",
                "conversation_id": "c-val-2",
                "task_seq": 1,
                "model_id": "gemini-4-neon-medium",
                "pred_usd_p50": 0.50,
                "pred_usd_p85": 0.75,
                "pred_quota_5h_p50": 4.0,
                "pred_quota_5h_p85": 5.0,
                "confidence": 0.80,
            },
        )
        assert id1 > 0 and id2 > 0

        # Verify raw prompt text does not exist anywhere in prediction_runs
        raw_dump = json.dumps([dict(r) for r in conn.execute("SELECT * FROM prediction_runs").fetchall()])
        assert secret_prompt not in raw_dump

        # Reconcile both runs: run 1 within P85 (3.8 <= 4.5), run 2 outside P85 (6.0 > 5.0)
        ok1 = predictor.reconcile_prediction_run(
            conn,
            conversation_id="c-val-1",
            task_seq=1,
            actual_usd=0.45,
            actual_quota_5h_pct=3.8,
            actual_steps=6,
            actual_duration_sec=88.0,
        )
        ok2 = predictor.reconcile_prediction_run(
            conn,
            conversation_id="c-val-2",
            task_seq=1,
            actual_usd=0.80,
            actual_quota_5h_pct=6.0,
            actual_steps=9,
            actual_duration_sec=130.0,
        )
        assert ok1 is True and ok2 is True

        acc = predictor.compute_prediction_accuracy(conn, days=30)
        assert acc["resolved_count"] == 2
        assert acc["mae_quota_5h_pp"] == pytest.approx((0.8 + 2.0) / 2.0, abs=0.05)
        assert acc["p85_coverage_pct"] == pytest.approx(50.0, abs=0.1)
        assert "local_hybrid" in acc["by_classifier_mode"]
        assert "llm_refined" in acc["by_classifier_mode"]
        assert len(acc["recent_runs"]) == 2
    finally:
        conn.close()


def test_simulate_concurrency_what_if_and_project_profiles(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    matrix = _load_matrix()
    now = datetime.now(timezone.utc)
    now_s = _iso(now)
    try:
        conn.execute(
            """
            INSERT INTO quota_snapshots(ts, account_id, pool, window_type, remaining_fraction, reset_time, source)
            VALUES (?, 'acc-1', 'gemini', '5h', 0.35, ?, 'manual_calibration')
            """,
            (_iso(now - timedelta(minutes=10)), _iso(now + timedelta(hours=3))),
        )
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, repo_name, last_active_at) VALUES ('c-prof', 'acc-1', 'agy-pulse', ?)",
            (now_s,),
        )
        for seq, tier, usd in [(1, "T2", 0.50), (2, "T3", 0.15)]:
            conn.execute(
                """
                INSERT INTO tasks(
                    conversation_id, task_seq, account_id, started_at, ended_at,
                    model_id, tier, task_category, usd_equivalent, quota_pct_delta, inference_calls
                ) VALUES ('c-prof', ?, 'acc-1', ?, ?, 'gemini-4-neon-medium', ?, 'backend_logic', ?, 2.5, 5)
                """,
                (seq, now_s, now_s, tier, usd),
            )
        conn.commit()

        wi = predictor.simulate_concurrency_what_if(
            conn,
            matrix,
            account_id="acc-1",
            hypothetical_chats=[{"pool": "gemini", "tier": "T1", "count": 2}],
        )
        _assert_all_finite(wi)
        gem = wi["pools"]["gemini"]
        assert gem["added_chats"] == 2
        assert gem["projected_velocity_p50"] > gem["baseline_velocity_p50"]
        assert gem["projected_breach_prob_pct"] >= gem["baseline_breach_prob_pct"]

        profiles = predictor.compute_project_cost_profiles(conn, account_id="acc-1")
        assert len(profiles) == 1
        assert profiles[0]["repo_name"] == "agy-pulse"
        assert profiles[0]["t2_vs_t3"]["t3_savings_pct"] == pytest.approx(70.0, abs=0.5)
    finally:
        conn.close()


def test_llm_refiner_connection_and_batch_labels(tmp_path: Path) -> None:
    llm_refiner.clear_refiner_cache()
    conn = _make_conn(tmp_path)
    now_s = _iso(datetime.now(timezone.utc))
    try:
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, repo_name, last_active_at) VALUES ('c-b1', 'acc-1', 'agy-pulse', ?)",
            (now_s,),
        )
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, started_at, ended_at,
                model_id, tier, task_category, prompt_preview
            ) VALUES ('c-b1', 1, 'acc-1', ?, ?, 'gemini-4-neon-medium', 'T2', 'backend_logic', 'Migrar tabela SQLite de previsoes')
            """,
            (now_s, now_s),
        )
        conn.commit()

        cfg = {
            "enabled": True,
            "provider": "ollama",
            "endpoint": "http://127.0.0.1:11434",
            "model": "qwen2.5:3b",
            "timeoutSec": 2.0,
        }
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_FakeHTTPResponse({"models": [{"name": "qwen2.5:3b"}]}),
        ):
            ping = llm_refiner.test_refiner_connection(cfg)
            assert ping["ok"] is True
            assert ping["model_available"] is True

        batch_json = json.dumps(
            {
                "category": "db_schema",
                "archetype": "code_edit",
                "complexity_scale": "M",
                "recommended_mode": "single",
                "estimated_steps": 4,
                "subtasks": ["Criar DDL"],
                "confidence": 0.85,
                "rationale": "Alteração de schema SQLite.",
            }
        )
        with mock.patch(
            "urllib.request.urlopen",
            return_value=_FakeHTTPResponse({"message": {"content": batch_json}}),
        ):
            res = llm_refiner.refine_recent_tasks_batch(conn, cfg, limit=5)
            assert res["ok"] is True
            assert res["refined"] == 1
            row = conn.execute(
                "SELECT refined_category, complexity_scale FROM task_refined_labels WHERE conversation_id='c-b1' AND task_seq=1"
            ).fetchone()
            assert row is not None
            assert row["refined_category"] == "db_schema"
            assert row["complexity_scale"] == "M"
    finally:
        conn.close()


def test_stop_hook_reconciles_prediction_run_with_real_steps_duration_and_model_quota(
    tmp_path: Path,
) -> None:
    import os
    from hooks import collect

    db_path = tmp_path / "t.db"
    sp_path = tmp_path / "s.json"
    db.init_db(db_path)
    tr = tmp_path / "transcript.jsonl"
    events = [
        {
            "step_index": 0,
            "type": "USER_INPUT",
            "content": "Fix bug in core/quota.py",
            "created_at": "2026-12-06T10:00:00Z",
        },
        {
            "step_index": 1,
            "type": "PLANNER_RESPONSE",
            "model": "gemini-4-neon-low",
            "input_tokens": 5000,
            "cache_read_tokens": 10000,
            "output_tokens": 500,
            "created_at": "2026-12-06T10:00:10Z",
        },
    ]
    tr.write_text("\n".join(json.dumps(e) for e in events) + "\n", encoding="utf-8")

    with mock.patch.dict(
        os.environ,
        {"AGY_PULSE_DB": str(db_path), "AGY_PULSE_SETTINGS": str(sp_path)},
        clear=False,
    ):
        collect._handle_event(
            {
                "hookEventName": "PreInvocation",
                "conversationId": "conv-pred-rec",
                "lastUserInput": "Fix bug in core/quota.py",
                "modelName": "gemini-4-neon-low",
                "cwd": str(tmp_path),
            }
        )
        collect._handle_event(
            {
                "hookEventName": "PostInvocation",
                "conversationId": "conv-pred-rec",
                "transcriptPath": str(tr),
                "modelName": "gemini-4-neon-low",
                "cwd": str(tmp_path),
            }
        )
        # Stop with 0 new events after PostInvocation
        collect._handle_event(
            {
                "hookEventName": "Stop",
                "conversationId": "conv-pred-rec",
                "transcriptPath": str(tr),
                "modelName": "gemini-4-neon-low",
                "cwd": str(tmp_path),
            }
        )

    conn = db.connect(db_path)
    try:
        row = conn.execute(
            "SELECT actual_steps, actual_usd, actual_quota_5h_pct, actual_duration_sec, resolved_at "
            "FROM prediction_runs WHERE conversation_id = 'conv-pred-rec' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        assert row is not None
        assert row["resolved_at"] is not None
        assert int(row["actual_steps"] or 0) > 0
        assert float(row["actual_usd"] or 0.0) > 0.0
        assert float(row["actual_quota_5h_pct"] or 0.0) > 0.0
        assert float(row["actual_duration_sec"] if row["actual_duration_sec"] is not None else -1.0) >= 0.0
    finally:
        conn.close()


def test_model_success_posterior_reads_all_bucket_for_task_category(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    try:
        conn.execute(
            """
            INSERT INTO bandit_hierarchy_state(
                scope_level, scope_key, context_bucket, tier, model_id,
                alpha, beta, ewma_cost_usd, n_samples, updated_at
            ) VALUES (
                'task_category', 'backend_logic', 'all', 'T2', 'gemini-4-neon-low',
                19.0, 2.0, 0.25, 20, '2026-12-06T12:00:00Z'
            )
            """
        )
        conn.commit()
        matrix = pricing.load_matrix()
        sim = predictor.simulate_prompt(
            conn=conn,
            matrix=matrix,
            prompt_text="Refatorar endpoint de API backend e regras de negócio",
            account_id="acc-1",
            context_tokens=50_000,
        )
        row = next(m for m in sim["models"] if m["model_id"] == "gemini-4-neon-low")
        # 19 / (19 + 2) = 90.5% (not fixed tier prior 86.0%)
        assert abs(float(row["predicted_success_pct"]) - 90.5) <= 0.5
    finally:
        conn.close()


def test_simulate_and_burndown_pass_model_id_to_quota_deltas(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    try:
        matrix = pricing.load_matrix()
        seen_model_ids: list[str | None] = []
        orig_fn = predictor.quota.estimate_task_quota_deltas

        def _spy(*args, **kwargs):
            seen_model_ids.append(kwargs.get("model_id"))
            return orig_fn(*args, **kwargs)

        with mock.patch.object(predictor.quota, "estimate_task_quota_deltas", side_effect=_spy):
            predictor.simulate_prompt(
                conn=conn,
                matrix=matrix,
                prompt_text="Implementar endpoint REST de faturamento",
                account_id="acc-1",
                context_tokens=40_000,
            )
        assert any(mid is not None and len(str(mid)) > 0 for mid in seen_model_ids)
        assert all(mid is not None for mid in seen_model_ids)
    finally:
        conn.close()


def test_llm_refiner_openai_compatible_does_not_duplicate_v1() -> None:
    seen_urls: list[str] = []

    def _fake_urlopen(req, timeout=6.0):
        seen_urls.append(req.full_url)
        if req.full_url.endswith("/models"):
            return _FakeHTTPResponse({"data": [{"id": "local-llm"}]})
        return _FakeHTTPResponse(
            {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "category": "backend_logic",
                                    "archetype": "code_edit",
                                    "complexity_scale": "M",
                                    "recommended_mode": "single",
                                    "estimated_steps": 3,
                                    "subtasks": [],
                                    "confidence": 0.9,
                                    "rationale": "ok",
                                }
                            )
                        }
                    }
                ]
            }
        )

    cfg = {
        "enabled": True,
        "provider": "openai_compatible",
        "endpoint": "http://127.0.0.1:8080/v1",
        "model": "local-llm",
        "timeoutSec": 2.0,
    }
    with mock.patch("urllib.request.urlopen", side_effect=_fake_urlopen):
        res_test = llm_refiner.test_refiner_connection(cfg)
        res_ref = llm_refiner.refine_prompt_classification("Criar endpoint REST", cfg=cfg)
    assert res_test["ok"] is True
    assert res_ref["ok"] is True
    assert "http://127.0.0.1:8080/v1/models" in seen_urls
    assert "http://127.0.0.1:8080/v1/chat/completions" in seen_urls
    assert not any("/v1/v1/" in u for u in seen_urls)


def test_chat_behavior_forecast_passes_estimated_rec_unit_usd_to_breakeven(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    try:
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, repo_name, chat_title, last_active_at) "
            "VALUES ('c-be', 'acc-1', 'Proj', 'Repo', 'Overhaul UI', '2026-12-06T12:00:00Z')"
        )
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                task_category, input_tokens, cache_read_tokens, output_tokens,
                context_after_tokens, inference_calls, usd_equivalent, started_at, ended_at
            ) VALUES (
                'c-be', 1, 'acc-1', 'gemini-4-neon-high', 'T1', 'code_edit',
                'ui_frontend', 10000, 40000, 2000,
                52000, 2, 0.50, '2026-12-06T12:00:00Z', '2026-12-06T12:01:00Z'
            )
            """
        )
        conn.commit()
        matrix = pricing.load_matrix()
        captured_args: list[tuple] = []
        orig_be = predictor.intent.compute_kv_cache_breakeven

        def _spy_be(*args, **kwargs):
            captured_args.append(args)
            return orig_be(*args, **kwargs)

        with mock.patch.object(predictor.intent, "compute_kv_cache_breakeven", side_effect=_spy_be):
            fc = predictor.compute_chat_behavior_forecast(conn, "c-be", matrix=matrix)
        assert fc["title"] == "Overhaul UI"
        assert captured_args, "expected compute_kv_cache_breakeven to be called"
        # 5th positional arg is rec_unit_usd — must be > 0.0
        assert float(captured_args[0][4]) > 0.0
    finally:
        conn.close()


def test_active_plans_burndown_passes_model_id_to_quota_estimator(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    now_dt = datetime.now(timezone.utc)
    now_iso = _iso(now_dt)
    try:
        conn.execute(
            "INSERT INTO sessions(conversation_id, account_id, project_name, repo_name, chat_title, last_active_at) "
            "VALUES ('c-plan', 'acc-1', 'Proj', 'Repo', 'Plano Burndown', ?)",
            (now_iso,),
        )
        conn.execute(
            """
            INSERT INTO tasks(
                conversation_id, task_seq, account_id, model_id, tier, task_archetype,
                task_category, usd_equivalent, started_at, ended_at
            ) VALUES (
                'c-plan', 1, 'acc-1', 'gemini-4-neon-high', 'T1', 'code_edit',
                'backend_logic', 0.40, ?, ?
            )
            """,
            (now_iso, now_iso),
        )
        conn.execute(
            """
            INSERT INTO checklist_steps(
                conversation_id, root_task_seq, step_order, title, normalized_title,
                step_category, status, first_seen_at, last_updated_at
            ) VALUES (
                'c-plan', 1, 1, 'Implementar cache WAL', 'implementar cache wal',
                'backend_logic', 'in_progress', ?, ?
            )
            """,
            (now_iso, now_iso),
        )
        conn.commit()
        seen_model_ids: list[object] = []
        orig_est = predictor.quota.estimate_task_quota_deltas

        def _spy_est(*args, **kwargs):
            seen_model_ids.append(kwargs.get("model_id"))
            return orig_est(*args, **kwargs)

        with mock.patch.object(predictor.quota, "estimate_task_quota_deltas", side_effect=_spy_est):
            out = predictor._compute_active_plans_burndown(conn, "acc-1", {}, now_dt)
        assert len(out["active_plans"]) == 1
        assert "gemini-4-neon-high" in seen_model_ids
    finally:
        conn.close()


def test_predictor_horizon_cliff_penalizes_hydrogen_on_plan_and_high_context(tmp_path: Path) -> None:
    conn = _make_conn(tmp_path)
    try:
        bounded = predictor._model_success_posterior(
            conn,
            category="backend_logic",
            context_bucket="mid",
            model_id="gemini-4-hydrogen-high",
            tier="T2",
            scale="M",
            effort="high",
            estimated_steps=4.0,
            context_tokens=45_000,
        )
        cliff = predictor._model_success_posterior(
            conn,
            category="plan_design",
            context_bucket="high",
            model_id="gemini-4-hydrogen-high",
            tier="T2",
            scale="L",
            effort="high",
            estimated_steps=10.0,
            context_tokens=120_000,
        )
        neon_cliff = predictor._model_success_posterior(
            conn,
            category="plan_design",
            context_bucket="high",
            model_id="gemini-4-neon-high",
            tier="T1",
            scale="L",
            effort="high",
            estimated_steps=10.0,
            context_tokens=120_000,
        )
        assert bounded - cliff >= 10.0
        assert neon_cliff > cliff + 10.0
    finally:
        conn.close()



