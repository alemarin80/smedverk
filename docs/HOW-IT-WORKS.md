# How Smedverk works

Smedverk is a Python command-line tool. You can run it yourself or ask an AI assistant to run it and bring you the decisions. See the [workflow diagram](../README.md) and [setup reference](REFERENCE.md#set-up-a-product).

This example comes from **Sindri**, an Android video file manager. The spec and run logs are in the private Sindri repository; the walkthrough summarizes the run so you don't need access to follow it.

## An example: spec 039

1. You say what you want and the assistant writes it as the **Goal**: "In the app, tags should be colored boxes in the filter menu".
2. Smedverk creates the spec file `specs/039-tags-filter-as-colored-boxes.md`.
3. The spec agent turns that into numbered criteria (AC-1, AC-2: an acceptance criterion is one sentence saying exactly what must be true). Here there are two: AC-1 (a `[ui]` criterion: each tag is a rounded colored box) and AC-2 (a `[manual]` criterion: look at it on the tablet). A reviewer agent, not shown in the figure, reads the spec once; later revisions get only the format check. A reviewer also checks the code, but by default only for specs with more than five criteria, so not for 039.
4. **Stop 1: you review the spec and say "go".** The bigger costs, tests and code, start after this.
5. The test agent writes the tests for AC-1. They are then **locked**: the coding agent can't change them. If a locked test turns out to be wrong, the test agent gets one automatic round to fix it, and the change is printed after the run. Cost $0.50.
6. The coding agent writes the code. The locked tests and free scripts (build and lint) check it. Cost $0.39.
7. Smedverk commits the work on its own branch in the Sindri repo and, if the tablet is connected, installs the app on it.
8. **Stop 2: after the run, you try it on the tablet.** AC-2 is `[manual]`: check whether the boxes look right.

Tests and code for 039: $0.89 in API-equivalent estimates, not a subscription charge. The cost of the spec and its review is not in the logs.

## Which checks run by themselves

The tag in front of each criterion says how it is checked:

- `[unit]`: a test of one piece of logic, with no screen. Example: "asking for the same video frame 3 times loads it once".
- `[ui]`: a test that draws the screen on the computer and checks it. Example: "each tag is a rounded colored box".
- `[manual]`: only you can check it, on the real tablet.

| Check | Runs | When | Cost |
|---|---|---|---|
| `[unit]` and `[ui]` tests | on the computer, no tablet | every run, and again after each code change | free |
| Lint, build, "every criterion has a test" | scripts | every run | free |
| Device script, `smedverk device-check` | over the USB cable: reinstalls the newest app, runs the app repo's own check script, saves screenshots, logs PASS or FAIL | only when you ask, and only if the app repo has such a script | free |
| `[manual]` criteria | you, on the tablet | stop 2 | |

The device script never ticks off a `[manual]` criterion; you still read its result. It has run on the real tablet twice (2026-11-24) and failed both times, because the one script it has (spec 006) is out of date: the app now opens on the SD card. Earlier tablet checks on Sindri were done by hand with `adb` (Android's command-line tool for connected devices).

## What can stop a run

![The main workflow with its retry paths: the spec agent, test agent and coding agent each revise up to twice when their checks fail, and a blocked coding agent sends one locked test back to the test agent for a fix.](img/workflow.svg)

When a stage's checks fail, its agent gets the findings and revises, at most twice. The spec is checked by a format check and, the first time, the reviewer agent; the tests and code by the check boxes in the figure. If the checks still fail, the run stops and shows you the findings. If the coding agent reports that a locked test can't be passed, the test agent gets one chance to fix that test. Smedverk checks and locks it again, and the coding stage starts over, with its two revisions. If the fixed test fails its checks, or the coding agent is blocked again, the run stops.

The run also stops if you don't approve the spec, or don't approve removing older locked tests (see [The `Amends:` line](#the-amends-line)). A model usage limit can cut a stage short; run the same command later and Smedverk skips the stages that are already done. A stopped run doesn't get back the usage it already spent.

## The `Amends:` line

Locked tests protect old rules. When a new spec must break one, line 4 of the spec names the old criterion (`Amends: 008 AC-4`). Smedverk shows which older locked tests would change. If tests would be removed, it asks for approval before removing them. The new spec supplies the replacement tests. By default every old test of that criterion is deleted. A filter deletes fewer: `Amends: 008 AC-4 [topBar]` deletes only the tests of that criterion whose names contain `topBar`, and the rest stay locked.

Other commands (`fix`, `defer`, `autopilot`, `distribute`) are in [REFERENCE.md](REFERENCE.md). Where the money goes: [EFFICIENCY.md](EFFICIENCY.md).
