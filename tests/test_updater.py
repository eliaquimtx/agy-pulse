from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from core import updater


def _make_zip_bytes(entries: dict[str, str | bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_parse_semver_and_update_available(tmp_path: Path) -> None:
    assert updater.parse_semver("v1.2.0") == (1, 2, 0)
    assert updater.parse_semver("1.0.0") == (1, 0, 0)
    assert updater.parse_semver("v1.2.0-beta.1") == (1, 2, 0)
    assert updater.parse_semver("v1.2.0") > updater.parse_semver("1.0.0")

    plugin_root = tmp_path / "plugin"
    plugin_root.mkdir()
    (plugin_root / "plugin.json").write_text(
        json.dumps({"name": "agy-pulse", "version": "1.0.0", "repository": "eliaquimtx/agy-pulse"}),
        encoding="utf-8",
    )
    state_path = tmp_path / "update_state.json"

    def fetcher_newer(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
        return {
            "tag_name": "v1.2.0",
            "html_url": "https://github.com/eliaquimtx/agy-pulse/releases/tag/v1.2.0",
            "zipball_url": "https://api.github.com/repos/eliaquimtx/agy-pulse/zipball/v1.2.0",
            "body": "OTA release notes",
            "published_at": "2026-12-08T00:00:00Z",
        }

    res = updater.get_update_status(
        force=True,
        plugin_root=plugin_root,
        state_path=state_path,
        fetcher=fetcher_newer,
    )
    assert res["ok"] is True
    assert res["current_version"] == "1.0.0"
    assert res["latest_version"] == "1.2.0"
    assert res["update_available"] is True
    assert res["release_notes"] == "OTA release notes"

    def fetcher_same(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
        return {
            "tag_name": "v1.0.0",
            "html_url": "https://github.com/eliaquimtx/agy-pulse/releases/tag/v1.0.0",
            "zipball_url": "https://api.github.com/repos/eliaquimtx/agy-pulse/zipball/v1.0.0",
            "body": "Initial release",
        }

    res_same = updater.get_update_status(
        force=True,
        plugin_root=plugin_root,
        state_path=state_path,
        fetcher=fetcher_same,
    )
    assert res_same["ok"] is True
    assert res_same["update_available"] is False


def test_check_offline_graceful_fallback(tmp_path: Path) -> None:
    plugin_root = tmp_path / "plugin"
    plugin_root.mkdir()
    (plugin_root / "plugin.json").write_text(
        json.dumps({"name": "agy-pulse", "version": "1.0.0", "repository": "eliaquimtx/agy-pulse"}),
        encoding="utf-8",
    )
    state_path = tmp_path / "update_state.json"

    def failing_fetcher(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
        raise OSError("network unreachable")

    res = updater.get_update_status(
        force=True,
        plugin_root=plugin_root,
        state_path=state_path,
        fetcher=failing_fetcher,
    )
    assert res["ok"] is False
    assert res["update_available"] is False
    assert res["error"] == "offline"
    assert res["current_version"] == "1.0.0"


def test_apply_update_replaces_runtime_files_and_preserves_plugin_data(tmp_path: Path) -> None:
    plugin_root = tmp_path / "plugin"
    plugin_root.mkdir()
    (plugin_root / "plugin.json").write_text(
        json.dumps({"name": "agy-pulse", "version": "1.0.0", "repository": "eliaquimtx/agy-pulse"}),
        encoding="utf-8",
    )
    (plugin_root / "core").mkdir()
    (plugin_root / "core" / "hello.py").write_text("VALUE = 1\n", encoding="utf-8")
    (plugin_root / ".venv").mkdir()
    (plugin_root / ".venv" / "keep.txt").write_text("venv-intact", encoding="utf-8")
    (plugin_root / "plugin_data").mkdir()
    (plugin_root / "plugin_data" / "telemetry.db").write_bytes(b"sqlite-data")

    zip_bytes = _make_zip_bytes(
        {
            "eliaquimtx-agy-pulse-abc123/plugin.json": json.dumps(
                {"name": "agy-pulse", "version": "1.1.0", "repository": "eliaquimtx/agy-pulse"}
            ),
            "eliaquimtx-agy-pulse-abc123/core/hello.py": "VALUE = 2\n",
            "eliaquimtx-agy-pulse-abc123/plugin_data/telemetry.db": b"MUST_NOT_OVERWRITE",
            "eliaquimtx-agy-pulse-abc123/.venv/keep.txt": "MUST_NOT_OVERWRITE",
            "eliaquimtx-agy-pulse-abc123/docs/ignored.md": "ignored",
        }
    )

    def downloader(url: str, headers: dict[str, str], timeout: float) -> bytes:
        return zip_bytes

    res = updater.apply_release_update(
        zip_url="https://api.github.com/repos/eliaquimtx/agy-pulse/zipball/v1.1.0",
        plugin_root=plugin_root,
        downloader=downloader,
    )
    assert res["ok"] is True
    assert res["previous_version"] == "1.0.0"
    assert res["new_version"] == "1.1.0"
    assert json.loads((plugin_root / "plugin.json").read_text(encoding="utf-8"))["version"] == "1.1.0"
    assert (plugin_root / "core" / "hello.py").read_text(encoding="utf-8") == "VALUE = 2\n"
    assert (plugin_root / ".venv" / "keep.txt").read_text(encoding="utf-8") == "venv-intact"
    assert (plugin_root / "plugin_data" / "telemetry.db").read_bytes() == b"sqlite-data"
    assert not (plugin_root / "docs" / "ignored.md").exists()


def test_apply_update_rejects_zip_slip_and_invalid_archive(tmp_path: Path) -> None:
    plugin_root = tmp_path / "plugin"
    plugin_root.mkdir()
    (plugin_root / "plugin.json").write_text(
        json.dumps({"name": "agy-pulse", "version": "1.0.0", "repository": "eliaquimtx/agy-pulse"}),
        encoding="utf-8",
    )

    evil_zip = _make_zip_bytes(
        {
            "repo-1/plugin.json": json.dumps({"name": "agy-pulse", "version": "1.1.0"}),
            "../evil.txt": "pwned",
        }
    )
    res_evil = updater.apply_release_update(
        zip_url="https://example.invalid/evil.zip",
        plugin_root=plugin_root,
        downloader=lambda u, h, t: evil_zip,
    )
    assert res_evil["ok"] is False
    assert "traversal" in str(res_evil.get("error", "")).lower() or "unsafe" in str(res_evil.get("error", "")).lower()
    assert not (tmp_path / "evil.txt").exists()

    missing_manifest_zip = _make_zip_bytes({"repo-1/core/foo.py": "x = 1\n"})
    res_missing = updater.apply_release_update(
        zip_url="https://example.invalid/missing.zip",
        plugin_root=plugin_root,
        downloader=lambda u, h, t: missing_manifest_zip,
    )
    assert res_missing["ok"] is False
    assert "plugin.json" in str(res_missing.get("error", "")).lower()


def test_apply_update_rejects_untrusted_scheme_and_host(tmp_path: Path) -> None:
    plugin_root = tmp_path / "plugin"
    plugin_root.mkdir()
    (plugin_root / "plugin.json").write_text(
        json.dumps({"name": "agy-pulse", "version": "1.0.0", "repository": "eliaquimtx/agy-pulse"}),
        encoding="utf-8",
    )

    res_file = updater.apply_release_update(zip_url="file:///etc/passwd", plugin_root=plugin_root)
    assert res_file["ok"] is False
    assert "scheme" in str(res_file.get("error", "")).lower()

    res_host = updater.apply_release_update(zip_url="https://evil.example.com/release.zip", plugin_root=plugin_root)
    assert res_host["ok"] is False
    assert "host" in str(res_host.get("error", "")).lower()


def test_offline_error_uses_short_negative_cache(tmp_path: Path) -> None:
    plugin_root = tmp_path / "plugin"
    plugin_root.mkdir()
    (plugin_root / "plugin.json").write_text(
        json.dumps({"name": "agy-pulse", "version": "1.0.0", "repository": "eliaquimtx/agy-pulse"}),
        encoding="utf-8",
    )
    state_path = tmp_path / "update_state.json"
    calls = 0

    def failing_fetcher(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
        nonlocal calls
        calls += 1
        raise OSError("offline")

    first = updater.get_update_status(force=False, plugin_root=plugin_root, state_path=state_path, fetcher=failing_fetcher)
    second = updater.get_update_status(force=False, plugin_root=plugin_root, state_path=state_path, fetcher=failing_fetcher)
    assert first["ok"] is False and first["cached"] is False
    assert second["ok"] is False and second["cached"] is True
    assert calls == 1
