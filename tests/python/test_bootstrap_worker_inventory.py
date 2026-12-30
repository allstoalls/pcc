"""The worker number in a plan can differ from its module index."""
from copy import deepcopy

import pytest

from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest
from scripts import pcc_optimization_trials as trials
from scripts.research import index_bootstrap_workers as workers


def frozen(tmp_path, monkeypatch):
    images = tmp_path / "images"
    state = images / "pcc2.pcc-codegen-plan.state.42"
    objects = images / "pcc2.pcc-pco.42"
    for p in (state / "manifests", state / "results", state / "ast", objects):
        p.mkdir(parents=True)
    (state / "native_exports.json").write_bytes(b"exports")
    plan = ["pcc.frontend-codegen-plan.v2", str(images / "pcc1"), str(images / "pcc2"),
            "runtime", "profile", "link", str(objects), "2", "0", "2", "2", "pidx-pco-v1"]
    for task, index in enumerate((1, 0)):
        manifest = state / f"manifests/worker_{task}.manifest"
        result = state / f"results/worker_{task}.tsv"
        write_worker_manifest(str(manifest), str(result), str(objects),
                              str(state / "native_exports.json"), str(state / "ast"),
                              ["a.py", "b.py"], ["a", "b"], [index],
                              entry_module="a", sibling_inits=(), ir_scaffold_mode="on", verbose=False)
        plan.append(str(manifest))
        (state / f"ast/module_{index}.json").write_text("{}")
        sidecar = objects / f"module_{index}.direct.pidx"
        sidecar.write_bytes(b"pidx")
        sidecar.with_suffix(".pco").write_bytes(b"pco")
        result.write_text("\t".join(["OK", str(index), "ab"[index], "0", "0", "0", "code",
                                     "0", "1", "2", "PIDX", str(sidecar)]) + "\n")
    (images / "pcc2.pcc-codegen-plan").write_text("\n".join(plan) + "\n")
    identity = {}
    for stage in ("stage1", "stage2"):
        log = images / f"{stage}.compile-process/target.stderr"
        log.parent.mkdir()
        log.write_text(stage)
        identity[stage] = dict(log_sha256=trials.sha(log))
    selection = dict(train=["b"], holdout=["a"], other=[])
    choices = dict(identity, generation=selection, export_views=deepcopy(selection))
    monkeypatch.setattr(workers.frontend, "rank", lambda *args: choices)
    receipt = dict(schema="pcc.self_compile_pair.v1", inputs=dict(revision="local"),
                   stage1=dict(modules=2), stage2=dict(modules=2),
                   workers=dict(identity, matching_ir_counts=2))
    trials._save(tmp_path / "pair.json", receipt)
    return state, choices


def test_maps_nontrivial_task_order_without_reading_paths_from_a_choice(tmp_path, monkeypatch):
    state, choices = frozen(tmp_path, monkeypatch)
    report = workers.index(tmp_path)
    assert report["root"] == str(state)
    assert report["by_name"] == {"b": [1, "worker_0.manifest", 4, 3],
                                 "a": [0, "worker_1.manifest", 4, 3]}
    assert report["choices"] == trials.digest(choices)
    assert report["groups"]["generation"]["train"] == ["b"]


@pytest.mark.parametrize("fault", ["plan", "owner", "assignment", "missing", "cohort", "log"])
def test_changed_inventory_cannot_select_workers(tmp_path, monkeypatch, fault):
    state, choices = frozen(tmp_path, monkeypatch)
    if fault == "plan":
        path = state.parent / "pcc2.pcc-codegen-plan"
        path.write_text(path.read_text().replace("worker_1.manifest", "worker_0.manifest"))
    elif fault == "owner":
        path = state / "manifests/worker_1.manifest"
        path.write_text(path.read_text().replace("worker_1.tsv", "worker_0.tsv"))
    elif fault == "assignment":
        path = state / "results/worker_1.tsv"
        path.write_text(path.read_text().replace("\ta\t", "\tb\t"))
    elif fault == "missing":
        (state.parent / "pcc2.pcc-pco.42/module_1.direct.pco").write_bytes(b"")
    elif fault == "cohort":
        choices["export_views"]["holdout"] = ["b"]
    else:
        choices["stage1"] = dict(log_sha256="0" * 64)
    with pytest.raises(ValueError, match="manifest order|wrong result|module|missing|worker logs"):
        workers.index(tmp_path)
