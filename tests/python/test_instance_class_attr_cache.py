"""Instance reads of class attributes follow CPython's lookup order from a cache.

Language Reference 3.3.2.4 (Invoking Descriptors): for ``obj.name`` a data
descriptor of ``type(obj)`` comes first, then ``obj.__dict__``, then a
non-data descriptor or plain class attribute (a function binds; a
classmethod binds to ``type(obj)``; a staticmethod yields its function).
``py_instance_getattr`` records per (class, name) what the class answers
after the instance's own dict -- a function (METHOD) or any other attribute
that is not a data descriptor (CLASS_ATTR) -- and a hit probes the
instance's dict first. Each read below repeats so later reads run from the
cache, then an instance store, a class store or delete, or a descriptor
class gaining ``__set__`` must change the next read. The frozen dataclass
reads neighbouring field names alternately: pooled names are packed byte by
byte, so the cache slot depends on every bit of the name's address.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = '''from dataclasses import dataclass


class Desc:
    def __get__(self, obj, owner):
        if obj is None:
            return "desc-class"
        return "desc:" + type(obj).__name__


class Base:
    LIMIT = 10
    LABEL = "base"
    NOTHING = None
    nd = Desc()

    def __init__(self, n):
        self.n = n

    def m(self):
        return "Base.m:" + type(self).__name__

    @staticmethod
    def s(x):
        return x * 2

    @classmethod
    def c(cls):
        return "c:" + cls.__name__


class Child(Base):
    pass


class Fallback:
    KNOWN = 1

    def __getattr__(self, name):
        return "fallback:" + name


@dataclass(frozen=True)
class TD:
    kind: str
    width: int = 0
    pointee: object = None
    count: int = 0


def reads(o):
    return [o.LIMIT, o.LABEL, o.NOTHING, o.nd, o.s(3), o.c(), o.m(), o.n]


def show(tag, o):
    out = None
    for _ in range(3):
        out = reads(o)
    print(tag, out)


def neighbours(a, b):
    total = 0
    for _ in range(3):
        total += a.width + b.width + a.count + b.count
        if a.kind == b.kind and a.pointee is b.pointee:
            total += 1
    return total


def fallback_reads(o):
    out = None
    for _ in range(3):
        out = [o.KNOWN, o.missing]
    return out


def main() -> None:
    plain = Base(1)
    child = Child(2)
    show("plain", plain)
    show("child", child)
    setattr(plain, "extra", 1)
    show("plain+dict", plain)
    plain.LIMIT = 11
    plain.nd = "own-nd"
    plain.m = lambda: "own-m"
    plain.s = lambda x: x + 100
    plain.c = lambda: "own-c"
    show("plain shadowed", plain)
    show("child beside shadow", child)
    del plain.LIMIT
    del plain.m
    del plain.c
    show("plain unshadowed", plain)
    Base.LIMIT = 20
    Child.LABEL = "child"
    show("plain after class set", plain)
    show("child after class set", child)
    Child.NOTHING = 0
    show("child shadows base", child)
    del Child.NOTHING
    show("child unshadows base", child)

    def data_set(self, obj, value):
        pass

    Desc.__set__ = data_set
    show("plain data descriptor", plain)
    del Base.LIMIT
    try:
        child.LIMIT
        print("no error")
    except AttributeError:
        print("AttributeError LIMIT")
    a = TD("i", 32)
    b = TD("i", 32)
    c = TD("ptr", 0, a)
    print("neighbours", neighbours(a, b), neighbours(a, c), a == b, a == c)
    print("fallback", fallback_reads(Fallback()))
    f = Fallback()
    setattr(f, "missing", "own")
    print("fallback own", fallback_reads(f))


main()
'''

EXPECTED = '''plain [10, 'base', None, 'desc:Base', 6, 'c:Base', 'Base.m:Base', 1]
child [10, 'base', None, 'desc:Child', 6, 'c:Child', 'Base.m:Child', 2]
plain+dict [10, 'base', None, 'desc:Base', 6, 'c:Base', 'Base.m:Base', 1]
plain shadowed [11, 'base', None, 'own-nd', 103, 'own-c', 'own-m', 1]
child beside shadow [10, 'base', None, 'desc:Child', 6, 'c:Child', 'Base.m:Child', 2]
plain unshadowed [10, 'base', None, 'own-nd', 103, 'c:Base', 'Base.m:Base', 1]
plain after class set [20, 'base', None, 'own-nd', 103, 'c:Base', 'Base.m:Base', 1]
child after class set [20, 'child', None, 'desc:Child', 6, 'c:Child', 'Base.m:Child', 2]
child shadows base [20, 'child', 0, 'desc:Child', 6, 'c:Child', 'Base.m:Child', 2]
child unshadows base [20, 'child', None, 'desc:Child', 6, 'c:Child', 'Base.m:Child', 2]
plain data descriptor [20, 'base', None, 'desc:Base', 103, 'c:Base', 'Base.m:Base', 1]
AttributeError LIMIT
neighbours 195 96 True False
fallback [1, 'fallback:missing']
fallback own [1, 'own']
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "instance_class_attr_cache.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_instance_class_attr_cache_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "instance_class_attr_cache.py"
    binary = tmp_path / "instance_class_attr_cache"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
