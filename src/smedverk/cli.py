"""smedverk CLI (run from anywhere; paths are relative to the Sindri repo root).

  smedverk init [path]            set up a product repo: smedverk.toml, lock check, pre-push hook, CI file
  smedverk eval freeze|list|dashboard   frozen tickets (copies of approved specs) and a metrics page from the run logs
  smedverk eval run --model M [tickets]  re-run frozen tickets' spec stage on model M (paid); `eval compare` shows results side by side
  smedverk defer specs/001-...md AC-15   move a criterion of a draft spec to the product TODO.md (and renumber)
  smedverk new 003 "Play video"   create specs/003-play-video.md; you write Goal + Out of scope
  smedverk spec specs/003-...md   spec agent -> lint -> reviewer -> revise (<=2) -> your approval
  smedverk review specs/002-...md reviewer only; prints findings
  smedverk lint specs/*.md        deterministic checks only (free)
  smedverk tests specs/001-...md  test agent -> checks + test run -> reviewer -> revise (<=2) -> your approval
  smedverk check-tests specs/001-...md   traceability checks + run the spec's tests (free)
  smedverk approve-tests specs/001-...md YOU run this: locks the tests; CI rejects any later change
  smedverk device-check specs/006-...md   installs the newest APK, runs the product's phone-check script over the cable, logs pass/fail (free; needs [device] check in smedverk.toml)
  smedverk fix specs/001-...md "why"   after editing code/tests/spec by hand (small, understood cause): re-locks the tests and logs the reason (no agent cost)
  smedverk run specs/001-...md    the whole line: spec -> your OK -> tests (auto-lock) -> code -> commit on its own branch
                                  (--no-commit to skip; --pr also pushes and opens a PR); stops only where a human is needed
  smedverk install-watch          wait for the phone and install every product's newest APK by itself
  smedverk autopilot --budget 6   build the TODO items marked [auto] within a daily budget (no questions asked)
  smedverk amend specs/005-...md  apply the spec's `Amends: 002 AC-1` lines: removes those old tests, re-locks the old spec (asks first); --plan only shows the plan
  smedverk listen                 optional: take requests from a Telegram chat (off unless configured; docs/TELEGRAM.md)
  smedverk install                install the last built APK on the connected phone (also the end of `run`)
  smedverk status                 what a running (or the last) `run` is doing; a stopped run resumes where it left off
  smedverk cost [spec-file-name]  what each spec has cost so far, by stage (from runs/; API-equivalent $)
  smedverk code specs/001-...md   coder agent -> gate (tests, lint, APK) -> reviewer -> revise (<=2) -> your PR
"""
from __future__ import annotations

import argparse
import os
import asyncio
import re
import sys
from pathlib import Path

from .codex_agent import CodexReviewError, is_codex
from .lint import lint, tag_counts
from .pipeline import AUTHOR_MODEL, CODE_MODEL, REVIEW_MODEL, TEST_MODEL, check_tests, code_pipeline, review, spec_pipeline, tests_pipeline
from .runner import CFG, REPO, SMEDVERK

KEY_FILE = Path.home() / ".config" / "smedverk" / "anthropic_key"


def _load_key() -> None:
    """Use ANTHROPIC_API_KEY if set, else read it from a private file. Never from the repo."""
    if os.environ.get("ANTHROPIC_API_KEY") or not KEY_FILE.exists():
        return
    if KEY_FILE.stat().st_mode & 0o077:
        sys.exit(f"{KEY_FILE} is readable by other users; run: chmod 600 {KEY_FILE}")
    os.environ["ANTHROPIC_API_KEY"] = KEY_FILE.read_text().strip()

SKELETON = """# {num}: {title}

Status: draft

## Goal
<what the user can do after this ships>

## Out of scope
<explicit non-goals>

## Acceptance criteria

## Decisions

## Open questions
"""


def _path(arg: str) -> Path:
    p = Path(arg)
    p = p if p.is_absolute() else (Path.cwd() / p if (Path.cwd() / p).exists() else REPO / p)
    if not p.exists():
        sys.exit(f"not found: {arg}")
    return p.resolve()


def _print_findings(findings: list[dict]) -> None:
    for f in sorted(findings, key=lambda f: f["severity"] != "blocker"):
        print(f"  {f['severity'].upper():7} {f['criterion']:8} {f['category']}: {f['problem']}\n          → {f['suggestion']}")


def main() -> None:
    try:
        _main()
    except CodexReviewError as exc:
        sys.exit(str(exc))


def _main() -> None:
    sys.stdout.reconfigure(line_buffering=True)
    p = argparse.ArgumentParser(prog="smedverk", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new"); n.add_argument("num"); n.add_argument("title")
    s = sub.add_parser("spec"); s.add_argument("spec")
    s.add_argument("--model", default=AUTHOR_MODEL); s.add_argument("--review-model", default=REVIEW_MODEL)
    r = sub.add_parser("review"); r.add_argument("spec"); r.add_argument("--model", default=REVIEW_MODEL)
    l = sub.add_parser("lint"); l.add_argument("specs", nargs="+")
    t = sub.add_parser("tests"); t.add_argument("spec")
    t.add_argument("--model", default=TEST_MODEL); t.add_argument("--review-model", default=REVIEW_MODEL)
    t.add_argument("--review", action=argparse.BooleanOptionalAction, default=None, help="force the reviewer on/off (default: off; the free checks are the gate)")
    ru = sub.add_parser("run"); ru.add_argument("spec")
    ru.add_argument("--yes", action="store_true", help="approve the spec automatically (for small changes)")
    ru.add_argument("--review", action=argparse.BooleanOptionalAction, default=None)
    ru.add_argument("--model", help="model for the test and coder stages (default: Sonnet)")
    ru.add_argument("--spec-model", help="model for the spec stage (default: Opus); e.g. claude-sonnet-5-5 to compare cost")
    ru.add_argument("--no-commit", action="store_true", help="leave the result uncommitted")
    ru.add_argument("--no-install", action="store_true", help="don't install the app on the phone at the end")
    ru.add_argument("--push", action="store_true", help="also push the feature branch to origin (never automatic)")
    ru.add_argument("--pr", action="store_true", help="push the branch and open a PR (needs a remote and gh)")
    am = sub.add_parser("amend"); am.add_argument("spec"); am.add_argument("--plan", action="store_true", help="only show what would be removed and which surviving tests mention the removed labels; change nothing")
    sub.add_parser("install")
    dist = sub.add_parser("distribute"); dist.add_argument("--notes", default=""); dist.add_argument("--force", action="store_true", help="upload again even if this APK was already sent")
    iw = sub.add_parser("install-watch"); iw.add_argument("--once", action="store_true", help="check once and exit"); iw.add_argument("--interval", type=int, default=30)
    apl = sub.add_parser("autopilot"); apl.add_argument("--budget", type=float, default=None, help="daily quota budget in dollars (default: autopilot_budget_usd in smedverk.toml)")
    apl.add_argument("--dry-run", action="store_true", help="show what would run, spend nothing")
    df = sub.add_parser("defer"); df.add_argument("spec"); df.add_argument("acs", nargs="+", metavar="AC-N")
    ev = sub.add_parser("eval"); evs = ev.add_subparsers(dest="eval_cmd", required=True)
    evs.add_parser("freeze").add_argument("spec")
    evs.add_parser("list")
    er = evs.add_parser("run"); er.add_argument("tickets", nargs="*"); er.add_argument("--model", required=True)
    er.add_argument("--review-model", default=REVIEW_MODEL); er.add_argument("--label", default="")
    evs.add_parser("compare")
    evs.add_parser("dashboard")
    ini = sub.add_parser("init"); ini.add_argument("path", nargs="?", default="."); ini.add_argument("--description", default="")
    sub.add_parser("listen")
    sub.add_parser("products")
    sub.add_parser("status")
    co = sub.add_parser("cost"); co.add_argument("spec", nargs="?"); co.add_argument("--outliers", action="store_true", help="list stage runs with far more turns than the median of their stage")
    k = sub.add_parser("code"); k.add_argument("spec")
    k.add_argument("--model", default=CODE_MODEL); k.add_argument("--review-model", default=REVIEW_MODEL)
    k.add_argument("--review", action=argparse.BooleanOptionalAction, default=None, help="force the reviewer on/off (default: on for specs with more than 5 criteria, off for smaller ones)")
    c = sub.add_parser("check-tests"); c.add_argument("spec")
    ap = sub.add_parser("approve-tests"); ap.add_argument("spec")
    dc = sub.add_parser("device-check"); dc.add_argument("spec"); dc.add_argument("--no-install", action="store_true")
    fx = sub.add_parser("fix"); fx.add_argument("spec"); fx.add_argument("reason")
    a = p.parse_args()
    if a.cmd in ("tests", "code") and sys.stdin.isatty() and not os.environ.get("SMEDVERK_YES"):
        from .cost import estimate, load_runs
        est = estimate(load_runs(), ["test", "review-tests"] if a.cmd == "tests" else ["code", "review-code"])
        shown = f"about ${est:.2f}" if est is not None else "unknown (no earlier runs), up to ~$10"
        if input(f"smedverk {a.cmd}: estimated cost {shown} (API-equivalent, counts against your quota). Continue? [y/N] ").strip().lower() != "y":
            sys.exit("cancelled")
    if a.cmd not in ("init", "products"):
        from . import products
        products.register(REPO)
    if a.cmd == "products":
        from . import products
        print("\n".join(map(str, products.listing(SMEDVERK))) or "no products found (run `smedverk init` in a repo, or any command inside one that has a smedverk.toml)")
        sys.exit(0)
    if a.cmd == "init":
        from . import products
        from .init import init
        done, skipped = init(Path(a.path), a.description)
        products.register(Path(a.path))
        print("\n".join(f"created  {f}" for f in done) + ("\n" if done else "") + "\n".join(f"kept     {f} (already there)" for f in skipped))
        print("next: edit smedverk.toml and ci.yml for your stack, then run scripts/install-hooks.sh")
        sys.exit(0)

    if a.cmd == "defer":
        from .defer import defer
        try:
            print("\n".join(defer(_path(a.spec), a.acs, REPO / "TODO.md")))
        except ValueError as e:
            sys.exit(str(e))
        sys.exit(0)

    if a.cmd == "eval":
        from . import evals
        if a.eval_cmd == "freeze":
            try:
                print("frozen:", evals.freeze(_path(a.spec)).relative_to(REPO))
            except (FileExistsError, ValueError) as e:
                sys.exit(str(e))
        elif a.eval_cmd == "compare":
            print(evals.compare())
        elif a.eval_cmd == "run":
            names = a.tickets or evals.tickets()
            if not names:
                sys.exit("no frozen tickets (smedverk eval freeze <spec>)")
            if sys.stdin.isatty() and not os.environ.get("SMEDVERK_YES"):
                if input(f"Re-run the spec stage of {len(names)} ticket(s) on {a.model} (about $1.5-3 each, counts against your quota). Continue? [y/N] ").strip().lower() != "y":
                    sys.exit("cancelled")
            _load_key()
            for n in names:
                try:
                    r = evals.run_ticket(n, a.model, a.review_model, a.label)
                    print(f"{n}: ${r['cost_usd']:.2f} · {r['revisions']} revisions · {r['final_verdict']} · {r['secs']}s")
                except Exception as e:
                    print(f"{n}: failed: {e}")
        elif a.eval_cmd == "list":
            print("\n".join(evals.tickets()) or "no frozen tickets")
        else:
            print(evals.write_dashboard())
        sys.exit(0)

    if a.cmd in ("spec", "review", "tests", "code", "run"):
        _load_key()
        print("auth: API key" if os.environ.get("ANTHROPIC_API_KEY") else "auth: Claude Code login (cost figures are estimates)")

    if a.cmd == "new":
        slug = re.sub(r"[^a-z0-9]+", "-", a.title.lower()).strip("-")
        path = REPO / CFG.specs / f"{a.num}-{slug}.md"
        if path.exists():
            sys.exit(f"exists: {path.relative_to(REPO)}")
        path.write_text(SKELETON.format(num=a.num, title=a.title))
        print(path)

    elif a.cmd == "run":
        from .run import print_result, run_all
        path = _path(a.spec)
        result = asyncio.run(run_all(path, auto_approve=a.yes, review=a.review, models={**({"test": a.model, "code": a.model} if a.model else {}), **({"spec": a.spec_model} if a.spec_model else {})} or None))
        print_result(path, result)
        from .gradle import stop_daemons
        stop_daemons()
        if result["outcome"] == "done":
            from . import docs
            print("FACTORY.md updated" if docs.update(path, result) else "FACTORY.md not found")
        if result["outcome"] == "done" and not a.no_install:
            from . import device
            print("phone:", device.install())
        if result["outcome"] == "done" and not a.no_commit:
            from . import gitflow
            try:
                branch = gitflow.commit_run(path, result)
                print(f"committed on branch {branch}" if branch else "nothing to commit")
                if branch and a.pr:
                    print("PR:", gitflow.open_pr(path, branch))
                elif branch and a.push:
                    print(gitflow.push_branch(branch))
            except RuntimeError as e:
                print(f"git step failed: {e}")
        sys.exit(0 if result["outcome"] == "done" else 1)

    elif a.cmd == "autopilot":
        from .autopilot import autopilot, format_summary
        budget = a.budget if a.budget is not None else CFG.autopilot_budget_usd
        if budget <= 0:
            sys.exit("no budget: use --budget 6 or set autopilot_budget_usd in smedverk.toml")
        print(format_summary(asyncio.run(autopilot(budget, a.dry_run)), budget))
        if not a.dry_run:
            from .gradle import stop_daemons
            stop_daemons()

    elif a.cmd == "amend":
        from . import amend
        path = _path(a.spec)
        pending, problems = amend.plan(path)
        if problems:
            sys.exit("; ".join(problems))
        print(amend.describe(pending) or "nothing to amend")
        if note := amend.describe_size(pending, CFG.max_amended_tests):
            print("\n" + note)
        if warn := amend.describe_survivors(pending):
            print("\n" + warn)
        if a.plan:
            sys.exit(0)
        if any(x.tests for x in pending):
            if input("Approve changing those locked tests? [y/N] ").strip().lower() != "y":
                sys.exit("cancelled")
            print("\n".join(amend.apply(path)))

    elif a.cmd == "listen":
        from .chat import CONFIG, load_telegram
        from .listen import listen
        channel = load_telegram()
        if channel is None:
            sys.exit(f"Telegram is off. To turn it on, see docs/TELEGRAM.md (needs {CONFIG}).")
        listen(channel)

    elif a.cmd == "distribute":
        from .distribute import distribute
        print(distribute(a.notes, a.force))

    elif a.cmd == "install-watch":
        from .installwatch import watch
        print("watching for the phone; installs every product's newest APK when it differs from the last install (Ctrl+C to stop)")
        watch(a.interval, a.once)

    elif a.cmd == "install":
        from . import device
        print(device.install())

    elif a.cmd == "status":
        from .run import read_status
        print(read_status())

    elif a.cmd == "cost":
        from .cost import outliers_report, report
        print(outliers_report() if a.outliers else report(a.spec))

    elif a.cmd == "lint":
        bad = 0
        for spec in a.specs:
            path = _path(spec)
            errs = lint(path.read_text())
            print(f"{'ok  ' if not errs else 'FAIL'} {path.name}  {tag_counts(path.read_text())}")
            for e in errs:
                print(f"     - {e}")
            from .preflight import preflight
            for w in preflight(path):
                print(f"     ? {w}")
            bad += bool(errs)
        sys.exit(1 if bad else 0)

    elif a.cmd == "review":
        path = _path(a.spec)
        verdict, rec = asyncio.run(review(path, a.model))
        cost = "subscription (no estimate)" if is_codex(a.model) else f"${rec.get('cost_usd') or 0:.3f}"
        print(f"\n{verdict['verdict'].upper()} · {cost} · {(rec.get('duration_ms') or 0) / 1000:.0f}s")
        _print_findings(verdict["findings"])

    elif a.cmd == "spec":
        path = _path(a.spec)
        if "<what the user can do" in path.read_text():
            sys.exit("Write the Goal and Out of scope first.")
        s = asyncio.run(spec_pipeline(path, a.model, a.review_model))
        cost_note = " (excludes Codex)" if is_codex(a.review_model) else ""
        print(f"\n{s['final_verdict']} · {s['revisions']} revision(s) · ${s['cost_usd']:.3f}{cost_note} · {s['duration_s']:.0f}s · {s['criteria_by_tag']}")
        if s["open_findings"]:
            _print_findings(s["open_findings"])
        print(f"Review: git diff {path.relative_to(REPO)}  → set 'Status: approved' when happy")

    elif a.cmd == "tests":
        path = _path(a.spec)
        if "Status: approved" not in path.read_text():
            sys.exit("Spec must be approved first.")
        s = asyncio.run(tests_pipeline(path, a.model, a.review_model, a.review))
        cost_note = " (excludes Codex)" if is_codex(a.review_model) else ""
        print(f"\n{s['final_verdict']} · {s['revisions']} revision(s) · ${s['cost_usd']:.3f}{cost_note} · {s['duration_s']:.0f}s")
        if s["passing_vs_stubs"]:
            print(f"  pass against stubs (check these are 'must not happen' tests): {s['passing_vs_stubs']}")
        if s["open_findings"]:
            _print_findings(s["open_findings"])
        print(f"Review the tests, then: smedverk approve-tests {path.relative_to(REPO)}")

    elif a.cmd == "code":
        s = asyncio.run(code_pipeline(_path(a.spec), a.model, a.review_model, a.review))
        cost_note = " (excludes Codex)" if is_codex(a.review_model) else ""
        print(f"\n{s['final_verdict']} · {s['revisions']} revision(s) · ${s['cost_usd']:.3f}{cost_note} · {s['duration_s']:.0f}s · {len(s['changed_files'])} file(s)")
        if s["open_findings"]:
            _print_findings(s["open_findings"])
        print("Review: git diff app/ gradle/  → commit and open the PR yourself")

    elif a.cmd == "check-tests":
        path = _path(a.spec)
        errors, passing, summary = asyncio.run(check_tests(path))
        print(summary)
        print("\n".join(f"ERROR {e}" for e in errors) or "checks ok")
        sys.exit(1 if errors else 0)

    elif a.cmd == "approve-tests":
        from .gradle import spec_num, test_dir
        from .testcheck import check, write_lock
        path = _path(a.spec)
        if errs := check(path, REPO / test_dir(spec_num(path))):
            sys.exit("Not approvable:\n" + "\n".join(errs))
        print(f"locked: {write_lock(path, REPO / test_dir(spec_num(path))).relative_to(REPO)}  (commit it)")

    elif a.cmd == "device-check":
        from .devicecheck import device_check
        r = device_check(_path(a.spec), no_install=a.no_install)
        if r["status"] == "no-script":
            print(f"No phone-check script for this spec. Do the manual checklist: {r['checklist']}")
        elif r["status"] == "no-phone":
            print(f"No phone found. Unlock it and plug it in (USB debugging on), then run this again. Script: {r['script']}")
        else:
            print(f"phone: {r['install']}\nscript: {r['script']}")
            for line in r["passed"]:
                print(f"  PASS  {line}")
            for line in r["failed"]:
                print(f"  FAIL  {line}")
            print(f"{len(r['passed'])} passed, {len(r['failed'])} failed. Screenshots and output: {r['dir']}")
            print("[manual] criteria are not ticked off: read the result and the screenshots yourself.")
            if not r["ok"]:
                sys.exit(1)

    elif a.cmd == "fix":
        from .fix import hand_fix
        changed = hand_fix(_path(a.spec), a.reason)
        print("re-locked, changed locked files:\n" + "\n".join(f"  {c}" for c in changed))
        print("Run the spec's tests (smedverk check-tests ...), then commit the lock, tests, code and spec together.")


if __name__ == "__main__":
    main()
