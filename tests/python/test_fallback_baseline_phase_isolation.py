"""Cheap selection/caching contracts for the expensive fallback baseline gates."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.python import test_closure_contextual_codegen as contextual_codegen


@pytest.fixture
def phase_harness(monkeypatch):
    source = Path(__file__).with_name("test_fallback_baseline.py")
    spec = importlib.util.spec_from_file_location("fallback_baseline_phase_test", source)
    baseline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(baseline)

    from pcc.frontends.python import py_lift
    from pcc.frontends.python import type_infer
    from pcc.frontends.python.codegen import layer1

    events = []
    sources = ["/fixture/owner.py"]
    modules = ["owner"]
    standalone_ir = "call ptr @py_cpy_import(ptr null)\ncall void @py_cpy_decref(ptr null)\n"

    class FakeCodegen:
        def __init__(self, typed, *, emit_cpy_main_exitcode, ir_scaffold_mode):
            assert emit_cpy_main_exitcode is False
            self.mode = ir_scaffold_mode

        def generate(self, typed):
            events.append(("standalone", self.mode))
            return standalone_ir

    def contextual(srcs, mods, *, ir_scaffold_mode):
        assert list(srcs) == sources and list(mods) == modules
        events.append(("contextual", ir_scaffold_mode))
        return {"owner": 0}

    def closure(entry):
        assert entry == str(baseline._REPO_ROOT / "pcc" / "__main__.py")
        events.append(("closure", None))
        return sources, modules

    real_spec = importlib.util.spec_from_file_location

    def probe_spec(name, location, *args, **kwargs):
        result = real_spec(name, location, *args, **kwargs)
        if Path(location).name == "probe_stage1_closure.py":
            def populate(module):
                module._tightened_closure = closure
            result.loader.exec_module = populate
        return result

    real_open = open

    def source_open(path, *args, **kwargs):
        if path == sources[0]:
            import io
            return io.StringIO("value = 1\n")
        return real_open(path, *args, **kwargs)

    monkeypatch.setattr(importlib.util, "spec_from_file_location", probe_spec)
    monkeypatch.setattr(baseline, "open", source_open, raising=False)
    monkeypatch.setattr(baseline, "_contextual_per_module_counts", contextual)
    monkeypatch.setattr(py_lift, "parse_and_lift", lambda source, path, name: SimpleNamespace(name=name))
    monkeypatch.setattr(type_infer, "infer_module", lambda module: module)
    monkeypatch.setattr(layer1, "L1CodeGen", FakeCodegen)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    return SimpleNamespace(module=baseline, events=events)


@pytest.mark.parametrize("mode", ("off", "on"))
@pytest.mark.parametrize("phase", ("standalone", "contextual"))
def test_selected_phase_is_lazy_isolated_and_cached(phase_harness, monkeypatch, capsys, mode, phase):
    harness = phase_harness
    monkeypatch.setenv("PCC_TEST_LIVE_PROGRESS", "1")
    fixture = harness.module.closure_compile_on if mode == "on" else harness.module.closure_compile
    result = fixture.__wrapped__()
    assert harness.events == [("closure", None)]
    assert result["files"] == 1
    assert tuple(result["module_names"]) == ("owner",)
    assert harness.events == [("closure", None)]

    if phase == "standalone":
        assert result["per_module_ok"] == 1
        assert result["per_module"] == {"owner": 2}
        assert result["per_module_actions"] == {"owner": 1}
        assert result["per_module_plumbing"] == {"owner": 1}
        assert result["per_module_ok"] == 1
    else:
        assert result["contextual_per_module"] == {"owner": 0}
        assert result["contextual_per_module"] == {"owner": 0}
    assert harness.events == [("closure", None), (phase, mode)]
    progress = capsys.readouterr().out
    assert f"[fallback:{mode}]" in progress
    assert "complete" in progress


@pytest.mark.parametrize("mode", ("off", "on"))
def test_contextual_baseline_node_does_not_request_standalone_names(phase_harness, monkeypatch, mode):
    harness = phase_harness
    fixture = harness.module.closure_compile_on if mode == "on" else harness.module.closure_compile
    result = fixture.__wrapped__()
    test = (
        contextual_codegen.test_on_mode_every_module_compiles_in_context_with_zero_fallbacks
        if mode == "on"
        else contextual_codegen.test_every_module_compiles_in_context_with_zero_fallbacks
    )
    test(result)
    assert harness.events == [("closure", None), ("contextual", mode)]


@pytest.mark.parametrize("emit_ir", [False, True])
def test_focused_batch_only_compiles_selected_modules_once(phase_harness, monkeypatch,
                                                          tmp_path_factory, emit_ir):
    from pcc.frontends.python import pipeline

    baseline = phase_harness.module
    calls = []

    @baseline._focus("shared", "first")
    def first():
        pass

    @baseline._focus("shared", "second", emit_ir=emit_ir)
    def second():
        pass

    def compile_counts(srcs, mods, targets, **options):
        calls.append((targets, options))
        return {"first": 0, "shared": 0, "second": -1}

    monkeypatch.setattr(baseline, "_closure_sources",
                        lambda: ([], ["first", "shared", "second", "unrequested"]))
    monkeypatch.setattr(pipeline, "compile_contextual_per_module_fallback_counts", compile_counts)
    batch = baseline._compile_focused([first, second], tmp_path_factory)
    _, directory = batch
    assert (directory is not None) == emit_ir
    assert calls == [({"first", "shared", "second"}, {
        "ir_scaffold_mode": "on", "emit_ir_dir": str(directory) if emit_ir else None,
    })]
    select = baseline.focused_counts.__wrapped__
    assert select(SimpleNamespace(function=first), batch) == {"shared": 0, "first": 0}
    assert select(SimpleNamespace(function=second), batch) == {"shared": 0, "second": -1}


def test_focused_batch_rejects_missing_counts(phase_harness, monkeypatch, tmp_path_factory):
    from pcc.frontends.python import pipeline

    baseline = phase_harness.module
    probe = SimpleNamespace(focus_modules={"owner"}, focus_emit_ir=False)
    monkeypatch.setattr(pipeline, "compile_contextual_per_module_fallback_counts",
                        lambda *args, **kwargs: {})
    with pytest.raises(AssertionError):
        baseline._compile_focused([probe], tmp_path_factory)
    assert phase_harness.events == [("closure", None)]


def test_large_focused_batch_preserves_the_full_graph(phase_harness, monkeypatch, tmp_path_factory):
    from scripts import contextual_fallback

    baseline = phase_harness.module
    names = [f"owner{i}" for i in range(contextual_fallback.EXPORT_BATCH_SIZE + 1)]
    paths = [name + ".py" for name in names]
    monkeypatch.setattr(baseline, "_closure_sources", lambda: (paths, names))
    monkeypatch.setenv("PCC_FALLBACK_PHASE_JOBS", "2")
    first = SimpleNamespace(focus_modules={names[0]}, focus_emit_ir=False)
    last = SimpleNamespace(focus_modules={names[-1]}, focus_emit_ir=True)
    calls = []

    def check(srcs, mods, selected, **options):
        calls.append((srcs, mods, selected, options))
        return {names[0]: 3, names[-1]: -1}

    monkeypatch.setattr(contextual_fallback, "check_selected", check)
    counts, output = baseline._compile_focused([first, last], tmp_path_factory)
    assert counts == {names[0]: 3, names[-1]: -1}
    assert output.is_dir()
    assert calls == [(paths, names, {names[0], names[-1]}, {
        "jobs": 2, "ir_scaffold_mode": "on", "emit_ir_dir": str(output),
    })]
