"""Event.wait takes the timeouts CPython takes."""

import os
import re
import subprocess
import sys

import pytest


PROGRAM = '''from threading import Event, Thread
import time


def set_later(event: Event):
    time.sleep(0.02)
    event.set()


def exercise():
    event = Event()
    print(event.wait(timeout=0), event.wait(-1))
    start = time.monotonic()
    expired = event.wait(0.02)
    print(expired, time.monotonic() - start >= 0.015)
    try:
        event.wait("invalid")
    except TypeError:
        print("bad timeout rejected")
    event.set()
    print(event.wait(), event.wait(None), event.wait(timeout=0), event.wait("ignored"))
    event.clear()
    print(event.is_set(), event.wait(0))
    worker = Thread(target=set_later, args=(event,))
    worker.start()
    print(event.wait(timeout=2.0))
    worker.join()


exercise()
'''


def _compile(tmp_path, out, *, ir_only=False):
    from pcc.frontends.python.pipeline import compile_python

    entry = tmp_path / "event_probe.py"
    entry.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(entry), str(out), backend="self", ir_scaffold_mode="on",
                   emit_llvm_only=ir_only, recursive_stdlib=True)


def test_event_wait_uses_deadline_only_for_timed_calls(tmp_path):
    ir = tmp_path / "event_probe.ll"
    _compile(tmp_path, ir, ir_only=True)
    text = ir.read_text(encoding="utf-8")
    body = re.search(r"^define [^\n]+@user_event_probe_exercise__gen_resume\([^\n]*\n(.*?)^}",
                     text, re.MULTILINE | re.DOTALL)
    assert body is not None
    calls = re.findall(r"\bcall [^\n]*?@(py_threading_event_wait\w*)\(", body[1])
    # The one call without an argument may park a virtual thread.
    assert calls.count("py_threading_event_wait_vthread") == 1
    assert calls.count("py_threading_event_wait_args") == 9


@pytest.mark.integration
def test_event_wait_provider_matches_cpython(tmp_path):
    exe = tmp_path / "event_probe"
    expected = subprocess.run([sys.executable, "-c", PROGRAM], capture_output=True, timeout=10, check=True)
    _compile(tmp_path, exe)
    for backend in (0,):
        run = subprocess.run([str(exe)], capture_output=True, timeout=10,
                             env=dict(os.environ, PCC_GC_BACKEND=str(backend)))
        assert run.returncode == 0, (backend, run.stderr)
        assert run.stdout == expected.stdout, (backend, run.stdout, expected.stdout)
