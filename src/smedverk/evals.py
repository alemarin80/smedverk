"""Evals: frozen tickets and a metrics dashboard.

A ticket is an approved spec copied into the product's `evals/tickets/`, so later edits to the live spec never change it.
The dashboard is read from the pipeline summaries in `.smedverk/runs/` (free, no agent): per model, how many runs, what
they cost, how many revisions they needed, and how often they passed.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from . import runner

TICKETS = "evals/tickets"      # approved specs, frozen (the reference answer)
INPUTS = "evals/inputs"        # what a human wrote before the spec stage: the input of a re-run, plus the commit to run it on
RESULTS = "evals/results.jsonl"


def _git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd or runner.REPO, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def _first_commit_of(name: str) -> str:
    """The commit that first added specs/<name>: the human's draft, before any agent wrote criteria."""
    out = _git("log", "--diff-filter=A", "--reverse", "--format=%H", "--", f"{runner.CFG.specs}/{name}")
    return out.splitlines()[0] if out else ""


def _strip_criteria(text: str) -> str:
    keep, skip = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            skip = line.startswith("## Acceptance criteria")
            if skip:
                keep += [line, ""]
                continue
        if not skip:
            keep.append(line)
    return re.sub(r"^Status: \w+", "Status: draft", "\n".join(keep) + "\n", count=1, flags=re.M)


def freeze(spec: Path) -> Path:
    dest = runner.REPO / TICKETS / spec.name
    if dest.exists():
        raise FileExistsError(f"already frozen: {dest.relative_to(runner.REPO)}")
    if "Status: approved" not in spec.read_text():
        raise ValueError("only approved specs can be frozen")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(spec, dest)
    dest.chmod(0o444)
    # the re-run input: the spec as first committed (the human's draft), else the approved spec without its criteria
    sha = _first_commit_of(spec.name)
    draft = _git("show", f"{sha}:{runner.CFG.specs}/{spec.name}") if sha else ""
    if "## Acceptance criteria" not in draft or re.search(r"^- \*\*AC-", draft, re.M):
        draft = _strip_criteria(spec.read_text())
    inp = runner.REPO / INPUTS
    inp.mkdir(parents=True, exist_ok=True)
    (inp / spec.name).write_text(draft if draft.endswith("\n") else draft + "\n")
    (inp / f"{spec.stem}.json").write_text(json.dumps({"base": sha or _git("rev-parse", "HEAD")}) + "\n")
    return dest


def tickets() -> list[str]:
    d = runner.REPO / TICKETS
    return sorted(p.name for p in d.glob("*.md")) if d.exists() else []


def rows() -> list[dict]:
    """One row per finished pipeline run (spec, tests or code stage group)."""
    from . import config
    out = []
    files = [f for p in product_dirs() for f in sorted((p / config.load(p).state / "runs").glob("*.json"))]
    for f in files:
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


CHANGES = runner.SMEDVERK / "docs" / "efficiency-changes.json"   # the efficiency log in machine form (ids match docs/EFFICIENCY.md)


def load_changes() -> list[dict]:
    return json.loads(CHANGES.read_text()) if CHANGES.exists() else []


def _local(at: str) -> str:
    return at[:16].replace("T", " ")


def change_effects(rs: list[dict], changes: list[dict]) -> list[dict]:
    """Per change: average cost of its stages' pipeline runs before and after the change commit (same clock as the run logs)."""
    out = []
    for c in changes:
        if not c.get("stages") or not c.get("at"):
            continue
        mine = [r for r in rs if r["stage"] in c["stages"]]
        before = [r["cost"] for r in mine if r["when"] < _local(c["at"])]
        after = [r["cost"] for r in mine if r["when"] >= _local(c["at"])]
        out.append({"id": c["id"], "title": c["title"], "stages": c["stages"], "n_before": len(before), "n_after": len(after),
                    "before": statistics.mean(before) if before else None, "after": statistics.mean(after) if after else None})
    return out


def _marker_layout(marks: list[tuple[float, str, str]], T: int, H: int, B: int, W: int) -> tuple[str, int, int]:
    """Dashed lines and non-overlapping E-labels for efficiency changes.

    Changes that fall at the same x share one label that lists every id ("E07 E08 E09"; the tooltip adds the titles). Labels go on the first
    row where they do not touch the previous label of that row; the top margin T and the height H grow by the rows used.
    A label that would run past the right edge W goes to the left of its line. Returns (svg, T, H)."""
    groups: dict[float, list[tuple[str, str]]] = {}
    for mx, cid, t in marks:
        groups.setdefault(round(mx, 1), []).append((cid, t))
    rows_end: list[float] = []
    placed = []
    for mx, lst in sorted(groups.items()):
        label = " ".join(cid for cid, _ in lst)
        w = len(label) * 6.2 + 4
        left_side = mx + 2 + w > W
        start, end = (mx - 2 - w, mx - 2) if left_side else (mx + 2, mx + 2 + w)
        r = next((i for i, e in enumerate(rows_end) if e <= start), None)
        if r is None:
            rows_end.append(0.0)
            r = len(rows_end) - 1
        rows_end[r] = end
        placed.append((mx, lst, label, r, left_side))
    need = 12 + 10 * max(len(rows_end), 1)
    extra = max(0, need - T)
    T, H = T + extra, H + extra
    svg = "".join(
        f'<line class="chg" x1="{mx:.1f}" x2="{mx:.1f}" y1="{T}" y2="{H - B}"><title>{html.escape("; ".join(c + ": " + t for c, t in lst))}</title></line>'
        f'<text class="axis" x="{mx - 2 if ls else mx + 2:.1f}" y="{T - 6 - 10 * r}"{" text-anchor=\"end\"" if ls else ""}>{html.escape(label)}</text>' for mx, lst, label, r, ls in placed)
    return svg, T, H



def stage_chart(stage: str, rs: list[dict], changes: list[dict]) -> str:
    """Cost per pipeline run, in run order, with a dashed marker where each change for this stage was committed."""
    pts = sorted((r for r in rs if r["stage"] == stage), key=lambda r: r["when"])
    if not pts:
        return ""
    W, H, L, B, T, R = 640, 190, 44, 26, 22, 12
    top = max(max(r["cost"] for r in pts), 0.5) * 1.1
    n = len(pts)
    x = lambda i: L + (W - L - R) * (i / max(n - 1, 1) if n > 1 else 0.5)
    marks = []
    for c in changes:
        if stage in c.get("stages", []) and c.get("at"):
            k = sum(1 for r in pts if r["when"] < _local(c["at"]))
            if 0 < k < n or k == n:
                mx = x(k - 0.5) if 0 < k <= n else L
                marks.append((mx, c["id"], c["title"]))
    ml, T, H = _marker_layout(marks, T, H, B, W)
    y = lambda v: T + (H - T - B) * (1 - v / top)
    g = [f'<line class="grid" x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}"/><text class="axis" x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end">${v:.0f}</text>'
         for v in range(0, int(top) + 1, max(1, int(top // 4)))]
    line = " ".join(f"{x(i):.1f},{y(r['cost']):.1f}" for i, r in enumerate(pts))
    dots = "".join(f'<circle class="pt{" fail" if not r["pass"] else ""}" cx="{x(i):.1f}" cy="{y(r["cost"]):.1f}" r="4"><title>{html.escape(r["when"] + " " + r["spec"])} · ${r["cost"]:.2f} · {r["revisions"]} rev</title></circle>'
                   for i, r in enumerate(pts))
    return (f'<figure><figcaption>{html.escape(stage)}: cost per run (oldest left; dashed line = efficiency change committed)</figcaption>'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Cost per {html.escape(stage)} run">{"".join(g)}{ml}'
            f'<polyline class="ln" points="{line}"/>{dots}</svg></figure>')


def product_dirs() -> list[Path]:
    from . import products
    return products.listing(runner.SMEDVERK)


def spec_rows() -> list[dict]:
    """One row per spec over every known product (see products.py): total cost by stage, turns, criteria, human stops."""
    from . import config
    from .lint import criteria
    out = []
    for p in product_dirs():
        cfg = config.load(p)
        runs_dir = p / cfg.state / "runs"
        if not runs_dir.exists():
            continue
        by: dict = {}
        for f in sorted(runs_dir.glob("*.json")):
            try:
                d = json.loads(f.read_text())
            except ValueError:
                continue
            if "pipeline" in d or "stage" not in d or not d.get("spec"):
                continue
            if d.get("billing") == "subscription" and d.get("cost_usd") is None:
                continue
            s = by.setdefault(d["spec"], {"cost": 0.0, "stages": defaultdict(float), "turns": 0, "first": d.get("started_at") or ""})
            s["cost"] += d.get("cost_usd") or 0
            s["stages"][d["stage"]] += d.get("cost_usd") or 0
            s["turns"] += d.get("num_turns") or 0
            s["first"] = min(s["first"], d.get("started_at") or s["first"])
        stops: dict = defaultdict(int)
        logged: set = set()
        of = runs_dir / "outcomes.jsonl"
        if of.exists():
            for line in of.read_text().splitlines():
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                logged.add(o["spec"])
                stops[o["spec"]] += o["outcome"] == "stopped"
        for spec, s in by.items():
            sp = p / cfg.specs / spec
            n = len(criteria(sp.read_text())) if sp.exists() else 0
            out.append({"product": p.name, "spec": spec, "criteria": n, "cost": s["cost"], "stages": dict(s["stages"]),
                        "turns": s["turns"], "first": s["first"], "stops": stops[spec] if spec in logged else None})
    return sorted(out, key=lambda r: r["first"])


def spec_cost_chart(specs: list[dict], changes: list[dict]) -> str:
    """Total cost per spec in time order, a dashed marker where each efficiency change was committed."""
    if not specs:
        return ""
    W, H, L, B, T, R = 720, 220, 44, 30, 26, 12
    top = max(r["cost"] for r in specs) * 1.1
    n = len(specs)
    x = lambda i: L + (W - L - R) * (i / max(n - 1, 1) if n > 1 else 0.5)
    firsts = [r["first"][:16].replace("T", " ") for r in specs]
    mlist = []
    for c in (c for c in changes if c.get("at")):
        k = sum(1 for f in firsts if f < _local(c["at"]))
        if 0 < k < n:
            mlist.append((x(k - 0.5), c["id"], c["title"]))
    marks, T, H = _marker_layout(mlist, T, H, B, W)
    y = lambda v: T + (H - T - B) * (1 - v / top)
    grid = "".join(f'<line class="grid" x1="{L}" x2="{W - R}" y1="{y(v):.1f}" y2="{y(v):.1f}"/><text class="axis" x="{L - 6}" y="{y(v) + 4:.1f}" text-anchor="end">${v:.0f}</text>'
                   for v in range(0, int(top) + 1, max(1, int(top // 4))))
    line = " ".join(f"{x(i):.1f},{y(r['cost']):.1f}" for i, r in enumerate(specs))
    dots = "".join(f'<circle class="pt" cx="{x(i):.1f}" cy="{y(r["cost"]):.1f}" r="4"><title>{html.escape(r["product"] + " " + r["spec"])} · ${r["cost"]:.2f} · {r["criteria"]} criteria</title></circle>'
                   for i, r in enumerate(specs))
    return (f'<figure><figcaption>Total cost per spec, oldest left (all products); dashed line = efficiency change committed</figcaption>'
            f'<svg viewBox="0 0 {W} {H}" role="img" aria-label="Total cost per spec">{grid}{marks}<polyline class="ln" points="{line}"/>{dots}</svg></figure>')


def dashboard() -> str:
    from statistics import mean
    specs = spec_rows()
    changes = load_changes()
    e = html.escape
    srows_ = "".join(
        f"<tr><td>{e(r['product'])}</td><td>{e(r['spec'].removesuffix('.md'))}</td><td>{r['criteria'] or '-'}</td><td>${r['cost']:.2f}</td>"
        f"<td>{e(' '.join(f'{k} ${v:.2f}' for k, v in sorted(r['stages'].items())))}</td><td>{r['turns']}</td>"
        f"<td>{'-' if r['stops'] is None else r['stops']}</td></tr>" for r in reversed(specs))
    recent = [r for r in specs if r["first"][:10] >= "2026-11-09"]
    old = [r for r in specs if r["first"][:10] < "2026-11-09"]
    lead = (f"<p>{len(specs)} specs in {len({r['product'] for r in specs})} products, ${sum(r['cost'] for r in specs):.2f} in total. "
            + (f"Specs since the efficiency changes (from 9 Nov): {len(recent)}, average ${mean(r['cost'] for r in recent):.2f}. " if recent else "")
            + (f"Before: {len(old)}, average ${mean(r['cost'] for r in old):.2f}. " if old else "")
            + "'Human stops' are counted from when the factory started logging them; '-' means not logged.</p>")
    rs = rows()
    changes = load_changes()
    e = html.escape
    charts = "".join(stage_chart(st, rs, changes) for st in ("spec", "tests", "code"))
    fmt = lambda v: "-" if v is None else f"${v:.2f}"
    erows = "".join(f"<tr><td>{e(x['id'])}</td><td>{e(x['title'].replace('`', '')[:90])}</td><td>{e(', '.join(x['stages']))}</td>"
                    f"<td>{fmt(x['before'])} ({x['n_before']})</td><td>{fmt(x['after'])} ({x['n_after']})</td></tr>" for x in change_effects(rs, changes))
    srows = "".join(f"<tr><td>{e(s['stage'])}</td><td>{e(s['model'])}</td><td>{s['runs']}</td><td>{s['pass_rate']:.0%}</td>"
                    f"<td>${s['cost']:.2f}</td><td>{s['secs']:.0f}s</td><td>{s['revisions']:.1f}</td></tr>" for s in summary(rs))
    rrows = "".join(f"<tr><td>{e(r['when'])}</td><td>{e(r['spec'])}{' ❄' if r['frozen'] else ''}</td><td>{e(r['stage'])}</td>"
                    f"<td>{e(r['model'])}</td><td>{'pass' if r['pass'] else 'FAIL'}</td><td>${r['cost']:.2f}</td>"
                    f"<td>{r['secs']:.0f}s</td><td>{r['revisions']}</td></tr>" for r in reversed(rs))
    return f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Smedverk metrics</title>
<style>:root{{color-scheme:light dark}}body{{font:15px system-ui;margin:2rem auto;max-width:60rem;padding:0 1rem}}
table{{border-collapse:collapse;width:100%;margin:.5rem 0 2rem}}th,td{{text-align:left;padding:.3rem .6rem;border-bottom:1px solid #8884}}
:root{{--ink2:#52514e;--s1:#2a78d6;--bad:#c4321f}}@media (prefers-color-scheme:dark){{:root{{--ink2:#c3c2b7;--s1:#3987e5;--bad:#ef6b57}}}}
figure{{margin:1rem 0}}figcaption{{color:var(--ink2);font-size:13px}}svg{{width:100%;height:auto}}
.grid{{stroke:#8884}}.axis{{fill:var(--ink2);font-size:10px}}.chg{{stroke:var(--ink2);stroke-dasharray:4 3;stroke-width:1}}
.ln{{fill:none;stroke:var(--s1);stroke-width:2}}.pt{{fill:var(--s1)}}.pt.fail{{fill:var(--bad)}}</style>
<h1>Smedverk metrics</h1>
<p>{len(rs)} pipeline runs · {len(tickets())} frozen tickets (❄). Dollar totals include recorded charges and API-equivalent estimates; Codex subscription reviews have no estimate and are excluded.</p>
<h2>All specs</h2>
{lead}
{spec_cost_chart(specs, changes)}
<table><tr><th>Product<th>Spec<th>Criteria<th>Total<th>By stage<th>Turns<th>Human stops</tr>{srows_}</table>
<h2>Cost per run, with efficiency changes</h2>
{charts}
<h2>Before and after each change</h2>
<p>Average cost of the affected stage's runs before and after the change commit (runs in brackets). Few runs means no conclusion yet; other changes overlap in time.</p>
<table><tr><th>ID<th>Change<th>Stages<th>Before<th>After</tr>{erows}</table>
<h2>By stage and model</h2>
<table><tr><th>Stage<th>Model<th>Runs<th>Pass rate<th>Avg cost<th>Avg time<th>Avg revisions</tr>{srows}</table>
<h2>All runs</h2>
<table><tr><th>When<th>Spec<th>Stage<th>Model<th>Result<th>Cost<th>Time<th>Revisions</tr>{rrows}</table>"""


def write_dashboard() -> Path:
    out = Path.home() / ".config" / "smedverk" / "dashboard.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(dashboard())
    return out


# ---- controlled re-runs: the same frozen ticket through the spec stage on a chosen model ----

def _run_spec(work: Path, spec: Path, model: str, review_model: str) -> dict:
    env = {**os.environ, "SMEDVERK_PRODUCT": str(work), "SMEDVERK_YES": "1"}
    p = subprocess.run([sys.executable, "-m", "smedverk.evalrun", str(spec), model, review_model],
                       env=env, capture_output=True, text=True, timeout=1800)
    for line in reversed(p.stdout.splitlines()):
        if line.startswith("EVALRESULT "):
            return json.loads(line[len("EVALRESULT "):])
    raise RuntimeError("the spec stage produced no result: " + (p.stderr or p.stdout)[-300:])


def run_ticket(name: str, model: str, review_model: str, label: str = "") -> dict:
    """Re-runs one frozen ticket's spec stage in a throwaway git worktree at the commit where the ticket began."""
    inp = runner.REPO / INPUTS
    draft, meta = inp / name, inp / f"{Path(name).stem}.json"
    if not draft.exists() or not meta.exists():
        raise FileNotFoundError(f"{name} has no re-run input; freeze it again with `smedverk eval freeze`")
    base = json.loads(meta.read_text())["base"]
    work = Path(tempfile.mkdtemp(prefix="smedverk-eval-"))
    try:
        subprocess.run(["git", "worktree", "add", "--detach", str(work / "repo"), base], cwd=runner.REPO, check=True, capture_output=True)
        repo = work / "repo"
        spec = repo / runner.CFG.specs / name
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(draft.read_text())
        t0 = time.time()
        res = _run_spec(repo, spec, model, review_model)
    finally:
        subprocess.run(["git", "worktree", "remove", "--force", str(work / "repo")], cwd=runner.REPO, capture_output=True)
        shutil.rmtree(work, ignore_errors=True)
    row = {"when": dt.datetime.now().isoformat(timespec="seconds"), "ticket": name, "stage": "spec", "model": model,
           "review_model": review_model, "label": label, "secs": round(time.time() - t0), **res}
    out = runner.REPO / RESULTS
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a") as f:
        f.write(json.dumps(row) + "\n")
    return row


def results() -> list[dict]:
    f = runner.REPO / RESULTS
    return [json.loads(l) for l in f.read_text().splitlines() if l.strip()] if f.exists() else []


def compare(rs: list[dict] | None = None) -> str:
    """Per ticket and per model: the same input, so differences come from the model. Plain text."""
    rs = results() if rs is None else rs
    if not rs:
        return "no controlled runs yet (smedverk eval run --model <model>)"
    models = sorted({r["model"] for r in rs})
    short = lambda m: m.replace("claude-", "")
    lines = [f"{'ticket':36}" + "".join(f"{short(m):>34}" for m in models)]
    by: dict = defaultdict(dict)
    for r in rs:
        by[r["ticket"]][r["model"]] = r        # the latest run per ticket and model wins
    for t in sorted(by):
        cells = []
        for m in models:
            r = by[t].get(m)
            cells.append("-" if not r else f"${r['cost_usd']:.2f} {r['revisions']}rev {sum((r.get('criteria_by_tag') or {}).values())}AC {r['final_verdict']}")
        lines.append(f"{t:36}" + "".join(f"{c:>34}" for c in cells))
    avg = []
    for m in models:
        g = [by[t][m] for t in by if m in by[t]]
        avg.append(f"${statistics.mean(x['cost_usd'] for x in g):.2f} avg, {sum(x['final_verdict'] == 'pass' for x in g)}/{len(g)} pass")
    lines.append(f"{'average':36}" + "".join(f"{a:>34}" for a in avg))
    return "\n".join(lines)
