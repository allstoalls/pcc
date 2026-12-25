"""The typing module in source that a running program gets."""
import dataclasses  # source that runs can import what the program links
import typing

SOURCES = {
    "generic": '''
from typing import Generic, TypeVar
T = TypeVar("T")
K = TypeVar("K", int, str)
B = TypeVar("B", bound="Box", covariant=True)
class Box(Generic[T]):
    def __init__(self, value):
        self.value = value
box = Box[int](3)
print(box.value, Box[int], Box.__parameters__, Box.__orig_bases__, box.__orig_class__, Box[T][str])
class Named(Box[str], Generic[K]):
    pass
print(Named("x").value, Named.__orig_bases__, Named.__parameters__, Named.__mro__[1] is Box, Named[int])
print(T, B, T.__module__, K.__constraints__, B.__bound__, B.__covariant__, isinstance(box, Box))
for text in ("Box[int, str]", "Generic[int]", "class A(Generic): pass", "class A(Generic[T], Generic[K]): pass"):
    try:
        exec(text)
    except TypeError as error:
        print(error)
''',
    "protocol": '''
from typing import Protocol, runtime_checkable, get_protocol_members, is_protocol, SupportsInt
@runtime_checkable
class Sized(Protocol):
    def size(self): ...
@runtime_checkable
class Labelled(Protocol):
    label: "str"
class Has:
    label = "has"
    def size(self): return 1
class Both(Sized, Protocol):
    def other(self) -> int: return 2
class Plain(Both):
    pass
print(isinstance(Has(), Sized), isinstance(3, Sized), issubclass(Has, Sized), issubclass(int, Sized))
print(isinstance(Has(), Labelled), isinstance(3, Labelled), isinstance(3, SupportsInt))
print(sorted(get_protocol_members(Both)), is_protocol(Both), is_protocol(Plain), Plain().other())
for attempt in (lambda: Sized(), lambda: isinstance(1, Both), lambda: issubclass(Has, Labelled),
                lambda: runtime_checkable(Has)):
    try:
        print(attempt())
    except TypeError as error:
        print(error)
''',
    "named tuple": '''
from typing import NamedTuple
class P(NamedTuple):
    """A point."""
    x: int
    y: int = 2
    z: None = None
    def total(self): return self.x + self.y
p = P(1)
print(p, p.total(), P._fields, P._field_defaults, p._replace(y=5), P.__annotations__, P.__doc__)
print(P.__bases__, P.__orig_bases__ == (NamedTuple,), P.__module__, P.__name__, isinstance(p, tuple), P.__match_args__)
class Late(NamedTuple):
    other: "Unknown"
    many: list[Later]
print(Late._fields)
class Child(P):
    def twice(self): return self.total() * 2
print(Child(4).twice(), Child(4))
Made = NamedTuple("Made", [("a", int), ("b", str)])
print(Made(1, "b"), Made.__annotations__, Made.__module__)
for text in ("class A(NamedTuple):\\n x: int = 1\\n y: int", "class A(NamedTuple, P): pass",
             "class A(NamedTuple):\\n x: int\\n _fields = 1", "class A(NamedTuple):\\n x: 1"):
    try:
        exec(text)
    except (TypeError, AttributeError) as error:
        print(type(error).__name__, error)
''',
    "typed dict": '''
from typing import Annotated, NotRequired, ReadOnly, Required, TypedDict, is_typeddict, get_type_hints
class M(TypedDict, total=False):
    """A movie."""
    a: Required[int]
    b: str
    c: Annotated[ReadOnly[int], "note"]
class N(M):
    d: NotRequired[int]
    e: "int"
print(M(a=1), N(a=1, d=2) == {"a": 1, "d": 2}, type(M(a=1)), M.__total__, N.__total__, M.__doc__)
for kind in (M, N):
    print(kind, sorted(kind.__required_keys__), sorted(kind.__optional_keys__), sorted(kind.__readonly_keys__),
          sorted(kind.__mutable_keys__), list(kind.__annotations__), kind.__bases__)
print(M.__orig_bases__ == (TypedDict,), N.__orig_bases__, is_typeddict(M), is_typeddict(dict), M.__closed__, M.__extra_items__, get_type_hints(N))
class C(TypedDict, closed=True):
    x: int
F = TypedDict("F", {"x": int, "not a name": NotRequired[str]}, extra_items=int)
print(C.__closed__, F.__extra_items__, F.__optional_keys__, F.__module__, F.__annotations__)
for text in ("isinstance({}, M)", "class A(TypedDict, dict): pass", "class A(M):\\n a: ReadOnly[int]",
             "TypedDict('A', {}, closed=True, extra_items=int)", "class A(TypedDict):\\n x: 3"):
    try:
        exec(text)
    except TypeError as error:
        print(error)
''',
    "generic tuples and dicts": '''
from typing import Generic, NamedTuple, TypedDict, TypeVar
T = TypeVar("T")
class G(NamedTuple, Generic[T]):
    x: T
    y: int = 0
g = G(1)
print(g, G[int], G.__bases__, G.__parameters__, G[int](5), G.__orig_bases__ == (NamedTuple, Generic[T]), G.__mro__)
print(isinstance(g, Generic), isinstance(g, tuple), hash(g) == hash((1, 0)), g == (1, 0), g._replace(x=2))
class S[K](NamedTuple):
    k: K
    n: int = 3
print(S("a"), S[str], S.__type_params__, S.__bases__, S._fields)
class D(TypedDict, Generic[T]):
    a: T
print(D(a=1), D[int], D.__parameters__, D.__bases__, D[int](a=2), D.__annotations__)
class E(D[int], total=False):
    b: str
print(E(a=1), E.__annotations__, E.__orig_bases__, E.__parameters__, E.__bases__, E.__optional_keys__)
class F[K](TypedDict):
    k: K
print(F(k=1), F[str], F.__type_params__, F.__bases__, F.__orig_bases__[1])
''',
    "forms": '''
import typing
from typing import *
print(get_args(Annotated[int, "m"]), Literal[1, "a"], Optional[int], Union[int, str], Callable[[int], str])
print(List[int], Dict[str, int], Tuple[int, ...], Type[int], Deque[int], DefaultDict, ContextManager[int], Pattern[str])
print(get_origin(List[int]), get_origin(Iterable[int]), get_args(Callable[[int], str]), Any, ClassVar[int], Final[int])
UserId = NewType("UserId", int)
Args = ParamSpec("Args")
Many = TypeVarTuple("Many")
Alias = TypeAliasType("Alias", list[int])
print(UserId(5), UserId, UserId.__module__, UserId.__supertype__, Args, Args.args, Many, Unpack[Many], Alias.__value__)
print(Args.__module__, Many.__module__, Alias.__module__, Concatenate[int, Args], cast(int, "x"), TYPE_CHECKING)
@overload
def f(x: int) -> int: ...
@overload
def f(x: str) -> str: ...
@final
def f(x): return x
print(f(1), [one.__annotations__ for one in get_overloads(f)], f.__final__)
print(assert_type(1, int), Text, AnyStr, no_type_check(f) is f, Self, Never, NoReturn)
print(typing.List is List, typing.__name__, len(typing.__all__), "Generic" in dir(typing), hasattr(typing, "nothing"))
try:
    from typing import nothing
except ImportError as error:
    print(str(error).partition(" (")[0])
try:
    typing.nothing
except AttributeError as error:
    print(error)
''',
    "hints": '''
import typing
from typing import ClassVar, ForwardRef, get_type_hints
class H:
    a: "int"
    b: ClassVar["list[H]"] = []
    def m(self, x: "str" = None, *rest: int) -> "H": ...
print(get_type_hints(H, {"H": H}), get_type_hints(H.m, {"H": H}))
print(get_type_hints(H, {"H": H}, include_extras=True), typing.evaluate_forward_ref(ForwardRef("int")))
class Q[T]:
    x: T
    y: "T"
print(get_type_hints(Q), Q.__type_params__, Q.__type_params__[0].__module__)
from dataclasses import dataclass, fields
@dataclass
class D:
    x: int
    y: ClassVar[int] = 1
    z: typing.Any = None
print(D(1), [one.name for one in fields(D)])
''',
}


def report():
    for name, source in SOURCES.items():
        print("==", name)
        exec(source, {"__name__": "running"})


report()
names = {}
exec("import typing\nfrom typing import NamedTuple, Generic, Optional", names)
print(names["NamedTuple"] is typing.NamedTuple, names["Generic"] is typing.Generic, names["Optional"] is typing.Optional)


class Here(typing.NamedTuple):
    x: int


exec("class There(Here):\n    y = 1\nprint(There(3), There.y)", {"Here": Here, "__name__": "running"})
