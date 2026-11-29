"""Spec pipeline: author -> lint -> independent review -> revise (bounded) -> human gate."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

from .lint import lint, size_finding, tag_counts
from .runner import CFG, REPO, RUNS, Stage, dump_json, run_stage

AUTHOR_MODEL = "claude-sonnet-5-5"   # measured: half the cost of Opus on 3 tickets, all passed review (kost, smedverk eval compare)
REVIEW_MODEL = "claude-sonnet-5-5"
TEST_MODEL = "claude-sonnet-5-5"   # test and coder stages default to Sonnet to save quota; compare with `smedverk cost`
CODE_MODEL = "claude-sonnet-5-5"
MAX_REVISIONS = 2
SMALL_SPEC_CRITERIA = 5            # specs with at most this many criteria skip the reviewer (gates still run)


def wants_review(spec: Path, review: bool | None) -> bool:
    """Explicit --review/--no-review wins; otherwise review unless the spec is tiny."""
    if review is not None:
        return review
    return sum(tag_counts(spec.read_text()).values()) > SMALL_SPEC_CRITERIA


SKIPPED = {"verdict": "pass", "findings": []}
SPEC_REVIEW_ROUNDS = 1  # the spec reviewer runs at most this many times; later revisions are checked by the free lint only
SPEC_POLISH = False     # no extra author run for minor findings on specs (minors stay listed as open findings)
POLISH_MINORS = True  # after a pass, one extra author run applies the minor findings; its result is re-checked by the free gates, not re-reviewed


def _polish_task(path_text: str, minors: list[dict]) -> str:
    return (f"{path_text} passed review with only minor findings. Apply the ones you agree improve it and change nothing else.\n\n"
            + _feedback([], minors))

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "revise"]},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "criterion": {"type": "string", "description": "AC id such as AC-6, or 'general'"},
                    "category": {"type": "string", "enum": ["ambiguity", "testability", "scope", "contradiction", "coverage", "edge_case", "other"]},
                    "severity": {"type": "string", "enum": ["blocker", "minor"]},
                    "problem": {"type": "string"},
                    "suggestion": {"type": "string"},
                },
                "required": ["criterion", "category", "severity", "problem", "suggestion"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["verdict", "findings"],
    "additionalProperties": False,
}


def _rel(p: Path) -> str:
    return str(p.relative_to(REPO))


def author_stage(path: Path) -> Stage:
    return Stage(name="spec", tools=["Read", "Glob", "Grep", "Write", "Edit"], writable=[_rel(path)], extra={"spec": path.name})


def review_stage(path: Path) -> Stage:
    return Stage(name="review-spec", tools=["Read", "Glob", "Grep"], writable=[],
                 max_budget_usd=1.0, output_schema=REVIEW_SCHEMA, extra={"spec": path.name})


async def review(path: Path, model: str = REVIEW_MODEL) -> tuple[dict, dict]:
    rec = await run_stage(review_stage(path), f"Review {_rel(path)}.", model=model, log_name=path.stem, quiet=True)
    out = rec.get("structured_output") or {"verdict": "revise", "findings": [
        {"criterion": "general", "category": "other", "severity": "blocker",
         "problem": f"reviewer produced no structured output ({rec.get('subtype')})", "suggestion": "rerun"}]}
    return out, rec


def _feedback(lint_errors: list[str], findings: list[dict]) -> str:
    lines = [f"- [lint] {e}" for e in lint_errors]
    lines += [f"- [{f['severity']}] {f['criterion']} ({f['category']}): {f['problem']} Suggestion: {f['suggestion']}" for f in findings]
    return "\n".join(lines)


async def spec_pipeline(path: Path, author_model: str = AUTHOR_MODEL, review_model: str = REVIEW_MODEL) -> dict:
    baseline = path.read_text()
    records: list[dict] = []
    rounds: list[dict] = []
    polished = False
    reviews = 0

    print(f"[1] spec agent ({author_model})")
    records.append(await run_stage(author_stage(path), f"Specify the feature in {_rel(path)}.", model=author_model, log_name=path.stem, quiet=True))

    for rnd in range(MAX_REVISIONS + 1):
        errors = lint(path.read_text(), baseline)
        if errors:
            verdict = {"verdict": "revise", "findings": []}
            print(f"    lint: {len(errors)} error(s)")
        elif polished or reviews >= SPEC_REVIEW_ROUNDS:
            print("    lint ok · review budget spent, not re-reviewing")
            verdict = SKIPPED
        else:
            print(f"    lint ok · reviewing ({review_model})")
            verdict, rec = await review(path, review_model)
            records.append(rec)
            reviews += 1
        blockers = [f for f in verdict["findings"] if f["severity"] == "blocker"]
        minors = [f for f in verdict["findings"] if f["severity"] == "minor"]
        rounds.append({"round": rnd, "lint_errors": errors, "verdict": verdict["verdict"], "blockers": len(blockers), "minors": len(minors), "findings": verdict["findings"]})
        print(f"    round {rnd}: {verdict['verdict']} · {len(blockers)} blocker(s), {len(minors)} minor")
        if not errors and verdict["verdict"] == "pass":
            if SPEC_POLISH and POLISH_MINORS and minors and not polished and rnd < MAX_REVISIONS:
                polished = True
                print(f"[{rnd + 2}] spec agent applies {len(minors)} minor finding(s)")
                records.append(await run_stage(author_stage(path), _polish_task(f"The spec in {_rel(path)}", minors),
                                               model=author_model, log_name=path.stem, quiet=True))
                continue
            break
        if rnd == MAX_REVISIONS:
            print("    revision budget spent; handing to human with open findings")
            break
        print(f"[{rnd + 2}] spec agent revises")
        task = (f"Revise the spec in {_rel(path)}. Checks found the problems below. Fix every lint error and blocker. "
                f"Apply a minor finding only if you agree it improves the spec.\n\n{_feedback(errors, blockers + minors)}")
        records.append(await run_stage(author_stage(path), task, model=author_model, log_name=path.stem, quiet=True))

    final_errors = lint(path.read_text(), baseline)
    if final_errors:
        print(f"[fix] spec agent fixes {len(final_errors)} format error(s) only")
        task = (f"Fix only these format errors in {_rel(path)}; change nothing else:\n\n" + _feedback(final_errors, []))
        records.append(await run_stage(author_stage(path), task, model=author_model, log_name=path.stem, quiet=True))
        final_errors = lint(path.read_text(), baseline)
        rounds.append({"round": "lint-fix", "lint_errors": final_errors, "verdict": rounds[-1]["verdict"],
                       "blockers": rounds[-1]["blockers"], "minors": rounds[-1]["minors"], "findings": rounds[-1]["findings"]})
        print(f"    lint: {'ok' if not final_errors else f'{len(final_errors)} error(s) remain'}")

    final = rounds[-1]
    lint_findings = [{"criterion": "general", "category": "other", "severity": "blocker", "problem": f"lint: {e}", "suggestion": "fix format"} for e in final_errors]
    summary = {
        "pipeline": "spec",
        "spec": path.name,
        "author_model": author_model,
        "review_model": review_model,
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "revisions": len([r for r in records if r["stage"] == "spec"]) - 1,
        "reviews": reviews,
        "final_verdict": "pass" if (not final_errors and final["verdict"] == "pass") else "needs_human",
        "open_findings": lint_findings + final["findings"] + ([sf] if (sf := size_finding(path.read_text(), CFG.max_criteria)) else []),
        "spec_lines": len(path.read_text().splitlines()),
        "prompt_shas": sorted({r.get("prompt_sha") for r in records}),
        "criteria_by_tag": tag_counts(path.read_text()),
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in records), 4),
        "duration_s": round(sum(r.get("duration_ms") or 0 for r in records) / 1000, 1),
        "rounds": rounds,
    }
    RUNS.mkdir(parents=True, exist_ok=True)
    (RUNS / f"{dt.datetime.now():%Y%m%d-%H%M%S}-pipeline-spec-{path.stem}.json").write_text(dump_json(summary))
    return summary


# ---------------------------------------------------------------- test stage

def test_stage(spec: Path) -> Stage:
    from .gradle import RUN_TESTS_TOOL, spec_num, test_dir, tools_server
    from .testcheck import checklist_path, locked_patterns
    return Stage(
        name="test",
        tools=["Read", "Glob", "Grep", "Write", "Edit", RUN_TESTS_TOOL],
        writable=[f"{test_dir(spec_num(spec))}/*", *CFG.test_agent_writable, _rel(checklist_path(spec))],
        protected=locked_patterns(),
        mcp_servers={"smedverk": tools_server()},
        max_turns=120, max_budget_usd=6.0, extra={"spec": spec.name},
    )


def review_tests_stage(spec: Path) -> Stage:
    return Stage(name="review-tests", tools=["Read", "Glob", "Grep"], writable=[], max_budget_usd=1.5,
                 output_schema=REVIEW_SCHEMA, extra={"spec": spec.name})


async def check_tests(spec: Path) -> tuple[list[str], list[str], str]:
    """(errors, passing_tests, run_summary). Errors block review; passing tests are warnings."""
    from .gradle import run_tests, spec_num, summarize, test_dir
    from .testcheck import check
    num = spec_num(spec)
    errors = check(spec, REPO / test_dir(num))
    run = await run_tests(f"{CFG.package}.spec{num}.*")
    if run.compile_errors:
        errors.append("compilation failed:\n" + "\n".join(run.compile_errors[:30]))
    elif not run.cases:
        errors.append(f"no test results; gradle output tail:\n{run.tail}")
    passing = [f"{c.cls.rsplit('.', 1)[-1]}.{c.name}" for c in run.cases if c.status == "passed"]
    return errors, passing, summarize(run)


async def tests_pipeline(spec: Path, author_model: str = TEST_MODEL, review_model: str = REVIEW_MODEL, review: bool | None = None) -> dict:
    do_review = bool(review)  # the free checks are the default gate; the test reviewer runs only on explicit --review
    from .gradle import spec_num
    num = spec_num(spec)
    records: list[dict] = []
    rounds: list[dict] = []
    polished = False

    print(f"[1] test agent ({author_model})")
    records.append(await run_stage(test_stage(spec), f"Write the tests, stubs and manual checklist for the approved spec {_rel(spec)}.",
                                   model=author_model, log_name=spec.stem, quiet=True))
    for rnd in range(MAX_REVISIONS + 1):
        errors, passing, run_summary = await check_tests(spec)
        if errors:
            verdict = {"verdict": "revise", "findings": []}
            print(f"    checks: {len(errors)} error(s)")
        elif polished or not do_review:
            print(f"    checks ok ({len(passing)} pass against stubs) · reviewer skipped ({'minors applied' if polished else 'free checks are the gate'})")
            verdict = SKIPPED
        else:
            print(f"    checks ok ({len(passing)} pass against stubs) · reviewing ({review_model})")
            task = (f"Review the tests for {_rel(spec)} (package {CFG.package}.spec{num}).\n\n"
                    f"Latest test run against the stubs:\n{run_summary}")
            rec = await run_stage(review_tests_stage(spec), task, model=review_model, log_name=spec.stem, quiet=True)
            records.append(rec)
            verdict = rec.get("structured_output") or {"verdict": "revise", "findings": [{"criterion": "general", "category": "other",
                      "severity": "blocker", "problem": "reviewer produced no structured output", "suggestion": "rerun"}]}
        blockers = [f for f in verdict["findings"] if f["severity"] == "blocker"]
        minors = [f for f in verdict["findings"] if f["severity"] == "minor"]
        rounds.append({"round": rnd, "check_errors": errors, "passing_vs_stubs": passing, "verdict": verdict["verdict"],
                       "blockers": len(blockers), "minors": len(minors), "findings": verdict["findings"]})
        print(f"    round {rnd}: {verdict['verdict']} · {len(blockers)} blocker(s), {len(minors)} minor")
        if not errors and verdict["verdict"] == "pass":
            if POLISH_MINORS and minors and not polished and rnd < MAX_REVISIONS:
                polished = True
                print(f"[{rnd + 2}] test agent applies {len(minors)} minor finding(s)")
                records.append(await run_stage(test_stage(spec), _polish_task(f"The tests for {_rel(spec)}", minors),
                                               model=author_model, log_name=spec.stem, quiet=True))
                continue
            break
        if rnd == MAX_REVISIONS:
            print("    revision budget spent; handing to human with open findings")
            break
        print(f"[{rnd + 2}] test agent revises")
        task = (f"Revise the tests for {_rel(spec)}. Fix every check error and blocker; apply a minor finding only if you agree.\n\n"
                + _feedback(errors, blockers + minors))
        records.append(await run_stage(test_stage(spec), task, model=author_model, log_name=spec.stem, quiet=True, retry=True))

    final = rounds[-1]
    summary = {
        "pipeline": "tests",
        "spec": spec.name,
        "author_model": author_model,
        "review_model": review_model,
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "revisions": len([r for r in records if r["stage"] == "test"]) - 1,
        "final_verdict": "pass" if (not final["check_errors"] and final["verdict"] == "pass") else "needs_human",
        "open_findings": [{"criterion": "general", "category": "other", "severity": "blocker", "problem": e, "suggestion": "fix"}
                          for e in final["check_errors"]] + final["findings"],
        "passing_vs_stubs": final["passing_vs_stubs"],
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in records), 4),
        "duration_s": round(sum(r.get("duration_ms") or 0 for r in records) / 1000, 1),
        "prompt_shas": sorted({r.get("prompt_sha") for r in records}),
        "rounds": rounds,
    }
    (RUNS / f"{dt.datetime.now():%Y%m%d-%H%M%S}-pipeline-tests-{spec.stem}.json").write_text(dump_json(summary))
    return summary


# ---------------------------------------------------------------- code stage

CODE_REVIEW_SCHEMA = {
    **REVIEW_SCHEMA,
    "properties": {
        **REVIEW_SCHEMA["properties"],
        "findings": {
            "type": "array",
            "items": {
                **REVIEW_SCHEMA["properties"]["findings"]["items"],
                "properties": {
                    **REVIEW_SCHEMA["properties"]["findings"]["items"]["properties"],
                    "category": {"type": "string", "enum": ["spec_fidelity", "hardcoding", "safety", "scope", "quality", "other"]},
                },
            },
        },
    },
}


def code_stage(spec: Path) -> Stage:
    from .gradle import RUN_TESTS_TOOL, tools_server
    from .testcheck import locked_patterns
    return Stage(
        name="code",
        tools=["Read", "Glob", "Grep", "Write", "Edit", RUN_TESTS_TOOL],
        writable=list(CFG.code_writable),
        protected=locked_patterns(),
        mcp_servers={"smedverk": tools_server()},
        max_turns=200, max_budget_usd=10.0, max_same_test_runs=CFG.max_same_test_runs, max_test_runs=CFG.max_test_runs, extra={"spec": spec.name},
    )


def review_code_stage(spec: Path) -> Stage:
    return Stage(name="review-code", tools=["Read", "Glob", "Grep"], writable=[], max_budget_usd=2.0,
                 output_schema=CODE_REVIEW_SCHEMA, extra={"spec": spec.name})


def changed_files() -> list[str]:
    """Production files that differ from HEAD (modified, added, untracked)."""
    import subprocess
    roots = [w.rstrip("*").rstrip("/") for w in CFG.code_writable]
    r = subprocess.run(["git", "status", "--porcelain", "--", *roots],
                       cwd=REPO, capture_output=True, text=True)
    return sorted(line[3:] for line in r.stdout.splitlines() if line.strip())


async def code_gate(spec: Path) -> tuple[list[str], str]:
    """Deterministic gate: locks intact, no stubs left, whole suite green, lint + APK build. (errors, summary)."""
    from .gradle import run_command, run_tests, summarize
    from .testcheck import stubs_remaining, verify_locks
    errors = verify_locks()
    if left := stubs_remaining():
        errors.append("unimplemented stubs remain (replace each TODO(\"spec ...\")): " + ", ".join(left))
    run = await run_tests(f"{CFG.package}.*")
    summary = summarize(run)
    if run.compile_errors:
        errors.append("compilation failed:\n" + "\n".join(run.compile_errors[:30]))
    elif not run.cases:
        errors.append(f"no test results; gradle output tail:\n{run.tail}")
    elif failed := [c for c in run.cases if c.status == "failed"]:
        errors.append(f"{len(failed)} test(s) failing:\n" + "\n".join(f"{c.cls.rsplit('.', 1)[-1]}.{c.name}: {c.message}" for c in failed[:40]))
    for step in CFG.gate:
        if errors:
            break
        code, tail = await run_command(step)
        if code != 0:
            errors.append(f"{' '.join(step[:3])} failed:\n{tail}")
    return errors, summary


def _blocked(rec: dict) -> str | None:
    """The coder's own `BLOCKED: ...` last line: a test it cannot satisfy honestly. Never 'fixed' by retrying."""
    for line in reversed((rec.get("result_text") or "").strip().splitlines()):
        if line.strip().startswith("BLOCKED:"):
            reason = line.strip().removeprefix("BLOCKED:").strip(" .`*").lower()
            return None if reason in ("", "none", "no", "n/a", "nothing") else line.strip()
        if line.strip():
            break
    return None


async def code_pipeline(spec: Path, coder_model: str = CODE_MODEL, review_model: str = REVIEW_MODEL, review: bool | None = None) -> dict:
    do_review = wants_review(spec, review)
    from .gradle import spec_num
    from .testcheck import LOCKS
    num = spec_num(spec)
    if "Status: approved" not in spec.read_text():
        raise SystemExit("Spec must be approved first.")
    if not (LOCKS / f"{spec.stem}.json").exists():
        raise SystemExit(f"Tests are not locked: run smedverk approve-tests {_rel(spec)} first.")
    from .gradle import run_command
    for step in CFG.prepare:
        print(f"[0] prepare: {' '.join(step)}")
        code, tail = await run_command(step)
        if code != 0:
            raise SystemExit(f"prepare step failed ({' '.join(step)}), no coder run started:\n{tail}")
    records: list[dict] = []
    rounds: list[dict] = []
    blocked: str | None = None
    polished = False

    print(f"[1] coder agent ({coder_model})")
    rec = await run_stage(code_stage(spec), f"Implement the approved spec {_rel(spec)} so its locked tests pass.",
                          model=coder_model, log_name=spec.stem, quiet=True)
    records.append(rec)
    for rnd in range(MAX_REVISIONS + 1):
        if blocked := _blocked(records[-1]):
            print(f"    coder is blocked: {blocked}")
            rounds.append({"round": rnd, "gate_errors": [], "verdict": "blocked", "blockers": 0, "minors": 0, "findings": []})
            break
        errors, run_summary = await code_gate(spec)
        files = changed_files()
        if errors:
            verdict = {"verdict": "revise", "findings": []}
            print(f"    gate: {len(errors)} error(s)")
        elif polished or not do_review:
            print(f"    gate ok · reviewer skipped ({'minors applied' if polished else 'small spec'})")
            verdict = SKIPPED
        else:
            print(f"    gate ok · reviewing ({review_model})")
            task = (f"Review the implementation of {_rel(spec)} (tests: package {CFG.package}.spec{num}).\n\n"
                    f"Changed production files:\n" + "\n".join(f"- {f}" for f in files) + f"\n\nTest run:\n{run_summary.splitlines()[0]}")
            rec = await run_stage(review_code_stage(spec), task, model=review_model, log_name=spec.stem, quiet=True)
            records.append(rec)
            verdict = rec.get("structured_output") or {"verdict": "revise", "findings": [{"criterion": "general", "category": "other",
                      "severity": "blocker", "problem": "reviewer produced no structured output", "suggestion": "rerun"}]}
        blockers = [f for f in verdict["findings"] if f["severity"] == "blocker"]
        minors = [f for f in verdict["findings"] if f["severity"] == "minor"]
        rounds.append({"round": rnd, "gate_errors": errors, "changed_files": files, "verdict": verdict["verdict"],
                       "blockers": len(blockers), "minors": len(minors), "findings": verdict["findings"]})
        print(f"    round {rnd}: {verdict['verdict']} · {len(blockers)} blocker(s), {len(minors)} minor")
        if not errors and verdict["verdict"] == "pass":
            if POLISH_MINORS and minors and not polished and rnd < MAX_REVISIONS:
                polished = True
                print(f"[{rnd + 2}] coder agent applies {len(minors)} minor finding(s)")
                records.append(await run_stage(code_stage(spec), _polish_task(f"The implementation of {_rel(spec)}", minors)
                                               + "\nThe locked tests still cannot change.",
                                               model=coder_model, log_name=spec.stem, quiet=True))
                continue
            break
        if rnd == MAX_REVISIONS:
            print("    revision budget spent; handing to human with open findings")
            break
        print(f"[{rnd + 2}] coder agent revises")
        task = (f"Revise the implementation of {_rel(spec)}. The checks below failed. Fix every gate error and blocker; "
                f"apply a minor finding only if you agree. The locked tests still cannot change.\n\n" + _feedback(errors, blockers + minors))
        records.append(await run_stage(code_stage(spec), task, model=coder_model, log_name=spec.stem, quiet=True, retry=True))

    final = rounds[-1]
    summary = {
        "pipeline": "code",
        "spec": spec.name,
        "coder_model": coder_model,
        "review_model": review_model,
        "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "revisions": len([r for r in records if r["stage"] == "code"]) - 1,
        "final_verdict": "pass" if (not final["gate_errors"] and final["verdict"] == "pass") else ("blocked" if blocked else "needs_human"),
        "blocked": blocked,
        "open_findings": [{"criterion": "general", "category": "other", "severity": "blocker", "problem": e, "suggestion": "fix"}
                          for e in final["gate_errors"]] + final["findings"],
        "changed_files": final.get("changed_files", changed_files()),
        "cost_usd": round(sum(r.get("cost_usd") or 0 for r in records), 4),
        "duration_s": round(sum(r.get("duration_ms") or 0 for r in records) / 1000, 1),
        "prompt_shas": sorted({r.get("prompt_sha") for r in records}),
        "rounds": rounds,
    }
    (RUNS / f"{dt.datetime.now():%Y%m%d-%H%M%S}-pipeline-code-{spec.stem}.json").write_text(dump_json(summary))
    return summary
