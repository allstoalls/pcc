# abc: the decorators are classes, names go by import, and _abc's functions.
import abc
import importlib
import io
from abc import ABC, ABCMeta, abstractclassmethod, abstractproperty, abstractstaticmethod
from abc import abstractmethod as required

import _abc
import _py_abc

print([name for name in sorted(vars(abc)) if name not in ("__builtins__", "__cached__", "__file__")])
print(abc.__doc__)
print(repr(ABC.__doc__), repr(ABCMeta.__doc__))
for kind in (abstractproperty, abstractclassmethod, abstractstaticmethod):
    print(kind, kind.__mro__, kind.__isabstractmethod__, kind.__module__, repr(kind.__doc__))
print(abstractclassmethod.__init__.__qualname__, "__init__" in vars(abstractproperty))
print(repr(required.__doc__), repr(abc.update_abstractmethods.__doc__))
for name in ("register", "__instancecheck__", "_dump_registry", "_abc_registry_clear", "_abc_caches_clear"):
    member = getattr(ABCMeta, name)
    print(member.__qualname__, member.__module__, repr(member.__doc__))


class A(ABC):
    @abstractproperty
    def q(self):
        "the doc of q"
        return 3

    @q.setter
    def q(self, value):
        self.seen = value

    @abc.abstractclassmethod
    def c(cls):
        return cls.__name__

    @abstractstaticmethod
    def s():
        return 5

    @required
    def f(self):
        return 1

    @property
    @abc.abstractmethod
    def p(self):
        return 2


class B(A):
    p = 7

    @property
    def q(self):
        return super().q + 1

    @classmethod
    def c(cls):
        return super().c() + "!"

    @staticmethod
    def s():
        return A.s() + 1

    def f(self):
        return super().f() + 10


b = B()
print(b.q, b.c(), b.s(), b.f(), b.p, A.c(), A.s(), B.__abstractmethods__, sorted(A.__abstractmethods__))
A.q.fset(b, "stored")
print(b.seen, type(A.q), type(A.__dict__["c"]), type(A.__dict__["s"]), A.q.__doc__)
print(isinstance(A.q, property), isinstance(A.__dict__["c"], classmethod), isinstance(A.__dict__["s"], staticmethod))
print(A.f.__isabstractmethod__, A.p.__isabstractmethod__, A.c.__isabstractmethod__)
try:
    A()
except TypeError as error:
    print(error)

given = abstractproperty(lambda self: 1, doc="given")
print(type(given).__name__, given.__isabstractmethod__, given.__doc__, type(given.getter(None)).__name__, given.fget(1))
made = getattr(importlib.import_module("abc"), "abstractclassmethod")(lambda cls: cls)
print(made.__isabstractmethod__, made.__func__.__isabstractmethod__, made.__get__(None, int)())
for bad in ((), (5,)):
    try:
        abstractclassmethod(*bad)
    except (AttributeError, TypeError) as error:
        print(type(error).__name__, error)


def first(self):
    return "first"


# abstractmethod marks functions; the builtin descriptors say no.
for value in (property(first), classmethod(first), staticmethod(first)):
    try:
        required(value)
    except AttributeError as error:
        print(error)
try:
    class Wrong(ABC):
        @abc.abstractmethod
        @property
        def p(self):
            return 1
except AttributeError as error:
    print(error)


class Own:
    # A decorator of the program with the name of one of abc's.
    def abstractmethod(function):
        return "own " + function.__name__

    def abstractproperty(function):
        return "property " + function.__name__

    @abstractmethod
    def f(self):
        pass

    @abstractproperty
    def g(self):
        pass


print(Own.f, Own.g)


def local():
    def abstractmethod(function):
        function.tag = "tagged"
        return function

    class Inner(ABC):
        @abstractmethod
        def f(self):
            return 4

    @abstractmethod
    def plain():
        return 5

    return Inner().f(), Inner.f.tag, plain(), plain.tag


print(local())


@required
def marked():
    return 6


print(marked(), marked.__isabstractmethod__)


class R(metaclass=ABCMeta):
    pass


class Below(R):
    pass


for call in (lambda: issubclass(3, R), lambda: R.register(3), lambda: Below.register(R), lambda: _abc._get_dump(int),
             lambda: _abc._reset_caches(3), lambda: _abc._abc_register(R, 3)):
    try:
        call()
    except (AttributeError, RuntimeError, TypeError) as error:
        print(type(error).__name__, error)


def referents(classes):
    return sorted(reference().__name__ for reference in classes)


before = _abc.get_cache_token()
print(R.register(int) is int, abc.get_cache_token() == before + 1, type(abc.get_cache_token()))
print(isinstance(3, R), issubclass(bool, R), isinstance("", R), issubclass(list, R))
registry, cache, negative, version = _abc._get_dump(R)
print(type(registry), referents(registry), referents(cache), referents(negative), version == before + 1)
out = io.StringIO()
R._dump_registry(out)
lines = out.getvalue().splitlines()
print(lines[0], [line.split(":")[0] for line in lines], lines[1] == "Inv. counter: %d" % (before + 1))
Below._dump_registry(file=out)
print(out.getvalue().splitlines()[6], out.getvalue().splitlines()[8])
print(R._abc_registry_clear(), isinstance(3, R), referents(_abc._get_dump(R)[0]))
print(R._abc_caches_clear(), isinstance(3, R), abc.get_cache_token() == before + 1)

print(abc._abc_register(R, str), abc._abc_instancecheck(R, ""), abc._abc_subclasscheck(R, int))
# The classes registered so far stay when the abstract methods are counted again.
R.late = required(lambda self: 1)
print(abc.update_abstractmethods(R) is R, R.__abstractmethods__, R.register(tuple), isinstance("", R))
for name in ("get_cache_token", "_abc_init", "_abc_register", "_get_dump", "_reset_registry"):
    function = getattr(_abc, name)
    print(function, function.__module__, function is getattr(abc, name), repr(function.__doc__))


class Plain(type):
    def __new__(mcls, name, bases, namespace):
        cls = super().__new__(mcls, name, bases, namespace)
        abc._abc_init(cls)
        return cls

    def __instancecheck__(cls, instance):
        return abc._abc_instancecheck(cls, instance)

    def __subclasscheck__(cls, subclass):
        return abc._abc_subclasscheck(cls, subclass)


class Made(metaclass=Plain):
    @abc.abstractmethod
    def f(self): ...


print(abc._abc_register(Made, float), isinstance(1.5, Made), isinstance(1, Made), Made.__abstractmethods__)


class PA(metaclass=_py_abc.ABCMeta):
    pass


print(PA.register(int), isinstance(3, PA), issubclass(str, PA))
