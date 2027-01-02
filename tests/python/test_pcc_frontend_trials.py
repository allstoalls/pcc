"""Deferred frontend comparisons must include what the next worker actually reads."""

import argparse
import contextlib
from copy import deepcopy
import json

import pytest

from pcc.frontends.python.pipeline_frontend_parallel import _write_deferred_codegen_plan
from pcc.frontends.python.pipeline_frontend_workers import write_worker_manifest
from scripts import pcc_frontend_trials as frontend, pcc_optimization_trials as trials


@pytest.fixture
def prepared(tmp_path):
    root = tmp_path.resolve()
    source = root / "src"
    source.mkdir()
    names = ["main", "reader"]
    sources = []
    for name in names:
        path = source / (name + ".py")
        path.write_text("x = 1\n", encoding="utf-8")
        path.chmod(0o444)
        sources.append(str(path))
    compiler = root / "compiler"
    compiler.write_bytes(b"never launched")
    compiler.chmod(0o555)
    runtime = root / "runtime.a"
    runtime.write_bytes(b"runtime")

    def create(name):
        folder = root / name
        for part in ("ast", "results", "artifacts", "manifests"):
            (folder / part).mkdir(parents=True)
        exports = folder / "exports.json"
        exports.write_text("{}", encoding="utf-8")
        (folder / "ast/replaced_definitions.json").write_text(
            '{"main":["hook"],"reader":["builtins.answer"]}', encoding="utf-8",
        )
        manifests = []
        for i in range(2):
            (folder / f"ast/module_{i}.json").write_text(names[i], encoding="utf-8")
            path = folder / f"manifests/worker_{i}.manifest"
            write_worker_manifest(
                str(path), str(folder / f"results/worker_{i}.tsv"), str(folder / "artifacts"),
                str(exports), str(folder / "ast"), sources, names, [i],
                entry_module="main", sibling_inits=(), ir_scaffold_mode="on", verbose=False,
            )
            manifests.append(str(path))
        _write_deferred_codegen_plan(
            str(folder / "plan"), worker_executable=str(compiler), output_path=str(folder / "image"),
            runtime_archive=str(runtime), artifact_root=str(folder / "artifacts"), module_count=2,
            oversized_count=0, safe_jobs=2, manifests=manifests,
        )
        return folder / "plan", compiler, runtime, source, {"main.py", "reader.py"}

    return create


@pytest.mark.parametrize("fault", ["assignment", "source", "context", "result", "missing", "duplicate", "extra"])
def test_incomplete_or_mixed_frontends_cannot_be_compared(prepared, fault):
    args = prepared("one")
    folder = args[0].parent
    other = folder / "manifests/worker_1.manifest"
    rows = other.read_text(encoding="utf-8").splitlines()
    if fault == "assignment":
        rows[-1] = "0"
    elif fault == "source":
        rows[-3] = rows[-3].replace("reader.py", "main.py")
    elif fault == "context":
        rows[6] = "reader"
    elif fault == "result":
        rows[1] = rows[1].replace("worker_1", "worker_0")
    elif fault == "missing":
        (folder / "ast/module_0.json").unlink()
    elif fault == "duplicate":
        (folder / "ast/replaced_definitions.json").write_text('{"a":[],"a":[]}', encoding="utf-8")
    else:
        (folder / "ast/stale.json").touch()
    other.write_text("\n".join(rows) + "\n", encoding="utf-8")
    with pytest.raises((ValueError, frontend.capture.IndexedCaptureError)):
        frontend.products(*args)


@pytest.mark.parametrize("file", ["ast/module_0.json", "exports.json", "ast/replaced_definitions.json"])
def test_distinct_directories_must_agree_on_real_handoffs(prepared, file):
    first = frontend.products(*prepared("base"))
    second = prepared("trial")
    path = second[0].parent / "ast/replaced_definitions.json"
    marks = json.loads(path.read_bytes())
    path.write_text(json.dumps(dict(reversed(list(marks.items())))), encoding="utf-8")
    assert first == frontend.products(*second)
    (path.parent.parent / file).write_text('{"reader":["different"]}', encoding="utf-8")
    with pytest.raises(ValueError, match="object set"):
        trials._check_work(
            dict(case="frontend", objects=first, rss_limit=100), "trial",
            dict(objects=frontend.products(*second), elapsed_s=1, cpu_s=2,
                 instructions=10, max_rss_bytes=30, tree_rss_bytes=50),
        )


@pytest.mark.usefixtures("priced_idea")
def test_frontend_comparison_measures_triples_and_vetoes_memory_growth(tmp_path, prepared, monkeypatch):
    args = argparse.Namespace(case="frontend", workers="auto", pairs=5, factor="precompute readers",
                              rounds=1, output=tmp_path / "trial", replay=None, timeout=90)
    monkeypatch.setattr(trials, "_quiet", lambda deadline: [1, 2, 3])
    monkeypatch.setattr(trials, "try_exclusive_file_lock", lambda path: contextlib.nullcontext(True))
    products = frontend.products(*prepared("base"))
    calls = []

    def measure(arm, path):
        calls.append(arm)
        return dict(objects=products, elapsed_s=5 if arm == "trial" else 8, cpu_s=2,
                    instructions=10, max_rss_bytes=30, tree_rss_bytes=50), dict(background_percent=8)

    report = trials.run(args, lambda: dict(objects=products, rss_limit=100), measure)
    assert len(calls) == 18 and "reference" not in calls
    assert trials.audit(report)["selected"] == "trial"
    samples = deepcopy(report["attempts"])
    for row in samples:
        row["rows"]["trial"]["tree_rss_bytes"] = 60
    assert trials.evaluate(report["plan"], samples)["selected"] == "base"
    samples[0]["rows"]["trial"]["tree_rss_bytes"] = 101
    with pytest.raises(ValueError, match="peak"):
        trials.evaluate(report["plan"], samples)
