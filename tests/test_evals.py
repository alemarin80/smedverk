import json

import pytest

from smedverk import evals, runner


@pytest.fixture
def product(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "REPO", tmp_path)
    monkeypatch.setattr(runner, "RUNS", tmp_path / "runs")
    (tmp_path / "runs").mkdir()
    (tmp_path / "smedverk.toml").write_text('[product]\nspecs = "."\nstate = "."\n')
    monkeypatch.setattr(evals, "product_dirs", lambda: [tmp_path])
    return tmp_path


def test_freeze_copies_only_approved(product):
    spec = product / "001-a.md"
    spec.write_text("# 1\n\nStatus: draft\n")
    with pytest.raises(ValueError):
        evals.freeze(spec)
    spec.write_text("# 1\n\nStatus: approved\n")
    evals.freeze(spec)
    assert evals.tickets() == ["001-a.md"]
    with pytest.raises(FileExistsError):
        evals.freeze(spec)


def test_dashboard_summarises_by_model(product):
    for i, (model, verdict, cost) in enumerate([("claude-sonnet-5-5", "pass", 1.0), ("claude-sonnet-5-5", "fail", 3.0)]):
        (product / "runs" / f"{i}-pipeline.json").write_text(json.dumps(
            {"pipeline": "code", "spec": "001-a.md", "coder_model": model, "final_verdict": verdict, "cost_usd": cost,
             "duration_s": 10, "revisions": i, "finished_at": "2026-11-02T10:00:00"}))
    s = evals.summary(evals.rows())
    assert s == [{"stage": "code", "model": "sonnet-5-5", "runs": 2, "pass_rate": 0.5, "cost": 2.0, "secs": 10, "revisions": 0.5}]
    assert "Smedverk metrics" in evals.dashboard()


def _git(repo, *args):
    import subprocess
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=repo, check=True, capture_output=True)


def test_freeze_keeps_the_human_draft_and_run_ticket_uses_it(product, monkeypatch):
    _git(product, "init", "-q")
    (product / "specs").mkdir()
    draft = "# 1: A\n\nStatus: draft\n\n## Goal\nG.\n\n## Out of scope\nO.\n\n## Acceptance criteria\n\n## Decisions\n- D1.\n\n## Open questions\n"
    (product / "specs/001-a.md").write_text(draft)
    _git(product, "add", "-A"); _git(product, "commit", "-qm", "draft")
    approved = draft.replace("Status: draft", "Status: approved").replace("## Acceptance criteria\n", "## Acceptance criteria\n- **AC-1** [unit] Works.\n")
    (product / "specs/001-a.md").write_text(approved)
    _git(product, "add", "-A"); _git(product, "commit", "-qm", "approved")
    evals.freeze(product / "specs/001-a.md")
    kept = (product / "evals/inputs/001-a.md").read_text()
    assert "AC-1" not in kept and "Status: draft" in kept and "D1." in kept

    seen = {}

    def fake(work, spec, model, review):
        seen["text"], seen["model"] = spec.read_text(), model
        return {"cost_usd": 1.5, "revisions": 1, "final_verdict": "pass", "criteria_by_tag": {"unit": 3}, "spec_lines": 40, "open_blockers": 0}
    monkeypatch.setattr(evals, "_run_spec", fake)
    row = evals.run_ticket("001-a.md", "claude-sonnet-5-5", "claude-sonnet-5-5", "t")
    assert seen["text"] == kept and seen["model"] == "claude-sonnet-5-5"
    assert row["cost_usd"] == 1.5 and evals.results()[0]["ticket"] == "001-a.md"
    import subprocess
    assert "smedverk-eval" not in subprocess.run(["git", "worktree", "list"], cwd=product, capture_output=True, text=True).stdout


def test_compare_shows_models_side_by_side():
    rs = [{"ticket": "001-a.md", "model": "claude-opus-5-5", "cost_usd": 2.0, "revisions": 1, "final_verdict": "pass", "criteria_by_tag": {"unit": 5}},
          {"ticket": "001-a.md", "model": "claude-sonnet-5-5", "cost_usd": 1.0, "revisions": 2, "final_verdict": "needs_human", "criteria_by_tag": {"unit": 4}}]
    out = evals.compare(rs)
    assert "$2.00 1rev 5AC pass" in out and "$1.00 2rev 4AC needs_human" in out and "average" in out


def test_change_effects_and_chart():
    from smedverk import evals
    rs = [{"when": f"2026-11-0{d} 10:00", "spec": f"00{d}", "stage": "spec", "model": "m", "cost": c, "secs": 1, "revisions": 0, "pass": True, "frozen": False}
          for d, c in ((1, 1.0), (2, 1.2), (4, 0.6), (5, 0.8))]
    ch = [{"id": "E99", "title": "t", "stages": ["spec"], "at": "2026-11-03T09:00:00+01:00"}, {"id": "E98", "title": "x", "stages": [], "at": "2026-11-03T09:00:00+01:00"}]
    [e] = evals.change_effects(rs, ch)
    assert (e["n_before"], e["n_after"]) == (2, 2) and round(e["before"], 2) == 1.1 and round(e["after"], 2) == 0.7
    svg = evals.stage_chart("spec", rs, ch)
    assert "E99" in svg and "E98" not in svg and svg.count("<circle") == 4
    assert evals.stage_chart("code", rs, ch) == ""


def test_changes_file_matches_efficiency_doc():
    import json, re
    from smedverk import evals
    ids_json = {c["id"] for c in json.loads(evals.CHANGES.read_text())}
    ids_doc = set(re.findall(r"^\| (E\d\d) \|", (evals.CHANGES.parent / "EFFICIENCY.md").read_text(), re.M))
    assert ids_json == ids_doc, "docs/efficiency-changes.json and docs/EFFICIENCY.md list different changes"


def test_spec_rows_group_by_spec_and_count_logged_stops(product):
    for i, (stage, cost) in enumerate([("spec", 0.5), ("test", 1.0), ("code", 0.7)]):
        (product / "runs" / f"20261110-10000{i}-{stage}-001-a.json").write_text(json.dumps(
            {"stage": stage, "spec": "001-a.md", "cost_usd": cost, "num_turns": 10, "started_at": "2026-11-10T10:00:00+00:00"}))
    (product / "001-a.md").write_text("# 1\n\nStatus: approved\n\n## Acceptance criteria\n- **AC-1** [unit] x\n- **AC-2** [ui] y\n\n## Decisions\n")
    (product / "runs" / "outcomes.jsonl").write_text(
        '{"spec": "001-a.md", "outcome": "stopped", "stage": "spec-approval"}\n{"spec": "001-a.md", "outcome": "done", "stage": "code"}\n')
    [r] = evals.spec_rows()
    assert r["spec"] == "001-a.md" and round(r["cost"], 2) == 2.2 and r["turns"] == 30 and r["criteria"] == 2 and r["stops"] == 1
    page = evals.dashboard()
    assert "All specs" in page and "001-a" in page
