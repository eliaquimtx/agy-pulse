"""CLI to export and validate privacy-preserving distilled priors (`assets/priors.json`)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from core import paths, priors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Export or validate privacy-preserving distilled priors for agy-pulse."
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=paths.get_db_path(),
        help="Path to local SQLite telemetry.db (default: active plugin telemetry.db).",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=priors.DEFAULT_PRIORS_PATH,
        help="Output path for priors JSON (default: assets/priors.json).",
    )
    parser.add_argument(
        "--weight-cap",
        type=float,
        default=8.0,
        help="Maximum effective prior sample weight per arm (default: 8.0).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate an existing priors JSON file against the PII/schema gate without exporting.",
    )
    args = parser.parse_args(argv)

    if args.check:
        if not args.out.exists():
            print(f"ERROR: priors file not found: {args.out}", file=sys.stderr)
            return 1
        data = json.loads(args.out.read_text(encoding="utf-8"))
        violations = priors.validate_priors_payload(data)
        if violations:
            print("PRIORS CHECK FAILED:", file=sys.stderr)
            for v in violations:
                print(f"  - {v}", file=sys.stderr)
            return 1
        print(
            f"OK: {args.out} passed PII/schema gate "
            f"({len(data.get('bandit_arms', []))} bandit arms, "
            f"{len(data.get('hierarchy_arms', []))} hierarchy arms, "
            f"{len(data.get('category_priors', {}))} categories)."
        )
        return 0

    payload = priors.export_priors_from_db(
        db_path=args.db,
        out_path=args.out,
        prior_weight_cap=args.weight_cap,
    )
    print(
        f"Exported {args.out}: "
        f"{len(payload['bandit_arms'])} bandit arms, "
        f"{len(payload['hierarchy_arms'])} hierarchy arms, "
        f"{len(payload['category_priors'])} categories "
        f"(from {payload['source_task_count']} tasks, cap={payload['prior_weight_cap']})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
