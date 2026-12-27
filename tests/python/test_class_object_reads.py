"""Reads that go to a class object, a class's constant, a module or the default of getattr: what changes later still counts."""

from __future__ import annotations

import subprocess
import sys

PROVIDER = '''
level = 1
seen = []


def __getattr__(name):
    seen.append(name)
    if name == "made":
        return len(seen)
    raise AttributeError(name)
'''
PROGRAM = '''
import enum
import provider


class Base:
    limit = 10
    names = ("a", "b")

    def plain(self):
        return "plain"

    @classmethod
    def made(cls):
        return cls.__name__

    @staticmethod
    def free():
        return "free"


class Child(Base):
    def __init__(self):
        self.own = 1


class Watch(type):
    word = "of the metaclass"

    @property
    def size(cls):
        return len(cls.__name__)

    def __getattr__(cls, name):
        if name.startswith("made_"):
            return name[5:]
        raise AttributeError(name)


class Watched(metaclass=Watch):
    size = "of the class"
    here = "here"


class Color(enum.Enum):
    RED = 1
    BLUE = 2


class Late:
    """Gets a __get__ while the program runs."""


def limit(owner):
    return owner.limit


def missing(owner):
    return getattr(owner, "nothing", "default")


def attempt(read, owner):
    try:
        return read(owner)
    except AttributeError as error:
        return "AttributeError: " + str(error)


def twice(read, owner):
    return attempt(read, owner), attempt(read, owner), attempt(read, owner)


child = Child()
print(twice(limit, Child), twice(limit, child))
Base.limit = 11
print(twice(limit, Child), twice(limit, child))
Child.limit = 12
print(twice(limit, Child), twice(limit, child), twice(limit, Base))
child.limit = 13
print(twice(limit, child), twice(limit, Child()))
del child.limit
del Child.limit
print(twice(limit, child), twice(limit, Child))
del Base.limit
print(twice(limit, child), twice(limit, Child))
Base.limit = [1]
print(twice(limit, child), twice(limit, Child), Child.limit is child.limit, Child.names is Base.names)

print(twice(missing, child), twice(missing, Child), twice(missing, Base))
child.nothing = "own"
print(twice(missing, child), twice(missing, Child()), twice(missing, Child))
Base.nothing = "found"
print(twice(missing, Child()), twice(missing, Child))
del Base.nothing
print(twice(missing, Child()), twice(missing, Child))
Child.__getattr__ = lambda self, name: "asked for " + name
print(twice(missing, Child()), twice(missing, Child))
del Child.__getattr__
print(twice(missing, Child()))

for _ in range(3):
    print(Child.made(), Child.free(), Base.made(), Child.plain(child), Child.plain is Base.plain, Child.free is Base.free)
Base.free = staticmethod(lambda: "other")
print(Child.free(), Child.free())

for _ in range(3):
    print(Watched.size, Watched.word, Watched.here, Watched.made_up, getattr(Watched, "none", 0), attempt(lambda c: c.none, Watched))
Watch.here = property(lambda cls: "of the property")
print(Watched.here, Watched.here)
del Watch.here
print(Watched.here, Watched.here)

for _ in range(3):
    print(Color.RED, Color.BLUE.value, Color["RED"] is Color.RED, attempt(lambda c: c.GREEN, Color), getattr(Color, "GREEN", None))

holder = type("Holder", (), {"late": Late()})
for _ in range(2):
    print(type(holder.late).__name__, type(holder().late).__name__)
Late.__get__ = lambda self, instance, owner: ("got", instance is None, owner.__name__)
for _ in range(2):
    print(holder.late, holder().late)
del Late.__get__
print(type(holder.late).__name__, type(holder().late).__name__)


def of_module():
    return provider.level


any_module = [provider][0]
for _ in range(2):
    print(any_module.level, any_module.made, of_module())
any_module.level = 2
print(any_module.level, of_module(), getattr(any_module, "gone", "default"), getattr(any_module, "gone", "default"), provider.seen)
del provider.level
print(attempt(lambda m: m.level, any_module), getattr(any_module, "level", 5))
provider.level = 3
print(any_module.level, any_module.level)

for value in (3, 10 ** 30, 2.5, 1j, "t", b"b", bytearray(b"c"), (1,), memoryview(b"d"), True, None, [1], {1: 2}, {3}, Child, child):
    print(type(value).__name__, type(value) is type(value), type(value) is value.__class__)


def documented(owner):
    return getattr(owner, "__doc__", "default"), getattr(owner, "__dict__", None) is None, getattr(owner, "__name__", "default")


for owner in (Child, child, Late, Late(), Color, 3):
    print(documented(owner), documented(owner))
'''


def test_the_newest_state_answers(tmp_path, python_program_compiler, pcc_runtime_archive):
    (tmp_path / "provider.py").write_text(PROVIDER, encoding="utf-8")
    source, binary = tmp_path / "reads.py", tmp_path / "reads.out"
    source.write_text(PROGRAM, encoding="utf-8")
    expected = subprocess.run([sys.executable, str(source)], capture_output=True, text=True, timeout=60, cwd=tmp_path)
    assert expected.returncode == 0, expected.stderr
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=pcc_runtime_archive)
    native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=60)
    assert (native.returncode, native.stderr) == (0, "")
    assert native.stdout == expected.stdout
