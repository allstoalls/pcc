"""Coarse opt-in application phase diagnostics; fake metrics, not GC performance."""
from pathlib import Path

import pytest

from pcc.frontends.python import pipeline_memory as memory
from pcc.frontends.python.codegen.layer1 import L1CodeGen
from pcc.frontends.python.py_lift import parse_and_lift
from pcc.frontends.python.type_infer import infer_module

_TARGET = "pcc.frontends.python.codegen.ownership_lowering"
_SOURCE = """class Box:
    def ordinary(self, value: int) -> int:
        return value + 1
    def continuation(self):
        yield 1

def sample(value: int) -> int:
    return value + 2
"""


def _emit(module_name):
    module = infer_module(parse_and_lift(_SOURCE, "detail.py", module_name))
    codegen = L1CodeGen(module, ir_scaffold_mode="on")
    codegen._prefer_native_callable_values = True
    return str(codegen.generate(module))


def _detail_rows(stderr):
    prefix = "pcc worker gc detail "
    return [dict(part.split("=", 1) for part in line[len(prefix):].split())
            for line in stderr.splitlines() if line.startswith(prefix)]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.delenv("PCC_DEBUG_CODEGEN_PHASES", raising=False)
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")
    monkeypatch.setenv("PCC_PROFILE_WORKER_GC", "1")
    monkeypatch.setenv("PCC_PROFILE_WORKER_GC_DETAIL", "1")


def test_detail_is_selected_and_default_off(monkeypatch):
    assert memory.worker_gc_detail_enabled(_TARGET)
    assert memory.worker_gc_detail_enabled("pcc.frontends.python.codegen.class_gen")
    assert not memory.worker_gc_detail_enabled(_TARGET + ".child")
    assert not memory.worker_gc_detail_enabled("__main__")
    monkeypatch.delenv("PCC_PROFILE_WORKER_GC_DETAIL")
    assert not memory.worker_gc_detail_enabled(_TARGET)
    monkeypatch.setenv("PCC_PROFILE_WORKER_GC_DETAIL", "1")
    monkeypatch.delenv("PCC_PROFILE_WORKER_GC")
    assert not memory.worker_gc_detail_enabled(_TARGET)


def test_existing_phase_boundaries_collect_only_coarse_native_metrics(monkeypatch, capsys):
    reads = []
    def metric(metric_id):
        reads.append(metric_id)
        return 100 + len(reads)
    monkeypatch.setattr(memory, "_worker_gc_metric", metric)
    monkeypatch.setenv("PCC_PY_FRONTEND_WORKER_TIMING", "0")
    baseline = _emit(_TARGET)
    assert not reads and not _detail_rows(capsys.readouterr().err)
    monkeypatch.setenv("PCC_PY_FRONTEND_WORKER_TIMING", "1")
    # Ordinary host cannot query native metrics. Use only an explicit fake
    # stamp provider for the enabled compiler test, not a fake runtime.
    def stamp():
        return [metric(0), metric(120)]
    monkeypatch.setattr(memory, "worker_gc_detail_stamp", stamp)
    assert _emit(_TARGET) == baseline
    rows = _detail_rows(capsys.readouterr().err)
    assert rows and set(reads) == {0, 120}
    methods = [r for r in rows if r["kind"] == "method"]
    assert len(methods) == 2
    for row in methods:
        assert row["gc_available"] == row["gc_valid"] == "1"
        fields = [int(row["allocations_" + key]) for key in
                  ("start", "snapshot", "binding", "boundness", "body", "return", "finalize", "end")]
        assert fields == sorted(fields)
    continuation = next(r for r in methods if r["route"] == "continuation")
    assert continuation["allocations_snapshot"] == continuation["allocations_binding"] == continuation["allocations_boundness"]
    assert continuation["allocations_body"] == continuation["allocations_return"]
    assert {r["kind"] for r in rows} >= {"method", "function", "class", "generation"}
    reads.clear()
    _emit("unselected_detail")
    assert not reads and not _detail_rows(capsys.readouterr().err)


def test_host_unavailable_and_invalid_counter_rows(monkeypatch, capsys):
    monkeypatch.setattr(memory, "_worker_gc_metric", lambda _: pytest.fail("host queried native metric"))
    assert memory.worker_gc_detail_stamp() == []
    memory.worker_gc_detail_emit(_TARGET, "generation", "prepare", "ordinary", ("start", "end"), ([10, 20], [9, 22]))
    memory.worker_gc_detail_emit(_TARGET, "generation", "prepare", "ordinary", ("start", "end"), ([], [9, 22]))
    invalid, unavailable = _detail_rows(capsys.readouterr().err)
    assert invalid["gc_available"] == "1" and invalid["gc_valid"] == "0"
    assert unavailable["gc_available"] == "0" and unavailable["gc_valid"] == "0"
    for row in (invalid, unavailable):
        assert not any(k.startswith("allocations_") for k in row)


def test_ci_detail_marker_is_only_x64_existing_bootstrap_owner():
    text = (Path(__file__).resolve().parents[2] / ".github/workflows/pcc1-package-parity.yml").read_text()
    assert text.count("[stage2-gc-detail]") == 2
    assert text.count("PCC_PROFILE_WORKER_GC_DETAIL:") == 1
    start = text.index("  other-platform-native-wheel:")
    begin = text.index("      - name: Stage2 to Stage3 / single collector bootstrap owner", start)
    end = text.index("      - name:", begin + 10)
    step = text[begin:end]
    assert "PCC_PROFILE_WORKER_GC_DETAIL:" in step and "PCC_PROFILE_WORKER_GC:" in step
    gc_flags = [line for line in step.splitlines()
                if line.strip().startswith(("PCC_PROFILE_WORKER_GC:", "PCC_PROFILE_WORKER_GC_DETAIL:"))]
    assert len(gc_flags) == 2
    for line in gc_flags:
        assert line.count("matrix.platform == 'linux-x86_64'") == 1
        assert line.count("github.event_name == 'push'") == 1
        assert line.count("[stage2-gc-detail]") == 1
    sampler, = [line for line in step.splitlines()
                if line.strip().startswith("PCC_BOOTSTRAP_STAGE2_WORKER_CPU_PC:")]
    assert "matrix.platform == 'linux-x86_64'" in sampler and "github.event_name == 'push'" in sampler
    assert "[stage2-x64-worker-pc]" in sampler and "steps.stage1_function_map.outcome == 'success'" in sampler


@pytest.mark.parametrize("stage", (1, 2, 3))
def test_bootstrap_detail_is_stage2_only_without_changing_aggregate(stage, tmp_path):
    from scripts.bootstrap_platform import _stage_compiler_environment
    env = {"PCC_PROFILE_WORKER_GC": "1", "PCC_PROFILE_WORKER_GC_DETAIL": "1"}
    result = _stage_compiler_environment(env, tmp_path, stage, 0)
    assert result["PCC_PROFILE_WORKER_GC"] == "1"
    assert result.get("PCC_PROFILE_WORKER_GC_DETAIL", "0") == ("1" if stage == 2 else "0")
    assert env["PCC_PROFILE_WORKER_GC_DETAIL"] == "1"


def test_native_stamp_uses_existing_two_wide_getters_and_is_nonfatal(monkeypatch):
    reads = []
    monkeypatch.setattr(memory.sys.implementation, "name", "pcc")
    def metric(metric_id):
        reads.append(metric_id)
        return 1 << 34 if metric_id == 0 else 123
    monkeypatch.setattr(memory, "_worker_gc_metric", metric)
    assert memory.worker_gc_detail_stamp() == [1 << 34, 123]
    assert reads == [0, 120]
    def unavailable(metric_id):
        raise RuntimeError("unavailable native metric")
    monkeypatch.setattr(memory, "_worker_gc_metric", unavailable)
    assert memory.worker_gc_detail_stamp() == []
