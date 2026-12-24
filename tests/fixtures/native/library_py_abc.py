# _py_abc.ABCMeta, the version of the abstract base classes in Python.
from _py_abc import ABCMeta, get_cache_token
from abc import abstractmethod


class Shape(metaclass=ABCMeta):
    @abstractmethod
    def area(self): ...

    @classmethod
    def __subclasshook__(cls, other):
        if cls is Shape and "area" in other.__dict__:
            return True
        return NotImplemented


class Duck:
    def area(self):
        return 1


class Square(Shape):
    def area(self):
        return 4


print(sorted(Shape.__abstractmethods__), issubclass(Duck, Shape), isinstance(Duck(), Shape), issubclass(int, Shape), Square().area())
before = get_cache_token(); print(Shape.register(int) is int, get_cache_token() == before + 1, issubclass(int, Shape), isinstance(5, Shape), issubclass(bool, Shape))
for call in (lambda: Shape.register(5), lambda: Square.register(Shape)):
    try:
        call()
    except (TypeError, RuntimeError) as error:
        print(type(error).__name__, error)
try:
    Shape()
except TypeError as error:
    print(error)
