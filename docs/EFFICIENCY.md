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
E11 spec size cap: total of `criteria_by_tag` per spec summary, and total cost per spec by criteria count.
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

## Planned (not done yet)
| Change | Expected |
|---|---|
| Narrower file reading per stage | fewer cached tokens per stage |

## Later: visuals
`smedverk eval dashboard` will get a chart of cost per spec over time with a marker for each change in the table above, and a before/after average per change. Until then the numbers come from the dashboard tables and `smedverk eval compare`.
