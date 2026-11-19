# Efficiency log

What we changed in the factory to spend less quota or avoid wasted runs, and what it did. One row per change. "Measured" is only filled in when there is data; "expected" is a guess until then. Costs are API-equivalent dollars from the run logs (`smedverk cost`, `smedverk eval dashboard`).

## Baseline (kost, the second product, 2026-11-02 to 2026-11-03)
| Spec | Criteria | Total cost | Notes |
|---|---|---|---|
| 001 Log a meal | 17 | $10.75 | spec on Opus, three attempts at the spec stage |
| 002 Food search | 9 | $8.21 | code stage blocked once on missing data ($4.63 that run) |
| 003 Protein, carbs, fat | 10 | $7.02 | includes one accidental Opus rewrite ($1.29) |

Share of $25.98 over the three specs: spec and spec review 43% (inflated by the comparison runs), tests and test review 41%, code and code review 16%.

## How each change is measured
Every run log in `.smedverk/runs/` records `git_sha`, `prompt_sha`, `model`, `effort`, `retry`, `cost_usd`, `num_turns` and `usage`; spec summaries also record `reviews` and `revisions`. A change's effect is the difference between runs before and after its commit, on the same frozen ticket where possible (`smedverk eval compare`). Per-change signal:
- E07 effort: `effort` and `retry` per stage; compare output tokens and `cost_usd` of test/code stages, and how often `retry` is true.
- E08 test reviewer: no `review-tests` run in the test pipeline summary; compare tests-stage total cost.
- E09 prepare: number of code stages ending `blocked`.
- E10 spec review cap: `reviews` is at most 1 and no polish run; compare spec-pipeline `cost_usd`.
E13 test/code turns: `num_turns` and Edit/Write counts of `test` and `code` runs, split by `prompt_sha`.
E12 spec turns: `num_turns` and the Edit/Write counts in `tool_calls` of `spec` runs, split by `prompt_sha`.
E11 spec size cap: total of `criteria_by_tag` per spec summary, and total cost per spec by criteria count.
Workflow changes (E14-E16) save your time, not quota; they have no cost signal. Measure them by human stops and open questions per spec (count them in each run's output; add a field to the run summary when there are enough runs).
Rule: one change per commit, one row per change, so each row can be measured alone.

## Changes
| ID | Date | Commit | Change | Expected | Measured |
|---|---|---|---|---|---|
| E01 | 2026-11-02 | `5d969f0`, `9e383c8` | `amend`: amended criteria count as covered; empty test files are deleted | stops a blocked code stage after an amend ($1-4 per hit) | 003's amend ran clean; no blocked run since |
| E02 | 2026-11-02 | `e30fbc5` | State folders are created on the first run in a new product | avoids a crash on the first run | fixed; cost of the crash was $0 |
| E03 | 2026-11-02 | `d3a96b1` | `smedverk defer`: move a blocking criterion to the product TODO | avoids paying for extra revision rounds on one hard criterion | used once by hand on 001 (kost 16 criteria instead of 17) |
| E04 | 2026-11-02 | `6cdfc4e` | Lint: decisions made before the spec stage must survive its rewrites | avoids a rewrite round caused by a dropped decision | not yet measured |
| E05 | 2026-11-02 | `ddcea37` | `smedverk eval run` and `eval compare`: same ticket, different models | makes the next rows measurable | see the next row |
| E06 | 2026-11-03 | `620d956` | Spec stage default model: Opus to Sonnet | about half the spec-stage cost | **$1.41 to $0.69 average per spec stage**, 3 frozen tickets, all 3 passed review on both. Caveats: 3 tickets, Sonnet reviewer, quality not judged by hand |
| E07 | 2026-11-10 | `9774ac8` | Effort per stage in `[effort]` of `smedverk.toml`: `medium` for test, code and code/test reviews, `high` kept for spec stages; a retry after failed checks escalates to `high` | lower output tokens on first attempts; escalation protects pass rate | not yet measured (needs frozen-ticket runs; paid, ask first) |
| E08 | 2026-11-10 | `45beabf` | Test reviewer off by default; the free checks are the gate, `--review` turns it on | about $1 per spec | not yet measured |
| E09 | 2026-11-10 | `f339015` | `prepare` commands in `[code]` run before the code stage | avoids blocked code stages ($1.5-4.6 each; hit twice in kost) | not yet measured; kost set `prepare` in `9a74ac3` (downloads foods.json, regenerates foods.tsv), untested |
| E10 | 2026-11-10 | `9b44fdf` | Spec review capped at one round (`SPEC_REVIEW_ROUNDS = 1`), no polish pass on specs (`SPEC_POLISH = False`). After the one review, a revision is checked by the free lint only. Minor findings stay listed as open findings | $0.3-1 per spec (one fewer reviewer run, one fewer author run) | not yet measured |
| E11 | 2026-11-10 | `dee1dca` | Spec size cap of 10 criteria (`max_criteria` in `[product]`, 0 = off): the spec prompt tells the author to aim for at most 10 (and recommend deferrals as an open question), and a spec above the cap gets a non-blocking note suggesting `smedverk defer`. Not a lint error, so it never triggers a paid revision | 001-size specs (17 criteria) cost about 40% more than 9-10 criteria specs | not yet measured; check `criteria_by_tag` totals of new specs and the `prompt_sha` change. A `split` command was considered and deferred until this is measured (see TODO) |
| E12 | 2026-11-10 | `a60798f` | Spec prompt: read first, write the whole file once, at most one Edit per problem area when revising, no re-read after writing (new `## Working efficiently` section; changes `prompt_sha` of the spec stage) | fewer turns per spec-stage run (baseline: 241 turns over 18 runs, about 13 per run, 86 Edits vs 5 Writes) | not yet measured; compare `num_turns` and tool_calls (Edit vs Write counts) of spec runs with the new `prompt_sha` against the baseline. Risk: a whole-file Write could alter the human-owned Goal; lint catches that |
| E13 | 2026-11-10 | `fba10bb` | Test and code prompts: new `## Working efficiently` section (write whole files with one Write, write everything before the first `run_tests`, fix everything a failing run shows in one pass, no re-reads after writing) | fewer turns in the two most expensive stages (baseline: test 278 turns over 8 runs, about 35 per run, 89 Edits; code 224 over 8 runs, about 28 per run, 67 Edits) | not yet measured; compare `num_turns` and Edit/Write counts of `test` and `code` runs by `prompt_sha` |
| E14 | 2026-11-10 | `271f7c6` | Decision card: every human stop prints one block ("YOUR DECISION", the facts, open questions, "YOUR JOB: reply go ..."). Workflow change: saves your time, not quota | fewer unclear stops; one-word replies | not yet measured: count replies per stop that were a plain `go` versus a clarification |
| E15 | 2026-11-10 | `271f7c6` | `auto_approve_up_to` in `[product]` (default 0 = off): a spec within the cap, with no open questions and no `Amends:`, skips the approval stop. Workflow change | removes one human stop per small spec | not yet measured; off until a product sets it. Shipped in the same commit as E14 and E16, so their effects can't be separated |
| E16 | 2026-11-10 | `271f7c6` | Spec prompt: decide detail and phone-checkable questions itself (choice and reason under Decisions), raise an open question only when a wrong guess would build the wrong feature. Changes the spec stage `prompt_sha` | fewer open questions per spec (baseline: 009 had 1 about a publisher name) | not yet measured: open questions per spec summary, by `prompt_sha` |
| E17 | 2026-11-10 | `ef48d99` | Automatic test fix: when the coder is blocked by a locked test (`BLOCKED: ...`), the test agent gets one round (`auto_test_fix` in `[code]`, 0 = off) to fix only that test, the free checks must pass, the tests are locked again and the coder resumes. The diff is printed for you to look at. Workflow change, small cost | saves a human stop per bad test (found on kost 009: one wrong assertion cost a stop plus $0.9 of a blocked coder run); about $0.4 per fix | not yet measured: count `[fix]` rounds and whether the coder then passes; watch for fixes that weaken a test |
| E18 | 2026-11-10 | `a754de4` | Spec prompt: an amending spec must restate what the old criterion still says (the amend deletes all its tests) | avoids a human question and a test-coverage gap per amend (asked twice: sindri 007 and 008) | not yet measured: amends of later specs should show no lost tests |
| E19 | 2026-11-10 | `18f9576` | Narrow amends: `Amends: 001 AC-15 [topBar]` replaces only the old tests whose names contain the filter; without a filter every test of the criterion goes, as before. The spec prompt prefers the narrow form. Workflow change | no lost tests, no restating, no question per amend (E18 covered the case without a filter) | not yet measured: next amend |
| E20 | 2026-11-10 | `c175930` | `smedverk autopilot --budget N`: builds TODO items marked `[auto]` (with Goal and Out of scope lines) without asking, within a daily quota budget counted from the run logs; approves specs by itself only if they have at most `autopilot_approve_up_to` criteria (default 10), no open questions and no amends; never installs on the phone or pushes; one summary and notification at the end. Workflow change: removes the start-a-run and approve-a-spec questions | human stops per spec from about 3 to 0 for clean specs | not yet measured: stops per spec, budget respected, quality of auto-approved specs |
| E21 | 2026-11-11 | `aa12eff` | `smedverk install-watch`: polls adb and installs every product's newest APK by itself when the phone is attached and the APK differs from the last install (remembered per app id). Installs only: no launch, no build, no agent runs. Workflow change | removes the "plug in the phone and reply" round trip per build | not yet measured: installs done by the watcher versus asked for |
| E22 | 2026-11-11 | `c3560f5` | Free the build daemons after each run, each autopilot spec and each autopilot (`post_run` in `[code]`, default `./gradlew --stop`). Found when idle Gradle and Kotlin daemons held about 7 GB of the 10 GB and an agent could not start ("Control request timeout: initialize", sindri 012; earlier a memory stop killed two runs) | no more runs killed or stalled by low memory; costs a cold build start (about 30-60 s) per spec | not yet measured: count of memory stops and agent start timeouts |

## Planned (not done yet)
| Change | Expected |
|---|---|
| Narrower file reading per stage | weaker than first thought, see the analysis below; only worth it for the test stage |

## Visuals
`smedverk eval dashboard` now covers every product next to the factory and writes `~/.config/smedverk/dashboard.html` (first section "All specs": total cost per spec over time with a marker per change, a table per spec with cost by stage, turns, criteria and human stops). Human stops come from `runs/outcomes.jsonl`, which every run now appends to (logged from 2026-11-11 on; older specs show `-`). `smedverk eval dashboard` draws cost per run for the spec, tests and code stages, with a dashed marker (E-id) where each change was committed, plus a before/after average per change. It reads `docs/efficiency-changes.json`, the machine form of the table above; a test fails if the two list different IDs. To add a change: add the row here, add the same ID to the JSON (`stages` uses pipeline names `spec`, `tests`, `code`; `at` is the commit time). Before/after averages are rough: changes overlap in time and early runs include comparison runs.

## Analysis: where the turns go (kost run logs, 73 logs, 2026-11-10)
Question: would narrower file reading per stage cut cost? Method: count tool calls and cache-read tokens per stage from `.smedverk/runs/*.json` (spec-stage logs include comparison runs).

| Stage | Runs | Cost | Turns | Cache reads | Per run | Reads of all calls |
|---|---|---|---|---|---|---|
| spec | 18 | $8.01 | 241 | 2.9M | $0.45 | 80 of 223 |
| test | 8 | $6.84 | 278 | 7.2M | $0.86 | 74 of 270 |
| review-tests | 6 | $3.87 | 180 | 3.1M | $0.65 | 102 of 174 |
| code | 8 | $3.44 | 224 | 4.0M | $0.43 | 76 of 216 |
| review-spec | 14 | $3.01 | 121 | 0.7M | $0.21 | 55 of 107 |
| review-code | 3 | $0.81 | 49 | 0.4M | $0.27 | 30 of 46 |

What it shows:
- The cost driver is the number of turns, not which files are read: every turn re-reads the whole context (about 26k cached tokens per test-stage turn, 18k per code turn, 12k per spec turn). Reads are 35-60% of calls, but edits and test runs are the other half.
- The test stage is the most expensive per run ($0.86, about 35 turns each). Its context grows with the test files it writes and re-reads.
- Spec stage: 86 Edits against 5 Writes, so the author builds the spec in many small edits, one turn each.
- Each stage re-reads the same few files (spec 001 in 15 of 18 spec runs, `TEMPLATE.md` in 12): a fixed per-run cost, small next to the turn count.
- `review-tests` read production code more than anything (6 of 6 runs read `LogController.kt`); it is now off by default (E08).

Conclusion: narrower reading is a weak lever. The planned row "fewer turns per stage" replaces it as the next candidate; narrowing is only worth trying for the test stage. Caveats: one product, 73 logs, no per-turn token numbers in the logs (cache reads are summed per run).

## First measurements (kost 009 and 005, sindri 007, 008 and 009, 2026-11-10)
Five full spec runs with E07-E13 in place. Costs are API-equivalent dollars from the run logs. Baseline = kost 001-003 above (9-17 criteria, $7.02-10.75 per spec).

| Spec | Criteria | Spec stage | Tests | Code | Total | Notes |
|---|---|---|---|---|---|---|
| 009 Credits screen | 7 | $0.81 (1 revision) | $0.40 | $1.51 ($0.90 of it a blocked coder run) | $2.71 | the blocked run was a wrong assertion in a locked test; the test reviewer was off (E08) |
| 005 Weight, height, BMI | 10 | $0.70 | $0.79 | $0.89 | $2.37 | no blocked run, no human fix, minors applied once |
| 007 Play a video (sindri) | 9 | $0.66 | $0.64 | $0.86 | $2.17 | different product; amends 001 (6 locked tests removed, Back tests restored by one added sentence); minors applied once |
| 008 Location bar (sindri) | 8 | $0.64 | $0.65 | $0.58 | $1.87 | amends 3 criteria (001 AC-15, 003 AC-9, 005 AC-13); one criterion added after approval to restore 4 row-display tests the amend had deleted (E18); the logged total misses a few cents of a test run I killed by mistake |
| 009 Settings (sindri) | 10 | $1.12 | $1.70 | $0.89 | $3.72 | largest spec so far: 4 amends (8 tests removed, narrow filters), long sub-rules; autopilot wrote the draft from the TODO item; the run was stopped once by low memory and resumed at the coder |
| 015 Select files with a long press (sindri) | 10 | $1.93 | $1.76 | $3.56 | $7.25 | amends 6 criteria (26 + 2 locked tests removed by 8 amend filters, two added after the first code run); test and code stages at low effort (E23); the first code run implemented everything ($2.17) but was blocked by 10 old tests (E24 covered 9 of 19); resumed after a free fix, then gate and review ok, 3 minors applied; spec stage included multi-item paste, a bigger spec than 009-012 |
| 016 Kebab menu with Properties (sindri) | 8 | $0.91 | $0.60 | $1.25 | $2.76 | no amends (checked beforehand that the 015 tests only look at the four labelled icons); tests and code at low effort (E23); one revise round (3 minors applied, then 1 gate error fixed); 3 tests pass against the stubs; the spec stage's only blocker was a Decision sentence the agent had shortened (lint: decisions stay verbatim), fixed by hand |
| 017 Select all (sindri) | 6 | $0.69 | $0.52 | $0.48 | $1.68 | no amends (the spec stage checked the 015 and 016 tests first); tests and code at low effort (E23); no revise round at all: the gate and the code review passed first time, 0 blockers, 0 minors; the spec stage passed review with no revision, so no human stop was needed except the approval |
| 018 Tags: store and Settings screen (sindri) | 10 | $1.36 | $1.25 | $1.48 | $4.09 | amends 014 AC-1 (014 is approved but not built, so no tests removed); tests and code at low effort (E23); the coder was blocked once by a locked test of its own spec (a long-name wrap assertion that Robolectric's legacy text layout cannot satisfy) and the automatic fix round moved it to a native-graphics-mode class, same assertion; 4 minors applied; spec stage had 3 revision rounds and the usual lint blocker of a shortened Decision, restored by hand |

Per-stage signals against the baseline:
- **Spec stage on sindri 007:** 22 turns over 2 runs with 5 Edits and 1 Write, so the Edit habit did not vanish there (one revision round). E12 is not yet reliable.
- **Spec stage turns (E12):** baseline about 13 turns and 5 Edits per run. Now 14 turns, 0 Edits and 1 Write (005); 20 turns over 2 runs, 0 Edits (009). The Edit habit is gone; the turn count did not fall much, because the reading is the same.
- **Test stage turns (E13):** baseline about 35 turns per run. Now 23 (009) and 31 (005). A small drop, one run each.
- **Code stage turns (E13):** baseline about 28 turns per run. 005: 38 turns over 2 runs (19 each), 009: 62 over 4 runs (15 each, 2 of the 4 were reviews' follow-ups). A drop per run, but one spec had a blocked run.
- **Cost per spec (all changes):** $2.37 for a 10-criteria spec against $7.02-8.21 before, about 70% lower. Caveats: two specs, kost only, the baseline included comparison runs and Opus spec stages, and none of the changes can be separated yet.
- **Test reviewer off (E08):** one miss in two specs (009's wrong assertion). Cost of the miss: about $0.9 and a human stop. The reviewer costs about $1 per spec, so it roughly breaks even on this sample; keep watching.
- **Open questions (E16):** 0 in both specs (the baseline had at least one per spec).
- **Prepare (E09):** ran in both code stages without problems; no blocked code stage caused by missing data.

Five specs in two products now cost $1.87-3.72 each; the cost follows the spec's size and number of amends (009: test stage $1.70, 54 turns). Next: the dashboard's before/after table once there are more runs, and a run with the test reviewer on for a like-for-like check of E08.
