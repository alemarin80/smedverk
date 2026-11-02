"""Evals: frozen tickets and a metrics dashboard.

A ticket is an approved spec copied into the product's `evals/tickets/`, so later edits to the live spec never change it.
The dashboard is read from the pipeline summaries in `.smedverk/runs/` (free, no agent): per model, how many runs, what
they cost, how many revisions they needed, and how often they passed.
"""
from __future__ import annotations

import html
import json
import shutil
import statistics
from collections import defaultdict
from pathlib import Path

from . import runner

TICKETS = "evals/tickets"


def freeze(spec: Path) -> Path:
    dest = runner.REPO / TICKETS / spec.name
    if dest.exists():
        raise FileExistsError(f"already frozen: {dest.relative_to(runner.REPO)}")
    if "Status: approved" not in spec.read_text():
        raise ValueError("only approved specs can be frozen")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(spec, dest)
    dest.chmod(0o444)
    return dest


def tickets() -> list[str]:
    d = runner.REPO / TICKETS
    return sorted(p.name for p in d.glob("*.md")) if d.exists() else []


def rows() -> list[dict]:
    """One row per finished pipeline run (spec, tests or code stage group)."""
    out = []
    for f in sorted(runner.RUNS.glob("*.json")) if runner.RUNS.exists() else []:
        d = json.loads(f.read_text())
        if "pipeline" not in d:
            continue
        model = d.get("coder_model") or d.get("author_model") or "?"
        out.append({"when": (d.get("finished_at") or "")[:16].replace("T", " "), "spec": d.get("spec", "-"),
                    "stage": d["pipeline"], "model": model.replace("claude-", ""),
                    "cost": d.get("cost_usd") or 0, "secs": d.get("duration_s") or 0,
                    "revisions": d.get("revisions") or 0, "pass": d.get("final_verdict") == "pass" and not d.get("blocked"),
                    "frozen": d.get("spec") in tickets()})
    return out


def summary(rs: list[dict]) -> list[dict]:
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in rs:
        groups[(r["stage"], r["model"])].append(r)
    return [{"stage": s, "model": m, "runs": len(g), "pass_rate": sum(x["pass"] for x in g) / len(g),
             "cost": statistics.mean(x["cost"] for x in g), "secs": statistics.mean(x["secs"] for x in g),
             "revisions": statistics.mean(x["revisions"] for x in g)} for (s, m), g in sorted(groups.items())]


def dashboard() -> str:
    rs = rows()
    e = html.escape
    srows = "".join(f"<tr><td>{e(s['stage'])}</td><td>{e(s['model'])}</td><td>{s['runs']}</td><td>{s['pass_rate']:.0%}</td>"
                    f"<td>${s['cost']:.2f}</td><td>{s['secs']:.0f}s</td><td>{s['revisions']:.1f}</td></tr>" for s in summary(rs))
    rrows = "".join(f"<tr><td>{e(r['when'])}</td><td>{e(r['spec'])}{' ❄' if r['frozen'] else ''}</td><td>{e(r['stage'])}</td>"
                    f"<td>{e(r['model'])}</td><td>{'pass' if r['pass'] else 'FAIL'}</td><td>${r['cost']:.2f}</td>"
                    f"<td>{r['secs']:.0f}s</td><td>{r['revisions']}</td></tr>" for r in reversed(rs))
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smedverk metrics</title>
<style>:root{{color-scheme:light dark}}body{{font:15px system-ui;margin:2rem auto;max-width:60rem;padding:0 1rem}}
table{{border-collapse:collapse;width:100%;margin:.5rem 0 2rem}}th,td{{text-align:left;padding:.3rem .6rem;border-bottom:1px solid #8884}}</style>
<h1>Smedverk metrics</h1>
<p>{len(rs)} pipeline runs · {len(tickets())} frozen tickets (❄). $ are API-equivalent estimates.</p>
<h2>By stage and model</h2>
<table><tr><th>Stage<th>Model<th>Runs<th>Pass rate<th>Avg cost<th>Avg time<th>Avg revisions</tr>{srows}</table>
<h2>All runs</h2>
<table><tr><th>When<th>Spec<th>Stage<th>Model<th>Result<th>Cost<th>Time<th>Revisions</tr>{rrows}</table>"""


def write_dashboard() -> Path:
    out = runner.REPO / runner.CFG.state / "dashboard.html"
    out.write_text(dashboard())
    return out
