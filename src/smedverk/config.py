"""Product settings. A `smedverk.toml` in the product repo tells the factory how that product is built and tested.

The factory finds the product by: $SMEDVERK_PRODUCT, else the nearest folder above the current directory that holds
smedverk.toml, else (old single-repo layout) the folder around the factory. Every field has a default, so a missing
file means "the original Sindri layout".
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

FILE = "smedverk.toml"


@dataclass(frozen=True)
class Config:
    # [product]
    description: str = "Sindri, an Android video file manager (Kotlin, Jetpack Compose)"
    specs: str = "specs"
    checklists: str = "checklists"
    state: str = ".smedverk"                 # holds locks/, runs/
    max_criteria: int = 10                   # specs above this get a non-blocking "consider defer" note (0 = off)
    max_amended_tests: int = 15              # an Amends: list that removes more locked tests than this gets a non-blocking "consider narrowing or splitting" note (0 = off)
    auto_approve_up_to: int = 0              # specs with at most this many criteria, no open questions and no Amends skip the approval stop (0 = always ask)
    autopilot_budget_usd: float = 0          # daily quota budget for `smedverk autopilot` (0 = off unless --budget is given)
    autopilot_approve_up_to: int = 10        # autopilot approves specs with at most this many criteria, no open questions, no Amends
    docs_log: str = "docs/BUILD-LOG.md"      # timeline and cost tables, updated after each successful run
    # [tests]
    package: str = "dev.sindri"
    tests_dir: str = "app/src/test/java/dev/sindri/spec{num}"
    tests_root: str = "app/src/test"
    tests_glob: str = "*.kt"
    tests_run: tuple = ("./gradlew", "testDebugUnitTest", "--tests", "{filter}", "--console=plain", "-q")
    tests_results: str = "app/build/test-results/testDebugUnitTest"
    env: tuple = (("JAVA_HOME", "~/.local/jdk"), ("ANDROID_HOME", "~/Android/Sdk"))
    # [code]
    src: str = "app/src/main"
    stub_marker: str = r'TODO\("spec[^"]*"\)'
    code_writable: tuple = ("app/src/main/*", "app/build.gradle.kts", "gradle/libs.versions.toml")
    test_agent_writable: tuple = ("app/src/main/java/dev/sindri/*",)
    gate: tuple = (("./gradlew", "lintDebug", "assembleDebug", "--console=plain", "-q"),)
    prepare: tuple = ()                      # commands run before the code stage (e.g. generate data the coder cannot fetch)
    auto_test_fix: int = 1                   # fix rounds per run when the coder is blocked by a locked test (0 = stop and ask)
    max_test_runs: int = 6                   # the coder may run tests this many times in total per stage (any filters); the next is refused and it must end with BLOCKED (0 = no limit). Sindri: 50 of 54 code stages ran tests at most 5 times
    max_same_test_runs: int = 4              # the coder may run the same test filter this many times per stage; the next one is refused and it must end with BLOCKED (0 = no limit)
    post_run: tuple = (("./gradlew", "--stop"),)   # run after each run/spec: frees the build daemons (they grew to 7 GB and starved the agents)
    commit_paths: tuple = ("app", "specs", "checklists")
    # [effort]: reasoning effort per stage name; "default" covers stages not listed. A retry after failed checks
    # runs at "escalate" (never lower than the stage's own effort).
    effort: tuple = (("default", "medium"), ("spec", "high"), ("review-spec", "high"), ("escalate", "high"))
    # [install]
    apk: str = "app/build/outputs/apk/debug/app-debug.apk"
    app_id: str = "dev.sindri"
    activity: str = ".MainActivity"
    firebase_app: str = ""                   # Firebase App Distribution: app id from the Firebase console (smedverk distribute); empty = off
    firebase_groups: str = ""                # tester group aliases, comma separated
    # [device]
    device_check: str = ""                   # smedverk device-check: script per spec, `{num}` = spec number, e.g. "scripts/phone-check-{num}-*.sh"; empty = off
    device_timeout: int = 1800               # seconds the check script may run

    def effort_for(self, stage: str, retry: bool = False) -> str:
        table = dict(self.effort)
        base = table.get(stage, table.get("default", "high"))
        if not retry:
            return base
        order = ["low", "medium", "high", "xhigh", "max"]
        esc = table.get("escalate", base)
        return max(base, esc, key=lambda e: order.index(e) if e in order else -1)

    @property
    def package_path(self) -> str:
        return self.package.replace(".", "/")


def find_product(factory_root: Path) -> Path:
    if env := os.environ.get("SMEDVERK_PRODUCT"):
        return Path(env).expanduser().resolve()
    for d in [Path.cwd(), *Path.cwd().parents]:
        if (d / FILE).exists():
            return d
    return factory_root.parent


def _tuples(v):
    return tuple(tuple(x) if isinstance(x, list) else x for x in v)


def load(product: Path) -> Config:
    f = product / FILE
    if not f.exists():
        return Config()
    data = tomllib.loads(f.read_text())
    flat: dict = {}
    for section in ("product", "tests", "code", "install", "device"):
        flat.update(data.get(section, {}))
    if "effort" in data:
        flat["effort"] = tuple((dict(Config.effort) | dict(data["effort"])).items())
    renames = {"description": "description", "run": "tests_run", "dir": "tests_dir", "root": "tests_root",
               "glob": "tests_glob", "results": "tests_results", "writable": "code_writable",
               "check": "device_check", "timeout": "device_timeout"}
    out: dict = {}
    for k, v in flat.items():
        k = renames.get(k, k)
        if k == "env":
            v = tuple(v.items()) if isinstance(v, dict) else tuple(v)
        elif isinstance(v, list):
            v = _tuples(v)
        out[k] = v
    known = {k: v for k, v in out.items() if k in Config.__dataclass_fields__}
    unknown = set(out) - set(known)
    if unknown:
        raise SystemExit(f"{f}: unknown setting(s) {sorted(unknown)}")
    return Config(**known)
