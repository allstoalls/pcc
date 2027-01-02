"""Lineage, cost guards, blind isolation and replay for PCC Tune generations."""

from contextlib import nullcontext
from copy import deepcopy
import json

import pytest

from scripts import pcc_optimization_trials as trials
from scripts.tune_evolution import campaign, duel, engine, generations, learn


def samples():
    def row(i):
        return dict(order=trials.order("expression", i),
                    rows={a: dict(instructions=92 if a == "trial" else 100,
                                  elapsed_ns=97, max_rss_bytes=123) for a in trials.ARMS})
    return {k: [row(i) for i in range(-1, 5)] for k in duel.SCALES}


def test_static_wins_cannot_override_a_veto():
    records = samples()
    group = records[duel.LARGEST]
    group[0]["rows"]["trial"]["instructions"] = 9999
    summary = duel.summarize(records)
    images = {a: {k: dict(sha256=a, text_bytes=100) for k in duel.SCALES}
              for a in ("base", "trial")}
    profiles = {a: dict(cpu_ns=100, elapsed_ns=100, tree_rss_bytes=100,
                        image=images[a][duel.LARGEST]) for a in images}
    assert not duel.decide(-1, images, profiles, summary)
    assert "no_loop_gain" in duel.decide(0, images, profiles, summary)
    # Exact counts resolve a saving that is not worth another policy.
    small = samples()
    for item in small[duel.LARGEST]:
        item["rows"]["trial"]["instructions"] = 9910
        item["rows"]["base"]["instructions"] = item["rows"]["control"]["instructions"] = 10000
    assert duel.decide(-1, images, profiles, duel.summarize(small)) == ["count_gain_below_minimum"]
    for item in small[duel.LARGEST]:
        item["rows"]["trial"]["instructions"] = 9900
    assert not duel.decide(-1, images, profiles, duel.summarize(small))
    group[1]["rows"]["control"]["instructions"] = 111
    summary = duel.summarize(records)
    assert "no_resolved_count_gain" in duel.decide(-1, images, profiles, summary)
    for item in records["elapsed_ns_n"]:
        item["rows"]["trial"]["instructions"] = 115
    images["trial"][duel.LARGEST]["text_bytes"] = 101
    profiles["trial"].update(cpu_ns=131, tree_rss_bytes=121)
    errors = duel.decide(-1, images, profiles, duel.summarize(records))
    assert {"larger_code", "compile_memory_budget", "compile_cpu_budget",
            "count_regression"} <= set(errors)
    profiles["trial"]["image"] = images["base"][duel.LARGEST]
    with pytest.raises(ValueError, match="executable"):
        duel.decide(-1, images, profiles, summary)
    images["trial"] = images["base"]
    assert "same_images" in duel.decide(-1, images, profiles, summary)


def test_missing_or_reordered_measurements_abort():
    rows = samples()
    rows[duel.LARGEST].pop()
    with pytest.raises(ValueError, match="five pairs"):
        duel.summarize(rows)
    rows = samples()
    rows[duel.LARGEST][2]["order"].reverse()
    with pytest.raises(ValueError, match="order"):
        duel.summarize(rows)


def test_a_frozen_campaign_rejects_changed_evidence_and_seeds(tmp_path):
    file = tmp_path / "report.json"
    campaign.save(file, dict(rounds=[{}] * 10))
    seal = trials.sha(file)
    with pytest.raises(FileExistsError):
        campaign.save(file, {})
    assert generations._verified_report(file, seal)
    file.write_text("{}")
    with pytest.raises(ValueError, match="changed"):
        generations._verified_report(file, seal)
    with pytest.raises(ValueError, match="seed"):
        generations._seed(dict(blind_seed="../bad"), "blind_seed")


def test_every_generation_has_its_own_blind_set_and_a_true_incumbent(tmp_path, monkeypatch):
    # The fixture substitutes the external measurement boundary, never the proof checker.
    monkeypatch.setattr(generations, "BATCH", 4)
    monkeypatch.setattr(generations, "FINAL", 5)
    monkeypatch.setattr(generations, "history", lambda: [])
    monkeypatch.setattr(generations.worthwhile, "COUNT_PCT", 0)  # four programs leave little to choose
    monkeypatch.setattr(campaign, "implementation", lambda: {"testing": "host"})
    monkeypatch.setattr(trials, "performance_lock", nullcontext)
    monkeypatch.setattr(trials, "check_outer_lock", lambda: None)
    draws = iter(f"{i:032x}" for i in range(1, 22))
    monkeypatch.setattr(generations.secrets, "token_hex", lambda _: next(draws))
    real_draw = generations._draw

    def draw(folder, count, excluded, *, blind, seed):
        if blind:
            assert (folder.parent / "sealed.json").exists()
            assert (folder.parent / "opened.json").exists()
        else:
            assert not (folder.parent / "blind").exists()
        return real_draw(folder, count, excluded, blind=blind, seed=seed)

    def assess(folder, number, cases, outputs, codes, scorers, cost_delta, prior):
        return dict(veto=["regression"] if number % 2 == 0 else [],
                    summary=duel.summarize(samples()))

    monkeypatch.setattr(generations, "_draw", draw)
    monkeypatch.setattr(duel, "assess", assess)
    run = tmp_path / "original"
    report = generations.run(run)
    assert len(report["rounds"]) == 10 and report["total_unique"] == 85
    current = dict(policy=engine.SECOND, code=learn.policy_text(engine.compile_score(engine.SECOND)))
    for number, row in enumerate(report["rounds"], 1):
        assert row["base"] == current
        if row["decision"] == "promote":
            assert number % 2 and row["search"]["trial"] < row["search"]["base"]
            current = row["trial"]
        if number == 1:
            first = current
        assert row["retained"] == trials.digest(current)
    endpoint = report["endpoint"]
    assert endpoint["base"] == first and endpoint["trial"] == current
    assert endpoint["retained"] is None and endpoint["search"] is None
    path = run / "report.json"
    copy = tmp_path / "replay"
    assert report == generations.run(copy, replay=path, seal=trials.sha(path))
    corrupted = deepcopy(report)
    corrupted["rounds"][0]["decision"] = "fake"
    path.write_text(json.dumps(corrupted))
    with pytest.raises(ValueError, match="generation"):
        generations.run(tmp_path / "tampered", replay=path, seal=trials.sha(path))


def test_headroom_takes_the_best_known_plan_of_each_program():
    def trial(**costs):
        return dict(evidence=dict(rows=[dict(name=name, cost=cost) for name, cost in costs.items()]))

    records = [trial(a=100, b=100, c=100), trial(a=90, b=120, c=100), trial(a=100, b=95, c=101)]
    forks = [dict(name="c", original=100, options=[(0, (), 100), (1, (), 85)])]
    assert generations._headroom(records, forks) == pytest.approx(10)
    assert generations._headroom(records[:1], []) == 0


def test_a_campaign_without_headroom_opens_no_blind_input(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(generations, "BATCH", 4)
    monkeypatch.setattr(generations, "history", lambda: [])
    monkeypatch.setattr(generations, "_headroom", lambda *_: .4)
    monkeypatch.setattr(campaign, "implementation", lambda: {"testing": "host"})
    monkeypatch.setattr(trials, "performance_lock", nullcontext)
    monkeypatch.setattr(trials, "check_outer_lock", lambda: None)
    monkeypatch.setattr(duel, "assess", lambda *a: pytest.fail("measured"))
    run = tmp_path / "run"
    assert generations.run(run) is None
    stopped = json.loads((run / "stopped.json").read_text())
    assert stopped["stopped"]["number"] == 1 and stopped["rounds"] == []
    assert stopped["reason"] == "ceiling_below_minimum" and "0.40%" in capsys.readouterr().out
    assert not (run / "generation-01/blind").exists() and not (run / "report.json").exists()
