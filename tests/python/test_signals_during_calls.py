"""A signal handler runs between the calls of a program, not inside a library's.

A read goes on after a handler that returns; a handler that raises leaves the
context it interrupted usable.
https://peps.python.org/pep-0475/
https://docs.python.org/3/library/signal.html#execution-of-python-signal-handlers
"""
import os
import signal
import subprocess
import sys
import time

import pytest

from tests.python.program_comparison import assert_same_as_cpython, run_with_cpython


READS = '''
import os
import signal
import sys


def handler(number, frame):
    print("handler", flush=True)
    if len(seen) == 2:
        raise ValueError("stop")


seen = []
signal.signal(signal.SIGUSR1, handler)
for read in (input, sys.stdin.readline, lambda: os.read(0, 10), lambda: sys.stdin.buffer.read(3)):
    print("ready", flush=True)
    try:
        seen.append(read())
        print(repr(seen[-1]), flush=True)
    except ValueError as error:
        seen.append(None)
        print("raised", error, flush=True)
'''
CONTEXTS = '''
import contextvars
import signal
import traceback


class Stop(Exception):
    pass


raised = 0


def handler(number, frame):
    raise Stop


value = contextvars.ContextVar("value", default=0)
context = contextvars.copy_context()


def step():
    value.set(value.get() + 1)


def many():
    while True:
        context.run(step)


signal.signal(signal.SIGALRM, handler)
for _ in range(200):
    try:
        signal.setitimer(signal.ITIMER_REAL, 0.0005)
        many()
    except Stop:
        raised += 1
signal.setitimer(signal.ITIMER_REAL, 0)
context.run(step)
print(raised, value.get(), context[value] > 200)


def bad():
    raise ValueError("x")


def nested():
    context.run(bad)


for failing in (nested, lambda: context.run(context.run, bad), lambda: value.reset(5)):
    try:
        failing()
    except Exception as error:
        print(type(error).__name__, [frame.name for frame in traceback.extract_tb(error.__traceback__)])
'''


def _converse(command, directory):
    """Send the program a signal and then a line for each "ready" that it prints."""
    process = subprocess.Popen(command, cwd=directory, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
    lines, answers = [], ["one\n", "two\n", "", "three"]
    try:
        for line in process.stdout:
            lines.append(line)
            if line == "ready\n":
                time.sleep(0.3)
                process.send_signal(signal.SIGUSR1)
                time.sleep(0.3)
                process.stdin.write(answers.pop(0))
                process.stdin.flush()
        return process.wait(timeout=20), lines
    finally:
        process.kill()
        process.wait()


@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires signals")
def test_a_read_goes_on_after_the_handler(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "main.py", tmp_path / "main"
    source.write_text(READS, encoding="utf-8")
    expected = _converse([sys.executable, str(source)], tmp_path)
    assert expected == (0, ["ready\n", "handler\n", "'one'\n", "ready\n", "handler\n", "'two\\n'\n", "ready\n", "handler\n", "raised stop\n",
                            "ready\n", "handler\n", "b'thr'\n"])
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    assert _converse([str(binary)], tmp_path) == expected


@pytest.mark.pcc_gate(unavailable=None if os.name == "posix" else "requires signals")
def test_a_raising_handler_leaves_the_context_usable(tmp_path, pcc_runtime_archive, python_program_compiler):
    assert run_with_cpython(tmp_path, {"main.py": CONTEXTS}).stdout.startswith("200 0 True\n")
    assert_same_as_cpython(tmp_path, {"main.py": CONTEXTS}, python_program_compiler, pcc_runtime_archive)
