"""contextvars: each thread has a current context of its own."""

import os
import subprocess
import sys

import pytest

PROGRAMS = {"threads": r'''
import _thread
import contextvars
import threading
import time

var = contextvars.ContextVar("var", default="none")
var.set("main")
seen = []


def raw(done):
    seen.append(var.get())
    var.set("raw")
    seen.append(var.get())
    done.set()


# A later thread can have the identifier of an ended one.
for _ in range(3):
    done = threading.Event()
    _thread.start_new_thread(raw, (done,))
    done.wait()
    time.sleep(0.01)
print(seen, var.get())

ready, go = threading.Event(), threading.Event()


def hold():
    var.set("thread")
    ready.set()
    go.wait()
    seen.append(var.get())


thread = threading.Thread(target=hold)
thread.start()
ready.wait()
print(var.get())
var.set("again")
go.set()
thread.join()
print(seen[-1], var.get())

copied = contextvars.copy_context()


def change():
    var.set("copy")
    seen.append(var.get())


thread = threading.Thread(target=lambda: copied.run(change))
thread.start()
thread.join()
print(seen[-1], var.get(), copied.get(var))


def fail():
    var.set("failed")
    raise ValueError


try:
    contextvars.copy_context().run(fail)
except ValueError:
    print(var.get())
''', "token_value": r'''
import contextvars

def main():
    marker = contextvars.Token.MISSING
    empty = contextvars.ContextVar("empty")
    var = contextvars.ContextVar("value", default="fallback")
    print(empty.get(marker) is marker, var.get(marker) is marker)
    default = contextvars.ContextVar("default", default=marker)
    print(default.get() is marker, default.get("other"))

    # The two tokens report the same object, but restore different states.
    outer = var.set(marker)
    inner = var.set("other")
    print(outer.old_value is marker, inner.old_value is marker)
    var.reset(inner)
    copied = contextvars.copy_context()
    print(var in copied, var.get() is marker, var.get(None) is marker)
    var.reset(outer)
    print(var in contextvars.copy_context(), var.get(), copied.run(var.get) is marker)

main()
'''}


@pytest.mark.integration
@pytest.mark.parametrize("name", sorted(PROGRAMS))
def test_program_matches_cpython(name, tmp_path, pcc_runtime_archive, python_program_compiler, monkeypatch):
    main = tmp_path / "program.py"
    main.write_text(PROGRAMS[name], encoding="utf-8")
    expected = subprocess.run([sys.executable, "-B", str(main)], cwd=tmp_path,
                              capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    python_program_compiler(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stderr) == (0, "")
    assert run.stdout.splitlines() == expected.stdout.splitlines()
