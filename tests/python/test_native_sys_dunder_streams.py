"""sys.__stdin__, __stdout__ and __stderr__, and the terminal behind them.

A native program cannot rebind sys.stdout, so the streams sys started with
are the same objects as sys.stdin, stdout and stderr, through attribute
reads and ``from sys import``. shutil.get_terminal_size asks the terminal on
sys.__stdout__: on a pseudo-terminal of 91 columns and 33 lines it answers
that size, as CPython does.
"""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

_STREAMS = r'''
import sys, shutil, os
from sys import stdout, __stdout__ as o, stderr, __stderr__ as e
print(stdout is sys.stdout, o is sys.__stdout__, stderr.fileno(), o.fileno(), e is stderr)
stdout.write("w\n"); stdout.flush()
print(os.isatty(sys.__stdout__.fileno()), shutil.get_terminal_size((7, 3)))
print(sys.__stderr__ is sys.stderr, sys.__stdin__.fileno(), sys.__stdout__.name, sys.__stdin__.name)
'''

_TERMINAL = r'''
import sys, shutil, os
print(os.isatty(sys.__stdout__.fileno()), shutil.get_terminal_size((7, 3)))
'''


def _compile(tmp_path, name, program):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / (name + ".py")
    binary = tmp_path / (name + ".out")
    source.write_text(program, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    return source, binary


def test_dunder_streams_match_cpython(tmp_path):
    source, binary = _compile(tmp_path, "streams", _STREAMS)
    environment = {k: v for k, v in os.environ.items() if k not in ("COLUMNS", "LINES")}
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True,
        timeout=120, env=environment,
    )
    assert expected.returncode == 0, expected.stderr[-2000:]
    native = subprocess.run(
        [str(binary)], capture_output=True, text=True, timeout=120,
        env={**environment, "PATH": "/nonexistent"},
    )
    assert native.returncode == 0, (native.stdout[-2000:], native.stderr[-2000:])
    assert native.stdout == expected.stdout


def _on_terminal(command, environment):
    """What ``command`` prints with standard output on a 91x33 pseudo-terminal.

    The output is read while the terminal is still open: macOS drops what the
    terminal holds once its last follower descriptor closes.
    """
    import fcntl
    import pty
    import struct
    import termios

    leader, follower = pty.openpty()
    try:
        fcntl.ioctl(follower, termios.TIOCSWINSZ, struct.pack("HHHH", 33, 91, 0, 0))
        process = subprocess.run(
            command, stdout=follower, stderr=subprocess.PIPE, timeout=120,
            env=environment,
        )
        os.set_blocking(leader, False)
        output = b""
        while True:
            try:
                chunk = os.read(leader, 4096)
            except (BlockingIOError, OSError):
                break
            if not chunk:
                break
            output += chunk
    finally:
        os.close(follower)
        os.close(leader)
    assert process.returncode == 0, process.stderr[-2000:]
    return output.replace(b"\r\n", b"\n").decode()


@pytest.mark.pcc_gate(unavailable=None if sys.platform != "win32"
                      else "pseudo-terminals are POSIX")
def test_terminal_size_on_a_pseudo_terminal_matches_cpython(tmp_path):
    source, binary = _compile(tmp_path, "terminal", _TERMINAL)
    environment = {k: v for k, v in os.environ.items() if k not in ("COLUMNS", "LINES")}
    expected = _on_terminal([sys.executable, "-I", str(source)], environment)
    assert expected == "True os.terminal_size(columns=91, lines=33)\n"
    native = _on_terminal([str(binary)], {**environment, "PATH": "/nonexistent"})
    assert native == expected
