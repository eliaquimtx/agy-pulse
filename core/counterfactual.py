from __future__ import annotations

from core import pricing


def compute_savings(
    actual_usd: float,
    input_tokens: int,
    cache_read_tokens: int,
    output_tokens: int,
    baseline_model_id: str,
    matrix: dict[str, object],
) -> dict[str, float]:
    baseline_spec = pricing.resolve_model(baseline_model_id, matrix)
    baseline_usd = pricing.compute_cost_usd(
        baseline_spec, input_tokens, cache_read_tokens, output_tokens
    )
    savings_usd = baseline_usd - float(actual_usd)
    savings_pct = (savings_usd / baseline_usd * 100.0) if baseline_usd > 0.0 else 0.0
    return {
        "baseline_usd": baseline_usd,
        "savings_usd": savings_usd,
        "savings_pct": savings_pct,
    }
