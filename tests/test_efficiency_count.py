import json
import re
from pathlib import Path

DOCS = Path(__file__).resolve().parents[1] / "docs"


def _is_measured(text: str) -> bool:
    t = text.strip().lower()
    return not t.startswith("not yet") and "see the next row" not in t


def test_measured_count_in_efficiency_md_matches_the_json():
    rows = json.loads((DOCS / "efficiency-changes.json").read_text())
    measured = sum(_is_measured(r["measured"]) for r in rows)
    text = (DOCS / "EFFICIENCY.md").read_text()
    m = re.search(r"Of the (\d+) changes in the table, (\d+) have a measured result of their own.*?; (\d+) have only an expected one", text)
    assert m, "the count sentence in EFFICIENCY.md changed shape"
    assert (int(m[1]), int(m[2]), int(m[3])) == (len(rows), measured, len(rows) - measured)
