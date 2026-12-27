"""The truth of an instance comes from one record of its class.

The record says at once which method decides: ``__bool__``, or ``__len__``
where the class has no ``__bool__``, or none of them. A class whose bases can
have a member that no namespace shows, and a method that is no plain function,
take the ordinary lookup. The programs print what CPython prints.
"""

import os
import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration

ANSWERS = '''
import collections, enum


def ask(value):
    answers = []
    for test in (bool, lambda o: not o, lambda o: 1 if o else 0, lambda o: (o and 1) is o, lambda o: any([o]), lambda o: len(list(filter(None, [o])))):
        try:
            answers.append(test(value))
        except Exception as error:
            answers.append(type(error).__name__ + ": " + str(error))
    return answers


class Index:
    def __init__(self, value):
        self.value = value

    def __index__(self):
        return self.value


class Neither:
    pass


print("neither", ask(Neither()))
for result in (True, False, 1, 0, None, "x", 2.5, []):
    class Says:
        def __bool__(self):
            return result

        def __len__(self):
            raise KeyError("never asked")

    print("bool", repr(result), ask(Says()))
for result in (0, 3, True, False, -1, 1 << 62, 1 << 70, -(1 << 70), None, "x", 2.0, Index(4), Index(0), Index(-4)):
    class Counts:
        def __len__(self):
            return result

    print("len", type(result).__name__, result if type(result) is not Index else result.value, ask(Counts()))


class Raises:
    def __init__(self, error):
        self.error = error

    def __bool__(self):
        raise self.error


class RaisesLen:
    def __init__(self, error):
        self.error = error

    def __len__(self):
        raise self.error


for error in (ValueError("v"), AttributeError("a"), StopIteration(1)):
    print("raises", ask(Raises(error)), ask(RaisesLen(error)))


class Base:
    def __len__(self):
        return self.n

    def __init__(self, n):
        self.n = n


class Derived(Base):
    pass


class Decides(Base):
    def __bool__(self):
        return not self.n


print("inherits", ask(Derived(0)), ask(Derived(2)), ask(Decides(0)), ask(Decides(2)))
one = Derived(0)
one.__bool__ = lambda: True
one.__len__ = lambda: 5
print("own names do not count", ask(one))
Derived.__bool__ = lambda self: True
print("given", ask(Derived(0)))
Derived.__bool__ = lambda self: False
print("replaced", ask(Derived(4)))
del Derived.__bool__
print("taken", ask(Derived(4)), ask(Derived(0)))
Base.__bool__ = lambda self: self.n == 4
print("in the base", ask(Derived(4)), ask(Derived(3)))
del Base.__bool__
del Base.__len__
print("none left", ask(Derived(0)))
one = Derived(1)
one.__class__ = Decides
print("another class", ask(one))


class Closed:
    __bool__ = None


class ClosedLen:
    __len__ = None


class Static:
    @staticmethod
    def __bool__():
        return False


class OfClass:
    @classmethod
    def __len__(cls):
        return 0


class Property:
    @property
    def __bool__(self):
        return lambda: False


class NoProperty:
    @property
    def __bool__(self):
        raise AttributeError("not here")

    def __len__(self):
        return 0


class Called:
    def __call__(self, *rest):
        return 0


class ByObject:
    __len__ = Called()


class Many:
    def __len__(self, extra=0, *rest, key=0):
        return extra + len(rest) + key


class Wants:
    def __len__(self, extra):
        return extra


class Slots:
    __slots__ = ("n",)

    def __len__(self):
        return self.n


full = Slots()
full.n = 3
for kind in (Closed, ClosedLen, Static, OfClass, Property, NoProperty, ByObject, Many):
    print(kind.__name__, ask(kind()))
print("Slots", ask(full), ask(Slots())[0])
try:
    bool(Wants())
except TypeError as error:
    print("Wants", "extra" in str(error))


class Meta(type):
    def __bool__(cls):
        return cls.__name__ != "Off"


class MetaLen(type):
    def __len__(cls):
        return len(cls.__name__) - 3


class Off(metaclass=Meta):
    pass


class On(metaclass=Meta):
    pass


class Three(metaclass=MetaLen):
    pass


class Few(metaclass=MetaLen):
    pass


print("classes", ask(Off), ask(On), ask(Three), ask(Few), ask(Off()), ask(Neither))


def variants(base, empty, full):
    class Plain(base):
        pass

    class Lies(base):
        def __bool__(self):
            return not base.__bool__(self) if hasattr(base, "__bool__") else not base.__len__(self)

    class Zero(base):
        def __len__(self):
            return 0

    for kind in (Plain, Lies, Zero):
        print(base.__name__, kind.__name__, ask(kind(empty)), ask(kind(full)))


class Odd:
    def __bool__(self):
        return self % 2 == 1


class Mixed(Odd, int):
    pass


class Behind(int, Odd):
    pass


class Color(enum.IntEnum):
    NONE = 0
    RED = 1


class Mode(enum.IntFlag):
    READ = 1
    WRITE = 2


print("mixed", ask(Mixed(2)), ask(Mixed(3)), ask(Behind(2)), ask(Behind(0)))
print("enum", ask(Color.NONE), ask(Color.RED), ask(Mode.READ & Mode.WRITE), ask(Mode.READ | Mode.WRITE))
variants(int, 0, 7)
variants(int, -(1 << 80) + (1 << 80), 1 << 80)
variants(float, 0.0, 7.5)
variants(str, "", "x")
variants(list, [], [1])
variants(tuple, (), (1,))
variants(dict, {}, {1: 2})
variants(set, (), (1,))
variants(collections.OrderedDict, {}, {1: 2})
queue = collections.deque()
print(ask(queue))
queue.append(None)
print(ask(queue), ask(collections.deque([1], maxlen=0)))


class First:
    def __len__(self):
        return 0


class Second:
    def __bool__(self):
        return False

    def __len__(self):
        return 7


for base, value in ((list, [1]), (dict, {1: 2}), (str, "xy"), (tuple, (1, 2, 3)), (set, {1}), (frozenset, {1}), (bytes, b"xyz")):
    class Before(First, base):
        pass

    class After(base, First):
        pass

    class AfterBool(base, Second):
        pass

    class Later(base):
        pass

    late = Later(value)
    for kind in (Before, After, AfterBool, Later):
        print(base.__name__, kind.__name__, ask(kind(value)), len(kind(value)), ask(kind()), len(kind()))
    Later.__len__ = lambda self: 0
    print("later", ask(late), len(late))
    Later.__bool__ = lambda self: True
    print("later", ask(late), len(late))
    del Later.__len__, Later.__bool__
    print("later", ask(late), len(late))


class Growing(list):
    pass


class Table(dict):
    def __len__(self):
        return super().__len__() // 2


one, two = Growing(), Table()
for turn in range(3):
    print("grows", turn, bool(one), len(one), bool(two), len(two))
    one.append(turn)
    two[turn] = turn
while one:
    one.pop()
print("empty", bool(one), len(one), bool(collections.Counter()), bool(collections.Counter("ab")), len(collections.Counter("aab")))
bare = list.__new__(Growing)
print("not begun", bool(bare), len(bare), bool(dict.__new__(collections.OrderedDict)), bool(int.__new__(Mixed, 3)))


class Point(collections.namedtuple("Point", "x y")):
    pass


class Failure(ValueError):
    pass


class Group(Second, KeyError):
    pass


class Batch(ExceptionGroup):
    pass


print("exceptions", ask(ValueError()), ask(Failure()), ask(Failure(0)), ask(Group()), ask(Batch("b", [Failure()])), ask(OSError(2, "x")))
print("named", bool(Point(0, 0)), len(Point(0, 0)), bool(collections.namedtuple("None_", "")()))


class Changes:
    """Its __len__ takes the method away while it runs, and drops the object."""

    def __len__(self):
        kept.clear()
        if "__len__" in Changes.__dict__:
            del Changes.__len__
        return self.n

    n = 6


kept = [Changes()]
print("changes", bool(kept[0]), bool(Changes()))
try:
    raise ValueError("being handled")
except ValueError:
    print("while handling", ask(Base(1)), bool(Slots) and bool(full))
    try:
        if Raises(KeyError("inner")):
            pass
    except KeyError as error:
        print(repr(error.__context__))


class Deep:
    def __bool__(self):
        return bool(self)


try:
    bool(Deep())
except RecursionError as error:
    print("RecursionError")


class Drains:
    def __init__(self, n):
        self.n = n

    def __len__(self):
        return self.n

    def take(self):
        self.n -= 1


left = Drains(5000)
rounds = 0
while left:
    left.take()
    rounds += 1
print(rounds)
'''

THREADS = '''
import gc, threading


class Switch:
    def __len__(self):
        return 1


done = threading.Event()
wrong = []
finished = []


def asks(value):
    for _ in range(30000):
        if not value:
            wrong.append(1)
    finished.append(1)


def switches():
    """Each method is a new function, and the class has the only reference to it."""
    turn = 0
    while not done.is_set():
        Switch.__bool__ = (lambda flag: lambda self: flag)(True)
        if turn % 3 == 0:
            Switch.__len__ = (lambda size: lambda self: size)(turn + 1)
        del Switch.__bool__
        turn += 1
        if turn % 50 == 0:
            gc.collect()


workers = [threading.Thread(target=asks, args=(Switch(),)) for _ in range(4)]
helper = threading.Thread(target=switches)
helper.start()
for worker in workers:
    worker.start()
for worker in workers:
    worker.join()
done.set()
helper.join()
print(len(finished), len(wrong))
'''


@pytest.mark.parametrize("name, source", [("answers", ANSWERS), ("threads", THREADS)], ids=["answers", "threads"])
def test_the_programs_do_what_cpython_does(tmp_path, threaded_pcc_runtime_archive, name, source):
    from pcc.frontends.python.pipeline import compile_python

    program, binary = tmp_path / f"{name}.py", tmp_path / f"{name}.out"
    program.write_text(source, encoding="utf-8")
    expected = subprocess.run([sys.executable, "-I", str(program)], capture_output=True, text=True, timeout=120)
    assert (expected.returncode, expected.stderr) == (0, "")
    compile_python(str(program), str(binary), backend="self", ir_scaffold_mode="on", runtime_archive=str(threaded_pcc_runtime_archive))
    for values in ({}, {"PCC_GC_REFCOUNT_PROVENANCE_PROBE": "3"}, {"PCC_GC_DEBT_THRESHOLD": "4096"}):
        native = subprocess.run([str(binary)], capture_output=True, text=True, timeout=120, env={**os.environ, **values})
        assert (native.returncode, native.stdout, native.stderr) == (0, expected.stdout, ""), values
