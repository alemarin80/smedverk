# Smedverk: a software factory

AI agents that turn a feature idea into reviewed, tested code, and **measure** what that costs. You write the Goal and Out of scope; the factory writes the spec, writes and locks the tests, writes the code, checks it, and commits it. Practice product: **Sindri**, an Android file manager (its own repo, `sindri`).

New here? Read [docs/FACTORY.md](docs/FACTORY.md): what a software factory is, how this one works, and what we learned.

## The line
```
you: Goal + Out of scope
  -> spec agent -> reviewer -> you approve the spec                  (the one human stop)
  -> test agent -> checks + reviewer -> tests locked automatically
  -> coder agent -> gate (tests, lint, build) -> reviewer
  -> own git branch + commit -> installed on the phone
```

## Use it on a product
Smedverk works on a **product repo** (specs, code, tests). The product tells the factory how it is built in a `smedverk.toml` at its root (paths, test command, package, build gate; every setting has a default). The factory finds the product from the current folder, or from `$SMEDVERK_PRODUCT`.
```
cd ~/projects/smedverk && uv sync                 # once
uv tool install --editable .                      # puts `smedverk` on your PATH
cd ~/projects/sindri                              # the product
smedverk new 006 "Folder copy move delete"        # you write Goal + Out of scope
smedverk run specs/006-folder-copy-move-delete.md # the whole line (--yes approves small specs; --push pushes the branch)
smedverk cost                                     # what each spec has cost, by stage and model
smedverk status                                   # what a running or stopped run is doing
```
Other commands: `spec`, `tests`, `check-tests`, `approve-tests`, `code`, `review`, `lint`, `amend`, `install`, `listen` (optional Telegram, see `docs/TELEGRAM.md`).

The product keeps its own state in `.smedverk/`: `locks/` (approved tests, frozen) and `runs/` (cost and run logs). Copy `scripts/pre-push.sh` and `scripts/install-hooks.sh` into a product to get the pre-push word blocker.

## Authentication
Two ways; pick one:
1. **Claude Code login (default).** Nothing to set up. Runs count against your Claude Code plan or quota; the $ figures in the logs are API-equivalent estimates.
2. **`ANTHROPIC_API_KEY`.** A secret key from the Anthropic Console that bills runs to that account, where you can set a spending cap. Give it as an environment variable, or save it in `~/.config/smedverk/anthropic_key` (one line, `chmod 600`). Smedverk refuses a key file that other users can read.

The key is a password: never put it in a repo, a spec, or a chat. `.gitignore` blocks the usual file names, and build tools never see it.

## Develop the factory
```
uv run pytest        # factory tests; they never touch a real product
```

## Milestones
- [x] M0: product skeleton and CI
- [x] M1a: spec stage: author, lint, independent reviewer, bounded revision, human gate
- [x] M1b: test stage: approved spec to failing tests, reviewed and locked
- [x] M1c: coder stage: locked tests to a green build, reviewed
- [x] M2: one command (`run`) with one human stop, resumable, branch and commit, phone install
- [x] Split: the factory is its own repo; products configure it with `smedverk.toml`
- [ ] M3: eval set of frozen tickets and a metrics dashboard; A/B prompts and models
- [ ] M4: about 20 features shipped by the factory; write-up
