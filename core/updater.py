from __future__ import annotations

import io
import json
import os
import re
import shutil
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from core import paths

CACHE_TTL_SECONDS = 6 * 3600
ERROR_CACHE_TTL_SECONDS = 900
REQUEST_TIMEOUT_SECONDS = 4.0
DEFAULT_REPO = "eliaquimtx/agy-pulse"
ALLOWED_DOWNLOAD_HOSTS = frozenset(
    {
        "api.github.com",
        "github.com",
        "codeload.github.com",
        "objects.githubusercontent.com",
        "release-assets.githubusercontent.com",
    }
)

ALLOWLIST_FILES = frozenset(
    {
        "plugin.json",
        "hooks.json",
        "mcp_config.json",
        "requirements.txt",
        "README.md",
    }
)

ALLOWLIST_DIRS = frozenset(
    {
        "assets",
        "bridge",
        "core",
        "hooks",
        "mcp",
        "scripts",
        "sidecars",
        "skills",
        "ui",
    }
)

_SEMVER_RE = re.compile(r"^\s*v?(\d+)(?:\.(\d+))?(?:\.(\d+))?")


def _default_plugin_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _default_state_path() -> Path:
    return paths.get_data_dir() / "update_state.json"


def get_installed_version(plugin_root: Path | None = None) -> str:
    root = plugin_root or _default_plugin_root()
    manifest = _read_plugin_manifest(root)
    return str(manifest.get("version") or "0.0.0").strip()


def _read_plugin_manifest(plugin_root: Path) -> dict[str, Any]:
    manifest_path = plugin_root / "plugin.json"
    if not manifest_path.exists():
        return {}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def parse_semver(tag: str) -> tuple[int, int, int]:
    match = _SEMVER_RE.match(str(tag or ""))
    if not match:
        return (0, 0, 0)
    major = int(match.group(1) or 0)
    minor = int(match.group(2) or 0)
    patch = int(match.group(3) or 0)
    return (major, minor, patch)


def _default_fetcher(url: str, headers: dict[str, str], timeout: float) -> dict[str, Any]:
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("Invalid GitHub release payload")
        return parsed


def _validate_download_url(url: str, *, require_github_host: bool = True) -> None:
    parsed = urllib.parse.urlparse(str(url or "").strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ValueError(f"unsupported_download_scheme: {parsed.scheme or 'missing'}")
    if require_github_host and parsed.hostname.lower() not in ALLOWED_DOWNLOAD_HOSTS:
        raise ValueError(f"untrusted_download_host: {parsed.hostname}")


def _default_downloader(url: str, headers: dict[str, str], timeout: float) -> bytes:
    _validate_download_url(url, require_github_host=True)
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _load_state(state_path: Path) -> dict[str, Any]:
    if not state_path.exists():
        return {}
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save_state(state_path: Path, payload: dict[str, Any]) -> None:
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def get_update_status(
    *,
    force: bool = False,
    plugin_root: Path | None = None,
    state_path: Path | None = None,
    fetcher: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    root = plugin_root or _default_plugin_root()
    spath = state_path or _default_state_path()
    manifest = _read_plugin_manifest(root)
    current_version = str(manifest.get("version") or "0.0.0").strip()
    repo = str(manifest.get("repository") or DEFAULT_REPO).strip() or DEFAULT_REPO
    now_ts = time.time()

    cached = _load_state(spath)
    if not force and cached:
        checked_at = float(cached.get("checked_at_ts") or 0.0)
        ttl = CACHE_TTL_SECONDS if bool(cached.get("ok", True)) else ERROR_CACHE_TTL_SECONDS
        if now_ts - checked_at < ttl and cached.get("repo") == repo:
            latest = str(cached.get("latest_version") or current_version)
            update_available = bool(cached.get("ok", True)) and (
                parse_semver(latest) > parse_semver(current_version)
            )
            return {
                "ok": bool(cached.get("ok", True)),
                "cached": True,
                "repo": repo,
                "current_version": current_version,
                "latest_version": latest,
                "update_available": update_available,
                "release_url": str(cached.get("release_url") or ""),
                "zip_url": str(cached.get("zip_url") or ""),
                "release_notes": str(cached.get("release_notes") or ""),
                "published_at": str(cached.get("published_at") or ""),
                "checked_at": str(cached.get("checked_at") or ""),
                "error": cached.get("error"),
            }

    url = f"https://api.github.com/repos/{repo}/releases/latest"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"agy-pulse/{current_version}",
    }
    fetch_fn = fetcher or _default_fetcher
    checked_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    try:
        release = fetch_fn(url, headers, REQUEST_TIMEOUT_SECONDS)
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        err_result: dict[str, Any] = {
            "ok": False,
            "cached": False,
            "repo": repo,
            "current_version": current_version,
            "latest_version": str(cached.get("latest_version") or current_version),
            "update_available": False,
            "release_url": str(cached.get("release_url") or ""),
            "zip_url": str(cached.get("zip_url") or ""),
            "release_notes": str(cached.get("release_notes") or ""),
            "published_at": str(cached.get("published_at") or ""),
            "checked_at": checked_iso,
            "error": "offline",
        }
        _save_state(spath, {**err_result, "checked_at_ts": now_ts})
        return err_result

    tag_name = str(release.get("tag_name") or "").strip()
    latest_version = tag_name.lstrip("vV") if tag_name else current_version
    update_available = parse_semver(latest_version) > parse_semver(current_version)

    result: dict[str, Any] = {
        "ok": True,
        "cached": False,
        "repo": repo,
        "current_version": current_version,
        "latest_version": latest_version,
        "update_available": update_available,
        "release_url": str(release.get("html_url") or ""),
        "zip_url": str(release.get("zipball_url") or ""),
        "release_notes": str(release.get("body") or ""),
        "published_at": str(release.get("published_at") or ""),
        "checked_at": checked_iso,
        "error": None,
    }
    _save_state(spath, {**result, "checked_at_ts": now_ts})
    return result


def _is_safe_member_name(name: str) -> bool:
    if not name or name.startswith("/") or name.startswith("\\"):
        return False
    norm = name.replace("\\", "/")
    parts = [p for p in norm.split("/") if p]
    if not parts:
        return False
    if any(p == ".." for p in parts):
        return False
    if ":" in parts[0]:
        return False
    return True


def _is_allowlisted_relpath(rel_parts: tuple[str, ...]) -> bool:
    if not rel_parts:
        return False
    top = rel_parts[0]
    if len(rel_parts) == 1:
        return top in ALLOWLIST_FILES
    if top in ALLOWLIST_DIRS:
        if "__pycache__" in rel_parts:
            return False
        return True
    return False


def apply_release_update(
    *,
    zip_url: str | None = None,
    plugin_root: Path | None = None,
    downloader: Callable[[str, dict[str, str], float], bytes] | None = None,
    fetcher: Callable[[str, dict[str, str], float], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    root = (plugin_root or _default_plugin_root()).resolve()
    manifest = _read_plugin_manifest(root)
    previous_version = str(manifest.get("version") or "0.0.0").strip()

    target_url = str(zip_url or "").strip()
    if not target_url:
        status = get_update_status(force=True, plugin_root=root, fetcher=fetcher)
        if not status.get("ok"):
            return {"ok": False, "error": str(status.get("error") or "offline")}
        target_url = str(status.get("zip_url") or "").strip()
        if not target_url:
            return {"ok": False, "error": "missing_zip_url"}

    try:
        _validate_download_url(target_url, require_github_host=(downloader is None))
    except ValueError as exc:
        return {"ok": False, "error": str(exc)}

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"agy-pulse/{previous_version}",
    }
    dl_fn = downloader or _default_downloader
    try:
        raw_bytes = dl_fn(target_url, headers, 30.0)
    except Exception as exc:
        return {"ok": False, "error": f"download_failed: {exc}"}

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile:
        return {"ok": False, "error": "invalid_zip_archive"}

    with zf:
        names = zf.namelist()
        if not names:
            return {"ok": False, "error": "empty_zip_archive"}

        for name in names:
            if not _is_safe_member_name(name):
                return {"ok": False, "error": f"unsafe_path_traversal: {name}"}

        # Detect common GitHub zipball root folder prefix
        top_segments = {n.replace("\\", "/").split("/", 1)[0] for n in names if n.strip("/")}
        strip_prefix = next(iter(top_segments)) if len(top_segments) == 1 else ""

        manifest_member: str | None = None
        planned_files: list[tuple[str, tuple[str, ...]]] = []

        for info in zf.infolist():
            if info.is_dir():
                continue
            norm = info.filename.replace("\\", "/")
            parts = tuple(p for p in norm.split("/") if p)
            if strip_prefix and parts and parts[0] == strip_prefix:
                rel_parts = parts[1:]
            else:
                rel_parts = parts
            if not rel_parts:
                continue
            if rel_parts == ("plugin.json",):
                manifest_member = info.filename
            if _is_allowlisted_relpath(rel_parts):
                planned_files.append((info.filename, rel_parts))

        if not manifest_member:
            return {"ok": False, "error": "invalid_archive: missing plugin.json"}

        try:
            new_manifest = json.loads(zf.read(manifest_member).decode("utf-8"))
            if not isinstance(new_manifest, dict) or not new_manifest.get("version"):
                return {"ok": False, "error": "invalid_plugin_json"}
            new_version = str(new_manifest["version"]).strip()
        except (UnicodeDecodeError, json.JSONDecodeError, KeyError):
            return {"ok": False, "error": "invalid_plugin_json"}

        updated_count = 0
        with tempfile.TemporaryDirectory(prefix="agy-pulse-ota-") as tmp_dir:
            stage_root = Path(tmp_dir)
            for member_name, rel_parts in planned_files:
                staged = stage_root.joinpath(*rel_parts)
                staged.parent.mkdir(parents=True, exist_ok=True)
                staged.write_bytes(zf.read(member_name))

            for _, rel_parts in planned_files:
                staged = stage_root.joinpath(*rel_parts)
                dest = root.joinpath(*rel_parts).resolve()
                # Final containment check
                try:
                    dest.relative_to(root)
                except ValueError:
                    return {"ok": False, "error": f"unsafe_destination: {dest}"}
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(staged, dest)
                if os.name != "nt" and rel_parts[0] == "scripts" and dest.suffix in (".sh", ".mjs"):
                    try:
                        os.chmod(dest, 0o755)
                    except OSError:
                        pass
                updated_count += 1

    return {
        "ok": True,
        "previous_version": previous_version,
        "new_version": new_version,
        "updated_files": updated_count,
        "restart_required": True,
    }
