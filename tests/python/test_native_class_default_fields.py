"""A store to a field whose name the class has too takes the record of the class, until that changes."""

import subprocess
import sys

PROGRAM = '''
class Plain:
    pass


class Data:
    def __get__(self, obj, kind=None):
        return ("got", obj is None)

    def __set__(self, obj, value):
        print("set", value)


class Named:
    def __get__(self, obj, kind=None):
        return "named"


class Holder:
    x = Plain()
    y = 1
    z = Named()

    def __init__(self):
        self.x = 1
        self.y = 2


class Child(Holder):
    y = 3


def put(holder, value):
    holder.x = value
    holder.y = value
    holder.z = value
    return holder.x, holder.y, holder.z


holder, child = Holder(), Child()
print(Holder.y, Child.y, holder.y, child.y)
for turn in range(3):
    print(put(holder, turn), put(child, -turn), Holder.y, Child.y)

# The attribute of the class becomes a descriptor when it gets another class,
Holder.__dict__["x"].__class__ = Data
print(put(holder, 7), holder.__dict__["x"], put(child, 8))
Holder.__dict__["x"].__class__ = Named
print(put(holder, 9), put(child, 10))
# when its class gets a __set__,
Plain.__set__ = lambda self, obj, value: print("later", value)
Child.y = Plain()
print(put(holder, 11), put(child, 12), child.__dict__["y"])
del Plain.__set__
print(put(child, 13))
# and when the class gets another attribute.
Holder.y = property(lambda self: "read only")
for one in (holder, child):
    try:
        print(put(one, 14))
    except AttributeError as error:
        print(type(error).__name__, one.x)
del Holder.y, Child.y
print(put(holder, 15), put(child, 16), hasattr(Holder, "y"))
del holder.y
try:
    print(holder.y)
except AttributeError as error:
    print(error)
Holder.y = "class"
print(holder.y, put(holder, 17), holder.y)


class Counted:
    total = 0

    def add(self, count):
        self.total = count
        return self


def rounds(count):
    one = Counted()
    for turn in range(count):
        one.total = one.add(turn).total + 1
    return one.total, Counted.total


print(rounds(5000))
'''


def test_it_stores_as_cpython_does(tmp_path, pcc_runtime_archive, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_RUNTIME_ARCHIVE", str(pcc_runtime_archive))
    source, native = tmp_path / "fields.py", tmp_path / "fields"
    source.write_text(PROGRAM, encoding="utf-8")
    compile_python(str(source), str(native), backend="self", ir_scaffold_mode="on")
    wanted = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=30)
    assert wanted.returncode == 0, wanted.stderr
    ran = subprocess.run([str(native)], capture_output=True, text=True, timeout=30)
    assert (ran.returncode, ran.stdout, ran.stderr) == (0, wanted.stdout, "")
