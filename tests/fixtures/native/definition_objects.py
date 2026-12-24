"""Code objects, closures, frames of suspended functions, and the descriptors
in the dictionaries of builtin classes, printed for comparison with CPython."""
import abc
import operator
import sys
import types


def show(name, call):
    try:
        print(name, call())
    except Exception as error:
        print(name, type(error).__name__, error)


def keep(function):
    return function


def plain(a, /, b, *c, d=1, **e):
    "doc"
    return a


@keep
def decorated():
    pass


class Methods:
    def method(self):
        pass

    @property
    def size(self):
        return 1

    @keep
    async def later(self):
        pass


def outer(z):
    def inner():
        return z

    def gen():
        yield z

    return inner, gen, (lambda q: q + z)


print("-- code")
for function in (plain, decorated, Methods.method, Methods.size.fget, Methods.later, *outer(1)):
    code = function.__code__
    print(code.co_name, code.co_qualname, code.co_firstlineno, hex(code.co_flags), code.co_varnames, code.co_argcount,
          code.co_posonlyargcount, code.co_kwonlyargcount, code.co_freevars, code.co_filename == __file__)
print(plain.__code__ is plain.__code__, type(plain.__code__) is types.CodeType, outer(1)[0].__code__ is outer(2)[0].__code__)
changed = plain.__code__.replace(co_name="other", co_firstlineno=7)
print(changed.co_name, changed.co_firstlineno, changed.co_varnames, changed is plain.__code__)
show("code", lambda: setattr(plain, "__code__", 3))

print("-- closures")


def variables():
    x = 1
    k = 2

    def reads():
        return x

    def recurses(n):
        return recurses(n - 1) if n else late

    late = 3

    def writes():
        nonlocal k
        k += 5

    def nests():
        def deep():
            return k
        return deep

    return reads, recurses, writes, nests


class Holder:
    def make(self):
        value = 1

        def held():
            return value, self
        return held

    def named(self):
        return __class__


def show_cells(function):
    cells = function.__closure__
    names = function.__code__.co_freevars
    print(function.__qualname__, names, [type(cell.cell_contents).__name__ for cell in cells or ()], cells is None)


reads, recurses, writes, nests = variables()
for function in (reads, recurses, writes, nests, nests(), Holder().make(), Holder.named, plain):
    show_cells(function)
print(writes.__closure__[0].cell_contents, writes(), writes.__closure__[0].cell_contents, nests()())
nests.__closure__[0].cell_contents = 40
print(nests()(), writes(), nests()(), nests.__closure__[0] is nests.__closure__[0])
empty = types.CellType()
show("empty", lambda: empty.cell_contents)
full = types.CellType(3)
print(full.cell_contents, full == types.CellType(3), full < types.CellType(4))
del full.cell_contents
print(full == empty)
again = types.FunctionType(reads.__code__, globals(), "again", None, (types.CellType(9),))
print(again(), again.__name__, again.__qualname__, again.__globals__ is globals())
copied = types.FunctionType(plain.__code__, globals(), None, (5,), None, {"d": 6})
print(copied(1), copied.__defaults__, copied.__kwdefaults__, copied.__name__)
show("closure", lambda: types.FunctionType(reads.__code__, globals()))
show("closure", lambda: types.FunctionType(reads.__code__, globals(), None, None, (types.CellType(1), types.CellType(2))))

print("-- suspended")


def generator():
    received = yield 1
    yield received


async def coroutine():
    return 1


@types.coroutine
def older():
    received = yield "older"
    return received


def not_awaitable():
    yield


class Iterates:
    def __init__(self, value):
        self.value = value

    def __await__(self):
        return self.value


async def waits(value):
    return await value


def run(coro):
    try:
        while True:
            print("yields", coro.send(5))
    except StopIteration as stop:
        return stop.value
    finally:
        coro.close()


running = generator()
print(running.gi_code is generator.__code__, running.gi_frame.f_code is generator.__code__,
      running.gi_frame.f_lineno - generator.__code__.co_firstlineno, running.gi_frame.f_back)
next(running)
print(running.gi_frame.f_lineno - generator.__code__.co_firstlineno, running.gi_frame.f_globals is globals())
running.close()
print(running.gi_frame, running.gi_code.co_name)
waiting = coroutine()
print(waiting.cr_code is coroutine.__code__, waiting.cr_frame.f_code.co_name)
waiting.close()
print(waiting.cr_frame)
print(hex(older.__code__.co_flags), hex(older().gi_code.co_flags), older().gi_code is older.__code__)
first = waits(older())
print(first.send(None))
show("sent", lambda: run(first))
for value in (not_awaitable(), 3, None, [1], Iterates([1]), Iterates(iter([1, 2])), Iterates(older())):
    show(type(value).__name__, lambda: run(waits(value)))

print("-- builtin classes")
for owner, name in (
    (type, "__name__"), (type, "__annotations__"), (type, "__mro__"), (types.FunctionType, "__code__"),
    (types.FunctionType, "__globals__"), (types.GeneratorType, "gi_frame"), (types.CodeType, "co_name"),
    (types.MethodType, "__func__"), (BaseException, "args"), (property, "fget"), (OSError, "errno"),
    (types.TracebackType, "tb_next"), (object, "__class__"),
):
    member = owner.__dict__[name]
    print(repr(member), type(member).__name__, member.__name__, member.__qualname__, member.__objclass__ is owner)
print(type.__dict__["__name__"].__get__(int), type.__dict__["__mro__"].__get__(Methods))
print(types.FunctionType.__dict__["__code__"].__get__(plain) is plain.__code__)
types.FunctionType.__dict__["__name__"].__set__(decorated, "renamed")
print(decorated.__name__)
show("receiver", lambda: types.FunctionType.__dict__["__code__"].__get__(1))
print(isinstance(types.FunctionType.__dict__["__code__"], types.GetSetDescriptorType),
      isinstance(types.FunctionType.__dict__["__globals__"], types.MemberDescriptorType))
for function in (tuple.index, range.index, type.mro, type.__subclasses__, list.append, object.__reduce__, object.__init__):
    print(function, function.__qualname__, function.__objclass__)
print(len.__self__.__name__ if hasattr(len, "__self__") else "builtins")

print("-- small attributes")


class Abstract(abc.ABC):
    @property
    @abc.abstractmethod
    def value(self): ...

    @staticmethod
    @abc.abstractmethod
    def helper(): ...


print(plain.__type_params__, Methods.__type_params__, int.__type_params__)
for owner, name in ((Abstract, "value"), (Methods, "size"), (Abstract, "helper")):
    member = owner.__dict__[name]
    print(name, member.__isabstractmethod__, getattr(member, "__name__", None))
show("property", lambda: property().__name__)
print([bool(kind.__flags__ & 1 << 20) for kind in (Abstract, Methods)],
      [bool(kind.__flags__ & 1 << 10) for kind in (int, bool, Methods, type(None), range)],
      [bool(kind.__flags__ & 1 << 9) for kind in (int, Methods)],
      [kind.__flags__ >> 24 & 0xFF for kind in (int, bool, list, tuple, bytes, str, dict, ValueError, type, float)])

module = types.ModuleType("module")
print(module.__annotations__, module.__annotate__, sorted(module.__dict__))
module.__annotate__ = lambda format: {"a": format}
print(module.__annotations__, "__annotate__" in module.__dict__)
module.__annotations__ = 3
print(module.__annotations__, module.__annotate__)
show("module", lambda: setattr(module, "__annotate__", 3))
show("module", lambda: delattr(module, "__annotate__"))
del module.__annotations__
show("module", lambda: delattr(module, "__annotations__"))
plain.__annotate__ = lambda format: {"a": format}
print(plain.__annotations__, plain.__annotate__ is None)
plain.__annotations__ = {"b": 1}
print(plain.__annotations__, plain.__annotate__)
plain.__annotate__ = lambda format: 1
show("function", lambda: plain.__annotations__)
for name, value in (("__annotate__", 3), ("__annotations__", 3), ("__annotations__", None)):
    show(name, lambda: setattr(plain, name, value))
show("delete", lambda: delattr(plain, "__annotate__"))
print(plain.__annotations__)

print("-- length hints")
table = {1: 2, 3: 4}
for iterator in (iter([1, 2]), iter((1, 2)), iter("ab"), iter("\xe9"), iter(b"ab"), iter(bytearray(b"a")),
                 iter(memoryview(b"ab")), iter(table), iter(table.values()), iter(table.items()), reversed(table),
                 reversed(table.values()), iter({1, 2}), iter(int, 1), iter(range(3)), reversed([1, 2]),
                 reversed((1, 2)), enumerate([1]), zip([1]), (x for x in [1])):
    before = operator.length_hint(iterator, -1)
    next(iterator, None)
    print(type(iterator).__name__, hasattr(type(iterator), "__length_hint__"), before, operator.length_hint(iterator, -1))
items = [1, 2, 3]
iterator = iter(items)
next(iterator)
items.clear()
print(iterator.__length_hint__())


class Slots:
    __slots__ = ("b", "a", "__weakref__")

    def __init__(self):
        self.a = 1


class SameSlots:
    __slots__ = Slots.__slots__

    def total(self):
        return self.a + 1


changing = Slots()
changing.__class__ = SameSlots
print(changing.total(), type(changing).__name__)
