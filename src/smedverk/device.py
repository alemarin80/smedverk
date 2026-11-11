"""Install the built APK on a connected phone. Never fails a run: no phone means a hint, not an error."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

from . import runner

ADB = Path(os.environ.get("ADB", Path.home() / "Android/platform-tools-win/adb.exe"))
APK = runner.CFG.apk


def _adb(*args: str, timeout: int = 120) -> subprocess.CompletedProcess:
    return subprocess.run([str(ADB), *args], capture_output=True, text=True, timeout=timeout)


def devices() -> list[str]:
    """Serials of attached, authorized devices (empty if adb is missing or sees nothing)."""
    if not ADB.exists():
        return []
    out = _adb("devices").stdout.splitlines()[1:]
    return [line.split()[0] for line in out if line.strip().endswith("device")]


def install(addr: str | None = None) -> str:
    """Returns a one-line result. `addr` (or SMEDVERK_PHONE_ADDR, e.g. 192.168.1.20:5555) connects over Wi-Fi first."""
    addr = addr or os.environ.get("SMEDVERK_PHONE_ADDR")
    try:
        if not ADB.exists():
            return f"no adb at {ADB}; set ADB to its path"
        if addr:
            _adb("connect", addr, timeout=20)
        if not devices():
            return ("no phone found. Unlock it, plug it in (USB mode: File transfer, USB debugging on, Samsung Auto Blocker off), "
                    "then run ./scripts/install.sh")
        apk = runner.REPO / APK
        if not apk.exists():
            return f"no APK at {APK}; build it first (./gradlew assembleDebug)"
        wpath = subprocess.run(["wslpath", "-w", str(apk)], capture_output=True, text=True).stdout.strip() or str(apk)
        res = _adb("install", "-r", wpath)
        if "Success" not in res.stdout:
            return "install failed: " + (res.stdout + res.stderr).strip().splitlines()[-1]
        from . import installwatch
        installwatch.record(runner.CFG.app_id, installwatch.sha_of(apk))
        _adb("shell", "am", "start", "-n", f"{runner.CFG.app_id}/{runner.CFG.activity}")
        return "installed and started on your phone"
    except (subprocess.TimeoutExpired, OSError) as e:
        return f"install skipped: {e}"
