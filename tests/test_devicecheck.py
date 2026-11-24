import json
from dataclasses import replace

import pytest

from smedverk import devicecheck, run

SCRIPT_OK = "#!/usr/bin/env bash\necho 'PASS  one'\necho 'PASS  two'\n"
SCRIPT_FAIL = "#!/usr/bin/env bash\necho 'PASS  one'\necho 'FAIL  two: wrong'\nexit 1\n"
SCRIPT_SILENT = "#!/usr/bin/env bash\necho 'No phone found.' >&2\nexit 1\n"


@pytest.fixture
def product(tmp_path, monkeypatch):
    """A temporary product with a spec and a fake phone. Never touches adb or a real device."""
    spec = tmp_path / "specs" / "006-x.md"
    spec.parent.mkdir()
    spec.write_text("# 006: X\n")
    (tmp_path / "scripts").mkdir()
    monkeypatch.setattr(devicecheck, "REPO", tmp_path)
    monkeypatch.setattr(devicecheck, "CFG", replace(devicecheck.CFG, device_check="scripts/phone-check-{num}-*.sh", device_timeout=20))
    monkeypatch.setattr(run, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(devicecheck.device, "devices", lambda: ["SERIAL"])
    monkeypatch.setattr(devicecheck.device, "install", lambda addr=None: "installed and started on your phone")
    monkeypatch.setattr(devicecheck, "_screenshot", lambda path: path.write_bytes(b"png"))
    return spec, tmp_path


def script(root, text):
    (root / "scripts" / "phone-check-006-x.sh").write_text(text)


def outcomes(root):
    return [json.loads(line) for line in (root / "runs" / "outcomes.jsonl").read_text().splitlines()]


def test_parse_reads_pass_and_fail_lines():
    assert devicecheck.parse("noise\nPASS  a b\n  FAIL  c\nNOTE x\n") == (["a b"], ["c"])


def test_no_script_points_at_the_manual_checklist(product):
    spec, root = product
    r = devicecheck.device_check(spec)
    assert r["status"] == "no-script" and r["checklist"].endswith("006-x.md")
    assert not (root / "runs").exists()


def test_no_script_when_the_product_names_none(product, monkeypatch):
    spec, root = product
    script(root, SCRIPT_OK)
    monkeypatch.setattr(devicecheck, "CFG", replace(devicecheck.CFG, device_check=""))
    assert devicecheck.device_check(spec)["status"] == "no-script"


def test_no_phone_does_not_run_the_script(product, monkeypatch):
    spec, root = product
    script(root, SCRIPT_OK)
    monkeypatch.setattr(devicecheck.device, "devices", lambda: [])
    r = devicecheck.device_check(spec)
    assert r["status"] == "no-phone" and r["script"] == "scripts/phone-check-006-x.sh"
    assert not (root / "runs").exists()


def test_passing_script_is_logged_with_files(product):
    spec, root = product
    script(root, SCRIPT_OK)
    r = devicecheck.device_check(spec)
    assert r["status"] == "ran" and r["ok"] and r["passed"] == ["one", "two"] and r["failed"] == []
    out = root / r["dir"]
    assert (out / "before.png").exists() and (out / "after.png").exists() and "PASS  one" in (out / "output.log").read_text()
    line = outcomes(root)[-1]
    assert line["outcome"] == "device-check" and line["cost_usd"] == 0.0 and line["passed"] == 2 and line["failed"] == 0


def test_failing_script_is_not_ok(product):
    spec, root = product
    script(root, SCRIPT_FAIL)
    r = devicecheck.device_check(spec)
    assert not r["ok"] and r["failed"] == ["two: wrong"]
    assert outcomes(root)[-1]["failed"] == 1


def test_script_that_dies_without_a_fail_line_still_fails(product):
    spec, root = product
    script(root, SCRIPT_SILENT)
    r = devicecheck.device_check(spec)
    assert not r["ok"] and "exited with 1" in r["failed"][0]


def test_timeout_counts_as_a_failure(product, monkeypatch):
    spec, root = product
    script(root, "#!/usr/bin/env bash\nsleep 5\n")
    monkeypatch.setattr(devicecheck, "CFG", replace(devicecheck.CFG, device_timeout=1))
    r = devicecheck.device_check(spec)
    assert not r["ok"] and "timed out" in r["failed"][0]
