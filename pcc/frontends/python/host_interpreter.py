"""Ask the host Python which modules and library directories it has.

Host only. One interpreter answers every question. Finding ``package.name``
imports ``package``, and what that leaves behind must not change a later
answer, so a fresh child of the interpreter looks for it. Starting an
interpreter for each question instead took 0.4 s of a program that imports a
few standard modules.
"""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
import sysconfig

# What can change an answer besides the interpreter and the directory.
ENVIRONMENT = (
    "PYTHONPATH", "PYTHONHOME", "PYTHONSAFEPATH", "PYTHONNOUSERSITE", "PYTHONUSERBASE",
)

# One question per line; one line per answer, "-" when the child failed.
# A module that prints while it is imported writes to standard error.
_SERVER = r'''
import importlib.util, os, sys
questions = os.fdopen(os.dup(0), "rb")
answers = os.dup(1)
null = os.open(os.devnull, os.O_RDONLY)
os.dup2(null, 0)
os.dup2(2, 1)

def origin(name):
    try:
        spec = importlib.util.find_spec(name)
    except ModuleNotFoundError:
        spec = None
    return ["" if spec is None or spec.origin is None else spec.origin]

def roots(*keys):
    import sysconfig
    paths = sysconfig.get_paths()
    return [os.path.realpath(os.path.abspath(paths[key])) for key in keys if paths.get(key)]

for line in questions:
    words = os.fsdecode(line[:-1]).split("\0")
    if words[0] == "origin" and "." not in words[1]:
        # This imports nothing.
        try:
            os.write(answers, b"+" + os.fsencode(origin(words[1])[0]) + b"\n")
        except Exception:
            sys.excepthook(*sys.exc_info())
            sys.stderr.flush()
            os.write(answers, b"-\n")
        continue
    child = os.fork()
    if not child:
        status = 1
        try:
            sys.argv[1:] = words[1:]
            found = {"origin": origin, "roots": roots}[words[0]](*words[1:])
            os.write(answers, b"+" + os.fsencode("\0".join(found)) + b"\n")
            status = 0
        except BaseException:
            sys.excepthook(*sys.exc_info())
        finally:
            sys.stderr.flush()
            os._exit(status)
    if os.waitpid(child, 0)[1]:
        os.write(answers, b"-\n")
'''


class _Interpreter:
    def __init__(self, key: tuple):
        self.key = key
        self.process = subprocess.Popen(
            [key[0], "-c", _SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        )

    def ask(self, words) -> list[str]:
        self.process.stdin.write(os.fsencode("\0".join(words)) + b"\n")
        self.process.stdin.flush()
        line = self.process.stdout.readline()
        if line[:1] != b"+" or line[-1:] != b"\n":
            raise OSError("the host Python did not answer " + " ".join(words))
        return [os.fsdecode(item) for item in line[1:-1].split(b"\0")]

    def close(self) -> None:
        try:
            self.process.stdin.close()
        except OSError:
            pass
        self.process.stdout.close()
        self.process.wait()


_running: list[_Interpreter] = []


def close() -> None:
    while _running:
        _running.pop().close()


def _ask(python: str, *words: str) -> list[str]:
    for word in words:
        if "\n" in word or "\0" in word:
            raise ValueError("not a question for the host Python")
    key = (python, os.getcwd(), *(os.environ.get(name, "") for name in ENVIRONMENT))
    if _running and (_running[0].key != key or _running[0].process.poll() is not None):
        close()
    if not _running:
        _running.append(_Interpreter(key))
    return _running[0].ask(words)


atexit.register(close)


def module_origin(python: str, name: str) -> str:
    """The ``origin`` that ``importlib.util.find_spec`` has for ``name``, or "".

    Raises ``OSError`` when the interpreter fails.
    """
    return _ask(python, "origin", name)[0]


def library_roots(python: str, keys) -> list[str]:
    """The directories that ``sysconfig.get_paths`` has under ``keys``."""
    if python == sys.executable:
        # This process has the answer.
        paths = sysconfig.get_paths()
        return [os.path.realpath(os.path.abspath(paths[key])) for key in keys if paths.get(key)]
    return [path for path in _ask(python, "roots", *keys) if path]
