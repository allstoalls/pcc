"""Host compiler workers forked from one process that holds the imports."""
from __future__ import annotations

import ast
import importlib.util
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from pcc.frontends.python import worker_process_fork_server as fork_server
from pcc.frontends.python import worker_process_host_pool as host_pool
from pcc.frontends.python import worker_process_pool as pool

pytestmark = pytest.mark.pcc_gate(probe=lambda: hasattr(os, "fork"))  # Workers are forked on POSIX hosts.

MODE = "--pcc-python-multi-codegen-worker"
_IMPORTER = next(node for node in ast.parse(Path(fork_server.__file__).read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name == "_import_compiler")
# What the server imports on every host, and with what one host adds.
IMPORTS = {node.names[0].name for node in _IMPORTER.body if isinstance(node, ast.Import)}
ALL_IMPORTS = {node.names[0].name for node in ast.walk(_IMPORTER) if isinstance(node, ast.Import)}
# Stands in for the pcc package: it reports what a worker sees and ends as
# its argument says. The server's imports are empty modules of that package.
ENTRY = '''
import atexit, json, os, random, signal, sys, threading, time
what, output = sys.argv[1:3][1], sys.argv[3]
import pcc
pcc.count = getattr(pcc, "count", 0) + 1
json.dump({
    "argv": sys.argv[1:], "entry": os.path.basename(sys.argv[0]), "name": __name__,
    "cwd": os.getcwd(), "value": os.environ.get("PCC_FORK_VALUE"),
    "names": sorted(name for name in os.environ if name.startswith("PCC_FORK")),
    "report": os.environ.get("PCC_WORKER_RESOURCE_REPORT"), "pid": os.getpid(),
    "group": os.getpgid(0), "parent": os.getppid(), "count": pcc.count,
    "random": random.random(), "threads": threading.active_count(),
    "loaded": sorted(name for name in sys.modules if name.startswith("pcc.")),
    "files": [fd for fd in range(3, 20) if os.path.exists("/dev/fd/%d" % fd)],
    "interrupt": signal.getsignal(signal.SIGINT) is signal.default_int_handler,
    "exports": getattr(sys.modules.get("pcc.frontends.python.pipeline_exports"), "shared", []),
}, open(output + ".tmp", "w"))
os.replace(output + ".tmp", output)
atexit.register(lambda: print("at exit", what))
if what == "sleep":
    time.sleep(60)
if what == "after sleep":
    while not os.path.exists(os.path.join(os.path.dirname(output), "sleep0")):
        time.sleep(0.01)
    sys.exit(9)
if what == "signal":
    os.kill(os.getpid(), signal.SIGTERM)
if what == "raise":
    raise ValueError("broken worker")
if what == "text":
    sys.exit("a message")
if what == "read":
    print("read", sys.stdin.read())
if what.isdigit() or what == "-1":
    sys.exit(int(what))
'''


@pytest.fixture
def package(tmp_path, monkeypatch):
    """A tiny ``pcc`` package, so a server starts at once."""
    root = tmp_path / "root"
    for name in sorted(ALL_IMPORTS | {fork_server.__name__}):
        path = root.joinpath(*name.split(".")).with_suffix(".py")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        for parent in path.relative_to(root).parents:
            if str(parent) != ".":
                (root / parent / "__init__.py").touch()
    for name in ("worker_process_fork_server.py", "worker_process_template.py"):
        (root / "pcc/frontends/python" / name).write_text(Path(fork_server.__file__).with_name(name).read_text())
    (root / "pcc/__main__.py").write_text(ENTRY)
    monkeypatch.setattr(fork_server, "_PACKAGE_PARENT", str(root))
    monkeypatch.chdir(root)
    monkeypatch.setenv("PYTHONPATH", str(root))
    monkeypatch.delenv("PCC_WORKER_TREE_STATE_PATH", raising=False)
    monkeypatch.delenv("PCC_PY_FRONTEND_JOBS", raising=False)
    fork_server.close_server()
    yield root
    fork_server.close_server()


def command(what, output):
    return [sys.executable, "-m", "pcc", MODE, what, str(output)]


def report(path):
    import json

    return json.loads(Path(path).read_text())


def test_a_worker_is_a_fresh_process_of_the_caller(package, tmp_path, monkeypatch):
    first = fork_server.fork_worker(command("ok", tmp_path / "a"), dict(
        os.environ, PCC_FORK_VALUE="naïve \udcff=x", PCC_WORKER_RESOURCE_REPORT="one"))
    assert first.wait(timeout=20) == 0
    server = fork_server._server
    second = fork_server.fork_worker(command("ok", tmp_path / "b"), dict(
        os.environ, PCC_FORK_VALUE="naïve \udcff=x", PCC_WORKER_RESOURCE_REPORT="two"))
    assert second.wait(timeout=20) == 0
    assert fork_server._server is server and not server.workers
    a, b = report(tmp_path / "a"), report(tmp_path / "b")
    assert a["argv"] == command("ok", tmp_path / "a")[3:]
    assert (a["entry"], a["name"]) == ("__main__.py", "__main__")
    assert a["cwd"] == os.getcwd() and a["value"] == "naïve \udcff=x"
    assert (a["report"], b["report"]) == ("one", "two")
    assert a["pid"] == a["group"] == first.pid and b["pid"] == b["group"] == second.pid
    assert a["parent"] == b["parent"] == server._process.pid
    # Neither worker sees what the other did, and no descriptor leaks in.
    assert a["count"] == b["count"] == 1 and a["random"] != b["random"]
    assert a["threads"] == 1 and a["files"] == [] and a["interrupt"]
    assert len(IMPORTS) >= 10 and IMPORTS <= set(a["loaded"])
    assert fork_server.server_resident_bytes() > 1 << 20


@pytest.mark.parametrize("what,code,text", [
    ("7", 7, ""), ("-1", 255, ""), ("300", 44, ""), ("text", 1, "a message\n"),
    ("raise", 1, "ValueError: broken worker\n"), ("signal", -signal.SIGTERM, ""),
])
def test_exit_codes_and_messages_are_an_interpreters(package, tmp_path, what, code, text):
    def run(start):
        with open(tmp_path / "out", "w+") as out, open(tmp_path / "err", "w+") as err:
            saved = os.dup(1), os.dup(2)
            os.dup2(out.fileno(), 1)
            os.dup2(err.fileno(), 2)
            try:
                worker = start(command(what, tmp_path / "seen"), dict(os.environ))
                result = worker.wait(timeout=20)
            finally:
                for number, file in enumerate(saved, 1):
                    os.dup2(file, number)
                    os.close(file)
        return result, (tmp_path / "out").read_text(), (tmp_path / "err").read_text()

    forked = run(fork_server.fork_worker)
    fresh = run(lambda argv, env: subprocess.Popen(argv, env=env))
    assert forked[:2] == fresh[:2] == (code, "" if what == "signal" else "at exit " + what + "\n")
    assert forked[2].endswith(text) and fresh[2].endswith(text)
    assert bool(forked[2]) == bool(fresh[2])


def test_standard_input_is_the_callers(package, tmp_path):
    (tmp_path / "in").write_text("typed")
    with open(tmp_path / "in") as source, open(tmp_path / "out", "w") as out:
        saved = os.dup(0), os.dup(1)
        os.dup2(source.fileno(), 0)
        os.dup2(out.fileno(), 1)
        try:
            assert fork_server.fork_worker(command("read", tmp_path / "a"), dict(os.environ)).wait(timeout=20) == 0
        finally:
            for number, file in enumerate(saved):
                os.dup2(file, number)
                os.close(file)
    assert (tmp_path / "out").read_text() == "read typed\nat exit read\n"


def test_other_commands_and_guarded_builds_start_an_interpreter(package, tmp_path):
    env = dict(os.environ)
    argv = command("ok", tmp_path / "a")
    for refused in (argv[:4], ["other", *argv[1:]], [*argv[:3], "--version", "x"],
                    [sys.executable, "-c", "pass", MODE, "x"]):
        assert fork_server.fork_worker(refused, env) is None
    assert fork_server.fork_worker(argv, dict(env, PCC_WORKER_TREE_STATE_PATH="/guard")) is None
    assert fork_server.fork_worker(argv, dict(env, PCC_HOST_FORK_WORKERS="off")) is None
    assert fork_server._server is None
    process = host_pool.start_worker(argv, dict(env, PCC_WORKER_TREE_STATE_PATH="/guard"),
                                     subprocess=subprocess, sys=sys)
    assert isinstance(process, subprocess.Popen) and process.wait(timeout=20) == 0


def test_another_environment_takes_a_server_of_its_own(package, tmp_path):
    env = dict(os.environ)
    running = fork_server.fork_worker(command("sleep", tmp_path / "a"), env)
    server = fork_server._server
    # A busy server stays; the other worker gets a fresh interpreter.
    assert fork_server.fork_worker(command("ok", tmp_path / "b"), dict(env, PCC_FORK_OTHER="1")) is None
    assert fork_server._server is server and running.poll() is None
    running.kill()
    assert running.wait(timeout=20) == -signal.SIGKILL
    other = fork_server.fork_worker(command("ok", tmp_path / "b"), dict(env, PCC_FORK_OTHER="1"))
    assert other.wait(timeout=20) == 0 and fork_server._server is not server
    assert report(tmp_path / "b")["names"] == ["PCC_FORK_OTHER"]
    assert server._process.returncode == 0


@pytest.mark.parametrize("guard", [{}, {"PCC_WORKER_TREE_STATE_PATH": "/guard"}], ids=["forked", "interpreter"])
def test_a_pcc_directory_here_is_not_the_compiler(package, tmp_path, monkeypatch, guard):
    """A program in another checkout is compiled by the caller's compiler."""
    other = tmp_path / "other"
    (other / "pcc/frontends/python").mkdir(parents=True)
    for name in ("__init__.py", "__main__.py", "frontends/__init__.py", "frontends/python/__init__.py",
                 "frontends/python/worker_process_fork_server.py"):
        (other / "pcc" / name).write_text("raise SystemExit(77)\n")
    monkeypatch.chdir(other)
    monkeypatch.setenv("PYTHONPATH", str(other))
    worker = host_pool.start_worker(command("ok", tmp_path / "a"), dict(os.environ, **guard),
                                    subprocess=subprocess, sys=sys)
    assert worker.wait(timeout=20) == 0
    assert isinstance(worker, subprocess.Popen) == bool(guard)
    assert report(tmp_path / "a")["cwd"] == str(other)


def test_a_server_started_early_serves_the_first_worker(package, tmp_path, monkeypatch):
    fork_server.start_server()
    server = fork_server._server
    fork_server.start_server()
    assert fork_server._server is server and not server.workers
    # The coordinator sets the workers' own number of jobs later.
    monkeypatch.setenv("PCC_PY_FRONTEND_JOBS", "1")
    worker = fork_server.fork_worker(command("ok", tmp_path / "a"), dict(os.environ))
    assert fork_server._server is server and worker.wait(timeout=20) == 0
    assert report(tmp_path / "a")["parent"] == server._process.pid
    # Any other difference takes another server, as before.
    monkeypatch.setenv("PCC_FORK_OTHER", "1")
    assert fork_server.fork_worker(command("ok", tmp_path / "b"), dict(os.environ)).wait(timeout=20) == 0
    assert fork_server._server is not server


def test_the_server_decodes_an_exports_file_once_for_its_workers(package, tmp_path):
    package = tmp_path / "root/pcc/frontends/python/pipeline_exports.py"
    package.write_text("shared = []\ndef share_native_exports(path):\n    shared.append(path)\n"
                       "    if path == 'bad':\n        raise ValueError(path)\n")
    seen = []
    try:
        for index, path in enumerate(("", "one", "one", "", "bad", "bad", "two")):
            fork_server.share_exports(path)
            output = tmp_path / ("worker%d" % index)
            assert fork_server.fork_worker(command("ok", output), dict(os.environ)).wait(timeout=20) == 0
            seen.append(report(output)["exports"])
    finally:
        fork_server.share_exports("")
    asked = [[], ["one"], ["one"], ["one", ""]]
    asked += [asked[-1] + ["bad", ""]] * 2
    assert seen == asked + [asked[-1] + ["two"]]


def test_an_unused_server_ends_during_its_imports(package):
    slow = package.joinpath(*min(IMPORTS).split(".")).with_suffix(".py")
    slow.write_text("import time\ntime.sleep(60)\n")
    fork_server.start_server()
    server = fork_server._server
    started = time.monotonic()
    fork_server.close_server()
    assert server._process.returncode == -signal.SIGKILL and time.monotonic() - started < 1.5


@pytest.mark.parametrize("argv,env,starts", [
    (["-o", "a", "a.py"], {}, True), (["a.py", "-o", "a"], {}, True),
    # It may run the program of an earlier command.
    (["a.py"], {}, False),
    ([], {}, False), (["--version"], {}, False), (["-o", "a", "a.c"], {}, False),
    ([MODE, "a.py", "-o"], {}, False),
    (["-o", "a", "a.py"], {"PCC_PY_FRONTEND_JOBS": "1"}, False),
    (["-o", "a", "a.py"], {"PCC_HOST_FORK_WORKERS": "0"}, False),
    (["-o", "a", "a.py"], {"PCC_WORKER_TREE_STATE_PATH": "/guard"}, False),
])
def test_only_a_command_that_compiles_python_starts_a_server(package, monkeypatch, argv, env, starts):
    from pcc.driver.cli_launcher import start_compiler_workers

    for name, value in env.items():
        monkeypatch.setenv(name, value)
    start_compiler_workers(argv)
    assert (fork_server._server is not None) == starts


def test_no_server_is_left_while_the_program_runs(package):
    from pcc.driver import cli_bootstrap

    cli_bootstrap._start_compiler_workers()
    server = fork_server._server
    cli_bootstrap._end_compiler_workers()
    assert fork_server._server is None and server._process.returncode is not None


def test_a_failed_group_call_ends_no_worker(package, tmp_path):
    # Of two calls that set one group at the same moment macOS fails one.
    module = package.joinpath(*min(IMPORTS).split(".")).with_suffix(".py")
    module.write_text(
        "import os\nset_group, server = os.setpgid, os.getpid()\n"
        "def fail(pid, group):\n    set_group(pid, group)\n"
        "    if os.getpid() != server:\n        raise PermissionError(1, 'busy')\n"
        "os.setpgid = fail\n")
    first = fork_server.fork_worker(command("sleep", tmp_path / "a"), dict(os.environ))
    second = fork_server.fork_worker(command("ok", tmp_path / "b"), dict(os.environ))
    assert second.wait(timeout=20) == 0
    assert report(tmp_path / "b")["group"] == second.pid
    assert first.poll() is None
    first.kill()
    assert first.wait(timeout=20) == -signal.SIGKILL


def test_the_pools_run_and_stop_forked_workers(package, tmp_path):
    def specs(*names):
        env = [name + "=" + value for name, value in os.environ.items()]
        return [(command(name, tmp_path / (name + str(index))), env) for index, name in enumerate(names)]

    assert pool._host_pool(specs("ok", "0", "ok"), 2) == 0
    assert len({report(path)["parent"] for path in tmp_path.glob("ok?")}) == 1
    started = time.monotonic()
    result = pool._host_weighted_pool(specs("sleep", "after sleep"), [1, 1], 2, 2)
    assert result == (2 << 32) | 9 and time.monotonic() - started < 20
    with pytest.raises(ProcessLookupError):
        os.kill(report(tmp_path / "sleep0")["pid"], 0)
    first, second = specs("ok", "0")
    assert pool._host_chained_pool([first], [1], [second], [str(tmp_path / "ok0")], (1, 0, 1), 1, 2) == 0
    assert not fork_server._server.workers


def test_a_pool_tells_of_each_worker_that_ended_well(package, tmp_path):
    env = [name + "=" + value for name, value in os.environ.items()]
    specs = [(command(name, tmp_path / (name + str(index))), env) for index, name in enumerate(("ok", "0", "9", "ok"))]
    ended = []
    assert pool._host_pool([specs[0], specs[1], specs[3]], 2, ended.append) == 0
    assert sorted(ended) == [0, 1, 2]
    ended.clear()
    assert pool._host_pool(specs, 1, ended.append) == (3 << 32) | 9
    assert ended == [0, 1]


def test_the_pools_do_not_poll_for_forked_workers(package, tmp_path):
    def polled(_seconds):
        raise AssertionError("a pool slept while a server could wake it")

    env = [name + "=" + value for name, value in os.environ.items()]
    specs = [(command("ok", tmp_path / str(index)), env) for index in range(6)]
    host = {"os": os, "subprocess": subprocess, "sys": sys, "time": SimpleNamespace(sleep=polled)}
    assert host_pool.host_pool(specs[:3], 2, **host) == 0
    assert host_pool.host_weighted_pool(specs[:3], [1, 1, 1], 2, 2, **host) == 0
    assert host_pool.host_chained_pool(
        specs[:2], [1, 1], specs[2:4], ["", ""], 1, 2, 2, followup_reservation=lambda *_: 1, **host) == 0


def test_a_wait_ends_with_a_worker(package, tmp_path):
    def waits(processes):
        started = time.monotonic()
        assert fork_server.wait_for_exit(processes, 20)
        return time.monotonic() - started

    slow = fork_server.fork_worker(command("sleep", tmp_path / "a"), dict(os.environ))
    quick = fork_server.fork_worker(command("ok", tmp_path / "b"), dict(os.environ))
    assert waits([slow, quick]) < 10
    assert (slow.poll(), quick.poll()) == (None, 0)
    started = time.monotonic()
    assert fork_server.wait_for_exit([slow], 0.05) and 0.04 < time.monotonic() - started < 10
    # An exit that was read before the wait began.
    quick = fork_server.fork_worker(command("ok", tmp_path / "c"), dict(os.environ))
    while quick.pid not in quick.server._codes:
        quick.server._events(20)
    assert waits([slow, quick]) < 10 and quick.poll() == 0
    # The server's own end is the workers' too.
    quick.server._process.kill()
    assert waits([slow]) < 10 and slow.poll() == -signal.SIGKILL
    fresh = subprocess.Popen([sys.executable, "-c", "pass"])
    assert not fork_server.wait_for_exit([fresh], 20)
    assert fresh.wait(timeout=20) == 0


def test_the_server_and_its_workers_end_with_the_coordinator(package, tmp_path):
    coordinator = subprocess.Popen([sys.executable, "-c", f'''
import os, sys, time
from pcc.frontends.python import worker_process_fork_server as server
worker = server.fork_worker({command("sleep", tmp_path / "a")!r}, dict(os.environ))
print(worker.pid, server._server._process.pid, flush=True)
time.sleep(60)
'''], stdout=subprocess.PIPE, text=True)
    pids = [int(text) for text in coordinator.stdout.readline().split()]
    assert len(pids) == 2
    coordinator.kill()
    coordinator.wait()
    deadline = time.monotonic() + 10
    while pids and time.monotonic() < deadline:
        time.sleep(0.02)
        for pid in list(pids):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                pids.remove(pid)
    assert not pids


def test_a_lost_server_fails_its_workers(package, tmp_path):
    worker = fork_server.fork_worker(command("sleep", tmp_path / "a"), dict(os.environ))
    fork_server._server._process.kill()
    assert worker.wait(timeout=20) == -signal.SIGKILL
    # The next worker gets another server.
    assert fork_server.fork_worker(command("ok", tmp_path / "b"), dict(os.environ)) is None
    assert fork_server.fork_worker(command("ok", tmp_path / "b"), dict(os.environ)).wait(timeout=20) == 0


def test_timing_out_the_coordinator_group_releases_worker_pipes(package, tmp_path):
    import select

    # A benchmark cancels the command's whole group. Keep stdin open so a
    # worker orphaned in its own group cannot finish and hide the leak.
    code = f'''
import os, time
from pcc.frontends.python import worker_process_fork_server as server
worker = server.fork_worker({command("read", tmp_path / "reader")!r}, dict(os.environ))
print(worker.pid, flush=True)
time.sleep(60)
'''
    with subprocess.Popen([sys.executable, "-c", code], start_new_session=True,
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as coordinator:
        try:
            assert select.select([coordinator.stdout], [], [], 10)[0]
            assert int(coordinator.stdout.readline()) > 0
            os.killpg(coordinator.pid, signal.SIGTERM)
            assert coordinator.wait(timeout=10) == -signal.SIGTERM
            assert select.select([coordinator.stdout], [], [], 5)[0], "worker still owns stdout"
            assert coordinator.stdout.read(1) == ""
        finally:
            coordinator.stdin.close()
            if coordinator.poll() is None:
                coordinator.kill()


def test_the_imports_exist_and_native_pcc_never_sees_the_server():
    from pcc.frontends.python.pipeline_dependency_closure import _package_import_targets

    for name in sorted(ALL_IMPORTS):
        assert importlib.util.find_spec(name) is not None, name
    root = Path(pool.__file__).parents[3]
    for module in (pool.__name__, "pcc.__main__", "pcc.driver.cli_bootstrap"):
        source = root.joinpath(*module.split(".")).with_suffix(".py")
        names = [name for _, name in _package_import_targets(str(source), module, root_dir=str(root))]
        assert names, module
        for host_only in (fork_server.__name__, host_pool.__name__, "pcc.driver.cli_launcher"):
            assert host_only not in names, module


def test_no_import_reads_what_differs_between_workers():
    """A server is imported once for all of a compile's workers."""
    done = subprocess.run([sys.executable, "-c", '''
import os
from pcc.frontends.python import worker_process_fork_server as server
read = set()
kind = type(os.environ)
get = kind.__getitem__
def note(self, name):
    read.add(name)
    return get(self, name)
kind.__getitem__ = note
server._import_compiler()
from pcc.ir.compat import ir
import threading
print(sorted(filter(server.of_a_worker, read)), threading.active_count(), len(ir.global_context.identified_types))
'''], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "[] 1 0\n"
