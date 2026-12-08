"""Privacy-preserving priors distillation, validation, and cached loading.

Distills aggregate, damped Bayesian priors from a local SQLite telemetry DB
into a static JSON asset (`assets/priors.json`) with a strict anti-PII gate so
new installations start calibrated without leaking any user data.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import sqlite3
from pathlib import Path
from typing import Any

from core import paths, taxonomy

SCHEMA_VERSION = 1
DEFAULT_PRIORS_PATH = paths.get_plugin_root() / "assets" / "priors.json"

CANONICAL_ARCHETYPES: frozenset[str] = frozenset(
    {
        "chat",
        "code_edit",
        "debug",
        "ops",
        "plan",
        "quick_fix",
        "refactor",
        "research",
        "review",
    }
)
CANONICAL_BUCKETS: frozenset[str] = frozenset(
    {"all", "small", "medium", "large", "xlarge"}
)
CANONICAL_TIERS: frozenset[str] = frozenset({"T1", "T2", "T3", "T4", "auto", ""})
CANONICAL_HIERARCHY_LEVELS: frozenset[str] = frozenset(
    {"archetype", "task_category", "step_category"}
)
CANONICAL_CATEGORIES: frozenset[str] = frozenset(taxonomy.CANONICAL_CATEGORIES) | frozenset(
    {"code_edit", "quick_fix", "debug", "refactor", "research", "review", "plan", "chat"}
)

_MODEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PATH_RE = re.compile(r"(?:[A-Za-z]:\\Users\\|/Users/|/home/|\\\\)")
_UUID_RE = re.compile(
    r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"
)
_SECRET_RE = re.compile(r"(?:dpapi:|AIza[0-9A-Za-z_-]{10,}|AQ\.A|sk-[A-Za-z0-9]{16,})")

_PRIORS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def _empty_schema() -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": "",
        "source_task_count": 0,
        "prior_weight_cap": 8.0,
        "bandit_arms": [],
        "hierarchy_arms": [],
        "category_priors": {},
    }


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        f = float(val)  # type: ignore[arg-type]
        return f if f == f else default
    except (TypeError, ValueError):
        return default


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * (pct / 100.0)
    lo = int(k)
    hi = min(len(ordered) - 1, lo + 1)
    frac = k - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def _damp_beta(alpha: float, beta: float, cap: float) -> tuple[float, float, float]:
    """Damp Beta(alpha, beta) so effective sample size (alpha + beta - 2) <= cap."""
    a = max(1.0, alpha)
    b = max(1.0, beta)
    n_eff = max(0.0, a + b - 2.0)
    if n_eff <= 0.0:
        return 1.0, 1.0, 0.0
    if n_eff > cap:
        scale = cap / n_eff
        a = 1.0 + (a - 1.0) * scale
        b = 1.0 + (b - 1.0) * scale
        n_eff = cap
    return round(a, 4), round(b, 4), round(n_eff, 4)


def _check_string_for_pii(text: str, field: str, violations: list[str]) -> None:
    if _EMAIL_RE.search(text):
        violations.append(f"PII email pattern detected in {field}: {text!r}")
    if _PATH_RE.search(text):
        violations.append(f"PII local path detected in {field}: {text!r}")
    if _UUID_RE.search(text):
        violations.append(f"PII UUID detected in {field}: {text!r}")
    if _SECRET_RE.search(text):
        violations.append(f"Secret/token pattern detected in {field}")


def validate_priors_payload(payload: dict[str, Any]) -> list[str]:
    """Validate priors payload against strict allowlist and anti-PII gate.

    Returns a list of violation messages (empty list means valid).
    """
    violations: list[str] = []
    if not isinstance(payload, dict):
        return ["Payload must be a JSON object"]

    allowed_top = {
        "schema_version",
        "generated_at",
        "source_task_count",
        "prior_weight_cap",
        "bandit_arms",
        "hierarchy_arms",
        "category_priors",
    }
    extra_top = set(payload.keys()) - allowed_top
    if extra_top:
        violations.append(f"Unknown top-level keys: {sorted(extra_top)}")

    if payload.get("schema_version") != SCHEMA_VERSION:
        violations.append(f"Invalid schema_version: {payload.get('schema_version')!r}")

    gen_at = str(payload.get("generated_at") or "")
    if gen_at and not _DATE_RE.match(gen_at):
        violations.append(f"generated_at must be YYYY-MM-DD, got: {gen_at!r}")

    cap = _safe_float(payload.get("prior_weight_cap"), 8.0)
    if cap <= 0.0 or cap > 50.0:
        violations.append(f"Invalid prior_weight_cap: {cap}")

    # Global serialized PII sweep
    try:
        serialized = json.dumps(payload, ensure_ascii=False)
        _check_string_for_pii(serialized, "payload", violations)
    except (TypeError, ValueError) as exc:
        violations.append(f"Payload is not JSON-serializable: {exc}")

    # Validate bandit_arms
    bandit_arms = payload.get("bandit_arms")
    if not isinstance(bandit_arms, list):
        violations.append("bandit_arms must be a list")
    else:
        for idx, arm in enumerate(bandit_arms):
            if not isinstance(arm, dict):
                violations.append(f"bandit_arms[{idx}] must be an object")
                continue
            arch = str(arm.get("archetype") or "")
            if arch not in CANONICAL_ARCHETYPES:
                violations.append(f"Unknown archetype in bandit_arms[{idx}]: {arch!r}")
            bucket = str(arm.get("context_bucket") or "")
            if bucket not in CANONICAL_BUCKETS:
                violations.append(f"Unknown context_bucket in bandit_arms[{idx}]: {bucket!r}")
            tier = str(arm.get("tier") or "")
            if tier not in CANONICAL_TIERS:
                violations.append(f"Unknown tier in bandit_arms[{idx}]: {tier!r}")
            model_id = str(arm.get("model_id") or "")
            if not _MODEL_ID_RE.match(model_id):
                violations.append(f"Invalid model_id in bandit_arms[{idx}]: {model_id!r}")
            n_eff = _safe_float(arm.get("alpha"), 1.0) + _safe_float(arm.get("beta"), 1.0) - 2.0
            if n_eff > cap + 1e-4:
                violations.append(
                    f"bandit_arms[{idx}] exceeds prior_weight_cap ({n_eff:.2f} > {cap})"
                )

    # Validate hierarchy_arms
    hierarchy_arms = payload.get("hierarchy_arms")
    if not isinstance(hierarchy_arms, list):
        violations.append("hierarchy_arms must be a list")
    else:
        for idx, arm in enumerate(hierarchy_arms):
            if not isinstance(arm, dict):
                violations.append(f"hierarchy_arms[{idx}] must be an object")
                continue
            level = str(arm.get("level") or "")
            if level not in CANONICAL_HIERARCHY_LEVELS:
                violations.append(f"Unknown hierarchy level in hierarchy_arms[{idx}]: {level!r}")
            key = str(arm.get("key") or "")
            allowed_keys = CANONICAL_ARCHETYPES if level == "archetype" else CANONICAL_CATEGORIES
            if key not in allowed_keys:
                violations.append(
                    f"Unknown hierarchy key in hierarchy_arms[{idx}] ({level}): {key!r}"
                )
            bucket = str(arm.get("context_bucket") or "")
            if bucket not in CANONICAL_BUCKETS:
                violations.append(
                    f"Unknown context_bucket in hierarchy_arms[{idx}]: {bucket!r}"
                )
            model_id = str(arm.get("model_id") or "")
            if not _MODEL_ID_RE.match(model_id):
                violations.append(f"Invalid model_id in hierarchy_arms[{idx}]: {model_id!r}")
            n_eff = _safe_float(arm.get("alpha"), 1.0) + _safe_float(arm.get("beta"), 1.0) - 2.0
            if n_eff > cap + 1e-4:
                violations.append(
                    f"hierarchy_arms[{idx}] exceeds prior_weight_cap ({n_eff:.2f} > {cap})"
                )

    # Validate category_priors
    cat_priors = payload.get("category_priors")
    if not isinstance(cat_priors, dict):
        violations.append("category_priors must be an object")
    else:
        for cat_key, stats in cat_priors.items():
            if str(cat_key) not in CANONICAL_CATEGORIES:
                violations.append(f"Unknown category_priors key: {cat_key!r}")
            if not isinstance(stats, dict):
                violations.append(f"category_priors[{cat_key!r}] must be an object")

    return violations


def load_shipped_priors(path: Path | None = None) -> dict[str, Any]:
    """Load shipped priors JSON cached by file mtime. Returns empty schema if missing/corrupt."""
    resolved = path or DEFAULT_PRIORS_PATH
    cache_key = str(resolved)
    try:
        mtime = resolved.stat().st_mtime
    except OSError:
        return _empty_schema()

    cached = _PRIORS_CACHE.get(cache_key)
    if cached is not None and cached[0] == mtime:
        return cached[1]

    try:
        raw = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("schema_version") != SCHEMA_VERSION:
            return _empty_schema()
        _PRIORS_CACHE[cache_key] = (mtime, raw)
        return raw
    except (OSError, ValueError, TypeError):
        return _empty_schema()


def export_priors_from_db(
    db_path: Path,
    out_path: Path,
    prior_weight_cap: float = 8.0,
) -> dict[str, Any]:
    """Distill aggregate, damped, PII-free priors from a SQLite telemetry DB."""
    if not db_path.exists():
        raise FileNotFoundError(f"Telemetry DB not found: {db_path}")

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    try:
        source_task_count = int(
            conn.execute("SELECT COUNT(*) FROM tasks WHERE ended_at IS NOT NULL").fetchone()[0]
        )

        # 1. Bandit arms
        bandit_arms: list[dict[str, Any]] = []
        bs_rows = conn.execute(
            """
            SELECT task_archetype, context_bucket, tier, model_id,
                   alpha, beta, ewma_cost_usd, ewma_duration_sec, sample_count
            FROM bandit_state
            WHERE sample_count > 0
            ORDER BY task_archetype, context_bucket, model_id
            """
        ).fetchall()
        for r in bs_rows:
            arch = str(r["task_archetype"] or "").strip()
            bucket = str(r["context_bucket"] or "").strip()
            tier = str(r["tier"] or "").strip()
            model_id = str(r["model_id"] or "").strip().lower()
            if (
                arch not in CANONICAL_ARCHETYPES
                or bucket not in CANONICAL_BUCKETS
                or not _MODEL_ID_RE.match(model_id)
            ):
                continue
            a, b, w = _damp_beta(
                _safe_float(r["alpha"], 1.0),
                _safe_float(r["beta"], 1.0),
                prior_weight_cap,
            )
            if w <= 0.0:
                continue
            bandit_arms.append(
                {
                    "archetype": arch,
                    "context_bucket": bucket,
                    "tier": tier if tier in CANONICAL_TIERS else "",
                    "model_id": model_id,
                    "alpha": a,
                    "beta": b,
                    "avg_cost_usd": round(max(0.0, _safe_float(r["ewma_cost_usd"])), 6),
                    "avg_duration_sec": round(max(0.0, _safe_float(r["ewma_duration_sec"])), 2),
                    "avg_quota_pct": 0.0,
                    "weight": w,
                }
            )

        # 2. Hierarchy arms
        hierarchy_arms: list[dict[str, Any]] = []
        bhs_rows = conn.execute(
            """
            SELECT scope_level, scope_key, context_bucket, tier, model_id,
                   alpha, beta, n_samples, ewma_cost_usd, ewma_quota_5h_pct
            FROM bandit_hierarchy_state
            WHERE n_samples > 0
            ORDER BY scope_level, scope_key, context_bucket, model_id
            """
        ).fetchall()
        for r in bhs_rows:
            level = str(r["scope_level"] or "").strip()
            key = str(r["scope_key"] or "").strip()
            bucket = str(r["context_bucket"] or "all").strip()
            tier = str(r["tier"] or "").strip()
            model_id = str(r["model_id"] or "").strip().lower()
            if level not in CANONICAL_HIERARCHY_LEVELS:
                continue
            allowed_keys = CANONICAL_ARCHETYPES if level == "archetype" else CANONICAL_CATEGORIES
            if (
                key not in allowed_keys
                or bucket not in CANONICAL_BUCKETS
                or not _MODEL_ID_RE.match(model_id)
            ):
                continue
            a, b, w = _damp_beta(
                _safe_float(r["alpha"], 1.0),
                _safe_float(r["beta"], 1.0),
                prior_weight_cap,
            )
            if w <= 0.0:
                continue
            hierarchy_arms.append(
                {
                    "level": level,
                    "key": key,
                    "context_bucket": bucket,
                    "tier": tier if tier in CANONICAL_TIERS else "",
                    "model_id": model_id,
                    "alpha": a,
                    "beta": b,
                    "avg_cost_usd": round(max(0.0, _safe_float(r["ewma_cost_usd"])), 6),
                    "avg_duration_sec": 0.0,
                    "avg_quota_pct": round(max(0.0, _safe_float(r["ewma_quota_5h_pct"])), 4),
                    "weight": w,
                }
            )

        # 3. Category priors from completed primary tasks
        category_priors: dict[str, dict[str, Any]] = {}
        task_rows = conn.execute(
            """
            SELECT
                t.task_category,
                t.input_tokens + t.output_tokens + t.cache_read_tokens AS total_tokens,
                t.usd_equivalent + t.subagent_usd_equivalent AS total_usd,
                t.duration_sec,
                t.quota_pct_delta
            FROM tasks t
            LEFT JOIN sessions s ON s.conversation_id = t.conversation_id
            WHERE COALESCE(s.is_subagent, 0) = 0
              AND t.ended_at IS NOT NULL
              AND t.task_category IS NOT NULL
              AND (t.usd_equivalent + t.subagent_usd_equivalent) > 0
            """
        ).fetchall()
        by_cat: dict[str, list[sqlite3.Row]] = {}
        for r in task_rows:
            cat = str(r["task_category"] or "").strip()
            if cat in CANONICAL_CATEGORIES:
                by_cat.setdefault(cat, []).append(r)

        for cat, rows in sorted(by_cat.items()):
            tokens = [max(0.0, _safe_float(r["total_tokens"])) for r in rows]
            costs = [max(0.0, _safe_float(r["total_usd"])) for r in rows]
            durs = [max(5.0, _safe_float(r["duration_sec"], 30.0)) for r in rows]
            quotas = [max(0.0, _safe_float(r["quota_pct_delta"])) for r in rows]
            category_priors[cat] = {
                "sample_count": len(rows),
                "p50_tokens": round(_percentile(tokens, 50), 1),
                "p90_tokens": round(_percentile(tokens, 90), 1),
                "p50_cost_usd": round(_percentile(costs, 50), 6),
                "p90_cost_usd": round(_percentile(costs, 90), 6),
                "p50_duration_sec": round(_percentile(durs, 50), 2),
                "p50_quota_pct": round(_percentile(quotas, 50), 4),
            }
    finally:
        conn.close()

    payload: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": dt.date.today().isoformat(),
        "source_task_count": source_task_count,
        "prior_weight_cap": float(prior_weight_cap),
        "bandit_arms": bandit_arms,
        "hierarchy_arms": hierarchy_arms,
        "category_priors": category_priors,
    }

    violations = validate_priors_payload(payload)
    if violations:
        raise ValueError("Exported priors failed PII/schema gate:\n" + "\n".join(violations))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return payload
