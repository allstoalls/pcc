"""Compiler workers forked from one process that holds the imports.

A host compile runs ``python -m pcc --pcc-...-worker ...`` once per module,
and every fresh interpreter imported the compiler again before its first line
of work. A coordinator starts a server instead, as its command begins or with
its first worker: a new interpreter that imports what the workers use,
compiles nothing and forks one child per worker. A child so begins with the state a fresh worker has after
its imports, in its own process group and with the caller's environment,
working directory and standard files. The server ends with its coordinator.

Each of many workers would also decode the exports of the modules that its own
module sees, up to thousands. The server does that once (``share_exports``).

Only the unguarded POSIX CPython host comes here. The guard of a Stage1 build
identifies a worker as a direct child of its coordinator and by its command
line, so that build keeps starting interpreters. ``PCC_HOST_FORK_WORKERS=0``
starts an interpreter for every worker.
"""

import atexit
import gc
import json
import os
import platform
import runpy
import select
import signal
import socket
import subprocess
import sys
import time

from pcc.frontends.python.worker_process_template import GUARD_ENV, WORKER_ENV, WORKER_MODES, switched_off

_PACKAGE_PARENT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_server = None
_exports = ""


def compiler_environment(env):
    """``env`` for ``python -m pcc`` to be this compiler. Plain ``-m`` prefers
    a ``pcc`` directory below the current directory, which can be another
    checkout, and then its workers made parts of the program."""
    earlier = env.get("PYTHONPATH", "")
    return dict(env, PYTHONSAFEPATH="1",
                PYTHONPATH=_PACKAGE_PARENT + (os.pathsep + earlier if earlier else ""))


class ForkedWorker:
    """The part of ``subprocess.Popen`` that the worker pools use."""

    def __init__(self, server, pid):
        self.server = server
        self.pid = pid
        self.returncode = None

    def poll(self):
        if self.returncode is None:
            self.returncode = self.server.exit_code(self.pid)
        return self.returncode

    def wait(self, timeout=None):
        deadline = None if timeout is None else time.monotonic() + timeout
        while self.poll() is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired("compiler worker", timeout)
            time.sleep(0.005)
        return self.returncode

    def terminate(self):
        self._signal(signal.SIGTERM)

    def kill(self):
        self._signal(signal.SIGKILL)

    def _signal(self, number):
        if self.poll() is None:
            os.kill(self.pid, number)


class _Server:
    def __init__(self, executable, env):
        self.key = (executable, os.getcwd(), env)
        self.owner = os.getpid()
        self.resident_bytes = 0
        self.workers = set()
        self._codes = {}
        self._unread = b""
        self._socket, theirs = socket.socketpair()
        try:
            # A timeout can signal the coordinator's entire process group.
            # The server must still see EOF on the socket and terminate the
            # separate worker groups that hold the caller's standard files.
            self._process = subprocess.Popen(
                [executable, "-m", __name__, str(theirs.fileno())],
                env=compiler_environment(env), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                pass_fds=(theirs.fileno(),), process_group=0,
            )
        except OSError:
            self._socket.close()
            raise
        finally:
            theirs.close()

    def start(self, argv, env):
        """A worker running ``argv``; OSError when the server cannot fork it."""
        request = json.dumps({"argv": argv, "env": env, "cwd": os.getcwd(), "exports": _exports}).encode()
        message = len(request).to_bytes(4, "big") + request
        sent = socket.send_fds(self._socket, [message], (0, 1, 2))
        self._socket.sendall(message[sent:])
        while True:
            for event in self._events(None):
                if event[0] == "started":
                    self.workers.add(event[1])
                    return ForkedWorker(self, event[1])
                raise OSError(event[1], os.strerror(event[1]))

    def wait_for_exit(self, pids, seconds):
        """Return when one of these workers has ended or ``seconds`` are over."""
        if not any(pid in self._codes for pid in pids):
            try:
                self._events(seconds)
            except OSError:
                pass  # The server is gone; ``exit_code`` answers for it.

    def exit_code(self, pid):
        """The exit code of the worker ``pid``, or None while it runs."""
        if pid not in self._codes:
            try:
                self._events(0)
            except OSError:
                # The server is gone, and with it the exit status. Its
                # workers end with it; none of them may outlive this answer.
                try:
                    os.killpg(pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
                self._codes[pid] = -signal.SIGKILL
        if pid in self._codes:
            self.workers.discard(pid)
        return self._codes.pop(pid, None)

    def _events(self, timeout):
        """Read what the server sent, keep the exits and return the rest."""
        if not select.select([self._socket], [], [], timeout)[0]:
            return []
        data = self._socket.recv(65536)
        if not data:
            raise ConnectionError("the compiler worker server ended")
        lines = (self._unread + data).split(b"\n")
        self._unread = lines.pop()
        events = []
        for line in lines:
            kind, first, second = line.decode().split()
            if kind == "exited":
                self._codes[int(first)] = int(second)
            else:
                self.resident_bytes = int(second)
                events.append((kind, int(first)))
        return events

    def close(self):
        self._socket.close()
        if not self.resident_bytes:
            # It answered nothing yet, so it has no workers. Do not wait for
            # the rest of its imports.
            self._process.kill()
        try:
            self._process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()


def _forks_workers(env):
    return (sys.implementation.name == "cpython" and hasattr(os, "fork")
            and hasattr(socket, "send_fds") and not env.get(GUARD_ENV)
            and not switched_off(env))


def _shared_env(env):
    return {name: value for name, value in env.items() if name not in WORKER_ENV}


def start_server():
    """Start the server before the first worker needs it.

    It imports the compiler while its coordinator does the same and looks for
    the program's modules. Workers that need another server still get it.
    ``PCC_PY_FRONTEND_JOBS=1`` compiles without workers.
    """
    global _server
    env = dict(os.environ)
    if (_server is None and _forks_workers(env)
            and env.get("PCC_PY_FRONTEND_JOBS", "").strip() != "1"):
        try:
            _server = _Server(sys.executable, _shared_env(env))
        except (OSError, ValueError):
            pass  # The first worker tries again.


def share_exports(path):
    """Let the workers from now on find this exports file decoded. The path ""
    ends that and gives the memory back."""
    global _exports
    _exports = path


def fork_worker(argv, env):
    """The worker ``argv`` forked from the server, or None when it needs a
    fresh interpreter: another command, a guarded build or another host."""
    global _server
    if (not _forks_workers(env) or len(argv) < 5 or argv[0] != sys.executable
            or list(argv[1:3]) != ["-m", "pcc"] or argv[3] not in WORKER_MODES):
        return None
    shared = _shared_env(env)
    if _server is not None and _server.owner != os.getpid():
        _server = None  # Our parent's, inherited across a fork.
    if _server is not None and _server.key != (argv[0], os.getcwd(), shared):
        if _server.workers:
            return None
        close_server()
    try:
        if _server is None:
            _server = _Server(argv[0], shared)
        return _server.start(list(argv), env)
    except (OSError, ValueError):
        if _server is not None and not _server.workers:
            close_server()
        return None


def wait_for_exit(processes, seconds):
    """Wait at most ``seconds`` for one of these workers to end. False at once
    when none is a server's: nothing else tells when it ends."""
    forked = [process for process in processes if isinstance(process, ForkedWorker)]
    if not forked:
        return False
    forked[0].server.wait_for_exit([process.pid for process in forked], seconds)
    return True


def server_resident_bytes():
    """The memory the server added to this coordinator's compile."""
    if _server is None or _server.owner != os.getpid():
        return 0
    return _server.resident_bytes


@atexit.register
def close_server():
    global _server
    server, _server = _server, None
    if server is not None and server.owner == os.getpid():
        server.close()


def _read_request(connection):
    """(argv, env, cwd), standard files) of one worker; None at the end."""
    data, files, _flags, _address = socket.recv_fds(connection, 65536, 3)
    if not data:
        return None
    while len(data) < 4 or len(data) < 4 + int.from_bytes(data[:4], "big"):
        more = connection.recv(65536)
        if not more:
            return None
        data += more
    request = json.loads(data[4:])
    return request, files


def _exit_code():
    """Run ``python -m pcc`` with ``sys.argv`` as this process: its exit code."""
    try:
        runpy.run_module("pcc", run_name="__main__", alter_sys=True)
    except SystemExit as error:
        if error.code is None:
            return 0
        if isinstance(error.code, int):
            return error.code & 0xFF
        print(error.code, file=sys.stderr)
        return 1
    except BaseException:
        sys.excepthook(*sys.exc_info())
        return 1
    return 0


def _own_group(pid):
    """Give a worker its own process group. Both it and the server do, so
    neither goes on without it, and macOS now and then fails one of two calls
    at the same moment with EPERM."""
    try:
        os.setpgid(pid, pid)
    except (ProcessLookupError, PermissionError):
        pass  # The other call set it, or the worker has already ended.


def _run_worker(request, files, connection, pipe):
    """Become the worker of ``request``; does not return, whatever fails: the
    server's own way out ends every worker."""
    code = 1
    try:
        signal.set_wakeup_fd(-1)
        _own_group(os.getpid())
        connection.close()
        for file in pipe:
            os.close(file)
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)
        signal.signal(signal.SIGINT, signal.default_int_handler)
        for target, file in enumerate(files):
            os.dup2(file, target)
            os.close(file)
        sys.stdout.reconfigure(line_buffering=os.isatty(1))
        os.chdir(request["cwd"])
        os.environ.clear()
        os.environ.update(request["env"])
        argv = request["argv"]
        sys.orig_argv = list(argv)
        sys.argv = argv[2:]
        code = _exit_code()
        atexit._run_exitfuncs()
        sys.stdout.flush()
        sys.stderr.flush()
    except BaseException:
        sys.excepthook(*sys.exc_info())
    finally:
        os._exit(code)


def _resident_bytes():
    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak if sys.platform == "darwin" else peak * 1024


def _import_compiler():
    """Import what the workers use, in a worker's own order.

    The names are literal: the compiler identities follow the imports of
    these sources, and a computed name would make every module part of them.
    """
    import pcc.frontends.python.pipeline_frontend_metadata_worker
    import pcc.driver.cli_bootstrap
    import pcc.frontends.python.type_infer
    import pcc.frontends.python.codegen.layer1
    import pcc.frontends.python.pipeline_frontend_host_batch
    import pcc.ir.optimization.mem2reg
    import pcc.ir.optimization.indexed_slots
    import pcc.backend.self_backend_dispatch
    import pcc.backend.self_backend_targets
    import pcc.backend.self_backend_prepare
    if sys.platform == "darwin" and platform.machine() == "arm64":
        import pcc.backend.self_backend_aarch64_typed_cfg
        import pcc.backend.self_backend_aarch64_darwin_terminators
        import pcc.backend.self_backend_aarch64_darwin_branch_protection


def _share_exports(path):
    """Decode an exports file for the workers. They read a file themselves
    that this cannot decode, and say what is wrong with it."""
    from pcc.frontends.python.pipeline_exports import share_native_exports

    gc.unfreeze()
    gc.disable()  # It would visit the growing table again and again.
    try:
        share_native_exports(path)
    except (OSError, ValueError, TypeError, AttributeError, KeyError):
        share_native_exports("")
    finally:
        gc.enable()
    gc.collect()
    gc.freeze()


def serve(connection):
    _import_compiler()
    # A collection in a worker need not visit what the imports made.
    gc.collect()
    gc.freeze()
    resident = " " + str(_resident_bytes()) + "\n"
    wake, wakeup = os.pipe()
    os.set_blocking(wake, False)
    os.set_blocking(wakeup, False)
    signal.signal(signal.SIGCHLD, lambda _number, _frame: None)
    signal.signal(signal.SIGINT, signal.SIG_IGN)  # The coordinator decides.
    signal.set_wakeup_fd(wakeup)
    workers = set()
    exports = ""
    try:
        while True:
            ready = select.select([connection, wake], [], [])[0]
            if wake in ready:
                os.read(wake, 4096)
                while workers:
                    pid, status = os.waitpid(-1, os.WNOHANG)
                    if pid == 0:
                        break
                    workers.discard(pid)
                    connection.sendall(b"exited %d %d\n" % (pid, os.waitstatus_to_exitcode(status)))
            if connection not in ready:
                continue
            received = _read_request(connection)
            if received is None:
                return
            request, files = received
            if request["exports"] != exports:
                exports = request["exports"]
                _share_exports(exports)
                resident = " " + str(_resident_bytes()) + "\n"
            try:
                pid = os.fork()
            except OSError as error:
                answer = "failed " + str(error.errno)
            else:
                if pid == 0:
                    _run_worker(request, files, connection, (wake, wakeup))
                _own_group(pid)
                workers.add(pid)
                answer = "started " + str(pid)
            for file in files:
                os.close(file)
            connection.sendall((answer + resident).encode())
    except (BrokenPipeError, ConnectionResetError):
        pass  # The coordinator ended while this wrote to it.
    finally:
        for pid in workers:
            try:
                os.killpg(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass


if __name__ == "__main__":
    serve(socket.socket(fileno=int(sys.argv[1])))
