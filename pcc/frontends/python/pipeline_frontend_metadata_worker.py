"""Owned export and effect-summary workers, without codegen facade initialization."""

from __future__ import annotations

import json
import os
import sys
import time

from pcc.frontends.python.worker_resource_plan import publish_worker_resource
from pcc.frontends.python.pipeline_profile import _stream_timing_enabled

# Beside the lifted modules, for a program that replaces definitions.
_REPLACED_DEFINITIONS = "replaced_definitions.json"


def run_export_worker(
    manifest,
    *,
    worker_timing_enabled,
    build_closed_world_context,
    write_ast_wire,
    closed_world_reexport_edges,
    closed_world_module_dependencies,
    mark_function_object_exports,
    write_native_exports_wire,
    write_reexport_edges_wire,
    owned_export_metadata=None,
) -> int:
    import gc

    # Every lifted module stays alive until the worker exits, so automatic
    # collections only re-traversed a growing, acyclic heap: 43% of a host
    # worker's CPU, to reclaim a few hundred objects over 394 modules.
    collector_was_enabled = gc.isenabled()
    gc.disable()
    try:
        return _run_export_worker(
            manifest,
            worker_timing_enabled=worker_timing_enabled,
            build_closed_world_context=build_closed_world_context,
            write_ast_wire=write_ast_wire,
            closed_world_reexport_edges=closed_world_reexport_edges,
            closed_world_module_dependencies=closed_world_module_dependencies,
            mark_function_object_exports=mark_function_object_exports,
            write_native_exports_wire=write_native_exports_wire,
            write_reexport_edges_wire=write_reexport_edges_wire,
            owned_export_metadata=owned_export_metadata,
        )
    finally:
        if collector_was_enabled:
            gc.enable()


def _retain_stage2_export_result(module_name: str, result_path: str) -> None:
    """Preserve the actual EXPORT row after its ordinary result write."""
    try:
        directory = str(os.environ.get("PCC_STAGE2_EXPORT_EVIDENCE_DIR", "") or "")
        if (
            not directory
            or module_name != "pcc.frontends.c.parse.c_parsetab"
        ):
            return
        # Bind the copy to the exact manifest claimed by this coordinator.
        # Reading two header lines does not deserialize or shrink its module table.
        with open(os.path.join(directory, "selected.manifest"), "r", encoding="utf-8") as stream:
            stream.readline()
            selected_result = stream.readline().rstrip("\r\n")
        if selected_result != result_path:
            return
        destination = os.path.join(directory, "result.tsv")
        if os.path.exists(destination):
            return
        with open(result_path, "rb") as stream:
            payload: bytes = stream.read()
        with open(destination + ".pending", "wb") as stream:
            if stream.write(payload) != len(payload):
                return
            stream.flush()
        os.replace(destination + ".pending", destination)
    except Exception:
        # Compilation and its existing result/error protocol remain authoritative.
        return


def write_replaced_definitions(ast_dir, replaced) -> None:
    """Tell the export workers which definitions other modules assign."""
    with open(os.path.join(ast_dir, _REPLACED_DEFINITIONS), "w", encoding="utf-8") as stream:
        stream.write(json.dumps(replaced))


def read_replaced_definitions(ast_dir) -> dict:
    """What write_replaced_definitions left for the workers, if anything."""
    file_path = os.path.join(ast_dir, _REPLACED_DEFINITIONS)
    if not ast_dir or not os.path.exists(file_path):
        return {}
    with open(file_path, "r", encoding="utf-8") as stream:
        return json.loads(stream.read())


def _run_export_worker(
    manifest,
    *,
    worker_timing_enabled,
    build_closed_world_context,
    write_ast_wire,
    closed_world_reexport_edges,
    closed_world_module_dependencies,
    mark_function_object_exports,
    write_native_exports_wire,
    write_reexport_edges_wire,
    owned_export_metadata=None,
) -> int:
    worker_timing = worker_timing_enabled()
    total_started = time.monotonic() if worker_timing else 0.0
    if worker_timing:
        from pcc.frontends.python.pipeline_profile import profile_begin, profile_end

    # Completed intervals are disjoint within this worker; context already
    # emits its own nested timings. No phase clock or trace import when off.
    result_path = str(manifest["result_path"])
    ir_dir = str(manifest["ir_dir"])
    ast_dir = str(manifest.get("ast_dir", "") or "")
    src_paths = manifest["src_paths"]
    module_names = manifest["module_names"]
    assigned_indices = manifest["assigned_indices"]
    subset_srcs = []
    subset_names = []
    for index in assigned_indices:
        subset_srcs.append(src_paths[index])
        subset_names.append(module_names[index])
    global_writes = {}
    program_sources = {}
    for index in range(len(module_names)):
        program_sources[module_names[index]] = src_paths[index]
    parsed_modules, native_exports, _derived_class_map = build_closed_world_context(
        subset_srcs,
        subset_names,
        profile=None,
        lift_indices=None,
        merge_exports=False,
        allow_local_int_abi_proofs=len(module_names) == 1,
        global_writes_out=global_writes,
        program_sources=program_sources,
        replaced_names=read_replaced_definitions(ast_dir),
    )
    if ast_dir:
        if worker_timing:
            phase_started = profile_begin(None)
        for local_index, ast_module in enumerate(parsed_modules):
            index = assigned_indices[local_index]
            ast_path = os.path.join(ast_dir, "module_" + str(index) + ".json")
            write_ast_wire(ast_path, ast_module)
        if worker_timing:
            profile_end(None, "export_worker_ast_write", phase_started)
    if worker_timing:
        phase_started = profile_begin(None)
    edges = closed_world_reexport_edges(
        parsed_modules,
        subset_names,
        subset_srcs,
        module_names,
    )
    if worker_timing:
        profile_end(None, "export_worker_reexport_scan", phase_started)
    owned_metadata = None
    if owned_export_metadata is not None:
        if worker_timing:
            phase_started = profile_begin(None)
        owned_metadata = owned_export_metadata(
            parsed_modules, subset_names, subset_srcs, module_names, native_exports,
        )
        if worker_timing:
            profile_end(None, "export_worker_owned_metadata", phase_started)
    if owned_metadata is None:
        if worker_timing:
            phase_started = profile_begin(None)
        module_dependencies = closed_world_module_dependencies(
            parsed_modules,
            subset_names,
            subset_srcs,
            module_names,
        )
        if worker_timing:
            profile_end(None, "export_worker_dependencies", phase_started)
            phase_started = profile_begin(None)
        function_object_uses = mark_function_object_exports(
            parsed_modules,
            subset_names,
            subset_srcs,
            native_exports,
            known_module_names=module_names,
        )
        if worker_timing:
            profile_end(None, "export_worker_function_objects", phase_started)
    else:
        module_dependencies, function_object_uses = owned_metadata
    exports_path = os.path.join(
        ir_dir,
        "exports_" + os.path.basename(result_path) + ".json",
    )
    edges_path = os.path.join(
        ir_dir,
        "reexports_" + os.path.basename(result_path) + ".json",
    )
    if worker_timing:
        phase_started = profile_begin(None)
    write_native_exports_wire(
        exports_path,
        native_exports,
        {},
        function_object_uses=function_object_uses,
    )
    if worker_timing:
        profile_end(None, "export_worker_native_wire", phase_started)
        phase_started = profile_begin(None)
    write_reexport_edges_wire(
        edges_path,
        edges,
        module_dependencies=module_dependencies,
        global_writes=global_writes,
    )
    if worker_timing:
        profile_end(None, "export_worker_reexport_wire", phase_started)
    with open(result_path, "w", encoding="utf-8") as stream:
        line = "EXPORT\t" + exports_path + "\t" + edges_path
        if worker_timing:
            total_ms = int((time.monotonic() - total_started) * 1000)
            line += "\t" + str(total_ms)
        stream.write(line + "\n")
    if worker_timing and len(subset_names) == 1:
        _retain_stage2_export_result(str(subset_names[0]), result_path)
    return 0


def _write_one_effect_summary(
    index,
    module_name,
    ast_dir,
    ir_dir,
    native_exports,
    read_ast_wire,
    build_effect_summary,
    write_effect_summary,
):
    # Keep AST and analysis temporaries within one invocation. A process can
    # amortize imports/export decoding without owning a batch of live ASTs.
    ast_path = os.path.join(ast_dir, "module_" + str(index) + ".json")
    timing = _stream_timing_enabled()
    if timing:
        from pcc.frontends.python.pipeline_profile import profile_begin, profile_end

        started = profile_begin(None)
    ast_module = read_ast_wire(ast_path)
    if timing:
        profile_end(None, "summary_worker_ast_read", started, None)
        started = profile_begin(None)
    summary = build_effect_summary(ast_module, module_name, native_exports)
    if timing:
        profile_end(None, "summary_worker_effect_build", started, None)
        started = profile_begin(None)
    summary_path = os.path.join(ir_dir, "summary_" + str(index) + ".wire")
    write_effect_summary(summary_path, summary)
    if timing:
        profile_end(None, "summary_worker_wire_write", started, None)
    return "SUMMARY\t" + str(index) + "\t" + module_name + "\t" + summary_path + "\n"


def run_summary_worker(
    manifest,
    *,
    read_native_exports_wire,
    read_ast_wire,
    build_effect_summary,
    write_effect_summary,
) -> int:
    assigned_indices = manifest["assigned_indices"]
    module_names = manifest["module_names"]
    if not assigned_indices:
        raise ValueError("frontend summary worker requires at least one module")
    seen = set()
    for index in assigned_indices:
        if index < 0 or index >= len(module_names) or index in seen:
            raise ValueError("frontend summary worker index is invalid or repeated")
        seen.add(index)
    ast_dir = str(manifest.get("ast_dir", "") or "")
    exports_path = str(manifest.get("exports_path", "") or "")
    if not ast_dir or not exports_path:
        raise ValueError("frontend summary worker inputs are missing")
    timing = _stream_timing_enabled()
    if timing:
        from pcc.frontends.python.pipeline_profile import profile_begin, profile_end

        started = profile_begin(None)
    native_exports, _derived = read_native_exports_wire(exports_path)
    if timing:
        profile_end(None, "summary_worker_exports_read", started, None)
    ir_dir = str(manifest["ir_dir"])
    with open(str(manifest["result_path"]), "w", encoding="utf-8") as stream:
        for index in assigned_indices:
            stream.write(_write_one_effect_summary(
                index, module_names[index], ast_dir, ir_dir, native_exports,
                read_ast_wire, build_effect_summary, write_effect_summary,
            ))
    return 0


def _publish_worker_failure(exc, result_path, safe_exception_text, write_worker_error):
    from pcc.frontends.python.pipeline_frontend_workers import SOURCE_ERROR

    exc_type = type(exc).__name__
    if exc_type is None:
        exc_type = "Exception"
    detail = safe_exception_text(exc)
    if not detail:
        # An empty message is worse than no error at all: the caller
        # reports "PyPipelineError: " and the real failure surfaces much
        # later as an unrelated "linker has no inputs".  Fall back to the
        # repr.  Importing ``traceback`` here would add a dynamic
        # libpython-only edge to the strict pcc1 worker; the module marker
        # written before codegen and the durable failure file below retain
        # the actionable location without weakening that closure.
        try:
            detail = repr(exc)
        except Exception:
            detail = "<no message>"
    message = exc_type + ": " + detail
    if result_path:
        try:
            write_worker_error(result_path, message)
        except Exception:
            pass
    # A machine-readable report is all that a driver writes to standard error,
    # and the driver says itself what is wrong with the source.
    if os.environ.get("PCC_DIAGNOSTIC_FORMAT", "text") == "text" and not message.startswith(SOURCE_ERROR):
        try:
            sys.stderr.write("pcc frontend worker failed: " + message + "\n")
        except Exception:
            pass
    # Land the failure on disk too.  The stderr line above and the result
    # file both travel back through machinery that has already been
    # observed to lose the text entirely under pcc1, and the caller then
    # reports a bare "compile failed".  A file written here cannot be
    # degraded by anything downstream.
    try:
        base = str(os.environ.get("PCC_COMPILE_PROGRESS_FILE", "") or "")
        if base:
            with open(base + ".fail." + str(os.getpid()), "w",
                      encoding="utf-8") as stream:
                stream.write(message + "\n")
    except Exception:
        pass



def try_run_owned_metadata_worker(manifest_path: str):
    """Dispatch a native CLI export/summary before importing codegen owners.

    Return (False, 0) for other or malformed requests so the ordinary
    facade retains its error and codegen contracts. The CLI has no custom
    callback hooks; direct Python API callers still use the facade.
    """
    from pcc.frontends.python.pipeline_frontend_workers import (
        read_worker_manifest, safe_exception_text, write_worker_error,
        worker_timing_enabled, WORKER_MANIFEST_V3, WORKER_MANIFEST_V4,
        WORKER_MANIFEST_V5, WORKER_MANIFEST_V6,
    )

    try:
        # Ordinary codegen still owns its manifest. Inspect only the small
        # versioned header here, not its potentially large module table.
        with open(manifest_path, "r", encoding="utf-8") as stream:
            version = stream.readline().rstrip("\r\n")
            if version not in (WORKER_MANIFEST_V3, WORKER_MANIFEST_V4, WORKER_MANIFEST_V5, WORKER_MANIFEST_V6):
                return False, 0
            stream.readline()  # result
            stream.readline()  # IR directory
            stream.readline()  # export input
            kind = stream.readline().rstrip("\r\n")
            if kind not in ("export", "summary"):
                return False, 0
        manifest = read_worker_manifest(manifest_path)
    except Exception:
        return False, 0
    job_kind = str(manifest.get("job_kind", "codegen"))
    if job_kind not in ("export", "summary"):
        return False, 0
    result_path = str(manifest["result_path"])
    try:
        publish_worker_resource("manifest")
        from pcc.frontends.python import pipeline_ast_wire
        from pcc.frontends.python import pipeline_closed_world
        from pcc.frontends.python import pipeline_context
        from pcc.frontends.python import pipeline_exports

        if job_kind == "export":
            def timing_enabled():
                return worker_timing_enabled(
                    str(os.environ.get("PCC_PY_FRONTEND_WORKER_TIMING", "") or "")
                )

            # The owned worker has one compact AST transport, including
            # checkpointed Stage1. Public legacy writer hooks remain separate.
            write_ast = pipeline_ast_wire._write_py_ast_wire_v2
            status = run_export_worker(
                manifest,
                worker_timing_enabled=timing_enabled,
                build_closed_world_context=pipeline_context.build_closed_world_context,
                write_ast_wire=write_ast,
                closed_world_reexport_edges=pipeline_closed_world._closed_world_reexport_edges,
                closed_world_module_dependencies=pipeline_closed_world._closed_world_module_dependencies,
                mark_function_object_exports=pipeline_closed_world._mark_closed_world_function_object_exports,
                write_native_exports_wire=pipeline_exports._write_native_exports_wire,
                write_reexport_edges_wire=pipeline_closed_world._write_reexport_edges_wire,
                owned_export_metadata=pipeline_closed_world._closed_world_owned_export_metadata,
            )
        else:
            from pcc.frontends.python.vthread_effect_summary_wire import read_effect_exports

            status = run_summary_worker(
                manifest,
                read_native_exports_wire=read_effect_exports,
                read_ast_wire=pipeline_ast_wire._read_py_ast_wire,
                build_effect_summary=pipeline_context.build_closed_world_vthread_effect_summary,
                write_effect_summary=pipeline_context.write_closed_world_vthread_effect_summary,
            )
        publish_worker_resource("complete" if status == 0 else "failed")
        return True, status
    except Exception as exc:
        _publish_worker_failure(exc, result_path, safe_exception_text, write_worker_error)
        if str(os.environ.get("PCC_DEBUG_WORKER_RERAISE", "") or "").strip() not in ("", "0"):
            raise
        return True, 1
