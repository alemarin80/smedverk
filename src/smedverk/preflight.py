"""Free check before the paid stages: does the new spec touch older specs whose tests are locked?

A locked test of an older spec that the new behavior breaks stops the code stage (sindri 034: the 032 dialog tests matched
the old row text) and the whole run is paid again after an `Amends:` line is added. The check is a text heuristic: an older
spec's number written in the new spec, with locked tests and no `Amends:` line for it, is worth a look before approving.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .amend import parse_amends
from .lint import sections
from .runner import REPO
from . import testcheck

NUM = re.compile(r"(?<![\w.-])(\d{3})(?![\w-])(?!\.\d)")


def mentions(text: str, own: str) -> dict[str, list[str]]:
    """{older spec number: sections that name it} for numbers other than the spec's own and not in an `Amends:` line."""
    body = "\n".join(l for l in text.splitlines() if not l.startswith("Amends:"))
    found: dict[str, list[str]] = {}
    for name, part in sections(body).items():
        for num in set(NUM.findall(part)):
            if num != own:
                found.setdefault(num, []).append(name)
    return found


def locked_files(num: str) -> list[str]:
    for lf in sorted(testcheck.LOCKS.glob(f"{num}-*.json")) if testcheck.LOCKS.exists() else []:
        return list(json.loads(lf.read_text())["files"])
    return []


def preflight(spec: Path) -> list[str]:
    """One line per older spec that the new spec names, that has locked tests, and that no `Amends:` line covers."""
    text = spec.read_text()
    own = spec.name.split("-")[0]
    amended = {n for n, _ in parse_amends(text)}
    named = mentions(text, own)
    out: list[str] = []
    for num in sorted(named):
        if num in amended:
            continue
        files = locked_files(num)
        if files:
            where = ", ".join(sorted(set(named[num])))
            out.append(f"{num} (named under: {where}) has {len(files)} locked file(s) and no `Amends:` line. If your criteria change what its tests check "
                       f"(a label, a row text, an order), add `Amends: {num} AC-n` before approving; otherwise ignore this.")
    return out
