"""A class made in a function and a module variable of the same name are
separate objects, compared with CPython."""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

PROGRAMS = {
    "names": r'''
# a class in a function shares its name with other bindings of the module
from collections import OrderedDict as Made


def local(k):
    class Pair:
        word = k

        def total(self):
            return k
    return Pair


def shadow():
    class list:
        kind = "own"

    class Made:
        kind = "made"

    class later:
        kind = "local later"
    return list, Made, later


def reads():
    return Pair.__name__, Pair.word, later.kind


if True:
    Pair = local(5)
for later in [local("x")]:
    later.kind = "loop"
print(Pair.word, Pair().total(), Pair.__name__, Pair.__qualname__, Pair.__mro__, Pair.__dict__["word"])
print(reads())
own, made, inner = shadow()
print(own.kind, own.__name__, list((1, 2)), made.kind, made.__qualname__, Made(a=1), inner.kind, inner.__name__)
Other = local(6)
print(Other.word, Pair.word, Other is Pair, isinstance(Other(), Pair), isinstance(Pair(), Pair))


class Base(local(7)):
    pass


print(Base.word, Base.__mro__[1].__name__, issubclass(Base, Pair))
''',
    "no_class": r'''
def local(k):
    class Pair:
        word = k
    return [Pair, k]


Pair = local(5)
print(Pair[1], Pair.count(5), len(Pair))
try:
    print(Pair.__name__)
except AttributeError as error:
    print(error)
''',
    "import": r'''
from collections import OrderedDict as Made


def shadow():
    class Made:
        kind = "made"
    return Made


print(shadow().kind, Made(a=1), Made.__name__)
''',
    "outside": r'''
import sys


def local():
    class Pair:
        kind = "own"

        def again(self):
            return Pair.kind
    return Pair


def read():
    try:
        return Pair
    except NameError as error:
        return str(error)


print(read(), local().kind, local()().again(), local().__qualname__)
print(read())
sys.modules["__main__"].__dict__.update({"Pair": 2})
print(read(), Pair, [Pair for _ in range(1)], (lambda: Pair)(), local().kind)
''',
    "builtin": r'''
def shadow():
    class list:
        kind = "own"
    return list


print(shadow().kind, list((1, 2)), list.__name__, shadow().__name__)
''',
}


@pytest.mark.integration
@pytest.mark.parametrize("name", tuple(PROGRAMS))
def test_module_variable_of_a_local_class_name_matches_cpython(tmp_path, threaded_pcc_runtime_archive, name):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAMS[name])
