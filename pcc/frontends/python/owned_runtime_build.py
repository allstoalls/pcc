"""Build a target runtime in process using pcc's frontend, emitter and ar.

The checked-in module inventory remains the Makefile's two module variables;
Make is not executed. Explicit target selection reaches both frontend ABI
lowering and object emission. Existing provenance receipts remain authoritative.
"""

import os
import json
import sys
import time
from pathlib import Path
from pcc.backend.self_backend_target_match import (
    is_wasm64_triple, is_x86_64_linux_triple,
    require_self_backend_target, target_os_name,
)
from pcc.driver.native_provisioning import require_native_provisioning_allowed
from pcc.frontends.python.runtime_object_step import (
    OUTLINE_PASS,
    _NO_IMPLICIT_POLL_MODULES,
    _THREAD_KERNEL_MODULE,
    _without_pass,
    cross_module_inline_target,
    defers_outlining,
    emit_runtime_object,
    host_load_guard,
    imports_cross_module_definitions,
    keeps_importable_definitions,
    link_time_ir,
    mark_image_local_declarations,
    read_ir,
    run_object_worker,
    runtime_image_local_globals,
)
from pcc.frontends.python.worker_process_pool import run_worker_processes
from pcc.frontends.python.thread_runtime_config import reject_single_thread_runtime_request


# Runtime construction requests library IR, even when its caller is building
# an executable through the direct or deferred frontend routes.
_RUNTIME_IR_OUTPUT_ENV = (
    "PCC_DIRECT_INDEXED_KERNEL_CAPTURE",
    "PCC_DIRECT_INDEXED_KERNEL_EMIT",
    "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK",
    "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND",
    "PCC_DIRECT_INDEXED_KERNEL_VALIDATE",
    "PCC_DIRECT_INDEXED_SIDECAR",
    "PCC_TEXT_INDEXED_KERNEL_EMIT",
    "PCC_DEFER_FRONTEND_CODEGEN",
    "PCC_DEFER_FRONTEND_CODEGEN_PLAN",
    "PCC_DEFER_FRONTEND_OUTPUT",
    "PCC_DEFER_SELF_LINK_PLAN",
)


def runtime_build_config() -> dict:
    from pcc.backend.self_backend_aarch64_darwin_regalloc import (
        boolean_register_lowering_enabled,
    )

    # Every runtime is threaded; the single-thread kernel was removed.
    reject_single_thread_runtime_request()
    threads = True
    refcount = str(os.environ.get("PCC_REFCOUNT_KIND", "") or "").strip().lower() or "atomic"
    if any(character not in "abcdefghijklmnopqrstuvwxyz0123456789_-" for character in refcount):
        raise ValueError("invalid refcount configuration for runtime cache")
    config = {"threads": threads, "refcount": refcount}
    from pcc.frontends.python.runtime_gc_pressure import interval_from_environment
    pressure_every = interval_from_environment()
    if pressure_every:
        config["gc_stress_every"] = pressure_every
    if boolean_register_lowering_enabled():
        config["boolean_register_lowering"] = True
    return config


_CROSS_MODULE_INLINE_FILE = "cross-module-inline.json"


def _defers_outlining(runtime_dir, name: str, target: str, passes: str) -> bool:
    return defers_outlining(_imports_cross_module_definitions(runtime_dir, name), target, passes)


def _imports_cross_module_definitions(runtime_dir, name: str) -> bool:
    source = os.path.join(runtime_dir, "py", name + ".py")
    try:
        with open(source, encoding="utf-8") as stream:
            text = stream.read()
    except OSError:
        return False
    return imports_cross_module_definitions(name, text)


def runtime_ir_passes(runtime_dir: str) -> str:
    """The Makefile's PCC_RUNTIME_IR_PASSES; like its ``?=``, the environment wins."""
    explicit = str(os.environ.get("PCC_RUNTIME_IR_PASSES", "") or "").strip()
    if explicit:
        return explicit
    with open(os.path.join(runtime_dir, "Makefile"), encoding="utf-8") as stream:
        for line in stream:
            if line.startswith("PCC_RUNTIME_IR_PASSES ?="):
                return line.split("=", 1)[1].strip()
    raise ValueError("runtime Makefile does not define PCC_RUNTIME_IR_PASSES")


def importable_passes(name: str, target: str, passes: str) -> str:
    """``passes`` for a module whose small definitions other modules copy.

    The log's entries ask one word and leave the rest to a larger function on
    every target: with that spliced in, no other module could copy them.
    """
    if keeps_importable_definitions(target) or name == "py_runtime_log":
        return passes.replace("inline-defined-wide", "inline-defined-keep")
    return passes


def _require_runtime_platform(target: str) -> None:
    if target_os_name(target) in ("darwin", "ios", "linux", "win32"):
        return
    raise ValueError("owned platform runtime builder target is unsupported: " + target)


def runtime_modules(runtime_dir: str, target: str, threads: bool = True,
                    gc_stress_every: int = 0) -> list[str]:
    names = []
    with open(os.path.join(runtime_dir, "Makefile"), encoding="utf-8") as stream:
        for line in stream:
            if line.startswith(("PY_MODULES =", "PY_MODULES +=", "FREESTANDING_PY_MODULES =", "FREESTANDING_PY_MODULES +=")):
                for name in line.split("=", 1)[1].split():
                    if name not in names:
                        names.append(name)
    # The threaded kernel is the only kernel; ``threads`` stays a
    # parameter for receipt compatibility and must be true.
    if not threads:
        raise ValueError("the single-thread runtime kernel was removed")
    names = [name for name in names if name != "freestanding_thread_kernel_pthread"]
    names.append("freestanding_thread_kernel_pthread")
    if target_os_name(target) == "win32":
        names = [name for name in names if name != "freestanding_platform_rss"]
        names.append("freestanding_windows_rss")
        names.extend(("freestanding_thread_objects", "freestanding_windows", "freestanding_windows_process", "freestanding_windows_start", "freestanding_windows_socket", "freestanding_windows_system", "freestanding_windows_file_lock", "freestanding_windows_time", "freestanding_time_format", "freestanding_time_parse", "freestanding_windows_directory", "freestanding_windows_signal", "freestanding_windows_libc", "freestanding_libc_common", "freestanding_signal_set", "freestanding_c_library", "freestanding_c_math"))
        if threads:
            names.append("freestanding_windows_threads")
    elif target_os_name(target) == "linux":
        if target in ("x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu", "wasm64-unknown-unknown"):
            names.append("freestanding_linux_complex")
        if threads:
            names.extend(("freestanding_linux_threads", "freestanding_thread_objects"))
        names.append("freestanding_wasm64_start" if is_wasm64_triple(target) else "freestanding_c_linux_start")
        names.extend(("freestanding_linux_libc", "freestanding_linux_files", "freestanding_linux_links", "freestanding_linux_names", "freestanding_linux_interfaces", "freestanding_posix_fnmatch", "freestanding_posix_files", "py_capi_fork_runtime", "freestanding_internet_text", "freestanding_c_library", "freestanding_c_math", "freestanding_libc_common", "freestanding_linux_time", "freestanding_time_format", "freestanding_time_parse", "freestanding_posix_timezone", "freestanding_linux_directory", "freestanding_linux_signal", "freestanding_linux_static_loader", "freestanding_linux_gnu_libc", "freestanding_signal_set", "freestanding_linux_posix", "freestanding_linux_c_system", "freestanding_posix_process", "freestanding_posix_faults"))
        if is_wasm64_triple(target):
            names.append("freestanding_wasm64_libc")
        elif threads:
            names.extend(("freestanding_linux_thread_data", "freestanding_linux_semaphores"))
        if target.startswith(("arm64-", "aarch64-")):
            names.append("freestanding_linux_aarch64")
        if is_x86_64_linux_triple(target):
            names = [name for name in names if name != "freestanding_worker_cpu_sampler_unavailable"]
            names.append("freestanding_linux_worker_sampler")
            names.append("freestanding_linux_x87_math")
            names.append("freestanding_linux_x87_complex")
            names.append("freestanding_linux_width_math")
            names.append("freestanding_linux_fenv")
    elif target_os_name(target) in ("darwin", "ios"):
        names.extend((
            "freestanding_darwin_main", "freestanding_darwin_posix",
            "freestanding_darwin_c", "freestanding_posix_fnmatch", "freestanding_posix_files", "py_capi_fork_runtime", "freestanding_internet_text", "freestanding_c_library", "freestanding_c_math",
            "freestanding_posix_process", "freestanding_posix_faults",
            "freestanding_linux_time", "freestanding_time_format", "freestanding_time_parse", "freestanding_posix_timezone",
        ))
    if gc_stress_every:
        names.append("freestanding_gc_pressure")
    return names


def _compile_runtime_module(name, source, ir_path, target, *, runtime_dir=None):
    from pcc.driver.paths import module_name_from_src
    from pcc.frontends.python.codegen.debug_info_lowering import debug_info_requested
    from pcc.frontends.python.pipeline import compile_python
    from pcc.frontends.python.pipeline_pass_config import (
        python_ir_pass_should_skip_module,
        resolve_python_ir_pass_names,
    )
    from pcc.frontends.python.pipeline_runtime_archive import runtime_python_ir_pass_mode

    # Match the Makefile: implicit kernel polls recurse before initialization;
    # implicit logger polls can park while its sink lock is held. Explicit
    # unsafe.thread_safepoint calls in lock-free wait loops remain real calls.
    suppress_polls = name in _NO_IMPLICIT_POLL_MODULES
    names = list(_RUNTIME_IR_OUTPUT_ENV)
    # Match run_runtime_make: the shared archive has its own pass/cache
    # policy. An application's -g must not alter its dependency build, nor
    # feed source locations to runtime-only transforms without debug support.
    names.append("PCC_PY_DEBUG_INFO")
    names.append("PCC_PYTHON_IR_PASSES")
    names.append("PCC_RUNTIME_DIR")
    if suppress_polls:
        names.append("PCC_IMPLICIT_THREAD_SAFEPOINTS")
    previous = {key: os.environ.get(key) for key in names}
    try:
        for key in _RUNTIME_IR_OUTPUT_ENV:
            os.environ.pop(key, None)
        os.environ.pop("PCC_PY_DEBUG_INFO", None)
        # The explicit build input owns its ABI-constant context, even when
        # copied outside the compiler checkout or named simply runtime/py.
        # Keep this scoped to the call so a previous runtime selection cannot
        # leak into a later build (and restore it on a failed compile too).
        os.environ["PCC_RUNTIME_DIR"] = (
            os.path.abspath(runtime_dir) if runtime_dir is not None else
            os.path.dirname(os.path.dirname(os.path.abspath(source)))
        )
        mode = runtime_python_ir_pass_mode()
        os.environ["PCC_PYTHON_IR_PASSES"] = mode
        # Only this exact owned tier can supply a prefix-elision proof below.
        # Use the frontend's source-derived name, including package prefixes.
        frontend_prefix = ""
        if (
            mode.lower() == "default"
            and resolve_python_ir_pass_names(raw=mode) == ["mem2reg", "sroa"]
            and not debug_info_requested()
            and not python_ir_pass_should_skip_module(module_name_from_src(source))
        ):
            frontend_prefix = "mem2reg,sroa"
        if suppress_polls:
            os.environ["PCC_IMPLICIT_THREAD_SAFEPOINTS"] = "0"
        compile_python(source, ir_path, emit_llvm_only=True, python_library=True,
                       backend="self", target_triple=target)
        return frontend_prefix
    finally:
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _without_inlining(passes: str) -> str:
    """The kernel's pass list: every runtime pass but the inliners.

    The pthread kernel's lock, TLS and stop-the-world helpers are emitted
    unoptimized otherwise (constant truncations, a multiply by 128, sign
    extensions before zero tests, branches on constant PHIs). Inlining into
    those paths grew them and measured no gain (docs/status.md, item 3 P0
    notes), so only the scalar cleanups run here.
    """
    kept = []
    for name in passes.split(","):
        if name and not name.startswith("inline"):
            kept.append(name)
    return ",".join(kept)


def _runtime_passes_after_frontend(passes, frontend_prefix, ir_text):
    """Elide only a proven no-op repeat of the frontend's owned default tier."""
    from pcc.frontends.python.compiled_default_passes import _has_py_cpy_call

    prefix = "mem2reg,sroa"
    if (
        frontend_prefix != prefix
        or str(os.environ.get("PCC_RUNTIME_IR_PASSES", "") or "").strip()
        or "alloca " in ir_text
        or _has_py_cpy_call(ir_text)
    ):
        return passes
    # Running this pair once does not prove a fixed point: removing pointer
    # spills can expose new promotion candidates for a second round. With no
    # alloca token accepted by either parser, both the CFG pass and its textual
    # cleanup are unchanged. Include its space, not names such as allocator.
    # The strict frontend also returns early on py_cpy calls, so exclude those.
    if passes == prefix:
        return None
    if passes.startswith(prefix + ",") and len(passes) > len(prefix) + 1:
        return passes[len(prefix) + 1:]
    return passes


def runtime_build_jobs(module_count: int) -> int:
    """Worker count for a runtime build: PCC_RUNTIME_BUILD_JOBS, else up to 8 cores."""
    raw = str(os.environ.get("PCC_RUNTIME_BUILD_JOBS", "") or "").strip()
    if raw:
        if not raw.isdigit() or int(raw) < 1:
            raise ValueError("PCC_RUNTIME_BUILD_JOBS must be a positive integer")
        jobs = int(raw)
    else:
        jobs = min(8, os.cpu_count() or 1)
    return max(1, min(jobs, module_count))


_IMAGE_LOCAL_GLOBALS_FILE = "image-local-globals.txt"


def _gc_pressure_source(source: str, name: str, interval: int) -> tuple[str, dict | None]:
    """The instrumented source and its receipt entry; None when unchanged."""
    from pcc.frontends.python.runtime_gc_pressure import instrument_source, KIND
    import hashlib
    with open(source, encoding="utf-8") as stream:
        original = stream.read()
    effective = instrument_source(original, name, interval)
    if effective == original:
        return effective, None
    return effective, {
        "kind": KIND,
        "interval": interval,
        "effective_source_sha256": hashlib.sha256(effective.encode("utf-8")).hexdigest(),
    }


def _build_runtime_module(runtime_dir, name, target, output_dir, passes, config,
                          phase: str = "all", image_local_globals: frozenset[str] | None = None,
                          inline_table: dict | None = None, ir_suffix: str = ".ll") -> bytes:
    """Compile, optimize and emit one runtime module; write its object and receipt.

    ``phase`` "ir" stops after writing the optimized IR to the module's
    ``ir_suffix`` file; "object" emits from that IR.
    ``image_local_globals`` (from ``runtime_image_local_globals``) marks
    their declarations ``dso_local`` before emission.
    """
    from pcc.frontends.python.pipeline_ir_text import without_unused_declarations
    from pcc.ir.optimization.driver import optimize_ir

    source = os.path.join(runtime_dir, "py", name + ".py")
    ir_path = os.path.join(output_dir, name + ir_suffix)
    object_path = os.path.join(output_dir, name + ".o")
    source_transform = None
    pressure_every = config.get("gc_stress_every", 0)
    if phase == "object":
        if pressure_every:
            source_transform = _gc_pressure_source(source, name, pressure_every)[1]
        optimized = read_ir(ir_path)
        ir_text = link_time_ir(
            optimized, name, _imports_cross_module_definitions(runtime_dir, name),
            _defers_outlining(runtime_dir, name, target, passes), inline_table,
        )
        if ir_text != optimized:
            # The receipt hashes the IR the object is emitted from.
            with open(ir_path, "w", encoding="utf-8") as stream:
                stream.write(ir_text)
        return _emit_runtime_module_object(
            name, source, ir_path, object_path, ir_text, target, runtime_dir, config,
            source_transform, image_local_globals,
        )
    if pressure_every:
        effective, source_transform = _gc_pressure_source(source, name, pressure_every)
        if source_transform is not None:
            # Preserve the established staged-runtime source identity. A
            # generic temporary directory makes py_obj an ordinary library:
            # implicit root reads then make the read barrier call itself.
            # PCC_RUNTIME_DIR below still selects the original ABI constants.
            generated_dir = os.path.join(output_dir, "py_runtime_gc_pressure", "py")
            os.makedirs(generated_dir, exist_ok=True)
            generated = os.path.join(generated_dir, name + ".py")
            with open(generated, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(effective)
            frontend_prefix = _compile_runtime_module(
                name, generated, ir_path, target, runtime_dir=runtime_dir
            )
        else:
            frontend_prefix = _compile_runtime_module(name, source, ir_path, target)
    else:
        frontend_prefix = _compile_runtime_module(name, source, ir_path, target)
    with open(ir_path, encoding="utf-8") as stream:
        ir_text = stream.read()
    # As in the Makefile rule, the object and its receipt describe the
    # optimized IR: precise stack maps expect promoted frame-slot
    # locals, and unoptimized runtime code is not what Darwin ships.
    remaining_passes = _runtime_passes_after_frontend(passes, frontend_prefix, ir_text)
    if remaining_passes is not None and name == _THREAD_KERNEL_MODULE:
        remaining_passes = _without_inlining(remaining_passes)
    if remaining_passes and phase == "ir" and _defers_outlining(runtime_dir, name, target, passes):
        remaining_passes = _without_pass(remaining_passes, OUTLINE_PASS)
    if remaining_passes:
        remaining_passes = importable_passes(name, target, remaining_passes)
    if remaining_passes:
        ir_text = optimize_ir(ir_text, remaining_passes)
    # The object step's input: without this a new runtime function anywhere
    # changes the text of every module, and every object is emitted again.
    ir_text = without_unused_declarations(ir_text)
    with open(ir_path, "w", encoding="utf-8") as stream:
        stream.write(ir_text)
    if phase == "ir":
        return b""
    return _emit_runtime_module_object(
        name, source, ir_path, object_path, ir_text, target, runtime_dir, config,
        source_transform, image_local_globals,
    )


def _emit_runtime_module_object(name, source, ir_path, object_path, ir_text, target, runtime_dir,
                                config, source_transform, image_local_globals) -> bytes:
    if image_local_globals:
        marked = mark_image_local_declarations(ir_text, image_local_globals)
        if marked != ir_text:
            ir_text = marked
            # The receipt hashes the IR the object was emitted from.
            with open(ir_path, "w", encoding="utf-8") as stream:
                stream.write(ir_text)
    data = emit_runtime_object(ir_text, target, name)
    with open(object_path, "wb") as stream:
        stream.write(data)
    _write_receipt(source, ir_path, object_path, data, target, runtime_dir, config, source_transform)
    return data


def _write_receipt(source, ir_path, object_path, data, target, runtime_dir, config, source_transform) -> None:
    from pcc.tools.runtime_archive_provenance import write_pcc_python_receipt

    write_pcc_python_receipt(object_path=Path(object_path), ir_path=Path(ir_path),
                             source_path=Path(source), runtime_root=Path(runtime_dir),
                             target_triple=target, object_emitter="pcc", object_bytes=data,
                             runtime_build_config=config, source_transform=source_transform)


RUNTIME_MODULE_WORKER_ARG = "--pcc-runtime-module-worker"


def run_runtime_module_worker(manifest_path: str) -> int:
    """Worker entry: run one build step for the modules a manifest names."""
    with open(manifest_path, encoding="utf-8") as stream:
        manifest = json.loads(stream.read())
    guard = host_load_guard(manifest)
    if manifest["phase"] == "object":
        return run_object_worker(manifest, guard)
    for name in manifest["names"]:
        try:
            _build_runtime_module(manifest["runtime_dir"], name, manifest["target"], manifest["output_dir"],
                                  manifest["passes"], manifest["config"], phase="ir", ir_suffix=".opt.ll")
        except Exception as error:
            # The builder sees an exit code of a batch. Name the module, with
            # the code the command line gives the same error.
            sys.stderr.write("py/" + name + ".py: error: PCC-PY-COMPILE-001: [python-frontend] " + str(error) + "\n")
            raise
        if guard is not None:
            guard.check(name)
    return 0


def _runtime_worker_command(prefix: list[str], phase: str) -> list[str]:
    """How ``prefix`` runs a worker for ``phase``, up to the manifest path.

    A native compiler has one entry. The host starts the module that owns the
    step, so that a worker loads the step's own compiler sources and nothing
    of the command line. ``-P`` and the leading PYTHONPATH entry make it load
    them from this package: plain ``-m`` prefers a ``pcc`` directory below
    the current directory, which can be another checkout.
    """
    if len(prefix) == 1:
        return prefix + [RUNTIME_MODULE_WORKER_ARG]
    package_parent = str(Path(__file__).resolve().parents[3])
    inherited = str(os.environ.get("PYTHONPATH", "") or "")
    command = ["PYTHONPATH=" + package_parent + (os.pathsep + inherited if inherited else ""), prefix[0], "-P", "-m"]
    if phase == "object":
        return command + ["pcc.frontends.python.runtime_object_step"]
    return command + ["pcc.frontends.python.owned_runtime_build", RUNTIME_MODULE_WORKER_ARG]


def _build_runtime_modules_in_workers(prefix, names, jobs, manifest) -> None:
    """Run ``manifest``'s step for *names* in worker batches; a failed worker
    fails the build."""
    from pcc.frontends.python.pipeline import _shell_quote_arg

    runtime_dir = manifest["runtime_dir"]
    # Largest sources first, dealt across more batches than workers, so the
    # pool keeps every worker busy while one module is still compiling.
    ordered = sorted(names, key=lambda name: -_runtime_source_size(runtime_dir, name))
    batch_count = min(len(ordered), jobs * 4)
    commands = []
    paths = []
    for index in range(batch_count):
        path = os.path.join(manifest["output_dir"], "worker-" + str(index) + ".json")
        paths.append(path)
        batch = dict(manifest)
        batch["names"] = ordered[index::batch_count]
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(json.dumps(batch))
        argv = _runtime_worker_command(prefix, manifest["phase"]) + [path]
        commands.append(" ".join(_shell_quote_arg(arg) for arg in argv))
    run_worker_processes(commands, min(jobs, batch_count))
    for path in paths:
        os.remove(path)


def _runtime_source_size(runtime_dir, name) -> int:
    source = os.path.join(runtime_dir, "py", name + ".py")
    return os.path.getsize(source) if os.path.isfile(source) else 0


# Both builds have two phases: every module's optimized IR first, then
# objects, so each module learns which declared globals the archive defines
# and which small functions of other modules it can import.
def _cross_module_inline_table(target: str, names: list[str], ir_texts: list[str]) -> dict | None:
    if not cross_module_inline_target(target):
        return None
    from pcc.frontends.python.runtime_cross_module_inline import cross_module_inline_table
    if keeps_importable_definitions(target):
        from pcc.ir.optimization.inline import IMPORT_LIMIT
        return cross_module_inline_table(dict(zip(names, ir_texts)), IMPORT_LIMIT)
    return cross_module_inline_table(dict(zip(names, ir_texts)))


def _build_objects_in_process(runtime_dir, names, target, output_dir, passes, config) -> None:
    """Build every module here, from nothing: the reference for the workers.

    It leaves no step records. A process that has been running for a while
    can hold compiler modules older than the sources on disk.
    """
    from pcc.frontends.python.runtime_step_records import discard_step_records

    discard_step_records(output_dir)
    for name in names:
        _build_runtime_module(runtime_dir, name, target, output_dir, passes, config, phase="ir")
    ir_texts = []
    for name in names:
        with open(os.path.join(output_dir, name + ".ll"), encoding="utf-8") as stream:
            ir_texts.append(stream.read())
    image_local = runtime_image_local_globals(ir_texts)
    inline_table = _cross_module_inline_table(target, names, ir_texts)
    ir_texts = []
    for name in names:
        _build_runtime_module(runtime_dir, name, target, output_dir, passes, config, phase="object",
                              image_local_globals=image_local, inline_table=inline_table)


def _build_objects_in_workers(runtime_dir, names, target, output_dir, passes, config, jobs) -> None:
    """Run the steps whose inputs changed since the last build into
    ``output_dir`` (runtime_step_records) and that no other checkout has
    finished (runtime_step_store), then write every receipt."""
    from pcc.frontends.python.pipeline import _python_frontend_worker_command_prefix
    from pcc.frontends.python.runtime_step_records import RuntimeSteps
    from pcc.frontends.python.runtime_step_store import open_store
    from pcc.tools.runtime_archive_provenance import _codegen_source_root

    prefix = _python_frontend_worker_command_prefix()
    if not prefix:
        raise ValueError("runtime build workers have no compiler executable")
    store = open_store()
    steps = RuntimeSteps(runtime_dir, names, target, output_dir, passes, config,
                         str(_codegen_source_root()), prefix, _RUNTIME_IR_OUTPUT_ENV, store)
    manifest = {
        "phase": "ir", "runtime_dir": runtime_dir, "target": target, "output_dir": output_dir,
        "passes": passes, "config": config,
    }
    stale = steps.stale("ir")
    if stale:
        manifest.update(steps.worker_facts("ir"))
        _build_runtime_modules_in_workers(prefix, stale, jobs, manifest)
        steps.finish("ir", stale)
    ir_texts = [steps.ir_text(name) for name in names]
    image_local = runtime_image_local_globals(ir_texts)
    inline_table = _cross_module_inline_table(target, names, ir_texts)
    steps.set_archive_facts(dict(zip(names, ir_texts)), image_local, inline_table)
    ir_texts = []
    stale = steps.stale("object")
    if stale:
        image_local_path = os.path.join(output_dir, _IMAGE_LOCAL_GLOBALS_FILE)
        with open(image_local_path, "w", encoding="utf-8", newline="\n") as stream:
            stream.write("".join(name + "\n" for name in sorted(image_local)))
        inline_table_path = ""
        if inline_table is not None:
            inline_table_path = os.path.join(output_dir, _CROSS_MODULE_INLINE_FILE)
            with open(inline_table_path, "w", encoding="utf-8", newline="\n") as stream:
                stream.write(json.dumps(inline_table, sort_keys=True))
        manifest.update(steps.worker_facts("object"))
        manifest.update({"phase": "object", "image_local_path": image_local_path,
                         "inline_table_path": inline_table_path})
        _build_runtime_modules_in_workers(prefix, stale, jobs, manifest)
        steps.finish("object", stale)
    if store is not None:
        store.sweep()
    # A reused object keeps its bytes and gets the receipt a rebuild would
    # write: its source and compiler can have changed without changing it.
    for name in names:
        source = os.path.join(runtime_dir, "py", name + ".py")
        source_transform = None
        if config.get("gc_stress_every", 0):
            source_transform = _gc_pressure_source(source, name, config["gc_stress_every"])[1]
        object_path = steps.path(name, ".o")
        with open(object_path, "rb") as stream:
            data = stream.read()
        _write_receipt(source, steps.path(name, ".ll"), object_path, data, target, runtime_dir, config,
                       source_transform)


def build_runtime_archive(runtime_dir: str, archive: str, target: str) -> None:
    require_native_provisioning_allowed()
    from pcc.frontends.python.pipeline_runtime_archive import _acquire_runtime_build_lock, _remove_runtime_build_lock
    from pcc.backend.ar_writer import write_archive, _defined_symbols
    from pcc.tools.runtime_archive_provenance import (
        assemble_runtime_archive_manifest, codegen_checksum, is_capi_export_symbol,
    )
    from pcc.backend.self_backend_targets import resolve_self_backend_target
    resolve_self_backend_target(target)
    _require_runtime_platform(target)
    # Production objects cannot be consumed with an unknown compiler identity.
    # Validate the complete source closure before creating outputs or locking:
    # a partial source copy must fail here, not after building the archive.
    compiler_identity = codegen_checksum()
    if (
        not isinstance(compiler_identity, str)
        or len(compiler_identity) != 64
        or any(character not in "0123456789abcdef" for character in compiler_identity)
    ):
        raise ValueError("runtime build compiler identity is unavailable; provide the complete compiler source closure")
    config = runtime_build_config()
    threads = config["threads"]
    passes = runtime_ir_passes(runtime_dir)
    output_dir = archive + ".objects"
    os.makedirs(output_dir, exist_ok=True)
    lock = os.path.join(runtime_dir, ".pcc-runtime-build.lock")
    _acquire_runtime_build_lock(lock)
    try:
        members = []
        objects = []
        capi = set()
        names = runtime_modules(runtime_dir, target, threads, config.get("gc_stress_every", 0))
        jobs = runtime_build_jobs(len(names))
        if jobs > 1:
            _build_objects_in_workers(runtime_dir, names, target, output_dir, passes, config, jobs)
        else:
            _build_objects_in_process(runtime_dir, names, target, output_dir, passes, config)
        for name in names:
            object_path = os.path.join(output_dir, name + ".o")
            with open(object_path, "rb") as stream:
                data = stream.read()
            members.append((name + ".o", data))
            objects.append(Path(object_path))
            _kind, definitions = _defined_symbols(data)
            for symbol in definitions:
                if is_capi_export_symbol(symbol):
                    capi.add(symbol)
        temporary = archive + ".tmp"
        with open(temporary, "wb") as stream:
            stream.write(write_archive(members))
        capi_path = temporary + ".capi_syms"
        # Provenance hashes canonical ASCII/LF bytes, independent of host
        # text-mode newline translation (in particular Windows CRLF).
        with open(capi_path, "wb") as stream:
            stream.write(("\n".join(sorted(capi)) + "\n").encode("ascii"))
        assemble_runtime_archive_manifest(Path(temporary), objects, runtime_root=Path(runtime_dir),
                                           capi_inventory_path=Path(capi_path))
        os.replace(capi_path, archive + ".capi_syms")
        os.replace(temporary, archive)
        # Publish the completed receipt after its payloads, as the Makefile's
        # archive builder does. Interrupted publication cannot bless old data.
        os.replace(temporary + ".provenance.json", archive + ".provenance.json")
    finally:
        _remove_runtime_build_lock(lock, os.path.join(lock, "owner"))


def _manifest_configuration_mismatch_reason(
    receipt: dict, runtime_dir: str, target: str, config: dict,
) -> str:
    if not isinstance(receipt, dict):
        return "runtime manifest is not an object"
    if receipt.get("target_triple") != target:
        return "target triple differs"
    members = receipt.get("members")
    if not isinstance(members, list) or not members:
        return "member inventory is missing or invalid"
    expected = {name + ".o" for name in runtime_modules(
        runtime_dir, target, config["threads"], config.get("gc_stress_every", 0)
    )}
    if len(members) != len(expected):
        return "member inventory count differs"
    actual = set()
    for member in members:
        if not isinstance(member, dict):
            return "member inventory contains an invalid record"
        if member.get("runtime_build_config") != config:
            return "runtime build configuration differs"
        actual.add(member.get("member"))
    if actual != expected:
        return "member inventory differs"
    return ""


def _manifest_matches_config(receipt: dict, runtime_dir: str, target: str, config: dict) -> bool:
    return not _manifest_configuration_mismatch_reason(receipt, runtime_dir, target, config)


_VERIFIED_SCHEMA = "pcc.verified-runtime-archive.v1"
_VERIFIED_SUFFIX = ".verified"
# A file written while its timestamp still equals an earlier write's would keep
# its state. Only what was already this old before the check is recorded.
_SETTLED_NS = 2_000_000_000


def _file_states(paths: list) -> list:
    """Each path with its file's inode, size and write and change times."""
    lines = []
    for path in paths:
        state = os.stat(path)
        lines.append(",".join([str(value) for value in (
            state.st_ino, state.st_size, state.st_mtime_ns, state.st_ctime_ns)]) + "\t" + path)
    return lines


def _verifier_files() -> list:
    """The files that decide what the check answers for given contents."""
    if sys.implementation.name == "cpython":
        from pcc.backend import ar
        from pcc.tools import runtime_archive_provenance

        return [os.path.realpath(__file__), os.path.realpath(str(ar.__file__)),
                os.path.realpath(str(runtime_archive_provenance.__file__))]
    launched = str(sys.executable or "")
    return [launched] if os.path.isabs(launched) else []


def _verified_manifest(archive: str, runtime_dir: str) -> dict:
    """``verify_runtime_archive_manifest``, but unchanged files are not read again.

    Every compile in a checkout asks this of the archive's 220 members and the
    source of each. After a check that passed, the state of every file it read
    is recorded beside the archive. While all of them are the same, the
    manifest is what it was. Any other state, and a record that cannot be
    read, makes the check run again.
    """
    from pcc.tools.runtime_archive_provenance import (
        capi_inventory_path_for_archive, manifest_path_for_archive, verify_runtime_archive_manifest,
    )

    record = archive + _VERIFIED_SUFFIX
    manifest_path = str(manifest_path_for_archive(Path(archive)))
    root = os.path.realpath(runtime_dir)
    verifier = _verifier_files()
    header = "\t".join([_VERIFIED_SCHEMA, sys.implementation.name, root] + verifier)
    if verifier:
        try:
            with open(record, encoding="utf-8") as stream:
                lines = stream.read().split("\n")
            if (len(lines) > 2 and lines[0] == header and lines[-1] == "end"
                    and lines[1:-1] == _file_states([line.split("\t")[1] for line in lines[1:-1]])):
                with open(manifest_path, encoding="utf-8") as stream:
                    return json.loads(stream.read())
        except (OSError, ValueError, IndexError):
            pass
    started = int(time.time()) * 1_000_000_000
    manifest = verify_runtime_archive_manifest(Path(archive), runtime_root=Path(runtime_dir))
    if verifier:
        try:
            paths = verifier + [archive, manifest_path, str(capi_inventory_path_for_archive(Path(archive)))]
            for member in manifest["members"]:
                source = str(member["source"]).split("/")
                paths.append(os.path.join(root, *source[2:]))
            _record_verified(record, header, paths, started)
        except (OSError, KeyError, TypeError, AttributeError):
            pass  # such as an archive in a directory that cannot be written
    return manifest


def _record_verified(record: str, header: str, paths: list, started: int) -> None:
    lines = _file_states(paths)
    for line in lines:
        fields = line.split("\t")[0].split(",")
        if max(int(fields[2]), int(fields[3])) > started - _SETTLED_NS:
            return
    temporary = record + "." + str(os.getpid()) + ".tmp"
    with open(temporary, "w", encoding="utf-8") as stream:
        stream.write("\n".join([header] + lines + ["end"]))
    os.replace(temporary, record)


def ensure_target_runtime(runtime_dir: str, target: str, *, packaged_archive: str = "",
                          wheel_matches=None, explicit_archive: str | None = None) -> str:
    """Reuse only a source/codegen/target/configuration-matched owned archive."""
    from pcc.tools.runtime_archive_provenance import (
        verify_runtime_archive_manifest, manifest_is_stale_for_current_codegen,
        manifest_codegen_staleness_reason,
    )
    require_self_backend_target(target)
    _require_runtime_platform(target)
    override = str(os.environ.get("PCC_RUNTIME_DIR", "") or "").strip()
    if override:
        runtime_dir = os.path.abspath(override)
        if packaged_archive:
            packaged_archive = os.path.join(runtime_dir, os.path.basename(packaged_archive))
    if not os.path.isdir(runtime_dir):
        raise ValueError("runtime directory not found: " + runtime_dir)
    config = runtime_build_config()
    threads = config["threads"]
    refcount = config["refcount"]
    configuration_name = ("threads-" if threads else "single-") + refcount
    if config.get("gc_stress_every", 0):
        configuration_name += "-gc-stress-" + str(config["gc_stress_every"])
    output = os.path.join(runtime_dir, "build_owned", target,
                          configuration_name,
                          "libpy_runtime_pcc_py.a")
    explicit = (str(os.environ.get("PCC_RUNTIME_ARCHIVE", "") or "").strip()
                if explicit_archive is None else str(explicit_archive).strip())
    if explicit_archive is not None and not explicit:
        raise ValueError("explicit runtime archive path is empty")
    candidates = [os.path.abspath(explicit)] if explicit else [packaged_archive, output]
    for candidate in candidates:
        if not candidate:
            continue
        if not os.path.isfile(candidate):
            if explicit:
                raise ValueError("explicit runtime archive is missing: " + candidate)
            continue
        try:
            # A wheel's stamp binds archive, manifest and inventory bytes.
            # Its source/codegen need not match the consumer's checkout, but
            # target and build configuration must still match the request.
            installed = wheel_matches is not None and wheel_matches(candidate)
            if installed:
                with open(candidate + ".provenance.json", encoding="utf-8") as stream:
                    receipt = json.loads(stream.read())
            else:
                receipt = _verified_manifest(candidate, runtime_dir)
            mismatch = _manifest_configuration_mismatch_reason(receipt, runtime_dir, target, config)
            if not mismatch and not installed:
                mismatch = manifest_codegen_staleness_reason(receipt)
            if not mismatch:
                return candidate
        except (ValueError, OSError, KeyError, TypeError):
            if explicit:
                raise
        if explicit:
            raise ValueError(
                "explicit runtime archive does not match the target/source configuration: " + mismatch
            )
    require_native_provisioning_allowed()
    os.makedirs(os.path.dirname(output), exist_ok=True)
    build_runtime_archive(runtime_dir, output, target)
    receipt = verify_runtime_archive_manifest(Path(output), runtime_root=Path(runtime_dir))
    if not _manifest_matches_config(receipt, runtime_dir, target, config):
        raise ValueError("owned runtime build produced a mismatched target/configuration")
    if manifest_is_stale_for_current_codegen(receipt):
        raise ValueError("owned runtime build produced stale codegen provenance")
    return output


def main(argv=None):
    import argparse
    arguments = sys.argv[1:] if argv is None else list(argv)
    if len(arguments) == 2 and arguments[0] == RUNTIME_MODULE_WORKER_ARG:
        return run_runtime_module_worker(arguments[1])
    from pcc.frontends.python.pipeline_targets import host_target_triple
    parser = argparse.ArgumentParser(description="Build pcc's owned target runtime")
    parser.add_argument("--target", default=host_target_triple())
    parser.add_argument("--output", required=True)
    parser.add_argument("--runtime-dir", default=str(Path(__file__).resolve().parents[2] / "runtime"))
    args = parser.parse_args(arguments)
    require_native_provisioning_allowed()
    os.makedirs(os.path.dirname(os.path.abspath(args.output)), exist_ok=True)
    build_runtime_archive(args.runtime_dir, os.path.abspath(args.output), args.target)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
