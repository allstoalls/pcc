"""A key that cannot be hashed names the set or dict it was meant for.

CPython 3.15 (set_unhashable_type and dict_unhashable_type) replaces an
exact TypeError from a key's hash with "cannot use 'list' as a set element
(unhashable type: 'list')", or "as a dict key", wherever a set adds, finds
or removes an element and wherever a dict stores or looks up a key. Any
other exception, a TypeError subclass included, passes through, and
set.intersection, issubset and intersection_update keep the bare message,
as hash() does. Natively every path gave the bare message.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest


PROGRAM = textwrap.dedent(
    """\
    def check(label, fn):
        try:
            print(label, fn())
        except Exception as error:
            print(label, "EXC", type(error).__name__, error)


    class TE:
        def __hash__(self):
            raise TypeError("nope")


    class VE:
        def __hash__(self):
            raise ValueError("bad")


    class SubTE(TypeError):
        pass


    class STE:
        def __hash__(self):
            raise SubTE("sub")


    class Unh:
        __hash__ = None


    s = {1}
    d = {1: 2}
    for name, key in (("list", [1]), ("te", TE()), ("ve", VE()), ("ste", STE()), ("unh", Unh())):
        check(name + "-set-add", lambda: s.add(key))
        check(name + "-set-in", lambda: key in s)
        check(name + "-set-lit", lambda: {key})
        check(name + "-frozen", lambda: frozenset([key]))
        check(name + "-set-remove", lambda: s.remove(key))
        check(name + "-set-discard", lambda: s.discard(key))
        check(name + "-dict-store", lambda: d.update([(key, 1)]))
        check(name + "-dict-get", lambda: d[key])
        check(name + "-dict-in", lambda: key in d)
        check(name + "-dict-lit", lambda: {key: 1})
        check(name + "-dict-pop", lambda: d.pop(key, None))
        check(name + "-dict-method-get", lambda: d.get(key))
        check(name + "-hash", lambda: hash(key))
    bad = [[1]]
    for name in ("issubset", "issuperset", "isdisjoint", "intersection", "difference", "union",
                 "symmetric_difference", "update", "intersection_update", "difference_update",
                 "symmetric_difference_update"):
        check(name, lambda: getattr({1}, name)(bad))
    check("frozen-issubset", lambda: frozenset([1]).issubset(bad))
    check("frozen-issuperset", lambda: frozenset([1]).issuperset(bad))
    check("frozen-isdisjoint", lambda: frozenset([1]).isdisjoint(bad))
    check("frozen-intersection", lambda: frozenset([1]).intersection(bad))
    check("frozen-union", lambda: frozenset([1]).union(bad))
    check("set-comp", lambda: {x for x in bad})
    check("dict-comp", lambda: {x: 1 for x in bad})
    check("set-of-set", lambda: {{1}})
    check("dict-fromkeys", lambda: dict.fromkeys(bad))
    check("dict-ctor", lambda: dict([([1], 2)]))
    check("dict-setdefault", lambda: d.setdefault([1], 2))
    """
)


@pytest.mark.integration
def test_unhashable_key_errors_match_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "keys.py"
    binary = tmp_path / "keys.out"
    source.write_text(PROGRAM)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    assert "cannot use 'list' as a set element" in expected.stdout
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
