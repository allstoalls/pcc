"""``object.__new__`` with further arguments, compared with CPython.

The allocator makes an object of the class it is given, which can be a
subclass of the one whose ``__new__`` calls it, and refuses the arguments
that no ``__init__`` takes.
"""

from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

PROGRAM = r'''
class Counted:
    made = []

    def __new__(cls, *args, **kwargs):
        self = object.__new__(cls, *args[:0])
        Counted.made.append(cls.__name__)
        return self

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs


class Child(Counted):
    pass


a = Counted(1, 2)
b = Child(3, key=4)
print(type(a).__name__, a.args, a.kwargs, type(b).__name__, b.args, b.kwargs, Counted.made)


class Loose:
    """Overrides both, so object.__new__ refuses the further arguments."""

    def __new__(cls, *args):
        return object.__new__(cls, *args)

    def __init__(self, *args):
        self.args = args


class InitOnly:
    def __init__(self, *args):
        self.args = args


class Plain:
    pass


def attempt(call):
    try:
        value = call()
        print(type(value).__name__, value.__dict__)
    except TypeError as error:
        print(type(error).__name__, error)


attempt(lambda: Loose())
attempt(lambda: Loose(1))
attempt(lambda: object.__new__(InitOnly, 1, 2))
attempt(lambda: object.__new__(Plain, 1))
attempt(lambda: object.__new__(Plain, key=1))
attempt(lambda: object.__new__(5))


class Maker:
    @classmethod
    def make(cls, other, *rest):
        return object.__new__(other, *rest)

    def again(self):
        cls = type(self)
        return object.__new__(cls)


attempt(lambda: Maker.make(Plain))
attempt(lambda: Maker.make(Plain, 1))
attempt(lambda: Maker().again())

operands = (Plain,)
attempt(lambda: object.__new__(*operands))
make = object.__new__
print(make.__qualname__)
attempt(lambda: make(Plain))
attempt(lambda: make(Plain, 2))
attempt(lambda: make("text"))
'''


@pytest.mark.integration
def test_object_allocator_matches_cpython(tmp_path, threaded_pcc_runtime_archive):
    run_both(tmp_path, threaded_pcc_runtime_archive, PROGRAM)
