"""frozenset is a native type of its own, not an alias of set.

CPython's set and frozenset share one object layout (PySet_Type and
PyFrozenSet_Type); pcc's frozenset is a set object carrying the frozen
header bit, set before the object is published. It answers ``type()``,
``isinstance`` and ``repr`` as frozenset, hashes like CPython's
frozenset_hash, has none of set's mutators (``f.add`` raises
AttributeError, ``f |= s`` rebinds), returns itself from ``copy()`` and
``frozenset(f)``, and a binary operator's result takes the left operand's
type. Before, ``frozenset(...)`` lowered to a mutable set: ``type(f)`` was
set, ``f.add(4)`` changed it, ``hash(f)`` raised and a frozenset dict key
failed; as a value, frozenset fell back to libpython.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap

import pytest


PROGRAM = textwrap.dedent(
    """\
    import copy


    def check(label, fn):
        try:
            print(label, fn())
        except Exception as error:
            print(label, "EXC", type(error).__name__, error)


    f = frozenset({1, 2, 3})
    s = {2, 3, 4}
    check("build", lambda: (sorted(f), len(f), 2 in f, 9 in f, sorted(frozenset("aba")), frozenset()))
    check("type", lambda: (type(f).__name__, type(f) is frozenset, isinstance(f, frozenset), isinstance(f, set), isinstance(s, frozenset)))
    check("repr", lambda: (repr(frozenset()), repr(frozenset([5])), str(frozenset([7]))))
    check("hash", lambda: (hash(frozenset()), hash(frozenset([1, 2, 3])), hash(f) == hash(frozenset([3, 2, 1]))))
    check("key", lambda: ({f: "x"}[frozenset([1, 2, 3])], frozenset([1]) in {frozenset([1]), frozenset([2])}))
    check("eq", lambda: (f == frozenset([1, 2, 3]), f == {1, 2, 3}, {1, 2, 3} == f, f != s))
    check("ops-left-frozen", lambda: [(type(x).__name__, sorted(x)) for x in (f | s, f & s, f - s, f ^ s)])
    check("ops-left-set", lambda: [(type(x).__name__, sorted(x)) for x in (s | f, s & f, s - f, s ^ f)])
    check("methods", lambda: [(type(x).__name__, sorted(x)) for x in (f.union(s), f.intersection(s), f.difference(s), f.symmetric_difference(s), f.copy())])
    check("preds", lambda: (f.issubset({1, 2, 3, 4}), f.issuperset([1]), f.isdisjoint([9]), f <= {1, 2, 3}, f < {1, 2, 3}, f > frozenset([1])))
    check("copy-is", lambda: f.copy() is f)
    check("no-add", lambda: f.add(4))
    check("no-attr", lambda: hasattr(f, "add"))
    check("nested", lambda: sorted(len(x) for x in {frozenset([1]), frozenset([1, 2])}))


    def inplace():
        g = f
        g |= {9}
        return sorted(g), sorted(f), type(g).__name__


    check("inplace", inplace)
    check("from-set", lambda: (type(frozenset(s)).__name__, sorted(frozenset(s))))
    check("set-of-frozen", lambda: (type(set(f)).__name__, sorted(set(f))))
    check("iter", lambda: sorted(iter(f)))
    check("bool", lambda: (bool(frozenset()), bool(f)))
    check("name", lambda: (frozenset.__name__, frozenset.__module__, repr(frozenset)))
    check("hash-order", lambda: hash(frozenset([1, 2])) == hash(frozenset([2, 1])))
    # Hashes that use all 64 bits, unlike those of small ints.
    check("hash-text", lambda: (hash(frozenset("abc")) == hash(frozenset("cba")), {frozenset("ab"): 1}[frozenset("ba")]))
    # Entry hashes above 48 bits: the shuffle is a machine shift.
    check("hash-large", lambda: (hash(frozenset([2 ** 60, -2 ** 59])), hash(frozenset([10 ** 40, 7.25]))))
    # Hashes that use all 64 bits, unlike those of small ints.
    check("hash-text", lambda: (hash(frozenset("abc")) == hash(frozenset("cba")), {frozenset("ab"): 1}[frozenset("ba")]))
    check("sorted-mixed", lambda: sorted({frozenset([2]), frozenset([1])}, key=lambda x: min(x)))


    def typed(f: frozenset[int], s: set[int]) -> None:
        print(type(f | s).__name__, type(s | f).__name__, sorted(f | s), type(f - s).__name__)
        print(type(f.union(s)).__name__, type(f.copy()).__name__, f.copy() is f)
        g: frozenset[int] = f
        g |= s
        print(type(g).__name__, sorted(g), sorted(f))
        g -= {1}
        print(type(g).__name__, sorted(g))
        try:
            f.add(1)
        except AttributeError as e:
            print("AE", e)
        try:
            f.update([1])
        except AttributeError as e:
            print("AE", e)
        print(isinstance(f, set), isinstance(f, frozenset), isinstance(s, frozenset), isinstance(f, (set, frozenset)))
        print(type(f) is frozenset, type(f) is set, type(s) is set, type(f) == frozenset)
        print(f.issubset(s), f.isdisjoint([99]), 1 in f)
        print(len(f), bool(f), hash(f) == hash(frozenset([2, 1])))


    def dyn(x, y):
        try:
            x.add(1)
            print("added")
        except AttributeError as e:
            print("dyn AE", e)
        try:
            x.discard(1)
            print("discarded")
        except AttributeError as e:
            print("dyn AE", e)
        try:
            x.intersection_update(y)
            print("updated")
        except AttributeError as e:
            print("dyn AE", e)
        x |= y
        print(type(x).__name__, sorted(x))
        print(type(x.union(y)).__name__, type(x.copy()).__name__)


    typed(frozenset([1, 2]), {2, 3})
    dyn(frozenset([1, 2]), {2, 3})
    dyn({1, 2}, {2, 3})
    f = frozenset([1, (2,)])
    print(copy.copy(f) is f, copy.deepcopy(f) is f, type(copy.deepcopy(f)).__name__, copy.deepcopy(f) == f)
    print({frozenset([1]): 1}.get(frozenset([1])))
    print(frozenset[int])
    print(sorted(frozenset.union(frozenset([1]), [2])), type(frozenset.union(frozenset([1]), [2])).__name__)
    t = frozenset
    print(t([3]), t())
    print(sorted(set(frozenset([5, 6]))), type(set(frozenset([5]))).__name__)
    print(frozenset(f) is f)
    print(len({frozenset([1, 2]), frozenset([2, 1])}))
    print(frozenset([1]) == {1}, {1} == frozenset([1]), frozenset([1]) < {1, 2})
    try:
        frozenset([1])()
    except TypeError as e:
        print("TE", e)
    print(sorted(frozenset({1: 2, 3: 4})), sorted(frozenset(range(3))), sorted(frozenset(x * 2 for x in range(3))))


    check("cls-add", lambda: frozenset.add(frozenset(), 1))
    check("cls-copy", lambda: frozenset.copy(frozenset([1])))
    check("cls-isdisjoint", lambda: frozenset.isdisjoint(frozenset([1]), [2]))
    check("cls-union-set", lambda: frozenset.union({1}, [2]))
    check("int-attr", lambda: int.foo)
    check("set-attr", lambda: set.foo)


    class C:
        pass


    check("user-attr", lambda: C.foo)
    check("set-union-frozen", lambda: set.union(frozenset([1]), [2]))


    def typed(f: frozenset[int]):
        for name, call in (("clear", lambda: f.clear()), ("pop", lambda: f.pop()), ("discard", lambda: f.discard(1))):
            check("typed-" + name, call)
        return sorted(f)


    check("typed", lambda: typed(frozenset([1, 2])))
    """
)


@pytest.mark.integration
def test_frozenset_matches_cpython_natively(tmp_path):
    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "frozen.py"
    binary = tmp_path / "frozen.out"
    source.write_text(PROGRAM)
    expected = subprocess.run(
        [sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60,
    )
    assert expected.returncode == 0, expected.stderr
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert native.returncode == 0, native.stderr
    assert native.stdout == expected.stdout
