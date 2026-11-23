import json

import pytest

from smedverk import preflight, testcheck

NEW = """# 034: Two counts

Status: draft
Amends: 028 AC-1

## Goal
Show two counts. Builds on 028 and 027.
## Out of scope
Colors (032) and labels (033). Spec 034 itself, 2026 and 1080p are not specs.
## Acceptance criteria
- **AC-1** [ui] The row reads `Name (here · phone)`.
## Decisions
## Open questions
_(none)_
"""


@pytest.fixture
def product(tmp_path, monkeypatch):
    locks = tmp_path / "locks"
    locks.mkdir()
    for num, name in (("027", "tag-filter"), ("028", "counts"), ("032", "colors")):
        (locks / f"{num}-{name}.json").write_text(json.dumps({"spec": f"{num}-{name}.md", "files": {"t/A.kt": "x", "t/B.kt": "y"}}))
    monkeypatch.setattr(testcheck, "LOCKS", locks)
    spec = tmp_path / "034-two-counts.md"
    spec.write_text(NEW)
    return spec


def test_mentions_skips_own_number_amends_lines_and_non_spec_numbers(product):
    got = preflight.mentions(NEW, "034")
    assert set(got) == {"027", "028", "032", "033"}   # not 034 (own), 2026 or 1080p; 028 is named in the Goal too
    assert "028" not in preflight.mentions(NEW.replace("Builds on 028 and 027.", ""), "034")   # the Amends line itself is skipped


def test_flags_locked_specs_named_without_an_amends_line(product):
    lines = preflight.preflight(product)
    nums = [l.split()[0] for l in lines]
    assert nums == ["027", "032"]            # 028 is amended, 033 has no lock, 034 is the spec itself
    assert "Out of scope" in lines[1] and "2 locked file(s)" in lines[1]


def test_nothing_to_say_when_the_spec_names_no_other_spec(product):
    product.write_text(NEW.replace("Builds on 028 and 027.", "").replace("Colors (032) and labels (033).", ""))
    assert preflight.preflight(product) == []
