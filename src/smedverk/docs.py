"""Keeps docs/FACTORY.md current: after a successful run, adds (or updates) the spec's timeline and numbers rows."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

from . import runner
from .cost import load_runs, per_spec

TIMELINE_HEADER = "| Step | What happened |"
NUMBERS_HEADER = "| Spec | Total cost | Notes |"


def _title(spec: Path) -> str:
    m = re.match(r"#\s*\d+:\s*(.+)", spec.read_text().splitlines()[0])
    return m.group(1).strip() if m else spec.stem


def count_tests(test_root: Path) -> int:
    return sum(len(re.findall(r"@Test\b", f.read_text())) for f in test_root.rglob(runner.CFG.tests_glob)) if test_root.exists() else 0


def _upsert_row(text: str, header: str, key: str, row: str) -> str:
    """Adds `row` at the end of the table that starts with `header`; replaces an existing row starting with `key`."""
    lines = text.split("\n")
    try:
        start = lines.index(header)
    except ValueError:
        return text
    end = start + 2
    while end < len(lines) and lines[end].startswith("|"):
        if lines[end].startswith(key):
            lines[end] = row
            return "\n".join(lines)
        end += 1
    lines.insert(end, row)
    return "\n".join(lines)


def update(spec: Path, result: dict, doc: Path | None = None) -> bool:
    doc = doc or runner.REPO / runner.CFG.docs_log
    if not doc.exists():
        return False
    num = spec.name.split("-")[0]
    stages = per_spec(load_runs()).get(spec.name, {})
    total = sum(stages.values())
    by_stage = ", ".join(f"{k.split(' ')[0]} ${v:.2f}" for k, v in sorted(stages.items()))
    text = doc.read_text()
    text = _upsert_row(text, TIMELINE_HEADER, f"| Spec {num} ",
                       f"| Spec {num} | {_title(spec)}. Built by the factory on {dt.date.today():%d %B %Y}: ${total:.2f} in total ({by_stage}) |")
    text = _upsert_row(text, NUMBERS_HEADER, f"| {num} ", f"| {num} {_title(spec).lower()} | ${total:.2f} | built by the factory |")
    specs = len(list((runner.REPO / runner.CFG.specs).glob("[0-9][0-9][0-9]-*.md")))
    tests = count_tests(runner.REPO / runner.CFG.tests_root)
    text = re.sub(r"^Sindri today:.*$", f"Sindri today: {specs} specs, {tests} automated tests, installed and used on a real phone.", text, flags=re.M)
    doc.write_text(text)
    return True
