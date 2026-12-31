"""Names of comprehensions, and globals that loops bind, as in CPython.

At module scope a comprehension took the global with the name of its target as
its own slot and left it empty. In a function a loop over a name declared
global bound a local slot, and a global that only an unpacking, a loop or a
with statement binds had no storage at all. Neither had one that an unpacking
binds inside a block of the module.
"""
import os
import subprocess
import sys

import pytest


COMPREHENSIONS_PROGRAM = r'''
from os import path


def show(*values):
    print(*values)


x = 99
show([x for x in "ab"], x)
show([x for x in range(3)], x)
show({x: 1 for x in range(3)}, x)
show([x for x, _ in ((1, 2), (3, 4))], x)
show({k: x for k, x in {"a": 1}.items()}, x)
show([(x, i) for i, x in enumerate("ab")], x)
show([(x, i) for i, x in zip("ab", "cd")], x)
show(sum(x for x in range(4)), x)
show(any(x for x in range(4)), x)
show([[x for x in range(y)] for y in range(3)], x)
show([y for x in range(2) for y in range(x)], x)
show([x for x in [1.5, 2.5] if x > 2], x)
one, two = 1, "b"
show([one for one in "ab"], one)
show([one for one in range(3)], one)
show([one for one, _ in ((1, 2), (3, 4))], one)
show([(one, two) for one, two in zip("ab", "cd")], one, two)
show(sum(one for one in range(4)), one)
show([two for two in range(4)], two)
show([[two for two in range(y)] for y in range(3)], two)
for item in range(3):
    pass
show([item for item in "ab"], item)
show([item for item in range(9)], item)
for left, right in ((1, 2), (3, 4)):
    show([left for left in "ab"], left, [right for right in range(left)], right)
with open("/dev/null") as f:
    show([f for f in "ab"], type(f).__name__)
import sys
show([sys for sys in "ab"], sys.__name__)
import os.path as place
show([place for place in "ab"], place.sep)
show([path for path in "ab"], path.sep)
try:
    raise ValueError(1)
except ValueError as error:
    show([error for error in "ab"], error)


class C:
    pass


def g():
    return 7


show([C for C in "ab"], C.__name__, [g for g in "ab"], g())
if (walrus := 5):
    show([walrus for walrus in "ab"], walrus)
x += 1
show([x for x in "ab"], x)
first = second = [1]
show([first for first in "ab"], first, second)
one = two = None


def change():
    global one, count
    one, count = "set", 0
    show([one for one in "ab"], one, [count for count in "ab"], count)
    for count in range(3):
        show([count for count in "ab"], count)


change()
show(one, count, [count for count in "xy"], count, [one for one in range(2)], one)
*many, last = 1, 2, 3
show([many for many in "ab"], many, [last for last in "ab"], last)
late = [late for late in "ab"]
show(late, [late for late in late])
del late
late = 5
show([late for late in "ab"], late)
annotated: int = 6
show([annotated for annotated in "ab"], annotated)
'''

GLOBALS_PROGRAM = r'''
def show(*values):
    print(*values)


def look():
    print("sees", sorted((name, repr(value)) for name, value in globals().items() if name in names))


names = {"count", "left", "right", "other", "handle", "error", "tail", "module", "last", "steps", "inner"}


def ranges():
    global count
    for count in range(3):
        show(count, [count for count in "ab"], count)
        look()
        if count == 1:
            break
    for count in ():
        show("never")
    show(count)


def pairs():
    global left, right
    for left, right in ((1, "a"), (2, "b")):
        look()
    for left in [1.5, 2.5]:
        show(left + 1)
    else:
        show("done", left)
    for left, (right, _) in enumerate(["xy", "zw"]):
        look()
    for left, right in {"k": 1, "l": 2}.items():
        show(left, right)
    for left, right in zip("ab", (3, 4)):
        show(left, right)
    look()


def strings():
    global other
    for other in "abc":
        if other == "b":
            continue
        look()
    for other in {"key": 1}:
        show(other)
    for other in (i * i for i in range(4)):
        other += 1
    show(other)
    for other in range(5, 0, -2):
        for other in range(other):
            pass
        show(other)


def handles():
    global handle
    with open("/dev/null") as handle:
        show(type(handle).__name__, handle.closed)
        show(type(globals()["handle"]).__name__)
    show(handle.closed)


def errors():
    global error
    error = "before"
    try:
        raise ValueError(3)
    except ValueError as error:
        show(repr(error), repr(globals()["error"]))
    show("error" in globals())


def stars():
    global tail, last
    for last, *tail in ((1, 2, 3), (4, 5)):
        look()
    [last, *tail] = "xyz"
    look()


def steps_of():
    global steps
    for steps in range(3):
        yield steps
        steps += 10
        yield steps
    yield "end", steps


def imports():
    global module
    import sys as module
    show(module.__name__)
    for module in ["name"]:
        show(module)


class Holder:
    global inner
    for inner in range(3):
        pass
    kept = [inner for inner in "ab"], inner


ranges()
look()
pairs()
strings()
look()
handles()
errors()
stars()
show(list(steps_of()), steps)
imports()
show(Holder.kept, inner, hasattr(Holder, "inner"))
del handle
del module
look()
for count in range(2):
    look()
    show([count for count in "xy"], count)
look()
'''

# An unpacking inside a block of the module binds what a function reads.
BLOCKS_PROGRAM = r'''
import contextlib


def pair():
    yield 1, [2, 3]


if pair:
    pair = contextlib.contextmanager(pair)
    first, (second, *third) = 1, (2, 3, 4)
    for sixth, (seventh, eighth) in ((1, (2, 3)),):
        [fourth, fifth] = [], 6
    try:
        ninth, tenth = 9, 10
        1 / 0
    except ZeroDivisionError as error:
        eleventh, twelfth = str(error), 12
    finally:
        thirteenth, fourteenth = 13, 14
    with pair() as (one, (two, three)):
        four, five = one, two
with pair() as (six, [*seven]):
    pass
while True:
    low, high = 1.5, "x"
    break
else:
    never, ever = 1, 2


def show():
    fourth.append(third)
    try:
        never
    except NameError as error:
        text = str(error)
    return (first, second, third, fourth, fifth, sixth, seventh, eighth, ninth, tenth, eleventh, twelfth,
            thirteenth, fourteenth, one, two, three, four, five, six, seven, low, high, text)


def add(n):
    global low, count
    low, extra = low + n, 1
    count, other = extra, low
    return low, high, other


print(show(), show()[3] is fourth)
print(add(3), add(4), low, high, count)
count = 0
total = 2.5
if low:
    low, (high, *rest) = "text", (2, 3, 4)
    count, total = count + 1, total
while count < 3:
    count, total = count + 1, total * 2


def read():
    return low, high, rest, count, total


print(read(), low, high, rest, count, total)


class Box:
    left, right = count, low

    def get(self):
        return self.left, self.right, high


print(Box().get(), Box.left)
del high
for ask in (read, lambda: good):
    try:
        ask()
    except NameError as error:
        print(error)
    try:
        good, bad = 1
    except TypeError as error:
        print(error)
for turn in range(2):
    left, right = [], {}

    def fill():
        left.append(turn)
        right[turn] = left
        return left, right

    print(fill(), fill(), (lambda: len(left))(), [left for _ in range(1)])
'''


@pytest.mark.parametrize("program", (COMPREHENSIONS_PROGRAM, GLOBALS_PROGRAM, BLOCKS_PROGRAM),
                         ids=("comprehensions", "globals", "blocks"))
def test_names_match_cpython(tmp_path, pcc_runtime_archive, program):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "names.py", tmp_path / "names.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}):
        native = subprocess.run([str(binary)], capture_output=True, timeout=60, env={**os.environ, **values})
        assert (native.returncode, native.stderr) == (0, b""), values
        assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines(), values
