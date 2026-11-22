"""`smedverk distribute`: upload the built APK to Firebase App Distribution (free), so a phone can install and update it from the
Firebase "App Tester" app without a cable. Needs the `firebase` command (npm i -g firebase-tools) and a login (`firebase login`, or
a service-account key at ~/.config/smedverk/firebase-key.json). Never fails a run: problems come back as one line.

Set in the product's smedverk.toml under [install]: firebase_app = "1:123456789:android:abc..." (Firebase console, project settings)
and firebase_groups = "me" (tester group alias, comma separated). An APK whose content was already uploaded is not sent twice."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from . import runner
from .installwatch import sha_of

STATE = Path.home() / ".config" / "smedverk" / "distributed.json"
KEY = Path.home() / ".config" / "smedverk" / "firebase-key.json"


def _state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def command(firebase: str, app: str, groups: str, apk: Path, notes: str) -> list[str]:
    cmd = [firebase, "appdistribution:distribute", str(apk), "--app", app, "--groups", groups]
    return cmd + (["--release-notes", notes] if notes else [])


def _last_commit_subject() -> str:
    r = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=runner.REPO, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def distribute(notes: str = "", force: bool = False) -> str:
    cfg = runner.CFG
    if not cfg.firebase_app or not cfg.firebase_groups:
        return ("not set up: add firebase_app and firebase_groups under [install] in smedverk.toml "
                "(see the header of src/smedverk/distribute.py)")
    firebase = shutil.which("firebase")
    if not firebase:
        return "no `firebase` command; install it with: npm install -g firebase-tools"
    apk = runner.REPO / cfg.apk
    if not apk.exists():
        return f"no APK at {cfg.apk}; build it first"
    sha = sha_of(apk)
    if not force and _state().get(cfg.app_id) == sha:
        return "this APK was already uploaded (use --force to send it again)"
    env = dict(os.environ)
    if KEY.exists() and "GOOGLE_APPLICATION_CREDENTIALS" not in env:
        env["GOOGLE_APPLICATION_CREDENTIALS"] = str(KEY)
    try:
        r = subprocess.run(command(firebase, cfg.firebase_app, cfg.firebase_groups, apk, notes or _last_commit_subject()),
                           capture_output=True, text=True, timeout=600, env=env, cwd=runner.REPO)
    except (subprocess.TimeoutExpired, OSError) as e:
        return f"upload failed: {e}"
    if r.returncode != 0:
        return "upload failed: " + ((r.stdout + r.stderr).strip().splitlines() or ["unknown error"])[-1]
    state = _state() | {cfg.app_id: sha}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=1) + "\n")
    return "uploaded to Firebase App Distribution; testers in the group get it in the App Tester app"
