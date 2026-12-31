"""Whose __new__ makes an instance when a builtin base and a program class meet."""
from collections import OrderedDict
class New:
    def __new__(cls, *a, **k):
        print("New.__new__", cls.__name__, a); return super().__new__(cls, *a, **k)
class Quiet:
    pass
class Sub(New): pass
for base, arg in ((int, 5), (float, 1.5), (str, "ab"), (bytes, b"ab"), (tuple, (1, 2)), (list, [1, 2]), (dict, {1: 2}), (set, {3}), (frozenset, {3}), (bytearray, b"x"), (OrderedDict, {1: 2})):
    print("==", base.__name__)
    for bases in ((base,), (base, New), (New, base), (Quiet, base), (base, Quiet), (Quiet, base, New), (base, Quiet, New), (base, Sub), (Sub, base), (Quiet, Sub, base)):
        cls = type("K", bases, {}); child = type("L", (cls,), {}); wide = type("M", (child, Quiet) if Quiet not in bases else (child,), {})
        for c in (cls, child, wide):
            try: print(len(bases), c.__name__, c(arg), type(c(arg)).__name__)
            except Exception as e: print(type(e).__name__, e)
class A(int, New): pass
class B(New, str): pass
class C(tuple, Sub): pass
class D(list, New): pass
class E(D, Quiet): pass
class F(Quiet, A): pass
print(A(3), B("x"), C([1]), D([1]), E([2]), F(4))
