import importlib.util
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

_SERVER_PATH = Path(__file__).resolve().parent.parent / "mcp" / "server.py"


def _load_server_module():
    if not _SERVER_PATH.exists():
        raise FileNotFoundError(f"MCP server module not found: {_SERVER_PATH}")
    spec = importlib.util.spec_from_file_location("agy_pulse_mcp_server", _SERVER_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestMcpServer(unittest.TestCase):
    def setUp(self) -> None:
        self.srv = _load_server_module()
        self.tmpdir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.tmpdir.name) / "telemetry.db"
        self.settings_path = Path(self.tmpdir.name) / "settings.json"

    def tearDown(self) -> None:
        self.tmpdir.cleanup()

    def test_open_dashboard_declares_only_global_entrypoint(self) -> None:
        meta = self.srv.TOOL_SPECS["open_dashboard"]["meta"]
        self.assertEqual(meta["ui"]["resourceUri"], "ui://agy-pulse/dashboard.html")
        entrypoints = meta["com.google.antigravity/ui"]["entrypoints"]
        types = [ep["type"] for ep in entrypoints]
        self.assertEqual(types, ["global"])
        self.assertNotIn("aux_pane", types)

        # Must handle empty input {} and stay well below 1 MiB
        result = self.srv.open_dashboard(
            db_path=self.db_path, settings_path=self.settings_path
        )
        encoded = json.dumps(result).encode("utf-8")
        self.assertLess(len(encoded), 1024 * 1024)
        self.assertIn("summary", result)

    def test_all_app_tools_declare_app_only_visibility(self) -> None:
        app_tools = [name for name in self.srv.TOOL_SPECS if name.startswith("app_")]
        expected = {
            "app_get_dashboard",
            "app_switch_account",
            "app_upsert_account",
            "app_calibrate_quota",
            "app_update_settings",
            "app_toggle_popup",
            "app_start_model_refresh",
        }
        self.assertTrue(expected.issubset(set(app_tools)))
        for name in app_tools:
            meta = self.srv.TOOL_SPECS[name]["meta"]
            self.assertEqual(
                meta.get("ui", {}).get("visibility"),
                ["app"],
                f"{name} must be app-only",
            )

    def test_app_get_dashboard_returns_complete_structured_json(self) -> None:
        data = self.srv.app_get_dashboard(
            db_path=self.db_path, settings_path=self.settings_path
        )
        for key in (
            "kpis",
            "timeline",
            "accounts",
            "autonomy",
            "archetype_matrix",
            "model_matrix_health",
            "settings",
        ):
            self.assertIn(key, data, f"missing key: {key}")

    def test_app_start_model_refresh_never_auto_spawns_chat(self) -> None:
        with mock.patch.dict(
            os.environ,
            {"ANTIGRAVITY_LS_ADDRESS": "127.0.0.1:9999", "ANTIGRAVITY_CSRF_TOKEN": "tok"},
            clear=False,
        ):
            res = self.srv.app_start_model_refresh()
        self.assertFalse(res.get("started"))
        self.assertEqual(res.get("reason"), "manual_trigger_only")
        self.assertIn("fallbackPrompt", res)
        self.assertIn("refresh-models-protocol.md", str(res["fallbackPrompt"]))

    def test_get_recommendation_returns_deterministic_matrix_model(self) -> None:
        rec = self.srv.get_recommendation(task_archetype="plan", tier="T1")
        self.assertEqual(rec["source"], "model-matrix")
        self.assertEqual(rec["tier"], "T1")
        self.assertTrue(rec["recommended_model"])

    def test_app_get_sync_version_changes_after_settings_mutation(self) -> None:
        v1 = self.srv.app_get_sync_version(db_path=self.db_path, settings_path=self.settings_path)["version"]
        self.srv.app_update_settings(
            patch={"inlineFooterMode": "always"},
            settings_path=self.settings_path,
        )
        v2 = self.srv.app_get_sync_version(db_path=self.db_path, settings_path=self.settings_path)["version"]
        self.assertNotEqual(v1, v2)


if __name__ == "__main__":
    unittest.main()
