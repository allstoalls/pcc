"""inspect: every documented function, printed for comparison with CPython."""
import abc
import collections
import dataclasses
import enum
import functools
import inspect
import sys
import types
from inspect import Parameter, Signature


def show(name, call):
    try:
        print(name, call())
    except Exception as error:
        print(name, type(error).__name__, error)


# A comment before a function.
def plain(a, b=2, *args, c, d=4, **kwargs):
    """Documentation of plain.

        indented
    last
    """
    return a


def positional(a, b=1, /, c=2, *, d):
    return a, b, c, d


def annotated(a: int, b: "str" = "x", *rest: float, key: list[int] = None) -> dict[str, int]:
    return {}


def generator():
    received = yield 1
    yield received


async def coroutine():
    return 1


async def asyncgenerator():
    yield 1


class Base:
    """Doc of Base."""

    shared = 1

    def method(self, x, y=1):
        """Doc of method."""
        return x

    @classmethod
    def make(cls, value):
        return value

    @staticmethod
    def helper(value, *, flag=False):
        return value

    @property
    def size(self):
        """Doc of size."""
        return 3


class Child(Base):
    __slots__ = ("one",)

    def __init__(self, first, second="s"):
        self.one = first

    def method(self, x, y=1):
        return y

    def __call__(self, value, /):
        return value


class New:
    def __new__(cls, left, right=0):
        return object.__new__(cls)


class Empty:
    pass


class Meta(type):
    def __call__(cls, *args, other=None):
        return type.__call__(cls)


class WithMeta(metaclass=Meta):
    def __init__(self):
        pass


class Abstract(abc.ABC):
    @abc.abstractmethod
    def run(self): ...


@dataclasses.dataclass
class Point:
    x: int
    y: int = 0
    names: list = dataclasses.field(default_factory=list)


class Color(enum.Enum):
    RED = 1


class Given:
    __signature__ = Signature([Parameter("given", Parameter.POSITIONAL_ONLY)])


print("-- predicates")
SUBJECTS = [
    ("module", sys), ("class", Base), ("function", plain), ("method", Base().method), ("lambda", lambda: 0),
    ("generator function", generator), ("generator", generator()), ("coroutine function", coroutine),
    ("async generator function", asyncgenerator), ("async generator", asyncgenerator()),
    ("builtin", len), ("builtin method", [].append), ("method descriptor", str.join),
    ("wrapper", object.__init__), ("bound wrapper", (1).__add__), ("property", Base.__dict__["size"]),
    ("staticmethod", Base.__dict__["helper"]), ("classmethod", Base.__dict__["make"]),
    ("member", Child.__dict__["one"]), ("getset", types.FunctionType.__dict__["__code__"]),
    ("code", plain.__code__), ("frame", sys._getframe()), ("abstract", Abstract), ("partial", functools.partial(plain)),
    ("int", 1), ("none", None),
]
PREDICATES = [
    inspect.ismodule, inspect.isclass, inspect.ismethod, inspect.isfunction, inspect.isgeneratorfunction,
    inspect.isgenerator, inspect.iscoroutinefunction, inspect.iscoroutine, inspect.isawaitable,
    inspect.isasyncgenfunction, inspect.isasyncgen, inspect.istraceback, inspect.isframe, inspect.iscode,
    inspect.isbuiltin, inspect.ismethodwrapper, inspect.isroutine, inspect.isabstract, inspect.ismethoddescriptor,
    inspect.isdatadescriptor, inspect.isgetsetdescriptor, inspect.ismemberdescriptor,
]
for name, subject in SUBJECTS:
    print(name, [test.__name__ for test in PREDICATES if test(subject)])
waiting = coroutine()
print("coroutine", [test.__name__ for test in PREDICATES if test(waiting)])
waiting.close()
marked = inspect.markcoroutinefunction(lambda: None)
print(inspect.iscoroutinefunction(marked), inspect.iscoroutinefunction(functools.partial(coroutine)))

print("-- members")
print([name for name, _ in inspect.getmembers(Child) if not name.startswith("__")])
print([name for name, _ in inspect.getmembers(Child(1), inspect.ismethod)])
print([name for name, _ in inspect.getmembers_static(Child, inspect.isfunction)])
print(inspect.getmro(Child))
for attribute in inspect.classify_class_attrs(Child):
    if not attribute.name.startswith("__") or attribute.name in ("__init__", "__call__"):
        print(attribute.name, attribute.kind, attribute.defining_class.__name__)
print(inspect.getclasstree([Child, Base, int]))
print(inspect.getclasstree([Child, Base], unique=True))
print(inspect.getattr_static(Child(5), "size") is Base.__dict__["size"], inspect.getattr_static(Child, "shared"))
print(inspect.getattr_static(Child, "missing", "default"))
show("static", lambda: inspect.getattr_static(Child, "missing"))
print(inspect.getmodulename("/a/b/name.py"), inspect.getmodulename("/a/b/name.txt"))
print(inspect.getmodule(plain).__name__, inspect.getmodule(Base).__name__, inspect.getmodule(collections.OrderedDict).__name__)

print("-- documentation")
print(repr(inspect.getdoc(plain)))
print(inspect.getdoc(Base), inspect.getdoc(Base.method), inspect.getdoc(Child.method), inspect.getdoc(Base.size))
print(repr(inspect.cleandoc("  first\n      second\n        third\n\n")))
print(inspect.indentsize("   \t x"))

print("-- source")
print(inspect.getsource(generator), end="")
print(repr(inspect.getcomments(plain)))
lines, start = inspect.getsourcelines(Base.make)
print(start, lines)
print(inspect.getsource(Given), end="")
print(inspect.getsource(marked), end="")
print(inspect.getblock(["def f():\n", "    return 1\n", "\n", "x = 1\n"]))
print(inspect.getsourcefile(plain) == inspect.getfile(plain) == __file__, inspect.getfile(Base) == __file__)
show("getfile", lambda: inspect.getfile(len))
show("getfile", lambda: inspect.getfile(1))
show("source", lambda: inspect.getsource(int))
found, line = inspect.findsource(Child)
print(line, found[line], end="")

print("-- signatures")
for subject in (
    plain, positional, annotated, generator, coroutine, Base().method, Base.method, Base.make, Base.helper, Child,
    New, Empty, WithMeta, Child(1), Color, Given, functools.partial(plain, 1, c=5),
    functools.partial(positional, 1, d=3), functools.partial(Child.method, functools.Placeholder, 1), lambda x, *, y: 0,
):
    show(getattr(subject, "__name__", type(subject).__name__), lambda: inspect.signature(subject))
for subject in (len, sorted, print, int.__add__, [].append, "".join, str.split, dict.get, object, repr, isinstance, type, int,
                bytes.fromhex, dict.fromkeys, sum):
    show(repr(subject).split(" at 0x")[0], lambda: inspect.signature(subject))
show("not callable", lambda: inspect.signature(1))


@functools.wraps(plain)
def wrapper(*args, **kwargs):
    return plain(*args, **kwargs)


print(inspect.signature(wrapper), inspect.signature(wrapper, follow_wrapped=False), inspect.unwrap(wrapper) is plain)
print(inspect.unwrap(wrapper, stop=lambda f: hasattr(f, "__wrapped__")) is wrapper)
signature = inspect.signature(annotated)
print(repr(signature), signature.return_annotation)
print(signature.format(max_width=20))
print(signature.format(quote_annotation_strings=False))
print(inspect.signature(annotated, eval_str=True))
for parameter in signature.parameters.values():
    print(parameter.name, parameter.kind, parameter.kind.description, parameter.default, parameter.annotation, parameter)
bound = inspect.signature(plain).bind(1, 2, 3, 4, c=5, e=6)
print(bound, bound.args, bound.kwargs, bound.arguments)
bound = inspect.signature(plain).bind_partial(1)
bound.apply_defaults()
print(bound, bound.signature == inspect.signature(plain))
print(inspect.signature(positional).bind(1, d=2) == inspect.signature(positional).bind(1, d=2))
for args, kwargs in (((), {}), ((1,), {}), ((1, 2, 3, 4, 5), {"d": 1}), ((1,), {"d": 1, "e": 2}), ((1,), {"a": 1, "d": 2})):
    show("bind", lambda: inspect.signature(positional).bind(*args, **kwargs))
changed = signature.replace(parameters=list(signature.parameters.values())[:2], return_annotation=Signature.empty)
print(changed, changed == signature, hash(changed) == hash(changed), changed.return_annotation is inspect._empty)
one = Parameter("one", Parameter.KEYWORD_ONLY, default=1, annotation=int)
print(one, repr(one), one.replace(name="two", default=Parameter.empty), one == one.replace(), hash(one) == hash(one.replace()))
show("name", lambda: Parameter("not a name", Parameter.KEYWORD_ONLY))
show("keyword", lambda: Parameter("class", Parameter.KEYWORD_ONLY))
show("variable default", lambda: Parameter("args", Parameter.VAR_POSITIONAL, default=1))
show("order", lambda: Signature([one, Parameter("a", Parameter.POSITIONAL_ONLY)]))
show("duplicate", lambda: Signature([one, one]))
show("default order", lambda: Signature([
    Parameter("a", Parameter.POSITIONAL_ONLY, default=1), Parameter("b", Parameter.POSITIONAL_ONLY)]))
print(inspect.getfullargspec(plain))
print(inspect.getfullargspec(annotated))
print(inspect.getfullargspec(Base().method))
show("argspec", lambda: inspect.getfullargspec(1))
print(inspect.getcallargs(plain, 1, 2, 3, c=4, e=5), inspect.getcallargs(Base().method, 1).keys())
show("callargs", lambda: inspect.getcallargs(plain))
show("callargs", lambda: inspect.getcallargs(positional, 1, 2, 3, 4, d=1))
print(inspect.formatannotation(int), inspect.formatannotation(collections.OrderedDict), inspect.formatannotation(list[int]))
print(inspect.get_annotations(annotated), inspect.get_annotations(Point, eval_str=True))

print("-- frames")


def outer():
    return inner()


def inner():
    frame = inspect.currentframe(); here = inspect.getframeinfo(frame, context=3)
    print(here.function, here.lineno - plain.__code__.co_firstlineno, here.index, here.code_context)
    print([entry.function for entry in inspect.getouterframes(frame)])
    print([entry.function for entry in inspect.stack()], [entry.code_context for entry in inspect.stack(0)])
    return inspect.getargvalues(frame)._fields


print(outer())
try:
    plain(1, 2)
except TypeError:
    print([entry.function for entry in inspect.trace()], [entry.lineno - plain.__code__.co_firstlineno for entry in inspect.trace()])
print(inspect.getlineno(inspect.currentframe()) - plain.__code__.co_firstlineno)

print("-- states")
running = generator()
print(inspect.getgeneratorstate(running), next(running), inspect.getgeneratorstate(running))
running.close()
print(inspect.getgeneratorstate(running), inspect.getgeneratorlocals(running))
waiting = coroutine()
print(inspect.getcoroutinestate(waiting))
waiting.close()
print(inspect.getcoroutinestate(waiting), inspect.getcoroutinelocals(waiting))
stream = asyncgenerator()
print(inspect.getasyncgenstate(stream))
show("locals", lambda: inspect.getgeneratorlocals(1))

print("-- constants")
print(inspect.CO_OPTIMIZED, inspect.CO_NEWLOCALS, inspect.CO_VARARGS, inspect.CO_VARKEYWORDS, inspect.CO_NESTED,
      inspect.CO_GENERATOR, inspect.CO_COROUTINE, inspect.CO_ITERABLE_COROUTINE, inspect.CO_ASYNC_GENERATOR)
print(inspect.BufferFlags.FULL, inspect.BufferFlags.SIMPLE, inspect.BufferFlags.WRITABLE | inspect.BufferFlags.FORMAT)
print(inspect.TPFLAGS_IS_ABSTRACT)
