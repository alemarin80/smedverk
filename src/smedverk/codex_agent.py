"""Opt-in, subscription-backed Codex CLI reviews (no writing stages)."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

REVIEW_STAGES = frozenset({"review-spec", "review-tests", "review-code"})
TIMEOUT = 300


class CodexReviewError(RuntimeError):
    """A failed review execution, not a verdict on the work."""


@dataclass
class ReviewResult:
    subtype: str = "success"
    result: str = ""
    structured_output: dict | None = None
    duration_ms: int = 0
    num_turns: int = 0
    usage: dict | None = None
    session_id: str = ""
    total_cost_usd: None = None
    permission_denials: tuple = ()

    @property
    def is_error(self) -> bool:
        return self.subtype != "success"


def is_codex(model: str) -> bool:
    return model == "codex" or model.startswith("codex:")


def _valid(value, schema: dict) -> bool:
    # Review schemas use only objects, arrays, strings, and enums.
    kind = schema["type"]
    if kind == "object":
        props = schema["properties"]
        return (isinstance(value, dict) and set(schema.get("required", ())) <= value.keys()
                and (schema.get("additionalProperties") is not False or value.keys() <= props.keys())
                and all(_valid(value[key], props[key]) for key in value.keys() & props.keys()))
    if kind == "array":
        return isinstance(value, list) and all(_valid(item, schema["items"]) for item in value)
    return kind == "string" and isinstance(value, str) and ("enum" not in schema or value in schema["enum"])


def _review(prompt: str, schema: dict, cwd: Path, model: str) -> ReviewResult:
    started = time.monotonic()
    result = ReviewResult()

    def finish(subtype: str = "success", message: str = "") -> ReviewResult:
        result.subtype = subtype
        result.result = message
        result.duration_ms = int((time.monotonic() - started) * 1000)
        return result

    cli = shutil.which("codex")
    if not cli:
        return finish("codex_missing", "Install Codex CLI and sign in with `codex login`.")
    env = {k: v for k, v in os.environ.items() if k not in {"OPENAI_API_KEY", "CODEX_API_KEY", "OPENAI_BASE_URL"}}
    base = [cli, "-c", 'forced_login_method="chatgpt"']
    try:
        status = subprocess.run([*base, "login", "status"], cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                capture_output=True, text=True, timeout=10)
        if status.returncode or "logged in using chatgpt" not in (status.stdout + status.stderr).lower():
            return finish("codex_auth", "ChatGPT sign-in required; run `codex login` with your subscription account.")
        with tempfile.TemporaryDirectory(prefix="smedverk-codex-") as temp:
            schema_path, answer = Path(temp) / "schema.json", Path(temp) / "answer.json"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")
            args = [*base, "--ask-for-approval", "never", "exec", "--ignore-user-config", "--ignore-rules",
                    "--ephemeral", "-c", 'model_provider="openai"', "-c", 'web_search="disabled"',
                    "--sandbox", "read-only", "--cd", str(cwd), "--json", "--output-schema", str(schema_path),
                    "--output-last-message", str(answer)]
            if model != "codex":
                args.extend(["--model", model.removeprefix("codex:")])
            proc = subprocess.run([*args, "-"], cwd=cwd, env=env, input=prompt, capture_output=True,
                                  text=True, timeout=TIMEOUT)
            failed = False
            workspace_failed = False
            errors = [proc.stderr]
            for line in proc.stdout.splitlines():
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                kind = event.get("type")
                if kind == "thread.started":
                    result.session_id = event.get("thread_id", "")
                elif kind == "turn.completed":
                    result.num_turns += 1
                    if isinstance(event.get("usage"), dict):
                        result.usage = event["usage"]
                elif kind in {"turn.failed", "error"}:
                    failed |= kind == "turn.failed"
                    errors.append(line)
                elif kind == "item.completed":
                    item = event.get("item")
                    if isinstance(item, dict) and item.get("type") == "command_execution":
                        workspace_failed |= (item.get("exit_code") in (126, 127)
                                             or (item.get("status") == "failed" and item.get("exit_code") is None))
            diagnostic = " ".join(errors).lower()
            if proc.returncode or failed or not result.num_turns:
                if any(word in diagnostic for word in ("usage limit", "rate limit", "quota", "usage_limit", "429")):
                    return finish("codex_quota", "Subscription limit reached; retry when Codex usage resets.")
                if "sandbox" in diagnostic:
                    return finish("codex_failed", "Read-only sandbox failed; check Codex sandbox support on this host.")
                return finish("codex_failed", f"CLI did not complete the review (exit {proc.returncode}).")
            if workspace_failed:
                return finish("codex_workspace", "A workspace command could not start; check the read-only tool environment.")
            try:
                value = json.loads(answer.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return finish("codex_bad_output", "Review output was missing or not valid JSON.")
            if not _valid(value, schema):
                return finish("codex_bad_output", "Review output did not match the review schema.")
            result.structured_output = value
            return finish()
    except subprocess.TimeoutExpired:
        return finish("codex_timeout", "Timed out before completing the review.")
    except OSError:
        return finish("codex_failed", "Could not execute Codex or prepare its review files.")


async def run_review(prompt: str, schema: dict, cwd: Path, model: str) -> ReviewResult:
    return await asyncio.to_thread(_review, prompt, schema, cwd.resolve(), model)
