# Smedverk reference

Every command and setting. For the story of one feature, read [HOW-IT-WORKS.md](HOW-IT-WORKS.md) first.

## Set up a product
Smedverk works on a **product repo** (specs, code, tests). The product tells the factory how it is built in a `smedverk.toml` at its root (paths, test command, package, build gate; every setting has a default). The factory finds the product from the current folder, or from `$SMEDVERK_PRODUCT`.
```
cd ~/projects/smedverk && uv sync                 # once
uv tool install --editable .                      # puts `smedverk` on your PATH
cd ~/projects/sindri                              # the product
smedverk new 006 "Folder copy move delete"        # you write Goal + Out of scope
smedverk run specs/006-folder-copy-move-delete.md # the whole line (--yes approves the spec without asking, whatever its size; --push pushes the branch; --pr pushes it and opens a PR, needs a remote and `gh`)
smedverk cost                                     # what each spec has cost, by stage and model
smedverk status                                   # what a running or stopped run is doing
```

- **New product**: `smedverk init` in its repo creates `smedverk.toml`, the lock check, the pre-push hook and a CI file.

## Settings in `smedverk.toml`

- **Effort**: `[effort]` in `smedverk.toml` sets reasoning effort per stage name (`default = "medium"`, `spec = "high"`); a retry after failed checks runs at `escalate` (default `high`). Test reviewer is off unless you pass `--review` (the free checks are the gate); code review defaults to specs with more than five criteria, and `--review` or `--no-review` overrides that default. Details and measured effects: `docs/EFFICIENCY.md`.
- **Cost prompt**: when you run `smedverk tests` or `smedverk code` from a terminal, it prints the estimated cost and asks `[y/N]`. Set `SMEDVERK_YES=1` to skip the question. `eval run` asks the same.
- **Spec review**: runs once; a revision after it is checked by the free lint only, and there is no polish pass for minor findings on specs.
- **What the coder may write**: `writable` under `[code]` (default `app/src/main/*`, `app/build.gradle.kts`, `gradle/libs.versions.toml`). Test files are not in the list, and the lock covers only the tests. The build file and the version catalog are not locked.
- **Spec size**: `max_criteria` (default 10, `[product]`); a bigger spec gets a note suggesting `smedverk defer`, never an extra paid round.
- **Decisions**: a stop prints one "YOUR DECISION" card with the facts and the one reply needed. `auto_approve_up_to = 5` under `[product]` skips the spec approval for specs with at most 5 criteria, no open questions and no `Amends:` (default 0 = always ask). The spec agent decides detail questions itself and raises an open question only when a wrong guess would build the wrong feature.
- **Prepare**: `prepare = [["python3", "scripts/gen.py"]]` under `[code]` runs commands before the coder starts (data it cannot fetch); a failure stops the code stage before the coder starts. Earlier stages may already have used quota.
- **Runaway loops**: the coder may run the same test filter 4 times in one stage (`max_same_test_runs` under `[code]`, 0 = no limit). The next run of it is refused with a message to stop and end with `BLOCKED: ...`, which then takes the **Blocked by a test** route below. The same applies to the total: more than 6 test runs in one stage under any filters (`max_test_runs`, 0 = no limit; in sindri 50 of 54 code stages ran tests at most 5 times). The refused filters are listed as `refused_test_runs` in the run log.

## Side lanes

- **Amends**: `Amends: 001 AC-15` replaces every test of that criterion; `Amends: 001 AC-15 [topBar]` only the tests whose names contain `topBar`.
- **Hand fix**: when a phone check shows a small, understood mistake (for example a wrong expected text in a test), fix the code, the locked tests and the spec by hand, then `smedverk fix specs/022-...md "why"`. It checks that every criterion still has a test, re-locks the spec's tests and logs the reason in `runs/outcomes.jsonl` (cost $0). Use `amend` when the change is bigger than that.
- **Device check**: criteria marked `[manual]` are checked on the real phone. If the product has a script for the spec (`[device] check` in `smedverk.toml`), `smedverk device-check specs/006-...md` installs the newest APK, runs the script over the USB cable, saves screenshots and logs PASS or FAIL. Free. It never ticks off a `[manual]` criterion: you read the result. A spec without a script gets a hint to do its checklist by hand.
- **Preflight**: `smedverk lint` and the spec approval card list older specs that the new spec names, that have locked tests and that no `Amends:` line covers. It is a text check, so it also names specs you only build on; ignore those. It exists because a locked test of an older spec that the new behavior breaks stops the code stage, and the run is paid again after an `Amends:` line is added.
- **Blocked by a test**: if the coder reports `BLOCKED` on a locked test, the test agent gets one round to fix just that test (`auto_test_fix` under `[code]`, default 1, 0 = stop and ask); the free checks must pass, the tests lock again, the coder resumes, and the diff is printed for you.
- **If the spec stage stops on a blocker you would rather build later**: `smedverk defer <spec> AC-N` moves that criterion to the product's `TODO.md`.

## Automation

- **Autopilot** (not yet tried on a real product; start with `--dry-run`): mark a TODO item `- [ ] 010 Title [auto]` with indented `- Goal: ...` and `- Out of scope: ...` lines, then `smedverk autopilot --budget 6` (or `autopilot_budget_usd` in smedverk.toml) builds such items without questions until the day's budget is used (spend is summed over all products next to this one). Both `- [ ] 010 Title [auto]` and `- [auto] 010 Title` work; without `- Goal:`/`- Out of scope:` lines the Goal is the item text. Items with a `spec-NNN-*` branch count as built; a dirty working tree stops it (another session may be editing). It approves a spec itself only if it has at most `autopilot_approve_up_to` (default 10) criteria, no open questions and no `Amends:`; it never pushes. If a phone is connected, it installs what it built (see Phone below). `--dry-run` shows the plan. A summary and a notification come at the end.
- **Distribute** (free; uploaded one APK so far, 2026-11-22): `smedverk distribute` uploads the built APK to Firebase App Distribution, and testers get it in the Firebase App Tester app on the phone. Set `firebase_app` and `firebase_groups` under `[install]` in the product's `smedverk.toml`; it needs `npm install -g firebase-tools` and `firebase login` (or a key at `~/.config/smedverk/firebase-key.json`). The same APK content is never uploaded twice. The app's `versionCode` must rise with every build, or the phone sees no update.
- **Phone**: `smedverk install-watch` waits for the phone and installs the newest APK of every product by itself (only when it differs from the last install; installs only, no launch). `--once` checks once and exits (no need to leave it running). The autopilot calls this check itself when it has built something, so a connected phone gets the new build without asking; with no phone attached it only says so in its summary.
- **Warnings**: a run rings the terminal bell and shows a Windows notification when it asks you a question (approvals) and when it stops or finishes.

## Products, models and evals

- **Products**: the factory remembers every repo it has run in (a `smedverk.toml` there) in `~/.config/smedverk/products.json`, so products can live anywhere; `smedverk products` lists them. The cross-product commands (`eval dashboard`, the autopilot's quota count, `install-watch`) use that list, plus any folder next to the factory that has a `smedverk.toml`. Stale entries are skipped.
- **Gemini**: any model name starting with `gemini` runs on the Gemini API instead of Claude (`smedverk run SPEC --model gemini-3.8-flash --spec-model gemini-3.8-flash`; the `spec`, `tests` and `code` commands also take `--review-model`, `run` reviews on Sonnet). It reads `$GEMINI_API_KEY`, uses its own agent loop in `src/smedverk/gemini_agent.py` (same tools, same write rules, same turn and dollar limits) and logs real dollars from the price table `MODELS` there; a model missing from the table is refused. Run end to end on one spec (sindri 041, 2026-11-24): it worked, but it cost more than a Claude run, and the Google project's monthly spending cap cut four code attempts short (429 `error_api`; E39 in `docs/EFFICIENCY.md`). Check the cap in AI Studio before a big run.
- **Codex review**: Install the complete Codex CLI package and use `codex login` with ChatGPT. A custom CLI build also needs its `codex-code-mode-host` helper. Try a standalone spec review with `smedverk review SPEC --model codex`, or select `--review-model codex` on `spec`, `tests`, or `code` (`--review` enables the optional test/code review). This uses subscription quota, not an API key. The reviewer runs read-only; cost estimates exclude Codex. All three review stages ran live on one completed Sindri change. This checked the integration, not reviewer quality.
- **Evals**: `smedverk eval freeze <spec>` keeps a frozen ticket; `smedverk eval dashboard` writes a metrics page for all products (`~/.config/smedverk/dashboard.html`): cost per spec, human stops per spec, cost per run charts and a marker for each efficiency change (`docs/efficiency-changes.json`).

## All commands

- **Other commands**: `spec`, `tests`, `check-tests`, `approve-tests`, `fix`, `device-check`, `code`, `review`, `lint`, `amend`, `install`, `listen` (optional Telegram, see `docs/TELEGRAM.md`).

The product keeps its own state in `.smedverk/`: `locks/` (approved tests, frozen) and `runs/` (cost and run logs). `smedverk init` copies `scripts/pre-push.sh` and `scripts/install-hooks.sh` into the product; run `scripts/install-hooks.sh` once there to switch on the pre-push word blocker.

## Authentication
Two ways; pick one:
1. **Claude Code login (default).** Nothing to set up. Runs count against your Claude Code plan or quota; the $ figures in the logs are API-equivalent estimates.
2. **`ANTHROPIC_API_KEY`.** A secret key from the Anthropic Console that bills runs to that account, where you can set a spending cap. Give it as an environment variable, or save it in `~/.config/smedverk/anthropic_key` (one line, `chmod 600`). Smedverk refuses a key file that other users can read.

The key is a password: never put it in a repo, a spec, or a chat. Smedverk's key file lives outside every repo, and build tools never see the key. Make sure a product's `.gitignore` lists any key file.

## Develop the factory
```
uv run pytest        # factory tests; they never touch a real product
```

The pictures in `docs/img/` are exported from `docs/diagrams/*.html` (made with the diagram-design skill). To change one, edit the HTML and export again: `scripts/export_svg.py docs/diagrams/NAME.html docs/img/NAME.svg --system-fonts` from the diagram-design skill (install it with `npx skills add cathrynlavery/diagram-design@diagram-design`).
