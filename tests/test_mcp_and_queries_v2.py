from __future__ import annotations

import importlib.util
from pathlib import Path

from core import db

_SERVER_PATH = Path(__file__).resolve().parent.parent / "mcp" / "server.py"


def _load_server():
    spec = importlib.util.spec_from_file_location("agy_pulse_mcp_server_v2", _SERVER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_mcp_get_diagnostics_topics_and_enriched_tools(tmp_path: Path):
    server = _load_server()
    db_p = tmp_path / "t.db"
    set_p = tmp_path / "settings.json"
    db.init_db(db_p)

    res = server.get_diagnostics(topic="summary", days=30, db_path=db_p, settings_path=set_p)
    assert "waste_anatomy" in res
    assert "drift" in res
    assert "schedule" in res

    waste_only = server.get_diagnostics(topic="waste", days=30, db_path=db_p, settings_path=set_p)
    assert "slices" in waste_only

    q = server.get_quota_forecast(db_path=db_p, settings_path=set_p)
    assert "account_rotation" in q
    assert "drift_summary" in q

    sn = server.app_snooze_chat(conversation_id="conv-1", snooze=True, settings_path=set_p)
    assert sn["ok"] is True
    assert sn["snoozed"] is True

    app_diag = server.app_get_diagnostics(days=30, db_path=db_p, settings_path=set_p)
    assert "waste_anatomy" in app_diag

    app_sch = server.app_get_account_schedule(db_path=db_p, settings_path=set_p)
    assert "recommended_account_id" in app_sch
