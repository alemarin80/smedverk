# Smedverk

Smedverk is a Python command-line tool that builds app features with three separate AI agents. One writes a spec, which I approve. One writes tests for it. One writes the code, but it can't edit the tests, so it can't make a failing test pass by changing the test. Any repo with a `smedverk.toml` can use it; today its checks assume an Android project.

I built it to develop Sindri, my Android video file manager. The [walkthrough](docs/HOW-IT-WORKS.md#an-example-spec-039) follows one Sindri feature from request to passing test.

![You request a change and approve the spec. Inside Smedverk, three agents draft the spec, write tests, and write code. Smedverk locks the tests before coding and runs them afterward.](docs/img/flow.svg)

## Why separate tests from code?

Smedverk is a Python command-line tool that starts the agents and decides when their work can move to the next stage. Before starting the coding agent, it records SHA-256 fingerprints of the test files. The coding agent is not allowed to edit those files. Smedverk checks the fingerprints again during verification and rejects the result if any locked test was changed or removed, even if the tests pass.

A test can still be wrong. When the coding agent says a locked test is impossible to pass, Smedverk asks the test agent to fix that one test, locks it again, and lets the coding agent continue. It doesn't wait for your approval, but it prints the test change at the end of the run, so you can catch a fix that made the test easier instead of correcting it. Setting `auto_test_fix = 0` makes Smedverk stop and ask you instead. Tests from earlier features are removed only with your approval. See the [workflow and retry paths](docs/HOW-IT-WORKS.md#what-can-stop-a-run).

## How I checked a factory change

I tried giving the test-writing agent more reasoning effort to see if it would need fewer test repairs later. The medium-effort runs needed a test-fix retry on three of four specs. The earlier low-effort runs needed one on seven of ten. Each medium-effort test stage had an estimated cost of $0.49 to $1.41, compared with a median of $0.43 at low effort. I switched back to low for Sindri. These were small groups of different specs: enough to decide against paying more by default, not enough to show that low effort generally writes better tests.

The [efficiency log](docs/EFFICIENCY.md#changes) records the comparison (E35), along with changes that helped, changes that didn't, and changes without a measured result. Dollar figures for Claude login runs are API-equivalent estimates, not subscription charges.

## Inspect or run it

- [Walk through the Sindri feature](docs/HOW-IT-WORKS.md#an-example-spec-039) without setting up the app.
- Follow the [pipeline](src/smedverk/run.py), [lock checks](src/smedverk/testcheck.py), and [cost dashboard code](src/smedverk/evals.py).
- Check Smedverk itself with `git clone https://github.com/alemarin80/smedverk.git && cd smedverk && uv run pytest` (needs `uv` and Python 3.12 or newer). The tests don't call models or require the Sindri repo.
- See the [CLI setup and reference](docs/REFERENCE.md#set-up-a-product) to configure an Android project. Building features uses model quota.

Smedverk is a personal project used to build features in Sindri, not a production service. Tests on the computer don't replace checking the app on a real device. The efficiency results describe this project, not a benchmark across teams or codebases.
