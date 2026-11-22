"""`smedverk listen`: take requests from a chat, run the factory, answer in the chat. One request at a time."""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

from .cost import report
from .run import read_status, run_all
from .runner import CFG, REPO

HELP = ("Commands:\n"
        "  build <title> | <goal> | <out of scope>   start a new feature\n"
        "  status    what the factory is doing\n"
        "  cost      what each spec has cost\n"
        "Example: build Sort order | The user can sort the list by name or date. | Search, filters.")
SKELETON = "# {num}: {title}\n\nStatus: draft\n\n## Goal\n{goal}\n\n## Out of scope\n{oos}\n\n## Acceptance criteria\n\n## Decisions\n\n## Open questions\n"


def parse_build(text: str) -> tuple[str, str, str] | None:
    m = re.match(r"(?is)^build\s+(.+)$", text.strip())
    parts = [p.strip() for p in m.group(1).split("|")] if m else []
    return (parts[0], parts[1], parts[2]) if len(parts) == 3 and all(parts) else None


def next_number(specs_dir: Path) -> str:
    nums = [int(p.name[:3]) for p in specs_dir.glob("[0-9][0-9][0-9]-*.md")]
    return f"{max(nums, default=0) + 1:03d}"


def create_spec(title: str, goal: str, oos: str, specs_dir: Path | None = None) -> Path:
    specs_dir = specs_dir or REPO / CFG.specs
    num = next_number(specs_dir)
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]
    path = specs_dir / f"{num}-{slug}.md"
    path.write_text(SKELETON.format(num=num, title=title, goal=goal, oos=oos))
    return path


def handle(channel, text: str) -> None:
    word = text.strip().lower()
    if word == "status":
        channel.send(read_status())
    elif word == "cost":
        channel.send(report())
    elif (req := parse_build(text)) is not None:
        path = create_spec(*req)
        channel.send(f"Starting {path.name}. I'll ask before building anything.")
        result = asyncio.run(run_all(path, ask=channel.ask))
        mark = "Done" if result["outcome"] == "done" else f"Stopped at {result['stage']}"
        channel.send(f"{mark} (${result['cost_usd']:.2f} API-equivalent). {result['reason']}".strip())
    else:
        channel.send(HELP)


def listen(channel, pause_s: float = 5, rounds: int | None = None) -> None:
    """Runs until stopped. A network error (timeout, no connection) is waited out and retried, never fatal."""
    import sys
    import time
    try:
        channel.send("Smedverk is listening. Send 'help' for commands.")
    except OSError as e:
        print(f"could not send the greeting yet ({e}); will keep trying to read", file=sys.stderr)
    n = 0
    while rounds is None or n < rounds:
        n += 1
        try:
            for text in channel.poll(30):
                handle(channel, text)
        except OSError as e:
            print(f"chat connection problem ({e}); retrying in {pause_s:g}s", file=sys.stderr)
            time.sleep(pause_s)
