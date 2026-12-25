"""Which bases a class statement refuses, what its error says, and what a
class keeps of an ``object`` among its bases."""
import abc
import sys
import traceback


class A: pass
class B(A): pass
class C(A): pass
class Meta(type): pass
class M(metaclass=Meta): pass
class S: __slots__ = ("x",)


def attempt(name, make):
    try:
        made = make()
    except TypeError as error:
        print(name, "TypeError:", error)
    else:
        print(name, [each.__name__ for each in made.__mro__])


def twice_object():
    class E(object, object): pass
    return E
def object_first():
    class E(object, A): pass
    return E
def twice_class():
    class E(A, A): pass
    return E
def twice_apart():
    class E(A, S, A): pass
    return E
def base_before_child():
    class E(A, B): pass
    return E
def crossed():
    class X(B, C): pass
    class Y(C, B): pass
    class E(X, Y): pass
    return E
def twice_int():
    class E(int, int): pass
    return E
def object_int():
    class E(object, int): pass
    return E
def int_object():
    class E(int, object): pass
    return E
def int_bool_order():
    class E(int, B, int): pass
    return E
def twice_exception():
    class E(ValueError, ValueError): pass
    return E
def exception_order():
    class E(Exception, ValueError): pass
    return E
def exception_fine():
    class E(ValueError, Exception): pass
    return E
def exception_object():
    class E(object, Exception): pass
    return E
def twice_with_metaclass():
    class E(M, M): pass
    return E
def object_with_metaclass():
    class E(object, M): pass
    return E
def twice_abc():
    class E(abc.ABC, abc.ABC): pass
    return E
def abc_order():
    class E(object, abc.ABC): pass
    return E
def twice_list():
    class E(list, list): pass
    return E
def dict_object():
    class E(object, dict): pass
    return E
def twice_type():
    class E(type, type): pass
    return E
def by_star():
    bases = (A, A)
    class E(*bases): pass
    return E
def by_name():
    base = A
    class E(A, base): pass
    return E
def with_body():
    class E(A, A):
        print("the body runs first")
        x = 1
    return E
def slots():
    class E(S, S): __slots__ = ()
    return E
def many():
    class E(object, A, B, C): pass
    return E


for name, make in list(globals().items()):
    if callable(make) and getattr(make, "__code__", None) and name != "attempt":
        attempt(name, make)

for bases in ((object, object), (A, A), (object, A), (A, B), (int, int), (Exception, ValueError), (M, M)):
    attempt("type()", lambda: type("T", bases, {}))
attempt("Meta()", lambda: Meta("T", (M, M), {}))

# At module level, where a class is laid out when the program is compiled.
try:
    class E1(object, object):
        pass
except TypeError as error:
    print("module:", error)
try:
    class E2(A, A):
        pass
except TypeError as error:
    print("module:", error)
try:
    class E3(object, B):
        def method(self): return 1
except TypeError as error:
    print("module:", error)
try:
    class E4(A, B):
        value = 1
except TypeError as error:
    print("module:", error)
try:
    class E5(Exception, KeyError):
        pass
except TypeError as error:
    print("module:", error)
print([name for name in list(globals()) if name[:1] == "E"])


class Outer:
    try:
        class Inner(A, A): pass
    except TypeError as error:
        print("in a class:", error)


try:
    class Last(object, object):
        print("body")
except TypeError:
    traceback.print_exc(file=sys.stdout)


class WithObject(A, object):
    x = 1
class Number(int, object): pass
class Error(ValueError, object): pass
class Table(dict, object):
    __slots__ = ("a",)
class Alone(object): pass
class Several(WithObject, A, object):
    def __init__(self, v): self.v = v
class Below(Several): pass


for each in (WithObject, Number, Error, Table, Alone, Several, Below):
    print(each.__name__, [b.__name__ for b in each.__bases__], each.__base__.__name__, [b.__name__ for b in each.__mro__])
print(Number(3) + 1, repr(Error("e")), Table(a=1), Several(2).v, Below(4).v, WithObject().x)
print(WithObject in object.__subclasses__(), WithObject in A.__subclasses__(), Below in object.__subclasses__())
