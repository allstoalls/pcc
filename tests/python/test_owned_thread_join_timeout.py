"""Thread.join of the compiled threading provider passes its timeout on."""

import os
import re
import subprocess
import sys

import pytest


PROGRAM = '''from threading import Event, Thread
import time


def wait_for_release(ready: Event, release: Event):
    ready.set()
    release.wait()


def exercise():
    ready = Event()
    release = Event()
    worker = Thread(target=wait_for_release, args=(ready, release))
    worker.start()
    print("ready", ready.wait(2.0), worker.is_alive())
    print("zero", worker.join(timeout=0) is None, worker.is_alive())
    print("negative", worker.join(-1) is None, worker.is_alive())
    start = time.monotonic()
    joined = worker.join(0.02)
    print("finite", joined is None, worker.is_alive(), time.monotonic() - start >= 0.015)
    try:
        worker.join("invalid")
    except TypeError:
        print("bad timeout rejected")
    release.set()
    print("released", worker.join(timeout=None) is None, worker.is_alive())
    print("again", worker.join() is None, worker.is_alive())


exercise()
'''


def _compile(tmp_path, out, *, ir_only=False):
    from pcc.frontends.python.pipeline import compile_python

    entry = tmp_path / "thread_join_probe.py"
    entry.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(entry), str(out), backend="self", ir_scaffold_mode="on",
                   emit_llvm_only=ir_only, recursive_stdlib=True)


def test_thread_join_provider_forwards_timeout_to_runtime(tmp_path):
    ir = tmp_path / "thread_join_probe.ll"
    _compile(tmp_path, ir, ir_only=True)
    text = ir.read_text(encoding="utf-8")

    def calls(function):
        body = re.search(r"^define [^\n]+@" + function + r"\([^\n]*\n(.*?)^}",
                         text, re.MULTILINE | re.DOTALL)
        assert body is not None, function
        return set(re.findall(r"\bcall [^\n]*?@([\w.]+)\(", body[1]))

    assert "py_threading_thread_join_args" in calls("user__thread__ThreadHandle_join")
    # The warnings module keeps functions whose imports this program leaves out.
    stubs = re.findall(r"^define [^\n]+@(\w+)\([^\n]*\nstrict\.nolib\.stub:", text, re.MULTILINE)
    assert [name for name in stubs if name.startswith(("user_threading_", "user__thread_"))] == []


@pytest.mark.integration
def test_thread_join_provider_timeout_matches_cpython(tmp_path):
    exe = tmp_path / "thread_join_probe"
    expected = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, timeout=10, check=True)
    _compile(tmp_path, exe)
    for backend in (0,):
        run = subprocess.run([str(exe)], capture_output=True, timeout=10,
                             env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert run.returncode == 0, (backend, run.stderr)
        assert run.stdout == expected.stdout, (backend, run.stdout, expected.stdout)
