"""Holdout and resource vetoes for the measured worker selection."""
import argparse
from contextlib import nullcontext
from copy import deepcopy
import json

import pytest

from scripts import pcc_optimization_trials as trials
from scripts.research import screen_codegen_trials as reader


pytestmark = pytest.mark.usefixtures("priced_idea")


def experiment(tmp_path, monkeypatch, *, case="pool", times=(80, 80, 80, 90),
               rss=(5,) * 4, tree=(9,) * 4):
    monkeypatch.setattr(trials, "_quiet", lambda _: [0, 0, 0])
    monkeypatch.setattr(trials, "try_exclusive_file_lock", lambda _: nullcontext(True))
    train, held = [[f"{k}{i}" for i in range(16)] for k in ("a", "b")]
    choices = dict(generation=dict(train=train, holdout=held))
    images = tmp_path / "images"
    compiler = images / "pcc1"
    guard = images / "stage2.compile-process" / "result.json"
    guard.parent.mkdir(parents=True)
    compiler.write_bytes(b"compiler")
    guard.write_bytes(b"guard")
    old, new = trials.sha(compiler), trials.digest("trial")
    for k in ("stage1", "stage2"):
        choices[k] = dict(log_sha256=trials.digest(k))
    stage = dict(modules=32, image_sha256=old, guard_sha256=trials.sha(guard))
    baseline = dict(schema="pcc.self_compile_pair.v1", stage1=stage, stage2=stage,
                    workers=dict(choices, matching_ir_counts=32))
    (tmp_path / "pair.json").write_text(json.dumps(baseline))
    monkeypatch.setattr(reader.frontend, "rank", lambda *args: choices)
    reports = []
    for i, names in enumerate((train[:1], train[:4], train, held)):
        args = argparse.Namespace(case=case, workers=6 if case == "pool" else 1, pairs=5,
                                  rounds=1, factor="factor", output=tmp_path / str(i),
                                  replay=None, timeout=60)
        arms = dict(base=old, control=old, trial=new)
        pidx = {name: trials.digest(name + ".pidx") for name in names}
        objects = {name: trials.digest(name + ".pco") for name in names}
        inputs = {str(compiler): old, str(guard): trials.sha(guard), "shared": "c" * 64}
        for k in names:
            inputs.update({k + ".pidx": pidx[k], k + ".pco": objects[k]})
        if case == "pool":
            arms = {k: dict(image=k, sha256=v, mode="with-pco" if k == "trial" else "1")
                    for k, v in arms.items()}
            plan = dict(arms=arms, inputs=inputs, modules=names, pidx=pidx,
                        objects=objects, rss_limit=100)
        else:
            plan = dict(arms=arms, inputs=inputs, objects=[[k, pidx[k], objects[k]] for k in names])

        def measure(arm, path):
            change = arm == "trial"
            ms = times[i] if change else 100 if arm == "base" else 102
            row = dict(elapsed_s=ms, cpu_s=128, instructions=128,
                       max_rss_bytes=rss[i] if change else 5, objects=plan["objects"])
            if case == "pool":
                count = len(names) * (1 if change else 2)
                window = dict(attempts={"retire": count}, capacity=dict(launches=count, width=6))
                row.update(window=window, pidx=pidx, direct=change, fallback_records=0,
                           tree_rss_bytes=tree[i] if change else 9)
            else:
                n = 2 * len(names)
                phase = dict(elapsed_s=ms / n, cpu_s=128 / n, instructions=128 // n,
                             max_rss_bytes=row["max_rss_bytes"])
                row["runs"] = [dict(module=k, pidx=pidx[k], pco=objects[k],
                                    direct=False, phases=[phase, phase]) for k in names]
            return row, {"background_percent": 2}

        reports.append(trials.run(args, lambda: plan, measure))
    return reports


@pytest.mark.parametrize("case", ["pool", "codegen"])
def test_only_a_confirmed_training_win_reaches_cold_validation(tmp_path, monkeypatch, case):
    reports = experiment(tmp_path, monkeypatch, case=case)
    answer = reader.decide(tmp_path, "generation", reports)
    assert answer["next_step"] == "cold_trial"
    assert answer["held_out_error_percentage_points"] == pytest.approx(10)
    assert answer == reader.decide(tmp_path, "generation", json.loads(json.dumps(reports)))
    (tmp_path / "images/pcc1").write_bytes(b"replacement")
    with pytest.raises(ValueError, match="original compiler"):
        reader.decide(tmp_path, "generation", reports)


@pytest.mark.parametrize("options", [
    dict(times=(80, 80, 99, 75)), dict(times=(80, 80, 75, 99)),
    dict(tree=(10, 9, 9, 9)), dict(times=(80, 104, 80, 80)),
])
def test_noise_or_a_regression_keeps_the_base(tmp_path, monkeypatch, options):
    reports = experiment(tmp_path, monkeypatch, **options)
    assert reader.decide(tmp_path, "generation", reports)["next_step"] == "keep_base"


@pytest.mark.parametrize("case", ["pool", "codegen"])
def test_individual_worker_peak_stays_visible_without_vetoing_a_win(tmp_path, monkeypatch, case):
    reports = experiment(tmp_path, monkeypatch, case=case, rss=(6,) * 4, tree=(8,) * 4)
    for report in reports:
        assert report["plan"]["memory_policy"] == "tree-rss-v1"
        result = trials.audit(report)
        assert result["metrics"]["max_rss_bytes"]["verdict"] == "loss"
        assert result["regressions"] == [] and result["selected"] == "trial"
        if case == "pool":
            assert result["metrics"]["tree_rss_bytes"]["verdict"] == "gain"
    assert reader.decide(tmp_path, "generation", reports)["next_step"] == "cold_trial"


def test_holdout_tree_growth_vetoes_a_smaller_worker(tmp_path, monkeypatch):
    reports = experiment(tmp_path, monkeypatch, rss=(4,) * 4, tree=(9, 9, 9, 10))
    result = trials.audit(reports[-1])
    assert result["metrics"]["max_rss_bytes"]["verdict"] == "gain"
    assert result["regressions"] == ["tree_rss_bytes"]
    assert reader.decide(tmp_path, "generation", reports)["next_step"] == "keep_base"


@pytest.mark.parametrize("policy", [None, "per-process"])
def test_old_trials_need_new_measurements_even_if_the_decision_would_match(tmp_path, monkeypatch, policy):
    reports = experiment(tmp_path, monkeypatch)
    old = reports[0]
    if policy is None:
        del old["plan"]["memory_policy"]
    else:
        old["plan"]["memory_policy"] = policy
    old["evidence_sha256"] = trials.digest([old["plan"], old["attempts"]])
    with pytest.raises(ValueError, match="remeasure"):
        reader.decide(tmp_path, "generation", reports)
    with pytest.raises(ValueError, match="remeasure"):
        trials.choose([old, reports[1]])


def test_rejects_training_reuse_or_a_different_policy(tmp_path, monkeypatch):
    reports = experiment(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="module order"):
        reader.decide(tmp_path, "generation", [*reports[:3], reports[2]])
    for field, error in (("factor", "different toolchain"), ("shared", "shared input")):
        changed = deepcopy(reports)
        row = changed[-1]
        target = row["plan"] if field == "factor" else row["plan"]["inputs"]
        target[field] = trials.digest("other")
        row["evidence_sha256"] = trials.digest([row["plan"], row["attempts"]])
        with pytest.raises(ValueError, match=error):
            reader.decide(tmp_path, "generation", changed)
    reports[0]["result"]["selected"] = "base"
    with pytest.raises(ValueError, match="selection differs"):
        reader.decide(tmp_path, "generation", reports)
