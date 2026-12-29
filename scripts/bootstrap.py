#!/usr/bin/env python3
"""Portable self-host bootstrap: host pcc0 -> pcc1 -> pcc2 -> pcc3.

Usage:
  scripts/bootstrap.py [--stage N] [--from-stage N] [--reuse-stage1]
                       [--stage1-checkpoint DIR] [--stage2-checkpoint DIR] [--out-dir DIR] [--clean]

  scripts/bootstrap.py --stage 1
      Build pcc1.  ``--stage 3 --reuse-stage1`` reuses an existing
      OUT_DIR/pcc1 and runs only stage2/stage3 + the fixed-point check.
  scripts/bootstrap.py --from-stage 3 --stage 3 --reuse-stage1
      Run only stage3 + the pcc2/pcc3 comparison against an existing pcc2.
  scripts/bootstrap.py --require-stage3
      Run stage3 even when pcc2 is byte-identical to pcc1.
  scripts/bootstrap.py --clean
      Remove every stage artifact under the output directory.

Runtime defaults for every stage:
  PCC_BOOTSTRAP_RUNTIME_CC=pcc
  PCC_BOOTSTRAP_RUNTIME_HIGH=py
  PCC_BOOTSTRAP_PYTHON_IR_PASSES=${PCC_PYTHON_IR_PASSES:-off}
  PCC_BOOTSTRAP_PY_FRONTEND_JOBS=${PCC_PY_FRONTEND_JOBS:-auto} for stage2+
  PCC_BOOTSTRAP_STAGE1_PY_FRONTEND_JOBS=${PCC_PY_FRONTEND_JOBS:-6}
  PCC_BOOTSTRAP_SELF_BACKEND_JOBS=${PCC_SELF_BACKEND_JOBS:-6}
  PCC_BOOTSTRAP_MACHO_LINK_JOBS=${PCC_MACHO_LINK_JOBS:-8}
  PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES=17179869184
  PCC_BOOTSTRAP_AUTO_TREE_RSS_CEILING_BYTES=17179869184 (when no explicit cap)
  PCC_BOOTSTRAP_MIN_TREE_RSS_BYTES=1
  PCC_BOOTSTRAP_STAGE_TIMEOUT=1800

This is the whole build entry in Python (it replaces ``bootstrap.sh``): no
bash/sh, no ``uname``, no ``codesign``, no ``cmp``, no ``stat``, no external
tool of any kind.  The owned ``self`` backend is the only backend: the
previous shell default silently selected the LLVM oracle on anything that was
not Darwin/arm64, and the oracle route is gone with the llvmlite dependency
(``--backend llvm`` now fails closed).  The native execution gate (run the
freshly built compiler, then compile and run a smoke program with it) runs on
every host, and the fixed-point check requires byte-identical images on
every platform and format -- no metadata-normalized acceptance.  The fixed
point is the first native stage whose output equals the compiler that built
it: pcc2 == pcc1 ends the chain after stage2, otherwise stage3 must give
pcc3 == pcc2 (``stage2_reproduces_its_compiler`` states why).

The coordinator's Stage2+ auto default keeps the combined codegen pool at
two workers.  After it exits, deferred frontend-only workers use their
indexed AST memory estimates within the same tree budget.  A numeric override
above two requires PCC_BOOTSTRAP_UNSAFE_HIGH_MEMORY_JOBS=1; ordinary agents,
tests and performance runners must never set that escape hatch.
"""

from __future__ import annotations

import argparse
from collections.abc import Mapping
import contextlib
from dataclasses import dataclass
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
MAIN_PY = ROOT / "pcc" / "__main__.py"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import bootstrap_parity
from scripts import perf_host_load

_GIB = 1024 * 1024 * 1024
# Six backend workers (the user, 2026-11-26: "use 6 workers", not all
# cores); the tree RSS cap still bounds their memory.
SAFE_MAX_JOBS = 6
SAFE_MAX_LINK_JOBS = 8
SAFE_MAX_TREE_RSS_BYTES = 16 * _GIB
# Permit the explicit two-hour CI Stage1 allowance without changing the
# local default or any memory limit (scripts/ci_worker_size_prior_gate.py).
SAFE_MAX_STAGE_TIMEOUT = 7200
SAFE_MAX_HOST_MEMORY_RESERVE_BYTES = 8 * _GIB

_USAGE = __doc__ or ""


class BootstrapError(RuntimeError):
    """A bootstrap usage/validation failure with a process exit code."""

    def __init__(self, message: str, exit_code: int = 2) -> None:
        super().__init__(message)
        self.exit_code = exit_code


def _configured_host_memory_reserve_bytes(environment):
    from scripts.run_process_tree_sample import (
        ProcessTreeSampleError,
        configured_host_memory_reserve_bytes,
    )

    try:
        return configured_host_memory_reserve_bytes(environment)
    except ProcessTreeSampleError as exc:
        raise BootstrapError(str(exc)) from exc


COMPILE_WINDOW_SCHEMA = "pcc.compile-process-window.v1"

class Options:
    """Resolved bootstrap settings (environment defaults + CLI overrides)."""

    def __init__(self, env: dict[str, str]) -> None:
        self.env = dict(env)
        self.stage1_worker_traceback = env.get("PCC_BOOTSTRAP_STAGE1_WORKER_TRACEBACK") == "1"
        self.stage1_admission_log = env.get("PCC_BOOTSTRAP_STAGE1_ADMISSION_LOG", "")
        self.repo_root = ROOT
        self.out_dir = Path(
            env.get("PCC_BOOTSTRAP_OUT_DIR") or (ROOT / "build" / "bootstrap")
        )
        self.runtime_cc = env.get("PCC_BOOTSTRAP_RUNTIME_CC") or "pcc"
        self.runtime_high = env.get("PCC_BOOTSTRAP_RUNTIME_HIGH") or "py"
        self.python_ir_passes = (
            env.get("PCC_BOOTSTRAP_PYTHON_IR_PASSES")
            or env.get("PCC_PYTHON_IR_PASSES")
            or "off"
        )
        self.py_frontend_jobs = (
            env.get("PCC_BOOTSTRAP_PY_FRONTEND_JOBS")
            or env.get("PCC_PY_FRONTEND_JOBS")
            or "auto"
        )
        # Six Stage1 workers: on a 12-core host "auto" allowed ten once
        # memory admission stopped holding them to three or four.
        self.stage1_py_frontend_jobs = (
            env.get("PCC_BOOTSTRAP_STAGE1_PY_FRONTEND_JOBS")
            or env.get("PCC_PY_FRONTEND_JOBS")
            or "6"
        )
        self.self_backend_jobs = (
            env.get("PCC_BOOTSTRAP_SELF_BACKEND_JOBS")
            or env.get("PCC_SELF_BACKEND_JOBS")
            or "6"
        )
        self.macho_link_jobs = (
            env.get("PCC_BOOTSTRAP_MACHO_LINK_JOBS")
            or env.get("PCC_MACHO_LINK_JOBS")
            or "8"
        )
        # ``auto`` for these two lanes means the documented safe default; the
        # frontend lane keeps ``auto`` for the compiler to resolve.
        if self.self_backend_jobs == "auto":
            self.self_backend_jobs = "6"
        if self.macho_link_jobs == "auto":
            self.macho_link_jobs = "8"
        self.max_tree_rss_bytes = _env_int(
            env, "PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES", SAFE_MAX_TREE_RSS_BYTES
        )
        self.requested_tree_rss_bytes = (
            self.max_tree_rss_bytes if env.get("PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES") else 0
        )
        self.auto_tree_rss_ceiling_bytes = _env_int(
            env, "PCC_BOOTSTRAP_AUTO_TREE_RSS_CEILING_BYTES", SAFE_MAX_TREE_RSS_BYTES
        )
        self.min_tree_rss_bytes = _env_int(env, "PCC_BOOTSTRAP_MIN_TREE_RSS_BYTES", 1)
        self.memory_budget_selection = {}
        self.stage_timeout = _env_int(env, "PCC_BOOTSTRAP_STAGE_TIMEOUT", 1800)
        self.host_memory_reserve_bytes = _configured_host_memory_reserve_bytes(env)
        self.external_memory_guard = (
            env.get("PCC_BOOTSTRAP_EXTERNAL_MEMORY_GUARD") or "0"
        )
        self.in_process_codegen = env.get("PCC_BOOTSTRAP_IN_PROCESS_CODEGEN") or "0"
        self.defer_frontend_codegen = (
            env.get("PCC_BOOTSTRAP_DEFER_FRONTEND_CODEGEN") or "1"
        )
        self.defer_self_link = env.get("PCC_BOOTSTRAP_DEFER_SELF_LINK") or "1"
        self.profile_dir = env.get("PCC_BOOTSTRAP_PROFILE_DIR") or ""
        self.stage_exec_delay = env.get("PCC_BOOTSTRAP_STAGE_EXEC_DELAY") or "0.10"
        self.keep_process_samples = bool(
            env.get("PCC_BOOTSTRAP_KEEP_PROCESS_SAMPLES")
        )
        self.reuse_stage1 = _is_truthy(env.get("PCC_BOOTSTRAP_REUSE_STAGE1", "0"))
        self.require_stage3 = _is_truthy(env.get("PCC_BOOTSTRAP_REQUIRE_STAGE3", "0"))
        self.backend = "self"
        self.backend_explicit = False
        self.start_stage = 1
        self.stage_limit = 3
        self.clean = False
        self.stage1_checkpoint = None
        self.stage2_checkpoint = None
        self.stage2_checkpoint_context = None
        self.stage2_checkpoint_lock_fd = None
        self.checkpoint_attempt = None
        self.checkpoint_guard_dir = None
        self.executable_suffix = ".exe" if os.name == "nt" else ""

    def stage_output(self, stage: int) -> Path:
        return self.out_dir / ("pcc" + str(stage) + self.executable_suffix)

    def child_env(self) -> dict[str, str]:
        """Environment for child processes: never inherit LC_ALL."""

        environment = dict(self.env)
        environment.pop("LC_ALL", None)
        environment.pop("PCC_BOOTSTRAP_STAGE1_WORKER_TRACEBACK", None)
        environment.pop("PCC_BOOTSTRAP_STAGE1_ADMISSION_LOG", None)
        environment.pop("PCC_WORKER_ADMISSION_LOG", None)
        return environment


def _env_int(env: dict[str, str], key: str, default: int) -> int:
    raw = env.get(key)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise BootstrapError(f"invalid bootstrap resource limit: {key}={raw}") from exc


def _is_truthy(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _validate_worker_budget(label: str, value: str, safe_max: int, env) -> None:
    # Mirrors the shell guard: only a numeric value above the safe maximum is
    # rejected.  A non-numeric value (``auto``) is the compiler's own choice.
    if value.isdigit() and int(value) > safe_max and env.get(
        "PCC_BOOTSTRAP_UNSAFE_HIGH_MEMORY_JOBS"
    ) != "1":
        raise BootstrapError(
            f"unsafe bootstrap worker budget: {label}={value} exceeds {safe_max}; "
            "set PCC_BOOTSTRAP_UNSAFE_HIGH_MEMORY_JOBS=1 only for an explicitly "
            "isolated machine"
        )


def _validate_resource_limit(
    label: str, value: int, safe_max: int, env
) -> None:
    if value < 1:
        raise BootstrapError(f"invalid bootstrap resource limit: {label}={value}")
    if value > safe_max and env.get("PCC_BOOTSTRAP_UNSAFE_HIGH_MEMORY_JOBS") != "1":
        raise BootstrapError(
            f"unsafe bootstrap resource limit: {label}={value} exceeds {safe_max}"
        )


def validate_settings(options: Options) -> Options:
    """Fail closed before any compilation starts (also on ``--help``)."""

    env = options.env
    _validate_worker_budget(
        "PCC_BOOTSTRAP_PY_FRONTEND_JOBS", options.py_frontend_jobs, SAFE_MAX_JOBS, env
    )
    _validate_worker_budget(
        "PCC_BOOTSTRAP_STAGE1_PY_FRONTEND_JOBS",
        options.stage1_py_frontend_jobs,
        SAFE_MAX_JOBS,
        env,
    )
    _validate_worker_budget(
        "PCC_SELF_BACKEND_JOBS", options.self_backend_jobs, SAFE_MAX_JOBS, env
    )
    _validate_worker_budget(
        "PCC_MACHO_LINK_JOBS", options.macho_link_jobs, SAFE_MAX_LINK_JOBS, env
    )
    _validate_resource_limit(
        "PCC_BOOTSTRAP_MAX_TREE_RSS_BYTES",
        options.max_tree_rss_bytes,
        SAFE_MAX_TREE_RSS_BYTES,
        env,
    )
    _validate_resource_limit(
        "PCC_BOOTSTRAP_AUTO_TREE_RSS_CEILING_BYTES",
        options.auto_tree_rss_ceiling_bytes,
        SAFE_MAX_TREE_RSS_BYTES,
        env,
    )
    if not 0 < options.min_tree_rss_bytes <= options.auto_tree_rss_ceiling_bytes:
        raise BootstrapError("minimum bootstrap tree budget must fit the automatic ceiling")
    _validate_resource_limit(
        "PCC_BOOTSTRAP_STAGE_TIMEOUT",
        options.stage_timeout,
        SAFE_MAX_STAGE_TIMEOUT,
        env,
    )
    _validate_resource_limit(
        "PCC_BOOTSTRAP_HOST_MEMORY_RESERVE_BYTES",
        options.host_memory_reserve_bytes,
        SAFE_MAX_HOST_MEMORY_RESERVE_BYTES,
        env,
    )
    return options


def parse_args(argv: list[str], options: Options) -> Options:
    parser = argparse.ArgumentParser(
        prog="scripts/bootstrap.py",
        description="Portable self-host bootstrap: pcc0 -> pcc1 -> pcc2 -> pcc3.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=_USAGE.split("Runtime defaults", 1)[0],
    )
    parser.add_argument("--stage", type=int, choices=(1, 2, 3), default=3)
    parser.add_argument(
        "--from-stage", "--start-stage", dest="start_stage", type=int, choices=(1, 2, 3),
        default=1,
    )
    parser.add_argument("--reuse-stage1", action="store_true")
    parser.add_argument(
        "--require-stage3", action="store_true",
        help="run stage3 even when stage2 already reproduced its compiler",
    )
    parser.add_argument(
        "--stage1-checkpoint", metavar="DIR",
        help="durably checkpoint host Stage1 objects; resume only an identical build",
    )
    parser.add_argument(
        "--stage2-checkpoint", metavar="DIR",
        help="durably checkpoint guarded native Stage2 direct objects (Linux x86-64)",
    )
    parser.add_argument(
        "--backend",
        choices=("self",),
        default=None,
        help=(
            "owned backend; only 'self' exists. The LLVM oracle route was "
            "removed when llvmlite stopped being a dependency, so passing "
            "'llvm' fails here instead of silently selecting a dead path."
        ),
    )
    parser.add_argument("--out-dir", default=None)
    parser.add_argument("--clean", action="store_true")
    args = parser.parse_args(argv)

    options.stage_limit = args.stage
    options.start_stage = args.start_stage
    options.clean = args.clean
    if args.out_dir:
        options.out_dir = Path(args.out_dir)
    if args.reuse_stage1:
        options.reuse_stage1 = True
    if args.require_stage3:
        options.require_stage3 = True
    if args.stage1_checkpoint:
        options.stage1_checkpoint = Path(args.stage1_checkpoint)
        if options.reuse_stage1 or options.start_stage != 1 or options.clean:
            raise BootstrapError(
                "--stage1-checkpoint cannot combine with --reuse-stage1, "
                "--clean or --from-stage > 1"
            )
    if args.stage2_checkpoint:
        options.stage2_checkpoint = Path(args.stage2_checkpoint)
        if (options.stage1_checkpoint or options.start_stage != 2
                or not options.reuse_stage1 or options.clean or options.stage_limit < 2):
            raise BootstrapError(
                "--stage2-checkpoint requires --from-stage 2 --reuse-stage1 and cannot combine "
                "with --stage1-checkpoint or --clean"
            )
    if args.backend is not None:
        options.backend = args.backend
        options.backend_explicit = True
    return options


def now_ms() -> int:
    return int(time.monotonic() * 1000)


def banner(title: str) -> None:
    print("")
    print("=" * 62)
    print(" " + title)
    print("=" * 62)


def _children_cpu_seconds() -> float | None:
    """CPU time of reaped children, or None where ``resource`` is absent."""

    try:
        import resource
    except ImportError:  # pragma: no cover - Windows
        return None
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return float(usage.ru_utime) + float(usage.ru_stime)


def _children_cpu_split() -> tuple[float, float] | None:
    try:
        import resource
    except ImportError:  # pragma: no cover - Windows
        return None
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return float(usage.ru_utime), float(usage.ru_stime)


def cache_identity_environment(options: Options, environment: dict[str, str]) -> None:
    """Derive content-addressed cache namespaces when the caller did not."""

    if (
        environment.get("PCC_PY_FRONTEND_IR_CACHE_IDENTITY")
        and environment.get("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY")
    ):
        pass
    else:
        command = ["-m", "pcc.driver.bootstrap_cache_identity"]
        python = _host_python_command()
        completed = subprocess.run(
            [*python, *command],
            cwd=str(ROOT),
            env=environment,
            capture_output=True,
            text=True,
            check=False,
        )
        lines = completed.stdout.splitlines() if completed.returncode == 0 else []
        if len(lines) >= 2 and lines[0] and lines[1]:
            environment.setdefault("PCC_PY_FRONTEND_IR_CACHE_IDENTITY", lines[0])
            environment.setdefault("PCC_SELF_BACKEND_OBJECT_CACHE_IDENTITY", lines[1])
    environment.setdefault(
        "PCC_SELF_BACKEND_OBJECT_CACHE_DIR",
        str(ROOT / "build" / "bootstrap-pytest-object-cache"),
    )


def _host_python_command() -> list[str]:
    """The interpreter used for stage1 / host-side helpers."""

    uv = shutil.which("uv")
    if uv:
        return [uv, "run", "python"]
    return [sys.executable]


def stage_environment(stage: int, options: Options) -> dict[str, str]:
    environment = _without_stage2_checkpoint(options.child_env())
    if stage == 2 and getattr(options, "stage2_checkpoint_context", None):
        environment.update(options.stage2_checkpoint_context)
    if stage == 1 and options.stage1_worker_traceback:
        environment["PCC_DEBUG_WORKER_RERAISE"] = "1"
    if stage == 1 and options.stage1_admission_log:
        environment["PCC_WORKER_ADMISSION_LOG"] = options.stage1_admission_log
    if stage != 1 or options.checkpoint_attempt is None:
        environment = _without_stage1_checkpoint(environment)
    frontend_jobs = (
        options.stage1_py_frontend_jobs
        if stage == 1
        else options.py_frontend_jobs
    )
    environment.update(
        {
            "PCC_RUNTIME_CC": options.runtime_cc,
            "PCC_RUNTIME_HIGH": options.runtime_high,
            "PCC_PYTHON_IR_PASSES": options.python_ir_passes,
            "PCC_PY_FRONTEND_JOBS": frontend_jobs,
            "PCC_SELF_BACKEND_JOBS": options.self_backend_jobs,
            "PCC_MACHO_LINK_JOBS": options.macho_link_jobs,
            "PCC_WORKER_TREE_BUDGET_BYTES": str(options.max_tree_rss_bytes),
        }
    )
    indexed_emit = environment.get("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1")
    indexed_capture = environment.get("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1")
    environment.update(
        {
            "PCC_DIRECT_INDEXED_KERNEL_CAPTURE": indexed_capture,
            "PCC_DIRECT_INDEXED_KERNEL_EMIT": indexed_emit,
            "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK": "1",
            "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND": "1",
        }
    )
    return environment


def _without_stage1_checkpoint(environment: dict[str, str]) -> dict[str, str]:
    return {
        name: value for name, value in environment.items()
        if not name.startswith("PCC_STAGE1_CHECKPOINT_")
    }


def _without_stage2_checkpoint(environment: dict[str, str]) -> dict[str, str]:
    return {name: value for name, value in environment.items()
            if not name.startswith("PCC_STAGE2_CHECKPOINT_")}


def _plan_paths(stage: int, out_exe: Path, options: Options) -> tuple[str, str, str]:
    """Return ``(codegen_plan, deferred_plan, error)`` for this stage."""

    if stage == 1:
        return "", "", ""
    codegen_plan = ""
    deferred_plan = ""
    if options.defer_frontend_codegen == "1":
        codegen_plan = str(out_exe) + ".pcc-codegen-plan"
        for suffix in ("", ".internal-inputs", ".link-profile.json", ".result.json"):
            Path(codegen_plan + suffix).unlink(missing_ok=True)
    if options.defer_self_link == "1":
        deferred_plan = str(out_exe) + ".pcc-link-plan"
        for suffix in ("", ".inputs", ".profile.json", ".result.json"):
            Path(deferred_plan + suffix).unlink(missing_ok=True)
    if codegen_plan:
        for value in (
            options.child_env().get("PCC_DIRECT_INDEXED_KERNEL_EMIT", "1"),
            options.child_env().get("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "1"),
        ):
            if not _is_truthy(value):
                return (
                    codegen_plan,
                    deferred_plan,
                    "native deferred codegen requires "
                    "PCC_DIRECT_INDEXED_KERNEL_CAPTURE=1 and "
                    "PCC_DIRECT_INDEXED_KERNEL_EMIT=1",
                )
    return codegen_plan, deferred_plan, ""


_OWNERSHIP_FAULT_MESSAGES = (
    "refcount operation on an unmanaged pointer",
    "object cell freed twice",
)


# A failure-only, bounded projection of the existing stderr. Do not expose
# arbitrary worker text, paths, pointer values or the whole compiler log.
_SMOKE_PROBE_OPERATIONS = (
    "incref_prepare", "incref_checked_tail", "decref_prepare", "decref_checked_tail",
)


def _smoke_phase_label(line: str) -> str:
    if line.startswith("pcc coarse phase "):
        prefix, fields = "coarse", ("scope", "phase", "event")
    elif line.startswith("pcc pipeline phase "):
        prefix, fields = "pipeline", ("name",)
    else:
        return ""
    # Reject arbitrary/unbounded values, and project only the expected keys.
    values = {}
    for word in line.split():
        key, sep, value = word.partition("=")
        if sep and key in fields:
            if key in values or not value or len(value) > 80 or not all(
                ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for ch in value
            ):
                return ""
            values[key] = value
    if len(values) != len(fields):
        return ""
    return prefix + " " + " ".join(key + "=" + values[key] for key in fields)


def _smoke_ownership_context(stderr_text: str) -> list[str]:
    before = []
    after = []
    fault = ""
    operation = ""
    pending_operation = False
    operations = {"pcc runtime: refcount provenance operation=" + name: name for name in _SMOKE_PROBE_OPERATIONS}
    for line in stderr_text.splitlines():
        if not fault:
            for message in _OWNERSHIP_FAULT_MESSAGES:
                if message in line:
                    fault = message
                    break
            if fault:
                pending_operation = (fault == _OWNERSHIP_FAULT_MESSAGES[0]
                                     and line.startswith("pcc runtime: "))
                continue
            label = _smoke_phase_label(line)
            if label:
                before.append(label)
                if len(before) > 3:
                    before.pop(0)
        else:
            if pending_operation:
                # Only bind the immediately adjacent fixed label to the
                # first refcount report; never borrow a later worker hit.
                operation = operations.get(line, "")
                pending_operation = False
            label = _smoke_phase_label(line)
            if label:
                after.append(label)
                if len(after) == 3:
                    break
    if not fault:
        return []
    result = ["  ownership context before: " + label for label in before]
    result.append("  ownership context first fault: " + fault)
    if operation:
        result.append("  ownership context operation: " + operation)
    result.extend("  ownership context after: " + label for label in after)
    return result


def audit_rerun_returncode(returncode: int, stderr_text: str) -> int:
    """Reclassify an otherwise-green smoke that reported an ownership fault.

    A segfault or link failure keeps its own code: those are a different class
    from the refcount-provenance audit, and stage gating tells them apart by
    exit code.  A passing smoke that reported a fault becomes 97.
    """

    if any(message in stderr_text for message in _OWNERSHIP_FAULT_MESSAGES):
        return 97 if returncode == 0 else returncode
    return returncode


def _smoke_runtime_archive(options: Options) -> str:
    """The runtime archive the native smoke compile must link against.

    A compiled stage binary cannot rebuild the runtime archive (the rebuild
    needs host Python), so it must be handed an explicit archive: without one
    the native compiler treats the archive as unproved, enters the
    ``PCC_RUNTIME_CC``/host-Python rebuild path, and fails closed with
    "no-libpython function unavailable: ..._acquire_runtime_build_lock" —
    even when the archive on disk is current for the host.  That made the
    stage barrier depend on the archive's freshness state instead of on the
    freshly built compiler.
    """

    explicit = (options.env.get("PCC_RUNTIME_ARCHIVE") or "").strip()
    if explicit:
        return explicit
    candidates = []
    runtime_dir = (options.env.get("PCC_RUNTIME_DIR") or "").strip()
    if runtime_dir:
        candidates.append(Path(runtime_dir) / "libpy_runtime_pcc_py.a")
    candidates.append(ROOT / "pcc" / "runtime" / "libpy_runtime_pcc_py.a")
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return ""


def owned_runtime_archive(environment: Mapping[str, str]) -> str:
    """The runtime archive Stage2 links: explicit, else the owned one.

    The owned builder keeps its archive under
    ``pcc/runtime/build_owned/<target>/<configuration>/`` (or
    ``PCC_RUNTIME_DIR``) and reuses it only when its sources, codegen,
    target and configuration match, rebuilding it otherwise.  Stage1's
    host compile links that same archive.  A ``libpy_runtime_pcc_py.a``
    directly under ``pcc/runtime`` is an older layout the builder no
    longer writes.
    """

    explicit = (environment.get("PCC_RUNTIME_ARCHIVE") or "").strip()
    if explicit:
        return explicit
    from pcc.frontends.python.owned_runtime_build import ensure_target_runtime
    from pcc.frontends.python.pipeline_targets import host_target_triple

    try:
        return ensure_target_runtime(str(ROOT / "pcc" / "runtime"), host_target_triple())
    except Exception as exc:  # noqa: BLE001 - report the owner's refusal
        raise BootstrapError(
            "cannot select the owned runtime archive: " + type(exc).__name__ + ": " + str(exc)
            + "; set PCC_RUNTIME_ARCHIVE to a verified archive"
        ) from exc


_SMOKE_PROGRAM = """\
def exercise(value):
    items = [value]
    alias = items
    try:
        raise ValueError("probe")
    except ValueError:
        alias.append(42)
    print(items is alias, items[0] + items[1])

def searched(value):
    return value in {"a", "b"}, value not in ("a", "c"), value in ["b", 1]

exercise(2 ** 80)
print(searched("b"), searched(1))
"""


def _check_smoke_result(compiler: Path, program: Path, stdout: bytes, stderr: str) -> int:
    from scripts.verify_nolibpython import check_native_linkage

    # Only the supervisor runs the constant reference program. Neither
    # native compiler nor its output can delegate work to this interpreter.
    reference = io.StringIO()
    with contextlib.redirect_stdout(reference):
        exec(_SMOKE_PROGRAM, {})
    if stdout.replace(b"\r\n", b"\n") != reference.getvalue().encode() or stderr:
        print(f"stage smoke differs from CPython: stdout={stdout!r} stderr={stderr[-512:]!r}",
              file=sys.stderr)
        return 98
    for path in (compiler, program):
        try:
            libraries = check_native_linkage(path)
        except (OSError, ValueError) as error:
            print(f"stage smoke linkage failed for {path.name}: {error}", file=sys.stderr)
            return 99
        print(f"stage smoke {path.name} libraries={libraries!r}")
    print(f"stage smoke matches CPython: {reference.getvalue().strip()}")
    return 0


def _smoke_environment(stage: int, options: Options) -> dict[str, str]:
    """Keep an explicitly split host compiler on its complete stage route."""
    environment = _without_stage2_checkpoint(_without_stage1_checkpoint(options.child_env()))
    # Audit both compilation and execution, including a resumed stage.
    environment["PCC_GC_REFCOUNT_PROVENANCE_PROBE"] = "2"
    if _is_truthy(environment.get("PCC_HOST_INDEXED_PROCESS_SPLIT", "")):
        # child_env contains the opt-in flag, but only stage_environment
        # supplies its direct capture policy and measured admission budget.
        # Never copy compilation checkpoints or diagnostic output paths.
        selected = stage_environment(stage, options)
        for name in selected:
            if name.startswith("PCC_DIRECT_"):
                environment[name] = selected[name]
        budget = options.max_tree_rss_bytes
        inherited = _env_int(environment, "PCC_WORKER_TREE_BUDGET_BYTES", 0)
        if inherited > 0:
            budget = min(budget, inherited)
        environment["PCC_WORKER_TREE_BUDGET_BYTES"] = str(budget)
    return environment


def stage_exec_barrier(out_exe: Path, stage: int, options: Options) -> int:
    """Native execution gate: run the built compiler and a smoke program.

    The gate is not Darwin-only.  Every host runs ``--help`` and then compiles
    and executes a smoke program with the freshly built compiler; on Darwin the
    previous implementation additionally waited for the code-signature cache,
    which is now only the short delay below.
    """

    help_result = subprocess.run(
        [str(out_exe), "--help"],
        cwd=str(ROOT),
        env=_without_stage2_checkpoint(_without_stage1_checkpoint(options.child_env())),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if help_result.returncode:
        print(f"stage {stage} smoke --help failed: rc={help_result.returncode}", file=sys.stderr)
        return help_result.returncode
    if options.stage_exec_delay and options.stage_exec_delay != "0":
        time.sleep(float(options.stage_exec_delay))
    smoke_dir = Path(tempfile.mkdtemp(prefix="stage-smoke.", dir=str(options.out_dir)))
    try:
        smoke_src = smoke_dir / "smoke.py"
        smoke_out = smoke_dir / ("smoke.exe" if os.name == "nt" else "smoke")
        smoke_err = smoke_dir / "smoke.stderr"
        smoke_src.write_text(_SMOKE_PROGRAM, encoding="utf-8")
        environment = _smoke_environment(stage, options)
        environment.update(
            {
                "PCC_RUNTIME_CC": options.runtime_cc,
                "PCC_RUNTIME_HIGH": options.runtime_high,
            }
        )
        smoke_archive = _smoke_runtime_archive(options)
        if smoke_archive:
            environment["PCC_RUNTIME_ARCHIVE"] = smoke_archive
        native = bootstrap_parity.native_environment(environment, smoke_dir)
        smoke_commands = (
            (
                "compile",
                [
                    str(out_exe),
                    "--ir-scaffold=on",
                    "--backend", options.backend,
                    str(smoke_src),
                    "-o", str(smoke_out),
                ],
            ),
            ("execution", [str(smoke_out)]),
        )
        for phase, command in smoke_commands:
            try:
                with smoke_err.open("wb") as error_stream:
                    completed = subprocess.run(
                        command,
                        cwd=str(ROOT),
                        env=native,
                        stdout=subprocess.PIPE if phase == "execution" else subprocess.DEVNULL,
                        stderr=error_stream,
                        check=False,
                    )
            except OSError as error:
                print(f"stage smoke {phase} failed: {error}", file=sys.stderr)
                return 127
            returncode = completed.returncode
            try:
                stderr_text = smoke_err.read_text(encoding="utf-8", errors="replace")
            except OSError as error:
                print(f"stage smoke {phase} could not read ownership audit: {error}", file=sys.stderr)
                return returncode or 97
            if any(message in stderr_text for message in _OWNERSHIP_FAULT_MESSAGES):
                print(f"stage smoke {phase}: ownership audit failed", file=sys.stderr)
                audit_lines = sorted(
                    {
                        line.replace("pcc runtime: ", "  ", 1)
                        for line in stderr_text.splitlines()
                        if line.startswith("pcc runtime: ")
                    }
                )
                for line in audit_lines:
                    print(line, file=sys.stderr)
                try:
                    for line in _smoke_ownership_context(stderr_text):
                        print(line, file=sys.stderr)
                except BaseException:
                    # Extra diagnostics must never replace the original gate result.
                    pass
                failing_command = out_exe if phase == "compile" else smoke_out
                print(
                    f"  rerun {failing_command} with PCC_GC_REFCOUNT_PROVENANCE_PROBE=3 "
                    "to abort at the site",
                    file=sys.stderr,
                )
            returncode = audit_rerun_returncode(returncode, stderr_text)
            if returncode != 0:
                if stderr_text:
                    print(f"stage smoke {phase} stderr:", file=sys.stderr)
                    for line in stderr_text.splitlines()[-20:]:
                        print(line, file=sys.stderr)
                return returncode
        status = _check_smoke_result(out_exe, smoke_out, completed.stdout, stderr_text)
        if status:
            return status
        return bootstrap_parity.verify(out_exe, smoke_src, completed.stdout, environment)
    finally:
        shutil.rmtree(smoke_dir, ignore_errors=True)


def write_stage_result_json(
    stage: int,
    out_exe: Path,
    options: Options,
    *,
    compile_elapsed_ms: int,
    barrier_elapsed_ms: int,
    stage_elapsed_ms: int,
    returncode: int,
    barrier_returncode: int,
    cpu_split: tuple[float, float] | None,
    host_load: dict | None = None,
) -> None:
    if not options.profile_dir:
        return
    path = Path(options.profile_dir) / f"stage{stage}.result.json"
    payload = {
        "schema": "pcc.bootstrap_stage_result.v1",
        "stage": int(stage),
        "output": str(out_exe),
        "backend": options.backend,
        "memory_budget_selection": options.memory_budget_selection,
        "compile_wall_ms": int(compile_elapsed_ms),
        "publish_barrier_ms": int(barrier_elapsed_ms),
        "wall_ms": int(stage_elapsed_ms),
        "returncode": int(returncode),
        "publish_barrier_returncode": int(barrier_returncode),
        "metric_scopes": {
            "compile_wall_ms": "end_to_end_elapsed",
            "compile_time_real_ms": "end_to_end_elapsed",
            "compile_user_ms": "timed_command_plus_waited_children_cpu",
            "compile_sys_ms": "timed_command_plus_waited_children_cpu",
            "publish_barrier_ms": "end_to_end_elapsed",
            "wall_ms": "end_to_end_elapsed_including_publish_barrier",
        },
        "comparison_contract": {
            "primary_compute_metrics": ["compile_user_ms", "compile_sys_ms"],
            "wall_metric_role": "paired_end_to_end_observation",
            "required_comparison": "adjacent_alternating_same_environment_pairs",
            "single_wall_verdict_allowed": False,
        },
    }
    if host_load is not None:
        payload["host_load"] = host_load
    if cpu_split is not None:
        payload["compile_user_ms"] = int(cpu_split[0] * 1000)
        payload["compile_sys_ms"] = int(cpu_split[1] * 1000)
        payload["compile_time_real_ms"] = int(compile_elapsed_ms)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def _write_stage_time_file(
    stage: int, options: Options, compile_elapsed_ms: int, cpu_split
) -> None:
    if not options.profile_dir:
        return
    if cpu_split is None:
        body = f"real_s={compile_elapsed_ms / 1000.0:.3f}\n"
    else:
        body = (
            f"real_s={compile_elapsed_ms / 1000.0:.3f}\n"
            f"user_s={cpu_split[0]:.3f}\n"
            f"sys_s={cpu_split[1]:.3f}\n"
        )
    path = Path(options.profile_dir) / f"stage{stage}.time"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")


def _posix_guard_command(
    guard_dir: Path, options: Options, target: list[str]
) -> list[str]:
    command = [
        sys.executable,
        str(SCRIPTS / "run_process_tree_sample.py"),
        "--result", str(guard_dir / "result.json"),
        "--samples", str(guard_dir / "samples.tsv"),
        "--stdout", str(guard_dir / "target.stdout"),
        "--stderr", str(guard_dir / "target.stderr"),
        "--cwd", str(ROOT),
        "--timeout", str(options.stage_timeout),
        "--interval", "0.25",
        "--progress-interval", "30",
        "--no-performance-lock",
    ]
    if _guard_reselects_memory(options):
        # Final admission belongs to the enforcement process: its startup may
        # have reduced headroom since Bootstrap's planning observation.
        command += [
            "--auto-tree-rss-ceiling-bytes", str(options.max_tree_rss_bytes),
            "--min-tree-rss-bytes", str(options.min_tree_rss_bytes),
        ]
    else:
        command += ["--max-tree-rss-bytes", str(options.max_tree_rss_bytes)]
    if sys.platform == "darwin" and options.env.get("PCC_BOOTSTRAP_MEASURE_COMPILE_WINDOW") != "1":
        command += [
            "--darwin-preflight-reserve-bytes",
            str(options.host_memory_reserve_bytes),
        ]
    if options.env.get("PCC_BOOTSTRAP_MEASURE_COMPILE_WINDOW") == "1":
        command.append("--preserve-worker-budget")
    if options.keep_process_samples:
        command.append("--process-rss-history")
    command += ["--", *target]
    return command


def _guard_reselects_memory(options: Options) -> bool:
    return (sys.platform == "darwin"
            and options.stage1_checkpoint is None
            and options.memory_budget_selection.get("selection_kind") == "automatic")


def _write_memory_admission(stage: int, options: Options, status: str, **details) -> None:
    path = options.out_dir / f"stage{stage}.memory-budget.json"
    payload = {
        "schema": "pcc.bootstrap_memory_admission.v1", "stage": stage,
        "status": status, "memory_budget_selection": options.memory_budget_selection,
        **details,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n")


def _read_final_guard_memory_budget(
    guard_dir: Path, options: Options, stage: int, *, guard_returncode: int | None = None,
) -> None:
    path = guard_dir / "result.json"
    context = str(path)
    if guard_returncode is not None:
        context += f" (guard returncode={guard_returncode})"
    try:
        receipt = json.loads(path.read_text())
        if not isinstance(receipt, dict):
            raise ValueError("receipt must be a JSON object")
        status = receipt.get("status")
        if status in (None, "", "RUNNING"):
            raise BootstrapError(
                "incomplete final guard memory receipt: " + context
                + f": status={status!r}; guard did not publish a final result"
            )
        if not isinstance(status, str):
            raise ValueError("guard status must be a string")
        selection = receipt.get("memory_budget_selection")
        if selection is None:
            selection = {}
        if not isinstance(selection, dict):
            raise ValueError("memory budget selection must be a JSON object")
        if status == "PREFLIGHT_REJECTED":
            options.memory_budget_selection = selection
            _write_memory_admission(
                stage, options, "PREFLIGHT_REJECTED", admission_owner="process_tree_guard",
                error=receipt.get("error", ""), guard_receipt=str(path),
            )
            return
        if "max_tree_rss_bytes" not in selection:
            raise BootstrapError(
                "incomplete final guard memory receipt: " + context
                + f": status={status!r}; final memory selection has no max_tree_rss_bytes"
            )
        selected = selection["max_tree_rss_bytes"]
        if type(selected) is not int:
            raise ValueError("final automatic cap must be an integer")
        if not options.min_tree_rss_bytes <= selected <= options.max_tree_rss_bytes:
            raise ValueError("final automatic cap lies outside the admitted bounds")
    except FileNotFoundError as exc:
        raise BootstrapError("missing final guard memory receipt: " + context) from exc
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise BootstrapError(
            "invalid final guard memory receipt: " + context + ": " + str(exc)
        ) from exc
    options.max_tree_rss_bytes = selected
    options.memory_budget_selection = selection
    _write_memory_admission(
        stage, options, "ADMITTED", admission_owner="process_tree_guard",
        guard_receipt=str(path), guard_status=receipt["status"],
    )


def _windows_guarded_run(
    guard_dir: Path, options: Options, target: list[str], environment: dict[str, str]
) -> int:
    """Job-object supervised run for Windows (the ``ps`` sampler is POSIX)."""

    from scripts.platform_process_watchdog import run as watchdog_run

    log_path = guard_dir / "target.log"
    status = "OK"
    record: dict[str, object] = {}
    returncode = 0
    try:
        record = watchdog_run(
            target,
            cwd=ROOT,
            env=environment,
            log_path=log_path,
            timeout=options.stage_timeout,
            rss_limit=options.max_tree_rss_bytes,
        )
        returncode = 0
    except TimeoutError:
        status, returncode = "TIMEOUT", 124
    except subprocess.CalledProcessError as exc:
        status, returncode = "FAILED", int(exc.returncode)
    except RuntimeError as exc:
        if "RSS cap" in str(exc):
            status, returncode = "MEMORY_LIMIT", 125
        else:
            raise
    (guard_dir / "result.json").write_text(
        json.dumps({"status": status, "returncode": returncode, **record}, indent=2)
        + "\n",
        encoding="utf-8",
    )
    try:
        sys.stdout.write(log_path.read_text(encoding="utf-8", errors="replace"))
        sys.stdout.flush()
    except OSError:
        pass
    return returncode


def _run_guarded(
    target: list[str], options: Options, stage: int, environment: dict[str, str]
) -> tuple[int, Path | None]:
    measured = options.env.get("PCC_BOOTSTRAP_MEASURE_COMPILE_WINDOW") == "1"
    if options.external_memory_guard == "1" and not measured:
        return (
            subprocess.run(
                target, cwd=str(ROOT), env=environment, check=False
            ).returncode,
            None,
        )
    if measured:
        guard_dir = options.out_dir / f"stage{stage}.compile-process"
        guard_dir.mkdir(parents=True, exist_ok=False)
    elif options.checkpoint_guard_dir is not None:
        guard_dir = Path(options.checkpoint_guard_dir)
        guard_dir.mkdir(parents=True, exist_ok=False)
    else:
        guard_dir = Path(
            tempfile.mkdtemp(prefix=f"stage{stage}.process.", dir=str(options.out_dir))
        )
    print(
        f"process-tree guard: {guard_dir}/result.json "
        f"cap={options.max_tree_rss_bytes} timeout={options.stage_timeout}s"
    )
    if os.name == "nt":  # pragma: no cover - Windows host
        return _windows_guarded_run(guard_dir, options, target, environment), guard_dir
    if options.checkpoint_attempt is not None:
        options.checkpoint_attempt.request_guard_launch()
    guard_command = _posix_guard_command(guard_dir, options, target)
    lease_fd = getattr(options, "stage2_checkpoint_lock_fd", None)
    if lease_fd is not None:
        if stage != 2:
            raise BootstrapError("Stage2 checkpoint lease cannot cross into another stage")
        # The guard and native descendants retain this same open-file-description
        # flock if the host launcher dies; no stale process can overlap a retry.
        guard_command[guard_command.index("--"):guard_command.index("--")] = [
            "--stage2-checkpoint-lock-fd", str(lease_fd),
        ]
        completed = subprocess.run(guard_command, cwd=str(ROOT), env=environment,
                                   pass_fds=(lease_fd,), check=False)
    else:
        completed = subprocess.run(guard_command, cwd=str(ROOT), env=environment, check=False)
    # Replay compiler diagnostics even if the guard died before publishing its
    # final receipt. Receipt validation still fails closed after output replay.
    for name, stream in (("target.stdout", sys.stdout), ("target.stderr", sys.stderr)):
        path = guard_dir / name
        if path.is_file() and path.stat().st_size:
            stream.write(path.read_text(encoding="utf-8", errors="replace"))
            stream.flush()
    if _guard_reselects_memory(options):
        _read_final_guard_memory_budget(
            guard_dir, options, stage, guard_returncode=completed.returncode,
        )
    return completed.returncode, guard_dir


def _resolve_tree_memory_budget(options: Options) -> None:
    from scripts.run_process_tree_sample import (
        ProcessTreeSampleError,
        select_tree_memory_budget,
    )

    external = options.env.get("PCC_WORKER_TREE_BUDGET_BYTES")
    if options.external_memory_guard == "1" and not external and not options.requested_tree_rss_bytes:
        raise BootstrapError("external memory guard needs an explicit or inherited tree cap")
    try:
        selection = select_tree_memory_budget(
            options.requested_tree_rss_bytes,
            default_ceiling=options.auto_tree_rss_ceiling_bytes,
            minimum_bytes=options.min_tree_rss_bytes,
            reserve_bytes=options.host_memory_reserve_bytes, external_budget=external,
        )
    except (ProcessTreeSampleError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        options.memory_budget_selection = getattr(exc, "memory_budget_selection", None) or {}
        raise BootstrapError(str(exc)) from exc
    selection["external_memory_guard"] = options.external_memory_guard == "1"
    options.memory_budget_selection = selection
    options.max_tree_rss_bytes = selection["max_tree_rss_bytes"]
    validate_settings(options)
    print("PCC_BOOTSTRAP_MEMORY_BUDGET " + json.dumps(selection, sort_keys=True))


def run_stage(stage: int, out_exe: Path, cmd: list[str], options: Options) -> None:
    """Compile one stage, gate it natively, and report its receipt."""

    # Preserve launch admission evidence even when no compiler child can start.
    try:
        _resolve_tree_memory_budget(options)
    except BootstrapError as exc:
        _write_memory_admission(
            stage, options, "PREFLIGHT_REJECTED", admission_owner="bootstrap", error=str(exc),
        )
        raise
    _write_memory_admission(stage, options, "ADMITTED", admission_owner="bootstrap")
    if stage == 1 and options.stage1_checkpoint is not None:
        from scripts.bootstrap_stage1_checkpoint import (
            CheckpointError,
            run_checkpointed_stage,
        )
        try:
            return run_checkpointed_stage(stage, out_exe, cmd, options, _run_stage)
        except (CheckpointError, OSError, subprocess.TimeoutExpired) as exc:
            raise BootstrapError("Stage1 checkpoint: " + str(exc)) from exc
    if stage == 2 and getattr(options, "stage2_checkpoint", None) is not None:
        if sys.platform != "linux":
            raise BootstrapError("Stage2 checkpoint requires Linux x86-64")
        from scripts.bootstrap_stage2_checkpoint import CheckpointError, run_checkpointed_stage
        try:
            return run_checkpointed_stage(stage, out_exe, cmd, options, _run_stage)
        except (CheckpointError, OSError, ValueError) as exc:
            raise BootstrapError("Stage2 checkpoint: " + str(exc)) from exc
    return _run_stage(stage, out_exe, cmd, options)


def _deferred_runtime_archive(environment: dict[str, str]) -> str:
    """The runtime archive deferred codegen links, or a BootstrapError."""
    runtime_archive = owned_runtime_archive(environment)
    if not Path(runtime_archive).is_file():
        raise BootstrapError(
            "native deferred codegen requires a runtime archive before "
            "compilation; build stage1 or set PCC_RUNTIME_ARCHIVE to its "
            "runtime archive"
        )
    return runtime_archive


def _run_stage(stage: int, out_exe: Path, cmd: list[str], options: Options) -> None:

    if options.profile_dir:
        Path(options.profile_dir).mkdir(parents=True, exist_ok=True)
    # Never let a failed/short-circuited compile leave a previous run's stage
    # binary in place; stage3 must not execute a stale pcc2.
    out_exe.unlink(missing_ok=True)
    Path(str(out_exe) + ".tmp").unlink(missing_ok=True)

    codegen_plan, deferred_plan, plan_error = _plan_paths(stage, out_exe, options)
    if plan_error:
        raise BootstrapError(plan_error)

    environment = stage_environment(stage, options)
    backend_args = ["--backend", options.backend] if options.backend else []
    backend_label = options.backend if options.backend_explicit else f"{options.backend} (default)"
    frontend_jobs = (
        options.stage1_py_frontend_jobs if stage == 1 else options.py_frontend_jobs
    )

    command = list(cmd)
    if options.profile_dir:
        command += ["--profile-json", str(Path(options.profile_dir) / f"stage{stage}.json")]
    command += backend_args
    command += [
        str(MAIN_PY), "-o", str(out_exe),
    ]

    if stage != 1:
        if options.in_process_codegen == "1":
            environment["PCC_PY_FRONTEND_IN_PROCESS_CODEGEN"] = "1"
        if codegen_plan:
            environment["PCC_RUNTIME_ARCHIVE"] = _deferred_runtime_archive(environment)
            environment["PCC_DEFER_FRONTEND_CODEGEN_PLAN"] = codegen_plan
            environment["PCC_DEFER_FRONTEND_OUTPUT"] = str(out_exe)
        if deferred_plan:
            environment["PCC_DEFER_SELF_LINK_PLAN"] = deferred_plan

    target = command
    if deferred_plan or codegen_plan:
        target = [
            sys.executable,
            str(SCRIPTS / "run_pcc_native_deferred.py"),
            command[0],
            codegen_plan,
            deferred_plan,
            "--",
            *command,
        ]

    banner(f"stage {stage}: backend {backend_label}: {' '.join(cmd)}")
    print(f"input: {MAIN_PY}")
    print(f"output: {out_exe}")
    print(
        "runtime: "
        f"PCC_RUNTIME_CC={options.runtime_cc} "
        f"PCC_RUNTIME_HIGH={options.runtime_high} "
        f"PCC_PYTHON_IR_PASSES={options.python_ir_passes} "
        f"PCC_PY_FRONTEND_JOBS={frontend_jobs} "
        f"PCC_SELF_BACKEND_JOBS={options.self_backend_jobs} "
        f"PCC_MACHO_LINK_JOBS={options.macho_link_jobs}"
    )
    if options.profile_dir:
        print(f"profile: {options.profile_dir}/stage{stage}.json")

    # A pair average can hide a busy first stage. Bracket the complete
    # stage, including execution checks, outside both measured boundaries.
    observe_host = bool(options.profile_dir and options.keep_process_samples)
    host_before = perf_host_load.sample() if observe_host else None
    stage_start_ms = now_ms()
    compile_start_ms = stage_start_ms
    cpu_before = _children_cpu_split()
    stage_returncode, guard_dir = _run_guarded(target, options, stage, environment)
    compile_end_ms = now_ms()
    cpu_after = _children_cpu_split()
    cpu_split = None
    if cpu_before is not None and cpu_after is not None:
        cpu_split = (
            max(0.0, cpu_after[0] - cpu_before[0]),
            max(0.0, cpu_after[1] - cpu_before[1]),
        )

    compile_elapsed_ms = compile_end_ms - compile_start_ms
    barrier_start_ms = compile_end_ms
    if stage_returncode == 0:
        if not out_exe.is_file() or out_exe.stat().st_size == 0:
            print(
                f"FAIL — stage {stage} did not produce executable {out_exe}; "
                "refusing stale stage artifact.",
                file=sys.stderr,
            )
            stage_returncode = 127
        elif os.name != "nt" and not os.access(out_exe, os.X_OK):
            print(
                f"FAIL — stage {stage} did not produce executable {out_exe}; "
                "refusing stale stage artifact.",
                file=sys.stderr,
            )
            stage_returncode = 127
    barrier_returncode = 0
    if stage_returncode == 0:
        if options.checkpoint_attempt is not None:
            options.checkpoint_attempt.verify_inputs()
        barrier_returncode = stage_exec_barrier(out_exe, stage, options)
        if barrier_returncode != 0:
            stage_returncode = barrier_returncode
        elif options.checkpoint_attempt is not None:
            options.checkpoint_attempt.verify_inputs()
    barrier_end_ms = now_ms()
    host_load = None
    if observe_host:
        host_load = perf_host_load.window(host_before, perf_host_load.sample(), os.cpu_count())
    barrier_elapsed_ms = barrier_end_ms - barrier_start_ms
    stage_elapsed_ms = barrier_end_ms - stage_start_ms

    _write_stage_time_file(stage, options, compile_elapsed_ms, cpu_split)
    write_stage_result_json(
        stage,
        out_exe,
        options,
        compile_elapsed_ms=compile_elapsed_ms,
        barrier_elapsed_ms=barrier_elapsed_ms,
        stage_elapsed_ms=stage_elapsed_ms,
        returncode=stage_returncode,
        barrier_returncode=barrier_returncode,
        cpu_split=cpu_split,
        host_load=host_load,
    )

    # A failed stage must not emit a success-shaped result line: anyone
    # grepping PCC_BOOTSTRAP_STAGE_RESULT reads a timing and an output path.
    if stage_returncode != 0:
        # Keep the process-tree sample on failure: result.json/samples.tsv are
        # the only record of what the killed stage was doing.
        print(
            f"PCC_BOOTSTRAP_STAGE_FAILED stage={stage} "
            f"elapsed_ms={stage_elapsed_ms} rc={stage_returncode} output=<none>"
        )
        raise BootstrapError("<stage failed>", exit_code=int(stage_returncode))
    if (guard_dir is not None and not options.keep_process_samples
            and options.env.get("PCC_BOOTSTRAP_MEASURE_COMPILE_WINDOW") != "1"):
        shutil.rmtree(guard_dir, ignore_errors=True)
    if not out_exe.is_file() or out_exe.stat().st_size == 0:
        print(
            f"PCC_BOOTSTRAP_STAGE_FAILED stage={stage} "
            f"elapsed_ms={stage_elapsed_ms} rc=0 output=<missing:{out_exe}>"
        )
        raise BootstrapError("<stage produced no artifact>", exit_code=1)
    if options.checkpoint_attempt is not None or getattr(options, "stage2_checkpoint_lock_fd", None) is not None:
        # Checkpoint success is published only after durable module validation,
        # immutable attempt accounting and the final receipt have all succeeded.
        return
    print(
        f"PCC_BOOTSTRAP_STAGE_RESULT stage={stage} "
        f"elapsed_ms={stage_elapsed_ms} output={out_exe} rc=0"
    )
    # Wall time alone cannot distinguish "the compiler did more work" from "the
    # host was busy".  Print the timed-command CPU next to it so a stage1
    # comparison is diagnosable without a profile directory.
    if cpu_split is not None:
        user_ms = int(cpu_split[0] * 1000)
        sys_ms = int(cpu_split[1] * 1000)
        print(
            f"PCC_BOOTSTRAP_STAGE_CPU stage={stage} user_ms={user_ms} "
            f"sys_ms={sys_ms} cpu_ms={user_ms + sys_ms} "
            f"wall_ms={compile_elapsed_ms} "
            f"driver_and_barrier_ms={stage_elapsed_ms - compile_elapsed_ms}"
        )


PAGE_BYTES = 4096


@dataclass(frozen=True)
class ImageComparison:
    """Exact identity of two compiler images, and where a difference lies.

    The size drift, first differing offset and number of differing 4 KiB
    pages only diagnose a difference: a stamped header usually changes one
    page, while drift in code spreads through the image.
    """

    left_size: int
    right_size: int
    first_difference: int | None
    differing_pages: int
    total_pages: int

    @property
    def identical(self) -> bool:
        return self.first_difference is None

    @property
    def drift(self) -> str:
        if self.identical:
            return "none"
        if self.left_size != self.right_size:
            return "size"
        return "bytes"

    def receipt(self) -> dict[str, object]:
        return {
            "identical": self.identical,
            "drift": self.drift,
            "left_size": self.left_size,
            "right_size": self.right_size,
            "first_difference": self.first_difference,
            "differing_pages": self.differing_pages,
            "total_pages": self.total_pages,
            "page_bytes": PAGE_BYTES,
        }

    def describe(self) -> str:
        if self.identical:
            return f"identical ({self.left_size} bytes)"
        return (
            f"{self.drift} drift: sizes {self.left_size} and {self.right_size}, "
            f"first difference at offset {self.first_difference:#x}, "
            f"{self.differing_pages} of {self.total_pages} pages differ"
        )


def _page_count(size: int) -> int:
    return (size + PAGE_BYTES - 1) // PAGE_BYTES


def compare_bytes(left: bytes, right: bytes) -> ImageComparison:
    total_pages = _page_count(max(len(left), len(right)))
    if left == right:
        return ImageComparison(len(left), len(right), None, 0, total_pages)
    first_difference = None
    differing_pages = 0
    for start in range(0, max(len(left), len(right)), PAGE_BYTES):
        end = start + PAGE_BYTES
        if left[start:end] == right[start:end]:
            continue
        differing_pages += 1
        if first_difference is None:
            # Past the end of the shorter image a slice is empty, so the end
            # of an image counts as a differing byte.
            offset = start
            while left[offset:offset + 1] == right[offset:offset + 1]:
                offset += 1
            first_difference = offset
    return ImageComparison(len(left), len(right), first_difference, differing_pages, total_pages)


def compare_files(left: Path, right: Path, chunk_bytes: int = 256 * PAGE_BYTES) -> ImageComparison:
    """Compare two images a chunk at a time; ``chunk_bytes`` is whole pages."""

    if chunk_bytes <= 0 or chunk_bytes % PAGE_BYTES:
        raise ValueError("compare_files reads whole pages")
    left_size = Path(left).stat().st_size
    right_size = Path(right).stat().st_size
    first_difference = None
    differing_pages = 0
    with open(left, "rb") as left_stream, open(right, "rb") as right_stream:
        offset = 0
        while offset < max(left_size, right_size):
            left_chunk = left_stream.read(chunk_bytes)
            right_chunk = right_stream.read(chunk_bytes)
            if left_chunk != right_chunk:
                part = compare_bytes(left_chunk, right_chunk)
                differing_pages += part.differing_pages
                if first_difference is None:
                    first_difference = offset + int(part.first_difference or 0)
            offset += chunk_bytes
    return ImageComparison(
        left_size, right_size, first_difference, differing_pages,
        _page_count(max(left_size, right_size)),
    )


def stage2_reproduces_its_compiler(options: Options) -> bool:
    """Report whether pcc2 is byte-identical to pcc1, the compiler that built it.

    A native stage reaches the fixed point when its output equals the
    compiler that ran it.  Stage3 has always checked this for pcc2/pcc3.
    When pcc2 equals pcc1, pcc2 is the same program as pcc1: building the
    same source with pcc2 repeats the stage2 build, which produced pcc2, so
    stage3 can only rebuild those bytes.  This holds wherever pcc1 came
    from, since the claim is about pcc2 alone.  Both checks assume a
    deterministic compile whose output does not depend on its path; equal
    pcc1 and pcc2 images were written under different names, so an embedded
    path would already show up as a difference.  Equality at stage2 also
    compares the whole compiler across execution routes: host pcc0 under
    CPython and native pcc1 wrote the same bytes for the same source.
    A difference only sends the chain on to stage3.
    """

    first = options.stage_output(1)
    second = options.stage_output(2)
    if not first.is_file() or not second.is_file():
        return False
    banner("verify: compare pcc1 pcc2")
    comparison = compare_files(first, second)
    print(
        f"PCC_BOOTSTRAP_STAGE_IDENTITY stage=2 compiler={first.name} "
        f"output={second.name} identical={int(comparison.identical)} "
        f"drift={comparison.drift} differing_pages={comparison.differing_pages} "
        f"total_pages={comparison.total_pages}"
    )
    if comparison.identical:
        print("pcc2 is byte-identical to pcc1, the compiler that built it: "
              "stage3 would rebuild the same bytes.")
        return True
    print(f"pcc1 / pcc2 differ ({comparison.describe()}); stage3 decides the fixed point.")
    return False


def verify_fixed_point(options: Options) -> int:
    """Require pcc2 == pcc3 byte-for-byte, on every platform and image format.

    There is no metadata-normalized acceptance path: an ELF build-id note, a
    PE timestamp/checksum or a Mach-O UUID difference is a real difference in
    artifact identity, so a normalized "pass" would be a weaker claim than the
    gate advertises.  A byte mismatch is classified for diagnosis -- size drift
    (structural) versus same-size drift (metadata suspected) -- and both fail.
    """

    second = options.stage_output(2)
    third = options.stage_output(3)
    banner("verify: compare pcc2 pcc3")
    left = second.read_bytes()
    right = third.read_bytes()
    if left == right:
        print("OK — pcc2 and pcc3 are byte-identical. Self-host gate passed.")
        return 0
    print(f"pcc2 size: {len(left)}")
    print(f"pcc3 size: {len(right)}")
    print(f"pcc2 / pcc3: {compare_bytes(left, right).describe()}")
    if len(left) != len(right):
        print(
            "FAIL — pcc2 / pcc3 differ in size: the stages are not "
            "reproducing each other.",
            file=sys.stderr,
        )
        return 1
    print(
        "FAIL — pcc2 / pcc3 have equal size but differ in bytes; classify the "
        "drift (embedded uuid / signature / timestamp / build-id), then make "
        "the emission deterministic -- there is no normalized acceptance path.",
        file=sys.stderr,
    )
    return 2


def _check_stage2_archive_argument(options: Options) -> None:
    """An explicit, absent Stage2 input is invalid even while another build runs."""
    if options.start_stage == 2 and options.defer_frontend_codegen == "1":
        environment = stage_environment(2, options)
        # Never ask the owned builder for an implicit archive outside the lock.
        if environment.get("PCC_RUNTIME_ARCHIVE", "").strip():
            _deferred_runtime_archive(environment)


def run_chain(options: Options) -> int:
    from scripts.file_lock import exclusive_file_lock, performance_lock_path

    _check_stage2_archive_argument(options)
    with contextlib.ExitStack() as stack:
        # Receipt-bound callers already supervise and lock the complete tree.
        if options.external_memory_guard != "1":
            lock = performance_lock_path(ROOT)
            try:
                stack.enter_context(exclusive_file_lock(lock, blocking=False))
            except OSError as error:
                raise BootstrapError(f"cannot acquire bootstrap performance lock {lock}: {error}") from error
        return _run_locked_chain(options)


def _run_locked_chain(options: Options) -> int:
    options.out_dir.mkdir(parents=True, exist_ok=True)
    environment = options.child_env()
    cache_identity_environment(options, environment)
    options.env = environment

    checked_stage1 = False
    if options.start_stage <= 1 <= options.stage_limit:
        pcc1 = options.stage_output(1)
        if options.reuse_stage1 and pcc1.is_file() and pcc1.stat().st_size:
            banner(f"stage 1: reuse existing {pcc1} (--reuse-stage1)")
            status = stage_exec_barrier(pcc1, 1, options)
            if status:
                return status
            print(f"PCC_BOOTSTRAP_STAGE_RESULT stage=1 elapsed_ms=0 output={pcc1} reused=1")
        else:
            run_stage(1, pcc1, [*_host_python_command(), "-m", "pcc"], options)
        checked_stage1 = True

    if options.start_stage <= 2 <= options.stage_limit:
        if not checked_stage1:
            # Recheck under the lock before the compiler parity barrier.
            _check_stage2_archive_argument(options)
            # A separately started Stage2 has no in-process proof that the
            # supplied compiler ever passed this checkout's parity controls.
            status = stage_exec_barrier(options.stage_output(1), 1, options)
            if status:
                return status
        run_stage(2, options.stage_output(2), [str(options.stage_output(1))], options)
        if options.stage_limit >= 3 and stage2_reproduces_its_compiler(options):
            if not options.require_stage3:
                print("OK — Self-host gate passed at stage 2.")
                return 0
            print("--require-stage3: building pcc3 anyway.")

    if options.start_stage <= 3 <= options.stage_limit:
        run_stage(3, options.stage_output(3), [str(options.stage_output(2))], options)
        return verify_fixed_point(options)
    return 0


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # Stage output is watched live (CI logs, long local runs): keep the banner
    # and receipt lines visible while the guarded child is still sampling.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):  # pragma: no cover - exotic stream
            pass
    try:
        options = validate_settings(Options(dict(os.environ)))
        options = parse_args(argv, options)
        if options.clean:
            shutil.rmtree(options.out_dir, ignore_errors=True)
            print(f"cleaned {options.out_dir}")
            return 0
        return run_chain(options)
    except BootstrapError as exc:
        if str(exc) != "<stage failed>" and str(exc) != "<stage produced no artifact>":
            print(str(exc), file=sys.stderr)
        return exc.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
