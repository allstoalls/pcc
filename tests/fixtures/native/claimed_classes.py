"""Objects whose ``__class__`` is not their type: isinstance believes both."""
import collections.abc
import weakref


class C:
    pass


class Text(str):
    pass


class Table(dict):
    pass


class Failure(ValueError):
    pass


class Claims:
    def __init__(self, cls):
        self.cls = cls

    @property
    def __class__(self):
        return self.cls

    def items(self):
        return [("k", 1)]

    def __iter__(self):
        return iter("xyz")


class Hooked:
    def __getattribute__(self, name):
        if name == "__class__":
            return C
        return object.__getattribute__(self, name)


class Broken:
    error = AttributeError

    @property
    def __class__(self):
        raise self.error("no")


def kind(x):
    if isinstance(x, dict):
        return "dict", list(x.items()), [k for k in x]
    if isinstance(x, ValueError):
        return "error"
    if isinstance(x, C):
        return "C"
    if isinstance(x, collections.abc.Mapping):
        return "mapping"
    return "other"


for claimed in (dict, ValueError, C, collections.abc.Mapping, collections.OrderedDict, int):
    value = Claims(claimed)
    print(value.__class__ is claimed, type(value) is Claims, isinstance(value, Claims), isinstance(value, claimed), kind(value))
print(Hooked().__class__, isinstance(Hooked(), C), isinstance(Hooked(), Hooked), kind(Hooked()))
print(object.__getattribute__(Hooked(), "__class__") is Hooked)
print(kind(Broken()), isinstance(Broken(), Broken))
Broken.error = RuntimeError
for check in (lambda: kind(Broken()), lambda: isinstance(Broken(), dict), lambda: isinstance(Broken(), (dict, C))):
    try:
        print("no error", check())
    except RuntimeError as error:
        print("RuntimeError", error)

kept = [C(), Table(a=1), Failure("x")]
proxies = [weakref.proxy(value) for value in kept]
for value in proxies:
    print(kind(value), value.__class__.__name__, type(value) is weakref.ProxyType)
del kept, value
for value in proxies:
    try:
        print("alive", kind(value))
    except ReferenceError as error:
        print("ReferenceError", error)
