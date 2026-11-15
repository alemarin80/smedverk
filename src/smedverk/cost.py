"""Cost and token bookkeeping from the run logs in runs/. Runs use the Claude Code login, so $ are API-equivalent estimates."""
from __future__ import annotations

import json
import statistics
from collections import defaultdict

from . import runner


def tokens_line(usage: dict | None) -> str:
    u = usage or {}
    fresh = u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0)
    return f"{fresh:,} in · {u.get('output_tokens', 0):,} out · {u.get('cache_read_input_tokens', 0):,} cached"


def load_runs() -> list[dict]:
    """Single stage runs (pipeline summaries are skipped, so nothing is counted twice)."""
    runs = []
    for f in sorted(runner.RUNS.glob("*.json")) if runner.RUNS.exists() else []:
        d = json.loads(f.read_text())
        if "pipeline" not in d and "stage" in d:
            runs.append(d)
    return runs


def per_spec(runs: list[dict], by_model: bool = False) -> dict[str, dict[str, float]]:
    """{spec: {stage: usd, ...}} (runs without a spec go under '-'); by_model labels stages like 'test (sonnet)'."""
    out: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for r in runs:
        label = r["stage"]
        if by_model and r.get("model"):
            label += f" ({r['model'] if r['model'].startswith('gemini') else r['model'].split('-')[1]})"
        out[r.get("spec", "-")][label] += r.get("cost_usd") or 0
    return out


def estimate(runs: list[dict], stages: list[str]) -> float | None:
    """Median past cost of each stage, summed; None if any stage has no history."""
    total = 0.0
    for st in stages:
        costs = [r.get("cost_usd") or 0 for r in runs if r["stage"] == st and r.get("ok", True)]
        if not costs:
            return None
        total += statistics.median(costs)
    return total


def report(spec: str | None = None) -> str:
    runs = load_runs()
    rows = per_spec(runs, by_model=True)
    lines = []
    for name in sorted(rows):
        if spec and name != spec:
            continue
        stages = ", ".join(f"{st} ${c:.2f}" for st, c in sorted(rows[name].items()))
        lines.append(f"{name:36} ${sum(rows[name].values()):6.2f}   {stages}")
    return "\n".join(lines) or "no runs logged yet"
