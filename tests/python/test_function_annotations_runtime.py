"""``f.__annotations__`` of a module-level function follows CPython.

Annotations are evaluated in the defining module's scope when
``__annotations__`` is first read, and the function keeps that dict (PEP 649,
Language Reference 8.7). Under ``from __future__ import annotations`` the
values are the ``ast.unparse`` source texts. The lifter reads them through a
generated accessor (pcc/frontends/python/function_annotations.py); a name
that something else binds keeps the run-time attribute lookup. A decorated
def's function object carries its accessor as ``__annotate__``, which that
lookup calls, so its decorators and wrappers see the annotations too.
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


def _annotation_reads(module):
    return [node for node in _nodes(module.body)
            if isinstance(node, pa.Attr) and node.name == "__annotations__"]


def _accessor(module, name):
    return next(stmt for stmt in module.body
                if isinstance(stmt, pa.FuncDef) and stmt.name == ACCESSOR_PREFIX + name)


def _accessor_pairs(module, name):
    display = next(node for node in _nodes(_accessor(module, name).body)
                   if isinstance(node, pa.DictExpr))
    return display.pairs


def test_a_read_calls_an_accessor_over_the_annotation_expressions():
    module = parse_and_lift(textwrap.dedent("""\
        def collect(first: int, /, *parts: str, key: "Later" = None, **named: int) -> list[int]:
            return list(parts)

        def plain(value):
            return value

        def main():
            return collect.__annotations__, plain.__annotations__
    """), "reads.py", "reads")
    assert _annotation_reads(module) == []
    assert _accessor_calls(module) == [ACCESSOR_PREFIX + "collect", ACCESSOR_PREFIX + "plain"]
    pairs = _accessor_pairs(module, "collect")
    assert [key.value for key, _ in pairs] == ["first", "parts", "key", "named", "return"]
    values = [value for _, value in pairs]
    assert [type(value).__name__ for value in values] == ["Name", "Name", "StrLit", "Name", "Subscript"]
    assert [values[0].ident, values[1].ident, values[2].value, values[3].ident] == ["int", "str", "Later", "int"]
    # An unannotated function reads an empty dict, built once as well.
    assert _accessor_pairs(module, "plain") == ()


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
    pairs = _accessor_pairs(module, "shapes")
    assert [(key.value, value.value) for key, value in pairs] == expected


@pytest.mark.parametrize("source", [
    # A decorator decides what the name holds.
    "import functools\n@functools.cache\ndef f(x: int): pass\nprint(f.__annotations__)\n",
    # Another module-level binding of the name.
    "def f(x: int): pass\nf = len\nprint(f.__annotations__)\n",
    "def f(x: int): pass\ndef f(y: str): pass\nprint(f.__annotations__)\n",
    "if True:\n    def f(x: int): pass\nprint(f.__annotations__)\n",
    # A function may rebind it.
    "def f(x: int): pass\ndef g():\n    global f\n    f = len\nprint(f.__annotations__)\n",
    # The read is itself a store target.
    "def f(x: int): pass\nf.__annotations__ = {}\nprint(f.__annotations__)\n",
])
def test_other_bindings_keep_the_runtime_lookup(source):
    module = parse_and_lift(source, "rebound.py", "rebound")
    assert _accessor_calls(module) == []
    assert len(_annotation_reads(module)) >= 1


def test_local_bindings_of_the_name_keep_their_own_reads():
    module = parse_and_lift(textwrap.dedent("""\
        def f(x: int): pass
        def param(f):
            return f.__annotations__
        def local():
            f = len
            return f.__annotations__
        def comprehension(items):
            return [f.__annotations__ for f in items]
        lam = lambda f: f.__annotations__
        class Holder:
            f = len
            seen = f.__annotations__
        def module_read():
            return f.__annotations__
    """), "locals.py", "locals")
    assert _accessor_calls(module) == [ACCESSOR_PREFIX + "f"]
    assert len(_annotation_reads(module)) == 5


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


@pytest.mark.integration
@pytest.mark.parametrize("name,source", [
    ("eager", PROGRAM), ("future", FUTURE_PROGRAM), ("decorated", DECORATED_PROGRAM),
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
