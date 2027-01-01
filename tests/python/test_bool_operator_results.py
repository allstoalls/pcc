"""+, int(), abs() and __new__ of a bool: the int they make, and the one bool."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

SOURCE = r'''
def untyped(x):
    return int(x), +x, abs(x), x.__pos__(), x.__abs__(), x.__int__(), x.__index__(), x.conjugate()


def typed(x: bool):
    return int(x), +x, abs(x), -x, +x + 1, abs(x) * 3


def made(x):
    y = bool(x)
    return int(y), +y, abs(y), [+y, abs(y)]


def of_int(x: int):
    return +x, abs(x), int(x)


def taken(values):
    kept = []
    for b in values:
        kept.append(+b)
        kept.append(abs(b))
        kept.append(int(b))
    return kept


for b in [True, False]:
    print(int(b), +b, abs(b), [type(x).__name__ for x in (int(b), +b, abs(b), -b)])
    for f in (untyped, typed, made, of_int):
        answer = f(b)
        print(f.__name__, answer, [x is b for x in answer])
    print([*map(int, [b])], [*map(abs, [b])], sum([b]), +(b or b), abs(b and b))
print(+True, abs(True), int(True), taken([True, False, True]), [+(1 < 2)], f"{+True} {abs(False)}")
print(of_int(-5), of_int(1 << 70), of_int(-(1 << 70)))


class Number(int):
    def __pos__(self):
        return "plus"


print(+Number(3), type(abs(Number(-3))).__name__, type(int(Number(3))).__name__)


def show(name, make):
    try:
        made = make()
    except Exception as error:
        print(name, type(error).__name__, error)
    else:
        print(name, type(made).__name__, made, made is True, made is False)


class Small(int):
    pass


new = bool.__new__
number = int.__new__
show("none", lambda: bool.__new__(bool))
show("one", lambda: bool.__new__(bool, 1))
show("empty", lambda: new(bool, []))
show("text", lambda: new(bool, "x"))
show("two", lambda: new(bool, 1, 2))
show("named", lambda: new(bool, x=1))
show("int", lambda: bool.__new__(int, 1))
show("no type", lambda: new(5))
show("int of bool", lambda: int.__new__(bool, 0))
show("int of int", lambda: number(int, True))
show("int of str", lambda: number(str, 0))
show("int of a subclass", lambda: number(Small, 7))
print(bool.__new__ is bool.__new__, "__new__" in bool.__dict__, bool.__new__.__self__ is bool, new.__qualname__)
'''


def test_operators_of_a_bool_answer_as_in_cpython(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, SOURCE)
