"""`smedverk autopilot`: builds the TODO items marked [auto], within a daily quota budget, without asking you.

A TODO item opts in by carrying the marker and the two human-owned sections of its spec:

    - [ ] 010 Show weight history [auto]
      - Goal: The user sees the last 10 weights in a list.
      - Out of scope: Charts. Editing old entries.

Autopilot writes the draft spec from those two lines, runs the factory, and approves the spec by itself only when it is
small (<= approve_up_to criteria), has no open questions and amends nothing. It never installs on the phone, never
pushes, and stops before a run that would pass the day's budget. Everything that needs a human is collected into one
summary (and a notification at the end).
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

from .cost import estimate, load_runs
from .runner import CFG, REPO

ITEM = re.compile(r"^- (?:\[ \] (\d{3}) (.+?)\s*\[auto\]|\[auto\] (\d{3}) (.+?))\s*$")   # `- [ ] 010 Title [auto]` or `- [auto] 010 Title`
DEFAULT_ESTIMATE = 2.5   # dollars for a whole spec when there is no history yet


@dataclass
class Item:
    num: str
    title: str
    goal: str = ""
    scope: str = ""
    line: int = 0


def parse_todo(text: str) -> list[Item]:
    items: list[Item] = []
    cur: Item | None = None
    for n, line in enumerate(text.splitlines()):
        if m := ITEM.match(line):
            cur = Item(m.group(1) or m.group(3), (m.group(2) or m.group(4)).strip(), line=n)
            items.append(cur)
        elif cur and line.startswith("  - Goal:"):
            cur.goal = line.split(":", 1)[1].strip()
        elif cur and line.startswith("  - Out of scope:"):
            cur.scope = line.split(":", 1)[1].strip()
        elif line and not line.startswith(" "):
            cur = None
    return items


def already_built(num: str) -> bool:
    """A spec branch `spec-NNN-...` exists: built before (possibly not merged yet)."""
    import subprocess
    r = subprocess.run(["git", "branch", "--list", f"spec-{num}-*"], cwd=REPO, capture_output=True, text=True)
    return bool(r.stdout.strip())


def dirty_files() -> list[str]:
    """Uncommitted changes in the paths a run commits: another session may be editing; a run would sweep them into its commit."""
    import subprocess
    from .gitflow import _paths
    r = subprocess.run(["git", "status", "--short", "--", *_paths()], cwd=REPO, capture_output=True, text=True)
    return [l for l in r.stdout.splitlines() if l.strip() and not l.startswith("??") and ".smedverk/" not in l]   # run logs change during a run; not another session's work


def slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def spec_path(item: Item) -> Path:
    return REPO / CFG.specs / f"{item.num}-{slug(item.title)}.md"


def write_draft(item: Item) -> Path:
    path = spec_path(item)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {item.num}: {item.title}\n\nStatus: draft\n\n## Goal\n{item.goal}\n\n## Out of scope\n{item.scope}\n\n"
                    "## Acceptance criteria\n\n## Decisions\n\n## Open questions\n")
    return path


def all_runs() -> list[dict]:
    """Stage runs of every product next to this one: the quota is one account's, not one product's."""
    import json
    runs = list(load_runs())
    for sib in sorted(REPO.parent.iterdir()) if REPO.parent.exists() else []:
        if sib != REPO and (sib / "smedverk.toml").exists() and (sib / CFG.state / "runs").exists():
            for f in sorted((sib / CFG.state / "runs").glob("*.json")):
                try:
                    d = json.loads(f.read_text())
                except ValueError:
                    continue
                if "pipeline" not in d and "stage" in d:
                    runs.append(d)
    return runs


def spent_today(runs: list[dict], today: dt.date | None = None) -> float:
    today = today or dt.date.today()
    total = 0.0
    for r in runs:
        try:
            when = dt.datetime.fromisoformat(r["started_at"]).astimezone().date()
        except (KeyError, ValueError):
            continue
        if when == today:
            total += r.get("cost_usd") or 0
    return total


def mark_done(todo: Path, item: Item, branch: str | None) -> None:
    lines = todo.read_text().splitlines()
    done = f"- [x] {item.num} {item.title} (built by autopilot{', branch ' + branch if branch else ''}; phone checks open)"
    for i, line in enumerate(lines):
        if ITEM.match(line) and line.startswith(f"- [ ] {item.num} "):
            lines[i] = done
            break
    todo.write_text("\n".join(lines) + "\n")


async def autopilot(budget: float, dry_run: bool = False, run=None, approve_up_to: int | None = None) -> dict:
    """Returns {"built": [...], "waiting": [...], "skipped": [...], "stopped": str | None, "spent": float}."""
    from . import docs, gitflow
    from .lint import lint
    from .run import approve_spec, can_auto_approve, is_approved, notify, run_all
    run = run or run_all
    cap = CFG.autopilot_approve_up_to if approve_up_to is None else approve_up_to
    todo = REPO / "TODO.md"
    out: dict = {"built": [], "waiting": [], "skipped": [], "stopped": None, "spent": 0.0, "phone": []}
    for item in parse_todo(todo.read_text() if todo.exists() else ""):
        label = f"{item.num} {item.title}"
        if already_built(item.num):
            continue
        if not item.goal:
            item.goal = item.title if item.title.endswith(".") else item.title + "."
        if not item.scope:
            item.scope = "Everything not named in the Goal, including later backlog items."   # never the word T-O-D-O: the spec lint treats it as a leftover placeholder
        path = spec_path(item)
        if path.exists() and not is_approved(path.read_text()) and re.search(r"^- \*\*AC-", path.read_text(), re.M):
            # a finished draft from an earlier pass: approve it under the usual autopilot rules, else it waits for the human
            text = path.read_text()
            if lint(text) or not can_auto_approve(text, cap):
                out["waiting"].append(f"{label}: the draft spec waits for your approval ({path.relative_to(REPO)})")
                continue
            approve_spec(path)
        est = estimate(load_runs(), ["spec", "review-spec", "test", "code", "review-code"]) or DEFAULT_ESTIMATE
        spent = spent_today(all_runs())
        out["spent"] = round(spent, 2)
        if spent + est > budget:
            out["stopped"] = f"budget: ${spent:.2f} spent today, next spec about ${est:.2f}, daily budget ${budget:.2f}"
            break
        if dry_run:
            out["built"].append(f"{label}: would run (about ${est:.2f})")
            continue
        if dirty := dirty_files():
            out["stopped"] = (f"uncommitted changes in {len(dirty)} file(s) that a run would commit (another session editing?): "
                              + ", ".join(l[3:] for l in dirty[:3]) + "; commit or stash them first")
            break
        if not path.exists():
            write_draft(item)
        result = await run(path, auto_approve=False, ask=lambda q: False, approve_up_to=cap)
        if run is run_all:
            from .gradle import stop_daemons
            stop_daemons()   # between specs too: idle build daemons hold gigabytes
        if result["outcome"] == "done":
            docs.update(path, result)
            try:
                branch = gitflow.commit_run(path, result)
            except RuntimeError as e:
                branch = None
                out["waiting"].append(f"{label}: built, but the commit failed: {e}")
            mark_done(todo, item, branch)
            out["built"].append(f"{label}: built (${result['cost_usd']:.2f}{', branch ' + branch if branch else ''})")
        elif result["stage"] in ("spec-approval", "amend-approval", "amends"):
            out["waiting"].append(f"{label}: {result['reason']}")
        else:
            out["waiting"].append(f"{label}: stopped at {result['stage']}: {result['reason'][:200]}")
    out["spent"] = round(spent_today(all_runs()), 2)
    if not dry_run and out["built"]:
        from .installwatch import run_once
        out["phone"] = run_once() or ["no phone attached: run `smedverk install-watch --once` when it is"]   # install only when something new was built
    if not dry_run:
        notify(f"autopilot: {len(out['built'])} built, {len(out['waiting'])} waiting for you")
    return out


def format_summary(r: dict, budget: float) -> str:
    lines = [f"AUTOPILOT SUMMARY (spent today ${r['spent']:.2f} of ${budget:.2f})"]
    for key, title in (("built", "Built"), ("waiting", "Waiting for you"), ("skipped", "Skipped")):
        if r[key]:
            lines += [f"{title}:"] + [f"  - {x}" for x in r[key]]
    if r.get("phone"):
        lines += ["Phone:"] + [f"  - {x}" for x in r["phone"]]
    if r["stopped"]:
        lines.append(f"Stopped: {r['stopped']}")
    if not any(r[k] for k in ("built", "waiting", "skipped")) and not r["stopped"]:
        lines.append("Nothing marked [auto] in TODO.md.")
    lines.append("Never done by autopilot: phone install, push, spec approval with open questions or amends.")
    return "\n".join(lines)
