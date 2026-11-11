import hashlib

from smedverk import installwatch as iw


def _product(tmp_path, name, apk_bytes, app_id):
    p = tmp_path / name
    (p / "build").mkdir(parents=True)
    (p / "smedverk.toml").write_text(f'[install]\napp_id = "{app_id}"\napk = "build/app.apk"\n')
    if apk_bytes is not None:
        (p / "build" / "app.apk").write_bytes(apk_bytes)
    return p


def test_pending_only_new_or_changed_apks(tmp_path):
    a = _product(tmp_path, "a", b"one", "dev.a")
    b = _product(tmp_path, "b", None, "dev.b")        # never built
    c = _product(tmp_path, "c", b"three", "dev.c")
    state = {"dev.a": hashlib.sha256(b"one").hexdigest(), "dev.c": "old"}
    got = iw.pending([a, b, c], state)
    assert [(p.name, app) for p, app, _, _ in got] == [("c", "dev.c")]
    assert iw.pending([a], {}) [0][1] == "dev.a"


def test_run_once_installs_and_remembers_only_with_a_phone(tmp_path, monkeypatch):
    a = _product(tmp_path, "a", b"one", "dev.a")
    monkeypatch.setattr(iw, "STATE", tmp_path / "state.json")
    monkeypatch.setattr(iw, "products", lambda: [a])
    monkeypatch.setattr(iw, "phone_attached", lambda: False)
    assert iw.run_once() == []
    monkeypatch.setattr(iw, "phone_attached", lambda: True)
    monkeypatch.setattr(iw, "install_apk", lambda apk: True)
    assert iw.run_once() == ["a: installed"]
    assert iw.run_once() == []                      # same APK: nothing to do
    (a / "build" / "app.apk").write_bytes(b"two")
    monkeypatch.setattr(iw, "install_apk", lambda apk: False)
    assert iw.run_once() == ["a: install failed (will retry)"]
