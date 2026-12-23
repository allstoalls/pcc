"""A call of a class value gives what CPython gives, whatever the class is.

The runtime remembers, per class, that a call only allocates an instance and
runs a compiled ``__init__``, and then does just that. Every other class takes
the general call, and any write to a class forgets what was remembered.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.python.pcc1_gate import repo_root


PROGRAM = '''import abc
import weakref


class Plain:
    made = 0

    def __init__(self, a, b=2, *rest, c=3, **more):
        self.values = a, b, rest, c, sorted(more.items())


class Exact:
    def __init__(self, a, b):
        self.values = b, a


class Child(Exact):
    pass


class Own(Child):
    def __init__(self, a, b):
        super().__init__(b, a)
        self.extra = a


class Silent:
    pass


class Fails:
    def __init__(self, held):
        self.held = held
        raise ValueError("no")


class Returns:
    def __init__(self, value):
        self.value = value
        return value


class Singleton:
    only = None

    def __new__(cls, *args):
        if cls.only is None:
            cls.only = super().__new__(cls)
        return cls.only

    def __init__(self, *args):
        self.seen = getattr(self, "seen", 0) + 1


class Elsewhere:
    def __new__(cls, a):
        return ["other", a]

    def __init__(self, a):
        print("not reached")


class Counting(type):
    calls = 0

    def __call__(cls, *args, **kwargs):
        Counting.calls += 1
        made = super().__call__(*args, **kwargs)
        return "meta", made.a


class Counted(metaclass=Counting):
    def __init__(self, a):
        self.a = a


class Bare(type):
    def helper(cls, n):
        return cls.__name__, n


class HasMeta(metaclass=Bare):
    def __init__(self, a):
        self.a = a


class Shape(abc.ABC):
    def __init__(self, n):
        self.n = n

    @abc.abstractmethod
    def area(self):
        ...


class Square(Shape):
    def area(self):
        return self.n * self.n


class Number(int):
    def __init__(self, value):
        self.twice = value * 2


class Text(str):
    def __init__(self, value):
        self.size = len(value)


class Pair(tuple):
    def __init__(self, items):
        self.size = len(items)


class Items(list):
    def __init__(self, items):
        super().__init__(items)
        self.size = len(items)


class Table(dict):
    def __init__(self, items):
        super().__init__(items)
        self.size = len(items)


class Trouble(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class Callable:
    def __call__(self, instance_free):
        return None


def attempt(work, *args, **kwargs):
    try:
        return work(*args, **kwargs)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def show(cls, *args, **kwargs):
    made = attempt(cls, *args, **kwargs)
    return type(made) is cls, getattr(made, "values", made if isinstance(made, (str, list, tuple)) else None)


def arguments():
    for _ in range(2):
        print(show(Plain, 1), show(Plain, 1, 5), show(Plain, 1, 5, 6, 7), show(Plain, a=1, c=9, z=0, y=1))
        print(show(Exact, 1, 2), show(Child, 1, 2), show(Own, 1, 2), show(Exact, b=1, a=2))
        print(show(Exact, 1), show(Exact, 1, 2, 3), show(Exact, 1, 2, c=3), show(Exact, 1, a=2))
        print(show(Exact, *[1, 2]), show(Exact, *(1,), **{"b": 4}), show(Plain))
        print(type(attempt(Silent)).__name__, attempt(Silent, 1), attempt(Silent, a=1))


def returned(cls):
    print(type(cls(None)) is cls, attempt(cls, 3), attempt(cls, "x"), attempt(cls, value=1.5))


def replaced(cls):
    kept = Exact.__init__
    print(cls(1, 2).values)
    Exact.__init__ = lambda self, a, b: setattr(self, "values", ("lambda", a, b))
    print(cls(1, 2).values)

    def other(self, a):
        self.values = "one", a

    Exact.__init__ = other
    print(cls(1).values, attempt(cls, 1, 2))
    del Exact.__init__
    print(attempt(cls, 1, 2), type(cls()).__name__)
    Exact.__init__ = kept
    print(cls(3, 4).values)


def given_new(cls):
    print(cls(5, 6).values)
    Exact.__new__ = lambda klass, *args: ("new", args)
    print(cls(5, 6))


def special():
    for cls in (Singleton, Singleton, Elsewhere, Counted, HasMeta, Square, Number, Text, Pair, Items, Table, Trouble):
        if cls is Singleton:
            one, two = cls(), cls(1)
            print(one is two, one.seen)
        elif cls is Trouble:
            made = cls(4, "text")
            print(made.code, made.args, str(made))
        elif cls in (Pair, Items):
            made = cls([1, 2, 3])
            print(type(made) is cls, len(made), made.size)
        elif cls is Table:
            made = cls({"a": 1})
            print(type(made) is cls, made["a"], made.size)
        elif cls is Text:
            made = cls("abc")
            print(type(made) is cls, made + "d", made.size)
        elif cls is Number:
            made = cls(21)
            print(type(made) is cls, made + 1, made.twice)
        elif cls is Square:
            print(cls(3).area(), attempt(Shape, 3).startswith("TypeError: Can't instantiate abstract class Shape"))
        elif cls is HasMeta:
            print(cls(3).a, cls.helper(4), HasMeta.helper(5), Bare.helper(HasMeta, 6))
        else:
            print(cls(3))
    print(Counting.calls)


def owners():
    held = Silent()
    dropped = weakref.ref(held)
    for _ in range(50):
        attempt(Fails, held)
        Plain(held)
        Exact(held, b=held)
        attempt(Exact, held)
        attempt(Exact, held, held, held)
    print(dropped() is held)
    del held
    print(dropped() is None)


arguments()
returned(Returns)
replaced(Child)
replaced(Exact)
special()
owners()
arguments()
given_new(Child)
'''


@pytest.mark.integration
def test_class_calls_native(tmp_path: Path) -> None:
    reference = subprocess.run([sys.executable, "-c", PROGRAM], text=True,
                               capture_output=True, timeout=60)
    assert (reference.returncode, reference.stderr) == (0, "")
    source = tmp_path / "calls.py"
    source.write_text(PROGRAM, encoding="utf-8")
    executable = tmp_path / "calls"
    env = os.environ.copy()
    env.pop("LC_ALL", None)
    env.pop("PCC_WITH_THREADS", None)
    build = subprocess.run(
        ["uv", "run", "pcc", "--backend", "self", str(source), "-o", str(executable)],
        cwd=repo_root(), text=True, capture_output=True, timeout=900, env=env,
    )
    assert build.returncode == 0, build.stderr[-4000:]
    run = subprocess.run([str(executable)], text=True, capture_output=True,
                         timeout=120, env={**env, "PCC_GC_BACKEND": "0"})
    assert run.returncode == 0, run.stderr[-2000:]
    assert run.stdout == reference.stdout
