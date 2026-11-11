"""Run Sindri's JVM tests and read their results. Used by the pipeline and exposed to agents as one narrow tool."""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

from claude_agent_sdk import create_sdk_mcp_server, tool

from .runner import CFG, REPO

RESULTS = REPO / CFG.tests_results
PKG = CFG.package
FILTER_OK = re.compile(rf"^{re.escape(PKG)}(\.[A-Za-z0-9_]+)*(\.\*)?$")


def spec_num(spec_path: Path) -> str:
    return spec_path.name.split("-")[0]


def test_dir(num: str) -> str:
    return CFG.tests_dir.format(num=num)


def env() -> dict:
    """Environment for the product's build tools: the settings in smedverk.toml, never the API key."""
    e = dict(os.environ)
    for key, value in CFG.env:
        e[key] = str(Path(value).expanduser())
    if "JAVA_HOME" in dict(CFG.env):
        e["PATH"] = f"{e['JAVA_HOME']}/bin:{e['PATH']}"
    e.pop("ANTHROPIC_API_KEY", None)  # build tools never need it
    return e


@dataclass
class TestCase:
    cls: str
    name: str
    status: str  # passed | failed | skipped
    message: str = ""


@dataclass
class TestRun:
    exit_code: int
    compiled: bool
    cases: list[TestCase]
    compile_errors: list[str]
    tail: str


async def run_tests(filter_: str, timeout_s: int = 900) -> TestRun:
    if not FILTER_OK.match(filter_):
        raise ValueError(f"filter must look like {PKG}.spec001.* , got {filter_!r}")
    if RESULTS.exists():
        for f in RESULTS.glob("*.xml"):
            f.unlink()
    cmd = [part.replace("{filter}", filter_) for part in CFG.tests_run]
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=REPO, env=env(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout_s)
    except asyncio.TimeoutError:
        proc.kill()
        return TestRun(-1, False, [], ["timed out"], "")
    text = out.decode(errors="replace")
    errors = [l.strip() for l in text.splitlines() if l.startswith("e: ")]
    return TestRun(proc.returncode, not errors, read_results(), errors, "\n".join(text.splitlines()[-40:]))


async def run_command(cmd: list[str] | tuple[str, ...], timeout_s: int = 1800) -> tuple[int, str]:
    """Run one build command in the product (a gate step). Returns (exit code, last lines of output)."""
    proc = await asyncio.create_subprocess_exec(
        *cmd,
        cwd=REPO, env=env(), stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
    )
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), timeout_s)
    except asyncio.TimeoutError:
        proc.kill()
        return -1, "timed out"
    return proc.returncode, "\n".join(out.decode(errors="replace").splitlines()[-40:])


def read_results() -> list[TestCase]:
    cases: list[TestCase] = []
    for f in sorted(RESULTS.glob("*.xml")) if RESULTS.exists() else []:
        for tc in ET.parse(f).getroot().iter("testcase"):
            fail = tc.find("failure") if tc.find("failure") is not None else tc.find("error")
            status = "skipped" if tc.find("skipped") is not None else ("failed" if fail is not None else "passed")
            msg = (fail.get("message") or fail.text or "").strip().splitlines()[0][:200] if fail is not None else ""
            cases.append(TestCase(tc.get("classname", ""), tc.get("name", ""), status, msg))
    return cases


def summarize(run: TestRun) -> str:
    if run.compile_errors:
        return "COMPILATION FAILED\n" + "\n".join(run.compile_errors[:60])
    if not run.cases:
        return f"No test results (exit {run.exit_code}). Last output:\n{run.tail}"
    counts = {s: sum(c.status == s for c in run.cases) for s in ("passed", "failed", "skipped")}
    lines = [f"{counts['failed']} failed, {counts['passed']} passed, {counts['skipped']} skipped"]
    for c in run.cases:
        lines.append(f"{c.status.upper():7} {c.cls.removeprefix(PKG + '.')}.{c.name}" + (f"  — {c.message}" if c.message else ""))
    return "\n".join(lines)


@tool(
    "run_tests",
    "Compile Sindri and run its JVM unit + Robolectric tests matching a package filter, e.g. "
    "'<package>.spec001.*'. Returns compile errors, or each test's status with its failure message.",
    {"filter": str},
)
async def run_tests_tool(args):
    try:
        result = await run_tests(args["filter"])
    except ValueError as e:
        return {"content": [{"type": "text", "text": str(e)}], "is_error": True}
    return {"content": [{"type": "text", "text": summarize(result)}]}


def tools_server():
    return create_sdk_mcp_server("smedverk", tools=[run_tests_tool])


RUN_TESTS_TOOL = "mcp__smedverk__run_tests"


def stop_daemons() -> None:
    """Runs the product's post_run commands (default `./gradlew --stop`). Never raises."""
    for step in CFG.post_run:
        try:
            subprocess.run(list(step), cwd=REPO, env=env(), capture_output=True, timeout=90)
        except (subprocess.TimeoutExpired, OSError):
            pass
