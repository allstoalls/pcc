from __future__ import annotations

import gc
from types import SimpleNamespace

import pytest

from pcc.frontends.python import pipeline_frontend_worker_execution as worker_execution


def test_direct_frontend_release_clears_top_level_owners_and_collects_cycles(
    monkeypatch,
) -> None:
    collect_calls = []
    monkeypatch.setattr(gc, "collect", lambda: collect_calls.append(True))

    module = SimpleNamespace(
        _functions=[],
        _globals=[object()],
        globals={"f": object()},
        metadata=[object()],
        _named_metadata={"dbg": object()},
        _name_counters={"tmp": 3},
    )
    function = SimpleNamespace(
        module=module,
        blocks=[],
        _metadata={"dbg": object()},
        _name_registry={"v": 1},
        _direct_indexed_builder=object(),
        _direct_indexed_function_cache=object(),
    )
    block = SimpleNamespace(
        parent=function,
        function=function,
        _instrs=[object()],
        _text_lines=["ret void"],
    )
    function.blocks.append(block)
    module._functions.append(function)

    class_lowering = SimpleNamespace(
        parent=None,
        classes={"C": object()},
        _field_arr_pool={"f": object()},
        _cname_pool={"C": object()},
        _base_arr_pool={"B": object()},
        _class_defs=[object()],
    )
    codegen = SimpleNamespace(
        module=module,
        ast_module=object(),
        _ast_body=(object(),),
        class_lowering=class_lowering,
        functions={"f": function},
        runtime={"runtime": object()},
        env={"x": object()},
        _module_globals={"x": object()},
        _module_global_init_flags={"x": object()},
        _funcdef_functions={1: function},
        _native_symbol_funcdefs={"f": object()},
        _native_adapter_bodies={"f": function},
        _declared_method_adapters={"f": function},
        _fn_err_exit_blocks={"f": block}, _fn_release_blocks={"f": block},
        _native_module_exports={"other": object()},
        _native_function_object_exports={"f": True},
        _str_obj_pool={"x": object()},
        _str_pool={"x": object()},
        _direct_indexed_module=object(),
    )
    class_lowering.parent = codegen
    frozen_direct_owner = codegen._direct_indexed_module

    worker_execution._release_direct_frontend_state(codegen)

    assert collect_calls == [True]
    assert codegen._direct_indexed_module is None
    assert frozen_direct_owner is not None
    assert module._functions == []
    assert module._globals == []
    assert module.globals == {}
    assert codegen.functions == {}
    assert codegen.runtime == {}
    assert codegen.env == {}
    assert codegen._module_globals == {}
    assert codegen._module_global_init_flags == {}
    assert codegen._funcdef_functions == {}
    assert codegen._native_symbol_funcdefs == {}
    assert codegen._fn_err_exit_blocks == {}
    assert codegen._fn_release_blocks == {}


def test_indexed_sidecar_worker_rejects_a_non_singleton_manifest(
    tmp_path,
    monkeypatch,
) -> None:
    result = tmp_path / "result.tsv"
    errors = []
    monkeypatch.setenv("PCC_DIRECT_INDEXED_SIDECAR", "1")
    manifest = {
        "result_path": str(result),
        "job_kind": "codegen",
        "src_paths": ["a.py", "b.py"],
        "module_names": ["a", "b"],
        "entry_module": "a",
        "sibling_inits": (),
        "ir_scaffold_mode": "on",
        "verbose": False,
        "assigned_indices": [0, 1],
    }

    status = worker_execution.run_codegen_worker(
        "manifest",
        read_manifest=lambda _path: manifest,
        run_export_worker_callback=lambda _manifest: 0,
        run_summary_worker_callback=lambda _manifest: 0,
        worker_timing_enabled=lambda: False,
        native_worker_executable=lambda: True,
        read_native_exports_wire=lambda _path: ({}, {}),
        read_native_exports_wire_for_module=lambda _path, _module: ({}, {}, None, False),
        read_ast_wire=lambda _path: None,
        build_closed_world_context=lambda *_args, **_kwargs: ([], {}, {}),
        module_imports_native_extension=lambda *_args: False,
        contextual_host_params_for_module=lambda *_args: (),
        module_uses_default_native_exports=lambda _module: False,
        copy_native_module_exports=lambda value: value,
        closed_world_function_object_exports=lambda *_args: {},
        log=lambda *_args: None,
        ir_needs_libpython=lambda _text: False,
        safe_exception_text=str,
        write_worker_error=lambda _path, message: errors.append(message),
        pipeline_error=RuntimeError,
    )

    assert status == 1
    assert len(errors) == 1
    assert "requires a singleton worker manifest" in errors[0]


@pytest.mark.parametrize("timing", [False, True])
def test_only_a_worker_with_more_modules_ahead_collects(tmp_path, monkeypatch, capsys, timing):
    """A process that compiles one module and ends gains nothing by a collection."""
    from pcc.frontends.python import pipeline

    text = "class Tree:\n    def __init__(self, left, right):\n        self.left = left\n        self.right = right\n"
    text += "\ndef build(n):\n    return Tree(n, [build(k) for k in range(n)])\n" + "#" * 16384 + "\n"
    paths = []
    for name in ("one", "two", "three"):
        path = tmp_path / (name + ".py")
        path.write_text(text)
        paths.append(str(path))
    assert not worker_execution.small_program(paths)
    ast_dir, ir_dir = tmp_path / "ast", tmp_path / "ir"
    ast_dir.mkdir()
    ir_dir.mkdir()
    names = ["one", "two", "three"]
    result = tmp_path / "export.tsv"
    assert pipeline._run_python_multi_export_worker(dict(
        result_path=str(result), ir_dir=str(ir_dir), ast_dir=str(ast_dir), src_paths=paths,
        module_names=names, assigned_indices=[0, 1, 2])) == 0
    exports, _derived, _uses = pipeline._read_native_exports_wire(
        result.read_text().strip().split("\t")[1], include_function_object_uses=True)
    wire = tmp_path / "exports.indexed"
    pipeline._write_native_exports_wire(str(wire), exports, {}, module_dependencies={})
    monkeypatch.setattr(worker_execution, "_freeze_worker_survivors", lambda: None)
    for name in ("CAPTURE", "EMIT", "RELEASE_FRONTEND", "REQUIRE_ZERO_FALLBACK"):
        monkeypatch.setenv("PCC_DIRECT_INDEXED_KERNEL_" + name, "1")
    monkeypatch.setenv("PCC_DIRECT_INDEXED_NATIVE_OBJECT", "1")
    monkeypatch.setenv("PCC_PY_FRONTEND_WORKER_TIMING", "1" if timing else "0")
    collections, automatic = [], []
    monkeypatch.setattr(gc, "collect", lambda *_args: collections.append(1) or 0)
    monkeypatch.setattr(worker_execution, "publish_worker_resource", lambda *_args: automatic.append(gc.isenabled()))
    assert gc.isenabled()
    for assigned, wanted in (([0], 0), ([1, 2], 4)):
        collections.clear()
        manifest, output = tmp_path / "codegen.manifest", tmp_path / "codegen.tsv"
        pipeline._write_python_frontend_worker_manifest(
            str(manifest), str(output), str(ir_dir), str(wire), str(ast_dir), paths, names, assigned,
            entry_module="one", sibling_inits=(), ir_scaffold_mode="on", verbose=False)
        assert pipeline.run_python_multi_codegen_worker(str(manifest)) == 0, output.read_text()
        rows = [line for line in capsys.readouterr().err.splitlines()
                if line.startswith("pcc frontend worker done ")]
        assert len(rows) == (len(assigned) if timing else 0)
        for row in rows:
            fields = dict(field.split("=", 1) for field in row.split()[4:])
            assert int(fields["parse_ms"]) >= 0
            for key in ("manifest_read_ns", "export_view_ns"):
                if len(assigned) == 1:
                    assert int(fields[key]) >= 0
                else:
                    assert key not in fields
        assert len(collections) == wanted
        # Automatic collections are off while it works, and as before afterwards.
        assert automatic and not any(automatic) and gc.isenabled()
        for index in assigned:
            assert (ir_dir / ("module_%d.direct.pco" % index)).stat().st_size
