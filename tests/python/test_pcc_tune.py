"""A campaign starts with no proposals and follows real measured identities."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from scripts import pcc_tune as tune


REGISTRY = {"g": ["core.first", "core.second"]}
DIGEST = "d" * 64


def survey(times=(25, 50), reference=10, revision="a" * 40):
    rows = []
    for name, value in zip(REGISTRY["g"], times, strict=True):
        for n in (64, 256, 1024):
            rates = dict(pcc0=value, cpython=reference)
            rows.append(dict(feature=name, count=n, checksum=1,
                             samples_ns={k: [v*n]*3 for k, v in rates.items()},
                             checksums={k: [1]*4 for k in rates}, ns_per_iteration=rates,
                             relative_time=dict(pcc0=value/reference)))
    return dict(schema="pcc.python-feature-costs.v1", revision=revision, platform="darwin",
                host="host", python="3.15.3", settings=dict(size=64, batches=1, repeats=3),
                inputs=dict(source="a" * 64, machine="arm64", suite=DIGEST, cpython=DIGEST,
                            runtime=DIGEST, drivers=dict(pcc0=DIGEST)),
                groups=dict(g=dict(compile=dict(pcc0=dict(command=["driver", "--backend=self", "--no-cache"],
                                                           elapsed_ns=1, libraries=[])),
                                   inputs={"driver": DIGEST}, results=rows)))


def panel(*args, **kwargs):
    report = survey(*args, **kwargs)
    return dict(revision=report["revision"], identity=tune.identity(report),
                measurements=tune.observations(report, REGISTRY))


def test_rank_without_a_queue_and_preserve_previous_decisions():
    data = panel()["measurements"]
    assert [x["feature"] for x in tune.rank(data, {})] == ["core.second", "core.first"]
    record = dict(status="rejected", reason="did not help", reopen_when="new samples",
                  paths=["pcc/runtime/py/py_obj.py"], attempts=[dict(
                      workload="core.second, n=1024", evidence="e", verdict="loss")])
    ledger = tune.memory({"already": record})
    # The rejected idea stays closed. The operation still costs the most.
    first, last = tune.rank(data, ledger)
    assert first["feature"] == "core.second" and first["action"] == "profile"
    assert first["prior"][0]["reopen"] == "new samples" and first["weight"] == first["excess"] / 2
    assert last["feature"] == "core.first" and not last["prior"]
    assert tune.rank(data, ledger, {"core.second"})[0]["action"] == "recheck"
    assert not tune.rank(panel((10, 8))["measurements"], {})


def idea(status, *attempts, **fields):
    return dict(status=status, paths=["pcc/x.py"], attempts=[
        dict(workload=f"{name}, n=1024", evidence="e", verdict=verdict) for name, verdict in attempts], **fields)


@pytest.mark.parametrize("record,action,weight", [
    (idea("open", next="Measure core.second on a quiet host"), "resume", 40),
    (idea("open", ("core.second", "ineligible"), next="Repeat it"), "resume", 40),
    (idea("open", ("core.second", "inconclusive"), next="Take more pairs"), "resume", 20),
    (idea("adopted", ("core.second", "ineligible"), ("core.second", "gain")), "profile", 20),
    (idea("rejected", ("core.second", "loss"), reason="slower", reopen_when="calls get cheaper"), "profile", 20),
])
def test_a_slow_operation_comes_up_again_however_its_last_idea_ended(record, action, weight):
    data = panel((11, 50))["measurements"]
    first = tune.queued(tune.rank(data, tune.memory({"earlier": record})))[0]
    assert (first["feature"], first["action"], first["weight"]) == ("core.second", action, weight)


def test_every_measured_idea_moves_an_operation_back_in_the_queue():
    data = panel((30, 50))["measurements"]
    records = {f"try-{i}": idea("adopted", ("core.second", "gain")) for i in range(2)}
    ranking = tune.rank(data, tune.memory(records))
    assert [(r["feature"], r["weight"]) for r in ranking] == [("core.first", 20), ("core.second", 10)]
    assert [p["idea"] for p in ranking[1]["prior"]] == ["try-0", "try-1"]


def test_a_module_path_is_not_an_operation():
    record = idea("open", ("pcc.frontends.python.codegen.layer1", "gain"), next="See core.first.")
    assert list(tune.memory({"scan": record})) == ["core.first"]


@pytest.mark.parametrize("defect", ["checksum", "median", "failure", "absent"])
def test_bad_measurements_never_enter_discovery(defect):
    data = survey()
    rows = data["groups"]["g"]["results"]
    if defect == "checksum":
        rows[0]["checksums"]["pcc0"][2] = 0
    elif defect == "median":
        rows[-1]["ns_per_iteration"]["pcc0"] += 3
    elif defect == "failure":
        data["failure"] = {"group": "g"}
    else:
        rows.pop()
    with pytest.raises(ValueError):
        tune.observations(data, REGISTRY)


def test_compare_against_both_the_first_and_previous_versions():
    first, previous, now = panel(), panel((15, 30)), panel((20, 30))
    assert tune.changes(first, now)["equal_iteration_pct"] == pytest.approx(-100/3)
    alerts = [r["feature"] for r in tune.changes(previous, now)["rows"] if r["investigate"]]
    assert alerts == ["core.first"]
    for key in ("suite", "host", "settings", "cpython", "machine"):
        changed = deepcopy(now)
        changed["identity"][key] = "different"
        with pytest.raises(ValueError, match="different"):
            tune.changes(first, changed)
    now["measurements"]["core.first"]["answers"][0] += 1
    with pytest.raises(ValueError, match="answer"):
        tune.changes(first, now)
    del now["measurements"]["core.first"]
    with pytest.raises(ValueError, match="membership"):
        tune.changes(first, now)


def test_host_drift_and_noisy_series_do_not_raise_regressions():
    first = panel()
    assert not any(x["investigate"] for x in tune.changes(first, panel((50, 100), 20))["rows"])
    noisy = panel((30, 50))
    noisy["measurements"]["core.first"]["spread"] = .3
    assert not any(x["investigate"] for x in tune.changes(first, noisy)["rows"])


def test_each_sample_has_one_owner_per_view():
    data = panel()["measurements"]
    profiles = {"core.first": {"loop;py_func_call;py_func_call;py_dict_get": 10,
                               "loop;py_func_call": 15},
                "core.second": {"other;py_dict_get": 30, "other;pcc_gc_new": 20}}
    result = tune.shared_costs(data, profiles)
    for view in result.values():
        assert sum(row["ceiling_ns"] for row in view) == pytest.approx(75)
        assert view[0]["operations"] == 2
        assert view[0]["ceiling_ns"] == pytest.approx(40)
    assert result["families"][0]["owner"] == "mapping"
    assert result["symbols"][0]["contributors"]["core.second"]["remaining_ratio"] == pytest.approx(2)
    with pytest.raises(ValueError):
        tune.shared_costs(data, {"core.first": {"bad": -3}})


def test_a_sampled_share_becomes_the_ceiling_of_a_record(monkeypatch, capsys):
    from scripts import pcc_candidates

    data = panel()
    data["identity"]["settings"] = dict(size=64)
    data["shared"] = tune.shared_costs(data["measurements"], {"core.second": {"loop;py_dict_get": 45, "loop;other": 5}})
    monkeypatch.setattr(tune, "_read", lambda _: data)
    args = ["ceiling", "survey", "--feature", "core.second", "--evidence", "https://example.org/sample"]
    tune.main([*args, "--owner", "py_dict_get", "--removable", "50"])
    record = json.loads(capsys.readouterr().out)
    assert pcc_candidates._ceiling(record) == 45 and record["workload"].startswith("core.second, n=1024")
    with pytest.raises(SystemExit) as small:
        tune.main([*args, "--owner", "mapping", "--removable", "11"])
    assert small.value.code == 2 and "at most 9.90%" in capsys.readouterr().err
    with pytest.raises(ValueError, match="no sample"):
        tune.main([*args, "--owner", "py_str_find"])


def test_offline_review_detects_a_changed_report(tmp_path, monkeypatch):
    report = survey()
    monkeypatch.setattr(tune.costs, "groups", lambda: REGISTRY)
    data = dict(panel(), schema=tune.SCHEMA, report=tune.trials.digest(report))
    data["digest"] = tune.trials.digest(data)
    (tmp_path/"survey.json").write_text(json.dumps(data))
    (tmp_path/"costs.json").write_text(json.dumps(report))
    assert tune._read(tmp_path)["measurements"] == panel()["measurements"]
    report["revision"] = "b"*40
    (tmp_path/"costs.json").write_text(json.dumps(report))
    with pytest.raises(ValueError, match="observations"):
        tune._read(tmp_path)


def test_scan_from_empty_ledger_then_detect_drift(tmp_path, monkeypatch):
    from argparse import Namespace

    data = iter([survey(), survey((10, 70), revision="b"*40), survey((10, 65), revision="c"*40)])
    records = {}

    def collect(root, archive, folder, groups, batches, repeats):
        report = next(data)
        (folder/"costs.json").write_text(json.dumps(report))
        return report

    def git(*args):
        return "pcc/x.py" if args[0] == "diff" else "new" if args[0] == "log" else ""

    monkeypatch.setattr(tune.costs, "groups", lambda: REGISTRY)
    monkeypatch.setattr(tune.tune_survey, "survey", collect)
    monkeypatch.setattr(tune.tune_survey, "git", git)
    monkeypatch.setattr(tune.candidates, "load", lambda: records)
    monkeypatch.setattr(tune, "performance_lock_path", lambda _: tmp_path/"lock")
    args = Namespace(root=tmp_path, archive=tmp_path, out=tmp_path/"first", previous=None, initial=None,
                     group=["g"], batches=1, repeats=3, profiles=0)
    tune.scan(args)
    assert tune._read(args.out)["next"] == "core.second"
    records["tried"] = dict(status="open", next="Check core.second again", paths=["pcc/x.py"], attempts=[])
    args.previous = args.initial = args.out
    args.out = tmp_path/"second"
    tune.scan(args)
    report = tune._read(args.out)
    assert report["next"] is None
    assert report["previous"]["rows"][0]["investigate"]
    assert report["previous"]["related_ideas"] == ["tried"]
    assert report["previous"]["commits"] == ["new"]
    args.previous, args.out = args.out, tmp_path/"third"
    tune.scan(args)
    report = tune._read(args.out)
    assert report["previous"]["start"] == "b"*40
    assert report["cumulative"]["start"] == "a"*40
    assert not any(x["investigate"] for x in report["previous"]["rows"])
    assert report["cumulative"]["rows"][0]["investigate"]
    (tmp_path/".pcc-feature-timing-paused.json").write_text("{}")
    with pytest.raises(ValueError, match="paused"):
        tune.scan(args)


def trial(trial_ns=70, *, base_ns=100, control_ns=101, small_ns=None):
    from benchmarks.python import feature_trials

    target = "core.builtin.input"
    orders = [tune.trials.order("python-features", i) for i in range(-1, 5)]
    values = [dict(feature=target, count=n, answer=n,
                   ns=dict(cpython=10, base=base_ns, control=control_ns,
                           trial=small_ns if n == 64 and small_ns is not None else trial_ns))
              for n in (64, 256, 1024)]
    attempts = [dict(pair=i-1, order=order, values=deepcopy(values),
                     preflight=[1, 2, 3] if i else [], load=dict(background_percent=5))
                for i, order in enumerate(orders)]
    rows = [tune.tune_trials._sample(item, {(target, n) for n in (64, 256, 1024)}) for item in attempts]
    return dict(schema="pcc.python-feature-pairs.v1", driver="pcc0", target=target,
                group="builtin_streams", size=64, pairs=5, batches=1, features=[target], orders=orders,
                builds={arm: dict(command=["--backend=self", "--no-cache"], libraries=[])
                        for arm in feature_trials.ARMS},
                revisions=dict(base="a"*40, control="a"*40, trial="b"*40),
                commands={arm: [arm] for arm in feature_trials.ARMS},
                inputs=dict(base=DIGEST, control=DIGEST, trial="c"*64),
                attempts=attempts, results=feature_trials.score(rows, 1))


@pytest.mark.parametrize("elapsed,passed", [(90001, False), (90000, True), (87580, True)])
def test_default_target_includes_exactly_ten_percent(elapsed, passed):
    data = trial(elapsed, base_ns=100000, control_ns=101000)
    result = tune.tune_trials.verdict(data, data["target"])
    assert result["threshold"] == 10
    assert result["primary"]["verdict"] == "gain"
    assert result["passed"] is passed


def test_target_still_requires_a_resolved_gain_and_no_other_loss():
    noisy = trial(88, control_ns=115)
    result = tune.tune_trials.verdict(noisy, noisy["target"])
    assert result["primary"]["verdict"] == "inconclusive" and not result["passed"]
    regression = trial(88, small_ns=115)
    result = tune.tune_trials.verdict(regression, regression["target"])
    assert result["losses"] == [(regression["target"], 64)] and not result["passed"]


def test_separate_score_and_admission_replay():
    data = trial()
    busy = deepcopy(data["attempts"][1])
    busy["load"]["background_percent"] = 50
    data["attempts"].insert(1, busy)
    result = tune.tune_trials.verdict(data, data["target"])
    assert result["passed"] and result["primary"]["wins"] == 5
    assert not tune.tune_trials.verdict(data, data["target"], 40)["passed"]
    attempt = tune.tune_trials.attempt(data, data["target"], result, DIGEST)
    assert attempt["after"] < attempt["before"] and DIGEST in attempt["note"]


def paired_report(elapsed, *, pairs=5, rechecks=None, features=("core.builtin.input", "core.builtin.open")):
    """A completed trial of several operations, elapsed(name, size, arm, pair) is each launch's time."""
    from benchmarks.python import feature_trials
    from scripts import paired_verdict

    sizes = (64, 256, 1024)
    orders = [tune.trials.order("python-features", i) for i in range(-1, pairs)]
    attempts = [dict(pair=i, order=order, preflight=[1, 2, 3] if i >= 0 else [], load=dict(background_percent=5),
                     values=[dict(feature=name, count=n, answer=n,
                                  ns=dict(cpython=10, **{arm: elapsed(name, n, arm, i) for arm in feature_trials.ARMS}))
                             for name in features for n in sizes])
                for i, order in enumerate(orders, -1)]
    report = dict(schema="pcc.python-feature-pairs.v1", driver="pcc0", target=None if rechecks else features[0],
                  group="builtin_streams", size=64, pairs=pairs, batches=1, features=list(features), orders=orders,
                  builds={arm: dict(command=["driver", "--backend=self", "--no-cache"], libraries=[])
                          for arm in feature_trials.ARMS},
                  revisions=dict(base="a"*40, control="a"*40, trial="b"*40),
                  commands=dict(cpython=["driver"], **{arm: [arm] for arm in feature_trials.ARMS}),
                  inputs=dict(base=DIGEST, control=DIGEST, trial="c"*64, driver=DIGEST,
                              **{f"/{arm}/runtime/libpy_runtime_pcc_py.a": DIGEST for arm in feature_trials.ARMS}),
                  attempts=attempts, rechecks=rechecks, verdict_policy=paired_verdict.POLICY)
    return grade(report)


def grade(report):
    from benchmarks.python import feature_trials
    from scripts import paired_verdict

    keys = {(name, n) for name in report["features"] for n in (64, 256, 1024)}
    rows = [tune.tune_trials._sample(item, keys) for item in report["attempts"]]
    report["results"] = feature_trials.score(rows, 1, paired_verdict.policy_of(report))
    return report


def test_a_sealed_report_keeps_the_rules_it_was_decided_by():
    def elapsed(name, size, arm, pair):
        return 850 if arm == "trial" else 1300 if arm == "control" and pair == 3 else 1000 + pair

    target = "core.builtin.input"
    report = paired_report(elapsed, pairs=12)
    assert tune.tune_trials.verdict(report, target)["passed"]
    # The same observations, sealed before the policy had a name.
    del report["verdict_policy"]
    with pytest.raises(ValueError, match="verdicts differ"):
        tune.tune_trials.verdict(report, target)
    result = tune.tune_trials.verdict(grade(report), target)
    assert result["primary"]["verdict"] == "inconclusive" and not result["passed"]


def suspicious(name, size, arm, pair):
    """The target gains 30%. One size of its neighbour was slower in this run."""
    if arm != "trial":
        return 1000 + pair % 3
    return 700 if name == "core.builtin.input" else 1050 if size == 256 else 1001


def test_a_suspected_loss_blocks_until_fresh_pairs_fail_to_repeat_it():
    target, other = "core.builtin.input", "core.builtin.open"
    report = paired_report(suspicious)
    result = tune.tune_trials.verdict(report, target)
    assert result["losses"] == [(other, 256)] and not result["passed"]
    link = tune.trials.digest(report)

    def recheck(elapsed, **options):
        return paired_report(elapsed, **(dict(pairs=10, rechecks=link, features=(other,)) | options))

    fresh = recheck(lambda name, size, arm, pair: 1000 + pair % 4)
    result = tune.tune_trials.verdict(report, target, recheck=fresh)
    assert result["passed"] and not result["losses"] and result["cleared_losses"] == [(other, 256)]
    assert "core.builtin.open at n=256 did not repeat" in tune.tune_trials.attempt(report, target, result, DIGEST)["note"]
    assert not tune.tune_trials.cumulative([report], [fresh])["regressions"]
    # A loss that repeats stands, and so does one that the recheck was too noisy to see.
    for elapsed in (suspicious, lambda name, size, arm, pair: 1000 + 40 * (pair % 4) * (arm == "control")):
        result = tune.tune_trials.verdict(report, target, recheck=recheck(elapsed))
        assert result["losses"] == [(other, 256)] and not result["passed"]


@pytest.mark.parametrize("fault,message", [
    ("link", "another report"), ("pairs", "twice the pairs"), ("arms", "same arms"), ("feature", "misses")])
def test_a_recheck_is_declared_for_its_report_before_it_runs(fault, message):
    report = paired_report(suspicious)
    options = dict(pairs=10, rechecks=tune.trials.digest(report), features=("core.builtin.open",))
    if fault == "link":
        options["rechecks"] = DIGEST
    elif fault == "pairs":
        options["pairs"] = 9
    elif fault == "feature":
        options["features"] = ("core.builtin.input",)
    fresh = paired_report(lambda *_: 1000, **options)
    if fault == "arms":
        fresh["revisions"]["trial"] = "d"*40
    with pytest.raises(ValueError, match=message):
        tune.tune_trials.verdict(report, "core.builtin.input", recheck=fresh)


@pytest.mark.parametrize("fault", ["answer", "order", "outcome", "input", "warmup", "control", "host", "subset"])
def test_never_use_admitted_outcome_without_its_evidence(fault):
    data = trial()
    if fault == "answer":
        data["attempts"][1]["values"][0]["answer"] = 5
    elif fault == "order":
        data["attempts"][1]["order"] = data["orders"][2]
    elif fault == "outcome":
        data["results"][-1]["comparison"]["change_pct"] = -90
    elif fault == "input":
        data["revisions"]["trial"] = data["revisions"]["base"]
    elif fault == "warmup":
        data["attempts"].pop(0)
    elif fault == "control":
        data["inputs"]["control"] = "a"*64
    elif fault == "host":
        data["attempts"][1]["preflight"][0] = 15
    else:
        data["attempts"].pop()
    with pytest.raises(ValueError):
        tune.tune_trials.verdict(data, data["target"])


def test_arm_names_stay_under_perf_home():
    with pytest.raises(ValueError, match="arm name"):
        tune.tune_survey.freeze("../invalid")


def test_cli_reads_measurements_without_launching_saved_commands(tmp_path, capsys):
    data = trial(90)
    path = tmp_path / "report.json"
    path.write_text(json.dumps(data))
    tune.main(["verify", str(path), "--target", data["target"]])
    assert json.loads(capsys.readouterr().out)["passed"] is True
    with pytest.raises(SystemExit) as done:
        tune.main(["--help"])
    assert done.value.code == 0
    assert "10%" in capsys.readouterr().out


def test_localization_needs_a_sampled_changed_function():
    diff = """+++ b/pcc/runtime/py/py_obj.py
@@ -40 +41 @@ def py_obj_call(left, right):
@@ -52 +53 @@ def _finalize(item):
+def cold():
+++ b/pcc/other.py
@@ -31 +30 @@ def untouched():
"""
    frames = {"program;___pccmod_f9c00_py_obj_call.slow.3;_user_py_obj__finalize": 12}
    assert tune.touched_functions(diff, frames) == [
        dict(path="pcc/runtime/py/py_obj.py", function="_finalize"),
        dict(path="pcc/runtime/py/py_obj.py", function="py_obj_call"),
    ]
    assert not tune.touched_functions(diff, {"_user_py_obj_unused": 3})


def test_campaign_replays_the_same_revision_and_preserves_a_failed_scan(tmp_path, monkeypatch):
    revisions = ["a"*40]
    monkeypatch.setattr(tune.costs, "groups", lambda: REGISTRY)
    monkeypatch.setattr(tune.tune_survey, "git",
                        lambda *args: revisions[0] if args[0] == "rev-parse" else "")
    monkeypatch.setattr(tune, "performance_lock_path", lambda _: tmp_path/"lock")
    monkeypatch.setattr(tune.candidates, "load", lambda: {})
    calls = []

    def collect(root, archive, out, *args):
        calls.append(out)
        if revisions[0].startswith("c"):
            raise ValueError("changed inputs")
        data = survey(revision=revisions[0])
        (out/"costs.json").write_text(json.dumps(data))
        return data

    monkeypatch.setattr(tune.tune_survey, "survey", collect)
    args = ["advance", "--campaign", str(tmp_path), "--archive", "runtime.a", "--profiles", "0"]
    tune.main(args)
    tune.main(args)
    assert len(calls) == 1
    revisions[0] = "b"*40
    tune.main(args)
    assert len(calls) == 2 and len(json.loads((tmp_path/"history.json").read_text())) == 2
    revisions[0] = "c"*40
    with pytest.raises(ValueError, match="changed inputs"):
        tune.main(args)
    assert len(json.loads((tmp_path/"history.json").read_text())) == 2
    (calls[0]/"survey.json").write_text("{}")
    with pytest.raises(ValueError, match="campaign survey changed"):
        tune.main(args)


def test_cumulative_requires_the_same_end_points_for_distinct_workloads(monkeypatch):
    first = trial()
    first["inputs"].update({f"/{name}/runtime/libpy_runtime_pcc_py.a": DIGEST
                            for name in tune.tune_trials.runner.ARMS})
    first["commands"]["cpython"] = ["driver"]
    first["inputs"]["driver"] = DIGEST
    for build in first["builds"].values():
        build["command"].insert(0, "driver")
    second = json.loads(json.dumps(first).replace("core.builtin.input", "core.builtin.open"))
    monkeypatch.setattr(tune.costs, "groups", lambda: {"builtin_streams": ["core.builtin.input", "core.builtin.open"]})
    summary = tune.tune_trials.cumulative([first, second])
    assert summary["change_pct"] == pytest.approx(-30)
    assert len(summary["rows"]) == 2 and not summary["regressions"]
    with pytest.raises(ValueError, match="duplicate"):
        tune.tune_trials.cumulative([first, first])
    second["revisions"]["trial"] = "d"*40
    with pytest.raises(ValueError, match="mixed"):
        tune.tune_trials.cumulative([first, second])


@pytest.mark.parametrize("system", ("darwin", "linux"))
def test_profile_uses_the_verified_image_and_matches_profiling_answers(tmp_path, monkeypatch, system):
    from scripts import linux_program, pcc_profile, pcc_flamegraph

    folder = tmp_path / "g"
    image = folder / "pcc0/program"
    source = folder / "src/run.py"
    for path in (image, source):
        path.parent.mkdir(parents=True)
        path.write_text(str(path))
    report = survey()
    report["groups"]["g"]["inputs"].update({str(path): tune.trials.sha(path) for path in (source, image)})
    expected = "core.first 64 42 100\ncore.first 256 77 130\ncore.first 1024 111 141"
    answer = [expected]

    def invoke(command, env, directory, timeout):
        if "sample" not in command:
            return expected, 100
        # The Linux sampler runs as a command in front of the same program.
        assert command[-4:-2] == [str(image), "64"] and command[-1] == "core.first"
        raw = directory / "startup.sample"
        assert str(raw) in command
        raw.write_text(json.dumps(dict(schema=linux_program.SAMPLES, pid=1, period_ns=1, clock_ns=3, samples=3,
                                       other_processes=0)) + "\na1;b1 3\n")
        return answer[0], 100

    monkeypatch.setattr(tune.tune_survey.sys, "platform", system)
    monkeypatch.setattr(tune.costs, "invoke", invoke)
    monkeypatch.setattr(linux_program, "read_functions", lambda path: [(0xa0, 0xb0, "main"), (0xb0, 0xc0, "fn")])

    def sample(binary, directory, env, timeout, *, arguments):
        assert binary == image and arguments[2] == "core.first"
        raw = directory / "startup.sample"
        raw.write_text("data")
        return 1, (answer[0], ""), raw

    monkeypatch.setattr(pcc_profile, "_capture_launch", sample)
    monkeypatch.setattr(pcc_profile, "_process_load", lambda *a, **kw: 123)
    monkeypatch.setattr(pcc_profile, "_text_vmaddr", lambda _: 100)
    monkeypatch.setattr(pcc_profile, "_symbols", lambda _: [(100, "fn")])
    monkeypatch.setattr(pcc_flamegraph, "_fold", lambda *a: {"main;fn": 3})
    row = panel()["measurements"]["core.first"]
    receipt, profile = tune.tune_survey.profile(report, tmp_path, row, tmp_path/"first")
    assert receipt["image"] == tune.trials.sha(image)
    assert profile == {"main;fn": 3}
    answer[0] = expected.replace("42", "24")
    with pytest.raises(ValueError, match="output"):
        tune.tune_survey.profile(report, tmp_path, row, tmp_path/"second")
    image.write_text("replacement")
    with pytest.raises(ValueError, match="program"):
        tune.tune_survey.profile(report, tmp_path, row, tmp_path/"third")


def test_scan_asks_for_a_sampler_before_it_measures(tmp_path, monkeypatch):
    survey_module = tune.tune_survey
    monkeypatch.setattr(survey_module, "survey", lambda *a: pytest.fail("measured first"))
    args = SimpleNamespace(out=tmp_path / "out", root=tmp_path, archive=tmp_path, previous=None, initial=None,
                           group=["g"], batches=1, repeats=3, profiles=1)
    monkeypatch.setattr(survey_module.sys, "platform", "win32")
    with pytest.raises(ValueError, match="sampling needs macOS or Linux on x86-64"):
        tune.scan(args)

    def refuse(*a):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(survey_module.sys, "platform", "linux")
    monkeypatch.setattr(survey_module.platform, "machine", lambda: "x86_64")
    monkeypatch.setattr(survey_module.linux_program.events, "open_event", refuse)
    with pytest.raises(ValueError, match="perf_event_paranoid"):
        tune.scan(args)
    assert not args.out.exists()


def test_seal_binds_runtime_to_frozen_source(tmp_path, monkeypatch):
    from scripts import pcc_perf
    from pcc.frontends.python import owned_runtime_build

    monkeypatch.setattr(pcc_perf, "HOME", tmp_path)
    runtime = tmp_path / "lib.a"
    for ending in ("", ".provenance.json", ".capi_syms"):
        (tmp_path/("lib.a" + ending)).write_bytes(ending.encode())

    def seal(name):
        arm = pcc_perf.arm_dir(name)
        (arm/"source").mkdir(parents=True)
        (arm/"source.json").write_text(json.dumps(dict(revision="d"*40)))
        return arm

    checked = []

    def verify(root, host, *, explicit_archive):
        checked.append((root, explicit_archive))

    monkeypatch.setattr(pcc_perf, "seal", seal)
    monkeypatch.setattr(owned_runtime_build, "ensure_target_runtime", verify)
    monkeypatch.setattr(tune.tune_survey.instructions, "source_matches", lambda *a: True)
    arm = tune.tune_survey.freeze("base", runtime)
    assert checked == [(str(arm/"source/pcc/runtime"), str(arm/"runtime/libpy_runtime_pcc_py.a"))]
    assert (arm/"revision").read_text().strip() == "d"*40
    other = tune.tune_survey.freeze("copy", arm / "runtime/libpy_runtime_pcc_py.a")
    assert (other / "step-origin").read_text().strip() == str(arm.resolve())
    with pytest.raises(ValueError, match="new arm"):
        tune.tune_survey.freeze("base", runtime)


def test_builds_embed_the_same_path_without_reusing_outputs(monkeypatch, tmp_path):
    from types import SimpleNamespace

    def build(command, *, cwd, env, **kwargs):
        assert str(cwd) == env["PYTHONPATH"]
        result = cwd / "new.a"
        assert not result.exists()
        result.write_text(str(cwd))
        if (cwd / "fail").exists():
            raise RuntimeError("interrupted")
        return SimpleNamespace(stdout=str(result))

    monkeypatch.setattr(tune.tune_survey.subprocess, "run", build)
    for name in ("base", "control", "failed"):
        arm = tmp_path / name
        (arm / "source").mkdir(parents=True)
        if name == "failed":
            (arm / "source/fail").touch()
            with pytest.raises(RuntimeError):
                tune.tune_survey._build(arm)
            assert (arm / "source/fail").is_file()
        else:
            assert tune.tune_survey._build(arm).read_text() == str(tmp_path / ".feature-build")
    assert not (tmp_path / "base/source/new.a").samefile(tmp_path / "control/source/new.a")


def test_incremental_arms_copy_only_revalidated_steps(tmp_path):
    from benchmarks.python.feature_trials import check_independent_steps

    folder = "source/pcc/runtime/build_owned/test/threads/libpy_runtime_pcc_py.a.objects"
    base, first, second = (tmp_path / name for name in ("base", "first", "second"))
    (base / folder).mkdir(parents=True)
    for name in ("a.o", "a.opt.ll", "a.ll", "a.ir.step.json", "a.o.provenance.json", "stale.a"):
        (base / folder / name).write_text(name)
    tune.tune_survey._seed_steps(first, base)
    tune.tune_survey._seed_steps(second, first)
    assert sorted(p.name for p in (first / folder).iterdir()) == ["a.ir.step.json", "a.ll", "a.o", "a.opt.ll"]
    (first / folder / "a.o").write_bytes(b"changed")
    assert (base / folder / "a.o").read_text() == (second / folder / "a.o").read_text() == "a.o"
    check_independent_steps(dict(base=second, control=tmp_path / "independent"))
    for other in (base, first):
        with pytest.raises(ValueError, match="share a runtime step origin"):
            check_independent_steps(dict(base=second, control=other))
    with pytest.raises(ValueError, match="invalid arm"):
        tune.tune_survey.freeze("trial", reuse_steps="../base")
