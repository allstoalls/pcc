# __hash__ read from an object and from its class.
def f(): pass
def show(o):
    try:
        h = o.__hash__
        print(type(o).__name__, h if h is None else h() == hash(o))
    except TypeError as e:
        print(type(o).__name__, e)
import weakref
class A:
    def m(self): pass
a = A()
for o in (5, True, 1.5, 2j, "x", b"x", (1, 2), None, frozenset((1,)), f, a.m, a, A, len, [].append, [], {}, set(), bytearray(b""), weakref.ref(a), range(3), Ellipsis):
    show(o)
for cls in (list, dict, set, bytearray, frozenset, int, object):
    print(cls.__name__, cls.__hash__ is None, "__hash__" in dir(cls), "__hash__" in vars(cls))
for value in ({}, bytearray(b"")):
    try:
        print(value.__hash__)
    except AttributeError as error:
        print(error)


def check(o):
    try:
        print(type(o).__name__, o.__hash__() == hash(o), hash(o) != 0)
    except TypeError as error:
        print(type(o).__name__, error)


import functools, sys, threading
for o in (NotImplemented, (i for i in ()), sys, property(f), staticmethod(f), ValueError("x"), iter([1]), map(str, [1]),
          f.__code__, sys.stdout, threading.Lock(), slice(1, 2), functools.partial(f), type(f), reversed({}), {}.keys()):
    check(o)
print(len({hash(o) for o in (f, show, check, len, A, type)}), object.__hash__(f) == hash(f))
for call in (A.__hash__, object.__repr__, str.upper, int.__add__, dict.get, list.append):
    try:
        call()
    except TypeError as error:
        print(error)
print([hasattr((i for i in ()), name) for name in ("__call__", "__or__", "__len__", "__repr__", "__eq__")])


class Plain(dict):
    pass


class Named(dict):
    __hash__ = object.__hash__


for value in (Plain(), Named(), [Plain()]):
    try:
        print(hash(value) != 0, len({value: 1}))
    except TypeError as error:
        print(error)
