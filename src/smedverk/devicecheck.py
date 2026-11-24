"""Run a product's own phone-check script over the cable and log the result. Free: no agent runs.

The script is named in `[device] check` of smedverk.toml (`{num}` is the spec number). It prints `PASS ...` and `FAIL ...`
lines. Smedverk installs the newest APK, takes a screenshot before and after, runs the script and logs one `device-check`
outcome. It never edits the spec: the [manual] criteria are not ticked off, a person still reads the result.
"""
from __future__ import annotations

import datetime as dt
import os
import subprocess
from pathlib import Path

from . import device
from .gradle import spec_num
from .run import log_outcome
from .runner import CFG, REPO


def script_for(spec: Path) -> Path | None:
    """The check script of this spec, or None when the product names none or no file matches."""
    if not CFG.device_check:
        return None
    found = sorted(REPO.glob(CFG.device_check.format(num=spec_num(spec))))
    return found[0] if found else None


def parse(output: str) -> tuple[list[str], list[str]]:
    """The text after each `PASS` and each `FAIL` at the start of a line."""
    passed, failed = [], []
    for line in output.splitlines():
        word, _, rest = line.strip().partition(" ")
        if word == "PASS":
            passed.append(rest.strip())
        elif word == "FAIL":
            failed.append(rest.strip())
    return passed, failed


def _screenshot(path: Path) -> None:
    try:
        png = subprocess.run([str(device.ADB), "exec-out", "screencap", "-p"], capture_output=True, timeout=30).stdout
        if png:
            path.write_bytes(png)
    except (OSError, subprocess.TimeoutExpired):
        pass


def device_check(spec: Path, no_install: bool = False) -> dict:
    """Returns {"status": "no-phone" | "no-script" | "ran", ...}; "ran" adds ok, passed, failed, install, script, dir."""
    script = script_for(spec)
    if script is None:
        return {"status": "no-script", "checklist": f"{CFG.checklists}/{spec.name}"}
    if not device.devices():
        return {"status": "no-phone", "script": script.relative_to(REPO).as_posix()}
    install = "install skipped" if no_install else device.install()
    out_dir = REPO / CFG.state / "device" / f"{spec_num(spec)}-{dt.datetime.now():%Y%m%d-%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)
    _screenshot(out_dir / "before.png")
    note = ""
    try:
        res = subprocess.run(["bash", str(script)], cwd=REPO, capture_output=True, text=True, timeout=CFG.device_timeout,
                             env={**os.environ, "ADB": str(device.ADB)})
        text, code = res.stdout + res.stderr, res.returncode
    except subprocess.TimeoutExpired as e:
        text, code, note = (e.stdout or "") if isinstance(e.stdout, str) else "", 1, f"timed out after {CFG.device_timeout}s"
    except OSError as e:
        text, code, note = "", 1, f"could not start: {e}"
    _screenshot(out_dir / "after.png")
    (out_dir / "output.log").write_text(text)
    passed, failed = parse(text)
    if note:
        failed.append(note)
    elif code != 0 and not failed:
        failed.append(f"script exited with {code} and printed no FAIL line (see output.log)")
    rel = out_dir.relative_to(REPO).as_posix()
    log_outcome(spec, "device-check", "device", 0.0, passed=len(passed), failed=len(failed), log=rel)
    return {"status": "ran", "ok": not failed, "passed": passed, "failed": failed, "install": install,
            "script": script.relative_to(REPO).as_posix(), "dir": rel}
