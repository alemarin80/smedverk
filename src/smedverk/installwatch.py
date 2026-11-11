"""`smedverk install-watch`: waits for the phone and installs every product's newest APK by itself.

It looks at all products next to the factory (folders with a smedverk.toml). An APK is installed when its content differs
from what was last installed (remembered per app id in ~/.config/smedverk/installed.json). It installs only; it never
starts the apps, never builds, and never fails when no phone is there. Free: it polls adb, no agent runs.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import time
from pathlib import Path

from . import config

FACTORY = Path(__file__).resolve().parents[2]
STATE = Path.home() / ".config" / "smedverk" / "installed.json"
ADB = Path(os.environ.get("ADB", Path.home() / "Android/platform-tools-win/adb.exe"))


def products() -> list[Path]:
    return [p for p in sorted(FACTORY.parent.iterdir()) if p != FACTORY and (p / config.FILE).exists()]


def _state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def record(app_id: str, sha: str) -> None:
    s = _state()
    s[app_id] = sha
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(s, indent=1))


def sha_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pending(roots: list[Path] | None = None, state: dict | None = None) -> list[tuple[Path, str, Path, str]]:
    """[(product, app_id, apk, sha)] for every built APK that differs from the last installed one."""
    state = _state() if state is None else state
    out = []
    for p in roots if roots is not None else products():
        cfg = config.load(p)
        apk = p / cfg.apk
        if apk.exists():
            sha = sha_of(apk)
            if state.get(cfg.app_id) != sha:
                out.append((p, cfg.app_id, apk, sha))
    return out


def phone_attached() -> bool:
    if not ADB.exists():
        return False
    try:
        out = subprocess.run([str(ADB), "devices"], capture_output=True, text=True, timeout=20).stdout.splitlines()[1:]
    except (subprocess.TimeoutExpired, OSError):
        return False
    return any(line.strip().endswith("device") for line in out)


def install_apk(apk: Path) -> bool:
    wpath = subprocess.run(["wslpath", "-w", str(apk)], capture_output=True, text=True).stdout.strip() or str(apk)
    try:
        res = subprocess.run([str(ADB), "install", "-r", wpath], capture_output=True, text=True, timeout=180)
    except (subprocess.TimeoutExpired, OSError):
        return False
    return "Success" in res.stdout


def run_once() -> list[str]:
    """Installs what is pending if a phone is attached. Returns one line per installed app."""
    if not phone_attached():
        return []
    done = []
    for product, app_id, apk, sha in pending():
        if install_apk(apk):
            record(app_id, sha)
            done.append(f"{product.name}: installed")
        else:
            done.append(f"{product.name}: install failed (will retry)")
    return done


def watch(interval: int = 30, once: bool = False) -> None:
    from .run import notify
    while True:
        lines = run_once()
        if lines:
            msg = "phone: " + ", ".join(lines)
            print(time.strftime("%H:%M"), msg, flush=True)
            if any("installed" == l.split(": ")[1] for l in lines):
                notify(msg)
        if once:
            return
        time.sleep(interval)
