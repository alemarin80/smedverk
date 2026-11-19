from pathlib import Path

from smedverk import amend
from smedverk.amend import Amendment, literals_of, survivor_mentions

REMOVED = '''
    @Test fun ac1_shownWhileARowIsSelected() {
        compose.tap(kebab)
        assertTrue(compose.exists(hasContentDescription("More options")))
        assertEquals("a b", name + "x$y")
    }

    @Test fun ac1_other() {
        assertTrue(true)
    }
'''

SUPPORT = '''
val kebab: SemanticsMatcher = hasContentDescription("More options")
val copy = hasText("Copy")
'''


def test_literals_keep_ui_text_and_drop_short_or_templated_strings():
    got = literals_of('x("More options") y("Copy") z("12345") w("a $b c") v("File name")')
    assert got == {"More options", "File name"}


def test_survivor_mentions_lists_rare_literals_with_file_and_line():
    lines = survivor_mentions({"More options": ["ac1_a"]}, {"s/Support.kt": 'a\nval k = x("More options")\n', "s/Other.kt": "nothing"})
    assert lines == ['  - "More options" (used by removed ac1_a) is still in s/Support.kt:2']


def test_survivor_mentions_ignores_literals_that_are_everywhere_and_absent_ones():
    files = {f"s/F{i}.kt": 'x("Properties")' for i in range(5)}
    assert survivor_mentions({"Properties": ["ac1_a"], "Gone label": ["ac1_a"]}, files) == []


def test_survivor_warnings_drop_the_removed_tests_before_looking(tmp_path, monkeypatch):
    tdir = tmp_path / "app/src/test/java/dev/sindri/spec016"
    tdir.mkdir(parents=True)
    menu = tdir / "MenuUiTest.kt"
    menu.write_text("class MenuUiTest {" + REMOVED + "}\n")
    (tdir / "Support.kt").write_text(SUPPORT)
    monkeypatch.setattr(amend, "REPO", tmp_path)
    a = Amendment(Path("016-x.md"), "AC-1", [(menu, "ac1_shownWhileARowIsSelected")], ())
    warnings = amend.survivor_warnings([a])
    # the label's only remaining use is the helper in Support.kt: the removed test itself is not reported
    assert warnings == ['  - "More options" (used by removed ac1_shownWhileARowIsSelected) is still in app/src/test/java/dev/sindri/spec016/Support.kt:2']
    assert "Check before you approve" in amend.describe_survivors([a])


def test_no_warning_when_nothing_else_uses_the_label(tmp_path, monkeypatch):
    tdir = tmp_path / "app/src/test/java/dev/sindri/spec016"
    tdir.mkdir(parents=True)
    menu = tdir / "MenuUiTest.kt"
    menu.write_text("class MenuUiTest {" + REMOVED + "}\n")
    monkeypatch.setattr(amend, "REPO", tmp_path)
    a = Amendment(Path("016-x.md"), "AC-1", [(menu, "ac1_shownWhileARowIsSelected")], ())
    assert amend.survivor_warnings([a]) == []
    assert amend.describe_survivors([a]) == ""
