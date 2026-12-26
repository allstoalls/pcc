"""Host executable compiles default to the direct indexed route."""
import os

import pytest

from pcc.frontends.python import pipeline_modes as modes

NAMES = modes.DIRECT_INDEXED_ROUTE_ENV
BASE = dict(backend=None, emit_llvm_only=False, python_library=False,
            target_triple=None, gpu_backend=None)


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    monkeypatch.delenv("PCC_MACHO_SEMANTIC_LAYOUT", raising=False)
    for name in NAMES + ("PCC_PYTHON_IR_PASSES", "PCC_BACKEND", "PCC_GPU_BACKEND",
                         "PCC_PY_DEBUG_INFO"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", "off")


def test_host_executable_selects_and_restores_the_direct_route():
    chosen = modes.select_direct_indexed_route(**BASE)
    assert chosen == list(NAMES)
    assert all(os.environ[name] == "1" for name in NAMES)
    modes.restore_direct_indexed_route(chosen)
    assert not any(name in os.environ for name in NAMES)


@pytest.mark.parametrize("change", [
    {"emit_llvm_only": True}, {"python_library": True},
    {"target_triple": "x86_64-unknown-linux-gnu"}, {"gpu_backend": "metal"},
])
def test_text_outputs_and_other_modes_keep_the_text_route(change):
    assert modes.select_direct_indexed_route(**dict(BASE, **change)) == []
    assert not any(name in os.environ for name in NAMES)


def test_debug_builds_keep_the_text_route(monkeypatch):
    # The indexed records hold no source locations, so their object has no line table.
    monkeypatch.setenv("PCC_PY_DEBUG_INFO", "1")
    assert modes.select_direct_indexed_route(**BASE) == []
    assert not any(name in os.environ for name in NAMES)


@pytest.mark.parametrize("passes", [None, "mem2reg", "sroa", "on", "mem2reg,sroa"])
def test_indexed_slot_passes_select_the_direct_route(monkeypatch, passes):
    if passes is None:
        monkeypatch.delenv("PCC_PYTHON_IR_PASSES")
    else:
        monkeypatch.setenv("PCC_PYTHON_IR_PASSES", passes)
    chosen = modes.select_direct_indexed_route(**BASE)
    try:
        assert chosen == list(NAMES)
    finally:
        modes.restore_direct_indexed_route(chosen)


@pytest.mark.parametrize("passes", ["sroa,mem2reg", "dce", "quick"])
def test_other_pass_sequences_keep_the_text_route(monkeypatch, passes):
    monkeypatch.setenv("PCC_PYTHON_IR_PASSES", passes)
    assert modes.select_direct_indexed_route(**BASE) == []


@pytest.mark.parametrize("value", ["0", "1"])
def test_an_explicit_choice_wins(monkeypatch, value):
    monkeypatch.setenv(NAMES[0], value)
    assert modes.select_direct_indexed_route(**BASE) == []
    assert os.environ[NAMES[0]] == value and NAMES[1] not in os.environ


@pytest.mark.parametrize("value", ["0", "1"])
def test_obsolete_error_edge_setting_cannot_change_the_program_route(monkeypatch, value):
    from pcc.ir import ir

    monkeypatch.setenv("PCC_DIRECT_INLINE_ERROR_EDGE_CAPTURE", value)
    chosen = modes.select_direct_indexed_route(**BASE)
    try:
        assert chosen == ["PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT"]
        module = ir.Module(name="ordinary")
        fn = ir.Function(module, ir.FunctionType(ir.VoidType(), []), name="f")
        assert ir.IRBuilder_can_inline_error_edge(ir.IRBuilder(fn.append_basic_block("entry")))
    finally:
        modes.restore_direct_indexed_route(chosen)
    assert os.environ["PCC_DIRECT_INLINE_ERROR_EDGE_CAPTURE"] == value


@pytest.mark.parametrize("options,env,expected", [
    ({}, {}, ("1", "1")),
    ({"emit_llvm_only": True}, {}, (None, None)),
    ({"target_triple": "aarch64-unknown-linux-gnu"}, {}, (None, None)),
    ({}, {"PCC_GPU_BACKEND": "metal"}, (None, None)),
    ({}, {"PCC_MACHO_SEMANTIC_LAYOUT": "enabled"}, (None, None)),
    ({}, {"PCC_MACHO_SEMANTIC_LAYOUT": "invalid"}, (None, None)),
    ({}, {"PCC_MACHO_SEMANTIC_LAYOUT": "off"}, ("1", "1")),
    ({}, {"PCC_PYTHON_IR_PASSES": "quick"}, (None, None)),
    ({}, {NAMES[0]: "0"}, ("0", None)),
    ({}, {NAMES[1]: "0"}, (None, "0")),
])
@pytest.mark.usefixtures("host_compiler")
def test_public_multi_route_covers_the_closure_and_restores_on_error(
    monkeypatch, tmp_path, options, env, expected,
):
    from pcc.frontends.python import pipeline

    for key, value in env.items():
        monkeypatch.setenv(key, value)
    before = tuple(os.environ.get(key) for key in NAMES)
    observed = []

    def closure(paths, names, **kwargs):
        observed.append((paths, names, tuple(os.environ.get(key) for key in NAMES)))
        raise pipeline.PyPipelineError("closure failed")

    monkeypatch.setattr(pipeline, "_prepare_multi_source_compile_closure", closure)
    paths = ["entry.py", "helper.py"]
    with pytest.raises(pipeline.PyPipelineError, match="closure failed"):
        pipeline.compile_python_multi(paths, str(tmp_path / "output"), backend="self", **options)
    assert observed == [(paths, ["entry", "helper"], expected)]
    assert tuple(os.environ.get(key) for key in NAMES) == before


@pytest.mark.parametrize("gpu,expected", [
    ("none", ("1", "1")),
    ("metal", (None, None)),
])
def test_single_file_package_keeps_its_selected_route(monkeypatch, tmp_path, host_compiler, gpu, expected):
    from pcc.frontends.python import pipeline

    entry = tmp_path / "entry.py"
    entry.write_text("import helper\nprint(helper.value)\n")
    helper = tmp_path / "helper.py"
    helper.write_text("value = 42\n")
    observed = []

    def closure(*args, **kwargs):
        return [str(entry), str(helper)], ["entry", "helper"], False

    def worker(paths, names, **kwargs):
        observed.append((names, bool(kwargs["artifact_dir"]),
                         tuple(os.environ.get(key) for key in NAMES)))
        raise pipeline.PyPipelineError("worker failed")

    monkeypatch.setattr(pipeline, "_prepare_single_source_compile_closure", closure)
    monkeypatch.setattr(pipeline, "_compile_python_multi_codegen_parallel", worker)
    with pytest.raises(pipeline.PyPipelineError, match="worker failed"):
        pipeline.compile_python(str(entry), str(tmp_path / "output"), gpu_backend=gpu)
    assert observed == [(["entry", "helper"], gpu == "none", expected)]
    assert not any(name in os.environ for name in NAMES)
