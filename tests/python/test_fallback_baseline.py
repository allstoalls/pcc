"""Strict self-compile gates for the stage1 closure.

pcc must compile itself with nothing left to CPython. There is no recorded
baseline to stay under: every gate here requires exactly zero.

What's tested, in both IR scaffold modes:
- The whole closure (every module of the stage1 source discovery) compiles
  as one program, and its IR holds no ``py_cpy_*`` call and no function
  compiled to its fail-closed no-libpython stub.
- Every closure module, compiled alone with the whole closure as its
  closed-world context (as the self-compile sees it), compiles and holds
  no ``py_cpy_*`` call and no stub.
- Every closure module also compiles alone without that context. Its
  fallbacks are not counted: without the other modules' types a dynamic
  operation is the expected lowering, not a regression.

``tests/fallback_baseline.json`` states the same zero tolerance per mode;
the gates do not read numbers from it.

Run only this file:
    pytest tests/python/test_fallback_baseline.py -v
"""

from __future__ import annotations

import ast
import inspect
import json
import os
import re
import sys
import textwrap
from pathlib import Path

import pytest


# Closure fixtures lazily cache standalone, multi-file and contextual phases.
# Keep assertions on one xdist worker so each requested phase runs only once.
pytestmark = pytest.mark.xdist_group(name="fallback_baseline")

_REPO_ROOT = Path(__file__).absolute().parents[2]
_BASELINE_JSON = _REPO_ROOT / "tests" / "fallback_baseline.json"

_BRIDGE_CPY_SYMBOLS = frozenset(
    {
        "py_cpy_to_pcc_obj",
        "py_cpy_to_pcc_str",
    }
)


def _load_baseline() -> dict:
    with open(_BASELINE_JSON, "r", encoding="utf-8") as f:
        return json.load(f)


def _count_py_cpy_calls(ir_text: str) -> int:
    return len(re.findall(r"\bcall [^\n]*@py_cpy_", ir_text))


def _classify_py_cpy_calls(ir_text: str) -> dict[str, int]:
    """Split semantic fallback actions from conversion/refcount plumbing.

    The strict multi-file gate still counts every ``py_cpy_*`` call and must
    remain zero.  Independent module probes lack cross-module export context;
    there, the useful monotone signal is the number of dynamic actions, not
    how thoroughly each action cleans up owned references on error paths.
    """
    from scripts.probe_fallback_categories import classify_py_cpy_symbol

    symbols = re.findall(r"\bcall [^\n]*@(py_cpy_[a-z0-9_]+)", ir_text)
    actions = 0
    plumbing = 0
    for symbol in symbols:
        classification, _kind = classify_py_cpy_symbol(symbol)
        if classification == "action":
            actions += 1
        else:
            plumbing += 1
    return {"total": len(symbols), "actions": actions, "plumbing": plumbing}


def _split_py_cpy_calls(ir_text: str) -> dict[str, int]:
    symbols = re.findall(r"\bcall [^\n]*@(py_cpy_[a-z0-9_]+)", ir_text)
    bridge = sum(1 for sym in symbols if sym in _BRIDGE_CPY_SYMBOLS)
    total = len(symbols)
    return {
        "total": total,
        "bridge": bridge,
        "non_bridge": total - bridge,
    }


def test_standalone_fallback_metric_counts_actions_not_ownership_plumbing():
    ir_text = "\n".join(
        (
            "  %m = call ptr @py_cpy_import(ptr null)",
            "  call void @py_cpy_decref(ptr %m)",
            "  %h = call ptr @py_cpy_handle_get(ptr null)",
        )
    )

    assert _classify_py_cpy_calls(ir_text) == {
        "total": 3,
        "actions": 1,
        "plumbing": 2,
    }


def test_standalone_fallback_metric_rejects_unknown_bridge_symbols():
    with pytest.raises(ValueError, match="unclassified py_cpy symbol"):
        _classify_py_cpy_calls("  call void @py_cpy_new_unreviewed_edge()")


def _check_contextual_per_module(
    actual_by_module: dict[str, int],
    module_names,
    *,
    label: str,
) -> None:
    """Every closure module compiled in context, with zero fallbacks."""
    from pcc.frontends.python.pipeline import (
        PROBE_POLICY_CONTEXTUAL_MIXIN,
        contextual_host_for_module,
        per_module_probe_policy,
    )

    failures: list[str] = []
    for mod in module_names:
        if (
            per_module_probe_policy(mod) == PROBE_POLICY_CONTEXTUAL_MIXIN
            and not contextual_host_for_module(mod)
        ):
            failures.append(f"{mod}: contextual probe has no host contract")
        actual = actual_by_module.get(mod)
        if actual is None:
            failures.append(f"{mod}: missing from contextual run")
        elif actual == -1:
            failures.append(f"{mod}: contextual codegen failed")
        elif actual != 0:
            failures.append(
                f"{mod}: {actual} py_cpy calls or no-libpython stubs; expected 0"
            )
    assert not failures, (
        f"{label} contextual per-module compile:\n  " + "\n  ".join(failures)
    )


# The closure is the full Stage1 source discovery (about 770 modules). The
# standalone and contextual probes compile modules one at a time, so they run
# in a spawn process pool; one module (or PCC_FALLBACK_PHASE_JOBS=1) stays in
# this process. The multi-file phase is one compile with the pipeline's own
# frontend workers. The contextual probe covers every closure module.
_PHASE_JOBS_ENV = "PCC_FALLBACK_PHASE_JOBS"
_DEFAULT_PHASE_JOBS = 8


def _phase_jobs(work_items: int) -> int:
    raw = os.environ.get(_PHASE_JOBS_ENV, "").strip()
    if raw:
        jobs = int(raw)
        if jobs < 1:
            raise ValueError(f"{_PHASE_JOBS_ENV} must be positive, got {raw!r}")
    else:
        jobs = min(_DEFAULT_PHASE_JOBS, os.cpu_count() or 1)
    return max(1, min(jobs, work_items))


def _spawn_pool(jobs: int):
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor

    # Workers inherit sys.path, so they import this module and pcc as we do.
    return ProcessPoolExecutor(
        max_workers=jobs, mp_context=multiprocessing.get_context("spawn")
    )


def _contextual_chunk_counts(srcs, mods, chunk, ir_scaffold_mode):
    from pcc.frontends.python.pipeline import (
        compile_contextual_per_module_fallback_counts,
    )

    return compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        chunk,
        ir_scaffold_mode=ir_scaffold_mode,
    )


def _contextual_per_module_counts(srcs, mods, *, ir_scaffold_mode: str):
    ordered = list(mods)
    if not ordered:
        return {}
    jobs = _phase_jobs(len(ordered))
    if jobs == 1:
        return _contextual_chunk_counts(srcs, mods, ordered, ir_scaffold_mode)
    # Each worker builds the closed-world context once for its share.
    chunks = [ordered[index::jobs] for index in range(jobs)]
    merged = {}
    with _spawn_pool(jobs) as pool:
        futures = [
            pool.submit(_contextual_chunk_counts, srcs, mods, chunk, ir_scaffold_mode)
            for chunk in chunks
        ]
        for future in futures:
            merged.update(future.result())
    return {mod: merged[mod] for mod in ordered if mod in merged}


def test_pipeline_and_codegen_host_contract_do_not_drift():
    """The contextual probe and type inference must share one host table.

    A stale duplicate table lets ``pipeline.py`` identify a helper as
    contextual while ``type_infer.py`` still gives that helper a host type
    that lacks the accessed ``L1CodeGen`` member. That turns cross-module
    static host references back into ``py_cpy_getattr``/``py_cpy_call``.
    """
    from pcc.frontends.python import pipeline
    from pcc.frontends.python.codegen import host_contract

    assert (
        pipeline.l1_codegen_lowering_host_contract()
        == host_contract.l1_codegen_lowering_host_contract()
    )
    assert (
        pipeline.per_module_probe_policy("pcc.frontends.python.codegen.layer1_init")
        == host_contract.PROBE_POLICY_CONTEXTUAL_MIXIN
    )

    from pcc.frontends.python.codegen.layer1_support import (
        _default_native_module_exports,
    )

    for module_name in (
        "pcc.frontends.python.pipeline",
        "pcc.frontends.python.codegen.layer1_entrypoints",
        "pcc.driver.cli_bootstrap",
        "pcc.driver.cli_contract",
        "unrelated.module",
    ):
        assert pipeline._module_uses_default_native_exports(module_name) == (
            _default_native_module_exports(module_name) is not None
        )

    exports = _default_native_module_exports(
        "pcc.frontends.python.codegen.layer1_entrypoints"
    )
    assert exports is not None
    assert exports["pcc.diagnostics"]["DiagnosticSpan"]["field_names"] == (
        "file",
        "line",
        "col",
        "end_line",
        "end_col",
    )


def test_self_backend_data_plane_uses_closed_world_probe_policy():
    """Self-backend siblings need exports, never an L1CodeGen host binding."""
    from pcc.frontends.python import pipeline
    from pcc.frontends.python.codegen import host_contract

    modules = (
        "pcc.backend.self_backend_kernel",
        "pcc.backend.self_backend_precise_stackmaps",
        "pcc.backend.arm64_asm_driver",
        "pcc.backend.arm64_encode",
        "pcc.backend.native_object",
        "pcc.backend.macho_spec",
    )
    for module_name in modules:
        assert (
            pipeline.per_module_probe_policy(module_name)
            == host_contract.PROBE_POLICY_CLOSED_WORLD
        )
        assert pipeline.contextual_host_for_module(module_name) == ""
    assert pipeline.contextual_per_module_modules(modules) == list(modules)


def test_self_backend_native_data_plane_closed_world_fallback_zero():
    """The migrated kernel consumers are native with their real schemas."""
    import importlib.util as _imputil

    from pcc.frontends.python.pipeline import (
        compile_contextual_per_module_fallback_counts,
    )

    spec = _imputil.spec_from_file_location(
        "_probe_native_data_plane_fallbacks",
        str(_REPO_ROOT / "scripts" / "probe_stage1_closure.py"),
    )
    probe_mod = _imputil.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    srcs, mods = probe_mod._tightened_closure(
        str(_REPO_ROOT / "pcc" / "__main__.py")
    )
    targets = {
        "pcc.backend.self_backend_aarch64_darwin_flow",
        "pcc.backend.self_backend_aarch64_darwin_materialize",
        "pcc.backend.self_backend_aarch64_darwin_regalloc",
        "pcc.backend.self_backend_emit",
        "pcc.backend.self_backend_kernel",
        "pcc.backend.self_backend_precise_stackmaps",
        "pcc.backend.self_backend_stackprep",
        "pcc.backend.self_backend_target_passes",
        "pcc.backend.self_backend_verify",
    }

    counts = compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        targets,
        ir_scaffold_mode="on",
    )

    assert counts == {module_name: 0 for module_name in targets}


def test_native_object_encoding_closed_world_fallback_zero(tmp_path):
    """Owned encoding siblings consume actual arena/relocation export schemas."""
    from scripts.probe_stage1_closure import _tightened_closure
    from pcc.frontends.python.pipeline import compile_contextual_per_module_fallback_counts

    srcs, mods = _tightened_closure(str(_REPO_ROOT / "pcc" / "__main__.py"))
    targets = {
        "pcc.backend.arm64_asm_driver",
        "pcc.backend.arm64_encode",
        "pcc.backend.native_object",
        "pcc.backend.macho_spec",
    }
    assert targets <= set(mods)
    counts = compile_contextual_per_module_fallback_counts(
        srcs, mods, targets, ir_scaffold_mode="on",
        emit_ir_dir=str(tmp_path),
    )
    assert counts == {name: 0 for name in targets}


def test_pipeline_feature_surfaces_remain_native_in_real_context(tmp_path):
    """Standalone import artifacts must have real native feature bodies."""
    from scripts.probe_stage1_closure import _tightened_closure
    from pcc.frontends.python.pipeline import compile_contextual_per_module_fallback_counts

    owners = {
        "pcc.frontends.python.pipeline_context": "build_closed_world_context",
        "pcc.frontends.python.pipeline_closed_world": "_closed_world_module_dependencies",
        "pcc.frontends.python.pipeline_frontend_parallel": "_load_noop_action_result",
        "pcc.frontends.python.pipeline_frontend_worker_execution": "run_codegen_worker",
    }
    srcs, mods = _tightened_closure(str(_REPO_ROOT / "pcc" / "__main__.py"))
    counts = compile_contextual_per_module_fallback_counts(
        srcs, mods, set(owners), ir_scaffold_mode="on",
        emit_ir_dir=str(tmp_path),
    )
    assert counts == {name: 0 for name in owners}
    for module, name in owners.items():
        text = (tmp_path / (module.replace(".", "_") + ".ll")).read_text()
        symbol = "user_" + module.replace(".", "_") + "_" + name
        body = re.search(
            r"^define[^\n]*@" + re.escape(symbol)
            + r"\([^\n]*\n(.*?)^\}", text, re.MULTILINE | re.DOTALL,
        )
        assert body is not None, symbol
        assert "strict.nolib.stub" not in body.group(1), symbol
        assert "@py_cpy_" not in body.group(1), symbol


def test_l1_codegen_host_contract_covers_constructor_state_fields():
    """Keep L1CodeGen's constructor fields in the contextual host schema."""
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_ATTRS
    from pcc.frontends.python.codegen.layer1_init import Layer1InitMixin

    source = textwrap.dedent(inspect.getsource(Layer1InitMixin._init_l1_state))
    tree = ast.parse(source)
    assigned = set()
    for node in ast.walk(tree):
        targets = []
        if isinstance(node, ast.Assign):
            targets = list(node.targets)
        elif isinstance(node, ast.AnnAssign):
            targets = [node.target]
        for target in targets:
            if (
                isinstance(target, ast.Attribute)
                and isinstance(target.value, ast.Name)
                and target.value.id == "self"
            ):
                assigned.add(target.attr)

    missing = sorted(assigned.difference(L1_CODEGEN_HOST_ATTRS))
    assert not missing


def _l1_codegen_mixin_classes():
    """Every class whose methods run with ``self`` being the L1CodeGen host.

    Walks L1CodeGen's bases and the mixin stack's bases transitively so a new
    direct base (not only stack members) is covered.
    """
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    seen = []
    pending = list(L1CodeGen.__bases__)
    while pending:
        cls = pending.pop()
        if cls is object or cls in seen:
            continue
        seen.append(cls)
        pending.extend(cls.__bases__)
    return seen


def test_l1_codegen_host_contract_covers_every_mixin_self_state():
    """Any ``self.<attr>`` a host mixin writes must be a contract attribute.

    Under the self-hosted stage the mixin's ``self`` is the L1CodeGen host, and
    a contract attribute is stored at its contract slot.  An attribute a mixin
    writes but the contract does not list is stored at the mixin's OWN field
    index instead, aliasing whichever host slot shares that number: the
    debug-info mixin's ``_di_file``/``_di_compile_unit``/``_di_scope``/
    ``_di_subprograms`` landed on host slots 0-3 and turned
    ``_active_handler_excs`` into a 401-entry dict inside pcc1.
    """
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_ATTRS

    missing: dict[str, set[str]] = {}
    for cls in _l1_codegen_mixin_classes():
        try:
            source = textwrap.dedent(inspect.getsource(cls))
        except (OSError, TypeError):
            continue
        tree = ast.parse(source)
        written = set()
        for node in ast.walk(tree):
            targets = []
            if isinstance(node, ast.Assign):
                targets = list(node.targets)
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            elif isinstance(node, ast.AugAssign):
                targets = [node.target]
            for target in targets:
                if (
                    isinstance(target, ast.Attribute)
                    and isinstance(target.value, ast.Name)
                    and target.value.id == "self"
                ):
                    written.add(target.attr)
        gap = written.difference(L1_CODEGEN_HOST_ATTRS)
        if gap:
            missing[cls.__name__] = gap
    assert not missing, (
        "host mixin state outside L1_CODEGEN_HOST_ATTRS (aliases host slots "
        "under pcc1): " + repr(missing)
    )


def test_l1_codegen_lambda_counters_are_initialized():
    """Fixed-layout pcc1 instances must not expose NULL lazy counters."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_ast import Module

    codegen = L1CodeGen(Module(name="lambda_counter_probe", body=[]))

    assert codegen._native_lambda_func_counter == 0
    assert codegen._native_lambda_callback_counter == 0
    assert codegen._lambda_counter == []


def test_l1_codegen_static_literal_counters_are_initialized():
    """Fixed-layout pcc1 instances cannot rely on missing-attribute defaults."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_ast import Module

    codegen = L1CodeGen(Module(name="static_literal_counter_probe", body=[]))

    assert codegen._static_agg_counter == 0
    assert codegen._static_dict_counter == 0
    assert codegen._static_seq_counter == 0


def test_l1_codegen_scaffold_binding_tables_are_initialized():
    """Self-hosted fixed-layout scaffold slots must start as containers."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_ast import Module

    codegen = L1CodeGen(Module(name="scaffold_binding_probe", body=[]))

    assert codegen._extern_bindings == {}
    assert codegen._unsafe_bindings == {}
    assert codegen._extern_decls == {}


def test_l1_codegen_class_attr_mutation_state_is_initialized():
    """pcc1 fixed-layout codegen must retain class-attr invalidation state."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_ast import Module

    codegen = L1CodeGen(Module(name="class_attr_state_probe", body=[]))

    assert codegen._class_attr_runtime_state == {}
    assert codegen._class_attr_mutation_in_loop_depth == 0


def test_l1_codegen_active_handler_stack_is_initialized():
    """pcc1 fixed-layout codegen must observe handler-stack push/pop state."""
    from pcc.frontends.python.codegen.layer1 import L1CodeGen
    from pcc.frontends.python.py_ast import Module

    codegen = L1CodeGen(Module(name="active_handler_stack_probe", body=[]))

    assert codegen._active_handler_excs == []


def test_pipeline_contextual_cross_module_exports_stay_clean():
    """Focused regression for stale frontend closure export metadata.

    ``pipeline.py`` is now a facade over many sibling owner modules.  A raw
    standalone probe intentionally lacks those siblings' export context and
    is tracked only by the action/plumbing diagnostic ratchet.  The production
    multi-file path supplies the contextual host contract; that exact mode
    must resolve every cross-module helper without a CPython bridge.
    """
    import importlib.util as _imputil

    from pcc.frontends.python.pipeline import (
        compile_contextual_per_module_fallback_counts,
    )

    spec = _imputil.spec_from_file_location(
        "_probe_stage1_pipeline_context",
        str(_REPO_ROOT / "scripts" / "probe_stage1_closure.py"),
    )
    probe_mod = _imputil.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    srcs, mods = probe_mod._tightened_closure(
        str(_REPO_ROOT / "pcc" / "__main__.py")
    )
    target = "pcc.frontends.python.pipeline"
    counts = compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        {target},
        ir_scaffold_mode="on",
    )

    assert counts[target] == 0


def test_pipeline_subprocess_run_kwargs_resolve_without_cpython_bridge():
    """Keep statement-only ``subprocess.run`` on the native process ABI.

    The full per-module ratchet caught this only after compiling all of
    ``pipeline.py``.  Preserve the exact ingredients that regressed in a small
    canary: an imported-module alias, a starred argv tail, a computed boolean
    keyword, and the timeout helper.  These calls intentionally discard
    ``CompletedProcess``; they must lower through ``py_subprocess_run*`` and
    never materialize ``py_cpy_import/getattr/call_kw``.
    """
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    source = textwrap.dedent(
        """
        import subprocess as process

        def invoke(make_cmd: list[str], verbose: bool, seconds: int) -> None:
            process.run(
                ["sh", "-c", "true", *make_cmd],
                check=True,
                capture_output=not verbose,
            )
            process.run(make_cmd, check=True, timeout=seconds)
        """
    )
    module_name = "pcc.frontends.python.pipeline"
    typed = infer_module(parse_and_lift(source, "subprocess_probe.py", module_name))
    gen = L1CodeGen(
        typed,
        emit_cpy_main_exitcode=False,
        ir_scaffold_mode="on",
    )
    # Match the strict_no_libpython=True contextual closure immediately
    # above. Compatibility mode correctly permits a CPython provider for
    # computed capture_output; that is not this native canary's pipeline.
    ir_text = str(gen.generate(typed))

    assert "@py_subprocess_run(" in ir_text
    assert "@py_subprocess_run_timeout(" in ir_text
    assert _count_py_cpy_calls(ir_text) == 0


def test_capi_export_anchor_nm_fallback_keeps_native_stdout_contract(
    tmp_path: Path,
    monkeypatch,
):
    """The nm fallback must capture output without ``CompletedProcess``."""
    from pcc.frontends.python import pipeline

    # Not a pcc runtime archive: no verified inventory, so the nm scan runs.
    archive = tmp_path / "libforeign_capi.a"
    observed = {}

    def fake_check_output(command, **kwargs):
        observed["command"] = command
        observed["kwargs"] = kwargs
        return (
            "00000000 T PyLong_FromLong\n"
            "00000010 T _PyObject_Call\n"
            "00000020 T helper\n"
            "         U PyErr_SetString\n"
            "00000000 T PyLong_FromLong\n"
        )

    monkeypatch.setattr(pipeline.subprocess, "check_output", fake_check_output)
    monkeypatch.setattr(pipeline, "_host_python_command", lambda: "/host/python")
    monkeypatch.setattr(
        pipeline.subprocess,
        "run",
        lambda *_args, **_kwargs: pytest.fail("nm fallback used subprocess.run"),
    )

    assert pipeline._capi_export_anchor_symbols(str(archive)) == [
        "PyLong_FromLong",
        "_PyObject_Call",
    ]
    assert observed["command"][:2] == ["/host/python", "-c"]
    assert "timeout=120" in observed["command"][2]
    assert observed["command"][3] == str(archive)
    assert observed["kwargs"] == {"text": True}


def test_cli_bootstrap_package_schema_static_imports_stay_native():
    """Keep the standalone bootstrap CLI independent of libpython bridges.

    Package behavior helpers live in ``pcc.package.schema`` and are compiled
    into the closed-world bootstrap normally.  The independent per-module
    ratchet still needs their static signatures; otherwise the imported calls
    and every operation on their results regress to ``py_cpy_*``.
    """
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    src = _REPO_ROOT / "pcc" / "driver" / "cli_bootstrap.py"
    with open(src, "r", encoding="utf-8") as f:
        source = f.read()
    ast_mod = parse_and_lift(source, str(src), "pcc.driver.cli_bootstrap")
    typed = infer_module(ast_mod)
    codegen = L1CodeGen(
        typed,
        emit_cpy_main_exitcode=False,
        ir_scaffold_mode="on",
    )
    # The bootstrap CLI is compiled with libpython disabled.
    ir_text = str(codegen.generate(typed))
    assert _count_py_cpy_calls(ir_text) == 0


def test_cli_worker_static_exports_match_owned_provider_signatures():
    from pcc.frontends.python.codegen.layer1_support import (
        _PCC_FRONTEND_STATIC_NATIVE_EXPORTS,
    )

    for module_name in (
        "pcc.frontends.python.native_deferred",
        "pcc.frontends.python.preload_delta_worker",
    ):
        source = _REPO_ROOT.joinpath(*module_name.split(".")).with_suffix(".py")
        definition = next(
            node
            for node in ast.parse(source.read_text(encoding="utf-8")).body
            if isinstance(node, ast.FunctionDef) and node.name == "run"
        )
        declared = _PCC_FRONTEND_STATIC_NATIVE_EXPORTS[module_name]["run"]
        assert tuple(arg["name"] for arg in declared["call_sig"]) == tuple(
            argument.arg for argument in definition.args.args
        )
        types = {None: ("dyn",), "str": ("str",), "int": ("int", 64, True)}
        assert declared["param_types"] == tuple(
            types[ast.unparse(argument.annotation) if argument.annotation else None]
            for argument in definition.args.args
        )
        assert declared["return_ty"] == types[
            ast.unparse(definition.returns) if definition.returns else None
        ]


def test_layer1_constants_cross_module_static_imports_stay_native():
    """Focused regression for ``layer1.py`` static table imports.

    ``layer1.py`` intentionally keeps the literal policy tables in
    ``layer1_constants.py`` and re-exports them as class-local attributes on
    ``L1CodeGen``. Raw single-module codegen must still see those imports as
    native module bindings; otherwise the split silently reintroduces
    ``py_cpy_import`` / ``py_cpy_getattr`` for static tables.
    """
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    src = _REPO_ROOT / "pcc" / "frontends" / "python" / "codegen" / "layer1.py"
    with open(src, "r", encoding="utf-8") as f:
        source = f.read()
    ast_mod = parse_and_lift(
        source,
        str(src),
        "pcc.frontends.python.codegen.layer1",
    )
    typed = infer_module(ast_mod)
    codegen = L1CodeGen(
        typed,
        emit_cpy_main_exitcode=False,
        ir_scaffold_mode="on",
    )
    ir_text = str(codegen.generate(typed))
    layer1_constant_fallbacks = [
        line
        for line in ir_text.splitlines()
        if "layer1_constants" in line and "@py_cpy_" in line
    ]
    assert layer1_constant_fallbacks == []
    provider_name = "pcc.frontends.python.codegen.layer1_constants"
    consumer_name = "pcc.frontends.python.codegen.layer1"
    provider = src.with_name("layer1_constants.py")
    provider_typed = infer_module(parse_and_lift(
        provider.read_text(encoding="utf-8"), str(provider), provider_name,
    ))
    provider_ir = str(L1CodeGen(
        provider_typed, emit_cpy_main_exitcode=False, ir_scaffold_mode="on",
    ).generate(provider_typed))
    from pcc.frontends.python.codegen.layer1_constants import IR_RUNTIME_COMPAT_MODULE

    def encoded(value):
        return "".join(chr(92) + format(byte, "02X")
                       for byte in value.encode() + bytes((0,)))

    def strings(ir, value, prefix=""):
        return {
            line.split(" =", 1)[0]
            for line in ir.splitlines()
            if line.startswith("@" + prefix) and 'c"' + encoded(value) + '"' in line
        }

    def main(ir):
        return re.search(r"(?ms)^define i32 @main\([^\n]*\) \{\n(.*?)^\}", ir).group(1)

    def alternatives(values):
        assert values
        return "(?:" + "|".join(map(re.escape, sorted(values))) + ")"

    provider_main = main(provider_ir)
    key = "IR_RUNTIME_COMPAT_MODULE"
    provider_root = "@.modvar." + provider_name.replace(".", "_") + "." + key
    consumer_root = "@.modvar." + consumer_name.replace(".", "_") + "." + key
    # Prove the literal is actually published by the native provider, not
    # merely present in its IR as a declaration or unrelated constant.
    literal = alternatives(strings(provider_ir, IR_RUNTIME_COMPAT_MODULE, ".pystr.obj."))
    provider_module = alternatives(strings(provider_ir, provider_name))
    provider_key = alternatives(strings(provider_ir, key))
    provider_publish = (
        r"@pcc_gc_frame_enter\(ptr [^,\n]+, ptr " + re.escape(provider_root) + r"\).*?"
        r"@pcc_gc_store_root\(ptr " + re.escape(provider_root) + r", ptr (?P<literal>"
        + literal + r")\).*?"
        r"@py_module_attr_set\(ptr " + provider_module
        + r", ptr getelementptr[^\n]*" + provider_key + r",[^\n]*\), ptr (?P=literal)\)"
    )
    assert re.search(provider_publish, provider_main, re.S), "provider did not publish the literal"

    # Follow a live native import and its registered operand roots into the
    # authoritative consumer module table, then into L1CodeGen's class body.
    # The old standalone literal-in-consumer expectation incorrectly rejected
    # this native dynamic namespace route.
    consumer_main = main(ir_text)
    provider_names = alternatives(strings(ir_text, provider_name))
    consumer_names = alternatives(strings(ir_text, consumer_name))
    consumer_keys = alternatives(strings(ir_text, key))
    class_keys = alternatives(strings(ir_text, "_" + key))
    class_names = alternatives(strings(ir_text, "L1CodeGen", ".class_name."))
    ssa = r"%[^,\s()]+"
    def capture(name):
        return "(?P<" + name + ">" + ssa + ")"
    def ref(name):
        return "(?P=" + name + ")"
    def enter(slot):
        # The local frame entry may carry its frame map (_mapped).
        return r"@pcc_gc_frame_enter_lifo_local(?:_mapped)?\(ptr [^,\n]+, ptr " + capture(slot) + r"\)"
    def call(result, name, args):
        return capture(result) + r" = call [^\n]*@" + name + r"\(" + args + r"\)"
    def store(value, slot):
        return r"store ptr " + ref(value) + ", ptr " + ref(slot) + r"\n"
    def load(value, slot):
        return capture(value) + r" = load ptr, ptr " + ref(slot) + r"\n"
    def gep(value, names):
        return capture(value) + r" = getelementptr[^\n]*ptr " + names + r",[^\n]*\n"

    import_pattern = ".*?".join((
        gep("provider_name", provider_names),
        enter("module_slot"),
        call("module", "py_compiled_module_import_by_name", "ptr " + ref("provider_name")),
        store("module", "module_slot"),
        enter("member_slot"),
        load("current_module", "module_slot"),
        call("member", "py_obj_getattr", "ptr " + ref("current_module")
             + r", ptr getelementptr[^\n]*" + consumer_keys + r",[^\n]*\)"),
        store("member", "member_slot"),
        load("current_member", "member_slot"),
        r"@pcc_gc_store_root\(ptr " + re.escape(consumer_root) + ", ptr " + ref("current_member") + r"\)",
        r"@py_module_attr_set\(ptr " + consumer_names + r", ptr getelementptr[^\n]*"
        + consumer_keys + r",[^\n]*\), ptr " + ref("current_member") + r"\)",
    ))
    imported = re.search(import_pattern, consumer_main, re.S)
    assert imported, "native import did not publish the provider member"

    class_pattern = ".*?".join((
        gep("class_name", class_names),
        call("class_object", "py_class_new", "ptr " + ref("class_name") + r",[^\n]*"),
        r"@pcc_gc_store_root\(ptr " + capture("class_slot") + ", ptr " + ref("class_object") + r"\)",
        r"@pcc_gc_frame_enter_lifo_local(?:_mapped)?\(ptr [^,\n]+, ptr " + ref("class_slot") + r"\)",
        enter("value_slot"),
        gep("consumer_name", consumer_names),
        call("current_value", "py_module_attr_get(?:_site)?",
             r"(?:ptr @[^,\n]+, )?ptr " + ref("consumer_name") + ", ptr " + consumer_keys),
        store("current_value", "value_slot"),
        gep("class_key", class_keys),
        load("class_receiver", "class_slot"),
        load("class_value", "value_slot"),
        r"@py_class_setattr_raw\(ptr " + ref("class_receiver") + ", ptr " + ref("class_key")
        + ", ptr " + ref("class_value") + r"\)",
    ))
    published = re.search(class_pattern, consumer_main[imported.end():], re.S)
    assert published, "imported native constant did not reach the class namespace"

    # Negative witnesses: unrelated provider/key/root/value cannot satisfy the
    # same native data-flow assertions just by leaving declarations intact.
    assert not re.search(provider_publish, provider_main.replace(
        "ptr " + provider_root + ", ptr ", "ptr @unrelated.root, ptr ",
    ), re.S)
    assert not re.search(import_pattern, consumer_main.replace(
        "ptr " + imported["provider_name"] + ")", "ptr null)",
    ), re.S)
    assert not re.search(import_pattern, consumer_main.replace(
        "ptr " + imported["current_member"] + ")", "ptr null)",
    ), re.S)
    assert not re.search(class_pattern, consumer_main[imported.end():].replace(
        "ptr " + published["class_value"] + ")", "ptr null)",
    ), re.S)
    assert not re.search(class_pattern, consumer_main[imported.end():].replace(
        "ptr " + published["class_key"] + ",", "ptr null,",
    ), re.S)


def test_native_module_constant_bindings_are_contextual_host_state():
    """Keep imported literals on the real ``L1CodeGen`` host object.

    Contextual mixins use this table to carry ``from sibling import CONST``
    bindings from import lowering to Name lowering.  If it is absent from the
    closed-world host contract, compiled-stage ``setattr`` can bind the table
    to an unrelated field and module-top class assignments observe ``None``.
    """
    from pcc.frontends.python.codegen.host_contract import L1_CODEGEN_HOST_ATTRS
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    assert "_native_module_constant_bindings" in L1_CODEGEN_HOST_ATTRS
    assert hasattr(L1CodeGen, "_init_l1_state")


def _standalone_module_counts(src, mod, ir_scaffold_mode):
    """Codegen one module alone: (total, actions, plumbing), or None."""
    from pcc.frontends.python import type_infer as _type_infer
    from pcc.frontends.python.codegen import layer1 as _layer1
    from pcc.frontends.python.py_lift import parse_and_lift

    try:
        with open(src, "r", encoding="utf-8") as f:
            source = f.read()
        ast_mod = parse_and_lift(source, src, mod)
        typed = _type_infer.infer_module(ast_mod)
        cg = _layer1.L1CodeGen(
            typed,
            emit_cpy_main_exitcode=False,
            ir_scaffold_mode=ir_scaffold_mode,
        )
        ir = cg.generate(typed)
        classified = _classify_py_cpy_calls(str(ir))
    except Exception:
        return None
    return classified["total"], classified["actions"], classified["plumbing"]


def _per_module_counts(srcs, mods, *, ir_scaffold_mode: str):
    """Compile only the independent modules, preserving action classification."""
    live_progress = os.environ.get("PCC_TEST_LIVE_PROGRESS") == "1"
    module_count = len(srcs)
    jobs = _phase_jobs(module_count)
    done = 0

    def progress(mod):
        nonlocal done
        done += 1
        if live_progress:
            print(
                f"[fallback:{ir_scaffold_mode}] per-module "
                f"{done}/{module_count} {mod}",
                flush=True,
            )

    counts = {}
    if jobs == 1:
        for src, mod in zip(srcs, mods):
            counts[mod] = _standalone_module_counts(src, mod, ir_scaffold_mode)
            progress(mod)
    else:
        from concurrent.futures import as_completed

        # Largest sources first, so no big module starts last.
        order = sorted(
            range(module_count), key=lambda index: -os.path.getsize(srcs[index])
        )
        with _spawn_pool(jobs) as pool:
            futures = {
                pool.submit(
                    _standalone_module_counts,
                    srcs[index],
                    mods[index],
                    ir_scaffold_mode,
                ): mods[index]
                for index in order
            }
            for future in as_completed(futures):
                counts[futures[future]] = future.result()
                progress(futures[future])

    per_module: dict[str, int] = {}
    per_module_actions: dict[str, int] = {}
    per_module_plumbing: dict[str, int] = {}
    per_module_ok = 0
    for mod in mods:
        row = counts[mod]
        if row is None:
            per_module[mod] = -1
            per_module_actions[mod] = -1
            per_module_plumbing[mod] = -1
            continue
        per_module[mod], per_module_actions[mod], per_module_plumbing[mod] = row
        per_module_ok += 1
    if live_progress:
        print(f"[fallback:{ir_scaffold_mode}] per-module complete", flush=True)
    return {
        "per_module_ok": per_module_ok,
        "per_module": per_module,
        "per_module_actions": per_module_actions,
        "per_module_plumbing": per_module_plumbing,
    }


def _load_closure_probe():
    import importlib.util as _imputil

    spec = _imputil.spec_from_file_location(
        "_probe_stage1_closure",
        str(_REPO_ROOT / "scripts" / "probe_stage1_closure.py"),
    )
    probe_mod = _imputil.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    return probe_mod


def _multi_file_counts(srcs, mods, *, ir_scaffold_mode: str):
    """Compile only the complete bundle under the original temporary mode."""
    probe_mod = _load_closure_probe()
    live_progress = os.environ.get("PCC_TEST_LIVE_PROGRESS") == "1"
    module_count = len(srcs)
    # The multi-file path doesn't take an ir_scaffold_mode kw today;
    # set the env var the pipeline reads so multi-file inherits the
    # mode for the duration of the call.
    saved = os.environ.get("PCC_IR_SCAFFOLD")
    saved_passes = os.environ.get("PCC_PYTHON_IR_PASSES")
    if ir_scaffold_mode == "on":
        os.environ["PCC_IR_SCAFFOLD"] = "on"
    else:
        os.environ.pop("PCC_IR_SCAFFOLD", None)
    # This gate counts frontend-emitted ``py_cpy_*`` calls.  The Python IR
    # pass subprocess can dominate or hang on very large closure IR and is
    # covered by separate IR-pass tests, so keep the fallback ratchet focused
    # on raw codegen output.
    os.environ["PCC_PYTHON_IR_PASSES"] = "off"
    try:
        if live_progress:
            print(
                f"[fallback:{ir_scaffold_mode}] multi-file "
                f"{module_count} modules",
                flush=True,
            )
        multi_ok, ir_text, multi_error = probe_mod._try_full_multi_compile(srcs, mods)
    finally:
        if saved is None:
            os.environ.pop("PCC_IR_SCAFFOLD", None)
        else:
            os.environ["PCC_IR_SCAFFOLD"] = saved
        if saved_passes is None:
            os.environ.pop("PCC_PYTHON_IR_PASSES", None)
        else:
            os.environ["PCC_PYTHON_IR_PASSES"] = saved_passes
    split = {"total": None, "bridge": None, "non_bridge": None}
    if multi_ok:
        from pcc.frontends.python.pipeline_context import count_py_cpy_fallback_calls

        # A function that needed CPython compiles to its fail-closed stub
        # rather than keeping its py_cpy_* calls: count both.
        bridge = _split_py_cpy_calls(ir_text)["bridge"]
        total = count_py_cpy_fallback_calls(ir_text)
        split = {"total": total, "bridge": bridge, "non_bridge": total - bridge}
    if live_progress:
        print(f"[fallback:{ir_scaffold_mode}] multi-file complete", flush=True)
    return {
        "multi_ok": multi_ok,
        "multi_error": multi_error,
        "total_fallbacks": split["total"],
        "bridge_calls": split["bridge"],
        "non_bridge_fallbacks": split["non_bridge"],
        "ir_lines": ir_text.count("\n") if multi_ok else 0,
    }


class _ClosureCompileResults(dict):
    """Evaluate and cache only the phase requested by an existing assertion."""

    def __init__(self, srcs, mods, *, ir_scaffold_mode: str):
        super().__init__(files=len(srcs), module_names=tuple(mods))
        self._srcs = srcs
        self._mods = mods
        self._mode = ir_scaffold_mode

    def __missing__(self, key):
        if key in ("per_module_ok", "per_module", "per_module_actions", "per_module_plumbing"):
            phase = _per_module_counts(self._srcs, self._mods, ir_scaffold_mode=self._mode)
        elif key in ("multi_ok", "multi_error", "total_fallbacks", "bridge_calls", "non_bridge_fallbacks", "ir_lines"):
            phase = _multi_file_counts(self._srcs, self._mods, ir_scaffold_mode=self._mode)
        elif key == "contextual_per_module":
            live_progress = os.environ.get("PCC_TEST_LIVE_PROGRESS") == "1"
            if live_progress:
                print(f"[fallback:{self._mode}] contextual per-module counts", flush=True)
            counts = _contextual_per_module_counts(
                self._srcs, self._mods, ir_scaffold_mode=self._mode,
            )
            phase = {"contextual_per_module": counts}
            if live_progress:
                print(f"[fallback:{self._mode}] contextual complete", flush=True)
        else:
            raise KeyError(key)
        self.update(phase)
        return self[key]


_CLOSURE_SOURCES = None


def _closure_sources():
    """Discover the closure once; the OFF and ON fixtures share it."""
    global _CLOSURE_SOURCES
    sys.path.insert(0, str(_REPO_ROOT))
    sys.path.insert(0, str(_REPO_ROOT / "scripts"))
    if _CLOSURE_SOURCES is None:
        probe_mod = _load_closure_probe()
        entry = str(_REPO_ROOT / "pcc" / "__main__.py")
        srcs, mods = probe_mod._tightened_closure(entry)
        _CLOSURE_SOURCES = (tuple(srcs), tuple(mods))
    return list(_CLOSURE_SOURCES[0]), list(_CLOSURE_SOURCES[1])


@pytest.fixture(scope="module")
def closure_compile():
    """Cache independently requested tight-closure phases in OFF mode."""
    srcs, mods = _closure_sources()
    return _ClosureCompileResults(srcs, mods, ir_scaffold_mode="off")


@pytest.fixture(scope="module")
def closure_compile_on():
    """Same as ``closure_compile`` but with ir_scaffold_mode='on'."""
    srcs, mods = _closure_sources()
    return _ClosureCompileResults(srcs, mods, ir_scaffold_mode="on")


def _assert_every_module_compiles_standalone(results, label):
    failed = sorted(mod for mod, count in results["per_module"].items() if count == -1)
    assert results["per_module_ok"] == results["files"] and not failed, (
        f"{label} standalone codegen failed for "
        f"{results['files'] - results['per_module_ok']}/{results['files']} "
        f"modules:\n  " + "\n  ".join(failed)
    )


def test_closure_per_module_codegen_passes(closure_compile):
    """Every module in the closure must compile alone, without the other
    modules as context. Its fallbacks are not counted; a failure here is a
    frontend gap in the self-compile path -- fix immediately."""
    _assert_every_module_compiles_standalone(closure_compile, "OFF-mode")


def test_on_mode_closure_per_module_codegen_passes(closure_compile_on):
    _assert_every_module_compiles_standalone(closure_compile_on, "ON-mode")


def test_closure_multi_file_compile_succeeds(closure_compile):
    """The closure must still combine into one IR module."""
    assert closure_compile[
        "multi_ok"
    ], ("multi-file compile regressed; closure no longer assembles\n"
        + closure_compile["multi_error"])


def test_closure_compiles_with_zero_fallbacks(closure_compile):
    """The self-compile leaves nothing to CPython: no ``py_cpy_*`` call and
    no function compiled to its no-libpython stub."""
    actual = closure_compile["total_fallbacks"]
    assert actual is not None, "no IR produced; cannot count fallbacks"
    assert actual == 0, (
        f"the closure compiled with {actual} py_cpy calls or no-libpython "
        f"stubs; expected 0"
    )


def test_every_module_compiles_in_context_with_zero_fallbacks(closure_compile):
    _check_contextual_per_module(
        closure_compile["contextual_per_module"],
        closure_compile["module_names"],
        label="OFF-mode",
    )


def test_fallback_gate_file_states_zero_tolerance():
    """The gate file records the requirement, never a tolerance to
    re-record: every count is 0 and no module has an entry."""
    gate = _load_baseline()

    def numbers(value):
        if isinstance(value, dict):
            for item in value.values():
                yield from numbers(item)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            yield value

    for key in ("totals", "on_mode_totals"):
        assert gate[key] and set(numbers(gate[key])) == {0}, (key, gate[key])
    for key in ("per_module", "contextual_per_module", "on_mode_contextual_per_module"):
        assert gate[key] == {}, key


def test_contextual_for_target_domain_join_cleanup_names_compile():
    """Cleanup loops must not shadow CPython-backed builder temporaries.

    In contextual OFF mode, calls through the host IR builder intentionally
    produce CPython-domain values.  Reusing that temporary's name as a later
    pcc-list loop target asks one stack slot to carry two incompatible object
    domains.  These four helpers only iterate separate cleanup collections, so
    their loop targets must have distinct source bindings.  Strict ON mode
    remains the production zero-fallback contract.
    """
    import importlib.util as _imputil

    from pcc.frontends.python.pipeline import (
        compile_contextual_per_module_fallback_counts,
    )

    spec = _imputil.spec_from_file_location(
        "_probe_contextual_cleanup_target_names",
        str(_REPO_ROOT / "scripts" / "probe_stage1_closure.py"),
    )
    probe_mod = _imputil.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    srcs, mods = probe_mod._tightened_closure(
        str(_REPO_ROOT / "pcc" / "__main__.py")
    )
    targets = {
        "pcc.frontends.python.codegen.lambda_callback_lowering",
        "pcc.frontends.python.codegen.lambda_helpers_lowering",
        "pcc.frontends.python.codegen.native_virtual_thread",
        "pcc.frontends.python.codegen.numeric_builtin_lowering",
    }

    off_counts = compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        targets,
        ir_scaffold_mode="off",
    )
    on_counts = compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        targets,
        ir_scaffold_mode="on",
    )

    assert set(off_counts) == targets
    assert all(count >= 0 for count in off_counts.values()), off_counts
    assert on_counts == {module_name: 0 for module_name in targets}


def test_contextual_valueclass_arity_projection_remains_native():
    """The dynamic struct-arity path must stay inside the strict closure."""
    import importlib.util as _imputil

    from pcc.frontends.python.pipeline import (
        compile_contextual_per_module_fallback_counts,
    )

    spec = _imputil.spec_from_file_location(
        "_probe_contextual_valueclass_arity",
        str(_REPO_ROOT / "scripts" / "probe_stage1_closure.py"),
    )
    probe_mod = _imputil.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    srcs, mods = probe_mod._tightened_closure(
        str(_REPO_ROOT / "pcc" / "__main__.py")
    )
    targets = {
        "pcc.frontends.python.codegen.class_gen",
        "pcc.frontends.python.codegen.type_abi_lowering",
    }

    counts = compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        targets,
        ir_scaffold_mode="on",
    )

    assert counts == {module_name: 0 for module_name in targets}


def test_contextual_frontend_type_tag_aliases_remain_native():
    """Generated compiler tag aliases must not add contextual fallbacks."""
    import importlib.util as _imputil

    from pcc.frontends.python.pipeline import (
        compile_contextual_per_module_fallback_counts,
    )

    spec = _imputil.spec_from_file_location(
        "_probe_contextual_frontend_type_tags",
        str(_REPO_ROOT / "scripts" / "probe_stage1_closure.py"),
    )
    probe_mod = _imputil.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    srcs, mods = probe_mod._tightened_closure(
        str(_REPO_ROOT / "pcc" / "__main__.py")
    )
    targets = {
        "pcc.frontends.python.codegen.compare_membership_lowering",
        "pcc.frontends.python.codegen.dict_lowering",
        "pcc.frontends.python.codegen.guarded_loop_lowering",
        "pcc.frontends.python.codegen.isinstance_lowering",
        "pcc.frontends.python.codegen.list_method_lowering",
        "pcc.frontends.python.codegen.method_call_expression_lowering",
        "pcc.frontends.python.codegen.method_call_lowering",
        "pcc.frontends.python.codegen.name_lowering",
        "pcc.frontends.python.codegen.native_virtual_thread",
        "pcc.frontends.python.codegen.numeric_builtin_lowering",
        "pcc.frontends.python.codegen.set_lowering",
        "pcc.frontends.python.codegen.stmt_misc_lowering",
        "pcc.frontends.python.codegen.string_method_lowering",
    }

    counts = compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        targets,
        ir_scaffold_mode="on",
    )

    assert counts == {module_name: 0 for module_name in targets}


# ---- ON-mode gates -----------------------------------------------------
#
# These mirror the OFF gates above for ir_scaffold_mode='on'.


def test_on_mode_closure_compiles_with_zero_fallbacks(closure_compile_on):
    actual = closure_compile_on["total_fallbacks"]
    assert actual is not None, "no IR produced; cannot count fallbacks"
    assert actual == 0, (
        f"the ON-mode closure compiled with {actual} py_cpy calls or "
        f"no-libpython stubs; expected 0"
    )


def test_on_mode_bridge_calls_are_zero(closure_compile_on):
    actual = closure_compile_on["bridge_calls"]
    assert actual is not None, "no IR produced; cannot count bridge calls"
    assert actual == 0, (
        f"ON-mode CPython bridge calls: {actual}. Bridge calls still require "
        f"libpython, so trading other py_cpy_* calls for them is no progress."
    )


def test_on_mode_non_bridge_fallbacks_are_zero(closure_compile_on):
    actual = closure_compile_on["non_bridge_fallbacks"]
    assert actual is not None, "no IR produced; cannot count non-bridge fallbacks"
    assert actual == 0, (
        f"ON-mode dynamic CPython operations or stubs: {actual}; expected 0"
    )


def test_on_mode_every_module_compiles_in_context_with_zero_fallbacks(
    closure_compile_on,
):
    _check_contextual_per_module(
        closure_compile_on["contextual_per_module"],
        closure_compile_on["module_names"],
        label="ON-mode",
    )


def test_on_mode_isinstance_helper_contextual_fallback_zero(
    closure_compile_on,
):
    """Regression for extracted layer1 helpers.

    ``isinstance_lowering`` is a contextual-host helper module: raw
    single-file inference sees a ``host`` parameter, but the real
    self-host path passes an ``L1CodeGen`` instance. The contextual
    probe must therefore keep ``host.builder`` scaffold calls and
    ``host.class_lowering`` dispatch native.
    """
    actual = closure_compile_on["contextual_per_module"].get(
        "pcc.frontends.python.codegen.isinstance_lowering"
    )
    assert actual == 0


def test_on_mode_assignment_statement_contextual_fallback_zero():
    """Keep AST-use walking inside the self-host-safe helper surface.

    ``assignment_statement_lowering`` is compiled as a contextual L1CodeGen
    mixin. Its literal dispatch analysis must not call host-only dataclasses
    reflection helpers and reintroduce ``py_cpy_*`` into the strict closure.
    """
    import importlib.util as _imputil

    from pcc.frontends.python.pipeline import (
        compile_contextual_per_module_fallback_counts,
    )

    spec = _imputil.spec_from_file_location(
        "_probe_stage1_closure_assignment",
        str(_REPO_ROOT / "scripts" / "probe_stage1_closure.py"),
    )
    probe_mod = _imputil.module_from_spec(spec)
    spec.loader.exec_module(probe_mod)
    entry = str(_REPO_ROOT / "pcc" / "__main__.py")
    srcs, mods = probe_mod._tightened_closure(entry)
    target = "pcc.frontends.python.codegen.assignment_statement_lowering"

    counts = compile_contextual_per_module_fallback_counts(
        srcs,
        mods,
        {target},
        ir_scaffold_mode="on",
    )

    assert counts[target] == 0


def test_marshal_raw_per_module_fallbacks_are_zero():
    """The legacy scaffold-off marshal helper keeps no dynamic action even
    compiled alone."""
    from pcc.frontends.python.py_lift import parse_and_lift
    from pcc.frontends.python.type_infer import infer_module
    from pcc.frontends.python.codegen.layer1 import L1CodeGen

    target = "pcc.frontends.python.codegen.marshal"
    src = _REPO_ROOT / "pcc" / "frontends" / "python" / "codegen" / "marshal.py"
    source = src.read_text(encoding="utf-8")
    typed = infer_module(parse_and_lift(source, str(src), target))
    codegen = L1CodeGen(
        typed,
        emit_cpy_main_exitcode=False,
        ir_scaffold_mode="off",
    )
    actual = _classify_py_cpy_calls(str(codegen.generate(typed)))["actions"]

    assert actual == 0, f"{target}: {actual} dynamic actions; expected 0"


def test_on_mode_user_function_low_ir_helpers_contextual_fallback_zero(
    closure_compile_on,
):
    """Regression for LowIR helper return types in stage1 codegen.

    ``user_function_lowering`` builds LowIR values recursively.  If those
    helpers lose the ``LowValue`` result type, reads such as ``operand.ty``
    become dynamic attribute comparisons and reintroduce ``py_cpy_*`` calls
    into pcc1's strict no-libpython closure.
    """
    actual = closure_compile_on["contextual_per_module"].get(
        "pcc.frontends.python.codegen.user_function_lowering"
    )
    assert actual == 0
