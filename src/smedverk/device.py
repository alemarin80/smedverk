"""Install the built APK on a connected phone. Never fails a run: no phone means a hint, not an error."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from . import runner

def find_adb() -> Path:
    """$ADB, else adb on PATH, else the Android SDK's, else the old Windows adb.exe (WSL). The last is also what the 'no adb' hint names."""
    if os.environ.get("ADB"):
        return Path(os.environ["ADB"])
    windows = Path.home() / "Android/platform-tools-win/adb.exe"
    for found in (shutil.which("adb"), Path.home() / "Android/Sdk/platform-tools/adb", windows):
        if found and Path(found).exists():
            return Path(found)
    return windows


ADB = find_adb()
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
        # adb.exe (WSL) needs a Windows path; a Linux adb takes the path as it is
        wpath = str(apk)
        if ADB.suffix == ".exe" and shutil.which("wslpath"):
            wpath = subprocess.run(["wslpath", "-w", str(apk)], capture_output=True, text=True).stdout.strip() or wpath
        res = _adb("install", "-r", wpath)
        if "Success" not in res.stdout:
            return "install failed: " + (res.stdout + res.stderr).strip().splitlines()[-1]
        from . import installwatch
        installwatch.record(runner.CFG.app_id, installwatch.sha_of(apk))
        _adb("shell", "am", "start", "-n", f"{runner.CFG.app_id}/{runner.CFG.activity}")
        return "installed and started on your phone"
    except (subprocess.TimeoutExpired, OSError) as e:
        return f"install skipped: {e}"
