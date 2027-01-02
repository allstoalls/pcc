"""Selection checks for the real self-backend scan study."""

from contextlib import nullcontext
from copy import deepcopy
import json

import pytest

from scripts import pcc_optimization_trials as trials
from scripts.tune_scan import algorithms, audit, check, study, workload


def test_scan_timing_never_overrides_wrong_objects_or_compiler_cost():
    samples = [dict(order=trials.order("expression", i),
                    rows={a: dict(scan_cpu_ns=80 if a == "trial" else 100) for a in trials.ARMS})
               for i in range(-1, 5)]
    emissions = {a: dict(cpu_ns=100) for a in trials.ARMS}
    assert study.verdict(dict(training_gain=True), samples, emissions)["promote"]
    assert not study.verdict(dict(training_gain=False), samples, emissions)["promote"]
    for cpu, reasons in ((91, ["gain below minimum"]), (90, [])):
        small = deepcopy(samples)
        for sample in small:
            sample["rows"]["trial"]["scan_cpu_ns"] = cpu
        assert study.verdict(dict(training_gain=True), small, emissions)["veto"] == reasons
        assert study.verdict(dict(training_gain=True), small, emissions, minimum=0)["promote"]
    emissions["trial"]["cpu_ns"] = 111
    assert not study.verdict(dict(training_gain=True), samples, emissions)["promote"]
    samples[2]["rows"]["control"]["scan_cpu_ns"] = 125
    assert study.summarize(samples, "scan_cpu_ns")["verdict"] == "inconclusive"
    with pytest.raises(ValueError, match="warmup"):
        study.summarize(samples[1:], "scan_cpu_ns")


def test_account_for_every_module_and_recompute_all_ten_selections(monkeypatch, tmp_path):
    entries = [(str(i), None, str(i)) for i in range(36)]
    with pytest.raises(ValueError, match="module set"):
        study.split(entries[:-1] + entries[:1])
    jobs = check.references([check.Job([(0, 3, 1, False)], {1: 0}, ())])
    monkeypatch.setattr(workload, "inputs", lambda _:
                        (entries, dict(modules=[(n, h) for n, _, h in entries])))
    monkeypatch.setattr(workload, "replay_batch", lambda fn, jobs: 101)
    monkeypatch.setattr(check, "edges", lambda: [jobs[0][0]])
    monkeypatch.setattr(trials, "performance_lock", nullcontext)
    monkeypatch.setattr(trials, "check_outer_lock", lambda: None)
    calls = []

    def emit(item, fn, *, capture=False):
        calls.append(item[0])
        return (dict(module=item[0], input_sha256=item[2], bytes=8, fallback=0),
                dict(cpu_ns=200, wall_ns=201), jobs)
    monkeypatch.setattr(workload, "emit", emit)
    output = tmp_path / "run"
    # Exercise orchestration without platform-dependent timing or native work.
    monkeypatch.setattr(study.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(study.sys, "platform", "darwin")
    monkeypatch.setattr(trials.host, "sample", lambda: None)
    study.run(tmp_path, output)
    path = output / "report.json"
    assert len(set(calls)) == 36
    result = audit.audit(path, trials.sha(path))
    assert result["programs"] == 61 and result["promotions"] == []
    assert not result["within_load"]
    report = json.loads(path.read_bytes())
    changed = deepcopy(report)
    changed["history"][2]["training"]["candidates"][1]["source"] = "changed"
    with pytest.raises(ValueError, match="wrong program"):
        audit.check_receipt(changed, trials.digest(changed))
    changed = deepcopy(report)
    changed["backend"]["samples"][-1]["rows"]["trial"]["wall_ns"] -= 1
    with pytest.raises(ValueError, match="totals"):
        audit.check_receipt(changed, trials.digest(changed))


def test_a_scan_that_costs_too_little_is_never_evolved(monkeypatch, tmp_path, capsys):
    """The shares that tune-410 recorded for its ten training rounds, 0.24% to 0.61%."""
    monkeypatch.setattr(workload, "inputs", lambda _: ([(str(i), None, str(i)) for i in range(36)], {}))
    monkeypatch.setattr(workload, "emit", lambda *a, **kw: ({}, dict(cpu_ns=1000), []))
    monkeypatch.setattr(workload, "replay_batch", lambda *a: 4)
    monkeypatch.setattr(trials, "performance_lock", nullcontext)
    monkeypatch.setattr(trials, "check_outer_lock", lambda: None)
    monkeypatch.setattr(study.platform, "machine", lambda: "arm64")
    monkeypatch.setattr(study.sys, "platform", "darwin")
    monkeypatch.setattr(study, "generation", lambda *a: pytest.fail("ran a round"))
    study.run(tmp_path, tmp_path / "run")
    stopped = json.loads((tmp_path / "run/stopped.json").read_text())
    assert stopped["reason"] == "ceiling_below_minimum" and stopped["share"]["percent"] == .4
    assert not (tmp_path / "run/report.json").exists() and "0.40%" in capsys.readouterr().out


def test_the_sealed_study_is_still_checked_by_the_rules_it_ran_with():
    path = trials.ROOT / "benchmarks/results/tune-410/report.json"
    result = audit.audit(path, trials.sha(path))
    assert result["promotions"] == [1, 3, 4, 5] and result["scan"]["verdict"] == "gain"
    report = json.loads(path.read_bytes())
    report["plan"]["versions"]["study.py"] = "0" * 64
    with pytest.raises(ValueError, match="implementation changed"):
        audit.check_receipt(report, trials.digest(report))


def test_no_promotion_from_evidence_or_aliased_module_names():
    with pytest.raises(ValueError, match="digest"):
        audit.check_receipt({}, "unknown")
    ordered = algorithms.Scan(active="ordered")
    changes = study.draw(ordered, {ordered}, dict(x0_hints=0, potential_overlap=0), "a")
    assert len(set(changes)) == study.WIDTH and ordered not in changes
