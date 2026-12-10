"""Run one Smedverk stage as a Claude Agent SDK session, with a write guard and a cost/usage log."""
from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    HookMatcher,
    ResultMessage,
    TextBlock,
    ToolUseBlock,
    query,
)

from . import codex_agent, config, gemini_agent

SMEDVERK = Path(__file__).resolve().parents[2]      # the factory
REPO = config.find_product(SMEDVERK)                # the product being built
CFG = config.load(REPO)
PROMPTS = SMEDVERK / "prompts"
RUNS = REPO / CFG.state / "runs"

DEFAULT_MODEL = "claude-opus-5-5"


@dataclass
class Stage:
    name: str
    tools: list[str]
    writable: list[str]  # repo-relative glob patterns this stage may Write/Edit ("*" crosses "/")
    effort: str = ""  # empty: from [effort] in smedverk.toml, by stage name
    max_turns: int = 40
    max_budget_usd: float = 2.0
    max_same_test_runs: int = 0  # refuse the same run_tests filter after this many runs in one stage (0 = no limit)
    max_test_runs: int = 0       # refuse any run_tests call after this many in one stage (0 = no limit)
    output_schema: dict | None = None  # JSON schema -> structured_output on the result
    mcp_servers: dict = field(default_factory=dict)  # in-process tools, e.g. {"smedverk": run_tests server}
    protected: list[str] = field(default_factory=list)  # patterns never writable, even if matched by `writable`
    extra: dict = field(default_factory=dict)  # free-form labels for the run log

    @property
    def system_prompt(self) -> str:
        text = (PROMPTS / f"{self.name}.md").read_text()
        for token, value in (("{PRODUCT}", CFG.description), ("{PKG}", CFG.package), ("{PKG_PATH}", CFG.package_path)):
            text = text.replace(token, value)
        return text


def may_write(rel: str, writable: list[str], protected: list[str]) -> bool:
    return any(fnmatch.fnmatch(rel, p) for p in writable) and not any(fnmatch.fnmatch(rel, p) for p in protected)


class RepeatGuard:
    """Counts run_tests calls per filter. Past the limit the call is refused with a message that tells the agent to
    stop and report BLOCKED: a stage that runs one test over and over is fighting a test it cannot satisfy
    (sindri 015: one locked test run 9 times in a 112-turn, $2.17 code stage; the stage median is 17 turns)."""

    def __init__(self, limit: int, total_limit: int = 0):
        self.limit = limit
        self.total_limit = total_limit
        self.total = 0
        self.counts: dict[str, int] = {}
        self.refused: list[str] = []

    def check(self, test_filter: str) -> str | None:
        """None to allow the run, else the reason it is refused. Two limits: one filter run too often, and too many runs in
        total (a coder that tries `spec029.*`, then the class, then the one test is not caught by the first limit)."""
        n = self.counts.get(test_filter, 0) + 1
        self.counts[test_filter] = n
        self.total += 1
        if self.total_limit and self.total > self.total_limit:
            self.refused.append(test_filter)
            return (f"You have already run tests {self.total - 1} times in this stage; no more runs. "
                    "If a locked test cannot be satisfied honestly, stop now and make the last line of your summary "
                    "`BLOCKED: <test name>: <why>`. Otherwise stop and report what is still failing.")
        if not self.limit or n <= self.limit:
            return None
        self.refused.append(test_filter)
        return (f"You have already run `{test_filter}` {n - 1} times in this stage; no more runs of it. "
                "If a locked test cannot be satisfied honestly, stop now and make the last line of your summary "
                "`BLOCKED: <test name>: <why>`. Otherwise fix the cause in the code first; do not keep re-running.")


def _repeat_guard(guard: RepeatGuard):
    async def hook(input_data, tool_use_id, context):
        reason = guard.check(str(input_data.get("tool_input", {}).get("filter", "")))
        if reason is None:
            return {}
        return {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                       "permissionDecisionReason": reason}}

    return hook


def _write_guard(stage: Stage):
    async def hook(input_data, tool_use_id, context):
        raw = input_data.get("tool_input", {}).get("file_path", "")
        target = (Path(raw) if Path(raw).is_absolute() else REPO / raw).resolve()
        try:
            rel = str(target.relative_to(REPO))
        except ValueError:
            rel = None
        if rel is not None and may_write(rel, stage.writable, stage.protected):
            return {}
        return {
            "hookSpecificOutput": {
                "hookEventName": "PreToolUse",
                "permissionDecision": "deny",
                "permissionDecisionReason": f"Stage '{stage.name}' may only write {stage.writable}"
                + (f", never {stage.protected}" if stage.protected else ""),
            }
        }

    return hook


def dump_json(obj) -> str:
    """JSON for a run log, with the user's home folder shown as ~ so logs never carry a username."""
    return json.dumps(obj, indent=2, default=str).replace(str(Path.home()), "~")


def _git_sha() -> str:
    r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True)
    return r.stdout.strip() or "uncommitted"


async def _run_claude(stage: Stage, task: str, model: str, effort: str, prompt_text: str, cwd: Path, quiet: bool, note_tool, guard: RepeatGuard):
    options = ClaudeAgentOptions(
        system_prompt=prompt_text,
        tools=[t for t in stage.tools if not t.startswith("mcp__")],
        allowed_tools=stage.tools,
        mcp_servers=stage.mcp_servers,
        permission_mode="dontAsk",
        cwd=str(cwd),
        model=model,
        effort=effort,
        max_turns=stage.max_turns,
        max_budget_usd=stage.max_budget_usd,
        setting_sources=["project"],  # project CLAUDE.md only; ignore the user's personal settings
        hooks={"PreToolUse": [HookMatcher(matcher="Write|Edit", hooks=[_write_guard(stage)]),
                              HookMatcher(matcher="mcp__smedverk__run_tests", hooks=[_repeat_guard(guard)])]},
        output_format={"type": "json_schema", "schema": stage.output_schema} if stage.output_schema else None,
    )
    result = None
    async for msg in query(prompt=task, options=options):
        if isinstance(msg, AssistantMessage):
            for block in msg.content:
                if isinstance(block, ToolUseBlock):
                    note_tool(block.name, block.input)
                elif isinstance(block, TextBlock) and block.text.strip() and not quiet:
                    print(block.text.strip())
        elif isinstance(msg, ResultMessage):
            result = msg
    return result


async def _run_gemini(stage: Stage, task: str, model: str, effort: str, prompt_text: str, cwd: Path, quiet: bool, note_tool, guard: RepeatGuard):
    """Same stage on the Gemini API: our own loop, same write rules, same limits, same result fields."""
    from .gradle import RUN_TESTS_TOOL, run_tests, summarize

    async def run_tests_fn(args: dict) -> str:
        if reason := guard.check(str(args.get("filter", ""))):
            return reason
        return summarize(await run_tests(args["filter"]))  # ValueError (bad filter) becomes an error result

    extra = {"run_tests": gemini_agent.ExtraTool(
        decl={"name": "run_tests", "description": "Compile the product and run its unit tests matching a package filter, e.g. '<package>.spec001.*'. Returns compile errors, or each test's status with its failure message.",
              "parameters": {"type": "object", "properties": {"filter": {"type": "string"}}, "required": ["filter"]}},
        fn=run_tests_fn)}
    names = ["run_tests" if t == RUN_TESTS_TOOL else t for t in stage.tools]
    return await gemini_agent.run_agent(
        task=task, system=prompt_text, model=model, effort=effort, tools=names, root=cwd, repo=REPO,
        may_write=lambda rel: may_write(rel, stage.writable, stage.protected), extra_tools=extra,
        max_turns=stage.max_turns, max_budget_usd=stage.max_budget_usd, schema=stage.output_schema,
        on_tool=note_tool, on_text=None if quiet else print)


async def run_stage(stage: Stage, task: str, model: str = DEFAULT_MODEL, cwd: Path = REPO, log_name: str = "", quiet: bool = False, retry: bool = False) -> dict:
    use_codex = codex_agent.is_codex(model)
    schema = stage.output_schema
    if use_codex and (stage.name not in codex_agent.REVIEW_STAGES or stage.writable or stage.mcp_servers or not schema):
        raise codex_agent.CodexReviewError("Codex is supported for read-only review stages only.")
    effort = stage.effort or CFG.effort_for(stage.name, retry)
    prompt_text = stage.system_prompt
    started = dt.datetime.now(dt.timezone.utc)
    tool_calls: list[str] = []
    guard = RepeatGuard(stage.max_same_test_runs, stage.max_test_runs)

    def note_tool(name: str, args: dict) -> None:
        arg = args.get("file_path") or args.get("pattern") or args.get("filter") or ""
        arg = str(arg).replace(str(REPO) + "/", "")
        tool_calls.append(f"{name} {arg}".strip())
        print(f"  [{stage.name}] {name.replace('mcp__smedverk__', '')} {arg}")

    if use_codex and schema:
        result = await codex_agent.run_review(f"{prompt_text}\n\n{task}", schema, cwd, model)
    elif gemini_agent.is_gemini(model):
        result = await _run_gemini(stage, task, model, effort, prompt_text, cwd, quiet, note_tool, guard)
    else:
        result = await _run_claude(stage, task, model, effort, prompt_text, cwd, quiet, note_tool, guard)

    record = {
        "stage": stage.name,
        "task": task,
        "model": model,
        "effort": effort,
        "retry": retry,
        "prompt_sha": hashlib.sha256(prompt_text.encode()).hexdigest()[:12],
        "git_sha": _git_sha(),
        "started_at": started.isoformat(),
        "tool_calls": tool_calls,
        "refused_test_runs": guard.refused,
        **stage.extra,
    }
    if use_codex:
        record["billing"] = "subscription"
    if result:
        record |= {
            "ok": not result.is_error,
            "subtype": result.subtype,
            "duration_ms": result.duration_ms,
            "num_turns": result.num_turns,
            "cost_usd": result.total_cost_usd,
            "usage": result.usage,
            "permission_denials": [str(d) for d in (result.permission_denials or [])],
            "session_id": result.session_id,
            "structured_output": result.structured_output,
            "result_text": (result.result or "")[:4000],
        }
    if use_codex and result:
        print(f"  [{stage.name}] Codex: {result.subtype} · subscription (cost not estimated)")
    elif result:
        from .cost import tokens_line
        note = "" if gemini_agent.is_gemini(model) else " (API-equivalent)"  # Claude runs use the login, Gemini bills for real
        print(f"  [{stage.name}] done · ${result.total_cost_usd or 0:.2f}{note} · {tokens_line(result.usage)}")
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{started:%Y%m%d-%H%M%S}-{stage.name}{('-' + log_name) if log_name else ''}.json"
    out.write_text(dump_json(record))
    if use_codex and result and result.is_error:
        raise codex_agent.CodexReviewError(f"{stage.name}: Codex review failed: {result.result}")
    return record
