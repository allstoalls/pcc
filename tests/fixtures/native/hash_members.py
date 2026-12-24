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
