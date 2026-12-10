import asyncio
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from smedverk import cost, pipeline, runner


@pytest.fixture
def fake_codex(monkeypatch, tmp_path):
    from smedverk import codex_agent

    calls = []
    verdict = {"verdict": "revise", "findings": [{"criterion": "AC-1", "category": "spec_fidelity",
               "severity": "blocker", "problem": "Wrong label", "suggestion": "Use spec label"}]}
    state: dict[str, Any] = {"status": "Logged in using ChatGPT", "output": verdict, "event": None}

    def process(argv, **kwargs):
        calls.append((argv, kwargs))
        command = subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        if "login" in argv:
            command.stdout = state["status"]
            return command
        if state["event"] == "timeout":
            raise subprocess.TimeoutExpired(argv, kwargs["timeout"])
        state["schema"] = json.loads(Path(argv[argv.index("--output-schema") + 1]).read_text())
        if state["output"] is not None:
            raw = state["output"]
            Path(argv[argv.index("--output-last-message") + 1]).write_text(raw if isinstance(raw, str) else json.dumps(raw))
        command.stdout = '\n'.join(map(json.dumps, [
            {"type": "thread.started", "thread_id": "local-test"},
            {"type": "turn.completed", "usage": {"input_tokens": 8, "cached_input_tokens": 3, "output_tokens": 4}},
        ]))
        if state["event"] in {"quota", "failure"}:
            command.returncode = 1
            command.stdout += '\n' + json.dumps({"type": "turn.failed", "error": {"message": "usage limit reached" if state["event"] == "quota" else "sandbox setup failed"}})
        if state["event"] == "workspace":
            command.stdout += '\n' + json.dumps({"type": "item.completed", "item": {
                "type": "command_execution", "status": "failed", "exit_code": 127,
                "aggregated_output": "workspace host executable not found"}})
        return command

    monkeypatch.setattr(codex_agent.subprocess, "run", process)
    monkeypatch.setattr(codex_agent.shutil, "which", lambda _: "/local/bin/codex")
    monkeypatch.setattr(runner, "_git_sha", lambda: "fake-git-sha")
    monkeypatch.setattr(runner, "RUNS", tmp_path / "runs")
    monkeypatch.setenv("OPENAI_API_KEY", "fake-key")
    monkeypatch.setenv("CODEX_API_KEY", "fake-key")
    return calls, state


def review(tmp_path, name="review-code", model="codex"):
    schema = pipeline.CODE_REVIEW_SCHEMA if name == "review-code" else pipeline.REVIEW_SCHEMA
    stage = runner.Stage(name, ["Read", "Glob", "Grep"], [], output_schema=schema)
    return asyncio.run(runner.run_stage(stage, "Review only", model=model, cwd=tmp_path))


@pytest.mark.parametrize("name", ["review-spec", "review-tests", "review-code"])
def test_codex_review_preserves_schema_and_usage(fake_codex, tmp_path, name):
    calls, state = fake_codex
    if name != "review-code":
        state["output"]["findings"][0]["category"] = "scope"
    rec = review(tmp_path, name)
    auth, launch = calls
    argv, kwargs = launch
    assert auth[0][-2:] == ["login", "status"]
    assert argv[argv.index("--sandbox") + 1] == "read-only"
    assert argv[argv.index("--ask-for-approval") + 1] == "never"
    assert argv[argv.index("--cd") + 1] == str(tmp_path)
    assert argv[-1] == "-" and "Review only" in kwargs["input"]
    assert all(key not in call[1]["env"] for call in calls for key in ("OPENAI_API_KEY", "CODEX_API_KEY"))
    assert state["schema"] == (pipeline.CODE_REVIEW_SCHEMA if name == "review-code" else pipeline.REVIEW_SCHEMA)
    assert rec["ok"] and rec["structured_output"] == state["output"]
    assert rec["cost_usd"] is None and rec["num_turns"] == 1
    assert rec["usage"]["output_tokens"] == 4 and rec["session_id"] == "local-test"


@pytest.mark.parametrize("event, output, subtype", [
    ("quota", None, "codex_quota"), ("timeout", None, "codex_timeout"),
    ("failure", None, "codex_failed"), (None, None, "codex_bad_output"),
    (None, "not JSON", "codex_bad_output"), (None, {"verdict": "pass", "findings": [42]}, "codex_bad_output"),
])
def test_codex_failure_is_logged_and_never_becomes_a_verdict(fake_codex, tmp_path, event, output, subtype):
    from smedverk.codex_agent import CodexReviewError

    _, state = fake_codex
    state.update(event=event, output=output)
    with pytest.raises(CodexReviewError, match="Codex"):
        review(tmp_path)
    rec = json.loads(next(runner.RUNS.glob("*.json")).read_text())
    assert not rec["ok"] and rec["subtype"] == subtype and rec["structured_output"] is None


def test_codex_refuses_non_chatgpt_login(fake_codex, tmp_path):
    from smedverk.codex_agent import CodexReviewError

    calls, state = fake_codex
    state["status"] = "Logged in using an API key"
    with pytest.raises(CodexReviewError, match="codex login"):
        review(tmp_path)
    assert len(calls) == 1


def test_codex_refuses_writing_stage_before_launch(fake_codex, tmp_path):
    from smedverk.codex_agent import CodexReviewError

    calls, _ = fake_codex
    with pytest.raises(CodexReviewError, match="review stages only"):
        review(tmp_path, name="code")
    assert not calls


def test_codex_reports_missing_cli(fake_codex, monkeypatch, tmp_path):
    from smedverk import codex_agent

    calls, _ = fake_codex
    monkeypatch.setattr(codex_agent.shutil, "which", lambda _: None)
    with pytest.raises(codex_agent.CodexReviewError, match="Install Codex CLI"):
        review(tmp_path)
    assert not calls


def test_subscription_review_is_not_a_zero_cost_observation(monkeypatch):
    runs = [{"spec": "001-demo.md", "stage": "review-spec", "model": "codex",
             "ok": True, "billing": "subscription", "cost_usd": None}]
    monkeypatch.setattr(cost, "load_runs", lambda: runs)
    assert cost.estimate(runs, ["review-spec"]) is None
    assert "cost not estimated" in cost.report()


def test_codex_rejects_verdict_after_workspace_tool_cannot_launch(fake_codex, tmp_path):
    from smedverk.codex_agent import CodexReviewError

    _, state = fake_codex
    state["event"] = "workspace"
    with pytest.raises(CodexReviewError, match="workspace command could not start"):
        review(tmp_path)
    rec = json.loads(next(runner.RUNS.glob("*.json")).read_text())
    assert rec["subtype"] == "codex_workspace" and rec["structured_output"] is None
