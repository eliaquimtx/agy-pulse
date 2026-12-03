from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path

from core.paths import get_plugin_root

_EFFORT_SUFFIX_RE = re.compile(r"-(low|medium|high|xhigh)$", re.IGNORECASE)


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    display_name: str
    model_family: str
    effort: str
    tier: str
    pool: str
    input_per_1m: float
    cached_per_1m: float
    output_per_1m: float
    context_window: int
    status: str
    pareto_dominated: bool
    priced: bool


def _default_matrix_path() -> Path:
    return (
        get_plugin_root()
        / "skills"
        / "model-cost-router"
        / "references"
        / "model-matrix.json"
    )


def load_matrix(
    matrix_json_path: Path | None = None,
    live_catalog_path: Path | None = None,
) -> dict[str, object]:
    target = matrix_json_path if matrix_json_path is not None else _default_matrix_path()
    data: dict[str, object] = json.loads(target.read_text(encoding="utf-8"))

    models = data.get("models")
    if not isinstance(models, dict):
        models = {}
        data["models"] = models

    if live_catalog_path is not None and live_catalog_path.exists():
        try:
            live_raw = json.loads(live_catalog_path.read_text(encoding="utf-8"))
            live_items = (
                live_raw.get("models", [])
                if isinstance(live_raw, dict)
                else live_raw if isinstance(live_raw, list) else []
            )
            for item in live_items:
                if not isinstance(item, dict):
                    continue
                mid = str(item.get("modelId") or item.get("model_id") or "").strip().lower()
                if not mid:
                    continue
                if mid in models and isinstance(models[mid], dict):
                    if item.get("maxTokens"):
                        models[mid]["context_window"] = int(item["maxTokens"])
                    if item.get("displayName"):
                        models[mid]["display_name"] = str(item["displayName"])
        except (OSError, json.JSONDecodeError, ValueError):
            pass

    return data


def _infer_pool(model_id: str) -> str:
    low = model_id.lower()
    if any(tok in low for tok in ("claude", "gpt", "o1", "o3", "o4")):
        return "claude_gpt"
    return "gemini"


def resolve_model(raw_model_id: str, matrix: dict[str, object]) -> ModelSpec:
    normalized = (raw_model_id or "").strip().lower()
    models = matrix.get("models")
    if isinstance(models, dict) and normalized in models:
        entry = models[normalized]
        if isinstance(entry, dict):
            return ModelSpec(
                model_id=normalized,
                display_name=str(entry.get("display_name", normalized)),
                model_family=str(entry.get("model_family", normalized)),
                effort=str(entry.get("effort", "unknown")),
                tier=str(entry.get("tier", "unknown")),
                pool=str(entry.get("pool", _infer_pool(normalized))),
                input_per_1m=float(entry.get("input_per_1m", 0.0)),
                cached_per_1m=float(entry.get("cached_per_1m", 0.0)),
                output_per_1m=float(entry.get("output_per_1m", 0.0)),
                context_window=int(entry.get("context_window", 1_000_000)),
                status=str(entry.get("status", "active")),
                pareto_dominated=bool(entry.get("pareto_dominated", False)),
                priced=True,
            )

    match = _EFFORT_SUFFIX_RE.search(normalized)
    effort = match.group(1).lower() if match else "unknown"
    family = _EFFORT_SUFFIX_RE.sub("", normalized) if match else (normalized or "unknown")

    return ModelSpec(
        model_id=normalized or "unknown",
        display_name=raw_model_id or "Unknown Model",
        model_family=family,
        effort=effort,
        tier="unknown",
        pool=_infer_pool(normalized),
        input_per_1m=0.0,
        cached_per_1m=0.0,
        output_per_1m=0.0,
        context_window=1_000_000,
        status="unknown",
        pareto_dominated=False,
        priced=False,
    )


def compute_cost_usd(
    spec: ModelSpec,
    input_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
) -> float:
    if not spec.priced:
        return 0.0
    cold_in = max(0, int(input_tokens))
    cached_in = max(0, int(cache_read_tokens))
    out = max(0, int(output_tokens))
    return (
        (cold_in / 1_000_000.0) * spec.input_per_1m
        + (cached_in / 1_000_000.0) * spec.cached_per_1m
        + (out / 1_000_000.0) * spec.output_per_1m
    )


def check_matrix_health(
    matrix: dict[str, object], today_iso: str | None = None
) -> dict[str, object]:
    last_verified_str = str(matrix.get("last_verified", "1970-01-01"))
    ttl_days = int(matrix.get("ttl_days", 30))
    verified_date = date.fromisoformat(last_verified_str[:10])
    today = (
        date.fromisoformat(today_iso[:10])
        if today_iso is not None
        else datetime.now(timezone.utc).date()
    )
    days_old = (today - verified_date).days

    sunset_models: list[str] = []
    pareto_dominated_models: list[str] = []
    models = matrix.get("models")
    if isinstance(models, dict):
        for mid, entry in models.items():
            if not isinstance(entry, dict):
                continue
            if entry.get("status") == "sunset":
                sunset_models.append(str(mid))
            if entry.get("pareto_dominated"):
                pareto_dominated_models.append(str(mid))

    return {
        "ttl_expired": days_old > ttl_days,
        "days_old": days_old,
        "ttl_days": ttl_days,
        "last_verified": last_verified_str,
        "sunset_models": sorted(sunset_models),
        "pareto_dominated_models": sorted(pareto_dominated_models),
    }
