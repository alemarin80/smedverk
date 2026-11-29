from pathlib import Path

from smedverk.runner import may_write
from smedverk.testcheck import check, find_test_ids

SPEC = """# 009: X

Status: approved

## Goal
g
## Out of scope
o
## Acceptance criteria
- **AC-1** [unit] One.
- **AC-2** [ui] Two.
- **AC-2b** [manual] On device.
## Decisions
## Open questions
_(none)_
"""


def _setup(tmp_path: Path, tests: str) -> tuple[Path, Path]:
    spec = tmp_path / "009-x.md"
    spec.write_text(SPEC)
    tdir = tmp_path / "spec009"
    tdir.mkdir()
    (tdir / "XTest.kt").write_text(tests)
    return spec, tdir


def test_ids_parsed_from_function_names(tmp_path):
    _, tdir = _setup(tmp_path, "@Test fun ac1_works() {}\n@Test fun `ac2b_backticked`() {}\n@Test fun helper() {}")
    assert find_test_ids(tdir) == {"AC-1": ["ac1_works"], "AC-2b": ["ac2b_backticked"]}


def test_missing_and_unknown_criteria(tmp_path, monkeypatch):
    spec, tdir = _setup(tmp_path, "@Test fun ac1_ok() {}\n@Test fun ac7_ghost() {}\n@Test fun ac2b_manualOne() {}")
    monkeypatch.setattr("smedverk.testcheck.checklist_path", lambda s: tmp_path / "none.md")
    errs = check(spec, tdir)
    assert any("no test" in e and "AC-2" in e for e in errs)
    assert any("not [unit]/[ui]" in e and "AC-7" in e and "AC-2b" in e for e in errs)
    assert any("missing manual checklist" in e for e in errs)


def test_checklist_must_cover_manual(tmp_path, monkeypatch):
    spec, tdir = _setup(tmp_path, "@Test fun ac1_a() {}\n@Test fun ac2_b() {}")
    cl = tmp_path / "cl.md"
    monkeypatch.setattr("smedverk.testcheck.checklist_path", lambda s: cl)
    cl.write_text("- [ ] AC-1 nope")
    assert any("does not cover" in e for e in check(spec, tdir))
    cl.write_text("- [ ] AC-2b open the app")
    assert check(spec, tdir) == []


def test_write_guard_patterns():
    w = ["app/src/test/java/dev/sindri/spec001/*", "checklists/001-x.md"]
    assert may_write("app/src/test/java/dev/sindri/spec001/a/B.kt", w, [])
    assert not may_write("app/src/test/java/dev/sindri/spec002/B.kt", w, [])
    assert not may_write("checklists/001-x.md", w, ["checklists/001-x.md"])  # locked wins


def test_stubs_remaining_ignores_comments(tmp_path):
    from smedverk.testcheck import stubs_remaining
    src = tmp_path / "app/src/main"
    src.mkdir(parents=True)
    (src / "A.kt").write_text('fun a() = TODO("spec 009")\n// TODO("spec 001") old note\nfun b() = 1\n')
    (src / "B.kt").write_text("fun c() = 2\n")
    import smedverk.testcheck as tc
    tc.REPO_BAK = tc.REPO
    try:
        tc.REPO = tmp_path
        assert stubs_remaining(src) == ["app/src/main/A.kt:1"]
    finally:
        tc.REPO = tc.REPO_BAK


def test_verify_locks_flags_modified_and_deleted(tmp_path, monkeypatch):
    import json
    import smedverk.testcheck as tc
    (tmp_path / "t.kt").write_text("one")
    (tmp_path / "gone.kt").write_text("x")
    locks = tmp_path / "locks"
    locks.mkdir()
    (locks / "009-x.json").write_text(json.dumps({"spec": "009-x.md", "files": {
        "t.kt": tc._sha(tmp_path / "t.kt"), "gone.kt": tc._sha(tmp_path / "gone.kt")}}))
    monkeypatch.setattr(tc, "REPO", tmp_path)
    monkeypatch.setattr(tc, "LOCKS", locks)
    assert tc.verify_locks() == []
    (tmp_path / "t.kt").write_text("two")
    (tmp_path / "gone.kt").unlink()
    assert sorted(tc.verify_locks()) == ["gone.kt: deleted (locked by 009-x.json)", "t.kt: modified (locked by 009-x.json)"]


def test_coder_may_write_main_but_never_locked_tests():
    from smedverk.runner import may_write
    writable = ["app/src/main/*", "app/build.gradle.kts", "gradle/libs.versions.toml"]
    locked = ["app/src/test/java/dev/sindri/spec009/XTest.kt"]
    assert may_write("app/src/main/java/dev/sindri/Foo.kt", writable, locked)
    assert may_write("app/build.gradle.kts", writable, locked)
    assert not may_write("app/src/test/java/dev/sindri/spec009/XTest.kt", writable, locked)
    assert not may_write("specs/009-x.md", writable, locked)
    assert not may_write("smedverk/prompts/code.md", writable, locked)


def test_blocked_marker_only_counts_on_last_line():
    from smedverk.pipeline import _blocked
    assert _blocked({"result_text": "done\nBLOCKED: ac3_x: contradicts AC-4"}) == "BLOCKED: ac3_x: contradicts AC-4"
    assert _blocked({"result_text": "BLOCKED: early\nbut then it all worked"}) is None
    assert _blocked({"result_text": ""}) is None


def test_blocked_line_that_names_nothing_does_not_block():
    from smedverk.pipeline import _blocked
    for reason in ("", " none", " None.", " no", " N/A", " nothing", " `none`", " **None**"):
        assert _blocked({"result_text": f"done\nBLOCKED:{reason}"}) is None, reason
    real = "BLOCKED: none_of_the_rows_ac2: contradicts AC-4"
    assert _blocked({"result_text": real}) == real


def test_cost_per_spec_and_estimate(tmp_path, monkeypatch):
    import json
    import smedverk.runner as runner
    from smedverk.cost import estimate, load_runs, per_spec, report
    monkeypatch.setattr(runner, "RUNS", tmp_path)
    def log(name, **kw):
        (tmp_path / name).write_text(json.dumps(kw))
    log("a.json", stage="test", spec="009-x.md", cost_usd=2.0, ok=True)
    log("b.json", stage="test", spec="009-x.md", cost_usd=4.0, ok=True)
    log("c.json", stage="review-tests", spec="009-x.md", cost_usd=0.5, ok=True)
    log("d.json", pipeline="tests", spec="009-x.md", cost_usd=99)  # summary: must not be double counted
    runs = load_runs()
    assert per_spec(runs)["009-x.md"] == {"test": 6.0, "review-tests": 0.5}
    assert estimate(runs, ["test", "review-tests"]) == 3.5  # median 3.0 + 0.5
    assert estimate(runs, ["code"]) is None
    assert "009-x.md" in report() and "$  6.50" in report()


def test_reviewer_skipped_only_for_small_specs(tmp_path):
    from smedverk.pipeline import wants_review
    def spec(n):
        p = tmp_path / f"s{n}.md"
        p.write_text("## Acceptance criteria\n" + "".join(f"- **AC-{i}** [unit] x\n" for i in range(1, n + 1)))
        return p
    assert wants_review(spec(5), None) is False
    assert wants_review(spec(6), None) is True
    assert wants_review(spec(2), True) is True
    assert wants_review(spec(9), False) is False


def test_run_all_stops_for_approval_and_chains_stages(tmp_path, monkeypatch):
    import asyncio
    import smedverk.run as run
    spec = tmp_path / "009-x.md"
    spec.write_text("# 009: X\n\nStatus: draft\n\n## Goal\nDo a thing.\n\n## Out of scope\nx\n\n## Acceptance criteria\n- **AC-1** [unit] a\n")
    calls = []
    async def fake_spec(p, *a): calls.append("spec"); return {"final_verdict": "pass", "open_findings": []}
    async def fake_tests(p, *a): calls.append("tests"); return {"final_verdict": "pass", "open_findings": []}
    async def fake_code(p, *a): calls.append("code"); return {"final_verdict": "pass", "open_findings": []}
    monkeypatch.setattr(run, "spec_pipeline", fake_spec)
    monkeypatch.setattr(run, "tests_pipeline", fake_tests)
    monkeypatch.setattr(run, "code_pipeline", fake_code)
    monkeypatch.setattr(run, "lock_tests", lambda s: calls.append("lock"))
    monkeypatch.setattr(run, "open_for_reading", lambda p: None)
    # no approval given: stops after the spec, before any test or code spend
    r = asyncio.run(run.run_all(spec, ask=lambda q: False))
    assert (r["outcome"], r["stage"]) == ("stopped", "spec-approval") and calls == ["spec"]
    assert "Status: draft" in spec.read_text()
    # approval given: runs the rest, locking tests between tests and code
    calls.clear()
    r = asyncio.run(run.run_all(spec, ask=lambda q: True))
    assert r["outcome"] == "done" and calls == ["spec", "tests", "lock", "code"]
    assert run.is_approved(spec.read_text())


def test_run_all_stops_when_tests_need_a_human(tmp_path, monkeypatch):
    import asyncio
    import smedverk.run as run
    spec = tmp_path / "009-x.md"
    spec.write_text("# 009: X\n\nStatus: approved\n\n## Goal\ng\n\n## Out of scope\no\n")
    calls = []
    async def fake_tests(p, *a): return {"final_verdict": "needs_human", "open_findings": [{"problem": "weak test"}]}
    async def fake_code(p, *a): calls.append("code"); return {"final_verdict": "pass", "open_findings": []}
    monkeypatch.setattr(run, "tests_pipeline", fake_tests)
    monkeypatch.setattr(run, "code_pipeline", fake_code)
    r = asyncio.run(run.run_all(spec))
    assert r["outcome"] == "stopped" and r["stage"] == "tests" and "weak test" in r["reason"] and calls == []


def test_spec_summary_is_short_and_splits_manual_checks():
    from smedverk.run import spec_summary
    text = ("## Goal\nUp arrow and refresh.\n\n## Out of scope\nx\n\n## Acceptance criteria\n"
            "- **AC-1** [ui] The top bar shows an up arrow below the root. At the root there is none.\n"
            "- **AC-2b** [manual] On the phone, tap Refresh. The new video appears.\n")
    out = spec_summary(text)
    assert out.splitlines()[0] == "WHAT YOU GET: Up arrow and refresh."
    assert "  - The top bar shows an up arrow below the root." in out
    assert "At the root there is none" not in out
    assert "YOU CHECK ON THE PHONE:\n  - AC-2b: On the phone, tap Refresh." in out


def _spec_pipeline_calls(tmp_path, monkeypatch, review_findings, polish):
    import asyncio
    import smedverk.pipeline as pl
    spec = tmp_path / "009-x.md"
    spec.write_text("# 009: X\n\nStatus: draft\n")
    monkeypatch.setattr(pl, "REPO", tmp_path)
    monkeypatch.setattr(pl, "SPEC_POLISH", polish)
    calls = []
    async def fake_stage(stage, task, **kw):
        calls.append(("author" if stage.name == "spec" else stage.name, "polish" if "minor findings" in task else "write"))
        return {"stage": stage.name, "cost_usd": 0.1, "prompt_sha": "x"}
    async def fake_review(path, model):
        calls.append(("review", ""))
        verdict = "revise" if any(f["severity"] == "blocker" for f in review_findings) else "pass"
        return {"verdict": verdict, "findings": review_findings}, {"stage": "review-spec", "cost_usd": 0.1, "prompt_sha": "x"}
    monkeypatch.setattr(pl, "run_stage", fake_stage)
    monkeypatch.setattr(pl, "review", fake_review)
    monkeypatch.setattr(pl, "lint", lambda *a, **k: [])
    monkeypatch.setattr(pl, "RUNS", tmp_path)
    monkeypatch.setattr(pl, "tag_counts", lambda t: {})
    return calls, asyncio.run(pl.spec_pipeline(spec))


MINOR = {"criterion": "AC-1", "category": "ambiguity", "severity": "minor", "problem": "p", "suggestion": "s"}


def test_spec_pipeline_no_polish_by_default(tmp_path, monkeypatch):
    calls, s = _spec_pipeline_calls(tmp_path, monkeypatch, [MINOR], polish=False)
    assert calls == [("author", "write"), ("review", "")]
    assert s["final_verdict"] == "pass" and s["reviews"] == 1


def test_spec_pipeline_polish_when_enabled(tmp_path, monkeypatch):
    calls, s = _spec_pipeline_calls(tmp_path, monkeypatch, [MINOR], polish=True)
    assert calls == [("author", "write"), ("review", ""), ("author", "polish")]
    assert s["final_verdict"] == "pass"


def test_spec_pipeline_reviews_once_then_revises_without_rereview(tmp_path, monkeypatch):
    blocker = dict(MINOR, severity="blocker")
    calls, s = _spec_pipeline_calls(tmp_path, monkeypatch, [blocker], polish=False)
    assert calls == [("author", "write"), ("review", ""), ("author", "write")]
    assert s["reviews"] == 1


def test_run_resumes_at_code_when_tests_are_already_locked(tmp_path, monkeypatch):
    import asyncio
    import smedverk.run as run
    spec = tmp_path / "009-x.md"
    spec.write_text("# 009: X\n\nStatus: approved\n\n## Goal\ng\n\n## Out of scope\no\n")
    calls = []
    async def fake_tests(p, *a): calls.append("tests"); return {"final_verdict": "pass", "open_findings": []}
    async def fake_code(p, *a): calls.append("code"); return {"final_verdict": "pass", "open_findings": []}
    monkeypatch.setattr(run, "tests_pipeline", fake_tests)
    monkeypatch.setattr(run, "code_pipeline", fake_code)
    monkeypatch.setattr(run, "tests_locked", lambda s: True)
    monkeypatch.setattr(run, "RUNS", tmp_path)
    assert asyncio.run(run.run_all(spec))["outcome"] == "done" and calls == ["code"]
    assert "code" in run.read_status()


def test_status_file_roundtrip(tmp_path, monkeypatch):
    import smedverk.run as run
    monkeypatch.setattr(run, "RUNS", tmp_path)
    assert run.read_status() == "no run has been started"
    run.write_status(tmp_path / "009-x.md", "tests", note="round 1")
    out = run.read_status()
    assert "009-x.md: running at tests" in out and "round 1" in out


import pytest


@pytest.fixture(autouse=True)
def _isolate_run_logs(tmp_path, monkeypatch):
    """No test may write into the real runs/ directory."""
    import smedverk.run as run
    monkeypatch.setattr(run, "RUNS", tmp_path / "runs-isolated")


KT = '''class T {
    @Test fun ac1_one() {
        assertEquals("}", "{")
        listOf(1).forEach { println("x$it") }
    }

    @Test fun ac1b_keep() {
        check(true)
    }

    @Test fun ac1_exprBody() =
        assertThing(
            "a",
        )

    @Test fun ac11_keep() = assertThing("b")

    @Test fun ac2_keep() {
    }
}
'''


def test_remove_test_functions_handles_block_and_expression_bodies():
    from smedverk.amend import remove_test_functions
    out, removed = remove_test_functions(KT, "AC-1")
    assert removed == ["ac1_one", "ac1_exprBody"]
    for keep in ("ac1b_keep", "ac11_keep", "ac2_keep"):
        assert keep in out
    assert "ac1_" not in out and out.count("{") == out.count("}")


def test_parse_amends_lines():
    from smedverk.amend import parse_amends
    assert parse_amends("# 9: X\n\nStatus: draft\nAmends: 002 AC-1, 005 AC-6b\n") == [("002", "AC-1"), ("005", "AC-6b")]
    assert parse_amends("Status: draft\n") == []


def test_commit_run_makes_branch_and_commits_only_run_files(tmp_path, monkeypatch):
    import subprocess
    import smedverk.gitflow as g
    def sh(*a): return subprocess.run(a, cwd=tmp_path, capture_output=True, text=True, check=True).stdout.strip()
    sh("git", "init", "-q", "-b", "main")
    sh("git", "config", "user.email", "t@example.com"); sh("git", "config", "user.name", "T")
    (tmp_path / "specs").mkdir(); (tmp_path / "app").mkdir(); (tmp_path / "TODO.md").write_text("old")
    (tmp_path / "specs/009-x.md").write_text("# 009: Nice thing\n")
    sh("git", "add", "-A"); sh("git", "commit", "-q", "-m", "base")
    (tmp_path / "app/New.kt").write_text("class New")
    (tmp_path / "app/scratch.kt.tmpimpl").write_text("junk")
    (tmp_path / "TODO.md").write_text("unrelated edit")
    monkeypatch.setattr(g.runner, "REPO", tmp_path)
    branch = g.commit_run(tmp_path / "specs/009-x.md", {"cost_usd": 1.5})
    assert branch == "spec-009-x"
    assert sh("git", "branch", "--show-current") == "spec-009-x"
    assert sh("git", "show", "--name-only", "--format=%s", "HEAD").splitlines() == ["Spec 009: Nice thing (built by smedverk)", "", "app/New.kt"]
    status = sh("git", "status", "--porcelain")
    assert "TODO.md" in status and "tmpimpl" in status  # left alone
    assert g.commit_run(tmp_path / "specs/009-x.md", {"cost_usd": 0}) is None  # nothing new to commit


def test_install_degrades_to_a_hint_without_adb_or_phone(tmp_path, monkeypatch):
    import smedverk.device as d
    monkeypatch.setattr(d, "ADB", tmp_path / "no-adb")
    assert "no adb" in d.install()
    fake = tmp_path / "adb"
    fake.write_text("#!/bin/bash\necho 'List of devices attached'\n")
    fake.chmod(0o755)
    monkeypatch.setattr(d, "ADB", fake)
    assert "no phone found" in d.install()


def test_factory_doc_gets_one_row_per_spec_and_updates_in_place(tmp_path, monkeypatch):
    import smedverk.docs as d
    doc = tmp_path / "FACTORY.md"
    doc.write_text("| Step | What happened |\n|---|---|\n| Spec 001 | old |\n\n| Spec | Total cost | Notes |\n|---|---|---|\n| 001 browse | $1.00 | x |\n\nSindri today: 1 specs, 1 automated tests, installed and used on a real phone.\n")
    spec = tmp_path / "specs" / "006-x.md"
    spec.parent.mkdir()
    spec.write_text("# 006: Folder thing\n")
    (tmp_path / "app/src/test").mkdir(parents=True)
    (tmp_path / "app/src/test/A.kt").write_text("@Test fun ac1_a() {}\n@Test fun ac2_b() {}\n")
    monkeypatch.setattr(d.runner, "REPO", tmp_path)
    monkeypatch.setattr(d, "load_runs", lambda: [{"stage": "spec", "spec": "006-x.md", "cost_usd": 1.0, "model": "claude-opus-5-5"},
                                                 {"stage": "code", "spec": "006-x.md", "cost_usd": 0.5, "model": "claude-sonnet-5-5"}])
    assert d.update(spec, {"cost_usd": 1.5}, doc)
    assert d.update(spec, {"cost_usd": 1.5}, doc)  # second run replaces, never duplicates
    out = doc.read_text()
    assert out.count("| Spec 006 |") == 1 and out.count("| 006 ") == 1
    assert "$1.50 in total (code $0.50, spec $1.00)" in out
    assert "Sindri today: 1 specs, 2 automated tests" in out
    assert out.index("| Spec 006 |") > out.index("| Spec 001 |")


def test_telegram_ignores_everyone_but_the_allowed_user(monkeypatch):
    from smedverk.chat import Telegram
    t = Telegram("tok", 42)
    sent = []
    def fake_call(method, **p):
        if method == "getUpdates":
            return {"result": [
                {"update_id": 1, "message": {"from": {"id": 999}, "text": "build x | y | z"}},   # stranger
                {"update_id": 2, "message": {"from": {"id": 42}, "text": " Yes "}},
                {"update_id": 3, "message": {"from": {"id": 42}}},                                 # no text
            ]}
        sent.append((method, p))
        return {}
    monkeypatch.setattr(t, "_call", fake_call)
    assert t.poll(1) == ["Yes"] and t.offset == 4 and sent == []


def test_telegram_ask_needs_an_explicit_yes(monkeypatch):
    from smedverk.chat import Telegram
    t = Telegram("tok", 42)
    monkeypatch.setattr(t, "send", lambda text: None)
    answers = iter([["maybe"], ["yes"]])
    monkeypatch.setattr(t, "poll", lambda w=30: next(answers))
    assert t.ask("ok?") is False   # anything but a clear yes is a no
    assert t.ask("ok?") is True


def test_listen_parses_build_requests_and_numbers_specs(tmp_path):
    from smedverk.listen import create_spec, parse_build
    assert parse_build("build Sort order | By name. | Search.") == ("Sort order", "By name.", "Search.")
    assert parse_build("build only a title") is None and parse_build("hello") is None
    (tmp_path / "005-a.md").write_text("x")
    p = create_spec("Sort order", "By name.", "Search.", tmp_path)
    assert p.name == "006-sort-order.md" and "## Goal\nBy name." in p.read_text()


def test_run_logs_never_contain_the_home_folder():
    from pathlib import Path
    from smedverk.runner import dump_json
    out = dump_json({"tool": f"Read {Path.home()}/projects/x/spec.md"})
    assert str(Path.home()) not in out and "~/projects/x/spec.md" in out


def test_push_branch_pushes_only_that_branch(tmp_path, monkeypatch):
    import subprocess
    import smedverk.gitflow as g
    def sh(cwd, *a): return subprocess.run(a, cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()
    remote = tmp_path / "remote.git"; sh(tmp_path, "git", "init", "-q", "--bare", str(remote))
    work = tmp_path / "work"; work.mkdir()
    sh(work, "git", "init", "-q", "-b", "main"); sh(work, "git", "config", "user.email", "t@e.x"); sh(work, "git", "config", "user.name", "T")
    (work / "a.txt").write_text("a"); sh(work, "git", "add", "-A"); sh(work, "git", "commit", "-q", "-m", "a")
    sh(work, "git", "remote", "add", "origin", str(remote)); sh(work, "git", "checkout", "-q", "-b", "spec-009-x")
    monkeypatch.setattr(g.runner, "REPO", work)
    assert g.push_branch("spec-009-x") == "pushed spec-009-x"
    assert sh(remote, "git", "branch", "--list").split() == ["spec-009-x"]
    monkeypatch.setattr(g.runner, "REPO", tmp_path / "work2")


def test_amended_criterion_without_tests_counts_as_covered(tmp_path):
    from smedverk.testcheck import check
    spec = tmp_path / "005-x.md"
    spec.write_text("# 5: X\n\n## Acceptance criteria\n- **AC-1** [unit] Does a thing.\n- **AC-2** [unit] Old rule. _(amended by spec 006)_\n")
    tests = tmp_path / "t"
    tests.mkdir()
    (tests / "A.kt").write_text("class A { @Test fun ac1_works() {} }\n")
    assert check(spec, tests) == []
    spec.write_text(spec.read_text().replace(" _(amended by spec 006)_", ""))
    assert any("AC-2" in e for e in check(spec, tests))


def test_auto_approve_rules_and_card():
    import smedverk.run as run
    spec = ("# 1: x\n\nStatus: draft\n\n## Goal\ng\n\n## Out of scope\no\n\n## Acceptance criteria\n- **AC-1** [unit] a\n- **AC-2** [ui] b\n\n"
            "## Decisions\nd\n\n## Open questions\n_(none)_\n")
    assert run.can_auto_approve(spec, 2) and not run.can_auto_approve(spec, 1) and not run.can_auto_approve(spec, 0)
    assert not run.can_auto_approve(spec.replace("Status: draft", "Status: draft\nAmends: 002 AC-1"), 5)
    with_q = spec.replace("_(none)_", "- Which name? Recommend A.")
    assert run.open_questions(with_q) == ["Which name? Recommend A."] and not run.can_auto_approve(with_q, 5)
    card = run.decision_card("approve", ["fact"], "reply go")
    assert "Your job" in card and "reply go" in card and "fact" in card and card.startswith("+")


def test_blocked_coder_gets_one_automatic_test_fix(tmp_path, monkeypatch):
    import asyncio
    import smedverk.run as run
    spec = tmp_path / "009-x.md"
    spec.write_text("# 9: X\n\nStatus: approved\n\n## Goal\ng\n\n## Out of scope\no\n")
    runs = []
    async def fake_code(p, *a):
        runs.append("code")
        return {"final_verdict": "pass", "open_findings": []} if len(runs) > 1 else {"final_verdict": "needs_human", "open_findings": [], "blocked": "BLOCKED: t: x"}
    async def fake_fix(p, blocked, model): return True, "-old\n+new"
    monkeypatch.setattr(run, "code_pipeline", fake_code)
    monkeypatch.setattr(run, "fix_blocked_test", fake_fix)
    monkeypatch.setattr(run, "tests_locked", lambda s: True)
    monkeypatch.setattr(run, "RUNS", tmp_path)
    r = asyncio.run(run.run_all(spec))
    assert r["outcome"] == "done" and runs == ["code", "code"] and r["test_fixes"] == ["-old\n+new"]
    monkeypatch.setattr(run, "fix_blocked_test", lambda *a: _no_fix())
    runs.clear()
    async def still_blocked(p, *a):
        runs.append("code"); return {"final_verdict": "needs_human", "open_findings": [], "blocked": "BLOCKED: t: x"}
    monkeypatch.setattr(run, "code_pipeline", still_blocked)
    async def no_fix(p, b, m): return False, "nothing wrong"
    monkeypatch.setattr(run, "fix_blocked_test", no_fix)
    r = asyncio.run(run.run_all(spec))
    assert r["outcome"] == "stopped" and runs == ["code"] and r["test_fixes"] == []


def test_testfix_diff_helpers():
    from smedverk.testfix import diff_of
    assert diff_of({"a": "x\n"}, {"a": "y\n"}).count("\n") >= 3 and diff_of({"a": "x"}, {"a": "x"}) == ""


def test_amend_filter_removes_only_matching_tests():
    from smedverk.amend import parse_amends_full, remove_test_functions
    assert parse_amends_full("Amends: 001 AC-15 [topBar, crumb], 003 AC-9\n") == [("001", "AC-15", ("topBar", "crumb")), ("003", "AC-9", ())]
    src = "class T {\n    @Test fun ac15_topBarShows() {\n        x()\n    }\n\n    @Test fun ac15_rowShowsName() {\n        y()\n    }\n}\n"
    out, removed = remove_test_functions(src, "AC-15", ("topbar",))
    assert removed == ["ac15_topBarShows"] and "ac15_rowShowsName" in out
    out, removed = remove_test_functions(src, "AC-15")
    assert sorted(removed) == ["ac15_rowShowsName", "ac15_topBarShows"]


def test_find_adb_prefers_env_then_path_then_sdk_and_never_needs_wslpath(tmp_path, monkeypatch):
    import smedverk.device as d
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("ADB", str(tmp_path / "mine"))
    assert d.find_adb() == tmp_path / "mine"
    monkeypatch.delenv("ADB")
    on_path = tmp_path / "bin-adb"
    on_path.write_text("")
    monkeypatch.setattr(d.shutil, "which", lambda name: str(on_path) if name == "adb" else None)
    assert d.find_adb() == on_path
    monkeypatch.setattr(d.shutil, "which", lambda name: None)
    sdk = tmp_path / "Android/Sdk/platform-tools/adb"
    sdk.parent.mkdir(parents=True)
    sdk.write_text("")
    assert d.find_adb() == sdk
    sdk.unlink()
    assert d.find_adb() == tmp_path / "Android/platform-tools-win/adb.exe"  # nothing found: the old default, named in the hint
