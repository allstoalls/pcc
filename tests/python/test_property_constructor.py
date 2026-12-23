"""``property(...)`` as an ordinary call: keywords, documentation and errors.

https://docs.python.org/3/library/functions.html#property
"""
import os
import subprocess
import sys

import pytest


PROGRAM = '''class Base:
    def __init__(self, value=3):
        self.value = value

    def _get(self):
        """the getter"""
        return self.value

    def _set(self, value):
        self.value = value

    def _del(self):
        self.value = None

    def transpose(self):
        return ("transposed", self.value)

    data = property(fget=_get)
    both = property(_get, fset=_set)
    every = property(fdel=_del, fget=_get, fset=_set)
    writeonly = property(fset=_set)
    empty = property()
    T = property(fget=lambda self: self.transpose())
    U = property(lambda self: self.transpose())


class Derived(Base):
    class Inner:
        hidden = property()


b = Derived()
print(b.data, b.both, b.every, b.T, b.U)
b.both = 5
print(b.data)
b.every = 6
print(b.data)
del b.every
print(b.data)
b.writeonly = 8
print(b.data)
for name in ("data", "empty", "writeonly"):
    try:
        print(getattr(b, name))
    except AttributeError as error:
        print("AttributeError", error)
for action in (lambda: b.empty, lambda: Derived.Inner().hidden, lambda: setattr(b, "data", 1), lambda: delattr(b, "both")):
    try:
        action()
    except AttributeError as error:
        print("AttributeError", error)
print(Base.data.__doc__, Base.empty.__doc__, Base.writeonly.fget, Base.writeonly.fset is Base._set)
key = dict(fget=lambda self: 1)
print(type(property(**key)).__name__)
getters = (lambda self: 2,)
print(type(property(*getters)).__name__, type(property(*getters, fset=None)).__name__)


class Unpacked:
    late = property(*getters)
    plain = staticmethod(*(lambda: "static",))
    bound = classmethod(*(lambda cls: cls.__name__,))


print(Unpacked().late, Unpacked.plain(), Unpacked.bound())
for bad in (dict(other=1), dict(fget=1, wrong=2)):
    try:
        property(**bad)
    except TypeError:
        print("TypeError")
try:
    property(Base._get, fget=Base._get)
except TypeError:
    print("TypeError")


def made(cls):
    cls.late = property(fget=lambda self: self.value * 2)
    return cls


print(made(Base)(4).late)
'''


@pytest.mark.integration
def test_property_calls(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    main = tmp_path / "main.py"
    main.write_text(PROGRAM)
    expected = subprocess.run([sys.executable, "-B", str(main)], capture_output=True, text=True, timeout=30)
    assert expected.returncode == 0, expected.stderr
    monkeypatch.setenv("PCC_SELF_LINK", "pcc")
    binary = tmp_path / ("program.exe" if os.name == "nt" else "program.bin")
    compile_python(str(main), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    run = subprocess.run([str(binary)], cwd=tmp_path, capture_output=True, text=True, timeout=30)
    assert (run.returncode, run.stdout, run.stderr) == (0, expected.stdout, "")
