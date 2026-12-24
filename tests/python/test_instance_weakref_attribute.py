"""``x.__weakref__`` is the first weak reference to an instance, or None."""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAM = '''

import weakref


class A: pass
class B(A): pass
class S: __slots__ = ("x",)
class W: __slots__ = ("x", "__weakref__")
class E(Exception): pass
class I(int): pass
class T(tuple): pass
class L(list): pass
class D(dict): pass


class Hook:
    def __getattr__(self, name):
        return "hook " + name


class SlotHook(Hook):
    __slots__ = ()


def show(call):
    try:
        print(call())
    except Exception as error:
        print(type(error).__name__, error)


for kind in (A, B, S, W, E, I, T, L, D, Hook, SlotHook):
    made = kind()
    show(lambda: (kind.__name__, made.__weakref__, "__weakref__" in dir(made)))
    try:
        first = weakref.ref(made)
    except TypeError as error:
        print(error)
        continue
    other, proxy = weakref.ref(made, print), weakref.proxy(made)
    show(lambda: (made.__weakref__ is first, getattr(made, "__weakref__") is weakref.getweakrefs(made)[0]))
    del first
    show(lambda: made.__weakref__ is proxy)
    del other, proxy
    show(lambda: made.__weakref__)
    print(hasattr(made, "__weakref__"))
'''


@pytest.mark.integration
def test_program_matches_cpython(tmp_path, pcc_runtime_archive, python_program_compiler):
    source, binary = tmp_path / "program.py", tmp_path / "program"
    source.write_text(_PROGRAM, encoding="utf-8")
    want = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60)
    assert want.returncode == 0, want.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    got = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (got.returncode, got.stdout, got.stderr) == (0, want.stdout, want.stderr)
