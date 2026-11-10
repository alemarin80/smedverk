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


def test_earlier_decisions_must_survive_a_rewrite():
    base = GOOD.replace("- None needed.", "- A day ends at 02:00.\n  - second line of it\n- Meals are four.")
    kept = base.replace("- Meals are four.", "- Meals are four.\n- A new decision by the agent.")
    assert lint(kept, base) == []
    dropped = base.replace("- A day ends at 02:00.\n  - second line of it\n", "- A day ends at midnight.\n")
    errs = lint(dropped, base)
    assert any("decision from before" in e and "02:00" in e for e in errs)


def test_no_decision_check_without_a_baseline_or_for_the_template():
    assert lint(GOOD) == []
    assert lint(GOOD.replace("- None needed.", "- Something else."), GOOD) == []   # a "none" placeholder is not a decision


def test_size_finding_only_above_cap():
    from smedverk.lint import size_finding
    spec = "## Acceptance criteria\n" + "".join(f"- **AC-{i}** [unit] x\n" for i in range(1, 13)) + "\n## Decisions\n"
    f = size_finding(spec, 10)
    assert f and f["severity"] == "minor" and "AC-11" in f["suggestion"]
    assert size_finding(spec, 12) is None
    assert size_finding(spec, 0) is None
