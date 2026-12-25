"""Which of the objects in types take a weak reference, and which bound methods are equal."""
import types
import weakref


class Pair:
    __slots__ = ("first", "__weakref__")

    def method(self):
        return self


class Named(types.SimpleNamespace):
    pass


class Slotted(types.SimpleNamespace):
    __slots__ = ()


def generator():
    yield 1


async def coroutine():
    pass


def closure(value):
    return lambda: value


def frame():
    try:
        raise ValueError
    except ValueError as error:
        return error.__traceback__


running = coroutine()
trace = frame()
objects = {
    "SimpleNamespace": types.SimpleNamespace(a=1), "Named": Named(a=1), "Slotted": Slotted(a=1),
    "MappingProxyType": types.MappingProxyType({}), "GenericAlias": list[int], "Union": int | str,
    "cell": closure(5).__closure__[0], "code": frame.__code__, "traceback": trace, "frame": trace.tb_frame,
    "method": Pair().method, "builtin": len, "builtin method": [].append, "method-wrapper": (5).__add__,
    "class call": Pair.__call__, "wrapper_descriptor": int.__add__, "method_descriptor": str.upper,
    "getset": types.FunctionType.__dict__["__code__"],
    "member": Pair.__dict__["first"], "module": types, "generator": generator(), "coroutine": running,
    "DynamicClassAttribute": types.DynamicClassAttribute(len),
}
for name, value in objects.items():
    try:
        reference = weakref.ref(value)
        print(name, reference() is value)
    except TypeError as error:
        print(name, "TypeError", error)
running.close()

pair = Pair()
other = Pair()
call = Pair.__call__
print("equal", Pair.__call__ == Pair.__call__, hash(Pair.__call__) == hash(call), Pair.__call__ != call, len({Pair.__call__, call}))
print("equal", Pair.__call__ == Named.__call__, Pair.__call__ == Pair.__repr__, Pair.__call__ == 5, Pair.__call__ is call)
print("equal", (5).__add__ == (5).__add__, "a".__add__ == "b".__add__, pair.__eq__ == pair.__eq__, pair.__eq__ == other.__eq__)
print("equal", pair.method == pair.method, pair.method == other.method, [].append == [].append, "a".upper == "a".upper)
print("equal", int.__add__ == int.__add__, str.upper == str.upper, len == len, dict.fromkeys == dict.fromkeys)
print("equal", type.__call__ == type.__call__, type.__call__.__get__(Pair) == call, call.__self__ is Pair)
print("same", type.__call__ is type.__call__, type.mro is type.mro, repr(type.__call__), repr(type.mro))
print("same", type(Pair).__call__ is type.__call__, type(call), type(type.__call__))
