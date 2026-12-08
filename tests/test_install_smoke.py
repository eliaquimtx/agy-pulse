import json
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ALLOWED_PLUGIN_FIELDS = {
    "name",
    "displayName",
    "description",
    "version",
    "logo",
    "author",
    "suggestedPrompts",
    "homepage",
    "repository",
    "license",
    "keywords",
    "category",
}


class TestInstallAndManifestSmoke(unittest.TestCase):
    def test_plugin_manifest_schema(self) -> None:
        manifest_path = ROOT / "plugin.json"
        self.assertTrue(manifest_path.is_file(), "plugin.json must exist")
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        unknown = set(data.keys()) - ALLOWED_PLUGIN_FIELDS
        self.assertEqual(unknown, set(), f"Unexpected top-level fields in plugin.json: {unknown}")
        self.assertEqual(data.get("name"), "agy-pulse")
        self.assertTrue(data.get("displayName"))
        self.assertTrue(data.get("version"))
        logo_path = ROOT / data["logo"]
        self.assertTrue(logo_path.is_file(), f"Logo file missing: {logo_path}")

    def test_hooks_manifest_schema(self) -> None:
        hooks_path = ROOT / "hooks.json"
        self.assertTrue(hooks_path.is_file(), "hooks.json must exist")
        data = json.loads(hooks_path.read_text(encoding="utf-8"))
        # Antigravity hooks.json top-level key is a named hook object, and
        # SessionStart/PreInvocation/PostInvocation/Stop are flat handler arrays.
        self.assertIn("agy-pulse-telemetry", data)
        hooks = data["agy-pulse-telemetry"]
        expected_events = {"PreInvocation", "PostInvocation", "Stop"}
        self.assertEqual(set(hooks.keys()), expected_events)
        self.assertTrue((ROOT / "hooks" / "collect.py").is_file())
        for event, handlers in hooks.items():
            self.assertIsInstance(handlers, list, f"{event} must be a flat list of handlers")
            self.assertGreaterEqual(len(handlers), 1, f"{event} must have at least one handler")
            for h in handlers:
                self.assertNotIn("matcher", h, f"{event} must be flat (no matcher wrapper)")
                self.assertEqual(h.get("type"), "command")
                self.assertIn("hooks/collect.py", h.get("command", ""))
                self.assertLessEqual(h.get("timeout", 99), 5)

    def test_mcp_config_schema(self) -> None:
        cfg_path = ROOT / "mcp_config.json"
        self.assertTrue(cfg_path.is_file(), "mcp_config.json must exist")
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        srv = data.get("mcpServers", {}).get("telemetry", {})
        self.assertEqual(srv.get("command"), "node")
        self.assertEqual(
            srv.get("args"),
            ["${PLUGIN_ROOT}/scripts/run_python.mjs", "${PLUGIN_ROOT}/mcp/server.py"],
        )
        self.assertTrue((ROOT / "mcp" / "server.py").is_file())

    def test_sidecar_is_sole_aux_pane_owner(self) -> None:
        sidecar_path = ROOT / "sidecars" / "hud" / "sidecar.json"
        self.assertTrue(sidecar_path.is_file(), "sidecars/hud/sidecar.json must exist")
        data = json.loads(sidecar_path.read_text(encoding="utf-8"))
        views = data.get("ui_config", {}).get("views", [])
        entrypoints = [v.get("entrypoint") for v in views]
        self.assertIn("SIDECAR_UI_ENTRYPOINT_AUX_PANE", entrypoints)
        self.assertTrue(any(v.get("path") == "/aux" for v in views))

        mcp_src = (ROOT / "mcp" / "server.py").read_text(encoding="utf-8")
        self.assertNotIn('"aux_pane"', mcp_src)
        self.assertNotIn("'aux_pane'", mcp_src)

    def test_install_ps1_dry_run_and_guardrails(self) -> None:
        install_ps1 = ROOT / "scripts" / "install.ps1"
        uninstall_ps1 = ROOT / "scripts" / "uninstall.ps1"
        self.assertTrue(install_ps1.is_file(), "scripts/install.ps1 must exist")
        self.assertTrue(uninstall_ps1.is_file(), "scripts/uninstall.ps1 must exist")

        install_text = install_ps1.read_text(encoding="utf-8")
        self.assertNotRegex(
            install_text,
            r"(?<![A-Za-z0-9_])config\.json",
            "install.ps1 must never touch Antigravity's config.json",
        )
        self.assertNotIn("desktop-context", install_text, "install.ps1 must never touch desktop-context")
        self.assertIn(".venv", install_text)
        self.assertIn("Junction", install_text)

        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "agy-pulse-link"
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(install_ps1),
                    "-DryRun",
                    "-TargetDir",
                    str(target),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"install.ps1 -DryRun failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )
            self.assertFalse(target.exists(), "-DryRun must not create the junction")

    def test_uninstall_ps1_dry_run(self) -> None:
        uninstall_ps1 = ROOT / "scripts" / "uninstall.ps1"
        self.assertTrue(uninstall_ps1.is_file(), "scripts/uninstall.ps1 must exist")
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "agy-pulse-link"
            proc = subprocess.run(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(uninstall_ps1),
                    "-DryRun",
                    "-TargetDir",
                    str(target),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"uninstall.ps1 -DryRun failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
            )

    def test_readme_documents_required_workflows(self) -> None:
        readme_path = ROOT / "README.md"
        self.assertTrue(readme_path.is_file(), "README.md must exist")
        text = readme_path.read_text(encoding="utf-8")
        for needle in (
            "install.ps1",
            "uninstall.ps1",
            "inlineFooterMode",
            "globalHotkey",
            "statusLine",
            "customization://agy-pulse",
            "model-cost-router",
            "brainstorming",
            "writing-plans",
            "get_planning_context",
        ):
            self.assertIn(needle, text, f"README.md must document '{needle}'")
        self.assertNotIn("customization://desktop-context", text)


if __name__ == "__main__":
    unittest.main()
