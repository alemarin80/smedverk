# Smedverk (the factory)

AI software factory: spec -> tests -> code -> review, run from a product repo. A product is any repo with a `smedverk.toml`, wherever it lives; list them with `smedverk products`. The factory stores no paths in the repo and uses the folder you run it from.

## Rules
- Quota is tight: do not start paid agent runs (`smedverk run|spec|tests|code`, `eval run`) unless the user asks. Free local work (code, tests, docs, local commits) can go ahead without asking.
- Never push; the user pushes by hand. Never write words from `~/.config/smedverk/blocklist.txt` into a repo. No secrets in the repo.
- Every efficiency change gets a row in `docs/EFFICIENCY.md` (commit, expected effect), and a measured effect once there is data.
- Factory tests: `uv run pytest` (they never touch a real product).
