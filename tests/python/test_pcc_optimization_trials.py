"""Decision replay must never turn incomplete or different work into a win."""
import argparse
import contextlib
from copy import deepcopy
import json

import pytest

from scripts import pcc_optimization_trials as trials


pytestmark = pytest.mark.usefixtures("priced_idea")


def _stream(tmp_path, monkeypatch, rates, *, busy=(), probe=None, timeout=14400, quiet=None):
    """Run a predeclared stream. Access past its end fails the test."""
    monkeypatch.setattr(trials, "try_exclusive_file_lock", lambda _: contextlib.nullcontext(True))
    monkeypatch.setattr(trials, "_quiet", quiet or (lambda _: [2, 3, 4]))
    args = argparse.Namespace(case="handler", workers=1, pairs=5, rounds=1, factor="example",
                              output=tmp_path / "trial", replay=None, timeout=timeout)
    inputs = {} if probe is None else dict(mechanism=dict(metric="calls", direction="decrease"))
    values = iter(rates)

    def measure(arm, path):
        index = int(path.parent.name.split("-")[1])
        rate = next(values) if arm == "trial" else 100
        return (dict(qps=rate, requests=100, cpu_us=2, peak_rss_bytes=3, latency_p99_ms=4),
                dict(background_percent=35 if index in busy else 5))

    report = trials.run(args, lambda: inputs, measure, probe=probe)
    if report["schema"] == trials.STOPPED:
        assert json.loads((args.output / "stopped.json").read_bytes()) == report
        assert not (args.output / "report.json").exists()
        assert report["result"]["eligible"] is False
        with pytest.raises(ValueError, match="schema"):
            trials.audit(report)
    return report


def test_no_trial_starts_on_an_idea_that_cannot_pay(tmp_path, monkeypatch):
    def refuse(idea):
        raise ValueError(f"{idea} can save at most 0.14%")

    monkeypatch.setattr(trials.pcc_candidates, "admit", refuse)
    with pytest.raises(ValueError, match="at most 0.14%"):
        _stream(tmp_path, monkeypatch, [], quiet=lambda _: pytest.fail("waited"))
    assert not (tmp_path / "trial").exists()


def test_mechanism_precedes_all_quiet_waits_and_cannot_elect(tmp_path, monkeypatch, capsys):
    def reversed_probe(_):
        return dict(values=dict(base=8, control=9, trial=10))

    r = _stream(tmp_path, monkeypatch, [], probe=reversed_probe, quiet=lambda _: pytest.fail("waited"))
    assert r["result"]["reason"] == "mechanism_reversed" and r["attempts"] == []
    assert "mechanism_reversed" in capsys.readouterr().err
    assert trials.mechanism_check(dict(direction="increase"), dict(base=18, control=19, trial=7))["opposite"]
    r = _stream(tmp_path / "pass", monkeypatch, [120] * 5,
                probe=lambda _: dict(values=dict(base=9, control=8, trial=4)))
    assert trials.audit(r)["pairs"] == 5


@pytest.mark.parametrize("rates,reason", [
    ([99, 98], "insufficient_possible_wins"),
    ([100, 100], "insufficient_possible_wins"),
    ([80], "adverse_trend"),
])
def test_return_when_no_win_is_possible_or_direction_is_clear(tmp_path, monkeypatch, rates, reason):
    report = _stream(tmp_path, monkeypatch, rates)
    assert report["result"]["reason"] == reason
    assert report["result"]["completed"] == len(report["attempts"]) == len(rates)
    assert report["result"]["progress"]["required"] == 4
    assert (tmp_path / "trial/progress.json").exists()


def test_quiet_timeout_reports_observations_without_admitting_a_burst(monkeypatch):
    seconds = iter([0, 1, 2, 3, 4])
    values = iter([1, 2, 15, 3])
    monkeypatch.setattr(trials.time, "monotonic", lambda: next(seconds))
    monkeypatch.setattr(trials.time, "sleep", lambda _: None)
    monkeypatch.setattr(trials.host, "sample", lambda: None)
    monkeypatch.setattr(trials.host, "window", lambda *_: dict(background_percent=next(values)))
    with pytest.raises(TimeoutError) as error:
        trials._quiet(4)
    assert error.value.observations == dict(seconds=4, minimum=1, median=2.5, longest_quiet_streak=2)


def test_wait_budget_preserves_valid_work_and_alerts_on_repeated_noise(tmp_path, monkeypatch, capsys):
    now = [50]
    monkeypatch.setattr(trials.time, "monotonic", lambda: now[0])

    def quiet(deadline):
        assert deadline == 1850
        if now[0] >= deadline:
            raise TimeoutError
        now[0] += 450
        return [2, 3, 4]

    r = _stream(tmp_path, monkeypatch, [110, 98, 98, 98], busy=(1, 2, 3), quiet=quiet)
    assert r["result"]["reason"] == "wait_limit"
    assert r["result"]["completed"] == 1 and len(r["attempts"]) == 4
    assert r["result"]["limit_seconds"] == 1800
    alerts = [json.loads(s) for s in (tmp_path / "trial/alerts.jsonl").read_text().splitlines()]
    assert [event["reason"] for event in alerts] == ["repeated_exclusion", "wait_limit"]
    assert "repeated_exclusion" in capsys.readouterr().err


def test_win_budget_ignores_busy_and_reference_arms(tmp_path, monkeypatch):
    r = _stream(tmp_path, monkeypatch, [99, 80, 80, 120, 120, 120, 120], busy=(1, 2))
    assert trials.audit(r)["selected"] == "trial"
    assert r["result"]["excluded"] == 2
    assert len(r["attempts"]) == 7


def make_run(tmp_path, monkeypatch, *, mode="handler", busy=False, name="first", replay=None):
    args = argparse.Namespace(case=mode, workers=4, pairs=5, rounds=10, factor="reuse slots",
                              output=tmp_path / name, replay=replay, timeout=30)
    monkeypatch.setattr(trials, "_quiet", lambda deadline: [9.0, 10.0, 14.9])
    monkeypatch.setattr(trials, "try_exclusive_file_lock", lambda path: contextlib.nullcontext(True))
    calls = []

    def measure(arm, path):
        calls.append(arm)
        rate = {"trial": 120, "base": 100, "control": 101, "reference": 114}[arm]
        if mode == "http":
            row = dict(qps=rate * 2, wall_s=10, requests=rate * 20,
                       clients=[[rate * 5, 10**7, rate * 5, 0, 2, 4] for _ in range(4)],
                       cpu_us=20, p99_us_max=4, rss_kb_at_end=100)
        elif mode == "emit":
            row = dict(objects={"0": "a" * 64}, elapsed_s=100 / rate, cpu_s=2,
                       instructions=1200, max_rss_bytes=1000)
        else:
            row = dict(qps=rate, requests=1000, cpu_us=5, peak_rss_bytes=100, latency_p99_ms=1)
        return row, {"background_percent": 21 if busy and len(calls) == (5 if mode == "emit" else 2) else 5}

    inputs = dict(arms=dict(base="old", trial="new", control="duplicate"))
    if mode == "emit":
        inputs["objects"] = {"0": "a" * 64}
    return trials.run(args, lambda: inputs, measure), calls


@pytest.mark.parametrize("case", ["handler", "processes", "http", "emit"])
def test_live_replay_remeasures_and_offline_audit_recomputes_selection(tmp_path, monkeypatch, case):
    original, calls = make_run(tmp_path, monkeypatch, mode=case, busy=True)
    path = tmp_path / "first/report.json"
    result = trials.audit(json.loads(path.read_bytes()))
    skip = 3 if case == "emit" else 0
    assert calls[skip:skip + 2] == calls[skip + 2:skip + 4]
    assert result["selected"] == "trial" and result["excluded"] == 1 and result["pairs"] == 5
    if case != "emit":
        assert result["reference"]["wins"] == 5
    repeated, second = make_run(tmp_path, monkeypatch, mode=case, name="repeat", replay=path)
    assert second[skip:] == calls[skip + 2:] and repeated["replay"]["same_selection"]
    assert original["evidence_sha256"] != repeated["evidence_sha256"]
    original["result"]["selected"] = "base"
    with pytest.raises(ValueError, match="selection"):
        trials.audit(original)


@pytest.mark.parametrize("error", ["work", "order", "preflight", "sample", "nan", "too_few", "policy"])
def test_reject_invalid_series_even_with_new_digest(tmp_path, monkeypatch, error):
    data, _ = make_run(tmp_path, monkeypatch)
    item = data["attempts"][0]
    if error == "work":
        item["rows"]["trial"]["requests"] -= 1
    if error == "order":
        item["order"].reverse()
    if error == "preflight":
        item["preflight"][0] = 15
    if error == "sample":
        item["load"].pop()
    if error == "nan":
        item["rows"]["control"]["qps"] = float("nan")
    if error == "too_few":
        data["attempts"].pop()
    if error == "policy":
        data["plan"]["metrics"].reverse()
    with pytest.raises(ValueError):
        trials.evaluate(data["plan"], data["attempts"])


def test_unknown_load_excludes_whole_pair_and_stops_at_missing_sample(tmp_path, monkeypatch):
    data, _ = make_run(tmp_path, monkeypatch, busy=True)
    initial = data["attempts"][0]
    initial["load"][-1]["background_percent"] = None
    initial["rows"]["base"]["qps"] = 1e9
    assert trials.evaluate(data["plan"], data["attempts"]) == data["result"]
    with pytest.raises(ValueError, match="evidence"):
        trials.audit(data)


def test_a_report_without_a_policy_is_audited_by_the_worst_pair(tmp_path, monkeypatch):
    report, _ = make_run(tmp_path, monkeypatch)
    plan, attempts = report["plan"], report["attempts"]
    plan["pairs"] = 12
    for index in range(5, 12):
        attempts.append(dict(deepcopy(attempts[index % 5]), pair=index, order=trials.order("handler", index),
                             load=[dict(background_percent=5, case=arm) for arm in trials.order("handler", index)]))
    attempts[6]["rows"]["control"]["qps"] = 140
    assert trials.evaluate(plan, attempts)["selected"] == "trial"
    del plan["verdict_policy"]
    assert trials.evaluate(plan, attempts)["selected"] == "base"
    plan["verdict_policy"] = "best-pair"
    with pytest.raises(ValueError, match="verdict policy"):
        trials.evaluate(plan, attempts)


def test_noise_pair_direction_and_regression_veto(tmp_path, monkeypatch):
    report, _ = make_run(tmp_path, monkeypatch)
    plan, attempts = report["plan"], report["attempts"]
    attempts[-1]["rows"]["control"]["qps"] = 130
    assert trials.evaluate(plan, attempts)["selected"] == "base"
    attempts[-1]["rows"]["control"]["qps"] = 100
    for item in attempts[:2]:
        item["rows"]["trial"]["qps"] = 90
    assert trials.evaluate(plan, attempts)["selected"] == "base"
    for item in attempts:
        item["rows"]["trial"].update(qps=150, peak_rss_bytes=160)
    result = trials.evaluate(plan, attempts)
    assert result["selected"] == "base" and result["regressions"] == ["peak_rss_bytes"]


@pytest.mark.parametrize("case", ["http", "emit"])
def test_bad_output_stops_even_when_load_high(tmp_path, monkeypatch, case):
    report, _ = make_run(tmp_path, monkeypatch, mode=case, busy=True)
    row = report["attempts"][0]["rows"]["base"]
    if case == "emit":
        row["objects"]["0"] = "b" * 64
    else:
        row["clients"][0][3] = 1
    with pytest.raises(ValueError, match="differs"):
        trials.evaluate(report["plan"], report["attempts"])


@pytest.mark.parametrize("fault", ["percentile", "aggregate", "clock", "reference"])
def test_http_replay_checks_client_latency_and_work_before_scoring(tmp_path, monkeypatch, fault):
    report, _ = make_run(tmp_path, monkeypatch, mode="http")
    rows = report["attempts"][0]["rows"]
    if fault == "percentile":
        rows["trial"]["clients"][1][-2] = 5
    elif fault == "aggregate":
        rows["trial"]["p99_us_max"] = 3
    elif fault == "clock":
        rows["trial"]["wall_s"] = 1
        rows["trial"]["qps"] *= 10
    else:
        rows["reference"]["clients"][2][-1] = -1
    with pytest.raises(ValueError, match="HTTP"):
        trials.evaluate(report["plan"], report["attempts"])


def test_plan_cannot_choose_executable_or_change_work_on_replay(tmp_path, monkeypatch):
    make_run(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="input or policy"):
        make_run(tmp_path, monkeypatch, mode="processes", name="other", replay=tmp_path / "first/report.json")
    assert not (tmp_path / "other").exists()


def test_choose_respects_workload_boundaries_ties_and_unchanged_control(tmp_path, monkeypatch):
    data, _ = make_run(tmp_path, monkeypatch)
    other = deepcopy(data)
    with pytest.raises(ValueError, match="duplicate"):
        trials.choose([data, other])

    def decide():
        other["result"] = trials.evaluate(other["plan"], other["attempts"])
        other["evidence_sha256"] = trials.digest([other["plan"], other["attempts"]])
        return trials.choose([data, other])["selected_factor"]

    other["plan"]["arms"]["trial"] = "second"
    other["plan"]["factor"] = "alternate"
    assert decide() is None
    for item in other["attempts"]:
        item["rows"]["trial"]["qps"] += 5
    assert decide() == "alternate"
    other["plan"]["workers"] = 1
    with pytest.raises(ValueError, match="incompatible"):
        decide()
    other["plan"]["workers"] = 4
    other["plan"]["arms"]["control"] = "third"
    with pytest.raises(ValueError, match="incompatible"):
        decide()


def test_cold_gate_requires_correctness_load_and_both_budgets():
    identity = dict(backend="self", target="arm64-apple-darwin", python_ir_passes="default",
                    runtime_sha256="a" * 64, image_sha256="b" * 64, source="c" * 40,
                    multi_files=2, multi_frontend_action_cache_hits=0)
    costs = dict(schema="pcc.optimization_opportunities.v1",
                 stages=[dict(stage=i, identity=dict(identity), fallback_records=0, wall_ms=500000,
                              process_tree=dict(peak_tree_rss_bytes=100, max_tree_rss_bytes=200,
                                                interval_s=0.25),
                              evidence_sha256=dict(process_guard=str(i) * 64, samples="f" * 64))
                         for i in [1, 2]],
                 comparison=dict(images_match=True, missing_identity=[], different_settings=[],
                                 matching_artifacts=dict(pidx_sha256=2, pco_sha256=2)))
    loads = [dict(status="ok", preflight=[9, 10, 11], process_guard_sha256=str(i) * 64,
                  windows=[dict(case="before", background_percent=10),
                           dict(case=k, seconds=501, background_percent=20)])
             for i, k in enumerate(("stage1", "chain"), start=1)]
    assert trials.cold_gate(costs, loads)["target_met"]
    first, second = costs["stages"]
    retried = deepcopy(costs)
    retried["stages"][1]["worker_window"] = {"attempts": {"cancel": 1, "retire": 4}}
    with pytest.raises(ValueError, match="cancelled chained attempts"):
        trials.cold_gate(retried, loads)
    second["process_tree"]["peak_tree_rss_bytes"] = 101
    result = trials.cold_gate(costs, loads)
    assert result["eligible"] and not result["target_met"]
    assert result["stage2_minus_stage1_peak_tree_rss_bytes"] == 1
    second["process_tree"]["peak_tree_rss_bytes"] = 99
    assert trials.cold_gate(costs, loads)["target_met"]
    for key, value in [("peak_tree_rss_bytes", 0), ("peak_tree_rss_bytes", True),
                       ("max_tree_rss_bytes", 201), ("interval_s", 1.0)]:
        incomplete = deepcopy(costs)
        incomplete["stages"][1]["process_tree"][key] = value
        assert not trials.cold_gate(incomplete, loads)["eligible"]
    tree = first.pop("process_tree")
    first["identity"]["peak_tree_rss_bytes"] = 110
    assert not trials.cold_gate(costs, loads)["eligible"]
    first["process_tree"] = tree
    del first["identity"]["peak_tree_rss_bytes"]
    costs["comparison"]["different_settings"] = ["backend_jobs"]
    assert not trials.cold_gate(costs, loads)["target_met"]
    costs["comparison"]["different_settings"] = []
    costs["stages"][0]["wall_ms"] = 490000
    assert not trials.cold_gate(costs, loads)["target_met"]
    costs["stages"][0]["wall_ms"] = 501000
    assert not trials.cold_gate(costs, loads)["target_met"]
    costs["stages"][0]["wall_ms"] = 500000
    loads[1]["windows"][1]["background_percent"] = 21
    assert not trials.cold_gate(costs, loads)["eligible"]
    loads[1]["windows"][1]["background_percent"] = 10
    loads[1]["process_guard_sha256"] = loads[0]["process_guard_sha256"]
    assert not trials.cold_gate(costs, loads)["eligible"]
    costs["comparison"]["matching_artifacts"]["pco_sha256"] = 1
    with pytest.raises(ValueError, match="inconsistent"):
        trials.cold_gate(costs, loads)


@pytest.mark.parametrize("collector", [0, 1, False, 0.0, "0"])
def test_emit_preflights_inputs_and_exports_only_clean_triples(tmp_path, monkeypatch, collector):
    source = tmp_path / "unit.pidx"
    source.write_bytes(b"PCCIDXMOD1\n")
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps(dict(
        schema="pcc.stage2-object-inputs.v1", items=[dict(index=0, path=source.name, module_name="unit",
        target="arm64-apple-darwin", size_bytes=source.stat().st_size, sha256=trials.sha(source),
        expected_artifact_sha256="a" * 64)])))
    binaries = {arm: tmp_path / arm for arm in trials.ARMS}
    for arm, path in binaries.items():
        path.write_text("compiler" if arm != "trial" else "changed")
    args = argparse.Namespace(case="emit", workers=1, pairs=5, rounds=1, factor="emit",
                              output=tmp_path / "emit", inputs=inputs, replay=None, timeout=30, **binaries)
    monkeypatch.setattr(trials, "_quiet", lambda deadline: [11, 11, 11])
    monkeypatch.setattr(trials, "try_exclusive_file_lock", lambda path: contextlib.nullcontext(True))
    windows = iter([10, 10, 10, 21] + [10] * 15)
    monkeypatch.setattr(trials.host, "window", lambda *args: dict(background_percent=next(windows)))

    def emit(cmd, **kwargs):
        assert "--no-performance-lock" in cmd
        assert "--gc-backend" not in cmd
        path = type(tmp_path)(cmd[cmd.index("--output-dir") + 1])
        path.mkdir()
        item = dict(index=0, artifact_sha256="a" * 64, artifact_kind="PCO",
                    metrics=dict(cpu_s=1, instructions=1, max_rss_bytes=1))
        receipt = dict(status="COMPLETE", items=[item], gc_backend=collector, completed_count=1, selected_count=1,
                       elapsed_s=1 if path.name == "trial" else 2,
                       compiler_sha256=trials.sha(binaries[path.name]),
                       input_manifest_sha256=trials.sha(inputs), attempt=path.parent.name)
        (path / "manifest.json").write_text(json.dumps(receipt))

    monkeypatch.setattr(trials.subprocess, "run", emit)
    monkeypatch.setattr(trials.platform, "platform", lambda: "test")
    if type(collector) is not int or collector != 0:
        with pytest.raises(ValueError, match="invalid emit receipt"):
            trials._emit(args)
        assert not (args.output / "report.json").exists()
        return
    report = trials._emit(args)
    assert trials.audit(report)["excluded"] == 1
    runs = sorted((args.output / "runs").glob("*/manifest.json"))
    assert len(runs) == 15 and json.loads(runs[0].read_bytes())["attempt"] == "attempt-0002"
    source.write_bytes(b"changed")
    with pytest.raises(ValueError, match="invalid PIDX"):
        trials._emit(args)


def test_handler_rejects_modified_control_before_start(tmp_path, monkeypatch):
    monkeypatch.setattr(trials.perf, "HOME", tmp_path)
    monkeypatch.setattr(trials.perf, "smoke_cases", lambda program, binary, work: [([str(binary)], {})])
    for arm in trials.ARMS:
        root = trials.perf.arm_dir(arm)
        programs = root / "programs"
        programs.mkdir(parents=True)
        (programs / "asyncio_stats.py").write_bytes(trials.perf.ASYNCIO_PROGRAM.read_bytes())
        binary = root / "native_stats"
        binary.write_text(arm)
        source = dict(revision="base", files={"pcc/file.py": arm})
        build = dict(complete=True, revision="base", runtime_sha256="a" * 64,
                     runs=[dict(gc=0, code=0, program=p, argv=[]) for p in trials.perf.PROGRAMS],
                     programs={"native_stats": {"sha256": trials.sha(binary)}})
        (root / "source.json").write_text(json.dumps(source))
        (root / "build.json").write_text(json.dumps(build))
    args = argparse.Namespace(base="base", trial="trial", control="control", pairs=5,
                              timeout=5, rounds=1, factor="test")
    with pytest.raises(ValueError, match="unchanged control"):
        trials._handler(args)
    binary.write_text("substitution")
    with pytest.raises(ValueError, match="modified arm"):
        trials._handler(args)


def test_freeze_selects_expensive_inputs_and_binds_exact_objects(tmp_path):
    rows = []
    for i, cost in enumerate([1, 5, 5]):
        src = tmp_path / f"module_{i}.direct.pidx"
        out = tmp_path / f"module_{i}.direct.pco"
        src.write_bytes(b"PCCIDXMOD1\n" + str(i).encode())
        out.write_bytes(str(i).encode())
        rows.append(dict(index=i, module=str(i), backend_task_ms=cost,
                         pidx_bytes=src.stat().st_size, pidx_sha256=trials.sha(src),
                         pco_bytes=out.stat().st_size, pco_sha256=trials.sha(out)))
    identity = dict(backend="self", target="arm64-apple-darwin", python_ir_passes="default",
                    runtime_sha256="a" * 64, image_sha256="b" * 64, source="c" * 40,
                    multi_files=3, multi_frontend_action_cache_hits=0)
    stages = [dict(stage=i, identity=identity, fallback_records=0) for i in (1, 2)]
    stages[1].update(evidence_sha256=dict(worker_compiler="b" * 64, compiled_image="b" * 64),
                     chained_emission=dict(modules=rows))
    costs = tmp_path / "costs.json"
    costs.write_text(json.dumps(dict(schema="pcc.optimization_opportunities.v1", stages=stages,
        comparison=dict(images_match=True, missing_identity=[], matching_artifacts={"pidx_sha256": 3,
                                                                                   "pco_sha256": 3}))))
    result = trials.freeze_inputs(costs, tmp_path, tmp_path / "top", top=2)
    assert [r["index"] for r in result["items"]] == [1, 2]
    assert result["baseline_compiler_sha256"] == identity["image_sha256"]
    assert result["opportunities_sha256"] == trials.sha(costs)
    assert (tmp_path / "top" / src.name).read_bytes() == src.read_bytes()
    assert result["items"][1]["expected_artifact_sha256"] == trials.sha(out)
    chosen = trials.freeze_inputs(costs, tmp_path, tmp_path / "chosen", indices=[2, 0])
    assert [r["index"] for r in chosen["items"]] == [2, 0]
    with pytest.raises(ValueError, match="duplicate"):
        trials.freeze_inputs(costs, tmp_path, tmp_path / "bad", indices=[2, 2])
    out.write_bytes(b"x")
    with pytest.raises(ValueError, match="different native object"):
        trials.freeze_inputs(costs, tmp_path, tmp_path / "drift", top=2)
    assert not (tmp_path / "drift/inputs.json").exists()
    out.write_bytes(b"2")
    src.write_bytes(b"PCCIDXMOD1\nx")
    with pytest.raises(ValueError, match="different indexed input"):
        trials.freeze_inputs(costs, tmp_path, tmp_path / "different", top=2)
    assert not (tmp_path / "different/inputs.json").exists()
