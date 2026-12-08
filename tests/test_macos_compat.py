from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from core import settings

ROOT = Path(__file__).resolve().parent.parent


def test_hud_popup_imports_cleanly_when_not_win32() -> None:
    code = (
        "import ctypes, sys\n"
        "sys.platform = 'darwin'\n"
        "sys.modules['ctypes.wintypes'] = None\n"
        "if hasattr(ctypes, 'windll'):\n"
        "    delattr(ctypes, 'windll')\n"
        f"sys.path.insert(0, r'{ROOT / 'sidecars' / 'hud'}')\n"
        "import hud_popup\n"
        "assert hud_popup.normalize_popup_mode('compact') == 'compact'\n"
        "w, h = hud_popup.size_for_mode('compact')\n"
        "assert w > 0 and h > 0\n"
        "print('HUD_OK')\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    assert "HUD_OK" in proc.stdout


def test_run_python_mjs_executes_script_and_forwards_exit_code() -> None:
    launcher = ROOT / "scripts" / "run_python.mjs"
    assert launcher.exists(), "scripts/run_python.mjs must exist"
    proc = subprocess.run(
        ["node", str(launcher), "-c", "print('ok')"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "ok"

    proc_fail = subprocess.run(
        ["node", str(launcher), "-c", "import sys; sys.exit(7)"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_fail.returncode == 7


def test_hooks_and_mcp_config_use_cross_platform_launcher() -> None:
    hooks_text = (ROOT / "hooks.json").read_text(encoding="utf-8")
    mcp_text = (ROOT / "mcp_config.json").read_text(encoding="utf-8")
    assert "run_python.mjs" in hooks_text
    assert "run_python.mjs" in mcp_text

    hooks_data = json.loads(hooks_text)
    raw_cmds: list[str] = []

    def _collect_cmds(obj: object) -> None:
        if isinstance(obj, dict):
            if isinstance(obj.get("command"), str):
                raw_cmds.append(obj["command"])
            for v in obj.values():
                _collect_cmds(v)
        elif isinstance(obj, list):
            for item in obj:
                _collect_cmds(item)

    _collect_cmds(hooks_data)
    assert raw_cmds, "hooks.json must contain hook commands"
    for cmd in raw_cmds:
        assert "run_python.mjs" in cmd
        assert not cmd.strip().startswith("python")

    mcp_data = json.loads(mcp_text)
    servers = mcp_data.get("mcpServers") or {}
    assert servers, "mcp_config.json must define mcpServers"
    for cfg in servers.values():
        assert cfg.get("command") == "node"
        args = cfg.get("args") or []
        assert any("run_python.mjs" in str(a) for a in args)


def test_install_sh_and_uninstall_sh_exist_with_lf_line_endings() -> None:
    for name in ("install.sh", "uninstall.sh"):
        p = ROOT / "scripts" / name
        assert p.exists(), f"scripts/{name} must exist"
        raw = p.read_bytes()
        assert b"\r\n" not in raw, f"scripts/{name} must use LF line endings, not CRLF"
        assert raw.startswith(b"#!/usr/bin/env bash\n"), f"scripts/{name} must start with #!/usr/bin/env bash"


def test_macos_keychain_protect_unprotect_and_fallback() -> None:
    store: dict[str, str] = {}

    def fake_run(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        if "add-generic-password" in cmd:
            idx = cmd.index("-w")
            store["secret"] = cmd[idx + 1]
            return subprocess.CompletedProcess(cmd, 0, "", "")
        if "find-generic-password" in cmd:
            if "secret" in store:
                return subprocess.CompletedProcess(cmd, 0, store["secret"] + "\n", "")
            return subprocess.CompletedProcess(cmd, 44, "", "not found")
        if "delete-generic-password" in cmd:
            store.pop("secret", None)
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 1, "", "unknown")

    with mock.patch.object(sys, "platform", "darwin"), mock.patch("subprocess.run", side_effect=fake_run):
        protected = settings.protect_secret("sk-test-123")
        assert protected == "keychain:agy-pulse-llm-refiner"
        assert "sk-test-123" not in protected
        assert settings.unprotect_secret(protected) == "sk-test-123"

    # Fallback to obf1: when /usr/bin/security fails
    with mock.patch.object(sys, "platform", "darwin"), mock.patch(
        "subprocess.run", side_effect=OSError("security unavailable")
    ):
        fallback = settings.protect_secret("sk-fallback-456")
        assert fallback.startswith("obf1:")
        assert settings.unprotect_secret(fallback) == "sk-fallback-456"
