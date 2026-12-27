"""A place of a program that names an attribute keeps what it found out about the class, and gives what CPython gives after any change.

Language Reference, 3.3.2 (Customizing attribute access) and 3.3.2.4 (Invoking
descriptors). Each function below has one place for its name and meets there
objects of several classes, classes that change, instances with a value of
their own and objects that are no instances.
"""

from __future__ import annotations

import subprocess
import sys

from pcc.frontends.python.pipeline import compile_python

PROGRAM = '''
import sys
import threading


class Point:
    def __init__(self, x):
        self.x = x

    def name(self):
        return "point"


class Other:
    def __init__(self, y):
        self.y = y
        self.x = -y

    def name(self):
        return "other"


class Late(Point):
    pass


class Slots:
    __slots__ = ("x",)

    def __init__(self, x):
        self.x = x

    def name(self):
        return "slots"


class Hidden:
    """A value of the class where the others have a field."""

    x = "of the class"
    name = staticmethod(lambda: "hidden")


def read(o):
    return o.x


def call(o):
    return o.name()


def take(o):
    return o.name


def put(o, value):
    o.x = value


def tried(f, *args):
    try:
        return f(*args)
    except Exception as error:
        return type(error).__name__ + ": " + str(error)


def show(*values):
    print(*[value if isinstance(value, (str, int)) else type(value).__name__ for value in values])


things = [Point(1), Other(2), Late(3), Slots(4), Hidden(), 5, None, "text", (Point, 1), [1], {}, Point, Hidden, sys]
for thing in things:
    for _ in range(3):
        show(tried(read, thing), tried(call, thing), type(tried(take, thing)).__name__)

# One place, one class: again and again, and an unbound field in between.
p = Point(10)
for i in range(4):
    put(p, i)
    show(read(p), call(p))
del p.x
show(tried(read, p))
put(p, "back")
show(read(p))

# The class changes under the place.
q = Late(20)
show(read(q), call(q))
Late.name = lambda self: "late"
show(call(q))
Late.x = property(lambda self: "property", lambda self, value: print("set", value))
show(read(q))
put(q, 21)
del Late.x
show(read(q))
Point.name = lambda self: "new " + str(read(self))
show(call(p), call(q))
del Late.name
show(call(q))
Late.__getattribute__ = lambda self, name: "hook " + name
show(read(q), tried(call, q))
del Late.__getattribute__
show(read(q), call(q))
Point.__setattr__ = lambda self, name, value: object.__setattr__(self, name, ("kept", value)[1])
put(p, 30)
show(read(p))
Point.__setattr__ = lambda self, name, value: print("refused", name)
put(p, 31)
del Point.__setattr__
put(p, 32)
show(read(p))

# An instance with an attribute that hides the method, and the class of an instance changes.
r = Point(40)
show(call(r))
r.name = lambda: "own"
show(call(r))
del r.name
show(call(r))
r.__class__ = Late
Late.name = lambda self: "late again"
show(call(r), read(r))
r.__dict__["x"] = "by its dict"
show(read(r))
put(r, 41)
show(read(r), r.__dict__["x"])

# A class made while the place has the record of one that is gone.
for i in range(30):
    made = type("Made%d" % i, (), {"x": i, "name": lambda self, i=i: "made %d" % i})
    one = made()
    show(read(one), call(one), call(one))
    if i % 3 == 0:
        one.x = -i
        show(read(one))

# The references that a read, a call and a store take and give back.
value = object()
holder = Point(value)
counts = []
for i in range(3):
    counts.append(sys.getrefcount(value))
    for _ in range(50):
        read(holder)
        put(holder, value)
        call(holder)
show(counts[2] - counts[1], sys.getrefcount(Point.name) < 10)


# Two threads at the same places.
def work(numbers):
    mine, theirs = Point(0), Other(0)
    for i in range(300):
        put(mine, i)
        put(theirs, -i)
        numbers.append(read(mine) + read(theirs) + len(call(theirs)))


results = [[], []]
threads = [threading.Thread(target=work, args=(numbers,)) for numbers in results]
for thread in threads:
    thread.start()
for thread in threads:
    thread.join()
show(*[sum(numbers) for numbers in results], *[len(numbers) for numbers in results])
show(read(Point(50)), call(Other(1)))
'''


def test_a_place_gives_what_cpython_gives(tmp_path):
    source = tmp_path / "program.py"
    source.write_text(PROGRAM, "utf-8")
    program = tmp_path / "program"
    compile_python(str(source), str(program), backend="self")
    ours = subprocess.run([str(program)], capture_output=True, text=True, timeout=60)
    theirs = subprocess.run([sys.executable, "-I", str(source)], capture_output=True, text=True, timeout=60)
    assert theirs.returncode == 0, theirs.stderr
    assert (ours.returncode, ours.stdout, ours.stderr) == (0, theirs.stdout, "")
