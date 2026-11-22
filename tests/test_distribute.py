from pathlib import Path

from smedverk import distribute, runner
from smedverk.config import Config


def test_command_has_app_groups_and_notes():
    c = distribute.command("firebase", "1:2:android:3", "me,team", Path("/x/a.apk"), "Spec 9")
    assert c[:3] == ["firebase", "appdistribution:distribute", "/x/a.apk"]
    assert c[c.index("--app") + 1] == "1:2:android:3" and c[c.index("--groups") + 1] == "me,team"
    assert c[c.index("--release-notes") + 1] == "Spec 9"
    assert "--release-notes" not in distribute.command("firebase", "a", "g", Path("a.apk"), "")


def test_not_set_up_gives_a_hint_and_does_not_call_anything(monkeypatch):
    monkeypatch.setattr(runner, "CFG", Config())
    monkeypatch.setattr(distribute.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(AssertionError("must not run")))
    assert "not set up" in distribute.distribute()


def test_uploads_once_per_apk_content(tmp_path, monkeypatch):
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"one")
    cfg = Config(apk="app.apk", firebase_app="1:2:android:3", firebase_groups="me")
    monkeypatch.setattr(runner, "CFG", cfg)
    monkeypatch.setattr(runner, "REPO", tmp_path)
    monkeypatch.setattr(distribute, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(distribute.shutil, "which", lambda n: "/bin/firebase")
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""

    monkeypatch.setattr(distribute.subprocess, "run", lambda cmd, **k: calls.append(cmd) or R())
    assert distribute.distribute("n").startswith("uploaded")
    assert "already uploaded" in distribute.distribute("n")
    assert len([c for c in calls if "appdistribution:distribute" in c]) == 1
    apk.write_bytes(b"two")
    assert distribute.distribute("n").startswith("uploaded")
