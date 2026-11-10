"""One automatic fix round when the coder is blocked by a locked test (`BLOCKED: <test>: <why>`).

The lock stays honest: the lock file is removed only for the duration of the fix, the test agent changes only what the
blocker names, the free checks must pass, and the tests are locked again. If anything fails, the old files and the old
lock are restored. The caller shows the diff to the human afterwards.
"""
from __future__ import annotations

import difflib
from pathlib import Path

from .runner import REPO, RUNS, run_stage

NO_FIX = "NO FIX"


def snapshot(folder: Path) -> dict[str, str]:
    return {str(p.relative_to(REPO)): p.read_text() for p in sorted(folder.rglob("*")) if p.is_file()} if folder.exists() else {}


def diff_of(before: dict[str, str], after: dict[str, str]) -> str:
    out: list[str] = []
    for name in sorted(set(before) | set(after)):
        a, b = before.get(name, ""), after.get(name, "")
        if a != b:
            out += difflib.unified_diff(a.splitlines(), b.splitlines(), f"a/{name}", f"b/{name}", lineterm="", n=1)
    return "\n".join(out)


def fix_task(spec: Path, blocked: str) -> str:
    return (f"The coder for {spec.name} is blocked by a locked test of this spec:\n\n{blocked}\n\n"
            "Decide whether the test is wrong (it contradicts the spec, another locked test, or Android). If it is, fix ONLY that test "
            "or the helper it uses so it matches the spec and the other locked tests; change nothing else. If the test is correct and "
            f"the problem is elsewhere, change nothing and reply with the single line {NO_FIX}. End with one line saying what you changed.")


async def fix_blocked_test(spec: Path, blocked: str, model: str) -> tuple[bool, str]:
    """Returns (fixed, diff or reason). On False nothing has changed."""
    from .gradle import spec_num, test_dir
    from .pipeline import check_tests, test_stage
    from .run import lock_tests
    from .testcheck import LOCKS

    folder = REPO / test_dir(spec_num(spec))
    before = snapshot(folder)
    lock = LOCKS / f"{spec.stem}.json"
    old_lock = lock.read_text() if lock.exists() else None

    def restore(reason: str) -> tuple[bool, str]:
        for name in set(snapshot(folder)) - set(before):
            (REPO / name).unlink()
        for name, text in before.items():
            (REPO / name).write_text(text)
        if old_lock is not None:
            lock.write_text(old_lock)
        return False, reason

    if lock.exists():
        lock.unlink()
    rec = await run_stage(test_stage(spec), fix_task(spec, blocked), model=model, log_name=f"{spec.stem}-testfix", quiet=True, retry=True)
    if NO_FIX in (rec.get("result_text") or "").strip().splitlines()[-1:] or snapshot(folder) == before:
        return restore("the test agent found nothing wrong with the test")
    errors, _, _ = await check_tests(spec)
    if errors:
        return restore("the fix failed the free checks: " + "; ".join(errors)[:300])
    if err := lock_tests(spec):
        return restore(err)
    return True, diff_of(before, snapshot(folder))
