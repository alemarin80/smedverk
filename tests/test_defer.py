import pytest

from smedverk.defer import defer

SPEC = """# 7: X

Status: draft

## Goal
G.

## Out of scope
Nothing much.

## Acceptance criteria
- **AC-1** [unit] First.
- **AC-2** [unit] Second thing: it does stuff.
  - example under two
- **AC-3** [ui] Third, see AC-2 and AC-1.
- **AC-4** [manual] Fourth, see AC-3.

## Decisions
"""


def test_defer_moves_block_renumbers_and_notes(tmp_path):
    spec = tmp_path / "007-x.md"
    todo = tmp_path / "TODO.md"
    spec.write_text(SPEC)
    defer(spec, ["AC-2"], todo)
    out = spec.read_text()
    assert "- **AC-1** [unit] First." in out and "- **AC-2** [ui] Third, see AC-2 and AC-1." in out
    assert "- **AC-3** [manual] Fourth, see AC-2." in out
    assert "example under two" not in out and "Deferred to a later spec: Second thing" in out
    t = todo.read_text()
    assert "## Deferred from spec 007" in t and "example under two" in t and "(was AC-2)" in t


def test_defer_refuses_approved_spec(tmp_path):
    spec = tmp_path / "007-x.md"
    spec.write_text(SPEC.replace("Status: draft", "Status: approved"))
    with pytest.raises(ValueError):
        defer(spec, ["AC-1"], tmp_path / "TODO.md")
