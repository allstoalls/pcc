"""Opt-in Linux CPython resource pool with fresh forked codegen children.

The import-only owner is a new interpreter, not the live frontend
coordinator. It runs the original admission/retirement loop itself, so
all measured worker roots remain direct children and the watchdog still
charges the coordinator, owner and every worker by aggregate RSS.
"""
from __future__ import annotations

import json
import os
import runpy
import signal
import subprocess
import sys
import time

from pcc.tools.work_directory import work_directory

ENABLE_ENV = "PCC_HOST_PRELOAD_CODEGEN_POOL"
_BROKER = "--preloaded-codegen-pool"
_WORKER = "--pcc-python-multi-codegen-worker"
_VARIABLE_ENV = {"PCC_WORKER_RESOURCE_REPORT", "PCC_WORKER_RESOURCE_TOKEN",
                 "PCC_WORKER_POOL_ADMISSION_STATE"}


def _stable_env(env):
    return {k: v for k, v in env.items() if k not in _VARIABLE_ENV}


def _worker_spec(argv):
    """Only ordinary singleton CPython direct-object manifests."""
    if (len(argv) != 5 or argv[1:4] != ["-m", "pcc", _WORKER]
            or os.path.realpath(argv[0]) != os.path.realpath(sys.executable)):
        return False
    try:
        from pcc.frontends.python.pipeline_frontend_workers import (
            WORKER_MANIFEST_V4,
            WORKER_MANIFEST_V6,
            read_worker_manifest,
        )

        with open(argv[-1], encoding="utf-8") as f:
            if f.readline().rstrip("\r\n") not in (WORKER_MANIFEST_V4, WORKER_MANIFEST_V6):
                return False
        manifest = read_worker_manifest(argv[-1])
        return (manifest.get("job_kind") == "codegen"
                and len(manifest.get("assigned_indices", ())) == 1
                and bool(manifest.get("exports_path"))
                and bool(manifest.get("ast_dir"))
                and not manifest.get("checkpoint_root"))
    except (OSError, ValueError):
        return False


def _observations_from_json(rows):
    # Preserve the established tuple/list observation protocol across the
    # private transport. The task input vector itself is always a list.
    out = []
    for row in rows:
        if len(row) == 3:
            out.append((row[0], row[1], row[2]))
        elif len(row) == 4:
            out.append((row[0], row[1], row[2], tuple(row[3])))
        else:
            raise ValueError("invalid resource observation shape")
    return out


def try_run(commands, tasks, width, tree_budget, observations, trace_path, diagnostics):
    """Return false for unsupported modes, before starting any new worker."""
    if (sys.implementation.name != "cpython" or sys.platform != "linux"
            or os.environ.get(ENABLE_ENV) != "1"
            or (len(sys.argv) > 1 and sys.argv[1] in (_BROKER, _WORKER))
            or not os.environ.get("PCC_WORKER_TREE_STATE_PATH")
            or diagnostics is not None or not commands
            or len(commands) != len(tasks) or width <= 0 or tree_budget <= 0):
        return False
    if any(os.environ.get(name, "").lower() not in ("1", "true", "on", "yes")
           for name in ("PCC_DIRECT_INDEXED_KERNEL_CAPTURE", "PCC_DIRECT_INDEXED_KERNEL_EMIT",
                        "PCC_DIRECT_INDEXED_KERNEL_RELEASE_FRONTEND",
                        "PCC_DIRECT_INDEXED_KERNEL_REQUIRE_ZERO_FALLBACK",
                        "PCC_DIRECT_INDEXED_NATIVE_OBJECT")):
        return False
    # Handoff, checkpoint, capture and legacy/batch modes have separate
    # ownership protocols; do not silently route them through this owner.
    if any(task.get("handoff_request") for task in tasks):
        return False
    if any(os.environ.get(name, "").lower() not in ("", "0", "false", "off", "no")
           for name in ("PCC_DIRECT_INDEXED_SIDECAR", "PCC_HOST_INDEXED_PROCESS_SPLIT",
                        "PCC_HOST_CODEGEN_BATCH", "PCC_STAGE1_CHECKPOINT_STAGE",
                        "PCC_PROFILE_WORKER_CPU_PC", "PCC_STAGE2_WORKER_CPU_ASM_DIR")):
        return False
    from pcc.frontends.python import worker_process_pool as pool

    specs = [pool._command_spec(command) for command in commands]
    if not all(_worker_spec(argv) for argv, _ in specs):
        return False
    envs = [dict(item.split("=", 1) for item in env) for _, env in specs]
    base = _stable_env(envs[0])
    if any(_stable_env(env) != base for env in envs):
        return False
    del specs, envs
    if observations is None:
        observations = pool._default_resource_observations(tasks)
    request = {
        "commands": commands, "tasks": tasks, "width": width,
        "tree_budget": tree_budget, "observations": observations,
        "trace_path": trace_path, "coordinator_env": dict(os.environ),
    }
    # A private, atomically owned directory, never a caller-supplied
    # deserialization path. Plain JSON; no executable object protocol.
    with work_directory("pcc-preloaded-pool-") as directory:
        request_path = os.path.join(directory, "request.json")
        result_path = os.path.join(directory, "result.json")
        with open(request_path, "x", encoding="utf-8") as stream:
            json.dump(request, stream)
        from pcc.frontends.python.worker_process_fork_server import compiler_environment

        subprocess.run(
            [sys.executable, "-B", "-m", __name__, _BROKER, request_path, result_path],
            env=compiler_environment(base), check=True,
        )
        with open(result_path, encoding="utf-8") as stream:
            result = json.load(stream)
    observations[:] = _observations_from_json(result["observations"])
    tasks[:] = result["tasks"]
    return True


class _ForkedProcess:
    """Popen-shaped wait/poll adapter for an actual child of this owner."""
    def __init__(self, pid):
        self.pid = pid
        self.returncode = None

    def poll(self):
        if self.returncode is None:
            got, status = os.waitpid(self.pid, os.WNOHANG)
            if got:
                self.returncode = os.waitstatus_to_exitcode(status)
        return self.returncode

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while self.poll() is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired("preloaded worker", timeout)
            time.sleep(0.01)
        return self.returncode


def _close_inherited_fds():
    # Popen would close these descriptors, including the scheduler's
    # admission lease. Forked workers must not retain any of them.
    for name in os.listdir("/proc/self/fd"):
        fd = int(name)
        if fd > 2:
            try:
                os.close(fd)
            except OSError:
                pass


def _broker(request_path, result_path):
    with open(request_path, encoding="utf-8") as stream:
        request = json.load(stream)
    request["observations"] = _observations_from_json(request["observations"])
    # Preserve ordinary import order; no manifest is decoded and no compiler
    # work is performed in this fresh, single-threaded process.
    from pcc.frontends.python import pipeline_frontend_metadata_worker  # noqa: F401
    from pcc.driver import cli_bootstrap  # noqa: F401
    from pcc.frontends.python import type_infer  # noqa: F401
    from pcc.frontends.python.codegen import layer1  # noqa: F401
    from pcc.frontends.python import worker_process_pool as pool
    from pcc.frontends.python import worker_process_host_pool as host_pool
    from pcc.ir.compat import ir

    base = dict(os.environ)
    if len(os.listdir("/proc/self/task")) != 1 or ir.global_context.identified_types:
        raise RuntimeError("preloaded owner must be single-threaded with empty IR context")
    os.environ.clear()
    os.environ.update(request["coordinator_env"])
    if os.environ.get("PCC_WORKER_ADMISSION_LOG"):
        # The existing admission sidecar is single-owner by design. Keep
        # the new owner's independent receipt; stderr remains one timeline.
        os.environ["PCC_WORKER_ADMISSION_LOG"] += ".preloaded"

    original_start = pool._start_resource_worker

    def start(specs, index):
        argv, vector = specs[index]
        env = dict(item.split("=", 1) for item in vector)
        if _stable_env(env) != _stable_env(base):
            raise RuntimeError("preloaded worker environment changed after admission")
        if len(os.listdir("/proc/self/task")) != 1 or ir.global_context.identified_types:
            raise RuntimeError("preloaded owner acquired mutable compiler or threaded state")
        pid = os.fork()
        if pid == 0:
            try:
                os.setpgid(0, 0)
                signal.signal(signal.SIGTERM, signal.SIG_DFL)
                _close_inherited_fds()
                os.environ.clear()
                os.environ.update(env)
                # A fork must not inherit the admission owner's live sibling
                # inventory or calibration/history as a nested child pool.
                pool._HOST_WORKERS.clear()
                pool._RESOURCE_OBSERVATIONS.clear()
                pool._RESOURCE_OBSERVATION_OWNERS.clear()
                host_pool._ADMISSION_LOG_OWNERS.clear()
                pool._start_resource_worker = original_start
                sys.argv = [argv[-3], argv[-2], argv[-1]]
                runpy.run_module("pcc", run_name="__main__", alter_sys=True)
                code = 0
            except SystemExit as error:
                code = error.code if isinstance(error.code, int) else (0 if error.code is None else 1)
            except BaseException:
                import traceback
                traceback.print_exc()
                code = 1
            finally:
                sys.stdout.flush()
                sys.stderr.flush()
            os._exit(code)
        try:
            os.setpgid(pid, pid)
        except ProcessLookupError:
            pass
        pool._HOST_WORKERS[pid] = _ForkedProcess(pid)
        return pid

    def interrupted(_signum, _frame):
        raise KeyboardInterrupt("preloaded resource owner interrupted")

    signal.signal(signal.SIGTERM, interrupted)
    pool._start_resource_worker = start
    sys.stderr.write("pcc host preload pool owner pid=" + str(os.getpid()) + "\n")
    try:
        # The existing owner/child/peak/RSS/timeout checks are not changed.
        pool.run_resource_worker_processes(
            request["commands"], request["tasks"], request["width"],
            request["tree_budget"], observations=request["observations"],
            trace_path=request["trace_path"],
        )
        if pool._HOST_WORKERS:
            raise RuntimeError("preloaded worker ownership not exhausted")
        with open(result_path, "x", encoding="utf-8") as stream:
            json.dump({"observations": request["observations"], "tasks": request["tasks"]}, stream)
    finally:
        for pid in list(pool._HOST_WORKERS):
            pool._stop_resource_worker(pid)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != _BROKER:
        raise SystemExit("private preloaded-codegen-pool invocation required")
    _broker(sys.argv[2], sys.argv[3])
