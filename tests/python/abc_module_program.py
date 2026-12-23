"""The names of the abc module read as values."""
import abc
import importlib


module = importlib.import_module("abc")
print(module is abc, module.ABCMeta is abc.ABCMeta)

mark = getattr(module, "abstractmethod")


def area(self):
    return 0


print(mark(area) is area, area.__isabstractmethod__, mark.__name__, mark.__module__)

Shape = abc.ABCMeta("Shape", (), {"area": area})
print(sorted(Shape.__abstractmethods__))
try:
    Shape()
except TypeError as error:
    print(error)

Named = type("Named", (module.ABC,), {"name": getattr(module, "abstractstaticmethod")(lambda: 1)})
print(sorted(Named.__abstractmethods__))

update = getattr(module, "update_abstractmethods")
Shape.area = lambda self: 5
print(update(Shape) is Shape, sorted(Shape.__abstractmethods__), Shape().area())


class Plain:
    pass


print(update(Plain) is Plain, hasattr(Plain, "__abstractmethods__"))

token = getattr(module, "get_cache_token")
before = token()
Shape.register(Plain)
print(token() - before, isinstance(Plain(), Shape))
try:
    mark(3)
except AttributeError as error:
    print(error)
