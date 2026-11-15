"""The Gemini backend, tested with a fake client: no network, no key, no cost."""
import asyncio
import fnmatch

import pytest

from smedverk import gemini_agent as ga
from smedverk.gemini_agent import ExtraTool, ModelTurn, ToolCall

MODEL = "gemini-3.8-flash"


class Fake:
    """Replays scripted turns and records what it was asked."""

    def __init__(self, *turns, fail_first=0):
        self.turns, self.calls, self.fail_first = list(turns), [], fail_first

    def generate(self, history, *, system, tools, model, level, schema):
        self.calls.append({"n_history": len(history), "tools": [t["name"] for t in tools], "level": level, "schema": schema, "system": system})
        if self.fail_first:
            self.fail_first -= 1
            raise RuntimeError("503 unavailable")
        return self.turns.pop(0)


def call(name, **args):
    return ToolCall(name, args, id=f"id-{name}")


def turn(text="", calls=(), prompt=1000, cached=0, out=100):
    return ModelTurn(text=text, calls=list(calls), prompt_tokens=prompt, cached_tokens=cached, output_tokens=out, raw=object())


def run(tmp_path, client, **kw):
    opts = dict(task="do it", system="sys", model=MODEL, effort="medium", tools=["Read", "Glob", "Grep", "Write", "Edit"],
                root=tmp_path, repo=tmp_path, may_write=lambda rel: fnmatch.fnmatch(rel, "out/*"), client=client)
    return asyncio.run(ga.run_agent(**(opts | kw)))


def test_plain_run_logs_usage_and_cost(tmp_path):
    r = run(tmp_path, Fake(turn("done", prompt=2_000_000, cached=1_000_000, out=1_000_000)), max_budget_usd=100)
    assert r.is_error is False and r.subtype == "success" and r.result == "done" and r.num_turns == 1
    # 1M fresh at 0.75 + 1M cached at 0.075 + 1M output at 3.75
    assert r.total_cost_usd == pytest.approx(0.75 + 0.075 + 3.75)
    assert r.usage == {"input_tokens": 1_000_000, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 1_000_000, "output_tokens": 1_000_000}


def test_unknown_model_is_refused_before_any_call(tmp_path):
    fake = Fake()
    with pytest.raises(ValueError, match="No price known"):
        run(tmp_path, fake, model="gemini-9-mystery")
    assert fake.calls == []


def test_tools_read_write_edit_grep_glob(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.kt").write_text("fun a() = 1\nfun b() = 2\n")
    fake = Fake(
        turn(calls=[call("Read", file_path="src/a.kt"), call("Grep", pattern=r"fun b"), call("Glob", pattern="src/**/*.kt")]),
        turn(calls=[call("Write", file_path="out/x.txt", content="hello\n"), call("Edit", file_path="out/x.txt", old_string="hello", new_string="bye")]),
        turn("ok"),
    )
    r = run(tmp_path, fake)
    assert r.is_error is False and r.num_turns == 3
    assert (tmp_path / "out" / "x.txt").read_text() == "bye\n"
    # the tool outputs, as the model sees them on its next turn
    cap = Fake(turn(calls=[call("Read", file_path="src/a.kt"), call("Grep", pattern=r"fun b"), call("Glob", pattern="src/**/*.kt")]), turn("ok"))
    seen = []
    orig = cap.generate
    cap.generate = lambda history, **k: (seen.append(list(history)), orig(history, **k))[1]
    run(tmp_path, cap)
    res = seen[1][-1]["results"]
    assert "1\tfun a() = 1" in res[0]["text"]
    assert res[1]["text"] == "src/a.kt:2:fun b() = 2"
    assert res[2]["text"] == "src/a.kt"


def test_write_guard_blocks_and_records_denial(tmp_path):
    fake = Fake(turn(calls=[call("Write", file_path="app/Main.kt", content="x")]), turn("gave up"))
    r = run(tmp_path, fake)
    assert not (tmp_path / "app").exists()
    assert r.permission_denials == [str(tmp_path.resolve() / "app" / "Main.kt")]
    assert r.is_error is False  # the model was told and carried on


def test_paths_outside_the_folder_are_refused(tmp_path):
    outside = tmp_path.parent / "secret.txt"
    outside.write_text("nope")
    sb = ga.Sandbox(tmp_path, tmp_path, lambda rel: True)
    with pytest.raises(ga.ToolError, match="outside"):
        sb.call("Read", {"file_path": str(outside)})
    with pytest.raises(ga.ToolError, match="outside"):
        sb.call("Write", {"file_path": "../evil.txt", "content": "x"})
    assert not (tmp_path.parent / "evil.txt").exists()


def test_edit_needs_a_unique_match(tmp_path):
    (tmp_path / "out").mkdir()
    f = tmp_path / "out" / "a.txt"
    f.write_text("x x")
    sb = ga.Sandbox(tmp_path, tmp_path, lambda rel: True)
    with pytest.raises(ga.ToolError, match="2 times"):
        sb.call("Edit", {"file_path": "out/a.txt", "old_string": "x", "new_string": "y"})
    sb.call("Edit", {"file_path": "out/a.txt", "old_string": "x", "new_string": "y", "replace_all": True})
    assert f.read_text() == "y y"


def test_tool_not_granted_to_the_stage_is_refused(tmp_path):
    fake = Fake(turn(calls=[call("Write", file_path="out/a.txt", content="x")]), turn("ok"))
    run(tmp_path, fake, tools=["Read"])
    assert fake.calls[0]["tools"] == ["Read"]
    assert not (tmp_path / "out").exists()


def test_extra_tool_runs_and_errors_become_results(tmp_path):
    async def fn(args):
        if args["filter"] == "bad":
            raise ValueError("bad filter")
        return "3 passed"

    extra = {"run_tests": ExtraTool({"name": "run_tests", "description": "d", "parameters": {"type": "object"}}, fn)}
    seen = []
    fake = Fake(turn(calls=[call("run_tests", filter="ok"), call("run_tests", filter="bad")]), turn("done"))
    orig = fake.generate
    fake.generate = lambda history, **k: (seen.append(list(history)), orig(history, **k))[1]
    r = run(tmp_path, fake, tools=["Read", "run_tests"], extra_tools=extra)
    assert r.is_error is False
    res = seen[1][-1]["results"]
    assert (res[0]["text"], res[0]["is_error"]) == ("3 passed", False)
    assert (res[1]["text"], res[1]["is_error"]) == ("bad filter", True)
    assert fake.calls[0]["tools"] == ["Read", "run_tests"]


def test_turn_limit(tmp_path):
    loop = [turn(calls=[call("Glob", pattern="*")]) for _ in range(5)]
    r = run(tmp_path, Fake(*loop), max_turns=3)
    assert r.is_error and r.subtype == "error_max_turns" and r.num_turns == 3


def test_budget_limit_stops_after_the_call_that_crosses_it(tmp_path):
    big = [turn(calls=[call("Glob", pattern="*")], prompt=1_000_000, out=0) for _ in range(5)]  # $0.75 each
    r = run(tmp_path, Fake(*big), max_budget_usd=1.0)
    assert r.is_error and r.subtype == "error_max_budget_usd" and r.num_turns == 2


def test_structured_output_uses_a_final_call_without_tools(tmp_path):
    schema = {"type": "object", "properties": {"verdict": {"type": "string"}}}
    fake = Fake(turn("looks fine"), turn('{"verdict": "pass"}'))
    r = run(tmp_path, fake, schema=schema, tools=["Read"])
    assert r.structured_output == {"verdict": "pass"} and r.subtype == "success"
    assert fake.calls[0]["schema"] is None and fake.calls[0]["tools"] == ["Read"]
    assert fake.calls[1]["schema"] == schema and fake.calls[1]["tools"] == []


def test_bad_json_is_an_error(tmp_path):
    r = run(tmp_path, Fake(turn("x"), turn("not json")), schema={"type": "object"}, tools=["Read"])
    assert r.is_error and r.subtype == "error_bad_json"


def test_api_errors_are_retried_then_reported(tmp_path):
    slept = []

    async def nosleep(s):
        slept.append(s)

    ok = run(tmp_path, Fake(turn("fine"), fail_first=2), sleep=nosleep)
    assert ok.is_error is False and slept == [2, 4]
    slept.clear()
    bad = run(tmp_path, Fake(fail_first=99), sleep=nosleep, retries=2)
    assert bad.is_error and bad.subtype == "error_api" and "503" in bad.result and bad.total_cost_usd == 0


def test_effort_maps_to_a_level_the_model_accepts():
    assert ga.thinking_level("high", "gemini-4-hydrogen") == "high"
    assert ga.thinking_level("max", "gemini-3.8-flash") == "high"  # no xhigh there -> high
    assert ga.thinking_level("xhigh", "gemini-4-hydrogen") == "xhigh"
    assert ga.thinking_level("max", "gemini-4-hydrogen") == "xhigh"
    assert ga.thinking_level("xhigh", "gemini-4-carbon") == "high"
    assert ga.thinking_level("medium", "gemini-3.8-flash") == "medium"
    assert ga.thinking_level("low", "gemini-3.6-flash") == "low"
    assert ga.thinking_level("minimal", "gemini-3.8-flash") == "low"  # minimal unsupported -> nearest allowed
    assert ga.thinking_level("weird", "gemini-3.8-flash") == "medium"


def test_is_gemini():
    assert ga.is_gemini("gemini-3.8-flash") and not ga.is_gemini("claude-opus-5-5")
