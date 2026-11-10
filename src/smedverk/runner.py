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

from . import config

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


async def run_stage(stage: Stage, task: str, model: str = DEFAULT_MODEL, cwd: Path = REPO, log_name: str = "", quiet: bool = False, retry: bool = False) -> dict:
    effort = stage.effort or CFG.effort_for(stage.name, retry)
    prompt_text = stage.system_prompt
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
        hooks={"PreToolUse": [HookMatcher(matcher="Write|Edit", hooks=[_write_guard(stage)])]},
        output_format={"type": "json_schema", "schema": stage.output_schema} if stage.output_schema else None,
    )

    started = dt.datetime.now(dt.timezone.utc)
    result: ResultMessage | None = None
    tool_calls: list[str] = []
    async for msg in query(prompt=task, options=options):
        if isinstance(msg, AssistantMessage):
            for block in msg.content:
                if isinstance(block, ToolUseBlock):
                    arg = block.input.get("file_path") or block.input.get("pattern") or block.input.get("filter") or ""
                    arg = str(arg).replace(str(REPO) + "/", "")
                    tool_calls.append(f"{block.name} {arg}".strip())
                    print(f"  [{stage.name}] {block.name.replace('mcp__smedverk__', '')} {arg}")
                elif isinstance(block, TextBlock) and block.text.strip() and not quiet:
                    print(block.text.strip())
        elif isinstance(msg, ResultMessage):
            result = msg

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
        **stage.extra,
    }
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
    if result:
        from .cost import tokens_line
        print(f"  [{stage.name}] done · ${result.total_cost_usd or 0:.2f} (API-equivalent) · {tokens_line(result.usage)}")
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / f"{started:%Y%m%d-%H%M%S}-{stage.name}{('-' + log_name) if log_name else ''}.json"
    out.write_text(dump_json(record))
    return record
