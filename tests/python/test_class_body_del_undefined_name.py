"""``del`` of a name that a class body does not have raises the builtin NameError
without looking that name up in the class body's namespace."""
from __future__ import annotations

import subprocess
import sys

import pytest

_PROGRAM = '''
class NS(dict):
    def __missing__(self, key):
        if not key.startswith("__"): print("get", key)
        raise KeyError(key)
class M(type):
    @classmethod
    def __prepare__(cls, name, bases): return NS()
class A(metaclass=M):
    try:
        del nope
    except NameError as e:
        why = str(e), e.name, e.__context__
print(A.why)
class B:
    NameError = 5
    try:
        del nope
    except BaseException as e:
        why = type(e), str(e), e.name, e.args
    try:
        del __hidden
    except BaseException as e:
        hidden = str(e), e.name
    x = 1
    del x
    try:
        del x
    except BaseException as e:
        again = str(e)
print(B.why, B.hidden, B.again, hasattr(B, "x"))
class C(metaclass=M):
    NameError = 5
    try:
        del nope
    except BaseException as e:
        why = type(e), str(e), e.name, e.__context__
print(C.why)
def inner():
    class D:
        def method(self): return 1
        del method
        try:
            del method
        except BaseException as e:
            why = str(e), e.name
        for kind in range(2):
            try:
                del nope
            except BaseException as e:
                last = kind, str(e)
            finally:
                done = True
    return D
print(inner().why, inner().last, inner().done)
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
