# Names of abc imported in a function or a class, under other names and with *.
try:
    from abc import ABC, abstractproperty as aprop, abstractmethod as am
except ImportError:
    aprop = am = None


class A(ABC):
    @aprop
    def q(self):
        return 3

    @am
    def f(self):
        return 2


print(type(A.q), sorted(A.__abstractmethods__), A.f.__isabstractmethod__)


def local():
    from abc import ABC, ABCMeta, _get_dump, abstractclassmethod, abstractmethod, abstractproperty

    class In(ABC):
        @abstractproperty
        def q(self):
            return 3

        @abstractclassmethod
        def c(cls):
            return cls.__name__

        @abstractmethod
        def f(self):
            return 4

    print(type(In.q), type(In.__dict__["c"]), In.c(), sorted(In.__abstractmethods__), In.f.__isabstractmethod__)
    print(abstractmethod.__name__, _get_dump(In)[0], type(In) is ABCMeta)
    return In


print(local().__qualname__)


def module_in_function():
    import abc

    class In(abc.ABC):
        @abc.abstractproperty
        def q(self):
            return 3

        @abc.abstractmethod
        def f(self):
            return 4

    print(type(In.q), sorted(In.__abstractmethods__))
    try:
        In()
    except TypeError as error:
        print(error)


module_in_function()


def shadowed(abc):
    class In:
        @abc.abstractmethod
        def f(self):
            return 4

    return In.f


class Fake:
    @staticmethod
    def abstractmethod(function):
        return "fake " + function.__name__


print(shadowed(Fake))


from abc import abstractmethod


class Before(ABC):
    @abstractmethod
    def f(self):
        return 4


print(Before.__abstractmethods__)


class Holder:
    from abc import abstractmethod as mark

    @mark
    def f(self):
        return 5


print(Holder.f.__isabstractmethod__, Holder().f())
from abc import *

print(abstractmethod.__name__, get_cache_token.__name__)
