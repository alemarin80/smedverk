import pytest

from smedverk import cli
from smedverk.pipeline import SMALL_SPEC_CRITERIA


def _help(monkeypatch, capsys, *argv):
    monkeypatch.setattr("sys.argv", ["smedverk", *argv, "--help"])
    with pytest.raises(SystemExit):
        cli.main()
    return " ".join(capsys.readouterr().out.split())


def test_code_review_help_states_the_size_rule(monkeypatch, capsys):
    out = _help(monkeypatch, capsys, "code")
    assert f"more than {SMALL_SPEC_CRITERIA} criteria" in out
    assert "default: off" not in out


def test_tests_review_help_says_off(monkeypatch, capsys):
    assert "default: off" in _help(monkeypatch, capsys, "tests")
