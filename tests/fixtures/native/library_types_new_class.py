"""types.new_class with keywords, C.__call__ through the metaclass, SimpleNamespace's errors."""
import types


class Meta(type):
    @classmethod
    def __prepare__(metacls, name, bases, **kwds):
        return {"prepared": sorted(kwds)}

    def __new__(metacls, name, bases, namespace, **kwds):
        cls = super().__new__(metacls, name, bases, dict(namespace))
        cls.new_kwds = kwds
        return cls

    def __init__(cls, name, bases, namespace, **kwds):
        super().__init__(name, bases, namespace)
        cls.init_kwds = kwds


class Base:
    def __init_subclass__(cls, /, flavour=None, **kwds):
        super().__init_subclass__(**kwds)
        cls.flavour = flavour


def body(namespace):
    namespace["value"] = 5


made = types.new_class("Made", (Base,), {"flavour": "sweet"}, body)
print(made.flavour, made.value, made.__name__, made.__bases__, made.__module__)
made = types.new_class("Made", (), {"metaclass": Meta, "one": 1, "two": 2}, body)
print(type(made).__name__, made.prepared, made.new_kwds, made.init_kwds, made.value)
keywords = {"metaclass": Meta, "one": 1}
made = types.new_class("Other", (Base,), keywords)
print(keywords == {"metaclass": Meta, "one": 1}, made.new_kwds)
for arguments in ((("Bad", (Base,), {"unknown": 1})), ("Bad", (), {"unknown": 1}), ("Bad", (), {"metaclass": type, "x": 1})):
    try:
        types.new_class(*arguments)
    except TypeError as error:
        print(error)
print(types.new_class("Plain"), types.prepare_class("P", (Base,), {"flavour": 1, "metaclass": Meta}))
print(types.prepare_class("P")[0], types.resolve_bases((Base, list[int])))


class Plain:
    def __init__(self, value=0):
        self.value = value


class Callable:
    def __call__(self, value):
        return value * 2


print(Plain.__call__(3).value, Plain.__call__().value, type(Plain.__call__).__name__)
call = Plain.__call__
print(call(4).value, callable(call), call.__self__ is Plain, call.__name__)
print(Callable.__call__(Callable(), 4), type(Callable.__call__).__name__, hasattr(Plain(), "__call__"))
print(hasattr(Plain, "__call__"), "__call__" in vars(Plain), int.__call__("7"), type.__call__(Plain, 5).value)
print(repr(Plain.__call__).split(" at ")[0])

space = types.SimpleNamespace(a=1)
for action in (lambda: space.missing, lambda: delattr(space, "gone"), lambda: types.SimpleNamespace(1, 2),
               lambda: types.SimpleNamespace(5), lambda: space < 3, lambda: space(), lambda: space[1],
               lambda: len(space), lambda: space + 1, lambda: hash(space), lambda: types.SimpleNamespace({1: 2})):
    try:
        print(action())
    except Exception as error:
        print(type(error).__name__, error)
print(repr(space), type(space), type(space).__name__, type(space).__module__, space == types.SimpleNamespace(a=1))


class Named(types.SimpleNamespace):
    pass


try:
    Named(b=2).missing
except AttributeError as error:
    print(error, repr(Named(b=2)))
