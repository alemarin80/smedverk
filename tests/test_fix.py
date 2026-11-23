import json
from pathlib import Path

import pytest

from smedverk import fix, run, testcheck

SPEC = """# 009: X

Status: approved

## Goal
g
## Out of scope
o
## Acceptance criteria
- **AC-1** [unit] One.
## Decisions
## Open questions
_(none)_
"""


@pytest.fixture
def product(tmp_path, monkeypatch):
    """A tiny product: one approved spec with one locked test file, in a temporary folder."""
    spec = tmp_path / "specs" / "009-x.md"
    spec.parent.mkdir()
    spec.write_text(SPEC)
    t = tmp_path / "tests009" / "T.kt"
    t.parent.mkdir()
    t.write_text("@Test fun ac1_one() { assertEquals(\"a\", f()) }\n")
    locks = tmp_path / "locks"
    for mod in (fix, testcheck):
        monkeypatch.setattr(mod, "REPO", tmp_path)
        monkeypatch.setattr(mod, "LOCKS", locks)
    monkeypatch.setattr(run, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(fix, "test_dir", lambda num: "tests009")
    testcheck.write_lock(spec, tmp_path / "tests009")
    return spec, t, tmp_path


def test_refuses_when_no_lock_exists(product, tmp_path):
    spec, _, root = product
    (root / "locks" / "009-x.json").unlink()
    with pytest.raises(SystemExit, match="no lock"):
        fix.hand_fix(spec, "why")


def test_refuses_without_a_reason_and_when_nothing_changed(product):
    spec, _, _ = product
    with pytest.raises(SystemExit, match="Say why"):
        fix.hand_fix(spec, "  ")
    with pytest.raises(SystemExit, match="nothing to re-lock"):
        fix.hand_fix(spec, "why")


def test_relocks_after_a_hand_edit_and_logs_the_reason(product):
    spec, t, root = product
    t.write_text("@Test fun ac1_one() { assertEquals(\"b\", f()) }\n")
    assert testcheck.verify_locks()
    changed = fix.hand_fix(spec, "expected text was wrong")
    assert changed == ["tests009/T.kt (modified)"]
    assert testcheck.verify_locks() == []
    line = json.loads((root / "runs" / "outcomes.jsonl").read_text().splitlines()[-1])
    assert line["outcome"] == "hand-fix" and line["cost_usd"] == 0.0
    assert line["reason"] == "expected text was wrong" and line["files"] == changed


def test_refuses_to_relock_when_a_criterion_lost_its_test(product):
    spec, t, _ = product
    t.write_text("// no tests left\n")
    with pytest.raises(SystemExit, match="Not re-lockable"):
        fix.hand_fix(spec, "oops")
    assert testcheck.verify_locks()   # the lock was not rewritten
