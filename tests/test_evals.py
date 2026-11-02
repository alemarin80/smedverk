import json

import pytest

from smedverk import evals, runner


@pytest.fixture
def product(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "REPO", tmp_path)
    monkeypatch.setattr(runner, "RUNS", tmp_path / "runs")
    (tmp_path / "runs").mkdir()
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
