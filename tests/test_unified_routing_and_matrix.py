from __future__ import annotations

import json
from pathlib import Path

from core import paths, pricing


def test_user_matrix_precedence_and_corrupt_fallback(tmp_path: Path, monkeypatch) -> None:
    user_path = tmp_path / "model-matrix.user.json"
    monkeypatch.setenv("AGY_PULSE_USER_MATRIX", str(user_path))
    bundled = pricing.load_matrix()
    assert bundled.get("_matrix_source") == "bundled"

    # 1. Newer user override wins
    newer = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    newer["last_verified"] = "2099-01-01"
    # Validation must reject >2 days in future
    ok_future, errs_future, _ = pricing.validate_model_matrix(newer)
    assert not ok_future and any("future" in e.lower() for e in errs_future)

    newer["last_verified"] = bundled["last_verified"]
    res = pricing.save_user_matrix(newer, markdown_summary="# Custom Matrix")
    assert res["ok"] is True
    assert res["source"] == "user_override"
    loaded = pricing.load_matrix()
    assert loaded.get("_matrix_source") == "user_override"
    assert pricing.check_matrix_health(loaded)["source"] == "user_override"

    # 2. Older user override yields to newer bundled release
    older = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    older["last_verified"] = "2020-01-01"
    user_path.write_text(json.dumps(older), encoding="utf-8")
    loaded_old = pricing.load_matrix()
    assert loaded_old.get("_matrix_source") == "bundled"
    assert loaded_old.get("_user_override_older") is True

    # 3. Corrupt user JSON falls back cleanly without raising
    user_path.write_text("{corrupt json", encoding="utf-8")
    loaded_corrupt = pricing.load_matrix()
    assert loaded_corrupt.get("_matrix_source") == "bundled"

    # 4. Reset removes override and sync stamp changes
    pricing.save_user_matrix(newer)
    stamp_before = paths.get_sync_stamp(tmp_path / "t.db", tmp_path / "s.json")["version"]
    rst = pricing.reset_user_matrix()
    assert rst["ok"] is True and rst["source"] == "bundled"
    assert not user_path.exists()
    stamp_after = paths.get_sync_stamp(tmp_path / "t.db", tmp_path / "s.json")["version"]
    assert stamp_before != stamp_after


def test_validate_model_matrix_rejects_sunset_or_dominated_primary() -> None:
    bundled = pricing.load_matrix()
    bad = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    bad["tiers"]["T2"]["primary"] = "gemini-4-hydrogen-medium"  # pareto_dominated
    ok, errs, _ = pricing.validate_model_matrix(bad)
    assert not ok and any("pareto_dominated" in e for e in errs)

    bad2 = json.loads(json.dumps({k: v for k, v in bundled.items() if not str(k).startswith("_")}))
    bad2["tiers"]["T1"]["primary"] = "gemini-4-argon-high"  # sunset
    ok2, errs2, _ = pricing.validate_model_matrix(bad2)
    assert not ok2 and any("active" in e for e in errs2)
