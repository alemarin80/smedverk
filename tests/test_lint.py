from smedverk.lint import lint, tag_counts

GOOD = """# 009: X

Status: draft

## Goal
Do the thing.

## Out of scope
Other things.

## Acceptance criteria
### Group
- **AC-1** [unit] Works.
- **AC-2** [ui] Shows "Done".
- **AC-2b** [manual] Looks right on device.

## Decisions
- None needed.

## Open questions
_(none)_
"""


def test_good_spec_passes():
    assert lint(GOOD) == []
    assert tag_counts(GOOD) == {"unit": 1, "ui": 1, "manual": 1}


def test_missing_tag_is_malformed():
    assert any("malformed" in e for e in lint(GOOD.replace("[unit] Works", "Works")))


def test_numbering_gap():
    assert any("gaps" in e for e in lint(GOOD.replace("AC-2**", "AC-3**").replace("AC-2b", "AC-3b")))


def test_duplicate_id():
    assert any("duplicate" in e for e in lint(GOOD.replace("AC-2b", "AC-2")))


def test_missing_section_and_placeholder():
    errs = lint(GOOD.replace("## Decisions", "## Notes").replace("Do the thing.", "TODO"))
    assert any("Decisions" in e for e in errs) and any("placeholder" in e for e in errs)


def test_open_question_needs_recommendation():
    bad = GOOD.replace("_(none)_", "- **Q1** Red or blue?")
    assert any("recommendation" in e for e in lint(bad))
    assert lint(bad.replace("blue?", "blue? Recommendation: red.")) == []


def test_human_owned_sections_protected():
    edited = GOOD.replace("Do the thing.", "Do a different thing.")
    assert any("Goal" in e for e in lint(edited, baseline=GOOD))
    assert lint(GOOD.replace("Do the thing.", "Do   the\nthing."), baseline=GOOD) == []  # whitespace-only is fine


def test_approved_ids_frozen():
    approved = GOOD.replace("Status: draft", "Status: approved")
    renumbered = approved.replace("AC-2b", "AC-3")
    assert any("frozen" in e for e in lint(renumbered, baseline=approved))
    added = approved.replace("- **AC-2b**", "- **AC-3** [unit] New.\n- **AC-2b**")
    assert lint(added, baseline=approved) == []  # appending new IDs is fine
    assert lint(renumbered, baseline=GOOD) == []  # drafts may renumber
