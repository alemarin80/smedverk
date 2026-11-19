from smedverk.cost import outliers


def run(stage, turns, spec="001"):
    return {"stage": stage, "num_turns": turns, "spec": spec, "cost_usd": 1.0}


def test_outliers_flag_runs_far_above_the_median_of_their_stage():
    runs = [run("code", n) for n in (10, 12, 14, 15, 16, 112)] + [run("test", n) for n in (20, 22, 24, 26, 60)]
    got = outliers(runs)
    assert [(r["stage"], r["num_turns"]) for r in got] == [("code", 112), ("test", 60)]
    assert got[0]["median_turns"] == 14.5


def test_outliers_ignore_short_runs_thin_history_and_missing_turns():
    assert outliers([run("code", 20), run("code", 4), run("code", 3), run("code", 2)]) == []  # 20 < min_turns
    assert outliers([run("code", 100), run("code", 10), run("code", 11)]) == []              # only 3 runs of the stage
    assert outliers([run("code", 10)] * 4 + [{"stage": "code", "spec": "x"}]) == []          # no num_turns
