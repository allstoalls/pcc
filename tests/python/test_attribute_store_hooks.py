"""``__setattr__`` and ``__delattr__`` of the receiver's class, and frozen dataclasses."""
from __future__ import annotations

import subprocess

import pytest

from pcc.frontends.python.pipeline import compile_python
from tests.python.test_unproven_receiver_field_access import _functions, _run_both, _write


_CLASSES = '''
log = []


class Base:
    def __init__(self, n: int, label: str = "b") -> None:
        self.n = n
        self.label = label

    def bump(self):
        self.n += 1
        return self.n

    def drop(self):
        del self.label

    def pair(self, a, b):
        self.n, self.label = a, b


class Logged(Base):
    def __setattr__(self, name, value):
        log.append(("set", name, value))
        super().__setattr__(name, value)

    def __delattr__(self, name):
        log.append(("del", name))
        super().__delattr__(name)


class Wrapped(Base):
    def __setattr__(self, name, value):
        object.__setattr__(self, name, ("w", value))


class ViaDict:
    n: int

    def __setattr__(self, name, value):
        self.__dict__[name] = ("d", value)


class Refuses:
    def __init__(self):
        object.__setattr__(self, "n", 1)

    def __setattr__(self, name, value):
        raise AttributeError("read-only " + name)

    def __delattr__(self, name):
        raise TypeError("no delete " + name)

    def change(self):
        self.n = 2


class Private:
    def __init__(self):
        self.__secret = 1

    def __setattr__(self, name, value):
        log.append(name)
        object.__setattr__(self, name, value)


class Slotted:
    __slots__ = ("a", "b")

    def __init__(self):
        self.a = 1

    def __setattr__(self, name, value):
        log.append(("slot", name))
        super().__setattr__(name, value)


class Prop:
    @property
    def v(self):
        return self._v

    @v.setter
    def v(self, value):
        self._v = value * 2

    @v.deleter
    def v(self):
        self._v = 0

    def own(self, value):
        self.v = value
        del self.v


class PropLogged(Prop):
    def __setattr__(self, name, value):
        log.append(("prop", name))
        super().__setattr__(name, value)

    def __delattr__(self, name):
        log.append(("prop del", name))
        super().__delattr__(name)


class NoneHook:
    __setattr__ = None


class GrandChild(Logged):
    def __init__(self):
        super().__init__(5)
        self.extra = "x"
'''
_NAMES = ("Base, GrandChild, Logged, NoneHook, Private, Prop, PropLogged, Refuses, Slotted, "
          "ViaDict, Wrapped, log")

_SHOW = '''
def show(tag, f):
    log.clear()
    try:
        print(tag, f())
    except Exception as e:
        print(tag, type(e).__name__, e)
    print("   ", log)


def state(o):
    return sorted(vars(o).items())
'''

_HOOKS = _SHOW + '''
import copy


def plain(o):
    o.n = 7
    return o.n


def hinted(o: Base):
    o.n = 8
    return o.n


def deleted(o: Base):
    del o.label
    return hasattr(o, "label")


def prop(p):
    p.v = 4
    p.own(6)
    return p.v, state(p)


show("init", lambda: state(Logged(1)))
show("bump", lambda: Logged(1).bump())
show("drop", lambda: Logged(1).drop())
show("pair", lambda: Logged(1).pair(3, 4))
show("grand", lambda: state(GrandChild()))
show("wrapped", lambda: state(Wrapped(1)))
show("refuses", lambda: Refuses().change())
show("refuses del", lambda: delattr(Refuses(), "n"))
show("private", lambda: state(Private()))
show("slotted", lambda: Slotted().a)
show("slotted other", lambda: setattr(Slotted(), "other", 1))
show("slotted object", lambda: object.__setattr__(Slotted(), "other", 1))
show("no hook", lambda: plain(NoneHook()))
show("property", lambda: prop(Prop()))
show("hooked property", lambda: prop(PropLogged()))
for f in (plain, hinted):
    for make in (lambda: Base(1), lambda: Logged(1), lambda: Wrapped(1), ViaDict, Refuses):
        show(f.__name__, lambda: f(make()))
show("del", lambda: deleted(Logged(1)))
show("del base", lambda: deleted(Base(1)))
show("setattr()", lambda: setattr(Logged(1), "dyn", 5))
show("delattr()", lambda: delattr(Logged(1), "label"))
show("missing", lambda: delattr(Logged(1), "nope"))
show("copy", lambda: state(copy.copy(Logged(1))))
show("deepcopy", lambda: state(copy.deepcopy(Logged(1))))
show("unbound", lambda: Logged.__setattr__(Logged(1), "n", 3))
show("object", lambda: object.__setattr__(Logged(1), "n", 3))
show("object del", lambda: object.__delattr__(Logged(1), "n"))
show("object on a class", lambda: object.__setattr__(Logged, "n", 3))
'''

_LATE = _SHOW + '''
log = []


class Late:
    def __init__(self):
        self.n = 1

    def again(self):
        self.n = 2
        return self.n


class Child(Late):
    pass


def hook(self, name, value):
    log.append(("late", name))
    object.__setattr__(self, name, value * 10)


first = Child()
show("before", first.again)
Late.__setattr__ = hook
show("after", first.again)
show("new", lambda: Child().n)
del Late.__setattr__
show("removed", first.again)
made = type("Made", (Late,), {"__setattr__": hook})
show("type()", lambda: (made().again(), vars(made())))
unhooked = type("Unhooked", (Late,), {})
show("type() without a hook", lambda: (unhooked().again(), vars(unhooked())))


def forbid(cls):
    def refuse(self, name, value):
        raise AttributeError("immutable")
    cls.__setattr__ = refuse
    return cls


@forbid
class Decorated:
    def __init__(self):
        self.n = 1


show("decorated", Decorated)


class Counter:
    """A hook that stores another type than the declared one."""

    def __init__(self) -> None:
        self.count: int = 0
        self.rate: float = 0.5

    def __setattr__(self, name, value):
        object.__setattr__(self, name, "<" + str(value) + ">")

    def own(self):
        return self.count, self.rate


def reads(c: Counter):
    c.count = 4
    return c.count, c.rate, c.own()


show("another type", lambda: reads(Counter()))


released = []


class Noisy:
    def __init__(self, label) -> None:
        self.label = label

    def __del__(self) -> None:
        released.append(self.label)


class Closed:
    def __setattr__(self, name, value):
        raise AttributeError(name)

    def keep(self, label):
        self.item = Noisy(label)


def keep(o, label):
    o.item = Noisy(label)


show("refused value", lambda: Closed().keep("own"))
show("refused value", lambda: keep(Closed(), "other"))
print(released)
'''

_META = '''
import enum
''' + _SHOW + '''
log = []


class Meta(type):
    def __setattr__(cls, name, value):
        log.append(("set", cls.__name__, name))
        super().__setattr__(name, value)

    def __delattr__(cls, name):
        log.append(("del", name))
        super().__delattr__(name)


class Base:
    pass


class C(metaclass=Meta):
    n = 1

    def set_it(self):
        type(self).n = 5
        C.m = 6

    @classmethod
    def by_cls(cls):
        cls.k = 7


class E(C):
    pass


class Closed(type):
    def __setattr__(cls, name, value):
        raise AttributeError("closed: " + name)


class D(metaclass=Closed):
    n = 1


class Color(enum.Enum):
    RED = 1
    BLUE = 2


def store(c):
    c.n = 2
    return c.n


def direct():
    C.n = 3
    return C.n


def inherited():
    E.n = 4
    return E.n, C.n


def closed():
    D.n = 3


def remove():
    C.tmp = 1
    del C.tmp
    return hasattr(C, "tmp")


def member():
    Color.RED = 5


def drop_member():
    del Color.RED


show("dynamic", lambda: store(C))
show("direct", direct)
show("inherited", inherited)
show("method", lambda: C().set_it())
show("class method", lambda: C.by_cls())
show("remove", remove)
show("setattr()", lambda: setattr(C, "z", 1))
show("closed", closed)
show("closed dynamic", lambda: store(D))
show("type.__setattr__", lambda: type.__setattr__(D, "n", 9))
print(D.n)
show("type.__delattr__", lambda: type.__delattr__(D, "gone"))
show("instance", lambda: store(C()))
show("enum", member)
show("enum del", drop_member)
show("enum setattr()", lambda: setattr(Color, "BLUE", 5))
show("enum delattr()", lambda: delattr(Color, "BLUE"))
show("enum other", lambda: setattr(Color, "note", "n"))
print(Color.RED.value, Color.BLUE.value, Color.note, sorted(Color.__members__))
print(type(C).__name__, [type(c).__name__ for c in (C, D, E, Base)])
'''

_FROZEN = '''
import copy
from dataclasses import FrozenInstanceError, dataclass, field, make_dataclass, replace


@dataclass(frozen=True)
class Point:
    x: int
    y: int = 0
    tags: tuple = field(default=(), compare=False)

    def move(self):
        self.x = 9

    def local(self):
        self.other = 9

    def drop(self):
        del self.x


@dataclass(frozen=True)
class Named(Point):
    name: str = "n"

    def __post_init__(self):
        object.__setattr__(self, "name", self.name.upper())


class Child(Point):
    def __init__(self):
        super().__init__(1, 2)
        self.extra = "e"


@dataclass(frozen=True)
class OwnInit:
    a: int

    def __init__(self, a):
        self.a = a


@dataclass(frozen=True, slots=True)
class Slim:
    a: int = 1


@dataclass
class Open:
    x: int = 0


@dataclass
class Hooked:
    x: int = 0

    def __setattr__(self, name, value):
        object.__setattr__(self, name, value + 100)


def show(tag, f):
    try:
        print(tag, f())
    except Exception as e:
        print(tag, type(e).__name__, type(e).__module__, e, isinstance(e, AttributeError))


def plain(o):
    o.x = 3
    return o.x


def hinted(o: Point):
    o.x = 4
    return o.x


def other(o):
    o.zzz = 1
    return o.zzz


def gone(o):
    del o.x


def bump(o):
    o.x += 1


def own_setattr():
    @dataclass(frozen=True)
    class A:
        x: int = 1

        def __setattr__(self, name, value):
            pass


def own_delattr():
    @dataclass(frozen=True)
    class A:
        x: int = 1

        def __delattr__(self, name):
            pass


for make in (lambda: Point(1), lambda: Named(1), Child, Open, Hooked):
    for f in (plain, hinted, other, gone):
        show(f.__name__ + " " + type(make()).__name__, lambda: f(make()))
show("move", lambda: Point(1).move())
show("move child", lambda: Child().move())
show("local", lambda: Point(1).local())
show("local child", lambda: Child().local())
show("drop", lambda: Point(1).drop())
show("bump", lambda: bump(Point(1)))
show("own init", lambda: OwnInit(1))
show("slots", lambda: setattr(Slim(), "a", 2))
show("slots del", lambda: delattr(Slim(), "a"))
show("named", lambda: Named(1, 2, (), "abc"))
show("child", lambda: (Child().x, Child().extra))
show("replace", lambda: replace(Point(1), y=5))
show("copy", lambda: copy.copy(Point(1, 2)))
show("deepcopy", lambda: copy.deepcopy(Point(1, 2, ([1],))))
show("hash", lambda: hash(Point(1, 2)) == hash(Point(1, 2)))
show("force", lambda: object.__setattr__(Point(1), "x", 3))
show("own __setattr__", own_setattr)
show("own __delattr__", own_delattr)
made = make_dataclass("Made", [("x", int)], frozen=True)
show("made", lambda: made(4).x)
show("made store", lambda: plain(made(4)))
try:
    Point(1).x = 2
except FrozenInstanceError as e:
    print("caught", e, e.args, type(e).__qualname__)
print("__setattr__" in vars(Point), "__delattr__" in vars(Point), "__setattr__" in vars(Child))
print(FrozenInstanceError.__mro__[1:3])
'''


_FROZEN_FIELD_KINDS = '''
import copy
from dataclasses import KW_ONLY, InitVar, dataclass, field, fields, replace
from typing import ClassVar


@dataclass(frozen=True)
class Item:
    name: str
    scale: InitVar[int] = 2
    kind: ClassVar[str] = "item"
    size: int = field(init=False, default=7)
    tags: list = field(init=False, default_factory=list)
    late: int = field(init=False)
    _: KW_ONLY
    note: str = "n"

    def __post_init__(self, scale):
        object.__setattr__(self, "late", scale * 10)


class Plain(Item):
    pass


LIMIT = 11


@dataclass(frozen=True)
class Child(Item):
    limit: int = LIMIT
    __hidden: int = 3
    extra: int = 4


@dataclass
class Logged:
    a: int
    b: InitVar[int] = 5
    c: int = field(init=False)
    d: int = field(init=False, default=1)
    e: list = field(init=False, default_factory=list)

    def __setattr__(self, name, value):
        print("set", name, value)
        object.__setattr__(self, name, value)

    def __post_init__(self, b):
        self.c = b + self.a


def attempt(label, action):
    try:
        print(label, action())
    except Exception as error:
        print(label, type(error).__name__, error)


def store(o, name):
    setattr(o, name, 1)
    return getattr(o, name)


def remove(o, name):
    delattr(o, name)
    return "removed"


def direct(o: Item):
    o.name = "changed"
    return o.name


NAMES = ("name", "scale", "kind", "size", "tags", "late", "note", "other", "_Child__hidden", "extra")
for o in (Item("a"), Plain("p", 3), Child("c", 4, note="k")):
    print(type(o).__name__, o, o.late, o.kind, o.tags, [f.name for f in fields(o)])
    for name in NAMES:
        attempt("store " + name, lambda: store(o, name))
        attempt("remove " + name, lambda: remove(o, name))
    attempt("direct", lambda: direct(o))

first = Item("r", 6)
attempt("replace", lambda: replace(first, name="s", scale=1))
attempt("replace late", lambda: replace(first, name="s", scale=1).late)
attempt("replace size", lambda: replace(first, scale=1, size=3))
attempt("copy", lambda: copy.copy(first))
logged = Logged(1)
logged.a = 9
print(logged, logged.c, logged.d)
attempt("replace logged", lambda: replace(logged, a=2, b=8))
'''


# No class body here gives a field a property: what the program installs later
# is known only when it runs.
_FIELD_CLASSES = '''
class Plain:
    def __init__(self, first, second: int):
        self.first = first
        self.second = second

    def get(self):
        return self.first, self.second

    def put(self, value):
        self.first = value
        self.second = 8

    def drop(self):
        del self.first


class Below(Plain):
    pass


class Empty:
    pass
'''

_FIELDS = '''
class Data:
    def __get__(self, obj, owner):
        return "data"

    def __set__(self, obj, value):
        print("data set", value)


class OnlyDelete:
    def __delete__(self, obj):
        print("only delete")


class Reader:
    def __get__(self, obj, owner):
        return "reader"


def attempt(label, function):
    try:
        print(label, function())
    except AttributeError as error:
        print(label, type(error).__name__, error)


def exercise(label, make, old):
    def run():
        o = make("a", 1)
        first = o.get()
        o.put("b")
        return first, o.get(), sorted(vars(o))

    attempt(label, run)
    attempt(label + " delete", lambda: make("a", 1).drop())
    attempt(label + " old", old.get)
    attempt(label + " old put", lambda: old.put("c"))
    print(label, "old", sorted(vars(old).items()))


def install(cls, name, value):
    setattr(cls, name, value)


def forced(obj, value):
    return object.__setattr__(obj, "first", value)


# Warm one literal site, then change its descriptor and backing storage.
forced_obj = Below("o", 0)
for number in range(5):
    print(forced(forced_obj, number), forced_obj.first)
install(Plain, "first", Data())
print(forced(forced_obj, 5), forced_obj.first)
delattr(Plain, "first")
backing = vars(forced_obj)
for number in range(6, 10):
    print(forced(forced_obj, number), backing["first"], forced_obj.first)


full = property(lambda self: "full", lambda self, value: print("full set", value),
                lambda self: print("full delete"))
VALUES = (("full", full), ("data", Data()), ("only delete", OnlyDelete()), ("reader", Reader()),
          ("value", "text"))

for cls in (Plain, Below):
    exercise("start " + cls.__name__, cls, cls("o", 0))
# A subclass first: its base is not concerned.
for cls in (Below, Plain):
    for label, value in VALUES:
        for name in ("first", "second"):
            old, below = Plain("o", 0), Below("p", 0)
            install(cls, name, value)
            tag = cls.__name__ + " " + name + " " + label
            exercise(tag, Plain, old)
            exercise(tag + " below", Below, below)
            delattr(cls, name)
    exercise("gone " + cls.__name__, cls, cls("o", 0))

# The descriptor is older than the class that has the field.
install(Empty, "third", full)


class Third(Empty):
    def __init__(self):
        self.third = 3
        self.other = 4


print(Third().third, sorted(vars(Third())))


class ReadOnly:
    def __init__(self, n: int):
        self.n = n


install(ReadOnly, "n", property(lambda self: 5))


def refused(function):
    try:
        function()
    except AttributeError as error:
        # The name comes from __set_name__ or the getter in CPython.
        print(str(error).split("' of '")[1])


refused(lambda: ReadOnly(1))
refused(lambda: delattr(ReadOnly.__new__(ReadOnly), "n"))
'''


def test_a_store_through_self_asks_for_a_hook(tmp_path):
    functions = _functions(tmp_path, _write(tmp_path, "same", '''
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Frozen:
    x: int

    def move(self):
        self.x = 2


LIMIT = 7


@dataclass(frozen=True)
class Named:
    x: int = LIMIT
    y: int = field(default=LIMIT, init=False)


@dataclass
class Open:
    x: int
''', _CLASSES))
    for name in ("Base_bump", "Base___init__", "Frozen_move", "Open___init__"):
        body = functions["user_main_" + name]
        assert "@py_instance_assign_field_named(" in body, name
        assert "@py_instance_set_field" not in body, name
    # dataclass() stores the fields of a frozen instance through object.
    assert "@py_instance_set_field_named(" in functions["user_main_Frozen___init__"]
    assert "@py_instance_assign_field" not in functions["user_main_Frozen___init__"]
    # A default that only the run knows may be a descriptor: it is asked for by
    # name, still through object.
    named = functions["user_main_Named___init__"]
    assert named.count("@py_obj_generic_setattr(") == 2 and "@py_obj_setattr(" not in named
    # The hook runs before the property's own setter or deleter.
    own = functions["user_main_Prop_own"]
    assert "@py_obj_setattr(" in own and "@py_obj_delattr(" in own


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_stores_and_deletes_call_the_hook(tmp_path, threaded_pcc_runtime_archive, layout):
    names = _write(tmp_path, layout, _HOOKS, _CLASSES, _NAMES)
    _run_both(tmp_path, names, threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("layout", ("same", "imported"))
def test_a_later_descriptor_answers_for_a_field(tmp_path, threaded_pcc_runtime_archive, layout):
    names = _write(tmp_path, layout, _FIELDS, _FIELD_CLASSES, "Plain, Below, Empty")
    _run_both(tmp_path, names, threaded_pcc_runtime_archive)


@pytest.mark.integration
def test_hooks_follow_class_changes_and_own_their_values(tmp_path, threaded_pcc_runtime_archive):
    _run_both(tmp_path, _write(tmp_path, "same", _LATE, ""), threaded_pcc_runtime_archive)


@pytest.mark.integration
@pytest.mark.parametrize("program, module", (
    (_META, "enum"), (_FROZEN, "dataclasses"), (_FROZEN_FIELD_KINDS, "dataclasses"),
), ids=("metaclass", "frozen", "frozen field kinds"))
def test_hooks_of_library_classes(tmp_path, threaded_pcc_runtime_archive, program, module):
    names = _write(tmp_path, "same", program, "")
    _run_both(tmp_path, names, threaded_pcc_runtime_archive, (module,))


_NATIVE_ENTRIES = '''
from pcc import i64
from pcc.extern import c_obj, c_ptr, c_str, c_void, extern
from pcc.unsafe import calloc, store_i32

add_method = extern("py_class_add_method", (c_obj, c_str, c_ptr), c_void)


class Plain:
    pass


def register(tag: i64) -> None:
    code = calloc(i64(1), i64(64))
    store_i32(code, 8, tag)
    add_method(Plain, "entry", code)


for tag in (0x48000004, 0x7FFFFFFF, 0x10000):
    register(i64(tag))
print("registered")
'''


@pytest.mark.integration
def test_a_native_entry_is_not_read_as_an_object(tmp_path, threaded_pcc_runtime_archive):
    # A static method enters the method table as the address of its code. The
    # bytes at an object's type tag are instructions there: 0x48000004 is part
    # of "sub rsp, 0x400" and of the x86-64 instruction after it.
    source, output = tmp_path / "entries.py", tmp_path / "entries.out"
    source.write_text(_NATIVE_ENTRIES, encoding="utf-8")
    compile_python(
        str(source), str(output), backend="self", runtime_archive=str(threaded_pcc_runtime_archive),
    )
    result = subprocess.run([str(output)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, "registered\n", "")
