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
