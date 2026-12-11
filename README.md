# Smedverk

Smedverk is a Python command-line tool that builds app features with three separate AI agents. One writes a spec, which you approve. One writes tests for it. One writes the code, but it can't edit the tests, so it can't make a failing test pass by changing the test. Any repo with a `smedverk.toml` can use it; today its checks assume an Android project.

I built it to develop Sindri, my Android video file manager. The [walkthrough](docs/HOW-IT-WORKS.md#an-example-spec-039) follows one Sindri feature from request to passing test.

![You request a change and approve the spec. Inside Smedverk, three agents draft the spec, write tests, and write code. Smedverk locks the tests before coding and runs them afterward. Each agent revises up to twice when its checks fail, and a blocked coding agent sends one locked test back to the test agent for a fix.](docs/img/workflow.svg)

## Why separate tests from code?

Smedverk starts the agents and decides when their work can move to the next stage. Before starting the coding agent, it records SHA-256 fingerprints of the test files. The coding agent is not allowed to edit those files. Smedverk checks the fingerprints again after coding and rejects the result if any locked test was changed or removed, even if the tests pass.

A test can still be wrong. When the coding agent says a locked test is impossible to pass, Smedverk asks the test agent to fix that one test, locks it again, and starts the coding stage over. It doesn't wait for your approval, but it prints the test change at the end of the run, so you can catch a fix that made the test weaker instead of correcting it. Setting `auto_test_fix = 0` in `smedverk.toml` makes Smedverk stop and ask you instead. Tests from earlier features are removed only with your approval. See [what can stop a run](docs/HOW-IT-WORKS.md#what-can-stop-a-run).

## How I measured cost

Every agent run writes a log: its cost, turns, tokens, model, reasoning effort (how long the model may think before it answers, from low up to max), and the commit and prompt version it ran with. The cost is in API-equivalent dollars, what the tokens would cost on the paid API; the Claude runs themselves use a subscription.

Each change to Smedverk gets one row in the [efficiency log](docs/EFFICIENCY.md#changes): its expected effect when it ships, and its measured effect once runs from before and after its commit can be compared. Where I could, I reran the same frozen tickets (saved specs) with each setting; otherwise I compared the next specs, with the rule for keeping or reverting the change fixed in advance. Of 42 logged changes, 15 have a measured result, 3 of them inconclusive; the rest have only an expected one.

## What I found

![Bar chart: average cost of tests and code per Sindri spec, by group: $5.02 for specs 001-006, $2.04 for 007-013, $2.49 for 014-022, $1.30 for 023-031, $2.50 for 032-040, and $1.11 for 042-047.](docs/img/cost-per-spec.svg)

**Tests and code got cheaper per spec, from $5.02 to $1.11 on average, but not steadily.** Sindri's specs are numbered in the order they were built. The average cost of their test and code stages fell from $5.02 (specs 001-006) to $1.11 (specs 042-047), with two rises: $2.49 for specs 014-022 and $2.50 for specs 032-040, a group that includes three of the four specs whose tests were written at medium effort (next findings). Spec 041, built on Gemini, is left out. The specs differ in size and many changes landed in between, so this is a trend, not the effect of one change.

**Tests are where the money goes.** Over the 44 Sindri specs built through spec 047 ($122.25 in total), writing tests and the optional test review took 43% of the cost, code 35%, and the spec 22%. So most experiments targeted the test stage.

**A cheaper model halved the spec stage.** Switching the spec agent from Claude Opus to Claude Sonnet cut the spec stage from $1.41 to $0.69 on average, on the same 3 frozen tickets; all 3 passed the reviewer agent with both models. With 3 tickets and no grading by hand, this is a cost result, not a quality comparison.

**More reasoning effort for the test agent didn't pay off.** At low effort, 7 of 10 specs needed a test fix: the code stage found a test it couldn't satisfy and sent it back. I fixed the rule in advance: keep medium effort only if at most 1 of the next 4 specs needed a fix. At medium, 3 of 4 did, and every medium test stage cost between $0.49 and $1.41, above the $0.43 median at low effort, so I switched back. My reading of the logs: the wrong tests guessed what a screen or list would show, which the test agent can't check without running the code.

**An automatic test fix costs less than a new test stage.** The coding agent stops as blocked when a locked test is in its way. I sorted 7 blocked code runs by cause and found six causes; four already had a fix from earlier changes in the log. The other two were new tests that could never pass, which only running the code reveals, so I added the automatic fix for them. It was used in 11 Smedverk runs. Its test-agent step cost $0.25 on average, against about $0.80 for writing the tests again from scratch; the coding stage then starts over in both cases. 7 of the 11 runs then finished without me; 4 still stopped. It once made a test weaker, which is why it prints its change. Whether it costs less than stopping for a human isn't measured.

## Limits

**Small samples of different specs.** Most comparisons cover 3 to 10 specs of different sizes, so only large differences count. Several results have known confounds, which the efficiency log records next to them.

**The dollars are estimates.** Claude runs use a subscription; their dollars are API-equivalent estimates from the logs, not charges.

**Quality is checked by reviews and tests, not graded by hand.** The results count specs that passed the reviewer agent and their locked tests. Nobody graded the specs or code by hand, and tests on the computer don't replace checking the app on a real device.

**One app, one developer.** Smedverk is a personal project used to build features in Sindri, not a production service. The results describe this project, not a benchmark across teams or codebases.

## Inspect or run it

- [Walk through the Sindri feature](docs/HOW-IT-WORKS.md#an-example-spec-039) without setting up the app.
- Follow the [pipeline](src/smedverk/run.py), [lock checks](src/smedverk/testcheck.py), and [cost dashboard code](src/smedverk/evals.py).
- Check Smedverk itself with `git clone https://github.com/alemarin80/smedverk.git && cd smedverk && uv run pytest` (needs `uv` and Python 3.12 or newer). The tests don't call models or require the Sindri repo.
- See the [CLI setup and reference](docs/REFERENCE.md#set-up-a-product) to configure an Android project. Building features uses model quota.
