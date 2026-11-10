import asyncio
import datetime as dt

from smedverk import autopilot as ap

TODO = """# TODO
- [ ] 010 Show weight history [auto]
  - Goal: The user sees the last 10 weights.
  - Out of scope: Charts.
- [ ] 011 No sections [auto]
- [ ] 012 Manual one
- [x] 013 Done [auto]
"""


def test_parse_todo_only_open_auto_items():
    items = ap.parse_todo(TODO)
    assert [(i.num, i.title) for i in items] == [("010", "Show weight history"), ("011", "No sections")]
    assert items[0].goal == "The user sees the last 10 weights." and items[0].scope == "Charts."
    assert items[1].goal == ""


def test_spent_today_counts_only_today():
    now = dt.datetime.now(dt.timezone.utc)
    old = now - dt.timedelta(days=2)
    runs = [{"started_at": now.isoformat(), "cost_usd": 1.5}, {"started_at": old.isoformat(), "cost_usd": 9}, {"cost_usd": 3}]
    assert ap.spent_today(runs) == 1.5


def _setup(tmp_path, monkeypatch, runs=()):
    (tmp_path / "TODO.md").write_text(TODO)
    monkeypatch.setattr(ap, "REPO", tmp_path)
    monkeypatch.setattr(ap, "load_runs", lambda: list(runs))
    monkeypatch.setattr(ap, "all_runs", lambda: list(runs))
    monkeypatch.setattr("smedverk.run.notify", lambda m: None)
    monkeypatch.setattr("smedverk.docs.update", lambda *a, **k: True)
    monkeypatch.setattr("smedverk.gitflow.commit_run", lambda spec, result: "spec-010-x")


def test_autopilot_builds_marks_done_and_skips_incomplete(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(ap, "already_built", lambda n: False)
    monkeypatch.setattr(ap, "dirty_files", lambda: [])
    calls = []
    async def fake_run(path, auto_approve, ask, approve_up_to):
        calls.append((path.name, auto_approve, ask("q"), approve_up_to))
        return {"outcome": "done", "stage": "code", "reason": "", "cost_usd": 2.0}
    r = asyncio.run(ap.autopilot(6, run=fake_run, approve_up_to=7))
    assert [c[0] for c in calls] == ["010-show-weight-history.md", "011-no-sections.md"]
    assert len(r["built"]) == 2 and "010" in r["built"][0] and "011" in r["built"][1]
    assert "- [x] 010 Show weight history (built by autopilot, branch spec-010-x" in (tmp_path / "TODO.md").read_text()
    assert "Goal:" in (tmp_path / "TODO.md").read_text()


def test_autopilot_stops_at_budget_and_dry_run_spends_nothing(tmp_path, monkeypatch):
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    _setup(tmp_path, monkeypatch, runs=[{"started_at": now, "cost_usd": 5.0, "stage": "x"}])
    async def never(*a, **k): raise AssertionError("must not run")
    monkeypatch.setattr(ap, "already_built", lambda n: False)
    monkeypatch.setattr(ap, "dirty_files", lambda: [])
    r = asyncio.run(ap.autopilot(6, run=never))
    assert r["stopped"] and "budget" in r["stopped"] and not r["built"]
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(ap, "already_built", lambda n: False)
    r = asyncio.run(ap.autopilot(6, dry_run=True, run=never))
    assert r["built"] and "would run" in r["built"][0] and not (tmp_path / "specs").exists()


def test_autopilot_stops_when_the_repo_is_dirty_and_skips_built(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(ap, "already_built", lambda n: n == "010")
    monkeypatch.setattr(ap, "dirty_files", lambda: [" M app/X.kt"])
    async def never(*a, **k): raise AssertionError("must not run")
    r = asyncio.run(ap.autopilot(6, run=never))
    assert r["stopped"] and "uncommitted" in r["stopped"] and not r["built"]
    assert ap.parse_todo("- [auto] 004 Smooth it\n")[0].num == "004"


def test_autopilot_collects_a_spec_that_needs_approval(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(ap, "already_built", lambda n: False)
    monkeypatch.setattr(ap, "dirty_files", lambda: [])
    async def stops(path, **k):
        return {"outcome": "stopped", "stage": "spec-approval", "reason": "waiting for your approval", "cost_usd": 0.7}
    r = asyncio.run(ap.autopilot(6, run=stops))
    assert r["waiting"] and not r["built"] and "- [ ] 010" in (tmp_path / "TODO.md").read_text()


def test_generated_text_never_contains_the_placeholder_word(tmp_path, monkeypatch):
    import re
    from smedverk.lint import PLACEHOLDER
    _setup(tmp_path, monkeypatch)
    monkeypatch.setattr(ap, "already_built", lambda n: False)
    monkeypatch.setattr(ap, "dirty_files", lambda: [])
    async def fake_run(path, **k):
        assert not PLACEHOLDER.search(path.read_text()), "generated draft trips the placeholder lint"
        return {"outcome": "done", "stage": "code", "reason": "", "cost_usd": 1.0}
    asyncio.run(ap.autopilot(6, run=fake_run))
