"""Deterministic checks on a spec's tests: traceability to criteria, the manual checklist, and locks."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from .lint import criteria
from .runner import CFG, REPO

TEST_FN = re.compile(r"\bfun\s+`?ac(\d+[a-z]?)_\w*", re.IGNORECASE)
LOCKS = REPO / CFG.state / "locks"


def find_test_ids(test_dir: Path) -> dict[str, list[str]]:
    """{'AC-6': ['ac6_nameClash...'], ...} from test function names under test_dir."""
    found: dict[str, list[str]] = {}
    for f in sorted(test_dir.rglob(CFG.tests_glob)) if test_dir.exists() else []:
        for m in TEST_FN.finditer(f.read_text()):
            found.setdefault(f"AC-{m.group(1).lower()}", []).append(m.group(0).split()[-1].strip("`"))
    return found


def checklist_path(spec_path: Path) -> Path:
    return REPO / CFG.checklists / spec_path.name


def check(spec_path: Path, test_dir: Path) -> list[str]:
    errors: list[str] = []
    crit = criteria(spec_path.read_text())
    testable = {i for i, tag in crit if tag in ("unit", "ui")}
    manual = {i for i, tag in crit if tag == "manual"}
    found = find_test_ids(test_dir)
    # a criterion marked "_(amended by spec N)_" lost its tests on purpose; the amending spec's tests cover it now
    amended = set(re.findall(r"^- \*\*(AC-\w+)\*\* \[\w+\] .*_\(amended by spec \w+\)_$", spec_path.read_text(), re.M))
    if missing := sorted(testable - found.keys() - amended, key=_order):
        errors.append(f"criteria with no test (name tests acN_...): {missing}")
    if unknown := sorted(found.keys() - testable, key=_order):
        errors.append(f"tests cite criteria that are not [unit]/[ui] in the spec: {unknown}")
    cl = checklist_path(spec_path)
    if manual:
        if not cl.exists():
            errors.append(f"missing manual checklist {CFG.checklists}/{cl.name} for {sorted(manual, key=_order)}")
        else:
            text = cl.read_text()
            if absent := sorted([i for i in manual if not re.search(rf"\b{i}\b", text)], key=_order):
                errors.append(f"manual checklist does not cover {absent}")
    return errors


def _order(ac: str) -> tuple:
    m = re.match(r"AC-(\d+)([a-z]?)", ac)
    return (int(m.group(1)), m.group(2)) if m else (9999, ac)


# ---- locks: approved tests are frozen; CI and the coder stage both enforce this ----

def lock_files(spec_path: Path, test_dir: Path) -> list[Path]:
    files = sorted(test_dir.rglob("*")) if test_dir.exists() else []
    return [f for f in files if f.is_file()] + ([checklist_path(spec_path)] if checklist_path(spec_path).exists() else [])


def write_lock(spec_path: Path, test_dir: Path) -> Path:
    LOCKS.mkdir(parents=True, exist_ok=True)
    data = {"spec": spec_path.name, "files": {str(f.relative_to(REPO)): _sha(f) for f in lock_files(spec_path, test_dir)}}
    out = LOCKS / f"{spec_path.stem}.json"
    out.write_text(json.dumps(data, indent=2) + "\n")
    return out


def locked_patterns() -> list[str]:
    pats: list[str] = []
    for lf in sorted(LOCKS.glob("*.json")) if LOCKS.exists() else []:
        pats += list(json.loads(lf.read_text())["files"])
    return pats


def _sha(f: Path) -> str:
    return hashlib.sha256(f.read_bytes()).hexdigest()


def verify_locks() -> list[str]:
    """Locked files that were modified or deleted since approval (same rule as check_locks.py in CI)."""
    bad: list[str] = []
    for lf in sorted(LOCKS.glob("*.json")) if LOCKS.exists() else []:
        for rel, sha in json.loads(lf.read_text())["files"].items():
            f = REPO / rel
            if not f.exists():
                bad.append(f"{rel}: deleted (locked by {lf.name})")
            elif _sha(f) != sha:
                bad.append(f"{rel}: modified (locked by {lf.name})")
    return bad


STUB = re.compile(CFG.stub_marker)


def stubs_remaining(src_root: Path = REPO / CFG.src) -> list[str]:
    """`file:line` of every unimplemented stub left in production code."""
    left: list[str] = []
    for f in sorted(src_root.rglob(CFG.tests_glob)):
        for n, line in enumerate(f.read_text().splitlines(), 1):
            if STUB.search(line) and not line.lstrip().startswith("//"):
                left.append(f"{f.relative_to(REPO)}:{n}")
    return left
