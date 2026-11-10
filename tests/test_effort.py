from smedverk.config import Config, load


def test_defaults_medium_and_escalate_on_retry():
    c = Config()
    assert c.effort_for("code") == "medium"
    assert c.effort_for("code", retry=True) == "high"
    assert c.effort_for("spec") == "high"


def test_escalate_never_lowers():
    c = Config(effort=(("default", "medium"), ("code", "max"), ("escalate", "high")))
    assert c.effort_for("code", retry=True) == "max"


def test_toml_overrides(tmp_path):
    (tmp_path / "smedverk.toml").write_text('[effort]\ncode = "low"\nescalate = "medium"\n')
    c = load(tmp_path)
    assert c.effort_for("code") == "low"
    assert c.effort_for("code", retry=True) == "medium"
    assert c.effort_for("test") == "medium"


def test_prepare_from_toml(tmp_path):
    (tmp_path / "smedverk.toml").write_text('[code]\nprepare = [["python3", "scripts/gen.py"]]\n')
    assert load(tmp_path).prepare == (("python3", "scripts/gen.py"),)
    assert Config().prepare == ()
