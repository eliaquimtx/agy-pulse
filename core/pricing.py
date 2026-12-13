from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.request
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from core.paths import get_data_dir, get_plugin_root, get_user_matrix_path

GENAI_PRICES_URL = (
    "https://raw.githubusercontent.com/pydantic/genai-prices/"
    "main/prices/new_data/v2/data_slim.json"
)
ARTIFICIAL_ANALYSIS_API_URL = "https://artificialanalysis.ai/api/v2/language/models/free"
ARTIFICIAL_ANALYSIS_CACHE_TTL_SEC = 6 * 3600
_SUPPORTED_PROVIDER_PREFIXES = ("gemini", "claude", "gpt", "o1", "o3", "o4")

_EFFORT_SUFFIX_RE = re.compile(r"-(low|medium|high|xhigh)$", re.IGNORECASE)
_VERSION_HYPHEN_RE = re.compile(r"(?<=\d)-(?=\d)")
_NOISE_SEGMENT_RE = re.compile(r"-(?:tiered|thinking|preview)(?=-|$)", re.IGNORECASE)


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


def _parse_iso_date(raw: object) -> date | None:
    if not isinstance(raw, str) or len(raw.strip()) < 10:
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError:
        return None


def load_matrix(
    matrix_json_path: Path | None = None,
    live_catalog_path: Path | None = None,
    user_matrix_path: Path | None = None,
) -> dict[str, object]:
    matrix_source = "bundled"
    user_override_older = False

    if matrix_json_path is not None:
        data: dict[str, object] = json.loads(matrix_json_path.read_text(encoding="utf-8"))
    else:
        bundled_data: dict[str, object] = json.loads(
            _default_matrix_path().read_text(encoding="utf-8")
        )
        data = bundled_data
        resolved_user = user_matrix_path if user_matrix_path is not None else get_user_matrix_path()
        if resolved_user.exists():
            try:
                user_raw = json.loads(resolved_user.read_text(encoding="utf-8"))
                if isinstance(user_raw, dict) and isinstance(user_raw.get("models"), dict):
                    bundled_dt = _parse_iso_date(bundled_data.get("last_verified"))
                    user_dt = _parse_iso_date(user_raw.get("last_verified"))
                    if user_dt is not None and (bundled_dt is None or user_dt >= bundled_dt):
                        data = user_raw
                        matrix_source = "user_override"
                    elif user_dt is not None and bundled_dt is not None and user_dt < bundled_dt:
                        user_override_older = True
            except (OSError, json.JSONDecodeError, ValueError):
                pass

    data["_matrix_source"] = matrix_source
    data["_user_override_older"] = user_override_older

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


from functools import lru_cache


@lru_cache(maxsize=512)
def _candidate_model_keys(normalized: str) -> tuple[str, ...]:
    """Generate canonical lookup candidates for raw Antigravity model IDs.

    Handles version hyphen/dot variants (claude-sonnet-5-5-medium -> claude-sonnet-5.5-medium)
    and routing markers like -tiered- (gemini-4-hydrogen-tiered-high -> gemini-4-hydrogen-high).
    """
    seen: list[str] = []

    def _add(val: str) -> None:
        cleaned = re.sub(r"-{2,}", "-", val.strip("-"))
        if cleaned and cleaned not in seen:
            seen.append(cleaned)

    _add(normalized)
    dotted = _VERSION_HYPHEN_RE.sub(".", normalized)
    _add(dotted)
    stripped = _NOISE_SEGMENT_RE.sub("", normalized)
    _add(stripped)
    _add(_VERSION_HYPHEN_RE.sub(".", stripped))
    return tuple(seen)


_SPEC_CACHE: dict[tuple[object, ...], ModelSpec] = {}


def _spec_from_entry(
    model_id: str,
    entry: dict[str, object],
    effort_override: str | None = None,
) -> ModelSpec:
    effort = effort_override or str(entry.get("effort", "unknown"))
    ck = (
        model_id,
        effort,
        entry.get("display_name"),
        entry.get("model_family"),
        entry.get("tier"),
        entry.get("pool"),
        entry.get("input_per_1m"),
        entry.get("cached_per_1m"),
        entry.get("output_per_1m"),
        entry.get("context_window"),
        entry.get("status"),
        entry.get("pareto_dominated"),
    )
    cached = _SPEC_CACHE.get(ck)
    if cached is not None:
        return cached
    spec = ModelSpec(
        model_id=model_id,
        display_name=str(entry.get("display_name", model_id)),
        model_family=str(entry.get("model_family", model_id)),
        effort=effort,
        tier=str(entry.get("tier", "unknown")),
        pool=str(entry.get("pool", _infer_pool(model_id))),
        input_per_1m=float(entry.get("input_per_1m", 0.0)),
        cached_per_1m=float(entry.get("cached_per_1m", 0.0)),
        output_per_1m=float(entry.get("output_per_1m", 0.0)),
        context_window=int(entry.get("context_window", 1_000_000)),
        status=str(entry.get("status", "active")),
        pareto_dominated=bool(entry.get("pareto_dominated", False)),
        priced=True,
    )
    if len(_SPEC_CACHE) > 512:
        _SPEC_CACHE.clear()
    _SPEC_CACHE[ck] = spec
    return spec


def resolve_model(raw_model_id: str, matrix: dict[str, object]) -> ModelSpec:
    normalized = (raw_model_id or "").strip().lower()
    models = matrix.get("models")
    if isinstance(models, dict) and normalized:
        direct = models.get(normalized)
        if isinstance(direct, dict):
            return _spec_from_entry(normalized, direct)
        candidates = _candidate_model_keys(normalized)
        for cand in candidates:
            entry = models.get(cand)
            if isinstance(entry, dict):
                return _spec_from_entry(cand, entry)

        # Fallback: match by canonical model_family (e.g. claude-haiku-4-5-medium -> claude-haiku-4.5)
        for cand in candidates:
            match = _EFFORT_SUFFIX_RE.search(cand)
            effort = match.group(1).lower() if match else None
            fam_cand = _EFFORT_SUFFIX_RE.sub("", cand) if match else cand
            if fam_cand in models and isinstance(models[fam_cand], dict):
                return _spec_from_entry(fam_cand, models[fam_cand], effort_override=effort)
            for k, entry in models.items():
                if not isinstance(entry, dict):
                    continue
                if str(entry.get("model_family") or "").strip().lower() == fam_cand:
                    return _spec_from_entry(str(k), entry, effort_override=effort)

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
    active_tier_sunset_models: list[str] = []
    pareto_dominated_models: list[str] = []
    tiers_cfg = matrix.get("tiers")
    primary_tier_ids: set[str] = set()
    if isinstance(tiers_cfg, dict):
        for t_info in tiers_cfg.values():
            if isinstance(t_info, dict) and t_info.get("primary"):
                primary_tier_ids.add(str(t_info["primary"]).strip().lower())

    models = matrix.get("models")
    if isinstance(models, dict):
        for mid, entry in models.items():
            if not isinstance(entry, dict):
                continue
            mid_l = str(mid).lower()
            if entry.get("status") == "sunset":
                sunset_models.append(str(mid))
                if mid_l in primary_tier_ids:
                    active_tier_sunset_models.append(str(mid))
            if entry.get("pareto_dominated"):
                pareto_dominated_models.append(str(mid))

    ttl_expired = days_old > ttl_days
    return {
        "ttl_expired": ttl_expired,
        "needs_attention": ttl_expired or bool(active_tier_sunset_models),
        "days_old": days_old,
        "ttl_days": ttl_days,
        "last_verified": last_verified_str,
        "source": str(matrix.get("_matrix_source") or "bundled"),
        "user_override_older": bool(matrix.get("_user_override_older", False)),
        "sunset_models": sorted(sunset_models),
        "active_tier_sunset_models": sorted(active_tier_sunset_models),
        "pareto_dominated_models": sorted(pareto_dominated_models),
    }


def _extract_price_value(raw: object) -> float | None:
    if isinstance(raw, (int, float)):
        return float(raw)
    if isinstance(raw, dict):
        for key in ("base", "price", "value"):
            val = raw.get(key)
            if isinstance(val, (int, float)):
                return float(val)
    return None


def _normalize_genai_prices_entries(
    raw_payload: object,
) -> list[dict[str, object]]:
    """Normalize pydantic/genai-prices data_slim.json into flat model records."""
    entries: list[dict[str, object]] = []

    def _consume_model(item: dict[str, object], provider_id: str = "") -> None:
        mid = str(item.get("id") or item.get("model_id") or "").strip().lower()
        if not mid:
            return
        prices_obj = item.get("prices")
        if isinstance(prices_obj, list) and prices_obj:
            first = prices_obj[0]
            prices_obj = first.get("prices", first) if isinstance(first, dict) else {}
        if not isinstance(prices_obj, dict):
            prices_obj = {}

        input_p = _extract_price_value(
            prices_obj.get("input_mtok", item.get("input_per_1m"))
        )
        output_p = _extract_price_value(
            prices_obj.get("output_mtok", item.get("output_per_1m"))
        )
        cached_p = _extract_price_value(
            prices_obj.get("cache_read_mtok", item.get("cached_per_1m"))
        )
        if input_p is None and output_p is None:
            return
        in_val = float(input_p or 0.0)
        out_val = float(output_p or 0.0)
        cached_val = float(cached_p) if cached_p is not None else round(in_val * 0.1, 6)

        ctx_raw = item.get("context_window")
        ctx_win = int(ctx_raw) if isinstance(ctx_raw, (int, float)) and ctx_raw > 0 else 1_000_000

        entries.append(
            {
                "id": mid,
                "provider": provider_id.lower(),
                "display_name": str(item.get("name") or item.get("display_name") or mid),
                "input_per_1m": round(in_val, 6),
                "cached_per_1m": round(cached_val, 6),
                "output_per_1m": round(out_val, 6),
                "context_window": ctx_win,
            }
        )

    if isinstance(raw_payload, list):
        for elem in raw_payload:
            if not isinstance(elem, dict):
                continue
            if isinstance(elem.get("models"), list):
                prov = str(elem.get("id") or "")
                for m in elem["models"]:
                    if isinstance(m, dict):
                        _consume_model(m, prov)
            else:
                _consume_model(elem)
    elif isinstance(raw_payload, dict):
        if isinstance(raw_payload.get("providers"), list):
            for prov_obj in raw_payload["providers"]:
                if isinstance(prov_obj, dict) and isinstance(prov_obj.get("models"), list):
                    prov = str(prov_obj.get("id") or "")
                    for m in prov_obj["models"]:
                        if isinstance(m, dict):
                            _consume_model(m, prov)
        elif isinstance(raw_payload.get("models"), list):
            for m in raw_payload["models"]:
                if isinstance(m, dict):
                    _consume_model(m)
        elif isinstance(raw_payload.get("models"), dict):
            for mid, m in raw_payload["models"].items():
                if isinstance(m, dict):
                    _consume_model({"id": mid, **m})

    return entries


def _infer_provider_group(model_id: str, raw_provider: str = "") -> str:
    low = f"{raw_provider} {model_id}".strip().lower()
    if "gemini" in low or "google" in low:
        return "google"
    if "claude" in low or "anthropic" in low:
        return "anthropic"
    if any(tok in low for tok in ("openai", "gpt", "o1", "o3", "o4")):
        return "openai"
    return "other"


def _estimate_reference_task_cost_usd(
    input_per_1m: float,
    output_per_1m: float,
    cached_per_1m: float | None = None,
) -> float:
    """Reference cost per typical coding-agent task (50k cached + 10k cold input + 3k output)."""
    in_p = max(0.0, float(input_per_1m or 0.0))
    out_p = max(0.0, float(output_per_1m or 0.0))
    c_p = float(cached_per_1m) if cached_per_1m is not None else round(in_p * 0.1, 6)
    return round(
        (50_000 / 1_000_000.0) * c_p
        + (10_000 / 1_000_000.0) * in_p
        + (3_000 / 1_000_000.0) * out_p,
        4,
    )


def _infer_tier_for_price(input_per_1m: float) -> str:
    if input_per_1m <= 1.75:
        return "T3"
    if input_per_1m <= 3.25:
        return "T2"
    return "T1"


def fetch_genai_prices_diff(
    matrix: dict[str, object],
    source_url: str = GENAI_PRICES_URL,
    raw_payload: dict[str, object] | list[object] | None = None,
) -> dict[str, object]:
    """Fetch pydantic/genai-prices and compute a reviewable diff without mutating matrix."""
    payload: object = raw_payload
    if payload is None:
        req = urllib.request.Request(
            source_url,
            headers={"User-Agent": "agy-pulse/0.2"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

    remote_entries = _normalize_genai_prices_entries(payload)
    models = matrix.get("models")
    matrix_models: dict[str, dict[str, object]] = (
        {
            str(k).lower(): v
            for k, v in models.items()
            if isinstance(v, dict)
        }
        if isinstance(models, dict)
        else {}
    )

    family_to_ids: dict[str, list[str]] = {}
    antigravity_families: set[str] = set()
    for mid, entry in matrix_models.items():
        fam = str(entry.get("model_family") or "").strip().lower()
        st = str(entry.get("status") or "active").strip().lower()
        if fam:
            family_to_ids.setdefault(fam, []).append(mid)
            if st in ("active", "restricted"):
                antigravity_families.add(fam)

    added: list[dict[str, object]] = []
    price_changes: list[dict[str, object]] = []
    unchanged_count = 0
    seen_added: set[str] = set()
    seen_changed: set[str] = set()
    seen_unchanged_families: dict[str, dict[str, object]] = {}

    # Prefer canonical direct providers (google, anthropic, openai) before resellers
    _CANONICAL_PROV_RANK = {"google": 0, "anthropic": 0, "openai": 0}
    remote_entries_sorted = sorted(
        remote_entries,
        key=lambda r: (_CANONICAL_PROV_RANK.get(str(r.get("provider") or "").lower(), 1), str(r.get("id") or "")),
    )

    for remote in remote_entries_sorted:
        rid = str(remote["id"])
        raw_prov = str(remote.get("provider") or "")
        prov_group = _infer_provider_group(rid, raw_prov)
        rid_dotted = _VERSION_HYPHEN_RE.sub(".", rid)
        matched_ids: list[str] = []
        if rid in matrix_models:
            matched_ids = [rid]
        elif rid_dotted in matrix_models:
            matched_ids = [rid_dotted]
        elif rid in family_to_ids:
            matched_ids = sorted(family_to_ids[rid])
        elif rid_dotted in family_to_ids:
            matched_ids = sorted(family_to_ids[rid_dotted])

        if matched_ids:
            for mid in matched_ids:
                existing = matrix_models[mid]
                ex_status = str(existing.get("status") or "active").strip().lower()
                in_agy = ex_status in ("active", "restricted")
                old_prices = {
                    "input_per_1m": round(float(existing.get("input_per_1m", 0.0)), 6),
                    "cached_per_1m": round(float(existing.get("cached_per_1m", 0.0)), 6),
                    "output_per_1m": round(float(existing.get("output_per_1m", 0.0)), 6),
                }
                new_prices = {
                    "input_per_1m": float(remote["input_per_1m"]),
                    "cached_per_1m": float(remote["cached_per_1m"]),
                    "output_per_1m": float(remote["output_per_1m"]),
                }
                if old_prices == new_prices:
                    unchanged_count += 1
                    if in_agy:
                        fam_key = str(existing.get("model_family") or mid).strip().lower()
                        if fam_key not in seen_unchanged_families:
                            disp = str(existing.get("display_name") or mid)
                            # Strip effort parenthetical for clean family-level display
                            disp_clean = re.sub(r"\s*\((?:Low|Medium|High|Xhigh)\)\s*$", "", disp, flags=re.I).strip() or disp
                            seen_unchanged_families[fam_key] = {
                                "action": "unchanged",
                                "model_id": fam_key,
                                "display_name": disp_clean,
                                "provider": _infer_provider_group(mid, raw_prov),
                                "in_antigravity": True,
                                "matrix_status": ex_status,
                                "input_per_1m": new_prices["input_per_1m"],
                                "cached_per_1m": new_prices["cached_per_1m"],
                                "output_per_1m": new_prices["output_per_1m"],
                                "est_cost_per_task_usd": _estimate_reference_task_cost_usd(
                                    new_prices["input_per_1m"],
                                    new_prices["output_per_1m"],
                                    new_prices["cached_per_1m"],
                                ),
                            }
                elif mid not in seen_changed:
                    seen_changed.add(mid)
                    price_changes.append(
                        {
                            "action": "update",
                            "model_id": mid,
                            "source_model_id": rid,
                            "display_name": str(existing.get("display_name", mid)),
                            "provider": _infer_provider_group(mid, raw_prov),
                            "in_antigravity": in_agy,
                            "matrix_status": ex_status,
                            "old": old_prices,
                            "new": new_prices,
                            "input_per_1m": new_prices["input_per_1m"],
                            "cached_per_1m": new_prices["cached_per_1m"],
                            "output_per_1m": new_prices["output_per_1m"],
                            "est_cost_per_task_usd": _estimate_reference_task_cost_usd(
                                new_prices["input_per_1m"],
                                new_prices["output_per_1m"],
                                new_prices["cached_per_1m"],
                            ),
                        }
                    )
        else:
            if not any(rid.startswith(pref) or pref in rid for pref in _SUPPORTED_PROVIDER_PREFIXES):
                continue
            # Skip noisy reseller batch/regional prefixes in added list
            if ":batch" in rid or rid.startswith(("regional.", "global.")):
                continue
            if rid in seen_added:
                continue
            seen_added.add(rid)
            match = _EFFORT_SUFFIX_RE.search(rid)
            effort = match.group(1).lower() if match else "medium"
            family = _EFFORT_SUFFIX_RE.sub("", rid) if match else rid
            in_agy_new = family in antigravity_families
            added.append(
                {
                    "action": "add",
                    "model_id": rid,
                    "display_name": str(remote["display_name"]),
                    "model_family": family,
                    "provider": prov_group,
                    "in_antigravity": in_agy_new,
                    "matrix_status": "new",
                    "effort": effort,
                    "tier": _infer_tier_for_price(float(remote["input_per_1m"])),
                    "pool": _infer_pool(rid),
                    "input_per_1m": float(remote["input_per_1m"]),
                    "cached_per_1m": float(remote["cached_per_1m"]),
                    "output_per_1m": float(remote["output_per_1m"]),
                    "est_cost_per_task_usd": _estimate_reference_task_cost_usd(
                        float(remote["input_per_1m"]),
                        float(remote["output_per_1m"]),
                        float(remote["cached_per_1m"]),
                    ),
                    "context_window": int(remote["context_window"]),
                    "status": "active",
                    "pareto_dominated": False,
                }
            )

    # Sort Antigravity-relevant items first, then alphabetically
    price_changes.sort(key=lambda x: (not bool(x.get("in_antigravity")), str(x.get("provider")), str(x.get("model_id"))))
    added.sort(key=lambda x: (not bool(x.get("in_antigravity")), str(x.get("provider")), str(x.get("model_id"))))

    providers_summary: dict[str, dict[str, int]] = {}
    for item in price_changes + added:
        pk = str(item.get("provider") or "other")
        bucket = providers_summary.setdefault(pk, {"updates": 0, "added": 0, "antigravity": 0})
        if item.get("action") == "update":
            bucket["updates"] += 1
        else:
            bucket["added"] += 1
        if item.get("in_antigravity"):
            bucket["antigravity"] += 1

    # Remove families from up-to-date list if any variant of that family has a pending price change
    changed_fams = {
        str((matrix_models.get(str(x.get("model_id") or "").lower()) or {}).get("model_family") or "").strip().lower()
        for x in price_changes
    }
    antigravity_up_to_date = sorted(
        [v for k, v in seen_unchanged_families.items() if k not in changed_fams],
        key=lambda x: (str(x.get("provider")), str(x.get("model_id"))),
    )

    antigravity_count = sum(1 for x in (price_changes + added) if x.get("in_antigravity"))
    return {
        "source_url": source_url,
        "added": added,
        "price_changes": price_changes,
        "antigravity_up_to_date": antigravity_up_to_date,
        "unchanged_count": unchanged_count,
        "antigravity_count": antigravity_count,
        "providers_summary": providers_summary,
    }


def apply_price_updates(
    matrix_json_path: Path,
    updates: list[dict[str, object]],
) -> dict[str, object]:
    """Atomically apply reviewed price updates and additions to model-matrix.json."""
    target = Path(matrix_json_path)
    data: dict[str, object] = json.loads(target.read_text(encoding="utf-8"))
    models = data.get("models")
    if not isinstance(models, dict):
        models = {}
        data["models"] = models

    added_count = 0
    updated_count = 0

    for upd in updates:
        if not isinstance(upd, dict):
            continue
        mid = str(upd.get("model_id") or "").strip().lower()
        if not mid:
            continue
        new_block = upd.get("new") if isinstance(upd.get("new"), dict) else upd
        if mid in models and isinstance(models[mid], dict):
            entry = models[mid]
            for field in ("input_per_1m", "cached_per_1m", "output_per_1m"):
                if field in new_block and new_block[field] is not None:
                    entry[field] = float(new_block[field])
            if "context_window" in upd and upd["context_window"]:
                entry["context_window"] = int(upd["context_window"])
            updated_count += 1
        else:
            match = _EFFORT_SUFFIX_RE.search(mid)
            effort = str(upd.get("effort") or (match.group(1).lower() if match else "medium"))
            family = str(upd.get("model_family") or (_EFFORT_SUFFIX_RE.sub("", mid) if match else mid))
            in_p = float(new_block.get("input_per_1m", 0.0))
            models[mid] = {
                "display_name": str(upd.get("display_name") or mid),
                "model_family": family,
                "effort": effort,
                "tier": str(upd.get("tier") or _infer_tier_for_price(in_p)),
                "pool": str(upd.get("pool") or _infer_pool(mid)),
                "input_per_1m": in_p,
                "cached_per_1m": float(new_block.get("cached_per_1m", round(in_p * 0.1, 6))),
                "output_per_1m": float(new_block.get("output_per_1m", 0.0)),
                "context_window": int(upd.get("context_window") or 1_000_000),
                "status": str(upd.get("status") or "active"),
                "pareto_dominated": bool(upd.get("pareto_dominated", False)),
            }
            added_count += 1

    today_str = datetime.now(timezone.utc).date().isoformat()
    data["last_verified"] = today_str

    fd, tmp_name = tempfile.mkstemp(
        prefix=".model-matrix-", suffix=".tmp", dir=str(target.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    return {
        "applied_count": added_count + updated_count,
        "added_count": added_count,
        "updated_count": updated_count,
        "last_verified": today_str,
        "matrix_path": str(target),
    }


def _atomic_write_text(target: Path, content: str, prefix: str = ".model-matrix-") -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=prefix, suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def validate_model_matrix(
    payload: dict[str, object],
    today_iso: str | None = None,
) -> tuple[bool, list[str], list[str]]:
    """Validate a candidate model-matrix.json payload before persisting."""
    errors: list[str] = []
    warnings: list[str] = []

    if not isinstance(payload, dict):
        return False, ["matrix payload must be a JSON object"], warnings

    schema_version = payload.get("schema_version")
    if isinstance(schema_version, bool) or not isinstance(schema_version, int) or schema_version < 1:
        errors.append("schema_version must be an integer >= 1")

    today = (
        date.fromisoformat(today_iso[:10])
        if today_iso is not None
        else datetime.now(timezone.utc).date()
    )
    verified_dt = _parse_iso_date(payload.get("last_verified"))
    if verified_dt is None:
        errors.append("last_verified must be a valid ISO date (YYYY-MM-DD)")
    elif verified_dt > today + timedelta(days=2):
        errors.append(
            f"last_verified ({verified_dt.isoformat()}) cannot be more than 2 days in the future"
        )

    ttl_days = payload.get("ttl_days")
    if isinstance(ttl_days, bool) or not isinstance(ttl_days, int) or not (7 <= ttl_days <= 180):
        errors.append("ttl_days must be an integer between 7 and 180")

    models = payload.get("models")
    if not isinstance(models, dict) or not models:
        errors.append("models must be a non-empty object")
        models = {}

    for mid, entry in models.items():
        if not isinstance(entry, dict):
            errors.append(f"model '{mid}' must be an object")
            continue
        if not str(entry.get("display_name") or "").strip():
            errors.append(f"model '{mid}' field 'display_name' must be a non-empty string")
        if not str(entry.get("model_family") or "").strip():
            errors.append(f"model '{mid}' field 'model_family' must be a non-empty string")
        effort = str(entry.get("effort") or "").strip().lower()
        if effort not in ("low", "medium", "high", "xhigh", "unknown"):
            errors.append(f"model '{mid}' has invalid effort '{effort}'")
        m_tier = str(entry.get("tier") or "").strip().upper()
        if m_tier not in ("T1", "T2", "T3", "T4"):
            errors.append(f"model '{mid}' has invalid tier '{m_tier}'")
        m_pool = str(entry.get("pool") or "").strip().lower()
        if m_pool not in ("gemini", "claude_gpt"):
            errors.append(f"model '{mid}' has invalid pool '{m_pool}'")
        for num_field in ("input_per_1m", "cached_per_1m", "output_per_1m"):
            val = entry.get(num_field)
            if isinstance(val, bool) or not isinstance(val, (int, float)) or float(val) < 0:
                errors.append(f"model '{mid}' field '{num_field}' must be a non-negative number")
        ctx = entry.get("context_window")
        if isinstance(ctx, bool) or not isinstance(ctx, int) or ctx < 32_000:
            errors.append(f"model '{mid}' field 'context_window' must be an integer >= 32000")
        status = str(entry.get("status") or "").strip().lower()
        if status not in ("active", "sunset", "deprecated", "preview", "legacy", "restricted"):
            errors.append(f"model '{mid}' has invalid status '{status}'")
        if "pareto_dominated" in entry and not isinstance(entry.get("pareto_dominated"), bool):
            errors.append(f"model '{mid}' field 'pareto_dominated' must be a boolean")

    tiers = payload.get("tiers")
    if not isinstance(tiers, dict):
        errors.append("tiers must be an object containing T1..T4")
    else:
        for tier_key in ("T1", "T2", "T3", "T4"):
            t_cfg = tiers.get(tier_key)
            if not isinstance(t_cfg, dict):
                errors.append(f"tier '{tier_key}' is missing")
                continue
            if not str(t_cfg.get("role") or "").strip():
                errors.append(f"tier '{tier_key}' field 'role' must be a non-empty string")
            primary_id = str(t_cfg.get("primary") or "").strip()
            if not primary_id:
                errors.append(f"tier '{tier_key}' primary model is required")
                continue
            m_entry = models.get(primary_id)
            if not isinstance(m_entry, dict):
                errors.append(f"tier '{tier_key}' primary '{primary_id}' is not defined in models")
                continue
            if str(m_entry.get("status") or "").strip().lower() != "active":
                errors.append(f"tier '{tier_key}' primary '{primary_id}' must have status 'active'")
            if bool(m_entry.get("pareto_dominated", False)):
                errors.append(
                    f"tier '{tier_key}' primary '{primary_id}' cannot be pareto_dominated"
                )

    return len(errors) == 0, errors, warnings


def save_user_matrix(
    matrix_payload: dict[str, object],
    markdown_summary: str = "",
    user_matrix_path: Path | None = None,
) -> dict[str, object]:
    """Validate and atomically persist a user-overridden model matrix (OTA-safe)."""
    clean_payload: dict[str, object] = {
        str(k): v for k, v in matrix_payload.items() if not str(k).startswith("_")
    }
    ok, errors, warnings = validate_model_matrix(clean_payload)
    if not ok:
        return {
            "ok": False,
            "errors": errors,
            "warnings": warnings,
        }

    target = user_matrix_path if user_matrix_path is not None else get_user_matrix_path()
    _atomic_write_text(
        target,
        json.dumps(clean_payload, indent=2, ensure_ascii=False) + "\n",
    )
    md_path: Path | None = None
    if markdown_summary.strip():
        md_path = target.with_suffix(".md")
        _atomic_write_text(md_path, markdown_summary.strip() + "\n", prefix=".model-matrix-md-")

    loaded = load_matrix(user_matrix_path=target)
    return {
        "ok": True,
        "source": str(loaded.get("_matrix_source") or "user_override"),
        "matrix_path": str(target),
        "markdown_path": str(md_path) if md_path is not None else "",
        "warnings": warnings,
        "health": check_matrix_health(loaded),
    }


def reset_user_matrix(user_matrix_path: Path | None = None) -> dict[str, object]:
    """Delete user matrix override files so the bundled release matrix becomes active."""
    target = user_matrix_path if user_matrix_path is not None else get_user_matrix_path()
    md_target = target.with_suffix(".md")
    removed: list[str] = []
    for p in (target, md_target):
        if p.exists():
            p.unlink()
            removed.append(str(p))
    loaded = load_matrix(user_matrix_path=target)
    return {
        "ok": True,
        "source": str(loaded.get("_matrix_source") or "bundled"),
        "removed": removed,
        "health": check_matrix_health(loaded),
    }


def _default_aa_cache_path() -> Path:
    return get_data_dir() / "artificial_analysis_cache.json"


def _normalize_aa_key(text: str) -> str:
    s = str(text or "").strip().lower()
    s = _VERSION_HYPHEN_RE.sub(".", s)
    s = re.sub(r"[^a-z0-9.]+", "-", s).strip("-")
    return s


def load_cached_artificial_analysis(cache_path: Path | None = None) -> dict[str, object]:
    target = cache_path if cache_path is not None else _default_aa_cache_path()
    if not target.is_file():
        return {}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def fetch_artificial_analysis_benchmarks(
    api_key: str = "",
    *,
    force: bool = False,
    cache_path: Path | None = None,
    max_pages: int = 10,
    fetcher: object = None,
) -> dict[str, object]:
    """Fetch Artificial Analysis API v2 (Free Tier) Intelligence Index & pricing with 6h local cache and 429 cooldown."""
    import time
    import urllib.error

    target = cache_path if cache_path is not None else _default_aa_cache_path()
    cached = load_cached_artificial_analysis(target)
    now_ts = time.time()
    cached_models = cached.get("models") if isinstance(cached.get("models"), list) else []
    if not force and cached_models:
        age = now_ts - float(cached.get("fetched_at_ts") or 0.0)
        if age < ARTIFICIAL_ANALYSIS_CACHE_TTL_SEC:
            return {
                "ok": True,
                "cached": True,
                "intelligence_index_version": cached.get("intelligence_index_version"),
                "models": cached_models,
                "model_count": len(cached_models),
                "fetched_at": cached.get("fetched_at") or "",
                "error": None,
                "retry_after_sec": 0,
            }

    # Respect persisted 429 rate-limit cooldown on automatic (non-forced) calls
    retry_after_ts = float(cached.get("retry_after_ts") or 0.0)
    if not force and retry_after_ts > now_ts:
        rem_sec = int(max(1, round(retry_after_ts - now_ts)))
        return {
            "ok": bool(cached_models),
            "cached": bool(cached_models),
            "intelligence_index_version": cached.get("intelligence_index_version"),
            "models": cached_models,
            "model_count": len(cached_models),
            "fetched_at": cached.get("fetched_at") or "",
            "error": "http_429",
            "retry_after_sec": rem_sec,
        }

    key = str(api_key or "").strip()
    if not key:
        if cached_models:
            return {
                "ok": True,
                "cached": True,
                "intelligence_index_version": cached.get("intelligence_index_version"),
                "models": cached_models,
                "model_count": len(cached_models),
                "fetched_at": cached.get("fetched_at") or "",
                "error": None,
                "retry_after_sec": 0,
            }
        return {
            "ok": False,
            "cached": False,
            "intelligence_index_version": None,
            "models": [],
            "model_count": 0,
            "fetched_at": "",
            "error": "missing_api_key",
            "retry_after_sec": 0,
        }

    def _default_get(url: str) -> dict[str, object]:
        req = urllib.request.Request(
            url,
            headers={
                "x-api-key": key,
                "Accept": "application/json",
                "User-Agent": "agy-pulse/1.1",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
            return raw if isinstance(raw, dict) else {}

    get_fn = fetcher if callable(fetcher) else _default_get
    collected: list[dict[str, object]] = []
    ii_version: object = None
    last_err: str | None = None
    retry_after_sec = 0

    for page in range(1, max(1, int(max_pages)) + 1):
        url = f"{ARTIFICIAL_ANALYSIS_API_URL}?page={page}"
        try:
            body = get_fn(url)
        except urllib.error.HTTPError as exc:
            last_err = f"http_{exc.code}"
            if exc.code == 429:
                ra_hdr = exc.headers.get("Retry-After") if exc.headers else None
                try:
                    retry_after_sec = max(60, int(float(ra_hdr))) if ra_hdr else 1800
                except (TypeError, ValueError):
                    retry_after_sec = 1800
            break
        except Exception as exc:
            last_err = str(exc) or "request_failed"
            break
        if not isinstance(body, dict):
            break
        if ii_version is None and body.get("intelligence_index_version") is not None:
            ii_version = body.get("intelligence_index_version")
        rows = body.get("data")
        if not isinstance(rows, list) or not rows:
            break
        for row in rows:
            if not isinstance(row, dict):
                continue
            evals = row.get("evaluations") if isinstance(row.get("evaluations"), dict) else {}
            pr = row.get("pricing") if isinstance(row.get("pricing"), dict) else {}
            creator_obj = row.get("model_creator") if isinstance(row.get("model_creator"), dict) else {}
            in_p = _extract_price_value(pr.get("price_1m_input_tokens"))
            out_p = _extract_price_value(pr.get("price_1m_output_tokens"))
            ii_val = _extract_price_value(evals.get("artificial_analysis_intelligence_index"))
            coding_val = _extract_price_value(evals.get("artificial_analysis_coding_index"))
            agentic_val = _extract_price_value(evals.get("artificial_analysis_agentic_index"))
            direct_task_cost = _extract_price_value(
                evals.get("cost_per_task_usd") or pr.get("cost_per_task_usd")
            )
            est_task = (
                round(direct_task_cost, 4)
                if direct_task_cost is not None
                else (
                    _estimate_reference_task_cost_usd(in_p or 0.0, out_p or 0.0)
                    if (in_p is not None or out_p is not None)
                    else None
                )
            )
            collected.append(
                {
                    "slug": str(row.get("slug") or "").strip().lower(),
                    "name": str(row.get("name") or "").strip(),
                    "creator": str(creator_obj.get("name") or "").strip(),
                    "intelligence_index": round(ii_val, 1) if ii_val is not None else None,
                    "coding_index": round(coding_val, 1) if coding_val is not None else None,
                    "agentic_index": round(agentic_val, 1) if agentic_val is not None else None,
                    "price_1m_input_tokens": round(in_p, 4) if in_p is not None else None,
                    "price_1m_output_tokens": round(out_p, 4) if out_p is not None else None,
                    "est_cost_per_task_usd": est_task,
                }
            )
        pag = body.get("pagination") if isinstance(body.get("pagination"), dict) else {}
        if not pag.get("has_more"):
            break

    if not collected:
        if retry_after_sec > 0:
            cooldown_payload = dict(cached) if isinstance(cached, dict) else {}
            cooldown_payload["retry_after_ts"] = now_ts + retry_after_sec
            cooldown_payload["last_error"] = last_err or "http_429"
            try:
                _atomic_write_text(
                    target,
                    json.dumps(cooldown_payload, indent=2, ensure_ascii=False) + "\n",
                    prefix=".aa-cache-",
                )
            except OSError:
                pass
        if cached_models:
            return {
                "ok": False,
                "cached": True,
                "intelligence_index_version": cached.get("intelligence_index_version"),
                "models": cached_models,
                "model_count": len(cached_models),
                "fetched_at": cached.get("fetched_at") or "",
                "error": last_err or "empty_response",
                "retry_after_sec": retry_after_sec,
            }
        return {
            "ok": False,
            "cached": False,
            "intelligence_index_version": ii_version,
            "models": [],
            "model_count": 0,
            "fetched_at": "",
            "error": last_err or "empty_response",
            "retry_after_sec": retry_after_sec,
        }

    fetched_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    cache_payload = {
        "fetched_at": fetched_iso,
        "fetched_at_ts": now_ts,
        "retry_after_ts": 0,
        "intelligence_index_version": ii_version,
        "models": collected,
    }
    try:
        _atomic_write_text(
            target,
            json.dumps(cache_payload, indent=2, ensure_ascii=False) + "\n",
            prefix=".aa-cache-",
        )
    except OSError:
        pass
    return {
        "ok": True,
        "cached": False,
        "intelligence_index_version": ii_version,
        "models": collected,
        "model_count": len(collected),
        "fetched_at": fetched_iso,
        "error": None,
    }


def match_artificial_analysis_benchmark(
    model_id: str,
    display_name: str,
    aa_models: list[dict[str, object]],
) -> dict[str, object] | None:
    """Match a local model_id/display_name against cached Artificial Analysis v2 entries."""
    if not aa_models:
        return None
    mid_norm = _normalize_aa_key(model_id)
    base_norm = _normalize_aa_key(_EFFORT_SUFFIX_RE.sub("", str(model_id or "").strip().lower()))
    disp_norm = _normalize_aa_key(display_name)
    candidates = [k for k in (mid_norm, disp_norm, base_norm) if k]
    if not candidates:
        return None

    # Pass 1: exact slug or name match
    for item in aa_models:
        slug_k = _normalize_aa_key(str(item.get("slug") or ""))
        name_k = _normalize_aa_key(str(item.get("name") or ""))
        for cand in candidates:
            if cand and (cand == slug_k or cand == name_k):
                return item

    # Pass 2: prefix/base containment match (longest matching slug wins)
    best: dict[str, object] | None = None
    best_len = 0
    for item in aa_models:
        slug_k = _normalize_aa_key(str(item.get("slug") or ""))
        if not slug_k or len(slug_k) < 5:
            continue
        if base_norm and (slug_k.startswith(base_norm) or base_norm.startswith(slug_k)):
            if len(slug_k) > best_len:
                best = item
                best_len = len(slug_k)
    return best


def build_refresh_models_prompt() -> str:
    """Return the standardized copyable prompt for LLM-driven model matrix recalibration."""
    return (
        "Execute the model-cost-router recalibration protocol "
        "(`skills/model-cost-router/references/refresh-models-protocol.md`) to refresh my Antigravity model matrix:\n"
        "1. Call `agy-pulse_telemetry:get_model_matrix(include_legacy=True)` to inspect the current active matrix, "
        "empirical first-pass rates, quota burn, and HierTS winners.\n"
        "2. Research current Antigravity-available models, pricing (input/cached/output per 1M tokens), "
        "context windows, Artificial Analysis / Terminal-Bench benchmarks, practical Antigravity coding leaderboards "
        "(e.g. `aicodingdaily.com/leaderboard`: score, cost/prompt, weekly allowance %, bug-finding), and provider "
        "tool-call/structured-output error rates via web search.\n"
        "3. Separate deep reasoning/debugging from well-specified coding execution before flagging `pareto_dominated`, "
        "then present a clear Before x Proposed comparison table (tiers T1-T4, pricing deltas, newly added, promoted, "
        "or sunset models) and ask for my confirmation before saving.\n"
        "4. After I confirm, persist the updated OTA-safe user matrix by calling "
        "`agy-pulse_telemetry:update_model_matrix(matrix_json=..., markdown_summary=...)`."
    )
