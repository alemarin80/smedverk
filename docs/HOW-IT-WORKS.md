# How Smedverk works

Smedverk is a Python command-line tool. You can run it yourself or ask an AI assistant to run it and bring you the decisions. See the [workflow diagram](../README.md) and [setup reference](REFERENCE.md#set-up-a-product).

This example comes from **Sindri**, an Android video file manager. The spec and run logs are in the private Sindri repository; the walkthrough summarizes the run so you don't need access to follow it.

## An example: spec 039

1. You say what you want and the assistant writes it as the **Goal**: "In the app, tags should be colored boxes in the filter menu".
2. Smedverk specs this in `specs/039-tags-filter-as-colored-boxes.md`.
3. The spec agent turns that into numbered criteria (AC-1, AC-2: an acceptance criterion is one sentence saying exactly what must be true). A reviewer agent reads the spec once (not shown in 039's logs). Spec 039 had no code reviewer. By default, code review runs for specs with more than five criteria; you can override that default. Here we have two: AC-1 (a `[ui]` criterion: each tag is a rounded colored box) and AC-2 (a `[manual]` criterion: look at it on the tablet).
4. **Stop 1: you review the spec and say "go".** The bigger costs, tests and code, start after this.
5. The test agent writes the tests for AC-1. They are then **locked**: the coding agent can't change them. If a locked test turns out to be wrong, the test agent gets one automatic round to fix it, and the change is printed after the run. Cost $0.50.
6. The coder writes the code until the locked tests pass. Free scripts check the build and lint. Cost $0.39.
7. Smedverk commits the work on its own branch in the Sindri repo and installs the app on the tablet.
8. After the run, you try it on the device. AC-2 is `[manual]`: check whether the boxes look right.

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
| Device script, `smedverk device-check` | over the USB cable: installs the app, runs the product's script, saves screenshots, logs PASS or FAIL | only when you ask, and only if the product has such a script | free |
| `[manual]` criteria | you, on the tablet | stop 2 | |

The device script never ticks off a `[manual]` criterion; you still read its result. It has run on the real tablet twice (2026-11-24) and failed both times, because the one script it has (spec 006) is out of date: the app now opens on the SD card. Earlier tablet checks on Sindri were done by hand with `adb` (Android's command-line tool for connected devices).

## What can stop a run

![Retry paths: revise new tests before locking, revise code against unchanged locked tests, or try to repair a faulty locked test. Changing older rules requires approval.](img/retries.svg)

If a check still fails after retries or you decline an amendment, the run stops.

![Three stages, spec, tests and code, with what can stop each and what you do, and a usage limit that can stop any stage](img/stops.svg)

A run can pause for spec approval or approval to change older locked tests. If the tests or code still cannot pass their checks after retries, read the reported findings before retrying. Model usage limits can interrupt a stage. A stopped run still costs what was spent so far.

## The `Amends:` line

Locked tests protect old rules. When a new spec must break one, line 4 of the spec names the old criterion (`Amends: 008 AC-4`). Smedverk shows which older locked tests would change. If tests would be removed, it asks for approval before removing them. The new spec supplies the replacement tests. It costs a full run, so a spec should name as few old tests as possible.

Other lanes (hand fix, defer, autopilot, distribute) are in [REFERENCE.md](REFERENCE.md). Where the money goes: [EFFICIENCY.md](EFFICIENCY.md).
