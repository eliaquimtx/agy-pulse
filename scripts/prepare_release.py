from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(cmd: list[str], *, label: str) -> None:
    print(f"[prepare_release] {label}: {' '.join(cmd)}")
    proc = subprocess.run(cmd, cwd=ROOT)
    if proc.returncode != 0:
        raise SystemExit(f"[prepare_release] FAILED at {label} (exit {proc.returncode})")


def _bump_version(new_version: str) -> None:
    manifest_path = ROOT / "plugin.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    old_version = str(data.get("version") or "0.0.0")
    data["version"] = new_version
    manifest_path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"[prepare_release] Bumped plugin.json version: {old_version} -> {new_version}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and prepare an agy-pulse GitHub release.")
    parser.add_argument("--bump", default="", help="Optional semver version to write into plugin.json (e.g. 1.1.0)")
    parser.add_argument("--skip-priors", action="store_true", help="Skip export_priors.py step")
    args = parser.parse_args(argv)

    py = sys.executable

    if not args.skip_priors and (ROOT / "scripts" / "export_priors.py").exists():
        _run([py, "scripts/export_priors.py"], label="export_priors")

    _run([py, "scripts/build_ui.py", "--check"], label="build_ui --check")
    _run([py, "-m", "pytest", "-q"], label="pytest")
    _run(["node", "tests/test_sidecar_api.mjs"], label="test_sidecar_api")

    if args.bump:
        _bump_version(args.bump.strip().lstrip("vV"))

    manifest = json.loads((ROOT / "plugin.json").read_text(encoding="utf-8"))
    version = str(manifest.get("version") or "1.0.0").strip()
    repo = str(manifest.get("repository") or "eliaquimtx/agy-pulse").strip()
    tag = f"v{version}"

    print("\n[prepare_release] All gates passed. Next steps to publish:")
    print(f"  git add plugin.json assets/priors.json && git commit -m \"chore(release): prepare {tag}\"")
    print(f"  git tag {tag}")
    print(f"  git push origin HEAD --tags")
    print(f"  gh release create {tag} --repo {repo} --title \"Agy Pulse {tag}\" --generate-notes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
