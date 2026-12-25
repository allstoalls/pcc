"""typing's readers of annotations, overloads and lazily evaluated type
parameters, printed for comparison with CPython."""
import annotationlib
import functools
import sys
import types
import typing
from annotationlib import Format, ForwardRef
from typing import (
    Annotated, Any, Callable, ClassVar, Generic, Optional, ParamSpec, TypedDict, TypeVar, TypeVarTuple, Union,
    evaluate_forward_ref, final, get_overloads, get_type_hints, no_type_check, overload, override,
)

module_level: "int" = 1
module_node: "Node"


def show(name, call):
    try:
        text = str(call())
    except Exception as error:
        print(name, type(error).__name__, error)
        return
    while " at 0x" in text:
        at = text.index(" at 0x")
        text = text[:at] + text[text.index(">", at):]
    print(name, text)


class Node:
    left: "Node | None"
    right: Annotated["Node", "meta"]
    count: "ClassVar[int]" = 0
    items: list["Node"]
    call: Callable[["Node"], "Optional[int]"]


class Child(Node):
    left: int
    extra: "Annotated[int, 1]"


def function(a: "Node", b: "int" = 1, *args: "str", key: Optional["Node"] = None, none: None = None) -> "None":
    pass


def undefined(a: Missing, b: "Missing", c: list["Missing"], d: Missing | int):
    pass


@functools.wraps(function)
def wrapper(*args, **kwargs):
    pass


class Movie(TypedDict, total=False):
    name: "str"
    node: Node


def generic[T, *Ts, **P](a: T, b: "T", c: tuple[*Ts], d: Callable[P, int]) -> "list[T]":
    pass


class Box[T]:
    value: "T"
    other: T

    def get(self, other: "T") -> T:
        return other


@no_type_check
def unchecked(a: "nothing at all"):
    pass


print("-- hints")
for owner in (Node, Child, function, wrapper, Movie, Box, Box.get, generic, unchecked, types.SimpleNamespace, int):
    show(getattr(owner, "__name__", owner), lambda: get_type_hints(owner))
    show("extras", lambda: get_type_hints(owner, include_extras=True))
show("module", lambda: get_type_hints(sys.modules[__name__]))
show("undefined", lambda: get_type_hints(undefined))
show("no annotations", lambda: get_type_hints(1))
show("builtin", lambda: get_type_hints(len))
show("instance", lambda: get_type_hints(types.SimpleNamespace(__annotations__={"a": "int"})))
show("given", lambda: get_type_hints(undefined, globals(), {"Missing": str}))
show("given", lambda: get_type_hints(undefined, {"Missing": bytes, "int": int}))
show("forward", lambda: get_type_hints(undefined, format=Format.FORWARDREF))
show("string", lambda: get_type_hints(undefined, format=Format.STRING))
show("string", lambda: get_type_hints(Child, format=Format.STRING))
show("extras", lambda: get_type_hints(Child, format=Format.FORWARDREF, include_extras=True))


def local():
    class Inner:
        own: "Inner"
        base: "Node"
    show("local", lambda: get_type_hints(Inner))
    show("local", lambda: get_type_hints(Inner, localns=locals()))
    show("local", lambda: get_type_hints(Inner, localns={"Inner": Inner}))


local()

print("-- forward references")
reference = ForwardRef("Node | list['Child']")
show("evaluate", lambda: evaluate_forward_ref(reference, globals=globals()))
show("evaluate", lambda: reference.evaluate(globals=globals()))
show("owner", lambda: evaluate_forward_ref(ForwardRef("Node"), owner=function))
show("missing", lambda: evaluate_forward_ref(ForwardRef("Missing"), owner=function))
show("forward", lambda: evaluate_forward_ref(ForwardRef("list[Missing]"), owner=function, format=Format.FORWARDREF))
show("string", lambda: evaluate_forward_ref(ForwardRef("list[Missing]"), format=Format.STRING))
show("recursive", lambda: evaluate_forward_ref(ForwardRef("A"), globals={"A": ForwardRef("B"), "B": ForwardRef("A")}))
show("type params", lambda: evaluate_forward_ref(ForwardRef("T"), owner=Box))
show("module", lambda: ForwardRef("module_level", module=__name__).evaluate())
print(List := typing.List["Node"], List.__args__[0] == ForwardRef("Node"), type(List.__args__[0]) is ForwardRef)
print(typing.ForwardRef is ForwardRef, Optional["Node"], Union["Node", int])

print("-- decorators")


@overload
def many(a: int) -> int: ...
@overload
def many(a: str) -> str: ...
def many(a):
    return a


class Methods:
    @overload
    def method(self, a: int) -> int: ...
    @overload
    def method(self, a: str) -> str: ...
    def method(self, a):
        return a

    @final
    def last(self):
        pass

    @override
    def __repr__(self):
        return "Methods"


@final
class Closed:
    pass


def nothing():
    pass


for owner in (many, Methods.method, nothing):
    found = get_overloads(owner)
    print(owner.__qualname__, len(found), [(item.__name__, item.__annotations__) for item in found])
show("call", lambda: get_overloads(many)[0](1))
print(Methods.last.__final__, Closed.__final__, Methods.__repr__.__override__, unchecked.__no_type_check__)
typing.clear_overloads()
print(get_overloads(many))

print("-- type parameters")
T = TypeVar("T")
Bound = TypeVar("Bound", bound="Node")
Choice = TypeVar("Choice", int, str)
P = ParamSpec("P")
Ts = TypeVarTuple("Ts")
ByModule = typing.TypeVar("ByModule", bound=int, covariant=True)
print(ByModule.__covariant__, ByModule.__bound__)
for parameter in (T, Bound, Choice, P, Ts, ByModule):
    print(parameter, parameter.__module__, parameter.__name__, type(parameter).__name__, type(parameter).__module__)
print(Bound.__bound__, Choice.__constraints__, T.has_default())
for parameter in (T, Bound, Choice):
    print(parameter.evaluate_bound and parameter.evaluate_bound(Format.VALUE),
          parameter.evaluate_constraints and parameter.evaluate_constraints(Format.VALUE), parameter.evaluate_default)


def lazy[A: Unknown, B: (Unknown, int), C = Unknown]():
    pass


A, B, C = lazy.__type_params__
print(A, B, C, A.__module__, C.has_default())
for name, evaluator in (("bound", A.evaluate_bound), ("constraints", B.evaluate_constraints), ("default", C.evaluate_default)):
    show(name, lambda: evaluator(1))
    show(name, lambda: annotationlib.call_evaluate_function(evaluator, Format.STRING))
    show(name, lambda: annotationlib.call_evaluate_function(evaluator, Format.FORWARDREF))
show("format", lambda: A.evaluate_bound(5))
show("bound", lambda: A.__bound__)
Unknown = float
print(A.__bound__, B.__constraints__, C.__default__)
type Alias = Unseen | int
type Pair[X] = tuple[X, X]
print(Alias, Alias.__module__, Pair.__type_params__, Pair[int], Pair[int].__value__)
print(annotationlib.call_evaluate_function(Alias.evaluate_value, Format.STRING))
print(annotationlib.call_evaluate_function(Alias.evaluate_value, Format.FORWARDREF))
show("value", lambda: Alias.__value__)
Unseen = str
print(Alias.__value__, Alias.evaluate_value(1))
Made = typing.TypeAliasType("Made", list[int])
print(Made, Made.__value__, Made.__module__, Made.evaluate_value(1), Made.__type_params__)


class Space:
    type Inner = int
    type Outer[Y] = list[Y]


def scope():
    type Local = str
    return Local


print(Space.Inner, Space.Inner.__name__, Space.Outer[int], scope(), scope().__qualname__, scope().__value__)
print(list[Space.Inner], list[scope], list[print], list[typing.Optional], dict[str, T], list[3])
print(typing.TypeAliasType("Q", int, qualname="Some.Q"))


type Arguments[**Q] = Callable[Q, int]
type Many[*Us] = tuple[*Us]
print(Arguments[[int, "Node"]], Arguments[int, str].__args__, Many[int, str], Many[()].__args__)
alias = Pair[int]
print(type(alias), alias.__name__, alias.__origin__ is Pair, alias.__args__, alias | None, typing.get_origin(alias))
print(list[int].__name__, list[int].__mro__, hasattr(list[int], "__copy__"), hasattr(list[int], "__value__"))

print("-- final")


@final
class Marked:
    "doc"


@typing.final
class Derived(Node):
    x = 1

    @final
    @staticmethod
    def helper():
        return 2

    @typing.final
    def method(self):
        return 3


@final
def plain():
    return 4


class Below(Derived):
    pass


print(Marked.__final__, Marked.__doc__, Derived.__final__, Derived.x, Below.__final__, plain.__final__, plain())
print(Derived.method.__final__, Derived.helper(), Derived().method())
print("__final__" in vars(Derived), "__final__" in vars(Below))
