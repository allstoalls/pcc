"""Execution protocol for isolated multi-module frontend workers."""

from __future__ import annotations

import os
import sys
import time

from pcc.frontends.python.codegen.class_override_index import own_class_descendant_facts
from pcc.frontends.python.compiled_module_imports import (
    compiled_module_import_targets_in_globals,
    missing_compiled_module_imports_message,
)
from pcc.frontends.python.library_imports import (
    bind_program_modules, is_settled, library_imports, modules_without_extension,
)
from pcc.frontends.python.module_inputs import ProgramNames
from pcc.frontends.python.pipeline_closed_world import _closed_world_boxed_int_functions, _closed_world_object_globals
from pcc.frontends.python.pipeline_exports import module_export_view
from pcc.frontends.python.pipeline_frontend_workers import small_program
from pcc.frontends.python.worker_resource_plan import publish_worker_resource
from pcc.frontends.python.pipeline_frontend_metadata_worker import (
    run_export_worker, run_summary_worker, _publish_worker_failure,
)


def _note_installed_wheel_failure(exc, phase: int) -> None:
    """Report only the existing worker's import phase and selected source facts."""
    try:
        if not phase:
            return
        expected = os.environ.get("PCC_WHEEL_OBSERVE_PACKAGE", "")
        if (not expected or type(exc).__name__ != "ModuleNotFoundError"
                or os.environ.get("PCC_DIAGNOSTIC_FORMAT", "text") != "text"):
            return
        # -1: unavailable. Do not import the suspect provider or re-run the
        # resolver. Its already-initialized closure root is an observation,
        # not evidence that a particular file was read or an image name bound.
        match = -1
        abi = -1
        try:
            owner = sys.modules.get("pcc.frontends.python.pipeline_dependency_closure")
            selected = getattr(owner, "_PCC_DIR", "")
            if selected:
                match = int(os.path.realpath(selected) == expected)
                abi = int(os.path.isfile(os.path.join(
                    selected, "runtime", "py", "py_abi_constants.py",
                )))
        except Exception:
            pass
        sys.stderr.write("pcc-wheel-worker-v1 phase=" + str(phase)
                         + " root=" + str(match) + " abi=" + str(abi) + "\n")
    except Exception:
        # The original error result and stderr record were already published.
        pass


def _worker_failure(message: str) -> Exception:
    """Use a bootstrap-safe exception inside the isolated worker boundary."""
    return Exception(message)


def _concrete_direct_indexed_target(module, host_target: str):
    """Bind only a placeholder capture to the selected host ABI."""
    if module.triple != "unknown-unknown-unknown":
        return module
    if host_target == "unknown-unknown-unknown":
        raise _worker_failure("direct indexed module has no supported host target")
    from pcc.backend.self_backend_ir import ParsedModule

    return ParsedModule(
        host_target, module.globals_, module.functions, module.type_context
    )


def _direct_owned_pass_names(module_name: str) -> list[str]:
    """Select the same owned tier as ordinary self compilation."""
    from pcc.frontends.python.codegen.debug_info_lowering import debug_info_requested
    from pcc.frontends.python.pipeline_pass_config import (
        owns_passes,
        python_ir_pass_should_skip_module,
        resolve_python_ir_pass_names,
    )

    if debug_info_requested() or python_ir_pass_should_skip_module(module_name):
        return []
    names = resolve_python_ir_pass_names(default_raw="default")
    if names and not owns_passes(names):
        raise _worker_failure("self optimizer does not own requested passes: " + ", ".join(names))
    return names


def _release_direct_frontend_state(codegen, collect: bool = True) -> None:
    """Release frontend-only graphs after the direct module is frozen."""
    frontend_module = codegen.module
    frontend_module._functions.clear()
    frontend_module._globals.clear()
    frontend_module.globals.clear()
    codegen.functions.clear()
    codegen.runtime.clear()
    codegen.env.clear()
    codegen._module_globals.clear()
    codegen._module_global_init_flags.clear()
    codegen._funcdef_functions.clear()
    codegen._native_symbol_funcdefs.clear()
    codegen._native_adapter_bodies.clear()
    codegen._declared_method_adapters.clear()
    codegen._fn_err_exit_blocks.clear()
    codegen._fn_release_blocks.clear()
    codegen._direct_indexed_module = None
    # Function <-> Block and codegen <-> ClassLowering are intentional host
    # object cycles.  The direct backend owns only compact seed/kernel data;
    # collect the now-unreachable frontend graph before it competes for cache.
    if collect:
        import gc

        gc.collect()


def _freeze_worker_survivors() -> None:
    """Exclude what outlives the module loop from later collections.

    Exports for every module, the imported compiler and its caches survive
    each module; re-traversing them in each per-module ``gc.collect()`` was a
    quarter of a host worker's CPU.  Callers freeze only once no module-local
    graph is referenced.
    """
    import gc

    gc.freeze()


def _validate_stage1_checkpoint_worker(manifest, native_worker_executable):
    """Check the original full worker context; a skip mask cannot replace it."""
    from pcc.frontends.python import pipeline_stage1_checkpoint as checkpoint
    from pcc.frontends.python.pipeline_targets import host_target_triple

    root = manifest["checkpoint_root"]
    build_digest = manifest["checkpoint_build_digest"]
    graph_digest = manifest["checkpoint_graph_digest"]
    if (
        native_worker_executable()
        or os.environ.get("PCC_STAGE1_CHECKPOINT_STAGE") != "1"
        or os.environ.get("PCC_STAGE1_CHECKPOINT_DIR") != root
        or os.environ.get("PCC_STAGE1_CHECKPOINT_BUILD") != build_digest
    ):
        raise _worker_failure("Stage1 checkpoint worker owner or identity differs")
    if str(os.environ.get("PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND", "")).strip().lower() not in (
        "1", "true", "yes", "on",
    ):
        raise _worker_failure("Stage1 checkpoint requires frontend release before object validation")
    for name in (
        "PCC_DIRECT_INDEXED_KERNEL_VALIDATE", "PCC_TEXT_INDEXED_KERNEL_EMIT",
        "PCC_DIRECT_INDEXED_SIDECAR",
    ):
        if str(os.environ.get(name, "")).strip().lower() in ("1", "true", "yes", "on"):
            raise _worker_failure("unsupported Stage1 checkpoint route: " + name)
    graph = checkpoint.load_graph(root, build_digest, graph_digest)
    if (
        graph["target"] != host_target_triple()
        or graph["module_names"] != manifest["module_names"]
        or manifest["assigned_indices"] not in graph["original_chunks"]
        or graph["entry_module"] != manifest["entry_module"]
        or graph["sibling_inits"] != list(manifest["sibling_inits"])
        or graph["ir_scaffold_mode"] != manifest["ir_scaffold_mode"]
        or graph["exports_sha256"] != checkpoint.file_sha256(manifest["exports_path"])
        or graph["runtime_path"] != os.path.abspath(str(os.environ.get("PCC_RUNTIME_ARCHIVE", "") or ""))
        or graph["runtime_sha256"] != checkpoint.file_sha256(graph["runtime_path"])
    ):
        raise _worker_failure("Stage1 checkpoint worker graph differs")
    sources = graph["sources"]
    if len(sources) != len(manifest["src_paths"]):
        raise _worker_failure("Stage1 checkpoint source count differs")
    for index, source in enumerate(sources):
        if (
            source["index"] != index
            or source["module_name"] != manifest["module_names"][index]
            or source["source_path"] != os.path.abspath(manifest["src_paths"][index])
            or source["source_sha256"] != checkpoint.file_sha256(source["source_path"])
        ):
            raise _worker_failure("Stage1 checkpoint source identity differs")
    return graph


def _validate_stage1_checkpoint_module_context(manifest, graph, index) -> None:
    from pcc.frontends.python import pipeline_stage1_checkpoint as checkpoint
    from pcc.ir.compat import ir

    # Named struct declarations otherwise survive an earlier module in the
    # shared Context and enter direct capture. Do not silently skip warming it.
    if ir.global_context.identified_types:
        raise _worker_failure(
            "Stage1 checkpoint cannot reuse a shared identified-type context"
        )
    source = graph["sources"][index]
    ast_path = os.path.join(manifest["ast_dir"], "module_" + str(index) + ".json")
    checkpoint.require_compact_ast_wire(ast_path)
    if (
        checkpoint.file_sha256(ast_path) != source["ast_sha256"]
        or checkpoint.file_sha256(source["source_path"]) != source["source_sha256"]
        or _direct_owned_pass_names(manifest["module_names"][index]) != source["passes"]
    ):
        raise _worker_failure("Stage1 checkpoint module inputs changed")


def _stage1_checkpoint_result_line(record, index, module_name, ir_dir, timing):
    ir_path = os.path.join(ir_dir, "module_" + str(index) + ".ll")
    with open(ir_path, "w", encoding="utf-8") as stream:
        stream.write("")
    line = (
        "OK\t" + str(index) + "\t" + module_name
        + "\t" + ("1" if record["needs_libpython"] else "0")
        + "\t" + ("1" if record["needs_native_extension_exports"] else "0")
        + "\t" + str(record["ir_bytes_before_passes"]) + "\t" + ir_path
    )
    if timing:
        # Historical costs stay in the receipt; they are not new attempt CPU.
        line += "\t0\t0\t0"
    return line + "\tPCO\t" + record["artifact_path"] + "\tREUSED\t1"


def _note_worker_module(module_name) -> None:
    """Record the module about to be lowered, keyed by pid.

    Under pcc1 the exception state is not survivable -- `raise ... from` does
    not set `__cause__` and a wrapped message can arrive empty -- so the module
    identity has to be written down BEFORE the work, not recovered afterwards.
    One file per pid, overwritten each time: the last value is where that worker
    died.
    """
    base = ""
    try:
        base = str(os.environ.get("PCC_COMPILE_PROGRESS_FILE", "") or "")
    except Exception:
        base = ""
    if not base:
        return
    try:
        with open(base + "." + str(os.getpid()), "w", encoding="utf-8") as stream:
            stream.write(str(module_name) + "\n")
    except Exception:
        pass


def run_codegen_worker(
    manifest_path: str,
    *,
    read_manifest,
    run_export_worker_callback,
    run_summary_worker_callback,
    worker_timing_enabled,
    native_worker_executable,
    read_native_exports_wire,
    read_native_exports_wire_for_module,
    read_ast_wire,
    build_closed_world_context,
    module_imports_native_extension,
    contextual_host_params_for_module,
    module_uses_default_native_exports,
    copy_native_module_exports,
    closed_world_function_object_exports,
    log,
    ir_needs_libpython,
    safe_exception_text,
    write_worker_error,
    pipeline_error,
    owned_frozen_scope_input: bool = False,
) -> int:
    import gc

    result_path = ""
    wheel_import_phase = 0
    # A module's graphs stay alive until its code is written, so automatic
    # collections walked them again and again to reclaim next to nothing: a
    # tenth of a worker's time, for 3 to 6 % less memory in CPython and more
    # memory in pcc1. What cycles keep is collected between modules, below.
    collector_was_enabled = gc.isenabled()
    gc.disable()
    try:
        worker_timing = worker_timing_enabled()
        manifest_started = time.monotonic_ns() if worker_timing else 0
        manifest = read_manifest(manifest_path)
        manifest_ns = time.monotonic_ns() - manifest_started if worker_timing else 0
        publish_worker_resource("manifest")
        result_path = str(manifest["result_path"])
        job_kind = str(manifest.get("job_kind", "codegen"))
        if job_kind == "export":
            status = run_export_worker_callback(manifest)
            publish_worker_resource("complete" if status == 0 else "failed")
            return status
        if job_kind == "summary":
            status = run_summary_worker_callback(manifest)
            publish_worker_resource("complete" if status == 0 else "failed")
            return status
        wheel_import_phase = 1
        from pcc.frontends.python.type_infer import infer_module
        wheel_import_phase = 2
        from pcc.frontends.python.codegen.layer1 import L1CodeGen
        wheel_import_phase = 3

        src_paths = manifest["src_paths"]
        module_names = manifest["module_names"]
        entry_module = str(manifest["entry_module"])
        sibling_inits = tuple(manifest["sibling_inits"])
        ir_scaffold_mode = str(manifest["ir_scaffold_mode"])
        verbose = bool(manifest["verbose"])
        assigned_indices = manifest["assigned_indices"]
        indexed_sidecar_requested = str(
            os.environ.get("PCC_DIRECT_INDEXED_SIDECAR", "") or ""
        ).strip().lower() in ("1", "true", "yes", "on")
        handoff_request = str(os.environ.get("PCC_INDEXED_HANDOFF_REQUEST", "") or "")
        if handoff_request and (native_worker_executable() or not indexed_sidecar_requested
                                or len(assigned_indices) != 1):
            raise _worker_failure("host indexed handoff requires a host singleton sidecar worker")
        if indexed_sidecar_requested and len(assigned_indices) != 1:
            raise _worker_failure(
                "indexed sidecar output requires a singleton worker manifest"
            )
        ir_dir = str(manifest["ir_dir"])
        exports_path = str(manifest.get("exports_path", "") or "")
        ast_dir = str(manifest.get("ast_dir", "") or "")
        worker_cpu_pc_request = None
        if (os.environ.get("PCC_PROFILE_WORKER_CPU_PC", "") == "1"
                and sys.implementation.name == "pcc"):
            from pcc.frontends.python.pipeline_worker_cpu_sampler import prepare_request
            from pcc.frontends.python.pipeline_targets import host_target_triple

            worker_cpu_pc_request = prepare_request(
                manifest_path, manifest, native=bool(native_worker_executable()),
                ordinary=owned_frozen_scope_input, timing=worker_timing,
                handoff=bool(handoff_request), target=host_target_triple(),
            )
        worker_gc_timing = None
        try:
            if worker_timing and os.environ.get("PCC_PROFILE_WORKER_GC", "") == "1":
                from pcc.frontends.python.pipeline_memory import WorkerGcPhaseTiming

                worker_gc_timing = WorkerGcPhaseTiming()
        except Exception:
            pass
        checkpoint_root = str(manifest.get("checkpoint_root", "") or "")
        checkpoint_graph = None
        checkpoint_skip_indices = []
        if checkpoint_root:
            from pcc.frontends.python import pipeline_stage1_checkpoint as checkpoint

            checkpoint_graph = _validate_stage1_checkpoint_worker(
                manifest, native_worker_executable,
            )
            checkpoint_skip_indices = manifest["checkpoint_skip_indices"]
        from pcc.frontends.python.pipeline_frontend_host_batch import (
            host_codegen_batch_limit, require_empty_host_codegen_context,
            retire_host_codegen_backend_state,
        )

        host_batch_limit = host_codegen_batch_limit(
            os.environ, native_worker=bool(native_worker_executable()),
            indexed_split=bool(handoff_request), checkpoint_root=checkpoint_root,
            action_cache_plan=None, artifact_dir=ir_dir,
        )
        host_batch = host_batch_limit == 2 and len(assigned_indices) > 1
        # What a module leaves in cycles is collected for the modules after it.
        # A process that compiles one module ends instead: its peak is no
        # lower with a collection, which itself lists every tracked object.
        collects = host_batch or (len(assigned_indices) > 1 and not small_program(src_paths))
        if host_batch and (len(assigned_indices) > 2 or not ast_dir or not exports_path):
            raise _worker_failure("host codegen batch requires at most two lazy-AST assignments")
        unique_external_class_preload = None
        indexed_exports = False
        program_names = module_names
        lazy_ast_dir = ""
        # A batch shares its manifest and view. Only attribute these reads
        # to a module when it owns the whole worker.
        input_timing = ""
        if exports_path:
            # One view of the exports whichever interpreter runs the worker:
            # the root's dependency closure plus its contextual host surface.
            # Host workers used to read the whole graph, so for one module and
            # one exports file the host compiler and pcc1 inferred different
            # things (a codegen mixin's ``self`` method call was dynamic under
            # the host and direct under pcc1) and emitted different IR.
            if len(assigned_indices) == 1 or host_batch:
                root_module = module_names[assigned_indices[0]]
                view_started = time.monotonic_ns() if worker_timing else 0
                (
                    native_exports,
                    derived_class_map,
                    unique_external_class_preload,
                    indexed_exports,
                ) = read_native_exports_wire_for_module(
                    exports_path,
                    root_module,
                )
                if host_batch and indexed_exports:
                    # Batch2 reuses the current host legacy/full graph only.
                    # A sparse singleton view has separate global-provider
                    # obligations and cannot silently become a full batch view.
                    raise _worker_failure("host codegen batch requires full-graph export input")
                if indexed_exports:
                    # What a module compiles to depends on the modules it
                    # depends on, not on the rest of the program: inference
                    # finds unique classes among those modules alone.
                    native_exports, derived_class_map = module_export_view(
                        native_exports, derived_class_map, root_module,
                    )
                    if root_module != entry_module:
                        program_names = ProgramNames("program", module_names)
                        sibling_inits = ProgramNames("inits", sibling_inits)
                if worker_timing and len(assigned_indices) == 1:
                    view_ns = time.monotonic_ns() - view_started
                    input_timing = (
                        " manifest_read_ns=" + str(manifest_ns)
                        + " export_view_ns=" + str(view_ns)
                    )
            else:
                native_exports, derived_class_map = read_native_exports_wire(
                    exports_path
                )
            parsed_modules = [None for _source in src_paths]
            parse_ms_by_index = {}
            if ast_dir:
                # Each module's AST is read when the loop reaches it: it must
                # not be alive, or frozen, while other modules are processed.
                lazy_ast_dir = ast_dir
            else:
                from pcc.frontends.python.py_lift import parse_and_lift

                for index in assigned_indices:
                    source_path = src_paths[index]
                    module_name = module_names[index]
                    parse_started = time.monotonic() if worker_timing else 0.0
                    with open(source_path, "r", encoding="utf-8") as stream:
                        source = stream.read()
                    parsed_modules[index] = parse_and_lift(
                        source,
                        source_path,
                        module_name,
                    )
                    if worker_timing:
                        parse_ms_by_index[index] = int(
                            (time.monotonic() - parse_started) * 1000
                        )
        else:
            parse_ms_by_index = {}
            parsed_modules, native_exports, derived_class_map = (
                build_closed_world_context(
                    src_paths,
                    module_names,
                    profile=None,
                    lift_indices=assigned_indices,
                )
            )

        result_lines: list[str] = []
        publish_worker_resource("exports")
        if lazy_ast_dir:
            _freeze_worker_survivors()
        for index in assigned_indices:
            module_name = module_names[index]
            if host_batch:
                require_empty_host_codegen_context()
            if checkpoint_root:
                _validate_stage1_checkpoint_module_context(manifest, checkpoint_graph, index)
                if index in checkpoint_skip_indices:
                    restored = checkpoint.load_module(
                        checkpoint_root, manifest["checkpoint_build_digest"],
                        manifest["checkpoint_graph_digest"], index, module_name,
                        assigned_indices, ir_dir,
                    )
                    if restored is not None:
                        result_lines.append(_stage1_checkpoint_result_line(
                            restored, index, module_name, ir_dir, worker_timing,
                        ))
                        sys.stderr.write(
                            "pcc Stage1 checkpoint reused index=" + str(index)
                            + " module=" + module_name + "\n"
                        )
                        continue
            if lazy_ast_dir:
                parse_started = time.monotonic() if worker_timing else 0.0
                if worker_gc_timing is not None:
                    worker_gc_timing.begin(index, "ast")
                parsed_modules[index] = read_ast_wire(
                    os.path.join(lazy_ast_dir, "module_" + str(index) + ".json")
                )
                if worker_gc_timing is not None:
                    worker_gc_timing.complete(index, "ast")
                if worker_timing:
                    parse_ms_by_index[index] = int(
                        (time.monotonic() - parse_started) * 1000
                    )
            if worker_timing:
                sys.stderr.write(
                    "pcc frontend worker start index="
                    + str(index)
                    + " module="
                    + module_name
                    + " indexed_exports="
                    + ("1" if indexed_exports else "0")
                    + " export_modules="
                    + str(len(native_exports))
                    + "\n"
                )
            ast_module = parsed_modules[index]
            publish_worker_resource("ast:" + str(index))
            imports = library_imports(module_name, src_paths[index])
            needs_native_extension_exports = module_imports_native_extension(
                ast_module,
                native_modules=modules_without_extension(imports, program_names),
                ir_scaffold_mode=ir_scaffold_mode,
                is_package=os.path.basename(src_paths[index]) == "__init__.py",
            )
            external_for_this = {}
            for owner_name, exports in native_exports.items():
                if owner_name != module_name and not is_settled(imports, owner_name):
                    external_for_this[owner_name] = exports
            if host_batch and unique_external_class_preload is None:
                # Reproduce the ordinary legacy singleton's root-excluded
                # preload. Only file/JSON decoding is shared across modules.
                from pcc.frontends.python.type_infer import build_unique_external_class_preload

                unique_external_class_preload = build_unique_external_class_preload(external_for_this)
            infer_ms = 0
            try:
                infer_started = time.monotonic() if worker_timing else 0.0
                if worker_gc_timing is not None:
                    worker_gc_timing.begin(index, "infer")
                typed_module = infer_module(
                    ast_module,
                    external_exports=external_for_this,
                    derived_class_map=derived_class_map,
                    unique_external_class_preload=(
                        unique_external_class_preload
                    ),
                    contextual_host_params=contextual_host_params_for_module(
                        ast_module,
                        module_name,
                    ),
                    own_exports=native_exports.get(module_name),
                )
                if worker_gc_timing is not None:
                    worker_gc_timing.complete(index, "infer")
                publish_worker_resource("infer:" + str(index))
                if worker_timing:
                    infer_ms = int((time.monotonic() - infer_started) * 1000)
                    sys.stderr.write(
                        "pcc frontend worker inferred index="
                        + str(index)
                        + " module="
                        + module_name
                        + " infer_ms="
                        + str(infer_ms)
                        + "\n"
                    )
            except Exception as exc:
                raise _worker_failure(
                    "type_infer["
                    + module_name
                    + "]: "
                    + type(exc).__name__
                    + ": "
                    + safe_exception_text(exc)
                ) from exc
            try:
                _note_worker_module(module_name)
                codegen = L1CodeGen(typed_module, False, ir_scaffold_mode)
                codegen._prefer_native_callable_values = True
                codegen._module_source_path = os.path.abspath(src_paths[index])
                # The source-mode contract is shared with the serial entry.
                # Only modules with a directive candidate need a second source
                # read; ordinary worker inputs keep their existing path.
                from pcc.frontends.python.py_ast import Assign, Name
                for statement in ast_module.body:
                    if (isinstance(statement, Assign) and len(statement.targets) == 1
                            and isinstance(statement.targets[0], Name)
                            and statement.targets[0].ident in (
                                "__pcc_freestanding__", "__pcc_runtime_port__")):
                        from pcc.frontends.python.pipeline_freestanding import (
                            source_declares_freestanding_module, source_declares_runtime_port_module,
                        )
                        with open(src_paths[index], "r", encoding="utf-8") as source_stream:
                            mode_source = source_stream.read()
                        codegen._freestanding_module = source_declares_freestanding_module(mode_source)
                        codegen._runtime_port_module = source_declares_runtime_port_module(mode_source)
                        if codegen._freestanding_module:
                            codegen._thread_safepoints_enabled = False
                        del mode_source
                        break
                codegen._skip_program_main = module_name != entry_module
                bind_program_modules(
                    codegen, imports, sibling_inits,
                    program_names if isinstance(program_names, ProgramNames) else set(module_names),
                )
                if module_name == entry_module:
                    from pcc.frontends.python.codegen.module_lifecycle_lowering import owned_program_start_calls
                    codegen._program_start_calls = owned_program_start_calls(src_paths, module_names)
                from pcc.frontends.python.codegen.library_files import linked_library_files
                codegen._linked_library_files = linked_library_files(
                    src_paths, module_names, module_name, entry_module)
                if module_uses_default_native_exports(module_name):
                    codegen_exports = copy_native_module_exports(
                        codegen._native_module_exports
                    )
                else:
                    codegen_exports = {}
                for owner_name, exports in external_for_this.items():
                    codegen_exports[owner_name] = exports
                codegen._native_module_exports = codegen_exports
                codegen._own_class_descendant_facts = own_class_descendant_facts(
                    native_exports.get(module_name)
                )
                codegen._native_function_object_exports = (
                    closed_world_function_object_exports(
                        native_exports,
                        module_name,
                    )
                )
                codegen._own_object_globals = _closed_world_object_globals(native_exports, module_name)
                codegen._native_boxed_int_functions = _closed_world_boxed_int_functions(
                    native_exports, module_name,
                )
            except Exception as exc:
                raise _worker_failure(
                    "codegen_prepare["
                    + module_name
                    + "]: "
                    + type(exc).__name__
                    + ": "
                    + safe_exception_text(exc)
                ) from exc
            if verbose:
                log(verbose, "worker codegen[" + module_name + "]")
            codegen_ms = 0
            phase_timing = None
            phase_timing_complete = False
            if worker_timing:
                try:
                    from pcc.backend.indexed_phase_timing import (
                        ModulePhaseTiming, mark_worker_owned_phase_timing, mark_worker_owned_finalize_timing,
                    )

                    phase_timing = ModulePhaseTiming(module_name)
                    mark_worker_owned_phase_timing(phase_timing)
                    mark_worker_owned_finalize_timing(phase_timing)
                except Exception:
                    # Optional diagnostics must not change compiler outcomes.
                    pass
            try:
                codegen_started = time.monotonic() if worker_timing else 0.0
                direct_path = ""
                direct_marker = ""
                direct_needs_libpython = False
                direct_asm = ""
                direct_lines = []
                direct_lines_output = False
                direct_stack_map_plans = []
                direct_packed_stack_maps = False
                direct_x86_stream = None
                validate_direct = str(
                    os.environ.get("PCC_DIRECT_INDEXED_KERNEL_VALIDATE", "") or ""
                ).strip().lower() in ("1", "true", "yes", "on")
                emit_direct = str(
                    os.environ.get("PCC_DIRECT_INDEXED_KERNEL_EMIT", "") or ""
                ).strip().lower() in ("1", "true", "yes", "on")
                emit_text_control = str(
                    os.environ.get("PCC_TEXT_INDEXED_KERNEL_EMIT", "") or ""
                ).strip().lower() in ("1", "true", "yes", "on")
                require_zero_direct_fallback = str(
                    os.environ.get(
                        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK",
                        "",
                    )
                    or ""
                ).strip().lower() in ("1", "true", "yes", "on")
                release_direct_frontend = str(
                    os.environ.get(
                        "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND",
                        "",
                    )
                    or ""
                ).strip().lower() in ("1", "true", "yes", "on")
                native_object_output = str(
                    os.environ.get(
                        "PCC_DIRECT_INDEXED_NATIVE_OBJECT", "1"
                    )
                    or "1"
                ).strip().lower() not in (
                    "0",
                    "false",
                    "no",
                    "off",
                )
                indexed_sidecar_output = indexed_sidecar_requested
                direct_passes = (
                    _direct_owned_pass_names(module_name)
                    if emit_direct or emit_text_control else []
                )
                indexed_passes = False
                telemetry = ""
                if direct_passes and emit_direct and not validate_direct and not emit_text_control:
                    from pcc.frontends.python.pipeline_pass_config import indexed_slot_passes

                    indexed_passes = indexed_slot_passes(direct_passes)
                    if indexed_passes:
                        codegen.module._direct_indexed_passes = tuple(direct_passes)
                        telemetry = os.environ.get("PCC_PYTHON_IR_PASS_TELEMETRY_PATH", "").strip()
                        if telemetry:
                            codegen.module._direct_indexed_decisions = []
                text_passes = bool(direct_passes) and not indexed_passes
                codegen.module._direct_indexed_retain_text = text_passes
                render_ir_text = not (
                    emit_direct
                    and not validate_direct
                    and not emit_text_control
                    and not text_passes
                )
                phase_started = phase_timing.start() if phase_timing is not None else 0
                # This worker owns a fresh instance and has only configured
                # flags/exports since construction; keep its initial IR.
                if worker_gc_timing is not None:
                    worker_gc_timing.begin(index, "frontend_generate")
                # Callback injection is public to this worker helper. Only
                # the ordinary wrapper can supply the private frozen-input
                # admission; its lifetime is this one generation.
                scoped_owner = False
                if owned_frozen_scope_input:
                    from pcc.frontends.python.py_ast import Module
                    scoped_owner = type(codegen) is L1CodeGen and type(typed_module) is Module
                if scoped_owner:
                    codegen._owned_frozen_scope_input = True
                try:
                    if (worker_cpu_pc_request is not None and scoped_owner
                            and emit_direct and native_object_output and not indexed_sidecar_output
                            and require_zero_direct_fallback and not validate_direct
                            and not emit_text_control and not direct_passes):
                        from pcc.frontends.python.pipeline_worker_cpu_sampler import generate_sampled

                        generated_module = generate_sampled(codegen, worker_cpu_pc_request)
                    elif (worker_cpu_pc_request is not None and worker_cpu_pc_request['asm']
                            and worker_cpu_pc_request['phase'] == 'frontend_generate'
                            and scoped_owner and emit_direct and not native_object_output
                            and not indexed_sidecar_output and not validate_direct
                            and not emit_text_control and not direct_passes):
                        from pcc.frontends.python.pipeline_worker_cpu_sampler import generate_asm_sampled

                        generated_module = generate_asm_sampled(codegen, worker_cpu_pc_request)
                    else:
                        generated_module = codegen._generate_initial_module()
                finally:
                    if scoped_owner:
                        codegen._owned_frozen_scope_input = False
                if worker_gc_timing is not None:
                    worker_gc_timing.complete(index, "frontend_generate")
                if phase_timing is not None:
                    phase_timing.add(0, phase_started)
                publish_worker_resource("codegen:" + str(index))
                # The direct routes render no IR text: read the import
                # globals from the module the codegen built.
                closure_message = missing_compiled_module_imports_message(
                    module_name,
                    compiled_module_import_targets_in_globals(codegen.module.globals),
                    module_names,
                    codegen._library_imports,
                )
                if closure_message:
                    raise _worker_failure(closure_message)
                ir_text = str(generated_module) if render_ir_text else ""
                if indexed_passes:
                    seconds = codegen.module._direct_indexed_pass_seconds
                    if telemetry:
                        from pcc.frontends.python.compiled_owned_passes import record_indexed_passes

                        record_indexed_passes(telemetry, codegen.module, module_name, direct_passes)
                    publish_worker_resource("passes:" + str(index))
                    if worker_timing:
                        sys.stderr.write(
                            "pcc direct owned passes module=" + module_name
                            + " passes=" + ",".join(direct_passes)
                            + " representation=indexed promoted=" + str(codegen.module._direct_indexed_promotions)
                            + " elapsed_ms=" + str(int(seconds * 1000)) + "\n"
                        )
                elif text_passes:
                    from pcc.frontends.python.compiled_owned_passes import run_module_passes

                    pass_started = time.monotonic()
                    ir_text = run_module_passes(ir_text, direct_passes, module_name)
                    publish_worker_resource("passes:" + str(index))
                    if worker_timing:
                        sys.stderr.write(
                            "pcc direct owned passes module=" + module_name
                            + " passes=" + ",".join(direct_passes)
                            + " elapsed_ms=" + str(int((time.monotonic() - pass_started) * 1000))
                            + "\n"
                        )
                if validate_direct or emit_direct or emit_text_control:
                    from pcc.backend.self_backend_aarch64_darwin import (
                        emit_aarch64_darwin_asm,
                        emit_aarch64_darwin_indexed_transport,
                    )

                    from pcc.backend.target_objects import emit_indexed_assembly, encode_assembly_object
                    from pcc.backend.self_backend_target_match import (
                        is_aarch64_darwin_triple,
                        is_aarch64_linux_triple,
                        is_x86_64_linux_triple,
                        is_x86_64_windows_triple,
                    )
                    from pcc.backend.self_backend_dispatch import emit_self_asm
                    if validate_direct or emit_direct:
                        if text_passes:
                            from pcc.backend.self_backend_parse import parse_self_backend_module

                            # Only the transformed program needs an indexed
                            # representation. Do not also build/discard the
                            # pre-pass capture of the same module.
                            direct_module = parse_self_backend_module(ir_text)
                        else:
                            direct_module = codegen._direct_indexed_module
                        if direct_module is None:
                            raise _worker_failure(
                                "direct indexed kernel output requested without capture"
                            )
                        if direct_module.triple == "unknown-unknown-unknown":
                            # The capture precedes the text path's host-target
                            # normalization. Resolve only its placeholder;
                            # an explicit module target remains authoritative.
                            from pcc.frontends.python.pipeline_targets import host_target_triple

                            direct_module = _concrete_direct_indexed_target(
                                direct_module, host_target_triple(),
                            )
                        direct_target = direct_module.triple
                        input_receipt_context = None
                        input_receipt_capture = None
                        if emit_direct and str(os.environ.get("PCC_DEBUG_SELF_IR_DUMP_DIR", "") or "").strip():
                            from pcc.backend.indexed_input_receipts import worker_context

                            input_receipt_context = worker_context(
                                manifest_path, index, module_name, src_paths[index],
                            )
                        if phase_timing is not None:
                            phase_timing.target = direct_target
                            phase_timing.route = "indexed-sidecar" if indexed_sidecar_output else "indexed-assembly"
                        from pcc.ir.direct_indexed_kernel import (
                            direct_indexed_module_first_libpython_edge,
                        )

                        direct_libpython_edge = (
                            direct_indexed_module_first_libpython_edge(
                                direct_module
                            )
                        )
                        direct_needs_libpython = bool(direct_libpython_edge)
                        if direct_needs_libpython:
                            raise _worker_failure(
                                "Python pipeline cannot compile the program natively: "
                                "generated IR still calls py_cpy_* CPython bridge helpers "
                                "(direct indexed edge: "
                                + direct_libpython_edge
                                + ")"
                            )
                        if (
                            (require_zero_direct_fallback or handoff_request)
                            and codegen.module._direct_indexed_fallback_records != 0
                        ):
                            raise _worker_failure(
                                "direct indexed kernel used text fallback records: "
                                + str(
                                    codegen.module._direct_indexed_fallback_records
                                )
                            )
                        if (worker_cpu_pc_request is not None and worker_cpu_pc_request['asm']
                                and worker_cpu_pc_request['phase'] == 'frontend_generate'
                                and not native_object_output
                                and codegen.module._direct_indexed_fallback_records == 0):
                            from pcc.frontends.python.pipeline_worker_cpu_sampler import mark_asm_zero

                            mark_asm_zero(worker_cpu_pc_request)
                        if indexed_sidecar_output:
                            if validate_direct or emit_text_control:
                                raise _worker_failure(
                                    "indexed sidecar output cannot run a text oracle"
                                )
                            from pcc.backend.self_backend_indexed_codec import (
                                encode_indexed_module_file,
                            )

                            direct_path = os.path.join(
                                ir_dir,
                                "module_" + str(index) + ".direct.pidx",
                            )
                            if handoff_request:
                                from pcc.frontends.python.pipeline_indexed_handoff import publish_handoff

                                # The indexed module owns its immutable kernels.
                                # The rendered canonical pass input is retained
                                # for the ordinary IR/result protocol, but AST,
                                # frontend owners and their cycles can die now.
                                phase_started = phase_timing.start() if phase_timing is not None else 0
                                # Collect once below, after the final local
                                # owners are gone, rather than before and after.
                                _release_direct_frontend_state(codegen, collect=False)
                                parsed_modules[index] = None
                                del ast_module
                                del typed_module
                                del external_for_this
                                del codegen_exports
                                del generated_module
                                del codegen
                                gc.collect()
                                if phase_timing is not None:
                                    phase_timing.add(1, phase_started)
                                direct_path = publish_handoff(
                                    handoff_request, manifest_path, index, module_name,
                                    direct_module, direct_passes, direct_needs_libpython,
                                    needs_native_extension_exports, encode_indexed_module_file,
                                )
                                del direct_module
                                publish_worker_resource("indexed-handoff:" + str(index))
                            else:
                                encode_indexed_module_file(direct_path, direct_module)
                            if input_receipt_context is not None:
                                from pcc.backend.indexed_input_receipts import publish_sidecar_request

                                publish_sidecar_request(direct_path, input_receipt_context, direct_passes)
                            direct_marker = "PIDX"
                        if (
                            release_direct_frontend
                            and emit_direct
                            and not validate_direct
                            and not indexed_sidecar_output
                        ):
                            phase_started = phase_timing.start() if phase_timing is not None else 0
                            if host_batch:
                                # These provenance Values can root cyclic IR.
                                # Clear them before collection, not next generate.
                                from pcc.frontends.python.codegen.marshal import reset_boxed_i64_constants

                                reset_boxed_i64_constants()
                            _release_direct_frontend_state(codegen, collect=collects)
                            if phase_timing is not None:
                                phase_timing.add(1, phase_started)
                        direct_emit_started = (
                            time.monotonic() if worker_timing else 0.0
                        )
                        direct_lines_output = bool(
                            emit_direct
                            and not indexed_sidecar_output
                            and native_object_output
                            and not validate_direct
                            and not emit_text_control
                            and (
                                is_aarch64_darwin_triple(direct_target)
                                or is_aarch64_linux_triple(direct_target)
                            )
                        )
                        direct_packed_stack_maps = bool(
                            emit_direct
                            and not indexed_sidecar_output
                            and native_object_output
                            and not validate_direct
                            and not emit_text_control
                            and (
                                is_x86_64_linux_triple(direct_target)
                                or is_x86_64_windows_triple(direct_target)
                            )
                        )
                        if input_receipt_context is not None and not indexed_sidecar_output:
                            from pcc.backend.indexed_input_receipts import begin_capture

                            input_receipt_capture = begin_capture(
                                direct_module, input_receipt_context, direct_passes,
                            )
                        # A Darwin object whose emitter input is unchanged is
                        # reused (pcc/frontends/python/direct_object_cache.py).
                        direct_cache_path = ""
                        direct_cached_object = None
                        if (
                            direct_lines_output
                            and is_aarch64_darwin_triple(direct_target)
                            and input_receipt_capture is None
                        ):
                            from pcc.frontends.python import direct_object_cache

                            direct_cache_path = direct_object_cache.cache_path(
                                direct_module, direct_target, ir_dir, index,
                            )
                            direct_cached_object = direct_object_cache.read(direct_cache_path)
                            if not direct_cache_path:
                                from pcc.frontends.python import kernel_objects

                                direct_cached_object = kernel_objects.find(
                                    direct_module, direct_target, ir_dir, index,
                                )
                        if direct_cached_object is not None:
                            if worker_timing:
                                sys.stderr.write(
                                    "pcc direct object cache hit module=" + module_name + "\n"
                                )
                        elif direct_lines_output:
                            if phase_timing is not None:
                                phase_timing.route = "indexed-native-sections"
                            phase_started = phase_timing.start() if phase_timing is not None else 0
                            direct_transport = (
                                emit_aarch64_darwin_indexed_transport(
                                    direct_module,
                                    optimize=True,
                                    # Both host and native workers emit final
                                    # machine records through the owned encoder.
                                    structured_instructions=True,
                                    phase_timing=phase_timing,
                                )
                            )
                            if phase_timing is not None:
                                phase_timing.add(2, phase_started)
                            if worker_timing:
                                sys.stderr.write(
                                    "pcc structured instructions module="
                                    + module_name
                                    + " unscaled="
                                    + str(
                                        direct_transport.structured_unscaled_count
                                    )
                                    + " move="
                                    + str(direct_transport.structured_move_count)
                                    + " call="
                                    + str(direct_transport.structured_call_count)
                                    + " fallback="
                                    + str(
                                        direct_transport.fallback_instruction_count
                                    )
                                    + "\n"
                                )
                        elif direct_packed_stack_maps:
                            # x86-64 streams each finished function into its
                            # sections, as AArch64 does with its structured
                            # records; no module text is joined and reparsed.
                            if phase_timing is not None:
                                phase_timing.route = "indexed-native-sections"
                            phase_started = phase_timing.start() if phase_timing is not None else 0
                            from pcc.backend.target_objects import emit_x86_64_streamed_module

                            direct_x86_stream = emit_x86_64_streamed_module(
                                direct_module, phase_timing=phase_timing,
                            )
                            if phase_timing is not None:
                                phase_timing.add(2, phase_started)
                        elif not indexed_sidecar_output:
                            if worker_gc_timing is not None:
                                worker_gc_timing.begin(index, "backend_call")
                            phase_started = phase_timing.start() if phase_timing is not None else 0
                            if (worker_cpu_pc_request is not None and worker_cpu_pc_request['asm']
                                    and worker_cpu_pc_request['phase'] == 'backend_call'
                                    and scoped_owner and emit_direct and not native_object_output
                                    and not indexed_sidecar_output and not validate_direct
                                    and not emit_text_control and not direct_passes
                                    and direct_target == 'x86_64-unknown-linux-gnu'
                                    and codegen.module._direct_indexed_fallback_records == 0):
                                from pcc.frontends.python.pipeline_worker_cpu_sampler import backend_asm_sampled, mark_asm_zero

                                direct_asm = backend_asm_sampled(
                                    direct_module,
                                    direct_stack_map_plans if direct_packed_stack_maps else None,
                                    phase_timing, worker_cpu_pc_request,
                                )
                                mark_asm_zero(worker_cpu_pc_request)
                            else:
                                direct_asm = emit_indexed_assembly(
                                    direct_module,
                                    optimize=True,
                                    stack_map_plans_out=(
                                        direct_stack_map_plans
                                        if direct_packed_stack_maps else None
                                    ),
                                    phase_timing=phase_timing,
                                )
                            if phase_timing is not None:
                                phase_timing.add(2, phase_started)
                            if worker_gc_timing is not None:
                                worker_gc_timing.complete(index, "backend_call")
                        if (
                            release_direct_frontend
                            and emit_direct
                            and not validate_direct
                            and not indexed_sidecar_output
                        ):
                            # The indexed module is frozen and the canonical IR
                            # has already been serialized. These products are
                            # terminal for this module; a bounded host batch
                            # releases them before reading the next AST.
                            # Release them before the assembler builds its own
                            # Section/Relocation/NativeObject graph; pcc's
                            # allocator can reuse freed cells even though it
                            # cannot yet unmap whole slabs.
                            phase_started = phase_timing.start() if phase_timing is not None else 0
                            parsed_modules[index] = None
                            del ast_module
                            del typed_module
                            del external_for_this
                            del codegen_exports
                            del generated_module
                            del codegen
                            del direct_module
                            if collects:
                                gc.collect()
                            if lazy_ast_dir and not host_batch:
                                _freeze_worker_survivors()
                            if phase_timing is not None:
                                phase_timing.add(8, phase_started)
                        if worker_timing and not handoff_request:
                            sys.stderr.write(
                                "pcc direct indexed emit module="
                                + module_name
                                + " elapsed_ms="
                                + str(
                                    int(
                                        (time.monotonic() - direct_emit_started)
                                        * 1000
                                    )
                                )
                                + "\n"
                            )
                        if emit_direct:
                            publish_worker_resource("emit:" + str(index))
                            if indexed_sidecar_output:
                                pass
                            elif native_object_output:
                                from pcc.backend.arm64_asm_driver import (
                                    assemble_file,
                                )
                                from pcc.backend.native_object import (
                                    encode_native_object_from_sections,
                                )

                                direct_path = os.path.join(
                                    ir_dir,
                                    "module_" + str(index) + ".direct.pco",
                                )
                                if direct_lines_output and is_aarch64_linux_triple(direct_target):
                                    from pcc.backend.arm64_elf_driver import from_sections
                                    from pcc.backend.elf_x86_64 import emit_relocatable

                                    # The shared transport owns final words and
                                    # named fixups. Project them through the same
                                    # ELF adapter as the text assembler, without
                                    # rendering/reparsing a module-wide .s file.
                                    phase_started = phase_timing.start() if phase_timing is not None else 0
                                    sections, undefined = direct_transport.assemble_sections()
                                    if direct_transport.encoded_line_records is not None:
                                        direct_transport.encoded_line_records.close()
                                    del direct_transport
                                    elf_object = from_sections(sections, undefined)
                                    del sections
                                    del undefined
                                    if phase_timing is not None:
                                        phase_timing.add(9, phase_started)
                                    phase_started = phase_timing.start() if phase_timing is not None else 0
                                    encoded = emit_relocatable(elf_object)
                                    if phase_timing is not None:
                                        phase_timing.add(10, phase_started)
                                    del elf_object
                                elif direct_x86_stream is not None:
                                    encoded = direct_x86_stream.encode_object(phase_timing)
                                    direct_x86_stream = None
                                    direct_stack_map_plans.clear()
                                elif not is_aarch64_darwin_triple(direct_target):
                                    encoded = encode_assembly_object(
                                        direct_asm, direct_target,
                                        stack_map_plans=(
                                            direct_stack_map_plans
                                            if direct_packed_stack_maps else None
                                        ),
                                        consume_stack_map_plans=direct_packed_stack_maps,
                                        phase_timing=phase_timing,
                                    )
                                    direct_stack_map_plans.clear()
                                    if not validate_direct:
                                        direct_asm = ""
                                elif direct_cached_object is not None:
                                    encoded = direct_cached_object
                                    direct_cached_object = b""
                                else:
                                    if direct_lines_output:
                                        phase_started = phase_timing.start() if phase_timing is not None else 0
                                        sections, undefined = direct_transport.assemble_sections()
                                        if phase_timing is not None:
                                            phase_timing.add(9, phase_started)
                                        if direct_transport.encoded_line_records is not None:
                                            direct_transport.encoded_line_records.close()
                                        del direct_transport
                                    else:
                                        phase_started = phase_timing.start() if phase_timing is not None else 0
                                        sections, undefined = assemble_file(direct_asm)
                                        if phase_timing is not None:
                                            phase_timing.add(9, phase_started)
                                    # Parsing is complete. Unless the text oracle
                                    # still needs it, drop the assembly text before
                                    # validating and encoding the Section graph
                                    # directly. The codec revalidates final packed
                                    # bytes without materializing a duplicate
                                    # NativeSymbol/NativeSection/NativeRelocation
                                    # graph.
                                    if not validate_direct:
                                        direct_asm = ""
                                    phase_started = phase_timing.start() if phase_timing is not None else 0
                                    encoded = encode_native_object_from_sections(
                                        sections,
                                        undefined=undefined,
                                    )
                                    if phase_timing is not None:
                                        phase_timing.add(10, phase_started)
                                    del sections
                                    del undefined
                                phase_started = phase_timing.start() if phase_timing is not None else 0
                                with open(direct_path, "wb") as stream:
                                    stream.write(encoded)
                                if direct_cache_path and direct_cached_object is None:
                                    from pcc.frontends.python import direct_object_cache

                                    direct_object_cache.store(direct_cache_path, encoded)
                                if phase_timing is not None:
                                    phase_timing.add(11, phase_started)
                                if checkpoint_root or host_batch:
                                    # A large Stage1 object can itself be 174 MB.
                                    # Release the emitter buffer before the
                                    # durable writer reads and validates it.
                                    del encoded
                                direct_marker = "PCO"
                                publish_worker_resource("object:" + str(index))
                            else:
                                direct_path = os.path.join(
                                    ir_dir,
                                    "module_" + str(index) + ".direct.s",
                                )
                                with open(
                                    direct_path, "w", encoding="utf-8"
                                ) as stream:
                                    stream.write(direct_asm)
                                direct_marker = "ASM"
                            if input_receipt_capture is not None and not indexed_sidecar_output:
                                from pcc.backend.indexed_input_receipts import finish_capture

                                finish_capture(input_receipt_capture, direct_path, direct_marker)
                    if validate_direct or emit_text_control:
                        text_emit_started = (
                            time.monotonic() if worker_timing else 0.0
                        )
                        from pcc.backend.self_backend_parse import parse_self_backend_target_triple
                        text_target = parse_self_backend_target_triple(ir_text)
                        if is_aarch64_darwin_triple(text_target) or text_target == "unknown-unknown-unknown":
                            text_asm = emit_aarch64_darwin_asm(ir_text, optimize=True)
                        elif is_aarch64_linux_triple(text_target):
                            # The oracle must use the same code-changing
                            # options as indexed assembly, not the Linux text
                            # entry's compatibility default.
                            text_asm = emit_self_asm(ir_text, aarch64_optimize=True)
                        else:
                            text_asm = emit_self_asm(ir_text)
                        if worker_timing:
                            sys.stderr.write(
                                "pcc text oracle emit module="
                                + module_name
                                + " elapsed_ms="
                                + str(
                                    int(
                                        (time.monotonic() - text_emit_started)
                                        * 1000
                                    )
                                )
                                + "\n"
                            )
                        if emit_text_control:
                            text_path = os.path.join(
                                ir_dir,
                                "module_" + str(index) + ".text.s",
                            )
                            with open(
                                text_path, "w", encoding="utf-8"
                            ) as stream:
                                stream.write(text_asm)
                    if validate_direct:
                        if direct_asm != text_asm:
                            raise _worker_failure(
                                "direct indexed kernel assembly differs from text oracle"
                            )
                        # The native object is already encoded. Validation was
                        # the final consumer of its assembly text.
                        if emit_direct and native_object_output:
                            direct_asm = ""
                if worker_timing:
                    codegen_ms = int((time.monotonic() - codegen_started) * 1000)
                phase_timing_complete = True
            except Exception as exc:
                raise _worker_failure(
                    "codegen["
                    + module_name
                    + "]: "
                    + type(exc).__name__
                    + ": "
                    + safe_exception_text(exc)
                ) from exc
            finally:
                if phase_timing is not None:
                    # Outside timed scopes; never replace the original error.
                    phase_timing.report(sys.stderr, phase_timing_complete)
            ir_path = os.path.join(ir_dir, "module_" + str(index) + ".ll")
            with open(ir_path, "w", encoding="utf-8") as stream:
                stream.write(ir_text)
            result_line = (
                "OK\t"
                + str(index)
                + "\t"
                + module_name
                + "\t"
                + (
                    "1"
                    if direct_needs_libpython or ir_needs_libpython(ir_text)
                    else "0"
                )
                + "\t"
                + ("1" if needs_native_extension_exports else "0")
                + "\t"
                + str(len(ir_text))
                + "\t"
                + ir_path
            )
            if worker_timing:
                result_line += (
                    "\t"
                    + str(parse_ms_by_index.get(index, 0))
                    + "\t"
                    + str(infer_ms)
                    + "\t"
                    + str(codegen_ms)
                )
                sys.stderr.write(
                    "pcc frontend worker done index="
                    + str(index)
                    + " module="
                    + module_name
                    + input_timing
                    + (" parse_ms=" + str(parse_ms_by_index[index]) if index in parse_ms_by_index else "")
                    + " infer_ms="
                    + str(infer_ms)
                    + " codegen_ms="
                    + str(codegen_ms)
                    + (" artifact=PIDX" if handoff_request else "")
                    + "\n"
                )
            if direct_path:
                result_line += "\t" + direct_marker + "\t" + direct_path
                if direct_marker == "PCO" and len(assigned_indices) == 1:
                    from pcc.frontends.python import module_object_cache

                    if module_object_cache.cache_directory():
                        module_object_cache.write_worker_inputs(
                            module_object_cache.inputs_path(ir_dir, index), native_exports,
                        )
            if checkpoint_root:
                _validate_stage1_checkpoint_module_context(manifest, checkpoint_graph, index)
                if direct_marker != "PCO":
                    raise _worker_failure("Stage1 checkpoint requires a direct object")
                checkpoint_record = {
                    "needs_libpython": bool(
                        direct_needs_libpython or ir_needs_libpython(ir_text)
                    ),
                    "needs_native_extension_exports": bool(needs_native_extension_exports),
                    "ir_bytes_before_passes": len(ir_text),
                    "ir_text": "",
                    "artifact_kind": "PCO",
                    "artifact_path": direct_path,
                    "parse_ms": parse_ms_by_index.get(index, 0),
                    "infer_ms": infer_ms,
                    "codegen_ms": codegen_ms,
                }
                # The normal IR sidecar and TSV metadata are already complete.
                # Owned passes can leave a large canonical text buffer; it is
                # not an input to direct-object linking or receipt validation.
                ir_text = ""
                checkpoint.publish_module(
                    checkpoint_root, manifest["checkpoint_build_digest"],
                    manifest["checkpoint_graph_digest"], index, module_name,
                    assigned_indices,
                    checkpoint_record,
                )
                sys.stderr.write(
                    "pcc Stage1 checkpoint committed index=" + str(index)
                    + " module=" + module_name + "\n"
                )
            result_lines.append(result_line)
            if host_batch:
                # The restricted direct-release path already retired all AST,
                # typed, codegen and indexed owners. Drop remaining products
                # before the next AST is read; only result paths/metadata stay.
                ir_text = ""
                unique_external_class_preload = None
                direct_asm = ""
                direct_lines = []
                direct_stack_map_plans = []
                direct_x86_stream = None
                retire_host_codegen_backend_state(direct_target)
                gc.collect()
                require_empty_host_codegen_context()
                publish_worker_resource("module-retired:" + str(index))
        publication_path = result_path + ".batch.partial" if host_batch else result_path
        with open(publication_path, "w", encoding="utf-8") as stream:
            for line in result_lines:
                stream.write(line + "\n")
        if host_batch:
            os.replace(publication_path, result_path)
        publish_worker_resource("complete")
        return 0
    except Exception as exc:
        _publish_worker_failure(exc, result_path, safe_exception_text, write_worker_error)
        _note_installed_wheel_failure(exc, wheel_import_phase)
        if str(
            os.environ.get("PCC_DEBUG_WORKER_RERAISE", "") or ""
        ).strip() not in ("", "0"):
            # The handler above deliberately avoids ``traceback`` so the strict
            # worker keeps its libpython closure, which also means a worker
            # failure arrives as a bare "Type: message" with no location. Set
            # this to let the exception reach the process handler instead: it
            # prints file and line, and the durable failure file and stderr
            # line have already been written above, so the parent still sees
            # the same report.
            raise
        return 1
    finally:
        if collector_was_enabled:
            gc.enable()


