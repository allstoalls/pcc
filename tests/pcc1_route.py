"""Route the test suite's compiles through a native pcc.

``PCC_TEST_COMPILER=/path/to/pcc1`` makes every in-process
``pipeline.compile_python`` call in the session compile with that binary
instead of host CPython pcc, and ``pcc.driver.cli_launcher`` (``uv run pcc``,
``.venv/bin/pcc``) exec it.  The whole suite then checks the native compiler
the same way it checks the host one.

A call the native CLI cannot express (the LLVM backend, ``gpu_backend=``,
``profile=`` or unsupported multi-module options) is rejected before
host compilation in strict mode. Non-strict use retains the host fallback.
Every compile -- routed or not -- is appended to
``PCC_TEST_COMPILER_LOG`` (a per-session default is created when it is unset),
and the session summary counts native compiles against host fallbacks by
reason, so the host-only surface is measured rather than silently skipped.
``PCC_TEST_COMPILER_STRICT=1`` fails the session on any unsupported call or host
fallback. Target, raw linker flags and admitted object inputs use the existing
native full CLI; object-shaped raw linker arguments remain explicitly unsupported
because that CLI would change their Python API meaning by reclassifying them.

``PCC_RUNTIME_ARCHIVE`` is required: pcc1 does not rebuild its own runtime.
"""

from __future__ import annotations

import json
import itertools
import hashlib
from functools import partial
import os
import subprocess
import sys


LOG_ENV = "PCC_TEST_COMPILER_LOG"
STRICT_ENV = "PCC_TEST_COMPILER_STRICT"
# Set by the ``host_compiler`` fixture for a test that replaces or observes the
# compiler's own functions. An environment variable reaches pool workers too.
HOST_UNIT_ENV = "PCC_TEST_COMPILER_HOST_UNIT"
_CALL_IDS = itertools.count()
# The session's log and strictness, which outlive a test that clears PCC_*.
_SESSION = {}
_HOST_C_ARTIFACT = None
# Bound before any test replaces subprocess.Popen to forbid external build
# tools: the routed compiler is the compiler under test, not one of those.
_COMPILER_PROCESS = subprocess.Popen
_popen = _COMPILER_PROCESS


def _run_compiler(argv, *, env, timeout=900, **options):
    """``subprocess.run`` with captured text, through the process seam above."""
    if os.name == "posix":
        options["start_new_session"] = True
    with _popen(argv, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, **options) as process:
        if os.name == "posix" and isinstance(process, _COMPILER_PROCESS):
            # The real worker can spawn its own groups or sessions; this
            # capture uses kernel liveness reads without running a helper
            # executable. Inert process models retain their explicit seam.
            from tests.python.process_timeout import run_process_tree_timeout

            return run_process_tree_timeout(
                argv, env=env, timeout=timeout, evidence=None, max_output_bytes=None,
                started_process=process, kernel_states=True,
            )
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except BaseException:
            process.kill()
            raise
    return subprocess.CompletedProcess(argv, process.poll(), stdout, stderr)


def _file_identity(path):
    """Optional evidence must not intercept an expressible negative compile."""
    try:
        path = os.path.abspath(os.fspath(path))
        with open(path, "rb") as stream:
            value = hashlib.file_digest(stream, "sha256").hexdigest()
    except (OSError, TypeError, ValueError):
        value = None
    return {"path": str(path), "sha256": value}


def _compile_inputs(compiler, runtime, source, objects):
    return {"compiler": _file_identity(compiler), "runtime": _file_identity(runtime),
            "source": _file_identity(source), "objects": [_file_identity(path) for path in objects]}


def _session(name):
    return os.environ.get(name) or _SESSION.get(name, "")


def _record(route: str, kind: str, detail: str, **identity) -> None:
    path = _session(LOG_ENV)
    if not path:
        raise RuntimeError(f"{LOG_ENV} is unset; pcc1_route.install() sets it")
    record = {
        "route": route,
        "kind": kind,
        "detail": detail,
        "test": os.environ.get("PYTEST_CURRENT_TEST", ""),
        **identity,
    }
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def log_unrouted(kind: str, detail: str) -> None:
    _record("host", kind, detail)


def summarize(path: str) -> dict:
    """Count compiles per route, and host fallbacks per (kind, reason)."""
    counts = {"native": 0, "native_attempted": 0, "native_completed": 0, "native_failed": 0,
              "native_exec_attempted": 0,
              "native_timeout": 0, "native_error": 0, "host": 0, "unsupported": 0}
    reasons: dict[str, int] = {}
    attempted: set[str] = set()
    completed: set[str] = set()
    anonymous_attempts = 0
    if path and os.path.isfile(path):
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                if not line.strip():
                    continue
                record = json.loads(line)
                route = record.get("route", "host")
                if route == "native":
                    if record.get("event") == "exec_attempt":
                        counts["native_exec_attempted"] += 1
                        continue  # exec cannot report completion from this process.
                    if record.get("event") == "attempt":
                        invocation = record.get("invocation")
                        if isinstance(invocation, str) and invocation:
                            if invocation in attempted:
                                continue
                            attempted.add(invocation)
                        else:
                            anonymous_attempts += 1
                        counts["native_attempted"] += 1
                        continue  # An attempt is not a completed or passed compile.
                    if record.get("event") == "complete":
                        invocation = record.get("invocation")
                        if isinstance(invocation, str) and invocation:
                            if invocation in completed:
                                continue
                            completed.add(invocation)
                        counts["native_completed"] += 1
                    outcome = record.get("outcome", "passed")
                    if outcome != "passed":
                        key = {"failed": "native_failed", "timeout": "native_timeout"}.get(outcome, "native_error")
                        counts[key] += 1
                        continue
                counts[route] = counts.get(route, 0) + 1
                if route in ("host", "unsupported"):
                    key = record.get("kind", "?") + ": " + record.get("detail", "")
                    reasons[key] = reasons.get(key, 0) + 1
    # A duplicate completion for B cannot cancel an unfinished invocation A.
    # Missing attempt identities stay incomplete rather than matching by count.
    counts["native_incomplete"] = len(attempted - completed) + anonymous_attempts
    return {"counts": counts, "host_reasons": reasons}


def native_env(runtime_archive=None) -> dict:
    """Environment for a native compile: no host Python, cc, or auto-build."""
    env = dict(os.environ)
    env.pop("LC_ALL", None)
    if runtime_archive:
        env["PCC_RUNTIME_ARCHIVE"] = str(runtime_archive)
    env.update(
        PCC_HOST_PYTHON="/usr/bin/false",
        PCC_RUNTIME_CC="/usr/bin/false",
        PCC_NO_AUTO_PCC1="1",
        PCC_TEST_COMPILER_ROUTED="1",
    )
    return env


def _host_c_artifact_job():
    from pcc.frontends.c.evaluator import c_evaluator

    job = _HOST_C_ARTIFACT or c_evaluator._compile_translation_unit_artifact_job
    if job is compile_c_artifact or getattr(job, "func", None) is compile_c_artifact:
        raise RuntimeError("original C artifact job unavailable")
    return job


def compile_c_artifact(
    unit, base_dir, use_system_cpp, include_dirs, cpp_args, cache_dir,
    use_compile_cache, frontend_opt_level=None, backend_sig=None,
    target_triple=None, fsanitize=None, evaluation_entry=None, dependencies=None, *,
    _compiler=None, _runtime_archive=None,
):
    import hashlib
    import tempfile

    if os.environ.get(HOST_UNIT_ENV) == "1":
        return _host_c_artifact_job()(
            unit, base_dir, use_system_cpp, include_dirs, cpp_args, cache_dir,
            use_compile_cache, frontend_opt_level, backend_sig, target_triple,
            fsanitize, evaluation_entry, dependencies,
        )
    # The installed partial carries the admitted identity through the existing
    # ProcessPoolExecutor, including spawn, not a later environment override.
    if _compiler is None or _runtime_archive is None:
        raise RuntimeError("C artifact route has no installed compiler identity")
    compiler = _compiler
    from pcc.frontends.c.evaluator.native_artifact import (
        REQUEST_SCHEMA, RESPONSE_SCHEMA, artifact_from_wire,
    )

    def path(value):
        return os.fspath(value) if isinstance(value, os.PathLike) else value

    try:
        if dependencies is not None:
            raise TypeError("dependency collection is not part of the worker request")
        request = {
            "schema": REQUEST_SCHEMA,
            "unit": {"name": unit.name, "path": path(unit.path), "source": unit.source},
            "base_dir": path(base_dir), "use_system_cpp": use_system_cpp,
            "include_dirs": [path(x) for x in include_dirs] if isinstance(include_dirs, (list, tuple)) else include_dirs,
            "cpp_args": cpp_args,
            "cache_dir": path(cache_dir), "use_compile_cache": use_compile_cache,
            "frontend_opt_level": frontend_opt_level, "backend_sig": backend_sig,
            "target_triple": target_triple,
            "fsanitize": fsanitize,
            "evaluation_entry": evaluation_entry,
        }
        request_bytes = json.dumps(request, ensure_ascii=True, sort_keys=True).encode("utf-8")
    except (TypeError, ValueError) as error:
        reason = "C artifact API value has no JSON representation: " + str(error)
        if _session(STRICT_ENV) == "1":
            from pcc.frontends.python import pipeline

            _record("unsupported", "compile_c_artifact", reason)
            raise pipeline.PyPipelineError(reason) from error
        log_unrouted("compile_c_artifact", reason)
        return _host_c_artifact_job()(
            unit, base_dir, use_system_cpp, include_dirs, cpp_args, cache_dir,
            use_compile_cache, frontend_opt_level, backend_sig, target_triple,
            fsanitize, evaluation_entry, dependencies,
        )
    request_sha = hashlib.sha256(request_bytes).hexdigest()
    env = native_env(_runtime_archive)
    identity = {"compiler": compiler, "runtime_archive": env.get("PCC_RUNTIME_ARCHIVE"),
                "target_triple": target_triple, "request_sha256": request_sha,
                "invocation": str(os.getpid()) + ":" + str(next(_CALL_IDS))}
    with tempfile.TemporaryDirectory(prefix="pcc_native_c_unit_") as directory:
        request_path = os.path.join(directory, "request.json")
        output_path = os.path.join(directory, "artifact.json")
        with open(request_path, "xb") as stream:
            stream.write(request_bytes)
        argv = [compiler, "--pcc-c-unit-artifact-worker", request_path, output_path]
        _record("native", "compile_c_artifact", "", event="attempt", **identity)
        try:
            completed = _run_compiler(argv, env=env, timeout=900)
        except subprocess.TimeoutExpired:
            _record("native", "compile_c_artifact", "", event="complete", outcome="timeout", **identity)
            raise
        except BaseException as error:
            _record("native", "compile_c_artifact", type(error).__name__,
                    event="complete", outcome="invocation_error", **identity)
            raise
        try:
            with open(output_path, encoding="utf-8") as stream:
                response = json.load(stream)
            if (not isinstance(response, dict) or response.get("schema") != RESPONSE_SCHEMA
                    or response.get("request_sha256") != request_sha):
                raise ValueError("native C artifact response identity differs")
            if completed.returncode == 0:
                if set(response) != {"schema", "request_sha256", "outcome", "artifact"} or response["outcome"] != "passed":
                    raise ValueError("native C success response differs")
                artifact = artifact_from_wire(response["artifact"], unit.name)
            else:
                if (set(response) != {"schema", "request_sha256", "outcome", "error_type", "error_message"}
                        or response["outcome"] != "failed"
                        or not isinstance(response["error_type"], str)
                        or not isinstance(response["error_message"], str)):
                    raise ValueError("native C failure response differs")
        except (OSError, ValueError, TypeError) as error:
            _record("native", "compile_c_artifact", str(error), event="complete",
                    outcome="invalid_artifact", returncode=completed.returncode, **identity)
            raise RuntimeError("native C artifact unavailable or invalid: " + str(error)
                               + "\n" + completed.stderr[-8000:]) from error
        _record("native", "compile_c_artifact", "", event="complete",
                outcome="passed" if completed.returncode == 0 else "failed",
                returncode=completed.returncode, **identity)
        if completed.returncode == 0:
            return artifact
        # Preserve common actual frontend rejection types, not arbitrary
        # imports or success inferred from an expected negative test.
        from pcc.frontends.c.parse.plyparser import ParseError
        error_types = {"ParseError": ParseError, "TypeError": TypeError,
                       "ValueError": ValueError, "RuntimeError": RuntimeError,
                       "NotImplementedError": NotImplementedError,
                       "AssertionError": AssertionError}
        kind = response["error_type"]
        if kind in error_types:
            raise error_types[kind](response["error_message"])
        frontend_error = _frontend_error(kind, response["error_message"])
        if frontend_error is not None:
            raise frontend_error
        # Classes with additional state (for example OSError.errno/filename)
        # are not equivalent to a generic message. Keep this visible as a gap,
        # even when a caller happens to catch the RuntimeError below.
        _record("unsupported", "compile_c_artifact",
                "native exception contract not represented: " + kind, **identity)
        raise RuntimeError("native C " + kind + ": " + response["error_message"])


def _multi_request(src_paths, out_path, *, verbose=False, emit_llvm_only=False,
                   entry_module=None, module_names=None, ir_scaffold_mode=None,
                   backend=None, target_triple=None, recursive_stdlib=False,
                   runtime_archive=None, link_args=(), object_inputs=(), profile=None):
    from pcc.frontends.python.native_multi_artifact import REQUEST_SCHEMA, validate_request
    from pcc.frontends.python.pipeline_modes import normalize_native_backend_name

    if ((backend is not None and not isinstance(backend, str))
            or normalize_native_backend_name(backend) != "self"):
        raise ValueError("multi-module backend differs")
    if profile is not None:
        raise ValueError("multi-module profile cannot preserve mutable API state")
    if not isinstance(link_args, (tuple, list)):
        raise ValueError("multi-module link_args container unsupported")
    if not isinstance(object_inputs, (tuple, list)):
        raise ValueError("multi-module object_inputs container unsupported")
    if not isinstance(src_paths, (tuple, list)):
        raise ValueError("multi-module source container unsupported")
    if module_names is not None and not isinstance(module_names, (tuple, list)):
        raise ValueError("multi-module names container unsupported")
    return validate_request({
        "schema": REQUEST_SCHEMA, "src_paths": [os.fspath(p) for p in src_paths],
        "out_path": os.fspath(out_path), "module_names": None if module_names is None else list(module_names),
        "entry_module": entry_module, "emit_llvm_only": emit_llvm_only, "verbose": verbose,
        "ir_scaffold_mode": ir_scaffold_mode, "backend": "self", "target_triple": target_triple,
        "recursive_stdlib": recursive_stdlib,
        "runtime_archive": None if runtime_archive is None else os.fspath(runtime_archive),
        "link_args": [str(argument) for argument in link_args],
        "object_inputs": [os.fspath(path) for path in object_inputs],
    })


_FRONTEND_ERROR_MODULES = {
    "CodegenError": "pcc.frontends.c.codegen.c_declaration_state",
    "BitFieldAddressError": "pcc.frontends.c.codegen.c_declaration_state",
    "ComplexInitializerError": "pcc.frontends.c.codegen.c_complex_lowering",
    "SemanticError": "pcc.frontends.c.codegen.c_codegen",
}


def _frontend_error(kind, message):
    """Rebuild a frontend rejection whose whole state is in its message.

    ``None`` means the class has state the worker's response does not carry.
    """
    import importlib
    import re

    if kind in _FRONTEND_ERROR_MODULES:
        return getattr(importlib.import_module(_FRONTEND_ERROR_MODULES[kind]), kind)(message)
    if kind == "CppDiagnostic":
        from pcc.frontends.c.parse.plyparser import Coord
        from pcc.frontends.cpp.diagnostics import CppDiagnostic

        parts = re.fullmatch(r"(.*?):(\d+)(?::(\d+))?: (cpp\.[a-z0-9.-]+): (.*)", message, re.DOTALL)
        if parts:
            column = None if parts[3] is None else int(parts[3])
            return CppDiagnostic(parts[4], parts[5], Coord(parts[1], int(parts[2]), column))
    return None


def _python_failure(compiler, completed):
    """The exception host pcc raises for the diagnostic a native compile printed.

    A located diagnostic is a ``PyFrontendError``; the command also names a
    builtin class it did not expect. Everything else is a pipeline failure.
    """
    import builtins
    import re
    from pcc.frontends.python.pipeline_modes import PyPipelineError
    from pcc.frontends.python.types import PyFrontendError, SourceSpan

    report = (f"{compiler} exited {completed.returncode}:\n"
              + completed.stdout[-4000:] + completed.stderr[-8000:])
    found = re.search(r"error: PCC-PY-COMPILE-001: \[python-frontend\] (.*?)\n  note: exception_type=(\w+)",
                      completed.stderr, re.DOTALL)
    if found is None:
        return PyPipelineError(report)
    located = re.fullmatch(r"([^\n]*?):(\d+):(\d+): error: (.*?)(?:\nhint: (.*))?", found[1], re.DOTALL)
    if located:
        line, column = int(located[2]), int(located[3])
        return PyFrontendError(SourceSpan(located[1], line, column, line, column), located[4], located[5])
    kind = getattr(builtins, found[2], None)
    if kind in (NotImplementedError, TypeError, ValueError, RuntimeError, SyntaxError):
        return kind(report)
    return PyPipelineError(report)


def install() -> None:
    compiler = os.environ["PCC_TEST_COMPILER"]
    if not os.path.isfile(compiler):
        raise RuntimeError(f"PCC_TEST_COMPILER is not a file: {compiler}")
    if not os.environ.get("PCC_RUNTIME_ARCHIVE"):
        raise RuntimeError("PCC_TEST_COMPILER needs PCC_RUNTIME_ARCHIVE")
    if not os.environ.get(LOG_ENV):
        # Set in the controlling process before xdist starts its workers, so
        # every worker appends to the one session log.
        import tempfile

        os.environ[LOG_ENV] = os.path.join(
            tempfile.gettempdir(), f"pcc-test-compiler-{os.getpid()}.jsonl"
        )

    _SESSION.clear()
    _SESSION.update({name: os.environ.get(name, "") for name in (LOG_ENV, STRICT_ENV)})

    from pcc.frontends.python import pipeline
    from pcc.frontends.c.evaluator import c_evaluator

    host_compile = pipeline.compile_python
    host_multi = pipeline.compile_python_multi
    global _HOST_C_ARTIFACT
    if getattr(c_evaluator._compile_translation_unit_artifact_job, "func", None) is not compile_c_artifact:
        _HOST_C_ARTIFACT = c_evaluator._compile_translation_unit_artifact_job

    def compile_python(
        src_path,
        out_path,
        *,
        verbose=False,
        emit_llvm_only=False,
        ir_scaffold_mode=None,
        backend=None,
        gpu_backend=None,
        target_triple=None,
        recursive_stdlib=False,
        python_library=False,
        runtime_archive=None,
        link_args=(),
        object_inputs=(),
        freestanding_unit=None,
        profile=None,
    ):
        host_unit = os.environ.get(HOST_UNIT_ENV) == "1"
        reason = "host unit" if host_unit else ""
        if recursive_stdlib and not (host_unit or python_library) and freestanding_unit is None and gpu_backend is None:
            # The compiler itself compiles this through the multi-module entry.
            module = pipeline._entry_module_name_from_src(os.fspath(src_path))
            return compile_python_multi(
                [src_path], out_path, verbose=verbose, emit_llvm_only=emit_llvm_only,
                entry_module=module, module_names=[module], ir_scaffold_mode=ir_scaffold_mode,
                backend=backend, target_triple=target_triple, recursive_stdlib=True,
                runtime_archive=runtime_archive, link_args=link_args,
                object_inputs=object_inputs, profile=profile)
        if reason:
            pass
        elif backend not in (None, "self"):
            reason = "backend=" + str(backend)
        elif recursive_stdlib and python_library:
            reason = "recursive_stdlib with python_library"
        elif freestanding_unit is not None:
            reason = "freestanding_unit is an in-memory unit the native CLI cannot receive"
        elif profile is not None:
            reason = "profile"
        elif gpu_backend is not None:
            reason = "gpu_backend=" + str(gpu_backend)
        elif (str(os.environ.get("PCC_SELF_LINK", "")).strip().lower() != "cc"
              and any(not str(arg).startswith(("-", "@"))
                      and str(arg).lower().endswith((".o", ".obj")) for arg in link_args)):
            reason = "object-shaped raw link_args cannot retain their API meaning in the native CLI"
        native_objects = []
        if not reason and object_inputs:
            if not isinstance(object_inputs, (tuple, list)):
                reason = "object_inputs container cannot retain its API meaning in the native CLI"
            elif str(os.environ.get("PCC_SELF_LINK", "")).strip().lower() == "cc":
                reason = "explicit object_inputs with the cc linker cannot retain their API meaning in the native CLI"
            else:
                for value in object_inputs:
                    try:
                        path = os.fspath(value)
                    except TypeError:
                        path = None
                    if (not isinstance(path, str) or path.startswith(("-", "@"))
                            or not path.lower().endswith((".o", ".obj"))):
                        reason = "object_inputs path cannot retain its API meaning in the native CLI"
                        break
                    native_objects.append(path)
        if reason:
            if not host_unit:
                if _session(STRICT_ENV) == "1":
                    _record("unsupported", "compile_python", reason)
                    raise pipeline.PyPipelineError("strict pcc1 route unsupported: " + reason)
                log_unrouted("compile_python", reason)
            return host_compile(
                src_path,
                out_path,
                verbose=verbose,
                emit_llvm_only=emit_llvm_only,
                ir_scaffold_mode=ir_scaffold_mode,
                backend=backend,
                gpu_backend=gpu_backend,
                target_triple=target_triple,
                recursive_stdlib=recursive_stdlib,
                python_library=python_library,
                runtime_archive=runtime_archive,
                link_args=link_args,
                object_inputs=object_inputs,
                freestanding_unit=freestanding_unit,
                profile=profile,
            )
        argv = [
            compiler,
            "--backend",
            "self",
            "--ir-scaffold",
            ir_scaffold_mode or "on",
        ]
        if target_triple is not None:
            argv += ["--target", target_triple]
        if verbose:
            argv.append("--verbose")
        for argument in link_args:
            argv += ["--link-arg", str(argument)]
        # Do not validate object existence/content/output aliases here: an
        # expressible negative must reach the real native admission path too.
        for path in native_objects:
            argv += ["--link-arg", path]
        if python_library:
            argv.append("--python-library")
        if emit_llvm_only:
            argv += ["--emit-llvm", str(out_path), str(src_path)]
        else:
            argv += [str(src_path), "-o", str(out_path)]
        env = native_env(runtime_archive)
        identity = {"compiler": compiler, "runtime_archive": env.get("PCC_RUNTIME_ARCHIVE"),
                    "target_triple": target_triple,
                    "invocation": str(os.getpid()) + ":" + str(next(_CALL_IDS))}
        # The pressure owner opts in for its one program. Ordinary suite
        # compiles retain their original cost and negative-call behavior.
        evidence = bool(os.environ.get("PCC_TEST_COMPILER_HASH_INPUTS"))
        if evidence:
            identity.update(inputs=_compile_inputs(compiler, env.get("PCC_RUNTIME_ARCHIVE"), src_path, native_objects),
                            output_path=os.path.abspath(os.fspath(out_path)))
        _record("native", "compile_python", "", event="attempt", **identity)
        try:
            completed = _run_compiler(argv, env=env, timeout=900)
        except subprocess.TimeoutExpired:
            _record("native", "compile_python", "", event="complete", outcome="timeout", **identity)
            raise
        except BaseException as error:
            _record("native", "compile_python", type(error).__name__,
                    event="complete", outcome="invocation_error", **identity)
            raise
        completion = ({"inputs_after": _compile_inputs(compiler, env.get("PCC_RUNTIME_ARCHIVE"), src_path, native_objects),
                       "output": _file_identity(out_path)} if evidence else {})
        _record("native", "compile_python", "", event="complete",
                outcome="passed" if completed.returncode == 0 else "failed",
                returncode=completed.returncode, **identity, **completion)
        if verbose:
            sys.stderr.write(completed.stderr)
        if completed.returncode != 0:
            raise _python_failure(compiler, completed)
        return None

    def compile_python_multi(*args, **kwargs):
        import tempfile
        from pcc.frontends.python.native_multi_artifact import RESPONSE_SCHEMA

        if os.environ.get(HOST_UNIT_ENV) == "1":
            return host_multi(*args, **kwargs)
        try:
            request = _multi_request(*args, **kwargs)
        except (TypeError, ValueError) as error:
            reason = str(error)
            if _session(STRICT_ENV) == "1":
                _record("unsupported", "compile_python_multi", reason)
                raise pipeline.PyPipelineError("strict pcc1 route unsupported: " + reason)
            log_unrouted("compile_python_multi", reason)
            return host_multi(*args, **kwargs)

        env = native_env(request["runtime_archive"])
        raw = json.dumps(request, ensure_ascii=True, separators=(",", ":")).encode("utf-8")
        request_sha = hashlib.sha256(raw).hexdigest()
        identity = {"compiler": compiler, "runtime_archive": env.get("PCC_RUNTIME_ARCHIVE"),
                    "target_triple": request["target_triple"], "request_sha256": request_sha,
                    "invocation": str(os.getpid()) + ":" + str(next(_CALL_IDS))}
        with tempfile.TemporaryDirectory(prefix="pcc_native_multi_") as directory:
            request_path = os.path.join(directory, "request.json")
            response_path = os.path.join(directory, "response.json")
            with open(request_path, "xb") as stream:
                stream.write(raw)
            argv = [compiler, "--pcc-python-multi-worker", request_path, response_path]
            _record("native", "compile_python_multi", "", event="attempt", **identity)
            try:
                completed = _run_compiler(argv, env=env, timeout=900)
            except subprocess.TimeoutExpired:
                _record("native", "compile_python_multi", "", event="complete", outcome="timeout", **identity)
                raise
            except BaseException as error:
                _record("native", "compile_python_multi", type(error).__name__,
                        event="complete", outcome="invocation_error", **identity)
                raise
            if completed.returncode != 0:
                _record("native", "compile_python_multi", "", event="complete",
                        outcome="failed", returncode=completed.returncode, **identity)
                raise _python_failure(compiler, completed)
            try:
                with open(response_path, encoding="utf-8") as stream:
                    response = json.load(stream)
                if response != {"schema": RESPONSE_SCHEMA, "request_sha256": request_sha,
                                "outcome": "passed"} or not os.path.isfile(request["out_path"]):
                    raise ValueError("native Python multi response differs")
            except (OSError, ValueError, TypeError) as error:
                _record("native", "compile_python_multi", str(error), event="complete",
                        outcome="invalid_artifact", returncode=completed.returncode, **identity)
                raise pipeline.PyPipelineError("native Python multi unavailable or invalid: " + str(error))
            _record("native", "compile_python_multi", "", event="complete", outcome="passed",
                    returncode=completed.returncode, **identity)
            if request["verbose"]:
                sys.stdout.write(completed.stdout)
                sys.stderr.write(completed.stderr)
            return None


    # What pcc.diagnostics.wiring marks its wrapper with stays readable.
    compile_python.__dict__.update(vars(host_compile))
    compile_python_multi.__dict__.update(vars(host_multi))
    pipeline.compile_python = compile_python
    pipeline.compile_python_multi = compile_python_multi
    c_evaluator._compile_translation_unit_artifact_job = partial(
        compile_c_artifact, _compiler=compiler,
        _runtime_archive=os.environ["PCC_RUNTIME_ARCHIVE"],
    )
