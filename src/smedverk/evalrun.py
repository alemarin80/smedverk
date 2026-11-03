"""Runs the spec stage once, for `smedverk eval run`. Meant to be started with SMEDVERK_PRODUCT pointing at a throwaway copy.

Usage: python -m smedverk.evalrun <spec-file> <author-model> <review-model>; prints one line `EVALRESULT {json}`.
"""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path


def main() -> None:
    from .cli import _load_key
    from .pipeline import spec_pipeline
    _load_key()
    spec, model, review = sys.argv[1:4]
    s = asyncio.run(spec_pipeline(Path(spec), model, review))
    keep = ("cost_usd", "revisions", "final_verdict", "criteria_by_tag", "spec_lines")
    out = {k: s.get(k) for k in keep}
    out["open_blockers"] = sum(1 for f in s.get("open_findings", []) if f.get("severity") == "blocker")
    print("EVALRESULT " + json.dumps(out))


if __name__ == "__main__":
    main()
