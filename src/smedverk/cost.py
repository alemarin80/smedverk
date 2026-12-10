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
        if r.get("billing") == "subscription" and r.get("cost_usd") is None:
            continue
        label = r["stage"]
        if by_model and r.get("model"):
            label += f" ({r['model'] if r['model'].startswith('gemini') else r['model'].split('-')[1]})"
        out[r.get("spec", "-")][label] += r.get("cost_usd") or 0
    return out


def estimate(runs: list[dict], stages: list[str]) -> float | None:
    """Median past cost of each stage, summed; None if any stage has no history."""
    total = 0.0
    for st in stages:
        costs = [r.get("cost_usd") or 0 for r in runs if r["stage"] == st and r.get("ok", True)
                 and not (r.get("billing") == "subscription" and r.get("cost_usd") is None)]
        if not costs:
            return None
        total += statistics.median(costs)
    return total


def report(spec: str | None = None) -> str:
    runs = load_runs()
    rows = per_spec(runs, by_model=True)
    unpriced: dict[str, int] = defaultdict(int)
    for r in runs:
        if r.get("billing") == "subscription" and r.get("cost_usd") is None:
            unpriced[r.get("spec", "-")] += 1
    lines = []
    for name in sorted(rows.keys() | unpriced.keys()):
        if spec and name != spec:
            continue
        parts = [f"{st} ${c:.2f}" for st, c in sorted(rows.get(name, {}).items())]
        if unpriced.get(name):
            parts.append(f"{unpriced[name]} subscription run(s), cost not estimated")
        total = f"${sum(rows[name].values()):6.2f}" if name in rows else "      —"
        lines.append(f"{name:36} {total}   {', '.join(parts)}")
    return "\n".join(lines) or "no runs logged yet"


def outliers(runs: list[dict], factor: float = 2.0, min_turns: int = 30, min_runs: int = 4) -> list[dict]:
    """Stage runs with more turns than [factor] times the median of their stage (and at least [min_turns]), most turns first.

    The cost driver is the number of turns, and a few runaway runs carry it: in sindri 5 of 34 code runs took 44-112 turns while the
    median was 16. A stage needs [min_runs] logged runs before it has a median worth comparing with.
    """
    turns: dict[str, list[int]] = defaultdict(list)
    for r in runs:
        if r.get("num_turns"):
            turns[r["stage"]].append(r["num_turns"])
    out = []
    for r in runs:
        ts = turns.get(r["stage"], [])
        n = r.get("num_turns") or 0
        if len(ts) >= min_runs and n >= min_turns and n > factor * statistics.median(ts):
            out.append({**r, "median_turns": statistics.median(ts)})
    return sorted(out, key=lambda r: -r["num_turns"])


def outliers_report(factor: float = 2.0) -> str:
    rows = outliers(load_runs(), factor)
    if not rows:
        return f"no stage run took more than {factor:g} times the median number of turns of its stage"
    lines = [f"{'turns':>5} {'median':>6}  {'stage':12} {'spec':38} {'model':>8} {'effort':>6} {'retry':>5} {'cost':>6}"]
    for r in rows:
        model = (r.get("model") or "-").split("-")[1] if "-" in (r.get("model") or "") else (r.get("model") or "-")
        amount = "     —" if r.get("billing") == "subscription" and r.get("cost_usd") is None else f"${r.get('cost_usd') or 0:>5.2f}"
        lines.append(f"{r['num_turns']:>5} {r['median_turns']:>6g}  {r['stage']:12} {str(r.get('spec', '-')):38} {model:>8} {str(r.get('effort') or '-'):>6} "
                     f"{str(r.get('retry') or '-'):>5} {amount}")
    lines.append("Open the log of the top rows in runs/ (tool_calls) to see what the turns went on: repeated edits, test runs of one failing test, reads.")
    return "\n".join(lines)
