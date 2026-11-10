"""Specs that amend older specs: `Amends: 002 AC-1` in a new spec replaces a locked rule in an approved one.

The human approves the change once. Then the old criterion's tests are removed, the old spec is annotated,
and the old lock is rewritten, so nothing is edited by hand and the lock stays meaningful.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .lint import criteria
from .runner import CFG, REPO

AMENDS = re.compile(r"^Amends:\s*(.+)$", re.M)
REF = re.compile(r"(\d{3})\s+AC-(\d+[a-z]?)(?:\s*\[([^\]]+)\])?")   # optional [name,name]: only tests whose name contains one of these are replaced


@dataclass
class Amendment:
    old_spec: Path
    ac: str                    # e.g. "AC-1"
    tests: list[tuple[Path, str]]  # (file, test name) that will be removed
    only: tuple[str, ...] = ()     # name filters from `AC-15 [topBar]`; empty = every test of the criterion


def parse_amends(text: str) -> list[tuple[str, str]]:
    return [(num, ac) for num, ac, _ in parse_amends_full(text)]


def parse_amends_full(text: str) -> list[tuple[str, str, tuple[str, ...]]]:
    return [(num, f"AC-{ac}", tuple(f.strip() for f in flt.split(",") if f.strip()))
            for line in AMENDS.findall(text) for num, ac, flt in REF.findall(line)]


def _wanted(name: str, only: tuple[str, ...]) -> bool:
    return not only or any(o.lower() in name.lower() for o in only)


def find_spec(num: str) -> Path | None:
    found = sorted((REPO / CFG.specs).glob(f"{num}-*.md"))
    return found[0] if found else None


def test_functions(src: str, ac: str) -> list[re.Match]:
    n = ac.removeprefix("AC-")
    return list(re.finditer(rf"(?m)^([ \t]*)(?:@Test[ \t]*\n?[ \t]*)?(?:@Test[ \t]+)?fun[ \t]+`?(ac{re.escape(n)}_\w*)`?\(", src))


def _skip_string(src: str, i: int) -> int:
    """src[i] is a quote; returns the index after the closing quote."""
    if src.startswith('"""', i):
        j = src.find('"""', i + 3)
        return len(src) if j < 0 else j + 3
    i += 1
    while i < len(src) and src[i] != '"':
        i += 2 if src[i] == "\\" else 1
    return i + 1


def _function_span(src: str, m: re.Match) -> tuple[int, int]:
    """Character span of a test function including its @Test annotation, to the end of its body."""
    start = m.start()
    indent = len(m.group(1).expandtabs(4))
    i = m.end() - 1  # at "("
    depth = 0
    while i < len(src):  # skip the parameter list
        c = src[i]
        if c == '"':
            i = _skip_string(src, i)
            continue
        depth += (c == "(") - (c == ")")
        i += 1
        if depth == 0:
            break
    while i < len(src) and src[i] in " \t\n":
        i += 1
    if src.startswith(":", i):  # return type
        while i < len(src) and src[i] not in "{=":
            i += 1
    if i < len(src) and src[i] == "{":
        depth = 0
        while i < len(src):
            c = src[i]
            if c == '"':
                i = _skip_string(src, i)
                continue
            depth += (c == "{") - (c == "}")
            i += 1
            if depth == 0:
                break
        end = src.find("\n", i)
        return start, len(src) if end < 0 else end + 1
    # expression body: runs until the next non-blank line indented no deeper than the function
    pos = src.find("\n", i)
    while pos != -1:
        nxt = src.find("\n", pos + 1)
        line = src[pos + 1: nxt if nxt != -1 else len(src)]
        if line.strip() and len(line) - len(line.lstrip()) <= indent:
            return start, pos + 1
        pos = nxt
    return start, len(src)


def remove_test_functions(src: str, ac: str, only: tuple[str, ...] = ()) -> tuple[str, list[str]]:
    removed: list[str] = []
    while matches := [m for m in test_functions(src, ac) if _wanted(m.group(2), only)]:
        m = matches[0]
        a, b = _function_span(src, m)
        removed.append(m.group(2))
        src = src[:a] + src[b:]
    return re.sub(r"\n{3,}", "\n\n", src), removed


def plan(spec: Path) -> tuple[list[Amendment], list[str]]:
    """(amendments, errors). Errors mean the Amends line cannot be applied as written."""
    from .gradle import test_dir
    out: list[Amendment] = []
    errors: list[str] = []
    for num, ac, only in parse_amends_full(spec.read_text()):
        old = find_spec(num)
        if old is None:
            errors.append(f"Amends: no spec numbered {num}")
            continue
        if old == spec:
            errors.append("Amends: a spec cannot amend itself")
            continue
        if ac not in [i for i, _ in criteria(old.read_text())]:
            errors.append(f"Amends: {old.name} has no {ac}")
            continue
        tests = []
        for f in sorted((REPO / test_dir(num)).rglob(CFG.tests_glob)):
            for m in test_functions(f.read_text(), ac):
                if _wanted(m.group(2), only):
                    tests.append((f, m.group(2)))
        out.append(Amendment(old, ac, tests, only))
    return out, errors


def describe(amendments: list[Amendment]) -> str:
    lines = []
    for a in amendments:
        names = ", ".join(sorted(t for _, t in a.tests)) or "no tests"
        keep = f" (only tests matching {', '.join(a.only)}; the others stay)" if a.only else ""
        lines.append(f"  - {a.old_spec.name} {a.ac}: removes {names}{keep}")
    return "\n".join(lines)


def apply(spec: Path) -> list[str]:
    """Removes the superseded tests, annotates the old criterion and rewrites the old lock. Idempotent."""
    from .gradle import test_dir
    from .testcheck import check, write_lock
    amendments, errors = plan(spec)
    if errors:
        raise ValueError("; ".join(errors))
    done: list[str] = []
    by_spec: dict[Path, list[Amendment]] = {}
    for a in amendments:
        by_spec.setdefault(a.old_spec, []).append(a)
    for old, items in by_spec.items():
        num = old.name.split("-")[0]
        for a in items:
            for f in sorted({f for f, _ in a.tests if f.exists()}):
                new_src, removed = remove_test_functions(f.read_text(), a.ac, a.only)
                done += [f"removed {t} from {f.name}" for t in removed]
                if f.name.endswith("Test.kt") and "@Test" not in new_src:
                    f.unlink()  # an empty test class would fail the runner (no @Test methods)
                    done.append(f"deleted {f.name} (no tests left)")
                else:
                    f.write_text(new_src)
            text = old.read_text()
            mark = f" _(amended by spec {spec.name.split('-')[0]})_"
            text = re.sub(rf"^(- \*\*{re.escape(a.ac)}\*\* \[\w+\] .*?)(?:{re.escape(mark)})?$", lambda m: m.group(1) + mark, text, count=1, flags=re.M)
            old.write_text(text)
        if errs := check(old, REPO / test_dir(num)):
            raise ValueError(f"{old.name} would be left without full coverage: " + "; ".join(errs))
        write_lock(old, REPO / test_dir(num))
        done.append(f"re-locked {old.name}")
    return done
