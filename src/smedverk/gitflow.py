"""End of a successful run: put the work on its own branch and commit it. A PR is opened only when asked for."""
from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from . import runner

def _commit_paths() -> list[str]:
    return [*runner.CFG.commit_paths, f"{runner.CFG.state}/locks", f"{runner.CFG.state}/runs", runner.CFG.docs_log]
TRAILER = "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"


def _git(*args: str, check: bool = True) -> str:
    r = subprocess.run(["git", *args], cwd=runner.REPO, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.strip()


def _paths() -> list[str]:
    """The run's folders that exist, plus the junk exclusion (git rejects a pathspec that matches nothing)."""
    return [p for p in _commit_paths() if (runner.REPO / p).exists()] + [":(exclude)*.tmpimpl", f":(exclude){runner.CFG.state}/runs/status.json"]


def spec_title(spec: Path) -> str:
    m = re.match(r"#\s*(\d+):\s*(.+)", spec.read_text().splitlines()[0])
    return f"Spec {m.group(1)}: {m.group(2)}" if m else spec.stem


def branch_name(spec: Path) -> str:
    base = f"spec-{spec.stem}"
    name, n = base, 2
    while _git("rev-parse", "--verify", "--quiet", name, check=False):
        name, n = f"{base}-{n}", n + 1
    return name


def commit_run(spec: Path, result: dict) -> str | None:
    """Creates the branch from the current HEAD and commits the run's files. Returns the branch, or None if nothing changed."""
    if not _git("status", "--porcelain", "--", *_paths()):
        return None
    branch = branch_name(spec)
    _git("checkout", "-b", branch)
    _git("add", "--", *_paths())
    msg = (f"{spec_title(spec)} (built by smedverk)\n\n"
           f"Spec, locked tests and implementation produced by the factory.\n"
           f"Cost this run: ${result['cost_usd']:.2f} (API-equivalent). Run logs: smedverk/runs/.\n\n{TRAILER}\n")
    _git("commit", "-m", msg, "--", *_paths())
    return branch


def push_branch(branch: str) -> str:
    """Only on explicit request (--push): pushes the feature branch. The pre-push hook still runs."""
    if not _git("remote", check=False):
        raise RuntimeError("this repo has no remote")
    r = subprocess.run(["git", "push", "-u", "origin", branch], cwd=runner.REPO, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip().splitlines()[-1])
    return f"pushed {branch}"


def open_pr(spec: Path, branch: str) -> str:
    """Only on explicit request: pushes the branch and opens a PR. Needs a remote and the gh CLI."""
    if not shutil.which("gh"):
        raise RuntimeError("gh is not installed")
    push_branch(branch)
    r = subprocess.run(["gh", "pr", "create", "--title", spec_title(spec), "--body",
                        "Built by smedverk.\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)"],
                       cwd=runner.REPO, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr.strip())
    return r.stdout.strip()
