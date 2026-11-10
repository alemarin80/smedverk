"""Deterministic spec checks. Free and instant, so they run before any model reviews the spec."""
from __future__ import annotations

import re
from collections import Counter

REQUIRED = ["Goal", "Out of scope", "Acceptance criteria", "Decisions", "Open questions"]
HUMAN_OWNED = ["Goal", "Out of scope"]
AC_LINE = re.compile(r"^- \*\*AC-(\d+)([a-z]?)\*\* \[(unit|ui|manual)\] \S")
PLACEHOLDER = re.compile(r"\bTODO\b|\bTBD\b|<what the user|<explicit non-goals")


def sections(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"^## (.+?)\s*$", line)
        if m:
            current = m.group(1)
            out[current] = ""
        elif current:
            out[current] += line + "\n"
    return out


def criteria(text: str) -> list[tuple[str, str]]:
    """[(id, tag)] for every well-formed criterion."""
    ac = sections(text).get("Acceptance criteria", "")
    return [(f"AC-{m.group(1)}{m.group(2)}", m.group(3)) for line in ac.splitlines() if (m := AC_LINE.match(line))]


def tag_counts(text: str) -> dict[str, int]:
    return dict(Counter(tag for _, tag in criteria(text)))


def lint(text: str, baseline: str | None = None) -> list[str]:
    errors: list[str] = []
    secs = sections(text)
    if not re.search(r"^Status: \S", text, re.M):
        errors.append("missing 'Status:' line")
    errors += [f"missing section '## {s}'" for s in REQUIRED if s not in secs]
    if m := PLACEHOLDER.search(text):
        errors.append(f"placeholder left in spec: {m.group(0)!r}")

    ac_text = secs.get("Acceptance criteria", "")
    for line in ac_text.splitlines():
        if line.startswith("- ") and not AC_LINE.match(line):
            errors.append(f"malformed criterion (want '- **AC-n** [unit|ui|manual] ...'): {line[:70]}")
    ids = [i for i, _ in criteria(text)]
    if not ids:
        errors.append("no acceptance criteria")
    for i, n in Counter(ids).items():
        if n > 1:
            errors.append(f"duplicate id {i}")
    nums = sorted({int(re.match(r"AC-(\d+)", i).group(1)) for i in ids})
    if nums and nums != list(range(1, nums[-1] + 1)):
        errors.append(f"AC numbering has gaps: {nums}")

    oq = secs.get("Open questions", "").strip()
    if oq and oq not in ("_(none)_", "none", "(none)"):
        for q in re.split(r"(?m)^- ", oq)[1:]:
            if "ecommend" not in q:
                errors.append(f"open question without a recommendation: {q.splitlines()[0][:70]}")

    if baseline is not None and re.search(r"^Status: approved", baseline, re.M):
        old_ids, new_ids = [i for i, _ in criteria(baseline)], ids
        if missing := [i for i in old_ids if i not in new_ids]:
            errors.append(f"approved spec lost or renumbered criteria {missing}; IDs are frozen once approved (tests reference them)")

    if baseline is not None:
        before = sections(baseline)
        for s in HUMAN_OWNED:
            if " ".join(before.get(s, "").split()) != " ".join(secs.get(s, "").split()):
                errors.append(f"'## {s}' was changed; it is human-owned")
        # Decisions already in the spec when the stage started must survive every rewrite word for word. The agent may add
        # decisions; if it disagrees with one it must raise an open question with a recommendation instead of dropping it.
        now = " ".join(secs.get("Decisions", "").split())
        for d in re.split(r"(?m)^- ", before.get("Decisions", ""))[1:]:
            d = " ".join(d.split())
            if d and not re.match(r"(?i)none\b", d) and d not in now:
                errors.append(f"a decision from before was changed or dropped (keep it verbatim, or raise an open question): {d[:80]}")
    return errors


def size_finding(text: str, cap: int) -> dict | None:
    """A non-blocking note when a spec has more criteria than the cap. Never triggers a paid revision; the human decides."""
    n = len(criteria(text))
    if cap <= 0 or n <= cap:
        return None
    return {"criterion": "general", "category": "scope", "severity": "minor",
            "problem": f"spec has {n} criteria (cap {cap}); big specs cost more in every later stage",
            "suggestion": f"build the first {cap} now and either park the rest with `smedverk defer <spec> AC-{cap + 1} ...` or start a new spec for them"}
