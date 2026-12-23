"""Native callable() builtin under strict no-libpython (run-based).

``callable`` was listed in the frontend's builtin name-allowlist but had no
direct-call lowering, so ``callable(x)`` hit the CPython fallback and was
rejected under the native pipeline. It is now lowered to the runtime
helper ``py_builtin_callable`` (py_dunder.c + py_dunder.py port), which mirrors
``py_obj_call``'s dispatch classification: functions, classes and weakrefs are
callable, an instance is callable iff its class defines ``__call__``, and every
other object (tagged int, str, list, tuple, None, float) is not.

Compiles + runs under ``--backend self`` and asserts the
exact CPython-matching output.

The argument is an owned operand: ``callable(C())`` released nothing, so the
temporary leaked and its ``__del__`` never ran. A lambda whose result is a
``callable(...)`` call did not compile at all ("slot-call operand has no
authoritative source or owned result"): the answer was neither published to
the lambda's result slot nor known to be an immortal singleton.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path


def _run_pcc_program(tmp_path: Path, source: str) -> str:
    src = tmp_path / "prog.py"
    src.write_text(source, encoding="utf-8")
    exe = tmp_path / "prog_bin"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    # DEFAULT mode (pcc_py ports) — goal mode; py_builtin_callable mirrored
    # in both py_dunder.c and py_dunder.py.
    build = subprocess.run(
        [
            "uv", "run", "pcc", "--backend", "self", "--ir-scaffold=on", str(src), "-o", str(exe),
        ],
        text=True, capture_output=True, timeout=300, env=env,
    )
    assert build.returncode == 0, build.stderr
    run = subprocess.run(
        [str(exe)], text=True, capture_output=True, timeout=30, env=env
    )
    assert run.returncode == 0, run.stderr
    return run.stdout


def test_callable_native_no_libpython(tmp_path):
    out = _run_pcc_program(
        tmp_path,
        "def f(x):\n"
        "    return x\n"
        "\n"
        "def g():\n"
        "    return 2\n"
        "\n"
        "class Callable:\n"
        "    def __call__(self):\n"
        "        return 1\n"
        "\n"
        "class Plain:\n"
        "    pass\n"
        "\n"
        "print(callable(f), callable(g))\n"
        "print(callable(Callable), callable(Plain))\n"
        "print(callable(Callable()), callable(Plain()))\n"
        "print(callable(3), callable('abc'))\n"
        "print(callable([1, 2, 3]), callable((1, 2)))\n"
        "print(callable(None), callable(3.5))\n"
        "if callable(f):\n"
        "    print('f-callable')\n"
        "if not callable(42):\n"
        "    print('int-not-callable')\n"
        "inst = Callable()\n"
        "if callable(inst):\n"
        "    print('inst-callable')\n",
    )
    assert out.split("\n")[:9] == [
        "True True",
        "True True",
        "True False",
        "False False",
        "False False",
        "False False",
        "f-callable",
        "int-not-callable",
        "inst-callable",
    ], out


RELEASE_PROGRAM = """
class C:
    def __del__(self):
        print("del")


print(callable(C()))
print("after module")


def f():
    print(callable(C()))
    print("after function")


f()
k = lambda: callable(C())
print(k())
print("after lambda")


class D:
    def __call__(self):
        return 1


def plain():
    return 0


print((lambda: (callable(len), callable(5), callable(plain), callable(D), callable(D()), callable(None)))())
print([callable(x) for x in (len, 5, plain, D, D(), C)])
print("comp")
if callable(C()):
    print("callable")
else:
    print("not callable")
flag = callable(plain) and not callable(C())
print(flag)
"""

RELEASE_EXPECTED = (
    "del\n"
    "False\n"
    "after module\n"
    "del\n"
    "False\n"
    "after function\n"
    "del\n"
    "False\n"
    "after lambda\n"
    "(True, False, True, True, True, False)\n"
    "[True, False, True, True, True, True]\n"
    "comp\n"
    "del\n"
    "not callable\n"
    "del\n"
    "True\n"
)


def test_callable_releases_its_argument_and_answers_in_a_lambda(tmp_path):
    ref_src = tmp_path / "ref.py"
    ref_src.write_text(RELEASE_PROGRAM, encoding="utf-8")
    ref = subprocess.run(
        [sys.executable, str(ref_src)], text=True, capture_output=True, timeout=60,
    )
    assert ref.returncode == 0, ref.stderr
    assert ref.stdout == RELEASE_EXPECTED
    assert _run_pcc_program(tmp_path, RELEASE_PROGRAM) == RELEASE_EXPECTED


NOT_CALLABLE_PROGRAM = """
class Plain:
    pass


class Text(str):
    pass


def report(value):
    try:
        value(1)
    except TypeError as error:
        print(error)


for value in (Plain(), Text("x"), None, True, 5, 1.5, 2 + 3j, "s", b"b", bytearray(b"a"), [1], (1,),
              {1: 2}, {1}, frozenset([1]), ..., NotImplemented, ValueError("e"), iter([1])):
    report(value)
"""


def test_calling_an_object_that_is_not_callable_names_its_type(tmp_path):
    ref = subprocess.run([sys.executable, "-c", NOT_CALLABLE_PROGRAM], text=True, capture_output=True, timeout=30)
    assert ref.returncode == 0, ref.stderr
    assert "'Plain' object is not callable" in ref.stdout
    assert _run_pcc_program(tmp_path, NOT_CALLABLE_PROGRAM) == ref.stdout
