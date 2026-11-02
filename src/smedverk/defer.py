"""`smedverk defer <spec> AC-N`: move a criterion out of a draft spec into the product's TODO.md.

Used when the spec stage stops with a blocker you would rather build later. The full wording is saved in TODO.md,
the spec's Out of scope gets a line, and later criteria are renumbered (so AC ids stay 1..n). Only for specs that
are not approved yet: an approved spec has locked tests that cite the numbers.
"""
from __future__ import annotations

import re
from pathlib import Path


def _split_block(text: str, ac: str) -> tuple[str, str, str]:
    """(before, block, after) where block is the criterion line and its indented sub-lines."""
    lines = text.splitlines(keepends=True)
    start = next((i for i, l in enumerate(lines) if re.match(rf"^- \*\*{re.escape(ac)}\*\* ", l)), None)
    if start is None:
        raise ValueError(f"no {ac} in the spec")
    end = start + 1
    while end < len(lines) and (lines[end].startswith((" ", "\t")) or not lines[end].strip()) and not re.match(r"^(- \*\*AC-|#)", lines[end]):
        end += 1
    while end > start + 1 and not lines[end - 1].strip():
        end -= 1
    return "".join(lines[:start]), "".join(lines[start:end]), "".join(lines[end:])


def _renumber(text: str, removed: int) -> str:
    return re.sub(r"\bAC-(\d+)", lambda m: f"AC-{int(m.group(1)) - 1}" if int(m.group(1)) > removed else m.group(0), text)


def defer(spec: Path, acs: list[str], todo: Path) -> list[str]:
    text = spec.read_text()
    if re.search(r"^Status: approved\s*$", text, re.M):
        raise ValueError("the spec is already approved (its tests cite the AC numbers); use `amend` with a new spec instead")
    num = spec.name.split("-")[0]
    moved: list[str] = []
    notes: list[str] = []
    for ac in sorted(acs, key=lambda a: -int(re.search(r"\d+", a).group())):   # highest first: renumbering stays simple
        before, block, after = _split_block(text, ac)
        n = int(re.search(r"\d+", ac).group())
        text = _renumber(before + after, n)
        moved.append(block.rstrip())
        first = re.sub(r"^- \*\*AC-\w+\*\* \[\w+\] ", "", block.splitlines()[0])
        first = re.split(r"(?<=[.!?:])\s", first, maxsplit=1)[0]
        notes.append(first.rstrip(".:"))
    text = re.sub(r"(## Out of scope\n.*?)(\n\n)", lambda m: m.group(1).rstrip() + " Deferred to a later spec: " + "; ".join(n.lower() if n[:2].islower() else n for n in notes) + "." + m.group(2), text, count=1, flags=re.S)
    spec.write_text(text)
    old = todo.read_text() if todo.exists() else "# TODO\n"
    head = f"## Deferred from spec {num}"
    entry = "\n".join(f"- [ ] (was {ac}) full wording:\n" + "\n".join("  " + l for l in blk.splitlines()) for ac, blk in zip(sorted(acs, key=lambda a: -int(re.search(r'\d+', a).group())), moved))
    todo.write_text(old.rstrip() + f"\n\n{head}\n{entry}\n" if head not in old else old.replace(head + "\n", head + "\n" + entry + "\n", 1))
    return [f"moved {a} to {todo.name}" for a in acs]
