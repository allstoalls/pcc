"""Check the production code projections without a clock or native compiler."""

from pathlib import Path

import pytest

from benchmarks.python import compiler_workers as workers


FRONTEND = Path(__file__).resolve().parents[2] / "pcc/frontends/python"
POLICY = FRONTEND / "worker_resource_plan.py"
MANIFESTS = FRONTEND / "pipeline_frontend_workers.py"


def test_worker_program_uses_real_policies_with_the_same_observations():
    source = workers.subject(POLICY, MANIFESTS)
    assert "class ReadyWorkerHeads:" in source and "def choose_task(" in source
    assert "def write_worker_manifest(" not in source
    assert "def module_table(" in source
    results = []
    for reuse in (False, True):
        namespace = {"INCREMENTAL": reuse}
        exec(source + workers.WORK, namespace)
        cases = namespace["CASES"]
        assert list(cases) == workers.NAMES
        checksums = []
        for operation, expected in cases.values():
            assert operation(64) == expected
            checksums.extend(operation(n) for n in (16, 256))
        results.append(checksums)
    assert results[0] == results[1]


def test_projection_requires_the_named_production_definitions():
    with pytest.raises(ValueError, match="missing definitions.*choose_task"):
        workers.subject(MANIFESTS, POLICY)


def test_export_trial_keeps_order_and_checks_each_sidecar(tmp_path, monkeypatch):
    from scripts.research import compare_export_batches as export

    package = tmp_path / "pkg"
    package.mkdir()
    for label in ("b", "__init__", "a"):
        (package / (label + ".py")).write_bytes(b"#" * 45_000)
    sources = export.inputs(tmp_path, "pkg", 2)
    assert list(sources) == ["pkg.a", "pkg.b"]
    with pytest.raises(ValueError, match="need 3"):
        export.inputs(tmp_path, "pkg", 3)

    def publish(folder, paths, names, chunks, prefix, **options):
        assert prefix == ["pcc1"] and options["safe_parallel"] == 1
        for index, name in enumerate(names):
            options["module_dependency_map"][name] = ()
            (Path(options["ast_dir"]) / f"module_{index}.json").write_text(name)
        result = Path(folder) / "wire"
        result.write_text("merged")
        return result

    monkeypatch.setattr(export.pipeline, "_build_python_frontend_shared_exports_parallel", publish)
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    base = export.run(first, "pcc1", sources, False)
    trial = export.run(second, "pcc1", sources, True)
    assert base["chunks"] == [[0], [1]] and trial["chunks"] == [[0, 1]]
    assert base["output"] == trial["output"]
    assert len(trial["output"]["ast"]) == 2


def test_export_trial_preserves_the_first_difference(tmp_path):
    import json
    from scripts.research.compare_export_batches import check_output

    expected = {"ast": {"m": "before"}, "graph": "same"}
    actual = {"ast": {"m": "after"}, "graph": "same"}
    with pytest.raises(ValueError, match="ast"):
        check_output(expected, actual, "trial", 64, 0, tmp_path)
    saved = json.loads((tmp_path / "mismatch.json").read_text())
    assert saved["expected"] == expected and saved["actual"] == actual
