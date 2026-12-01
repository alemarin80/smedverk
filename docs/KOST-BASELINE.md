# Kost: baseline and first measurements

Kost was an earlier practice product of the factory (a meal logger). It was stopped at an early stage. Its first specs, built before most efficiency changes, are the baseline that the [efficiency log](EFFICIENCY.md) compares against. The table of changes is in that file; this file holds the numbers from before and just after the first changes.

---

## Baseline (kost, the second product, 2026-11-02 to 2026-11-03)
| Spec | Criteria | Total cost | Notes |
|---|---|---|---|
| 001 Log a meal | 17 | $10.75 | spec on Opus, three attempts at the spec stage |
| 002 Food search | 9 | $8.21 | code stage blocked once on missing data ($4.63 that run) |
| 003 Protein, carbs, fat | 10 | $7.02 | includes one accidental Opus rewrite ($1.29) |

Share of $25.98 over the three specs: spec and spec review 43% (inflated by the comparison runs), tests and test review 41%, code and code review 16%.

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

Conclusion: telling the agent to read fewer files would save little, because cost follows the number of turns. The planned row "fewer turns per stage" replaces it as the next candidate; narrowing is only worth trying for the test stage. Caveats: one product, 73 logs, no per-turn token numbers in the logs (cache reads are summed per run).

## First measurements (kost 009 and 005, sindri 007, 008 and 009, 2026-11-10)
The first five rows record full spec runs with E07-E13 in place. The later Sindri specs (015–018) are follow-up cases, not part of that five-run comparison. Costs are API-equivalent dollars from the run logs. Baseline = kost 001-003 above (9-17 criteria, $7.02-10.75 per spec).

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

The original five runs across both products cost $1.87-3.72 each; the cost follows the spec's size and number of amends (009: test stage $1.70, 54 turns). Next: the dashboard's before/after table once there are more runs, and a run with the test reviewer on for a like-for-like check of E08.
