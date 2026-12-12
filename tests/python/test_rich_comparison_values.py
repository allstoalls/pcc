"""A rich comparison evaluates to the object its method returned.

Language Reference 6.10.1 (value comparisons) and 3.3.1 (rich comparison
methods): ``a == b`` is whatever ``a.__eq__(b)`` returned (a str, a list,
0, None), the reflected method answers when the first returns
NotImplemented or when the right operand is a proper subclass overriding
it, ``==``/``!=`` fall back to identity and orderings raise TypeError when
every method returns NotImplemented, and only a boolean context (``if``,
``while``, ``assert``, ``not``, ``and``/``or`` tests) takes the result's
truth. ``!=`` calls ``__ne__``, which by default inverts ``__eq__``.

Type inference types a rich comparison dynamic when an operand may select
a user method; py_obj_richcompare returns the method's result in value
contexts, and tests keep the truth predicate.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest


SOURCE = '''class V:
    def __init__(self, tag):
        self.tag = tag

    def __eq__(self, other):
        return "eq-result"

    def __lt__(self, other):
        return [1, 2]

    def __le__(self, other):
        return 0

    def __gt__(self, other):
        return NotImplemented

    def __ge__(self, other):
        return None


class Plain:
    pass


class OnlyEq:
    def __eq__(self, other):
        return isinstance(other, OnlyEq)


class Ne:
    def __eq__(self, other):
        return True

    def __ne__(self, other):
        return "ne-result"


class Never:
    def __eq__(self, other):
        return NotImplemented

    def __lt__(self, other):
        return NotImplemented


class Base:
    def __eq__(self, other):
        return "base"


class Derived(Base):
    def __eq__(self, other):
        return "derived"


class Falsy:
    def __bool__(self):
        return False


class ReturnsFalsy:
    def __eq__(self, other):
        return Falsy()


class Raising:
    def __lt__(self, other):
        raise ValueError("no order")


class Typed:
    def __init__(self, n: int) -> None:
        self.n = n

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Typed) and self.n == other.n


def show(label, fn):
    try:
        print(label, repr(fn()))
    except Exception as error:
        print(label, type(error).__name__, error)


def compare_dyn(a, b):
    return a == b


def main() -> None:
    a = V(1)
    b = V(2)
    r = a == b
    s = a < b
    print(repr(r), repr(s), repr(a != b), repr(a <= b), repr(a >= b))
    show("gt reflected", lambda: a > b)
    show("int vs V", lambda: 3 == a)
    show("V vs int lt", lambda: a < 3)
    show("int lt V", lambda: 3 < a)
    print(repr(Plain() == Plain()), repr(Plain() != Plain()))
    p = Plain()
    print(repr(p == p), repr(p != p))
    show("plain order", lambda: Plain() < Plain())
    print(repr(OnlyEq() == OnlyEq()), repr(OnlyEq() != OnlyEq()), repr(OnlyEq() != 3))
    print(repr(Ne() == Ne()), repr(Ne() != Ne()))
    n = Never()
    print(repr(n == n), repr(n == Never()), repr(n != Never()))
    show("never order", lambda: n < Never())
    print(repr(Base() == Derived()), repr(Derived() == Base()), repr(Base() == Base()))
    falsy = ReturnsFalsy() == 1
    print(type(falsy).__name__)
    if ReturnsFalsy() == 1:
        print("truthy branch")
    else:
        print("falsy branch")
    print("not", not (ReturnsFalsy() == 1), not (a == b))
    show("raising", lambda: Raising() < 1)
    chained = a < b < a
    print(repr(chained))
    print(repr(1 < 2 < 3), repr(1 < 3 < 2))
    values = [a == b, a < b, Plain() == 1, 1 == 1, "x" == "y"]
    print(values)
    print([x == y for x, y in [(a, b), (1, 1), ("p", "q")]])
    print(compare_dyn(a, b), compare_dyn(1, 1), compare_dyn([1], [1]))
    print(repr(Typed(1) == Typed(1)), repr(Typed(1) != Typed(2)), repr(Typed(1) == 1))
    either = (a == b) or 5
    both = (a < b) and "after"
    print(repr(either), repr(both))
    total = 0
    for index in range(10):
        if index == 3 or index > 7:
            total += index
    print(total)
    flag = (a == b) if total else None
    print(repr(flag))
    assert a == b
    while a < b:
        print("loop once")
        break


main()
'''

EXPECTED = ''''eq-result' [1, 2] False 0 None
gt reflected [1, 2]
int vs V 'eq-result'
V vs int lt [1, 2]
int lt V TypeError '<' not supported between instances of 'int' and 'V'
False True
True False
plain order TypeError '<' not supported between instances of 'Plain' and 'Plain'
True False True
True 'ne-result'
True False True
never order TypeError '<' not supported between instances of 'Never' and 'Never'
'derived' 'derived' 'base'
Falsy
falsy branch
not True False
raising ValueError no order
[1, 2]
True False
['eq-result', [1, 2], False, True, False]
['eq-result', True, False]
eq-result True True
True True False
'eq-result' 'after'
20
'eq-result'
loop once
'''


def test_reference_output_matches_cpython(tmp_path):
    source = tmp_path / "rich_comparison_values.py"
    source.write_text(SOURCE, encoding="utf-8")
    result = subprocess.run(
        [sys.executable, str(source)], cwd=tmp_path,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result


@pytest.mark.integration
def test_rich_comparison_values_native(tmp_path, monkeypatch, pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_NO_AUTO_PCC1", "1")
    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source = tmp_path / "rich_comparison_values.py"
    binary = tmp_path / "rich_comparison_values"
    source.write_text(SOURCE, encoding="utf-8")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on")
    environment = dict(os.environ)
    environment.pop("LC_ALL", None)
    result = subprocess.run(
        [str(binary)], cwd=tmp_path, env=environment,
        capture_output=True, text=True, timeout=60,
    )
    assert (result.returncode, result.stdout, result.stderr) == (0, EXPECTED, ""), result
