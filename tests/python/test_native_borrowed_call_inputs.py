"""Calls and operations that borrow their inputs agree with CPython.

A compiled call lends its argument words and the callee's closure cells for the
whole call, a call without arguments passes no tuple, and a binary operation
reads an unchanged parameter in place. The first program drops the other owners
of those values while they are lent. The second frees instances through the
cycle collector, whose disposal skips records it can prove empty.
"""
import subprocess
import sys

import pytest

from pcc.frontends.python.pipeline import compile_python

CALL_PROGRAM = r'''
import functools
import gc
import weakref

LOG = []


class Token:
    def __init__(self, name):
        self.name = name

    def __del__(self):
        LOG.append("del " + self.name)

    def __add__(self, other):
        return self.name + "+" + str(getattr(other, "name", other))

    def __radd__(self, other):
        return str(other) + "+r" + self.name

    def __iadd__(self, other):
        LOG.append("iadd")
        self.name += "." + str(getattr(other, "name", other))
        return self


def show(label, call):
    try:
        print(label, call())
    except Exception as error:
        print(label, type(error).__name__, error)


HOLDER = {}


def suicidal(token):
    def body(extra=None):
        # The only other owner of this function goes while it runs.
        HOLDER.clear()
        gc.collect()
        inner = [Token("junk") for _ in range(3)]
        del inner
        return token.name, extra
    return body


def counter(start):
    total = start

    def step():
        nonlocal total
        total += 1
        return total

    def add(value):
        nonlocal total
        total = total + value
        return total

    def read():
        return total

    def drop():
        nonlocal total
        del total

    return step, add, read, drop


def replaced(token):
    def body():
        nonlocal token
        first = token
        token = Token("second")
        name = first.name
        del first
        return name + token.name
    return body


def plain():
    return "plain"


def defaults(a=1, *rest, key="k", **more):
    return a, rest, key, more


def star(*rest):
    return rest


def needs(value):
    return value


def generator():
    yield 1
    yield 2


class Made:
    count = 0

    def __init__(self):
        Made.count += 1

    def __call__(self):
        return "called"

    def method(self):
        return "method"

    @classmethod
    def by_class(cls):
        return cls.__name__

    @staticmethod
    def static():
        return "static"


def invoke(function):
    return function()


def callables():
    made = Made()
    values = [plain, defaults, star, needs, generator, Made, made, made.method,
              Made.by_class, Made.static, lambda: "lambda", functools.partial(needs, 3),
              dict, list, int, str, 7, None, functools.partial(defaults, key=2)]
    for index, value in enumerate(values):
        def attempt():
            result = invoke(value)
            if isinstance(result, Made):
                return "made", Made.count
            if index == 4:
                return list(result)
            return result
        show(index, attempt)


def operands(x, y):
    return x + y, y + x, x + "lit", "lit" + x, (lambda: x + y)()


def walrus(x):
    return x + (x := 5), x


def rebound(x, y):
    x = x + y
    return x, x + y, y + x


def inplace(x, y):
    before = x
    x += y
    return x is before, x


def text(x, y):
    before = x
    x += y
    x += y
    return before, x


def failing(token):
    def body():
        raise ValueError(token.name)
    return body


def main():
    HOLDER["f"] = suicidal(Token("held"))
    print(HOLDER["f"](), LOG)
    LOG.clear()
    HOLDER["f"] = suicidal(Token("held2"))
    print(HOLDER["f"](Token("argument").name), LOG)
    LOG.clear()
    step, add, read, drop = counter(10)
    print(step(), step(), add(5), add(2 ** 70), read())
    drop()
    show("unbound", read)
    show("unbound step", step)
    print(replaced(Token("first"))(), sorted(LOG))
    LOG.clear()
    callables()
    left, right = Token("l"), Token("r")
    print(operands("a", "b"), operands(1.5, 2) if False else None)
    show("tokens", lambda: (left + right, left + 1, 1 + left))
    print(walrus(2), walrus(2 ** 80), rebound(1, 2), rebound("a", "b"), rebound([1], [2]))
    print(inplace([1], [2]), inplace((1,), (2,)), inplace(1, 2))
    print(inplace(left, right)[0], left.name, LOG)
    LOG.clear()
    print(text("a" * 20, "b"), text("", ""))
    show("failing", failing(Token("fail")))
    gc.collect()
    print(LOG)
    LOG.clear()
    reference = weakref.ref(replaced(Token("gone")))
    gc.collect()
    print(reference() is None, LOG)
    before = len(gc.get_objects())
    for _ in range(300):
        step, add, read, drop = counter(0)
        for _ in range(5):
            step()
            add(1)
    print(read(), len(gc.get_objects()) - before < 100)


main()
'''

COLLECT_PROGRAM = r'''
import gc
import weakref

EVENTS = []


class Plain:
    def __init__(self, name):
        self.name = name
        self.link = None


class Slotted:
    __slots__ = ("name", "link", "__weakref__")

    def __init__(self, name):
        self.name = name
        self.link = None


class Finalized(Plain):
    def __del__(self):
        EVENTS.append(self.name)


class Text(str):
    pass


class Listed(list):
    pass


def ring(kind, size, shared):
    items = [kind("n" + str(index)) for index in range(size)]
    for index, item in enumerate(items):
        item.link = [items[index - 1], shared, {"next": items[(index + 1) % size]}]
    return weakref.ref(items[0])


def subclasses(shared):
    text, listed = Text("text"), Listed([1, shared])
    text.link = listed
    listed.append(text)
    listed.extra = Plain("extra")
    listed.extra.link = listed
    return weakref.ref(listed)


def rounds(shared):
    references = []
    for index in range(40):
        for kind in (Plain, Slotted, Finalized):
            references.append(ring(kind, 5 + index % 7, shared))
        references.append(subclasses(shared))
    return references


def main():
    shared = Plain("shared")
    for used_identity in (False, True):
        references = rounds(shared)
        if used_identity:
            # id() may give an object an identity record its free must drop.
            print(len({id(reference()) for reference in references if reference() is not None}) > 0)
        gc.collect()
        print(sum(reference() is not None for reference in references), len(EVENTS), len(set(EVENTS)))
        EVENTS.clear()
    print(shared.name, shared.link, len(gc.garbage))
    # Freed storage is handed out again: new objects hold what they were given.
    live = [Plain(str(index)) for index in range(20000)]
    big = ["x" * size for size in (10, 1000, 100000, 3000000)]
    for _ in range(20):
        big = [value + "y" for value in big]
    print(all(item.name == str(index) and item.link is None for index, item in enumerate(live)))
    print([len(value) for value in big], [value[-1] for value in big])
    numbers = [index * 1.5 for index in range(10000)] + [2 ** 70 + index for index in range(10000)]
    numbers = [number + 1 for number in numbers]
    print(sum(numbers[:10000]), sum(numbers[10000:]) % 1000003)


main()
'''


@pytest.mark.integration
@pytest.mark.parametrize("name,program", [("calls", CALL_PROGRAM), ("collect", COLLECT_PROGRAM)])
def test_compiled_program_matches_cpython(tmp_path, name, program):
    source = tmp_path / (name + ".py")
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=120)
    assert expected.returncode == 0, expected.stderr
    binary = tmp_path / name
    compile_python(str(source), str(binary))
    actual = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120)
    assert actual.returncode == 0, actual.stderr
    assert actual.stdout == expected.stdout
