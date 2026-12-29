"""The fields of a namedtuple() read its tuple, whatever its class defines."""
from __future__ import annotations

from tests.python.cpython_comparison import run_both
from tests.python.owned_regression_support import explicit_owned_runtime  # noqa: F401

SOURCE = r'''
import copy
import functools
import os
import pickle
import platform
from collections import namedtuple

P = namedtuple("P", "x y")


class Loud(P):
    def __getitem__(self, key):
        print("asked", key)
        return tuple(self)[key]


class Late(namedtuple("Base", "one two")):
    """As platform.uname_result: its items need its fields."""
    _fields = ("one", "two", "three")

    @functools.cached_property
    def three(self):
        print("late")
        return 3

    def __iter__(self):
        print("iter")
        return iter((*super().__iter__(), self.three))

    def __getitem__(self, key):
        return tuple(self)[key]


a = Loud(1, 2)
print(a.x, a.y, a[0], a[-1])
b = Late(5, 6)
print(b.one, b.two)
print(b[2])
print(P.x.__doc__, "/", P.y.__doc__)
for bad in (
        lambda: P.x.__get__((1, 2)), lambda: P.x.__get__((1, 2), P), lambda: P.y.__get__((1,), P),
        lambda: P.x.__get__([1], P), lambda: setattr(a, "x", 5), lambda: delattr(a, "y"), lambda: P(1),
        lambda: tuple.__getitem__(a, 1), lambda: tuple.__getitem__(a, 2), lambda: tuple.__getitem__([1], 0),
        lambda: tuple.__getitem__(a, slice(0, 1))):
    try:
        print(bad())
    except Exception as error:
        print(type(error).__name__, error)
print(type(P.x).__name__, type(P.x).__module__, P.x is P.x, P.x is P.y)
print(P.x.__reduce__()[1], copy.copy(P(3, 4)), pickle.loads(pickle.dumps(P(3, 4))) == (3, 4))
print(P(1, 2)._replace(x=9), P._make([5, 6]).y, hasattr(P.x, "__set__"))
P.x.__doc__ = "the x"
print(P.x.__doc__)


# The machine's name needs no process: only the last field of uname() does.
def forbidden(*args, **kwargs):
    raise AssertionError("a process was started")


import subprocess
subprocess.check_output = subprocess.run = subprocess.Popen = forbidden
if hasattr(os, "uname"):  # not on Windows
    print(platform.machine() == os.uname().machine, platform.uname().system == os.uname().sysname)
'''


def test_a_field_is_an_item_of_the_tuple_itself(tmp_path, explicit_owned_runtime):  # noqa: F811
    run_both(tmp_path, explicit_owned_runtime, SOURCE)
