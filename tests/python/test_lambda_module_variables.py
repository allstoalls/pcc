"""A lambda reads a variable of its module when it runs, as in CPython.

A loop, ``with``, ``except``, ``import`` or an unpacking binds a name of the
module like an assignment does. A lambda made before the name is bound again
has the new value: ``for i in range(3): made.append(lambda: i)`` gives 2 three
times.
"""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

LOOPS = r'''
for left, right in [([1], [2]), ([3], [4])]:
    pass
for change in (lambda: left.clear(), lambda: right.append(1)):
    left = [1, 2]
    right = [5, 6]
    change()
    print(left, right)

for left in [[1], [2]]:
    pass
show = lambda: left
left = [7]
print(show())

made = []
for i in range(3):
    made.append(lambda: i)
print([f() for f in made])
i = 10
print([f() for f in made])
[first, second] = [1, 2]
both = lambda: (first, second)
first = 3
print(both())
import math as numbers
root = lambda: numbers
numbers = 4
print(root())

made = []
for i in range(3):
    made.append(lambda: i)
print([f() for f in made])

for a, (b, c) in [(1, (2, 3)), (4, (5, 6))]:
    pass


def show():
    return a, b, c


print(show(), (lambda: (a, b, c))())

def outer():
    made = []
    for i in range(3):
        made.append(lambda: i)
    print([f() for f in made])
    i = 9
    print([f() for f in made])
    print([f() for f in [lambda: j for j in range(3)]])
outer()
print([f() for f in [lambda: j for j in range(3)]])
total = 0
add = lambda n: n + total
for total in (5, 6):
    print(add(1))
for total in range(2):
    print(add(1), sorted([3, 1, 2], key=lambda v: v * (1 if total else -1)))
print(list(map(lambda v: v + total, [1, 2])))
'''

OTHERS = r'''
left = [9]
show = lambda: left
for turn in range(2):
    left = [turn]
    print(show())
left = [7]
print(show())

for left in [[1], [2]]:
    pass


def show():
    return left


left = [7]
print(show())
for left in [[3], [4]]:
    print(show(), (lambda: left)())
with open("/dev/null") as handle:
    pass
peek = lambda: handle
handle = 5
print(peek())
try:
    raise ValueError(1)
except ValueError as error:
    kept = lambda: error
error = 6
print(kept())

import io
with io.StringIO("x") as handle:
    peek = lambda: handle.closed
print(peek())
handle = io.StringIO("y")
print(peek())
def look():
    return handle.closed
print(look())
try:
    raise ValueError(1)
except ValueError as error:
    kept = lambda: error
    print(kept())
try:
    print(kept())
except NameError as problem:
    print(problem)
'''.replace("/dev/null", os.devnull)

SCOPES = r'''
def rebind():
    global level
    level = 1
    show = lambda: level
    level = 2
    return show, lambda level: level, [lambda k=level: (k, level) for _ in range(1)][0]


shows = rebind()
print(shows[0](), shows[1](5), shows[2]())
level = 7
print(shows[0](), shows[2]())


class Table:
    size = 3
    grow = lambda self, by=size: (self.size + by, level)
    for step in range(2):
        last = lambda self: step


step = "module"
print(Table().grow(), Table().last(), Table.step)
for step in range(3):
    pass
print(Table().last())

for name, call in [("a", len), ("b", sum)]:
    apply = lambda value: (name, call(value))
    print(apply([1, 2]))
name, call = "c", max
print(apply([4, 9]))
del name
try:
    apply([1])
except NameError as problem:
    print(problem)

for count in range(1000000, 1000002):
    pass
bump = lambda: count + 1
count += 5
print(bump())
for ratio in (0.5, 1.5):
    pass
half = lambda: ratio * 2
ratio = "text"
print(half())
print(sorted("bca", key=lambda letter: (ratio, letter)))
nested = lambda: (lambda: ratio)
ratio = 8
print(nested()())
handlers = {}
for key in ("x", "y"):
    handlers[key] = lambda value, key=key: (key, value)
print([handlers[key](1) for key in handlers])
if (width := 4) > 3:
    wide = lambda: width
width = 5
print(wide())
'''


@pytest.mark.parametrize("program", (LOOPS, OTHERS, SCOPES), ids=("loops", "others", "scopes"))
def test_lambdas_read_module_variables_when_they_run(tmp_path, pcc_runtime_archive, program):
    from pcc.frontends.python.pipeline import compile_python

    source, binary = tmp_path / "variables.py", tmp_path / "variables.out"
    source.write_text(program, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, timeout=60)
    assert (expected.returncode, expected.stderr) == (0, b"")
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], capture_output=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, b"")
    assert native.stdout.decode().splitlines() == expected.stdout.decode().splitlines()
