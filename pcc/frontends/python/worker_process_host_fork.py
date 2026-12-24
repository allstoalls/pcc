"""Run a POSIX host's compile workers as forks of one loaded compiler.

A worker with an interpreter of its own imports the compiler first, which
takes about as long as compiling a small module. Here one new process imports
it once and forks a child for each worker, so that a child starts with the
compiler loaded and with nothing of another worker's state. The children keep
the ordinary worker's arguments, environment, process group and exit code.

It serves the plain pool only: the pools that admit workers by memory have
their own owner (worker_process_host_preload.py).
"""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import tempfile
import time

_OFF_ENV = "PCC_HOST_FORK_WORKERS"
_SERVER = "--forked-worker-pool"
_WORKER = "--pcc-python-multi-codegen-worker"


def _is_worker(argv) -> bool:
    return (len(argv) == 5 and argv[1:4] == ["-m", "pcc", _WORKER]
            and os.path.realpath(argv[0]) == os.path.realpath(sys.executable))


def try_pool(specs, width):
    """What host_pool answers, or None where each worker needs an interpreter."""
    if (os.name != "posix" or len(specs) < 2
            or os.environ.get(_OFF_ENV, "").strip().lower() in ("0", "false", "no", "off")
            or not all(_is_worker(argv) and vector == specs[0][1] for argv, vector in specs)):
        return None
    with tempfile.TemporaryDirectory(prefix="pcc-worker-pool-") as directory:
        request_path = os.path.join(directory, "request.json")
        result_path = os.path.join(directory, "result.json")
        with open(request_path, "x", encoding="utf-8") as stream:
            json.dump({"manifests": [argv[-1] for argv, _vector in specs], "width": width}, stream)
        command = [sys.executable, "-m", __name__, _SERVER, request_path, result_path]
        server = subprocess.Popen(command, env=dict(item.split("=", 1) for item in specs[0][1]), process_group=0)
        try:
            code = server.wait()
        finally:
            if server.returncode is None:
                server.terminate()  # it stops its children
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
        if code:
            raise subprocess.CalledProcessError(code, command)
        with open(result_path, encoding="utf-8") as stream:
            return json.load(stream)


class _Forked:
    """The part of Popen that host_pool uses, for a forked worker."""

    def __init__(self, argv, env, process_group):
        self.returncode = None
        sys.stdout.flush()
        sys.stderr.flush()
        self.pid = os.fork()
        if self.pid == 0:
            _run_worker(argv, env)
        try:
            os.setpgid(self.pid, self.pid)
        except (PermissionError, ProcessLookupError):
            pass  # the child has done it, or has ended

    def poll(self):
        if self.returncode is None:
            pid, status = os.waitpid(self.pid, os.WNOHANG)
            if pid:
                self.returncode = os.waitstatus_to_exitcode(status)
        return self.returncode

    def wait(self, timeout):
        deadline = time.monotonic() + timeout
        while self.poll() is None:
            if time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired("forked worker", timeout)
            time.sleep(0.01)
        return self.returncode


class _Forks:
    Popen = _Forked


def _run_worker(argv, env):
    """Be the interpreter that ``argv`` would have started."""
    code = 1
    try:
        os.setpgid(0, 0)
        signal.signal(signal.SIGTERM, signal.SIG_DFL)
        os.environ.clear()
        os.environ.update(env)
        import runpy

        sys.argv = [argv[2], argv[3], argv[4]]
        runpy.run_module("pcc", run_name="__main__", alter_sys=True)
        code = 0
    except SystemExit as error:
        code = error.code if isinstance(error.code, int) else int(error.code is not None)
    except BaseException:
        import traceback

        traceback.print_exc()
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(code)


def _interrupted(_signal, _frame):
    raise KeyboardInterrupt("worker pool stopped")


def _serve(request_path, result_path):
    with open(request_path, encoding="utf-8") as stream:
        request = json.load(stream)
    # What the workers import. None of it holds state of a compiled module.
    from pcc.driver import cli_bootstrap  # noqa: F401
    from pcc.frontends.python import pipeline_frontend_metadata_worker, type_infer  # noqa: F401
    from pcc.frontends.python.codegen import layer1  # noqa: F401
    from pcc.frontends.python.worker_process_host_pool import host_pool
    import gc

    signal.signal(signal.SIGTERM, _interrupted)
    env = [name + "=" + value for name, value in os.environ.items()]
    specs = [([sys.executable, "-m", "pcc", _WORKER, manifest], env) for manifest in request["manifests"]]
    gc.collect()
    gc.freeze()  # a child's collections leave the shared pages alone
    result = host_pool(specs, request["width"], os=os, subprocess=_Forks, sys=sys, time=time)
    with open(result_path, "x", encoding="utf-8") as stream:
        json.dump(result, stream)


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] != _SERVER:
        raise SystemExit("private worker pool invocation required")
    _serve(sys.argv[2], sys.argv[3])
