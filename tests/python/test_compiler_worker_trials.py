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
