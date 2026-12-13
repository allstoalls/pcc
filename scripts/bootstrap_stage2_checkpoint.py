"""Host identity/lease owner for the native-only Stage2 checkpoint route."""
from __future__ import annotations

import copy
import os
from pathlib import Path
import platform
import stat
import sys
import time
import uuid

from scripts.bootstrap_stage1_checkpoint import (
    digest, file_identity, read_json, settings_identity, source_inventory,
    write_immutable_json,
)
from pcc.frontends.python.pipeline_stage2_checkpoint import BUILD, PREFIX, completed_count


class CheckpointError(ValueError):
    pass


def _require(condition, message):
    if not condition:
        raise CheckpointError(message)


def _build_identity(options, compiler, environment):
    archive = Path(environment["PCC_RUNTIME_ARCHIVE"]).resolve(strict=True)
    _require(archive == Path(environment.get("PCC_THREADED_RUNTIME_ARCHIVE", str(archive))).resolve(),
             "Stage2 checkpoint requires one explicit runtime archive")
    compiler_path = Path(compiler).resolve(strict=True)
    _require(os.access(compiler_path, os.X_OK), "Stage2 compiler is not executable")
    with compiler_path.open("rb") as stream:
        _require(stream.read(4) == b"\x7fELF", "Stage2 compiler is not a native ELF")
    return {
        "stage": 2, "owner": "native-pcc1", "target": "x86_64-unknown-linux-gnu",
        "compiler": file_identity(compiler_path), "runtime": file_identity(archive),
        "source": source_inventory(Path(options.repo_root)),
        "settings": settings_identity(environment),
        "guard_cap": options.max_tree_rss_bytes, "guard_timeout": options.stage_timeout,
        "source_root": str(Path(options.repo_root).resolve()),
        "output": str(options.stage_output(2).absolute()),
    }


def _validate_route(options, command):
    _require(sys.platform == "linux" and platform.machine().lower() in ("x86_64", "amd64")
             and sys.implementation.name == "cpython",
             "Stage2 checkpoint launcher requires CPython Linux x86-64")
    _require(options.backend == "self" and options.runtime_cc == "pcc" and options.runtime_high == "py"
             and options.start_stage == 2 and options.reuse_stage1 and not options.clean
             and len(command) == 1 and Path(command[0]).resolve() == options.stage_output(1).resolve(),
             "Stage2 checkpoint requires --from-stage 2 --reuse-stage1 and native self pcc1")
    _require(options.external_memory_guard == "0" and options.requested_tree_rss_bytes > 0
             and options.max_tree_rss_bytes > 0
             and options.max_tree_rss_bytes <= 16 * 1024**3
             and options.env.get("PCC_BOOTSTRAP_UNSAFE_HIGH_MEMORY_JOBS") != "1"
             and options.env.get("PCC_BOOTSTRAP_MEASURE_COMPILE_WINDOW") != "1",
             "Stage2 checkpoint requires the ordinary bounded process-tree guard")
    _require(options.defer_frontend_codegen == "0" and options.defer_self_link == "0"
             and options.in_process_codegen == "0",
             "Stage2 checkpoint requires direct guarded PCO, not deferred/in-process codegen")
    _require(bool(options.env.get("PCC_RUNTIME_ARCHIVE")), "Stage2 checkpoint needs explicit runtime archive")
    _require(options.env.get("PCC_BOOTSTRAP_PYTHON_LIBPYTHON", "off").lower() in ("0", "off", "false")
             and options.env.get("PCC_PYTHON_LIBPYTHON", "off").lower() in ("0", "off", "false"),
             "Stage2 checkpoint requires libpython off")
    _require(options.smoke_refcount_audit == "1", "Stage2 checkpoint requires ordinary refcount smoke audit")
    for name in ("PCC_STAGE1_CHECKPOINT_DIR", "PCC_DEBUG_SELF_IR_DUMP_DIR",
                 "PCC_INDEXED_HANDOFF_REQUEST", "PCC_DIRECT_INDEXED_KERNEL_VALIDATE",
                 "PCC_TEXT_INDEXED_KERNEL_EMIT", "PCC_HOST_INDEXED_PROCESS_SPLIT",
                 "PCC_STAGE2_WORKER_CPU_ASM_DIR"):
        _require(not options.env.get(name) or options.env.get(name) == "0",
                 "Stage2 checkpoint conflicts with " + name)


def _lease(root):
    import fcntl

    path = root / ".lock"
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        _require(stat.S_ISREG(os.fstat(fd).st_mode), "checkpoint lease is not a regular file")
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        actual = os.stat(path, follow_symlinks=False)
        held = os.fstat(fd)
        _require((actual.st_dev, actual.st_ino) == (held.st_dev, held.st_ino),
                 "checkpoint lease path changed")
        return fd
    except BaseException:
        os.close(fd)
        raise


def run_checkpointed_stage(stage, output, command, options, run_stage_impl):
    from scripts import bootstrap

    _validate_route(options, command)
    root = Path(options.stage2_checkpoint).expanduser().resolve()
    repository = Path(options.repo_root).resolve()
    _require(root != repository and root != options.out_dir.resolve()
             and not any(root.is_relative_to(repository / name) for name in ("pcc", "scripts", "utils")),
             "Stage2 checkpoint needs a separate directory outside source inputs")
    root.mkdir(parents=True, exist_ok=True)
    for name in (".lock", "build.json", "graph.json", "objects", "modules", "attempts"):
        _require(not (root / name).is_symlink(), "checkpoint store contains a symlink: " + name)
    fd = _lease(root)
    try:
        selected = copy.copy(options)
        selected.env = {key: value for key, value in options.env.items() if not key.startswith(PREFIX)}
        selected.env.update(
            PCC_DIRECT_INDEXED_NATIVE_OBJECT="1", PCC_DIRECT_INDEXED_SIDECAR="0",
            PCC_PY_FRONTEND_IR_CACHE="0", PCC_SELF_BACKEND_OBJECT_CACHE="0",
            PCC_PY_FRONTEND_WORKER_TIMING="1", PCC_NO_AUTO_PCC1="1",
            PCC_HOST_PCC="/usr/bin/false", PCC_HOST_PYTHON="/usr/bin/false",
        )
        archive = str(Path(selected.env["PCC_RUNTIME_ARCHIVE"]).resolve(strict=True))
        selected.env["PCC_RUNTIME_ARCHIVE"] = archive
        if selected.env.get("PCC_THREADED_RUNTIME_ARCHIVE"):
            _require(Path(selected.env["PCC_THREADED_RUNTIME_ARCHIVE"]).resolve() == Path(archive),
                     "Stage2 checkpoint requires one explicit runtime archive")
        selected.env["PCC_THREADED_RUNTIME_ARCHIVE"] = archive
        environment = bootstrap.stage_environment(2, selected)
        _require(environment["PCC_DIRECT_INDEXED_KERNEL_CAPTURE"] == "1"
                 and environment["PCC_DIRECT_INDEXED_KERNEL_EMIT"] == "1",
                 "Stage2 checkpoint requires direct indexed capture and emission")
        payload = _build_identity(selected, command[0], environment)
        identity = digest(payload)
        envelope = {"schema": BUILD, "identity_sha256": identity, "payload": payload}
        build = root / "build.json"
        if build.exists():
            _require(read_json(build) == envelope, "Stage2 checkpoint build identity differs")
        else:
            # Refuse adoption of unbound old objects/attempts/graph.
            _require(all(path.name == ".lock" for path in root.iterdir()),
                     "unbound Stage2 checkpoint contents")
            write_immutable_json(build, envelope)
        for name in ("objects", "modules", "attempts"):
            (root / name).mkdir(exist_ok=True)
        attempt = uuid.uuid4().hex
        attempt_dir = root / "attempts" / attempt
        attempt_dir.mkdir()
        previous = sum(path.is_dir() for path in (root / "attempts").iterdir()) - 1
        selected.stage2_checkpoint_context = {
            PREFIX + "DIR": str(root), PREFIX + "BUILD": identity,
            PREFIX + "ATTEMPT": attempt, PREFIX + "PROGRAM": str(output.absolute()),
            PREFIX + "LEASE_FD": str(fd),
        }
        selected.stage2_checkpoint_lock_fd = fd
        selected.checkpoint_guard_dir = attempt_dir / "guard"
        selected.profile_dir = str(attempt_dir / "profile")
        selected.keep_process_samples = True
        started = time.monotonic()
        write_immutable_json(attempt_dir / "started.json", {
            "schema": "pcc.stage2-checkpoint.attempt-start.v1", "build": identity,
            "attempt": attempt, "guard": str(attempt_dir / "guard/result.json"),
        })
        print("PCC_STAGE2_CHECKPOINT_START previous_attempts=" + str(previous)
              + " uninterrupted_performance_acceptance=0")
        try:
            run_stage_impl(stage, output, command, selected)
            # A stale pcc1 without checkpoint support may otherwise ignore
            # env and appear successful. Require native coordinator receipts.
            count = completed_count(str(root), identity)
            ready = read_json(attempt_dir / "link-ready.json")
            graph = read_json(root / "graph.json")
            _require(ready == {"schema": "pcc.stage2-checkpoint.link-ready.v1",
                               "build": identity, "graph": graph["identity_sha256"],
                               "attempt": attempt, "module_count": count},
                     "Stage2 checkpoint production linker preflight did not complete")
            guard = read_json(attempt_dir / "guard/result.json")
            _require(guard.get("status") == "COMPLETE" and guard.get("returncode") == 0
                     and guard.get("peak_tree_rss_bytes", -1) >= 0
                     and guard["peak_tree_rss_bytes"] <= options.max_tree_rss_bytes,
                     "Stage2 checkpoint requires successful original guard")
            _require(_build_identity(selected, command[0], environment) == payload,
                     "Stage2 checkpoint source/compiler/runtime changed during attempt")
            final = {
                "schema": "pcc.stage2-checkpoint.attempt-finish.v1", "build": identity,
                "attempt": attempt, "status": "COMPLETE", "modules": count,
                "output": file_identity(output), "smoke": "PASS",
                "stage3_fixed_point": "not_claimed", "uninterrupted_performance_acceptance": False,
                "attempt_elapsed_ms": int((time.monotonic() - started) * 1000),
            }
            write_immutable_json(attempt_dir / "finished.json", final)
            print("PCC_BOOTSTRAP_STAGE_CHECKPOINT_RESULT stage=2"
                  + " modules=" + str(count) + " output=" + str(output)
                  + " rc=0 checkpoint=" + ("complete_resumed" if previous else "complete_cold"))
        except BaseException:
            # Failure may not leave a success-shaped stage2 output. A later
            # attempt may re-link from already committed native objects.
            output.unlink(missing_ok=True)
            raise
    finally:
        # Do NOT LOCK_UN: the guard/coordinator/workers inherit the same open
        # file description. If launcher dies before them the lease must remain.
        os.close(fd)
