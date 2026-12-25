"""A traceback through a class statement has CPython's entries: one of the
code around the statement, which shows the statement, and one called like the
class at the line of the body that failed.
"""
from __future__ import annotations

import pytest

from tests.python.cpython_comparison import run_both

_PROGRAM = '''
import sys
import traceback
class Meta(type):
    def __new__(m, name, bases, ns):
        return type.__new__(m, name, bases, ns)
class Refuse(type):
    def __new__(m, name, bases, ns):
        raise KeyError(name)
class Asks:
    def __set_name__(self, owner, name):
        raise TypeError("sn")
class Base:
    def __init_subclass__(cls):
        raise TypeError("is")
def fail(*args):
    raise TypeError("fail")
def expression():
    class E:
        x = 1
        1 / 0

        y = 2

    return E
def attribute():
    class E(object):
        """Its text."""
        x = 1
        y = [x, x / 0]
def raising():
    class E:
        if 1:
            raise ValueError("v")
        else:
            x = 2
def deleting():
    class E:
        del nope
def loop():
    class E:
        for i in (1, 0):
            z = 1 // i
        def after(self): pass
def nested():
    class Outer:
        a = 1
        class Inner:
            b = 1 / 0
def default():
    class E:
        def f(self, x=1 // 0): pass
def decorator():
    class E:
        @staticmethod
        @fail
        def f():
            pass
def annotated():
    class E:
        x: int = 1 // 0
def meta():
    class E(metaclass=Meta):
        x = 1
        y = 1 / 0
def meta_loop():
    class E(metaclass=Meta):
        for i in (1, 0):
            z = 1 // i
def refused():
    class E(metaclass=Refuse):
        x = 1
def base():
    class E(1 // 0 and object): pass
def class_decorator():
    @fail
    class E:
        x = 1
def function_decorator():
    @fail
    def inner():
        pass
def scopes():
    class E:
        x = (lambda: 1 // 0)()
def comprehension():
    class E:
        x = [1 // i for i in (1, 0)]
def called():
    class E:
        x = fail(
            1,
            2)
        y = 2
def chained():
    try:
        class E:
            x = 1 // 0
    except ZeroDivisionError as e:
        raise ValueError(
            "other") from e
def set_name():
    class E:
        d = Asks()
def init_subclass():
    class E(Base):
        x = 1
class P:
    def method(self):
        class E:
            x = 1 // 0
def show(call):
    print("--", call.__name__)
    try:
        call()
    except Exception:
        traceback.print_exc(file=sys.stdout)
for call in (expression, attribute, raising, deleting, loop, nested, default, decorator, annotated,
             meta, meta_loop, refused, base, class_decorator, function_decorator, scopes, comprehension,
             called, chained, set_name, init_subclass, P().method):
    show(call)
try:
    class First:
        class Middle(object):
            class Inner:
                b = 1 // 0
        def f(self): return 1
except ZeroDivisionError:
    traceback.print_exc(file=sys.stdout)
try:
    class Second:
        x = 1
        class Middle:
            class Inner(1 // 0): pass
except ZeroDivisionError:
    traceback.print_exc(file=sys.stdout)
try:
    @fail
    def last(): pass
except TypeError:
    traceback.print_exc(file=sys.stdout)
def names():
    frame = sys._getframe(1)
    return frame.f_code.co_name, frame.f_lineno
class Named:
    if True:
        seen = names()
print(Named.seen)
'''


@pytest.mark.integration
def test_tracebacks_through_class_bodies_match_cpython(tmp_path, threaded_pcc_runtime_archive):
    run_both(tmp_path, threaded_pcc_runtime_archive, _PROGRAM)
