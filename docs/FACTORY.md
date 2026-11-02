# How Smedverk, a software factory, was built

A learning journal. Smedverk is a set of AI agents that turn a feature idea into working, tested software. Sindri, an Android file manager (its own repo), is the practice product it builds. Dollar figures are API-equivalent estimates (the runs use a Claude Code login, so they count against a quota, not a bill).

## 1. What a software factory is

Four ideas, all visible in Smedverk:

1. **Split roles.** One agent writes the spec, a different agent reviews it, another writes tests, another writes code. An agent that checks its own work tends to approve it; a separate reviewer catches more.
2. **Tests are the contract.** The tests are written and locked before the code exists. The coder cannot change them, so "done" is decided before the work starts.
3. **Automatic gates.** Plain scripts, with no AI, check that the build passes, lint is clean and the locked tests are unchanged. A gate cannot be talked around.
4. **Measurement.** Every run records cost, time, retries and which model ran, so you can tell whether the factory is any good and change one thing at a time.

## 2. The line

```
you: Goal + Out of scope
  -> spec agent (Opus)  -> reviewer (Sonnet)  -> you approve the spec   [the one human stop]
  -> test agent (Sonnet) -> checks + reviewer  -> tests locked automatically
  -> coder agent (Sonnet) -> gate: all tests, lint, APK -> reviewer
  -> own git branch + commit -> installed on the phone
```

- **You decide what to build** (Goal, Out of scope). The agents decide how, and may not question your intent.
- **Free checks run before paid ones:** lint on the spec, traceability (every criterion has a test), the test run, lint and build.
- **Bounded retries:** at most two revision rounds, then a human gets the open findings.
- **One command:** `smedverk run specs/NNN-name.md` does all of it. If a run stops, running it again resumes where it left off.

## 3. Case study: Sindri

Sindri, an Android file manager, is the practice product (its own repo; its timeline and cost table are in its `docs/BUILD-LOG.md`, updated automatically after each run). Five features were built in two days: browse storage, copy/cut/paste/rename/delete, an up arrow and refresh button, an anvil app icon, and create/rename folder. The coder stage built the last three. The product has 374 automated tests and runs on a real phone.

**Opus vs Sonnet on the same spec (create folder), up to the point both stopped:** the tests stage cost $3.60 on Opus and $1.60 on Sonnet; the whole run $5.69 vs $3.49. Sonnet was about 40% cheaper and needed one extra review round on the tests. Specs are still written by Opus, because that is where your intent matters most. The reviewer is skipped for specs with five criteria or fewer; the gates always run.

## 4. Lessons learned

- **Locking tests works, and it also gets in the way.** Spec 005 changed a rule locked by spec 002 (long-pressing a folder). Both coders stopped with `BLOCKED` instead of cheating. That is the design working. The fix is a controlled way to change locked rules: a new spec says `Amends: 002 AC-1`, you approve once, and the old test and lock update themselves.
- **Reviewers always find something.** After a "pass", a re-review produces new minor notes forever. So after a pass, one extra run applies the minors, the free gates re-check, and there is no second review.
- **The reviewer's small notes can matter.** A minor note about the breadcrumb being too wide came true on the phone.
- **Long runs need safety.** The first test run hit a time limit and left a half-finished stage with no review. Runs are now resumable, show their status, and notify when done.
- **Cost is dominated by the expensive stages, not the number of stages.** Switching the test and coder stages to Sonnet saved more than any other change. A long chat session was a bigger quota consumer than the factory itself.
- **Humans stay at the points where intent lives:** the Goal and Out of scope, the spec approval, and anything that changes locked rules.
- **Honest limits:** specs 001 and 002 were not built by the factory, one paste-bar layout bug was fixed by hand, and the on-device checks (look, feel, large files) are still manual.

## 5. Commands

```
smedverk new 006 "Folder copy move delete"   create the spec file; you write Goal + Out of scope
smedverk run specs/006-...md                 (from the product folder) the whole line; asks once to approve the spec (--yes for small changes)
smedverk status                              what a running or stopped run is doing
smedverk cost [spec]                         what each spec has cost, by stage and model
smedverk amend specs/006-...md               apply the spec's Amends lines (asks first)
smedverk install                             put the last build on the connected phone
```

## 6. What is next

See `TODO.md`: a second product to prove the split, `smedverk init` for new products, and support for non-Android products. Product work (next features, phone checks) is in the product repo's `TODO.md`.
