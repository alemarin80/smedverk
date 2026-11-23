"""`smedverk run`: spec -> (your approval) -> tests -> auto-lock -> code, stopping only where a human is needed."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path
from typing import Callable

from .cost import estimate, load_runs, report
from .lint import tag_counts
from .pipeline import (AUTHOR_MODEL, CODE_MODEL, REVIEW_MODEL, TEST_MODEL, changed_files, code_pipeline, spec_pipeline,
                       tests_pipeline)
from .runner import CFG, REPO, RUNS
from .testfix import fix_blocked_test

STAGES = ["spec", "review-spec", "test", "review-tests", "code", "review-code"]


def is_approved(text: str) -> bool:
    return re.search(r"^Status: approved\s*$", text, re.M) is not None


def approve_spec(path: Path) -> None:
    path.write_text(re.sub(r"^Status: draft\b.*$", "Status: approved", path.read_text(), count=1, flags=re.M))


def goal_line(text: str) -> str:
    m = re.search(r"^## Goal\s*\n(.+?)\n\s*\n", text, re.M | re.S)
    return " ".join(m.group(1).split()) if m else "(no goal found)"


def spec_summary(text: str, max_len: int = 110) -> str:
    """Plain-language digest for the approval stop: the goal, then one short line per criterion (free, no agent)."""
    lines = [f"WHAT YOU GET: {goal_line(text)}"]
    manual = []
    for m in re.finditer(r"^- \*\*AC-(\w+)\*\* \[(\w+)\] (.+)$", text, re.M):
        ident, tag, body = m.groups()
        first = re.split(r"(?<=[.!?])\s", body.strip(), maxsplit=1)[0]
        first = first if len(first) <= max_len else first[: max_len - 1].rstrip() + "…"
        (manual if tag == "manual" else lines).append(f"  - {first}" if tag != "manual" else f"  - AC-{ident}: {first}")
    if manual:
        lines.append("YOU CHECK ON THE PHONE:")
        lines += manual
    return "\n".join(lines)


def open_questions(text: str) -> list[str]:
    """One-line digest of each open question in a spec (empty when there are none)."""
    from .lint import sections
    oq = sections(text).get("Open questions", "").strip()
    if not oq or oq in ("_(none)_", "none", "(none)"):
        return []
    return [" ".join(q.split())[:200] for q in re.split(r"(?m)^- ", oq)[1:]]


def can_auto_approve(text: str, cap: int) -> bool:
    """Small, clean specs skip the human stop: within the cap, no open questions, no amended rules of older specs."""
    n = sum(tag_counts(text).values())
    return 0 < cap and 0 < n <= cap and not open_questions(text) and not re.search(r"^Amends:", text, re.M)


def decision_card(title: str, facts: list[str], reply: str) -> str:
    """The one block a human reads at a stop, as a small table: the decision, the facts, and the one thing to reply."""
    rows = [("Decision", title), *[("Fact", f) for f in facts], ("Your job", reply)]
    w = 70
    sep = "+" + "-" * 10 + "+" + "-" * (w + 2) + "+"
    out = [sep]
    for k, v in rows:
        lines = textwrap.wrap(v, w) or [""]
        for i, line in enumerate(lines):
            out.append(f"| {k if i == 0 else '':<8} | {line:<{w}} |")
        out.append(sep)
    return "\n".join(out)


def log_outcome(spec: Path, outcome: str, stage: str, cost: float, **extra) -> None:
    """One line per finished run in runs/outcomes.jsonl: the dashboard counts the 'stopped' ones as human stops per spec."""
    import datetime as dt
    try:
        RUNS.mkdir(parents=True, exist_ok=True)
        with (RUNS / "outcomes.jsonl").open("a") as f:
            f.write(json.dumps({"when": dt.datetime.now().isoformat(timespec="seconds"), "spec": spec.name, "outcome": outcome,
                                "stage": stage, "cost_usd": cost, **extra}) + "\n")
    except OSError:
        pass


STATUS = "status.json"


def write_status(spec: Path, stage: str, state: str = "running", note: str = "") -> None:
    """runs/status.json: what a long run is doing right now (read it with `smedverk status`)."""
    import datetime as dt
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / STATUS).write_text(json.dumps({"spec": spec.name, "stage": stage, "state": state, "note": note,
                                           "updated": dt.datetime.now().isoformat(timespec="seconds")}, indent=2))


def read_status() -> str:
    f = RUNS / STATUS
    if not f.exists():
        return "no run has been started"
    d = json.loads(f.read_text())
    return f"{d['spec']}: {d['state']} at {d['stage']} (updated {d['updated']}){' - ' + d['note'] if d['note'] else ''}"


def notify(message: str) -> None:
    """Best effort: terminal bell, plus a Windows balloon when running under WSL. Never raises."""
    print("\a" + message)
    try:
        if shutil.which("powershell.exe"):
            ps = ("Add-Type -AssemblyName System.Windows.Forms; $n = New-Object System.Windows.Forms.NotifyIcon; "
                  "$n.Icon = [System.Drawing.SystemIcons]::Information; $n.Visible = $true; "
                  f"$n.ShowBalloonTip(8000, 'smedverk', '{message.replace(chr(39), '')}', 'Info'); Start-Sleep -Seconds 9")
            subprocess.Popen(["powershell.exe", "-NoProfile", "-Command", ps], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def tests_locked(spec: Path) -> bool:
    from .testcheck import LOCKS
    return (LOCKS / f"{spec.stem}.json").exists()


def lock_tests(spec: Path) -> str | None:
    """Locks the approved tests. Returns an error message if they are not lockable."""
    from .gradle import spec_num, test_dir
    from .testcheck import check, write_lock
    if errs := check(spec, REPO / test_dir(spec_num(spec))):
        return "tests not lockable: " + "; ".join(errs)
    write_lock(spec, REPO / test_dir(spec_num(spec)))
    return None


def ask_in_terminal(question: str) -> bool:
    """Yes only from an interactive terminal; a background run never approves by itself."""
    if not sys.stdin.isatty():
        return False
    notify(f"waiting for you: {question}")   # bell + Windows balloon, so a long run does not sit unnoticed at a question
    return input(question + " [y/N] ").strip().lower() == "y"


def open_for_reading(path: Path) -> None:
    if viewer := shutil.which("subl"):
        subprocess.run([viewer, str(path)], check=False)


async def run_all(spec: Path, auto_approve: bool = False, review: bool | None = None,
                  ask: Callable[[str], bool] = ask_in_terminal, models: dict | None = None,
                  approve_up_to: int | None = None) -> dict:
    """Returns {"outcome": "done" | "stopped", "stage": ..., "reason": ..., "cost_usd": ...}."""
    m = {"spec": AUTHOR_MODEL, "test": TEST_MODEL, "code": CODE_MODEL, "review": REVIEW_MODEL, **(models or {})}
    start_cost = sum(r.get("cost_usd") or 0 for r in load_runs())

    fixes: list[str] = []

    def finish(outcome: str, stage: str, reason: str = "") -> dict:
        cost = sum(r.get("cost_usd") or 0 for r in load_runs()) - start_cost
        log_outcome(spec, outcome, stage, round(cost, 2))
        return {"outcome": outcome, "stage": stage, "reason": reason, "cost_usd": round(cost, 2), "test_fixes": fixes}

    est = estimate(load_runs(), STAGES)
    print(f"estimated cost for the whole run: {'about $%.2f' % est if est else 'unknown'} (API-equivalent, counts against your quota)")

    if not is_approved(spec.read_text()):
        write_status(spec, "spec")
        s = await spec_pipeline(spec, m["spec"], m["review"])
        if s["final_verdict"] != "pass":
            blockers = sorted({f["criterion"] for f in s["open_findings"] if f.get("severity") == "blocker" and re.fullmatch(r"AC-\d+", f.get("criterion", ""))})
            hint = f" To build it later instead: smedverk defer {spec.name} {' '.join(blockers)}" if blockers else ""
            return finish("stopped", "spec", "the spec needs your attention: " + "; ".join(f["problem"][:120] for f in s["open_findings"][:3]) + hint)
        counts = tag_counts(spec.read_text())
        print(f"\nSpec ready ({sum(counts.values())} criteria {counts}):\n{spec_summary(spec.read_text())}")
        if auto_approve or can_auto_approve(spec.read_text(), CFG.auto_approve_up_to if approve_up_to is None else approve_up_to):
            print(f"auto-approved ({sum(counts.values())} criteria)" if not auto_approve else "approved (--yes)")
        else:
            open_for_reading(spec)
            oqs = open_questions(spec.read_text())
            facts = [f"Approve {spec.name}? {sum(counts.values())} criteria; next are the paid tests and code stages (about ${est:.2f} for the whole run)." if est
                     else f"Approve {spec.name}? {sum(counts.values())} criteria; next are the paid tests and code stages."]
            facts += [f"Open question: {q}" for q in oqs]
            from .preflight import preflight
            facts += [f"Check: spec {w}" for w in preflight(spec)]
            card = decision_card("approve the spec", facts, "reply `go` to approve" + (" and accept my recommendations" if oqs else "") + ", or say what to change.")
            print("\n" + card)
            if not ask("Approve this spec and build it?"):
                return finish("stopped", "spec-approval", f"waiting for your approval of {spec.name}: read it, then say `go` (or set 'Status: approved')")
        approve_spec(spec)
        print("spec approved")

    from . import amend
    pending, problems = amend.plan(spec)
    if problems:
        return finish("stopped", "amends", "; ".join(problems))
    if any(a.tests for a in pending):
        print("\nThis spec amends locked rules of older specs:\n" + amend.describe(pending))
        if note := amend.describe_size(pending, CFG.max_amended_tests):
            print("\n" + note)
        if warn := amend.describe_survivors(pending):
            print("\n" + warn + "\n")
        if not ask("Approve changing those locked tests?"):
            return finish("stopped", "amend-approval", "waiting for your approval of the amended rules (run `smedverk amend " + spec.name + "`)")
        for line in amend.apply(spec):
            print("  " + line)

    if tests_locked(spec):
        print("tests already locked: resuming at the coder")
    else:
        write_status(spec, "tests")
        t = await tests_pipeline(spec, m["test"], m["review"], review)
        if t["final_verdict"] != "pass":
            return finish("stopped", "tests", "the tests need your attention: " + "; ".join(f["problem"][:120] for f in t["open_findings"][:3]))
        if err := lock_tests(spec):
            return finish("stopped", "tests", err)
        print("tests locked")

    write_status(spec, "code")
    c = await code_pipeline(spec, m["code"], m["review"], review)
    for _ in range(CFG.auto_test_fix):
        if not c.get("blocked"):
            break
        print(f"[fix] the coder is blocked by a locked test; asking the test agent for one fix: {c['blocked'][:150]}")
        write_status(spec, "test-fix")
        ok, text = await fix_blocked_test(spec, c["blocked"], m["test"])
        if not ok:
            print(f"    no fix applied: {text}")
            break
        fixes.append(text)
        print("    test fixed and locked again. Change:\n" + text)
        write_status(spec, "code")
        c = await code_pipeline(spec, m["code"], m["review"], review)
    if c["final_verdict"] != "pass":
        return finish("stopped", "code", (c.get("blocked") or "the code needs your attention: " + "; ".join(f["problem"][:120] for f in c["open_findings"][:3])))
    return finish("done", "code")


def print_result(spec: Path, result: dict) -> None:
    mark = "DONE" if result["outcome"] == "done" else f"STOPPED at {result['stage']}"
    write_status(spec, result["stage"], state=result["outcome"], note=result["reason"][:200])
    notify(f"{spec.name}: {mark} (${result['cost_usd']:.2f})")
    print(f"\n{mark} · ${result['cost_usd']:.2f} this run (API-equivalent)")
    if result["reason"]:
        print(f"  {result['reason']}")
    for d in result.get("test_fixes", []):
        print("  A locked test was fixed automatically during this run; please look at the change:\n" + d)
    print(report(spec.name))
    if result["outcome"] == "done":
        print(f"  {len(changed_files())} production file(s) changed. Check on the phone, then commit.")
