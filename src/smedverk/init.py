"""`smedverk init`: set up a product repo for the factory. Never overwrites an existing file."""
from __future__ import annotations

import shutil
import stat
from pathlib import Path

from .config import FILE, Config

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
COPIED = ("check_locks.py", "pre-push.sh", "install-hooks.sh")

TOML = '''# Tells the Smedverk factory how this product is built and tested.
# Every setting has a default (the Sindri/Android layout); list only what differs.
# Settings: see the Config class in smedverk/config.py. Sections: [product] [tests] [code] [install].
[product]
description = "{description}"
'''

# Android products: without it Robolectric opens a 320 x 470 dp window, and a UI test that lists more rows than fit there can never pass
# (sindri spec 015 AC-3 cost a 112-turn code stage). A test class that sets its own @Config(qualifiers = ...) keeps it.
ROBOLECTRIC = """# Default Robolectric window for every test class without its own @Config(qualifiers = ...): a tall phone (411 x 900 dp).
qualifiers=w411dp-h900dp
"""

CI = """name: CI
on:
  push: {{ branches: [main] }}
  pull_request:
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      # TODO: set up your toolchain here (Java, Node, Python, ...)
      - name: Approved tests are unchanged (locks)
        run: python3 scripts/check_locks.py
      - name: Tests and gate
        run: |
{commands}
"""


def _put(path: Path, content: str | bytes, done: list[str], skipped: list[str], root: Path, mode: int | None = None) -> None:
    rel = str(path.relative_to(root))
    if path.exists():
        skipped.append(rel)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    if mode:
        path.chmod(mode)
    done.append(rel)


def init(root: Path, description: str = "") -> tuple[list[str], list[str]]:
    root = root.resolve()
    cfg = Config()
    done: list[str] = []
    skipped: list[str] = []
    _put(root / FILE, TOML.format(description=description or root.name), done, skipped, root)
    for name in COPIED:
        _put(root / "scripts" / name, (SCRIPTS / name).read_bytes(), done, skipped, root, 0o755)
    cmds = [" ".join(cfg.tests_run).replace("{filter}", "*"), *(" ".join(g) for g in cfg.gate)]
    _put(root / ".github/workflows/ci.yml", CI.format(commands="\n".join(f"          {c}" for c in cmds)), done, skipped, root)
    if cfg.tests_run and cfg.tests_run[0] == "./gradlew":
        _put(root / cfg.tests_root / "resources" / "robolectric.properties", ROBOLECTRIC, done, skipped, root)
    for d in (cfg.specs, cfg.checklists):
        (root / d).mkdir(exist_ok=True)
        keep = root / d / ".gitkeep"
        if not any((root / d).iterdir()):
            keep.touch()
            done.append(str(keep.relative_to(root)))
    return done, skipped
