"""Check the connection between a self-build receipt and ordinary workloads."""
import json

import pytest

from benchmarks.python import self_hosted as workloads
from scripts import pcc_optimization_trials as trials


def pair_for(tmp_path, monkeypatch):
    pair = tmp_path / "pair-1"
    (pair / "images").mkdir(parents=True)
    compiler = pair / "images/pcc1"
    compiler.write_bytes(b"native")
    (tmp_path / "source").mkdir()
    (tmp_path / "source/main.py").write_bytes(b"source")
    (tmp_path / "runtime").mkdir()
    for suffix in ("", ".provenance.json", ".capi_syms"):
        (tmp_path / "runtime" / (workloads.bootstrap.RUNTIME + suffix)).write_bytes(b"runtime")
    inputs = dict(revision="a" * 40, **workloads.bootstrap._inputs(tmp_path))
    trials._save(tmp_path / "inputs.json", inputs)
    stage = dict(image_sha256=trials.sha(compiler), modules=1)
    counters = dict(fallback_records=dict(stage1=0, stage2=0))
    trials._save(pair / "pair.json", dict(schema="pcc.self_compile_pair.v1", inputs=inputs,
                                         stage1=stage, stage2=stage,
                                         workers=dict(counters=counters, matching_ir_counts=1)))
    monkeypatch.setattr(workloads, "check_native_linkage", lambda path: path == compiler)
    monkeypatch.setattr(workloads, "observe", lambda label, fn: (fn(), dict(status="busy")))
    return pair


@pytest.mark.parametrize("change", ["compiler", "archive", "source", "fallback"])
def test_drift_stops_before_a_program_is_compiled(tmp_path, monkeypatch, change):
    pair = pair_for(tmp_path, monkeypatch)
    if change == "fallback":
        path = pair / "pair.json"
        report = json.loads(path.read_bytes())
        report["workers"]["counters"]["fallback_records"]["stage2"] = 1
        trials._save(path, report)
    else:
        paths = dict(compiler=pair / "images/pcc1", archive=tmp_path / "runtime" / workloads.bootstrap.RUNTIME,
                     source=tmp_path / "source/main.py")
        paths[change].write_bytes(b"other")
    with pytest.raises(ValueError, match="compiler|changed"):
        workloads.identity(pair)


@pytest.mark.parametrize("change", ["none", "application", "after"])
def test_program_bytes_answers_and_cpu_belong_to_one_build(tmp_path, monkeypatch, change):
    pair = pair_for(tmp_path, monkeypatch)
    out = tmp_path / "out"

    def compile_one(folder, root, archive, cmd, source, timeout, *, host):
        assert root == tmp_path / "source" and archive == tmp_path / "runtime" / workloads.bootstrap.RUNTIME
        assert cmd == ([workloads.sys.executable, "-B", "-m", "pcc"] if host else [str(pair / "images/pcc1")])
        folder.mkdir()
        path = folder / "program"
        path.write_bytes(b"application" if host or change != "application" else b"drift")
        return path, dict(command=cmd)

    def launches(python, runs, folder, *, repeats, timeout):
        assert runs["pcc0"][0] == runs["pcc1"][0] and repeats == 5
        folder.mkdir()
        (folder / "report.json").write_text("{}")
        if change == "after":
            (pair / "images/pcc1").write_bytes(b"changed")
        summary = dict(cpython=dict(ms=20), pcc0=dict(ms=10), pcc1=dict(ms=10))
        samples = [{key: dict(cpu_s=i if key == "cpython" else 2 * i) for key in summary}
                   for i in (1, 2, 3, 4, 100)]
        return dict(summary=summary, samples=samples, answer="ok")

    monkeypatch.setattr(workloads.feature_costs, "compile_program", compile_one)
    monkeypatch.setattr(workloads.user, "compare_programs", launches)
    args = ["--pair", str(pair), "--out", str(out), "--program", "objects"]
    if change == "none":
        workloads.main(args)
        result = json.loads((out / "comparison.json").read_bytes())
        assert result["complete"]
        row = result["scenarios"]["objects"]
        assert row["answer"] == "ok" and row["load"]["status"] == "busy"
        assert row["wall_ratio"] == .5 and row["cpu_ratio"] == 2
        assert row["summary"]["pcc1"]["cpu_s"] == 6
    else:
        with pytest.raises(ValueError, match="images differ|compiler"):
            workloads.main(args)
        assert not json.loads((out / "comparison.json").read_bytes())["complete"]


def test_groups_use_the_same_snapshot_and_keep_the_original_report(tmp_path, monkeypatch):
    pair = pair_for(tmp_path, monkeypatch)
    out = tmp_path / "out"

    def group(args):
        options = dict(zip(args[::2], args[1::2], strict=True))
        assert options["--group"] == "primitives" and options["--batches"] == "16"
        assert options["--pcc1"] == str(pair / "images/pcc1")
        assert options["--source-root"] == str(tmp_path / "source")
        (out / "primitives").mkdir()
        (out / "primitives/report.json").write_bytes(b"results")

    monkeypatch.setattr(workloads.feature_costs, "main", group)
    workloads.main(["--pair", str(pair), "--out", str(out), "--group", "primitives"])
    report = json.loads((out / "comparison.json").read_bytes())
    assert report["complete"] and not report["scenarios"]
    assert report["groups"]["primitives"]["report"] == trials.sha(out / "primitives/report.json")
