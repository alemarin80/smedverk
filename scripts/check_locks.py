#!/usr/bin/env python3
"""CI guard: approved tests (.smedverk/locks/*.json) must be byte-identical. Stdlib only."""
import hashlib, json, sys
from pathlib import Path

repo = Path(__file__).resolve().parent.parent
bad = []
for lock in sorted((repo / ".smedverk/locks").glob("*.json")):
    for rel, sha in json.loads(lock.read_text())["files"].items():
        f = repo / rel
        if not f.exists():
            bad.append(f"{rel}: deleted (locked by {lock.name})")
        elif hashlib.sha256(f.read_bytes()).hexdigest() != sha:
            bad.append(f"{rel}: modified (locked by {lock.name})")
print("\n".join(bad) or "locks ok")
sys.exit(1 if bad else 0)
