import asyncio

from smedverk.config import Config, load
from smedverk.runner import RepeatGuard, _repeat_guard


def test_allows_up_to_the_limit_then_refuses_with_a_blocked_hint():
    g = RepeatGuard(2)
    assert g.check("dev.x.A") is None
    assert g.check("dev.x.A") is None
    reason = g.check("dev.x.A")
    assert reason and "BLOCKED:" in reason and "dev.x.A" in reason
    assert g.refused == ["dev.x.A"]


def test_counts_each_filter_separately():
    g = RepeatGuard(1)
    assert g.check("dev.x.A") is None
    assert g.check("dev.x.B") is None
    assert g.check("dev.x.A") is not None
    assert g.check("dev.x.B") is not None


def test_limit_zero_means_no_limit():
    g = RepeatGuard(0)
    assert all(g.check("dev.x.A") is None for _ in range(50))
    assert g.refused == []


def test_hook_denies_past_the_limit():
    hook = _repeat_guard(RepeatGuard(1))
    call = {"tool_input": {"filter": "dev.x.A"}}
    assert asyncio.run(hook(call, None, None)) == {}
    out = asyncio.run(hook(call, None, None))["hookSpecificOutput"]
    assert out["permissionDecision"] == "deny" and "BLOCKED:" in out["permissionDecisionReason"]


def test_config_default_and_toml(tmp_path):
    assert Config().max_same_test_runs == 4
    (tmp_path / "smedverk.toml").write_text("[code]\nmax_same_test_runs = 0\n")
    assert load(tmp_path).max_same_test_runs == 0


def test_total_limit_catches_runs_that_change_the_filter_each_time():
    g = RepeatGuard(4, total_limit=3)
    assert [g.check(f) for f in ("dev.x.*", "dev.x.A", "dev.x.A.t")] == [None, None, None]
    reason = g.check("dev.x.B")
    assert reason and "BLOCKED:" in reason and "3 times" in reason
    assert g.refused == ["dev.x.B"]


def test_total_limit_default_and_off():
    assert Config().max_test_runs == 6
    g = RepeatGuard(0, total_limit=0)
    assert all(g.check(f"dev.x.{i}") is None for i in range(50))
