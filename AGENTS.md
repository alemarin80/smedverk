# Smedverk (the factory)

AI software factory: spec -> tests -> code -> review, run from product repo. Product = any repo with `smedverk.toml`, wherever it lives; list with `smedverk products`. Factory stores no paths in repo, uses folder you run it from.

## Rules
- Quota tight: do not start paid agent runs (`smedverk run|spec|tests|code`, `eval run`) unless user asks. Free local work (code, tests, docs, local commits) can go ahead without asking.
- Never push; user pushes by hand. Never write words from `~/.config/smedverk/blocklist.txt` into repo. No secrets in repo.
- Every efficiency change gets row in `docs/EFFICIENCY.md` (commit, expected effect), and measured effect once data exists.
- Factory tests: `uv run pytest` (never touch real product).
