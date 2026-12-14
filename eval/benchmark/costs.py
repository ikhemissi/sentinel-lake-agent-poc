"""Prices a run from its telemetry with the public list prices of eval/pricing.json (no customer discount), and
summarises repeated runs (min, median, max)."""

import json
from dataclasses import dataclass
from pathlib import Path
from statistics import median

MILLION = 1_000_000


@dataclass(frozen=True)
class Pricing:
    input_per_million: float
    cached_input_per_million: float
    output_per_million: float
    lake_per_gb_analyzed: float


def load_pricing(path: Path) -> Pricing:
    data = json.loads(path.read_text())
    return Pricing(
        input_per_million=data["model"]["input_per_million_tokens"],
        cached_input_per_million=data["model"]["cached_input_per_million_tokens"],
        output_per_million=data["model"]["output_per_million_tokens"],
        lake_per_gb_analyzed=data["lake_query"]["per_gb_analyzed"],
    )


def model_cost(pricing: Pricing, input_tokens: int, cached_input_tokens: int, output_tokens: int) -> float:
    """Cached input tokens are part of the input tokens, billed at the cached price."""
    uncached_input = input_tokens - cached_input_tokens
    return (
        uncached_input * pricing.input_per_million
        + cached_input_tokens * pricing.cached_input_per_million
        + output_tokens * pricing.output_per_million
    ) / MILLION


def lake_cost_upper_bound(pricing: Pricing, lake_queries: int, lake_data_gb: float) -> float:
    """The data analyzed per lake query isn't reported (GOTCHAS G11): bound it by all the lake data, per query."""
    return lake_queries * lake_data_gb * pricing.lake_per_gb_analyzed


def spread(values: list[float]) -> tuple[float, float, float]:
    """(min, median, max) of repeated runs."""
    return min(values), median(values), max(values)
