"""Hand fix: you changed code, tests or the spec by hand after a phone check; this re-locks the tests and records why.

The paid way to change a locked test is `amend` (spec -> tests -> code again). When the cause is small and already
understood, editing by hand costs no agent money. This command keeps the lock meaningful: it shows which locked files
changed, refuses if the traceability checks fail, rewrites the lock of this spec and logs the reason.
"""
from __future__ import annotations

import json
from pathlib import Path

from .gradle import spec_num, test_dir
from .run import log_outcome
from .runner import REPO
from .testcheck import LOCKS, _sha, check, write_lock


def changed_locked(spec: Path) -> list[str]:
    """Locked files of this spec that differ from the lock (modified or deleted)."""
    lock = LOCKS / f"{spec.stem}.json"
    if not lock.exists():
        raise SystemExit(f"{spec.name} has no lock: its tests were never approved, so there is nothing to fix by hand. Run smedverk approve-tests first.")
    out: list[str] = []
    for rel, sha in json.loads(lock.read_text())["files"].items():
        f = REPO / rel
        if not f.exists():
            out.append(f"{rel} (deleted)")
        elif _sha(f) != sha:
            out.append(f"{rel} (modified)")
    return out


def hand_fix(spec: Path, reason: str) -> list[str]:
    """Re-lock the spec's tests after a hand edit. Returns the changed locked files; raises SystemExit if not allowed."""
    if not reason.strip():
        raise SystemExit('Say why: smedverk fix specs/NNN-...md "what was wrong and what you changed"')
    changed = changed_locked(spec)
    if not changed:
        raise SystemExit("No locked file of this spec changed, nothing to re-lock.")
    if errs := check(spec, REPO / test_dir(spec_num(spec))):
        raise SystemExit("Not re-lockable:\n" + "\n".join(errs))
    write_lock(spec, REPO / test_dir(spec_num(spec)))
    log_outcome(spec, "hand-fix", "hand-fix", 0.0, reason=reason.strip(), files=changed)
    return changed
