"""``in`` on every kind of container (Language Reference 6.10.2)."""
from __future__ import annotations

import subprocess
import sys

import pytest


_PROGRAM = '''
class Iterates:
    def __iter__(self):
        return iter([1, 2, 3])


class Indexes:
    def __getitem__(self, index):
        if index > 3:
            raise IndexError
        return index


class Steps:
    def __init__(self, stop):
        self.at = 0
        self.stop = stop

    def __iter__(self):
        return self

    def __next__(self):
        self.at += 1
        if self.at > self.stop:
            raise StopIteration
        return self.at


class Fails:
    def __iter__(self):
        yield 1
        raise KeyError("step")


class NoIteration:
    def __iter__(self):
        raise ValueError("iter")


class Contains(Iterates):
    def __contains__(self, item):
        return item == 9


class OptsOut(Iterates):
    __contains__ = None


class Raises:
    def __contains__(self, item):
        raise TypeError("own error")


class Plain:
    pass


class Meta(type):
    def __iter__(cls):
        return iter([3])


class Registry(metaclass=Meta):
    pass


class Numbers(list):
    pass


class Table(dict):
    pass


class Unequal:
    def __eq__(self, other):
        raise KeyError("eq")


def generated():
    yield 1
    yield 3
    yield 4


def probe(label, container):
    for item in (3, 9):
        try:
            print(label, item in container, item not in container)
        except (TypeError, ValueError, KeyError) as error:
            print(label, type(error).__name__, error)


for label, container in (
    ("none", None), ("int", 5), ("float", 1.5), ("complex", 2j), ("bool", True), ("ellipsis", ...),
    ("plain", Plain()), ("function", len), ("type", int), ("class", Plain), ("slice", slice(1)),
    ("iterates", Iterates()), ("indexes", Indexes()), ("fails", Fails()), ("noiter", NoIteration()),
    ("contains", Contains()), ("optsout", OptsOut()),
    ("raises", Raises()), ("registry", Registry), ("range", range(5)), ("numbers", Numbers([3])),
    ("table", Table({3: 1})), ("keys", {3: 1}.keys()), ("values", {1: 3}.values()),
    ("memory", memoryview(b"\\x03\\x04")), ("list", [3]), ("tuple", (3,)), ("set", {3}),
    ("frozen", frozenset([3])), ("map", map(int, "123")), ("iterator", iter([1, 3])),
    ("generator", generated()), ("steps", Steps(5)), ("reversed", reversed([1, 3])),
):
    probe(label, container)

# The search stops at the first match and leaves the rest of the iterator.
rest = generated()
print(3 in rest, list(rest))
steps = Steps(5)
print(2 in steps, next(steps), 9 in steps, 1 in steps)
pairs = zip([1, 2], [3, 4])
print((1, 3) in pairs, list(pairs))

nan = float("nan")
print(nan in Iterates(), nan in iter([nan]), "a" in iter("abc"), None in iter([None]))
try:
    print(3 in iter([Unequal()]))
except KeyError as error:
    print("KeyError", error)
same = Unequal()
print(same in iter([same]))
'''


@pytest.mark.integration
def test_membership_iterates_without_a_container_method(tmp_path, threaded_pcc_runtime_archive):
    from pcc.frontends.python.pipeline import compile_python_multi

    source = tmp_path / "main.py"
    source.write_text(_PROGRAM, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(source)], capture_output=True, timeout=30)
    assert (reference.returncode, reference.stderr) == (0, b"")
    native = tmp_path / "native"
    compile_python_multi([str(source)], str(native), entry_module="main", module_names=["main"],
                         backend="self", ir_scaffold_mode="on",
                         runtime_archive=str(threaded_pcc_runtime_archive))
    actual = subprocess.run([str(native)], capture_output=True, timeout=30)
    assert (actual.returncode, actual.stdout.decode(), actual.stderr) == (
        0, reference.stdout.decode(), b"")
