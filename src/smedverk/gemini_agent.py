"""A small agent loop on the Gemini API, so a stage can run on a `gemini-*` model instead of the Claude Agent SDK.

The Claude SDK gives the factory a loop, file tools, a write hook, limits and cost numbers. The Gemini API gives only
a model endpoint, so this module supplies the rest: the tools (Read, Glob, Grep, Write, Edit, plus an optional
`run_tests`), the write guard, the turn and dollar limits, and a result shaped like the SDK's `ResultMessage`.

Nothing here imports the rest of the factory, so it can be tested with a fake client and no network. The one
function that talks to Google is `GenAIClient.generate`; the key is read from $GEMINI_API_KEY by the SDK.
"""
from __future__ import annotations

import asyncio
import fnmatch
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Protocol

# --------------------------------------------------------------------------- models and prices

@dataclass(frozen=True)
class ModelInfo:
    input: float               # USD per 1M prompt tokens
    output: float              # USD per 1M output tokens (thinking tokens are billed as output)
    cached: float              # USD per 1M cached prompt tokens
    levels: tuple[str, ...]    # thinking levels the model accepts


# Paid-tier prices read from Google's pricing and thinking docs on 2026-11-15 (summarised by a fetch tool, so check
# them against https://ai.google.dev/gemini-api/docs/pricing before trusting a budget). An unknown model is refused,
# because the dollar cap cannot work without a price. Announced increases: gemini-4-carbon and gemini-4-argon double
# on 2026-12-01; gemini-3.8-flash and gemini-3.6-flash double on 2027-01-01 (update this table then).
MODELS: dict[str, ModelInfo] = {
    "gemini-4-hydrogen": ModelInfo(1.50, 7.50, 0.075, ("low", "medium", "high", "xhigh")),
    "gemini-4-carbon": ModelInfo(2.00, 10.00, 0.10, ("low", "medium", "high")),
    "gemini-4-argon": ModelInfo(2.00, 10.00, 0.10, ("low", "medium", "high")),
    "gemini-3.8-flash": ModelInfo(0.75, 3.75, 0.075, ("low", "medium", "high")),
    "gemini-3.6-flash": ModelInfo(0.75, 3.75, 0.075, ("minimal", "low", "medium", "high")),
    "gemini-3.5-flash-lite": ModelInfo(0.30, 2.50, 0.03, ("minimal", "low", "medium", "high")),
    "gemini-3.1-flash-lite": ModelInfo(0.25, 1.50, 0.025, ("minimal", "low", "medium", "high")),
    "gemini-3-flash-preview": ModelInfo(0.50, 3.00, 0.05, ("minimal", "low", "medium", "high")),
    # Pro is cheaper below 200k prompt tokens; the dearer rate is used so a budget cap errs on the safe side.
    "gemini-3.1-pro-preview": ModelInfo(4.00, 18.00, 0.40, ("low", "medium", "high")),
}

_EFFORT_ORDER = ["minimal", "low", "medium", "high", "xhigh"]


def is_gemini(model: str) -> bool:
    return model.startswith("gemini")


def model_info(model: str) -> ModelInfo:
    try:
        return MODELS[model]
    except KeyError:
        raise ValueError(f"No price known for {model!r}; add it to MODELS in gemini_agent.py (known: {', '.join(MODELS)})") from None


def thinking_level(effort: str, model: str) -> str:
    """Map the factory's effort (low..max) to the highest-not-above level the model accepts ("max" means xhigh)."""
    want = "xhigh" if effort == "max" else effort
    if want not in _EFFORT_ORDER:
        want = "medium"
    allowed = model_info(model).levels
    for lvl in reversed(_EFFORT_ORDER[: _EFFORT_ORDER.index(want) + 1]):
        if lvl in allowed:
            return lvl
    return allowed[0]


def cost_usd(model: str, prompt: int, cached: int, output: int) -> float:
    m = model_info(model)
    return ((prompt - cached) * m.input + cached * m.cached + output * m.output) / 1_000_000


# --------------------------------------------------------------------------- client interface

@dataclass
class ToolCall:
    name: str
    args: dict
    id: str = ""


@dataclass
class ModelTurn:
    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0       # all prompt tokens, cached ones included
    cached_tokens: int = 0
    output_tokens: int = 0       # visible output plus thinking
    raw: Any = None              # the SDK's own content object; sent back verbatim (keeps thought signatures)


class Client(Protocol):
    def generate(self, history: list[dict], *, system: str, tools: list[dict], model: str, level: str, schema: dict | None) -> ModelTurn: ...


class GenAIClient:
    """The only code that touches the network. Needs `google-genai` and $GEMINI_API_KEY."""

    def __init__(self):
        from google import genai
        self._genai = genai
        self._client = genai.Client()

    def generate(self, history, *, system, tools, model, level, schema):
        from google.genai import types
        contents = []
        for h in history:
            if h["role"] == "user":
                contents.append(types.Content(role="user", parts=[types.Part(text=h["text"])]))
            elif h["role"] == "model":
                contents.append(h["raw"])
            else:  # tool results
                contents.append(types.Content(role="user", parts=[
                    types.Part(function_response=types.FunctionResponse(
                        name=r["name"], id=r.get("id") or None,
                        response={"error": r["text"]} if r["is_error"] else {"output": r["text"]}))
                    for r in h["results"]]))
        cfg: dict[str, Any] = {
            "system_instruction": system,
            "thinking_config": types.ThinkingConfig(thinking_level=level.upper()),
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if tools:
            cfg["tools"] = [types.Tool(function_declarations=[
                types.FunctionDeclaration(name=t["name"], description=t["description"], parameters_json_schema=t["parameters"]) for t in tools])]
        if schema:
            cfg["response_mime_type"] = "application/json"
            cfg["response_json_schema"] = schema
        resp = self._client.models.generate_content(model=model, contents=contents, config=types.GenerateContentConfig(**cfg))
        cand = resp.candidates[0] if resp.candidates else None
        content = cand.content if cand and cand.content else types.Content(role="model", parts=[])
        parts = content.parts or []
        u = resp.usage_metadata
        g = lambda *names: next((getattr(u, n) or 0 for n in names if u is not None and getattr(u, n, None) is not None), 0)
        return ModelTurn(
            text="".join(p.text for p in parts if p.text and not p.thought),
            calls=[ToolCall(p.function_call.name, dict(p.function_call.args or {}), p.function_call.id or "") for p in parts if p.function_call],
            prompt_tokens=g("prompt_token_count"),
            cached_tokens=g("cached_content_token_count"),
            output_tokens=g("candidates_token_count", "response_token_count") + g("thoughts_token_count"),
            raw=content,
        )


# --------------------------------------------------------------------------- tools

MAX_READ_LINES = 2000
MAX_HITS = 200
SKIP_DIRS = {".git", ".gradle", "build", "node_modules", ".idea", "__pycache__", ".venv"}

TOOL_DECLS: dict[str, dict] = {
    "Read": {"name": "Read", "description": "Read a text file with line numbers. Use offset and limit for big files.",
             "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "offset": {"type": "integer", "description": "first line, 1-based"}, "limit": {"type": "integer"}}, "required": ["file_path"]}},
    "Glob": {"name": "Glob", "description": "List files matching a glob such as 'app/src/**/*.kt'.",
             "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}}, "required": ["pattern"]}},
    "Grep": {"name": "Grep", "description": "Search file contents with a regular expression. Returns path:line:text.",
             "parameters": {"type": "object", "properties": {"pattern": {"type": "string"}, "path": {"type": "string", "description": "folder or file, default '.'"}, "glob": {"type": "string", "description": "only files whose name matches, e.g. '*.kt'"}}, "required": ["pattern"]}},
    "Write": {"name": "Write", "description": "Create or overwrite a file with the given content.",
              "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "content": {"type": "string"}}, "required": ["file_path", "content"]}},
    "Edit": {"name": "Edit", "description": "Replace old_string with new_string in a file. old_string must occur exactly once unless replace_all is true.",
             "parameters": {"type": "object", "properties": {"file_path": {"type": "string"}, "old_string": {"type": "string"}, "new_string": {"type": "string"}, "replace_all": {"type": "boolean"}}, "required": ["file_path", "old_string", "new_string"]}},
}


@dataclass
class ExtraTool:
    """A tool the caller supplies (e.g. run_tests). `fn` takes the args dict and returns text; raise ValueError for an error result."""
    decl: dict
    fn: Callable[[dict], Awaitable[str]]


class ToolError(Exception):
    pass


class Sandbox:
    """Executes the file tools inside `root`; writes also go through `may_write(rel)` (relative to `repo`)."""

    def __init__(self, root: Path, repo: Path, may_write: Callable[[str], bool]):
        self.root, self.repo, self.may_write = root.resolve(), repo.resolve(), may_write
        self.denials: list[str] = []

    def _path(self, raw: str) -> Path:
        p = (Path(raw) if Path(raw).is_absolute() else self.root / raw).resolve()
        if p != self.root and self.root not in p.parents:
            raise ToolError(f"{raw} is outside the working folder")
        return p

    def _writable(self, p: Path) -> None:
        try:
            rel = str(p.relative_to(self.repo))
        except ValueError:
            rel = None
        if rel is None or not self.may_write(rel):
            self.denials.append(str(p))
            raise ToolError(f"Not allowed to write {rel or p}. This stage's write rules forbid it.")

    def call(self, name: str, a: dict) -> str:
        try:
            return getattr(self, "_" + name.lower())(**a)
        except ToolError:
            raise
        except TypeError as e:
            raise ToolError(f"Bad arguments for {name}: {e}") from None
        except OSError as e:
            raise ToolError(f"{name} failed: {e}") from None

    def _read(self, file_path, offset=1, limit=MAX_READ_LINES):
        p = self._path(file_path)
        if not p.is_file():
            raise ToolError(f"{file_path} is not a file")
        lines = p.read_text(errors="replace").splitlines()
        start = max(int(offset or 1), 1) - 1
        chunk = lines[start : start + min(int(limit or MAX_READ_LINES), MAX_READ_LINES)]
        out = "\n".join(f"{start + i + 1}\t{ln}" for i, ln in enumerate(chunk))
        if start + len(chunk) < len(lines):
            out += f"\n... {len(lines) - start - len(chunk)} more lines (use offset)"
        return out or "(empty file)"

    def _files(self, base: Path):
        if base.is_file():
            yield base
            return
        for p in sorted(base.rglob("*")):
            if p.is_file() and not (SKIP_DIRS & set(p.relative_to(self.root).parts)):
                yield p

    def _glob(self, pattern):
        pats = {pattern, pattern.replace("**/", "")}  # fnmatch's * already crosses "/", so "a/**/b" must also match "a/b"
        hits = [str(p.relative_to(self.root)) for p in self._files(self.root) if any(fnmatch.fnmatch(str(p.relative_to(self.root)), q) for q in pats)]
        return "\n".join(hits[:MAX_HITS]) + (f"\n... {len(hits) - MAX_HITS} more" if len(hits) > MAX_HITS else "") if hits else "no matches"

    def _grep(self, pattern, path=".", glob=None):
        try:
            rx = re.compile(pattern)
        except re.error as e:
            raise ToolError(f"bad regex: {e}") from None
        out: list[str] = []
        for p in self._files(self._path(path)):
            if glob and not fnmatch.fnmatch(p.name, glob):
                continue
            try:
                text = p.read_text()
            except (UnicodeDecodeError, OSError):
                continue
            for n, ln in enumerate(text.splitlines(), 1):
                if rx.search(ln):
                    out.append(f"{p.relative_to(self.root)}:{n}:{ln.strip()[:200]}")
                    if len(out) >= MAX_HITS:
                        return "\n".join(out) + f"\n... stopped at {MAX_HITS} matches"
        return "\n".join(out) or "no matches"

    def _write(self, file_path, content):
        p = self._path(file_path)
        self._writable(p)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return f"wrote {file_path} ({len(content.splitlines())} lines)"

    def _edit(self, file_path, old_string, new_string, replace_all=False):
        p = self._path(file_path)
        self._writable(p)
        if not p.is_file():
            raise ToolError(f"{file_path} is not a file")
        text = p.read_text()
        n = text.count(old_string)
        if n == 0:
            raise ToolError("old_string not found")
        if n > 1 and not replace_all:
            raise ToolError(f"old_string occurs {n} times; add context or set replace_all")
        p.write_text(text.replace(old_string, new_string) if replace_all else text.replace(old_string, new_string, 1))
        return f"edited {file_path} ({n if replace_all else 1} replacement)"


# --------------------------------------------------------------------------- the loop

@dataclass
class AgentResult:
    """Shaped like claude_agent_sdk.ResultMessage, so the run log code treats both the same."""
    is_error: bool
    subtype: str
    duration_ms: int
    num_turns: int
    total_cost_usd: float
    usage: dict
    permission_denials: list
    session_id: str
    structured_output: Any
    result: str


FINAL_JSON_NUDGE = "Now give your final answer as JSON matching the required schema. Do not call tools."


async def run_agent(
    *, task: str, system: str, model: str, effort: str, tools: list[str], root: Path, repo: Path,
    may_write: Callable[[str], bool], extra_tools: dict[str, ExtraTool] | None = None,
    max_turns: int = 40, max_budget_usd: float = 2.0, schema: dict | None = None,
    client: Client | None = None, on_tool: Callable[[str, dict], None] | None = None,
    on_text: Callable[[str], None] | None = None, retries: int = 3, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> AgentResult:
    model_info(model)  # refuse unpriced models before spending anything
    client = client or GenAIClient()
    level = thinking_level(effort, model)
    box = Sandbox(root, repo, may_write)
    extra = {n: t for n, t in (extra_tools or {}).items() if n in tools}
    decls = [TOOL_DECLS[t] for t in tools if t in TOOL_DECLS] + [t.decl for t in extra.values()]
    history: list[dict] = [{"role": "user", "text": task}]
    started = time.monotonic()
    prompt = cached = output = turns = 0
    cost = 0.0
    final_text = ""

    def finish(ok: bool, subtype: str, structured=None) -> AgentResult:
        return AgentResult(
            is_error=not ok, subtype=subtype, duration_ms=int((time.monotonic() - started) * 1000), num_turns=turns,
            total_cost_usd=round(cost, 6),
            usage={"input_tokens": prompt - cached, "cache_creation_input_tokens": 0, "cache_read_input_tokens": cached, "output_tokens": output},
            permission_denials=list(box.denials), session_id=uuid.uuid4().hex[:12], structured_output=structured, result=final_text)

    async def ask(use_tools: list[dict], use_schema: dict | None) -> ModelTurn | None:
        nonlocal prompt, cached, output, cost, turns, final_text
        for attempt in range(retries + 1):
            try:
                t = await asyncio.to_thread(client.generate, history, system=system, tools=use_tools, model=model, level=level, schema=use_schema)
                break
            except Exception as e:  # network, quota, 5xx: retry with backoff, then give up
                if attempt == retries:
                    final_text = f"Gemini API error: {type(e).__name__}: {e}"[:2000]
                    return None
                await sleep(2 ** attempt * 2)
        turns += 1
        prompt, cached, output = prompt + t.prompt_tokens, cached + t.cached_tokens, output + t.output_tokens
        cost += cost_usd(model, t.prompt_tokens, t.cached_tokens, t.output_tokens)
        return t

    while True:
        if turns >= max_turns:
            return finish(False, "error_max_turns")
        t = await ask(decls, None)
        if t is None:
            return finish(False, "error_api")
        history.append({"role": "model", "raw": t.raw, "text": t.text})
        if t.text.strip():
            final_text = t.text.strip()
            if on_text:
                on_text(final_text)
        if cost >= max_budget_usd:
            return finish(False, "error_max_budget_usd")
        if not t.calls:
            break
        results = []
        for c in t.calls:
            if on_tool:
                on_tool(c.name, c.args)
            try:
                if c.name in extra:
                    text, err = await extra[c.name].fn(c.args), False
                elif c.name in tools and c.name in TOOL_DECLS:
                    text, err = box.call(c.name, c.args), False
                else:
                    text, err = f"Unknown tool {c.name}", True
            except (ToolError, ValueError) as e:
                text, err = str(e), True
            results.append({"name": c.name, "id": c.id, "text": text, "is_error": err})
        history.append({"role": "tool", "results": results})

    if schema:
        history.append({"role": "user", "text": FINAL_JSON_NUDGE})
        t = await ask([], schema)
        if t is None:
            return finish(False, "error_api")
        history.append({"role": "model", "raw": t.raw, "text": t.text})
        final_text = t.text.strip()
        if cost >= max_budget_usd:
            return finish(False, "error_max_budget_usd")
        try:
            return finish(True, "success", json.loads(final_text))
        except json.JSONDecodeError:
            return finish(False, "error_bad_json")
    return finish(True, "success")
