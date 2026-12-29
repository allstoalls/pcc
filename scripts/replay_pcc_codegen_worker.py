#!/usr/bin/env python3
"""Replay one frozen Stage2 codegen-worker manifest under a chosen pcc1."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
import sys


MANIFEST_SCHEMA = "pcc.frontends.python.codegen_worker.v4"
REPLAY_SCHEMA = "pcc.codegen-worker-replay.v1"
TIMING_SCHEMA = "pcc.codegen-worker-timing.v1"
CONTEXT_SCHEMA = "pcc.codegen-worker-context.v1"


class ReplayError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def prepare_replay(
    *,
    compiler: Path,
    manifest: Path,
    stage_receipt: Path,
    output_dir: Path,
    native_object: int,
    direct_pco: bool = False,
    exports_path: Path | None = None,
    host_source_root: Path | None = None,
) -> tuple[list[str], dict[str, str]]:
    compiler = compiler.expanduser().resolve(strict=True)
    manifest = manifest.expanduser().resolve(strict=True)
    stage_receipt = stage_receipt.expanduser().resolve(strict=True)
    resolved_exports = None
    if exports_path is not None:
        resolved_exports = exports_path.expanduser().resolve(strict=True)
        if not resolved_exports.is_file():
            raise ReplayError(
                "export override is not a file: " + str(resolved_exports)
            )
    output_dir = output_dir.expanduser().absolute()
    if native_object not in (0, 1):
        raise ReplayError("native-object mode must be 0 or 1")
    if direct_pco and (native_object != 1 or host_source_root is not None):
        raise ReplayError("--direct-pco requires a native compiler and --native-object 1")
    if not os.access(compiler, os.X_OK):
        raise ReplayError("compiler is not executable: " + str(compiler))
    host_sources = None
    if host_source_root is not None:
        host_sources = host_source_root.expanduser().resolve(strict=True)
        if not (host_sources / "pcc" / "__main__.py").is_file():
            raise ReplayError("host source root has no pcc entrypoint")
    if output_dir.exists():
        raise ReplayError("refusing existing replay output: " + str(output_dir))

    lines = manifest.read_text(encoding="utf-8").splitlines()
    if len(lines) < 14 or lines[0] != MANIFEST_SCHEMA:
        raise ReplayError("unsupported or truncated codegen-worker manifest")
    receipt = json.loads(stage_receipt.read_text(encoding="utf-8"))
    receipt_environment = receipt.get("environment")
    if not isinstance(receipt_environment, dict) or not all(
        isinstance(key, str) and isinstance(value, str)
        for key, value in receipt_environment.items()
    ):
        raise ReplayError("Stage2 receipt has no string environment map")

    output_dir.mkdir(parents=True)
    artifact_dir = output_dir / "artifacts"
    private_root = output_dir / "private"
    profile_dir = output_dir / "profile"
    for path in (
        artifact_dir,
        private_root / "home",
        private_root / "tmp",
        private_root / "cache",
        private_root / "pycache",
        profile_dir,
    ):
        path.mkdir(parents=True)
    replay_manifest = output_dir / "worker.manifest"
    result_path = output_dir / "worker.tsv"
    lines[1] = str(result_path)
    lines[2] = str(artifact_dir)
    if resolved_exports is not None:
        lines[3] = str(resolved_exports)
    replay_manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")

    environment = os.environ.copy()
    environment.update(receipt_environment)
    environment.pop("LC_ALL", None)
    # The Stage2 receipt records bootstrap's outer environment, while
    # bootstrap.py and native_deferred._command construct the actual worker
    # environment later. In particular, replaying with an ambient default
    # pass tier silently changes a PIDX-only worker into an LLVM-text worker.
    for child, bootstrap in (
        ("PCC_PYTHON_IR_PASSES", "PCC_BOOTSTRAP_PYTHON_IR_PASSES"),
        ("PCC_RUNTIME_HIGH", "PCC_BOOTSTRAP_RUNTIME_HIGH"),
        ("PCC_RUNTIME_CC", "PCC_BOOTSTRAP_RUNTIME_CC"),
    ):
        if bootstrap in receipt_environment:
            environment[child] = receipt_environment[bootstrap]
    if native_object == 1 and host_sources is None:
        environment.update({
            "PCC_DEFER_FRONTEND_CODEGEN_PLAN": "",
            "PCC_DEFER_FRONTEND_OUTPUT": "",
            "PCC_DEFER_SELF_LINK_PLAN": "",
            "PCC_PY_FRONTEND_IN_PROCESS_CODEGEN": "0",
            "PCC_DIRECT_INDEXED_KERNEL_CAPTURE": "1",
            "PCC_DIRECT_INDEXED_KERNEL_EMIT": "1",
            "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND": "1",
            "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK": "1",
            "PCC_DIRECT_INDEXED_SIDECAR": "0" if direct_pco else "1",
        })
    environment.update(
        {
            "HOME": str(private_root / "home"),
            "TMPDIR": str(private_root / "tmp"),
            "XDG_CACHE_HOME": str(private_root / "cache"),
            "PYTHONPYCACHEPREFIX": str(private_root / "pycache"),
            "PCC_BOOTSTRAP_PROFILE_DIR": str(profile_dir),
            "PCC_PY_FRONTEND_JOBS": "1",
            "PCC_DIRECT_INDEXED_NATIVE_OBJECT": str(native_object),
        }
    )
    compiler_prefix = [str(compiler)]
    if host_sources is not None:
        # Select the host implementation while retaining the manifest's frozen
        # AST/export inputs. This is a Stage1 owner probe, never a pcc1 claim.
        environment["PYTHONPATH"] = str(host_sources)
        environment["PCC_SOURCE_ROOT"] = str(host_sources)
        environment["PCC_REPO_ROOT"] = str(host_sources)
        environment["PCC_DIRECT_INDEXED_SIDECAR"] = "0"
        # -m would otherwise prepend cwd and load the editable checkout ahead
        # of the requested frozen PYTHONPATH root, making both arms identical.
        compiler_prefix.extend(["-P", "-m", "pcc"])
    worker_command = [
        *compiler_prefix,
        "--pcc-python-multi-codegen-worker",
        str(replay_manifest),
    ]
    # Darwin's system time reports byte RSS with -l. Linux may have GNU time
    # (which does not accept -l) or no time executable at all. A fresh host
    # wrapper waits for exactly the launched worker; the external process-tree
    # guard remains the independent timeout, tree-RSS and lock owner.
    timing_receipt = ""
    if sys.platform.startswith("linux"):
        timing_owner = "linux-wait4"
        timing_receipt = str(output_dir / "timing.json")
        command = [
            sys.executable, "-I", "-S", str(Path(__file__).resolve()),
            "--_linux-time", timing_receipt, "--", *worker_command,
        ]
    else:
        timing_owner = "darwin-system-time" if sys.platform == "darwin" else "system-time"
        command = ["/usr/bin/time", "-lp", *worker_command]
    replay_receipt = {
        "schema": REPLAY_SCHEMA,
        "compiler": str(compiler),
        "compiler_sha256": _sha256(compiler),
        "source_manifest": str(manifest),
        "source_manifest_sha256": _sha256(manifest),
        "stage_receipt": str(stage_receipt),
        "stage_receipt_sha256": _sha256(stage_receipt),
        "native_object": native_object,
        "execution_owner": "host-cpython" if host_sources is not None else "native-compiler",
        "host_source_root": "" if host_sources is None else str(host_sources),
        "exports_override": (
            "" if resolved_exports is None else str(resolved_exports)
        ),
        "replay_manifest": str(replay_manifest),
        "result": str(result_path),
        "artifact_dir": str(artifact_dir),
        "command": command,
        "worker_command": worker_command,
        "timing_owner": timing_owner,
        "timing_receipt": timing_receipt,
        "effective_worker_environment": {
            key: environment.get(key, "") for key in (
                "PCC_PYTHON_IR_PASSES",
                "PCC_RUNTIME_HIGH",
                "PCC_RUNTIME_CC",
                "PCC_DIRECT_INDEXED_KERNEL_CAPTURE",
                "PCC_DIRECT_INDEXED_KERNEL_EMIT",
                "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND",
                "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK",
                "PCC_DIRECT_INDEXED_NATIVE_OBJECT",
                "PCC_DIRECT_INDEXED_SIDECAR",
                "PCC_SELF_BACKEND_OBJECT_CACHE",
                "PCC_PY_FRONTEND_IR_CACHE",
            )
        },
    }
    (output_dir / "replay.json").write_text(
        json.dumps(replay_receipt, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return command, environment



class _ContextCaptured(BaseException):
    """Exit the diagnostic coordinator before it launches any codegen worker."""


def capture_host_context(
    *, host_source_root: Path, entry: Path, modules: list[str],
    output_dir: Path, jobs: int,
) -> dict:
    """Capture real host export/AST context for selected singleton workers.

    This is a source-context diagnostic, not a Stage1 build or a native
    compiler qualification. Run in a fresh CPython coordinator, under the
    existing process-tree guard, and stop at the first original codegen
    manifest. No codegen worker, linker, or runtime build is requested.
    """
    if not modules or len(set(modules)) != len(modules) or any(not m for m in modules):
        raise ReplayError("capture requires distinct nonempty module names")
    if not 1 <= jobs <= 6:
        raise ReplayError("capture jobs must be between one and six")
    if sys.implementation.name != "cpython":
        raise ReplayError("source-context capture requires host CPython")
    root = host_source_root.resolve(strict=True)
    entry = entry.resolve(strict=True)
    out = output_dir.absolute()
    if os.path.lexists(out):
        raise ReplayError("refusing existing capture output: " + str(out))
    if not (root / "pcc" / "__main__.py").is_file() or not entry.is_file():
        raise ReplayError("capture requires a PCC source root and a source entry")
    loaded = sys.modules.get("pcc")
    if loaded is not None and Path(loaded.__file__).resolve().parent != root / "pcc":
        raise ReplayError("a different PCC source root is already imported")

    # Canonical direct-indexed source route; no cached object, staged
    # checkpoint, native deferred plan, or two-module host batch.
    capture_env = {
        "PYTHONPATH": str(root),
        "PCC_SOURCE_ROOT": str(root),
        "PCC_REPO_ROOT": str(root),
        "PCC_PY_FRONTEND_JOBS": str(jobs),
        "PCC_SELF_BACKEND_JOBS": str(jobs),
        "PCC_PY_FRONTEND_AST_WIRE": "1",
        "PCC_DIRECT_INDEXED_KERNEL_CAPTURE": "1",
        "PCC_DIRECT_INDEXED_KERNEL_EMIT": "1",
        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK": "1",
        "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND": "1",
        "PCC_DIRECT_INDEXED_NATIVE_OBJECT": "0",
        "PCC_DIRECT_INDEXED_SIDECAR": "0",
        "PCC_HOST_CODEGEN_BATCH": "",
        "PCC_HOST_INDEXED_PROCESS_SPLIT": "",
        "PCC_INDEXED_HANDOFF_REQUEST": "",
        "PCC_STAGE1_CHECKPOINT_DIR": "",
        "PCC_DEFER_FRONTEND_CODEGEN_PLAN": "",
        "PCC_DEFER_FRONTEND_OUTPUT": "",
        "PCC_DEFER_SELF_LINK_PLAN": "",
        "PCC_PY_FRONTEND_IN_PROCESS_CODEGEN": "0",
        "PCC_TEST_NO_NATIVE_PROVISIONING": "1",
    }
    # Preserve selected pass/runtime configuration (not arbitrary environment
    # variables or secrets) so prepare_replay can reproduce the worker route.
    for name in ("PCC_PYTHON_IR_PASSES", "PCC_RUNTIME_HIGH", "PCC_RUNTIME_CC"):
        # An unset option means its default, not the replay caller's setting.
        capture_env[name] = os.environ.get(name, "")
    previous_env = {key: os.environ.get(key) for key in capture_env}
    previous_path = sys.path[:]
    previous_cwd = Path.cwd()
    out.mkdir(parents=True)
    os.environ.update(capture_env)
    sys.path.insert(0, str(root))
    try:
        # The child coordinator uses python -m pcc, so cwd is also part of
        # its import identity. Select the explicit source root for both.
        os.chdir(root)
        from pcc.frontends.python import pipeline, pipeline_frontend_workers
        from pcc.driver.bootstrap_cache_identity import bootstrap_source_sha256

        # Both WorkerManifestBatch.write and the single-manifest path call
        # this serializer. Preserve the batch table for every delegated write.
        original = pipeline_frontend_workers.write_worker_manifest
        receipt: dict = {}

        def capture_manifest(path, result_path, ir_dir, exports_path, ast_dir,
                             src_paths, module_names, assigned_indices, **kwargs):
            if kwargs.get("job_kind", "codegen") != "codegen":
                return original(path, result_path, ir_dir, exports_path, ast_dir,
                                src_paths, module_names, assigned_indices, **kwargs)
            if any(module not in module_names for module in modules):
                missing = [module for module in modules if module not in module_names]
                raise ReplayError("capture modules not in the source closure: "
                                  + ", ".join(missing))
            if not exports_path or not ast_dir:
                raise ReplayError("capture requires published shared exports and ASTs")
            exports = out / "native_exports.json"
            shutil.copy2(exports_path, exports)
            # If the indexed wire uses adjacent sidecars, retain their exact
            # names with the wire. Only regular sibling files are copied.
            original_exports = Path(exports_path)
            for sibling in original_exports.parent.glob(original_exports.name + "*"):
                if sibling.is_file() and sibling.name != original_exports.name:
                    shutil.copy2(sibling, out / sibling.name)
            ast_root = out / "ast"
            artifacts = out / "artifacts"
            ast_root.mkdir()
            artifacts.mkdir()
            manifests = []
            for module in modules:
                index = module_names.index(module)
                source_ast = Path(ast_dir) / ("module_" + str(index) + ".json")
                selected_ast = ast_root / source_ast.name
                shutil.copy2(source_ast, selected_ast)
                manifest = out / ("module_" + str(index) + ".manifest")
                result = out / ("module_" + str(index) + ".tsv")
                original(str(manifest), str(result), str(artifacts), str(exports),
                         str(ast_root), src_paths, module_names, [index], **kwargs)
                manifests.append({
                    "module": module, "index": index,
                    "manifest": str(manifest), "sha256": _sha256(manifest),
                    "result": str(result), "ast": str(selected_ast),
                    "ast_sha256": _sha256(selected_ast),
                    "source_sha256": _sha256(Path(src_paths[index])),
                })
            receipt.update({
                "schema": CONTEXT_SCHEMA,
                "execution_owner": "host-cpython",
                "claim": "source context only; no Stage1 or native qualification",
                "codegen_workers_executed": 0,
                "host_source_root": str(root),
                "source_sha256": bootstrap_source_sha256(root),
                "entry": str(entry), "entry_sha256": _sha256(entry),
                "module_count": len(module_names),
                "exports": str(exports), "exports_sha256": _sha256(exports),
                "manifests": manifests,
                "environment": capture_env,
            })
            raise _ContextCaptured()

        pipeline_frontend_workers.write_worker_manifest = capture_manifest
        try:
            # Use the same closed-world discovery and uncached coordinator as
            # compile_python_multi. Never call its outer compile/link driver:
            # an unavailable worker route must fail, not fall back to serial
            # codegen or trigger an unrelated runtime build.
            src_paths, module_names, recursive_stdlib = (
                pipeline._prepare_single_source_compile_closure(
                    str(entry), pipeline._entry_module_name_from_src(str(entry)),
                    emit_llvm_only=False, ir_scaffold_mode="on",
                    recursive_stdlib=False, python_library=False,
                )
            )
            entry_module = module_names[0]
            src_paths, module_names = pipeline._prepare_multi_source_compile_closure(
                src_paths, module_names, recursive_stdlib=recursive_stdlib,
                ir_scaffold_mode="on", entry_module=entry_module,
            )
            pipeline._validate_package_site_native_abi(src_paths)
            if any(module not in module_names for module in modules):
                raise ReplayError("capture modules not in the source closure")
            sibling_inits = pipeline._order_module_inits(
                src_paths, module_names, entry_module,
            )
            pipeline._release_selfhost_coordinator_lexical_caches(
                src_paths, module_names, entry_module, "on", "self", False, None,
            )
            pipeline._compile_python_multi_codegen_parallel_uncached(
                src_paths, module_names, jobs=jobs, entry_module=entry_module,
                sibling_inits=sibling_inits, ir_scaffold_mode="on", verbose=False,
            )
        except _ContextCaptured:
            pass
        finally:
            pipeline_frontend_workers.write_worker_manifest = original
        if not receipt or (out / "unbuilt").exists():
            raise ReplayError("source capture did not reach a codegen manifest")
        with (out / "capture.json").open("x", encoding="utf-8") as stream:
            json.dump(receipt, stream, indent=2, sort_keys=True)
            stream.write("\n")
        return receipt
    finally:
        os.chdir(previous_cwd)
        sys.path[:] = previous_path
        for key, value in previous_env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _capture_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=capture_host_context.__doc__)
    parser.add_argument("--host-source-root", required=True, type=Path)
    parser.add_argument("--entry", type=Path)
    parser.add_argument("--module", action="append", required=True)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    return parser


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", required=True, type=Path)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--stage-receipt", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--native-object", required=True, type=int, choices=(0, 1))
    parser.add_argument("--direct-pco", action="store_true",
                        help="exercise native direct object emission instead of stopping at PIDX")
    parser.add_argument("--exports-path", type=Path)
    parser.add_argument("--host-source-root", type=Path)
    return parser


def _linux_time(argv: list[str]) -> int:
    """Time one ordinary worker in its inherited supervised process group.

    The receipt is separate from the worker's own stdout and stderr. wait4's
    usage is for the immediate child and its waited descendants; maximum RSS
    is not the synchronized aggregate RSS that the outer guard enforces.
    """
    if not sys.platform.startswith("linux") or not hasattr(os, "wait4"):
        raise ReplayError("Linux wait4 timing is unavailable")
    if len(argv) < 3 or argv[1] != "--":
        raise ReplayError("Linux timing requires a receipt path and worker command")
    receipt_path = Path(argv[0])
    if not receipt_path.is_absolute() or os.path.lexists(receipt_path):
        raise ReplayError("Linux timing requires a fresh absolute receipt path")
    command = argv[2:]
    started = time.monotonic_ns()
    process = subprocess.Popen(command)
    try:
        pid, status, usage = os.wait4(process.pid, 0)
        finished = time.monotonic_ns()
        if pid != process.pid:
            raise ReplayError("wait4 did not return the launched worker")
        process.returncode = os.waitstatus_to_exitcode(status)
    except BaseException:
        # Only clean up this directly owned child. The outer watchdog is
        # responsible for any surviving descendants and its original deadline.
        if process.poll() is None:
            process.kill()
            process.wait()
        raise
    if usage.ru_maxrss <= 0:
        raise ReplayError("wait4 did not report a positive worker maximum RSS")
    receipt = {
        "schema": TIMING_SCHEMA,
        "command": command,
        "returncode": process.returncode,
        "wall_s": (finished - started) / 1_000_000_000,
        "user_s": usage.ru_utime,
        "system_s": usage.ru_stime,
        "cpu_s": usage.ru_utime + usage.ru_stime,
        "cpu_scope": "wait4_child_and_waited_descendants",
        # Linux ru_maxrss is in KiB, not bytes as on Darwin.
        "max_rss_bytes": usage.ru_maxrss * 1024,
        "rss_scope": "wait4_child_maximum_not_tree_aggregate",
    }
    with receipt_path.open("x", encoding="utf-8") as stream:
        json.dump(receipt, stream, indent=2, sort_keys=True, allow_nan=False)
        stream.write("\n")
    return process.returncode if process.returncode >= 0 else 128 - process.returncode


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if argv[:1] == ["--_linux-time"]:
            return _linux_time(argv[1:])
        if argv[:1] == ["--capture-context"]:
            args = _capture_parser().parse_args(argv[1:])
            receipt = capture_host_context(
                host_source_root=args.host_source_root,
                entry=args.entry or args.host_source_root / "pcc" / "__main__.py",
                modules=args.module, output_dir=args.output_dir, jobs=args.jobs,
            )
            print("captured " + str(len(receipt["manifests"])) + " worker contexts")
            return 0
        args = _parser().parse_args(argv)
        command, environment = prepare_replay(
            compiler=args.compiler,
            manifest=args.manifest,
            stage_receipt=args.stage_receipt,
            output_dir=args.output_dir,
            native_object=args.native_object,
            direct_pco=args.direct_pco,
            exports_path=args.exports_path,
            host_source_root=args.host_source_root,
        )
        os.execve(command[0], command, environment)
    except (OSError, ValueError, json.JSONDecodeError, ReplayError) as exc:
        print("codegen worker replay error: " + str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
