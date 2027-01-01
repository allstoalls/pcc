"""``__annotations__`` and ``__annotate__`` of functions follow CPython.

Annotations are evaluated in the defining scope when ``__annotations__`` is
first read, and the function keeps that dict (PEP 649, Language Reference
8.7). Under ``from __future__ import annotations`` the values are the
``ast.unparse`` source texts. In a module that mentions a reader of
annotations each function carries a generated ``__annotate__``
(pcc/frontends/python/function_annotations.py), which the run-time lookup
calls. A decorated module-level def carries one in every module, so its
decorators and wrappers see the annotations too.
"""

from __future__ import annotations

import json
import subprocess
import sys
import textwrap

import pytest

from pcc.frontends.python import py_ast as pa
from pcc.frontends.python.function_annotations import ACCESSOR_PREFIX, decorated_accessor_key
from pcc.frontends.python.pipeline_ast_wire import _py_ast_field_names, _py_ast_field_value
from pcc.frontends.python.py_lift import parse_and_lift


def _nodes(value):
    if isinstance(value, (tuple, list)):
        for item in value:
            yield from _nodes(item)
        return
    if value is None or not _py_ast_field_names(value):
        return
    yield value
    for field in _py_ast_field_names(value):
        if field not in ("span", "ty"):
            yield from _nodes(_py_ast_field_value(value, field, None))


def _accessor_calls(module):
    return [node.func.ident for node in _nodes(module.body)
            if isinstance(node, pa.Call) and isinstance(node.func, pa.Name)
            and node.func.ident.startswith(ACCESSOR_PREFIX)]


def _accessor(module, name):
    return next(stmt for stmt in module.body
                if isinstance(stmt, pa.FuncDef) and stmt.name == ACCESSOR_PREFIX + name)


def _accessor_pairs(module, name, body=-1):
    """The items of the dict that the accessor returns: the last one evaluates
    the annotations where the def stands. In a module that reads annotations
    another comes before it, for a format that brings the values of names."""
    displays = [node for node in _nodes(_accessor(module, name).body) if isinstance(node, pa.DictExpr)]
    return displays[body].pairs


def _annotate_stores(module):
    """The names of the functions stored as an ``__annotate__``."""
    return [node.value.ident for node in _nodes(module.body)
            if isinstance(node, pa.Assign) and isinstance(node.targets[0], pa.Attr)
            and node.targets[0].name == "__annotate__"]


def test_a_module_that_reads_annotations_stores_annotate_functions():
    source = textwrap.dedent("""\
        def collect(first: int, /, *parts: str, key: "Later" = None, **named: int) -> list[int]:
            return list(parts)

        def plain(value):
            return value

        class Holder:
            def method(self, x: int): pass
            @staticmethod
            def static(x: int): pass
            def replaced(self, x: int): pass
            replaced = None

        def main():
            def local(x: int): pass
            return collect.%s, local
    """)
    module = parse_and_lift(source % "__annotations__", "reads.py", "reads")
    keys = [("collect", 1), ("Holder_method", 8), ("Holder_static", 10), ("local", 15)]
    keys = [decorated_accessor_key(name, line) for name, line in keys]
    assert _annotate_stores(module) == [ACCESSOR_PREFIX + key for key in keys]
    pairs = _accessor_pairs(module, keys[0])
    assert [key.value for key, _ in pairs] == ["first", "parts", "key", "named", "return"]
    values = [value for _, value in pairs]
    assert [type(value).__name__ for value in values] == ["Name", "Name", "StrLit", "Name", "Subscript"]
    assert [values[0].ident, values[1].ident, values[2].value, values[3].ident] == ["int", "str", "Later", "int"]
    given = [value for _, value in _accessor_pairs(module, keys[0], 0)]
    assert [type(value).__name__ for value in given] == ["Name", "Name", "StrLit", "Name", "Subscript"]
    assert given[0].ident != "int" and given[2].value == "Later"
    assert _annotate_stores(parse_and_lift(source % "__name__", "reads.py", "reads")) == []


def test_a_decorated_def_with_annotations_gets_an_annotate_accessor():
    module = parse_and_lift(textwrap.dedent("""\
        from typing import overload
        def deco(fn):
            return fn
        @overload
        def f(x: int) -> int: ...
        @deco
        def f(x: str) -> str:
            return x
        @deco
        def plain(x):
            return x
        def bare(x: int):
            return x
    """), "decorated.py", "decorated")
    defs = [stmt for stmt in module.body if isinstance(stmt, pa.FuncDef)]
    kept = [stmt for stmt in defs if stmt.name == "f"]
    assert len(kept) == 1 and kept[0].decorators
    accessors = [stmt.name for stmt in defs if stmt.name.startswith(ACCESSOR_PREFIX)]
    # Not the overload stub, the unannotated def or the undecorated one.
    assert accessors == [ACCESSOR_PREFIX + decorated_accessor_key("f", kept[0].span.line)]
    assert _accessor_calls(module) == []
    assert [key.value for key, _ in _accessor_pairs(module, decorated_accessor_key("f", kept[0].span.line))] == [
        "x", "return",
    ]
    # Runtime modules mark their functions with compile-time pcc decorators;
    # those run nothing, and a freestanding module may hold no module state.
    runtime = parse_and_lift(textwrap.dedent("""\
        from pcc.extern import c_abi_export
        import pcc.extern as ext
        @c_abi_export("pcc_f")
        def f(x: int) -> int:
            return x
        @ext.c_abi_export("pcc_g")
        def g(x: int) -> int:
            return x
    """), "runtime.py", "runtime")
    assert [stmt.name for stmt in runtime.body if isinstance(stmt, pa.FuncDef)] == ["f", "g"]


FUTURE_SOURCE = """\
from __future__ import annotations
import typing

def shapes(a: list[int], b: dict[str, int | None], c: "Quoted", d: typing.Optional[int],
           e: tuple[()], f: tuple[int, ...], g: int | (str | None), h: -1, *rest: tuple[int,],
           **named: None) -> typing.List[str]:
    return a

def main():
    return shapes.__annotations__
"""


def test_future_annotations_are_the_cpython_source_texts(tmp_path):
    reference = tmp_path / "future_reference.py"
    reference.write_text(
        FUTURE_SOURCE + "import json\nprint(json.dumps(list(shapes.__annotations__.items())))\n",
        encoding="utf-8",
    )
    result = subprocess.run([sys.executable, str(reference)], capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    expected = [tuple(item) for item in json.loads(result.stdout)]
    module = parse_and_lift(FUTURE_SOURCE, "future.py", "future")
    pairs = _accessor_pairs(module, decorated_accessor_key("shapes", 4))
    assert [(key.value, value.value) for key, value in pairs] == expected


PROGRAM = """\
class Early:
    pass

def collect(first: int, /, *parts: str, key: "Later" = None, **named: Late) -> list[int]:
    return list(parts)

class Late:
    pass

def plain(value):
    return value

def main():
    annotations = collect.__annotations__
    print(list(annotations))
    print(annotations["first"] is int, annotations["parts"] is str, annotations["key"])
    print(annotations["named"] is Late, annotations["return"] == list[int])
    print(annotations is collect.__annotations__)
    annotations["extra"] = Early
    print("extra" in collect.__annotations__)
    print(plain.__annotations__, plain.__annotations__ is plain.__annotations__)

main()
"""

FUTURE_PROGRAM = """\
from __future__ import annotations

def shapes(a: list[int], *rest: dict[str, int | None], **named: "Quoted") -> None:
    return None

def main():
    print(shapes.__annotations__)
    print(shapes.__annotations__ is shapes.__annotations__)

main()
"""


DECORATED_PROGRAM = """\
import functools

seen = []

def record(fn):
    seen.append(fn.__annotations__)
    return fn

@record
def first(x: int, *rest: str, key: "Later" = None) -> list[int]:
    return [x]

class Later:
    pass

def logged(fn):
    @functools.wraps(fn)
    def inner(*args, **kwargs):
        return fn(*args, **kwargs)
    return inner

@logged
def second(value: float) -> Later:
    return Later()

@functools.cache
def third(n: int) -> int:
    return n

def main():
    print(seen[0]["x"] is int, seen[0]["rest"] is str, seen[0]["key"], seen[0]["return"] == list[int])
    print(first.__annotations__ is seen[0])
    print(second.__annotations__["return"] is Later, list(second.__annotations__))
    print(third.__annotate__(1), third(4))

main()
"""


METHODS_PROGRAM = """\
import inspect, typing
from typing import get_type_hints, Optional, Callable, Any
import functools
def f(a: int, /, b: "str" = "x", *args: Optional[int], k: Callable[..., Any] = None, **kw: Any) -> bool: return True
print(f.__annotations__, get_type_hints(f), f.__annotations__ is f.__annotations__)
print(inspect.signature(f), f(1), f.__annotate__(1) == f.__annotations__, f.__annotate__.__name__)
def plain(x): return x
print(plain.__annotations__, plain.__annotate__, inspect.signature(plain))
class C:
    Alias = int
    x: int = 3
    class Inner:
        def deep(self, q: float) -> None: pass
    def __init__(self, a: int, b: "C" = None): self.a = a
    def m(self, x: Alias, y: Inner) -> str: return "a"
    @staticmethod
    def s(x: int) -> int: return x
    @classmethod
    def c(cls, x: int) -> "C": return cls(x)
    @property
    def p(self) -> int: return 1
    @p.setter
    def p(self, v: int): pass
    def __private(self, z: int): pass
    def __new__(cls, a: int, b=None): return super().__new__(cls)
    def __init_subclass__(cls, tag: str = "t"): pass
    def __class_getitem__(cls, item: int): return item
for v in (C.m, C.s, C.c, C.p.fget, C.p.fset, C.Inner.deep, C.__init__, C._C__private, C.__new__, C.__init_subclass__, C.__class_getitem__, C(1).m):
    print(v.__name__, v.__annotations__)
class D:
    @classmethod
    def __init_subclass__(cls, tag: str = "t") -> None: cls.tag = tag
    @classmethod
    def __class_getitem__(cls, item: int) -> str: return cls.tag * item
class E(D, tag="e"): pass
print(D.__init_subclass__.__annotations__, D.__class_getitem__.__func__.__annotations__, E[2], E.tag)
print(get_type_hints(C.m), get_type_hints(C.c), inspect.signature(C), inspect.signature(C(1).m), C.c(3).a, C(1).p)
"""

NESTED_PROGRAM = """\
from typing import get_type_hints
import functools, contextlib
def deco(fn):
    print("deco", fn.__annotations__)
    @functools.wraps(fn)
    def inner(*a: object, **k): return fn(*a, **k)
    return inner
def outer(T):
    def g(y: T, z: int = 3) -> T: return y
    @deco
    def h(y: T) -> int: return 4
    class L:
        def m(self, v: T): return v
        @deco
        def d(self, v: T) -> int: return 7
    return g, h, L
g, h, L = outer(str)
print(g.__annotations__, h.__annotations__, L.m.__annotations__, L.d.__annotations__, g(3), h(1), L().m(2), L().d(5))
print(get_type_hints(h), h.__wrapped__.__annotations__)
@contextlib.contextmanager
def cm(x: int):
    yield x
with cm(3) as v: print(v)
class D:
    @contextlib.contextmanager
    def cm(self, x: int):
        yield x
    @functools.lru_cache
    def cached(self, x: int) -> int: return x
    @functools.cached_property
    def cp(self) -> int: return 4
with D().cm(3) as v: print(v)
d = D()
print(d.cached(3), d.cp, D.cm.__annotations__)
"""

CLASS_KINDS_PROGRAM = """\
from dataclasses import dataclass, field
from enum import Enum
from typing import NamedTuple, Protocol, get_type_hints
import inspect
@dataclass
class P:
    a: int
    def m(self, x: int) -> "P": return self
class E(Enum):
    A = 1
    def m(self, x: int) -> "E": return self
class N(NamedTuple):
    a: int
    def m(self, x: int) -> int: return x
class Q(Protocol):
    def m(self, x: int) -> int: ...
def registry(cls):
    return cls
@registry
class R:
    def m(self, x: int) -> int: return x
@lambda c: 3
class Z:
    def m(self, x: int) -> int: return x
for c in (P, E, N, Q, R): print(c.__name__, get_type_hints(c.m))
print(P(1).m(2), E.A.m(3), N(1).m(2), R().m(4), Z)
if True:
    def cond(x: int): return x
try:
    from nothing import cond2
except ImportError:
    def cond2(x: str): return x
print(cond.__annotations__, cond2.__annotations__)
def missing(x: "Nope", y: Undefined): return x
print(missing(1, 2))
try: missing.__annotations__
except NameError as e: print(e)
import typing
def first[T](x: list[T]) -> T: return x[0]
print(first([1]), typing.get_type_hints(first))
class B[T]:
    def m(self, x: T) -> T: return x
print(B().m(1), typing.get_type_hints(B.m))
async def co(x: int) -> int: return x
def gen(x: int):
    yield x
print(co.__annotations__, gen.__annotations__, list(gen(3)))
"""


@pytest.mark.integration
@pytest.mark.parametrize("name,source", [
    ("eager", PROGRAM), ("future", FUTURE_PROGRAM), ("decorated", DECORATED_PROGRAM),
    ("methods", METHODS_PROGRAM), ("nested", NESTED_PROGRAM), ("kinds", CLASS_KINDS_PROGRAM),
])
def test_annotation_reads_execute_like_cpython(tmp_path, pcc_runtime_archive, name, source):
    from pcc.frontends.python.pipeline import compile_python

    path = tmp_path / (name + ".py")
    path.write_text(source, encoding="utf-8")
    reference = subprocess.run([sys.executable, str(path)], capture_output=True, text=True, timeout=30)
    assert reference.returncode == 0, reference.stderr
    binary = tmp_path / name
    compile_python(str(path), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30)
    assert (result.returncode, result.stdout, result.stderr) == (0, reference.stdout, "")


def test_annotation_text_outside_the_printer_is_reported():
    from pcc.frontends.python.function_annotations import unparse_annotation

    with pytest.raises(NotImplementedError, match="PCC-PY-FUNCTION-ANNOTATIONS-UNIMPLEMENTED"):
        unparse_annotation(object())


POSTPONED = '''\
from __future__ import annotations


def fail(*args, **kwargs):
    raise AssertionError("postponed annotations must not execute")


empty = len(__annotations__)
module_item: tuple[left if enabled else right, fail()]
snapshot = list(__annotations__)
if empty:
    absent: NotRun = 1
else:
    active: NotEvaluated = 3
try:
    abandoned: Broken = fail()
except AssertionError:
    recovered: "Problem"


class Holder:
    item: table[start:stop:step, :, ..., *dimensions]


def annotated(
    condition: left if enabled else right,
    call: fail(T, key=flag),
    index: tuple[A:B:C],
    power: 2 ** -1,
    logical: A or B and C,
    simple: list[tuple[int, ...]],
    flags: A & B | C,
    chain: left() < middle() < end(),
    function: (lambda x, /, y=2, *, a=1: (x, y, a)),
    formatted: f"{x!r:>5}",
    template: t"k={ x + 1 }",
    mapping: {n: n*n for n in data if n},
    generator: set(x for x in data),
    elements: (*items, b"x", 0xab, ...),
    variadic: F[T, *Ts],
    nested: A if cond else (B if cond else C),
    groups: T or (U or V),
    unpacked: fail(*values, named=key, **opts),
    displays: {"a": item, **extra},
    shifted: ~(left + 2) >> offset,
    target: 123 .bit_length(),
) -> (True if enabled else None):
    return None


def generic[T](item: list[T]) -> T | None:
    return item[0]


def main():
    print(generic.__annotations__["item"], generic.__annotations__["return"])
    print(empty, snapshot, list(__annotations__.items()))
    print(__annotations__["module_item"])
    print(Holder.__annotations__["item"])
    for name, value in annotated.__annotations__.items():
        print(name, value)


main()
'''


def test_postponed_expressions_preserve_syntax_before_lowering():
    # Language Reference 7.2.2 and 8.7, PEP 563. The reference compiler
    # normalizes spelling before storing the annotation.
    namespace = {"__name__": "postponed"}
    exec(compile(POSTPONED.rsplit("main()", 1)[0], "postponed.py", "exec", dont_inherit=True), namespace)
    module = parse_and_lift(POSTPONED, "postponed.py", "postponed")
    assert not any(isinstance(s, pa.FuncDef) and s.name == "__annotate__" for s in module.body)
    annotation_stores = [node for node in _nodes(module.body)
                         if isinstance(node, pa.Assign) and len(node.targets) == 1
                         and isinstance(node.targets[0], pa.Subscript)
                         and isinstance(node.targets[0].obj, pa.Name)
                         and node.targets[0].obj.ident == "__annotations__"]
    assert [s.targets[0].idx.value for s in annotation_stores] == [
        "module_item", "absent", "active", "abandoned", "recovered",
    ]
    for name in ("annotated", "generic"):
        function = namespace[name]
        entries = _accessor_pairs(module, decorated_accessor_key(name, function.__code__.co_firstlineno))
        assert [(key.value, value.value) for key, value in entries] == list(function.__annotations__.items())


def test_unresolved_postponed_module_annotation_keeps_initializer_storage():
    from pcc.frontends.python.type_infer import infer_module
    from pcc.frontends.python.types import DynType

    header = '"""module docstring"""\nfrom __future__ import annotations\n'
    module = parse_and_lift(header + "x: Unknown = 3\nprint(__annotations__)\n", "m.py", "m")
    typed = infer_module(module)
    value = next(s for s in typed.body if isinstance(s, pa.Assign)
                 and isinstance(s.targets[0], pa.Name) and s.targets[0].ident == "x")
    assert value.targets[0].ty.name == value.value.ty.name == "int"
    for declaration in ("class Known: pass\nx: Known = 3", "x: missing.Known = 3"):
        # The value is no Known. The name holds any object.
        typed = infer_module(parse_and_lift(header + declaration + "\n", "m.py", "m"))
        assert typed.body[-1].value.ty.name == "int" and isinstance(typed.body[-1].targets[0].ty, DynType)


def test_postponed_annotations_execute_like_cpython(tmp_path, python_program_compiler, pcc_runtime_archive):
    source = tmp_path / "postponed.py"
    binary = tmp_path / "postponed.out"
    source.write_text(POSTPONED, encoding="utf-8")
    result = subprocess.run([sys.executable, "-I", "-S", str(source)], capture_output=True,
                            timeout=20, check=True)
    python_program_compiler(str(source), str(binary), backend="self", runtime_archive=str(pcc_runtime_archive))
    native = subprocess.run([str(binary)], capture_output=True, timeout=20)
    assert (native.returncode, native.stdout, native.stderr) == (0, result.stdout, result.stderr)
