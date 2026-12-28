"""``getattr(o, "field", default)`` on a field that nobody set, repeated.

After the first miss the default comes from the record of the class. Every
store, deletion and change of the class that can give the name a value has to
be seen by the next one, as in CPython.
"""

from __future__ import annotations

import contextlib
import io
import subprocess

from pcc.frontends.python.pipeline import compile_python

PROGRAM = '''
class Node:
    def __init__(self, set_it):
        self.first = 1
        if set_it:
            self.late = "late"

    def fill(self, value):
        self.late = value


class Child(Node):
    pass


class Hook(Node):
    def __getattr__(self, name):
        if name == "late" and self.first > 1:
            return "hook"
        raise AttributeError(name)


class Slotted:
    __slots__ = ("late", "first")


def read(o):
    """One place, asked often enough to answer from the record."""
    return [getattr(o, "late", default) for default in (None, 0, "x", None)]


def seen(o):
    return hasattr(o, "late"), getattr(o, "late", 5)


for make in (Node, Child, Hook):
    print(make.__name__, read(make(False)), seen(make(False)), read(make(True)), seen(make(True)))
    empty = make(False)
    print(read(empty), read(empty))
    empty.fill(None)
    print(read(empty), seen(empty))
    empty.fill([1])
    print(read(empty))
    del empty.late
    print(read(empty), seen(empty))
    empty.__dict__["late"] = "by dict"
    print(read(empty), seen(empty), sorted(empty.__dict__))
    del empty.__dict__["late"]
    print(read(empty), empty.__dict__)
    other = make(False)
    print(other.__dict__, read(other))
    setattr(other, "late", 2.5)
    print(read(other), other.__dict__)
    try:
        print(make(False).late)
    except AttributeError as error:
        print(type(error).__name__, error)

hook = Hook(False)
print(read(hook))
hook.first = 2
print(read(hook), seen(hook))
hook.first = 1
print(read(hook))

node, child = Node(False), Child(False)
print(read(node), read(child))
Child.late = "of Child"
print(read(node), read(child), seen(child))
Node.late = property(lambda self: "property of Node")
print(read(node), read(child))
del Child.late
print(read(node), read(child))
del Node.late
print(read(node), read(child))
Node.__getattr__ = lambda self, name: "added " + name
print(read(node), read(child))
del Node.__getattr__
print(read(node), read(child))
Node.__getattribute__ = lambda self, name: "all " + name
print(read(node), read(child))
del Node.__getattribute__
print(read(node), read(child))

slotted = Slotted()
print(read(slotted), read(slotted))
slotted.late = 1
print(read(slotted))
del slotted.late
print(read(slotted), seen(slotted))


class Failing(Node):
    @property
    def late(self):
        raise AttributeError("no late")

    @late.setter
    def late(self, value):
        pass


print(read(Failing(False)), read(Failing(True)))


class Base:
    late = "class"

    def __init__(self):
        if self.late == 3:
            self.late = 4


print(read(Base()), read(Base()))
del Base.late
print(read(Base.__new__(Base)))
'''


def test_an_empty_field_gives_the_default_as_in_cpython(tmp_path, pcc_runtime_archive):
    source, binary = tmp_path / "empty_field.py", tmp_path / "empty_field"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = io.StringIO()
    with contextlib.redirect_stdout(expected):
        exec(compile(PROGRAM, str(source), "exec"), {"__name__": "__main__"})  # noqa: S102
    compile_python(str(source), str(binary), runtime_archive=pcc_runtime_archive)
    ran = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr
    assert ran.stdout.splitlines() == expected.getvalue().splitlines()
