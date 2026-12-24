"""The compiler's Python parser agrees with CPython's on real source.

``py_parse`` reads what pcc compiles. CPython's own standard library is the
corpus: every file CPython compiles must parse, and give each expression the
kind and source range that ``ast`` gives it. The cases below cover syntax that
the library does not use, and the language that pcc parses but cannot lower.
"""
from __future__ import annotations

import ast
import dataclasses
import glob
import os
import warnings

import pytest

from pcc.frontends.python import py_parse
from pcc.frontends.python.py_lift import LiftError, lift_module
from pcc.stdlib import _pcc_eval

LIBRARY = os.path.dirname(os.__file__)
SHARDS = 6

KINDS = {
    py_parse._Attr: "Attribute", py_parse._Await: "Await", py_parse._BinOp: "BinOp",
    py_parse._Call: "Call", py_parse._Comp: "Comp", py_parse._Dict: "Dict",
    py_parse._Lambda: "Lambda", py_parse._List: "List", py_parse._Name: "Name",
    py_parse._Num: "Num", py_parse._Set: "Set", py_parse._Starred: "Starred",
    py_parse._Subscript: "Subscript", py_parse._Ternary: "IfExp",
    py_parse._Tuple: "Tuple", py_parse._UnaryOp: "UnaryOp", py_parse._Yield: "Yield",
}
AST_KINDS = {
    "ListComp": "Comp", "SetComp": "Comp", "DictComp": "Comp", "GeneratorExp": "Comp",
    "YieldFrom": "Yield",
}


def compiles(source, filename="case.py"):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            compile(source, filename, "exec", dont_inherit=True)
        except (SyntaxError, ValueError):
            return False
    return True


def owned_expressions(module):
    """Each expression's kind and source range in the parser's own tree."""
    found, pending = set(), [module]
    while pending:
        node = pending.pop()
        if isinstance(node, (list, tuple)):
            pending.extend(node)
            continue
        if not dataclasses.is_dataclass(node):
            continue
        kind = KINDS.get(type(node))
        # ``**mapping`` is a node here and a keyword without a name in ``ast``;
        # ``...`` is a name here and a constant there.
        keyword = kind == "Starred" and node.is_kw
        ellipsis = kind == "Name" and node.ident == "..."
        if kind and node.start_line and not keyword and not ellipsis:
            found.add((kind, node.start_line, node.col, node.end_line, node.end_col))
        pending.extend(value for value in vars(node).values()
                       if isinstance(value, (list, tuple)) or dataclasses.is_dataclass(value))
    return found


def cpython_expressions(tree):
    """The same for ``ast``, and the lines of its match statements."""
    found, matches, pending = set(), [], [tree]
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.JoinedStr, ast.TemplateStr)):
            continue  # The parser reads a field's expression without a range.
        if isinstance(node, ast.Match):
            matches.append((node.lineno, node.end_lineno))  # An if chain here.
        kind = type(node).__name__
        kind = AST_KINDS.get(kind, kind)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            kind = "Num"
        if kind in KINDS.values():
            found.add((kind, node.lineno, node.col_offset, node.end_lineno, node.end_col_offset))
        for child in ast.iter_child_nodes(node):
            named = (isinstance(node, ast.withitem) and child is node.optional_vars
                     or isinstance(node, ast.TypeAlias) and child is node.name)
            if named and isinstance(child, ast.Name):
                continue  # The parser keeps the text of the name.
            pending.append(child)
    return found, matches


def differences(source, filename):
    tree = ast.parse(source, filename)
    expected, matches = cpython_expressions(tree)
    actual = owned_expressions(py_parse.parse(source, filename))
    return sorted(
        (item[1], item[0], "only in " + ("ast" if item in expected else "py_parse"), item[2:])
        for item in expected ^ actual
        if not any(first <= item[1] <= last for first, last in matches)
    )


@pytest.mark.parametrize("shard", range(SHARDS))
def test_standard_library_parses_to_the_same_expressions(shard):
    paths = sorted(path for path in glob.glob(LIBRARY + "/**/*.py", recursive=True)
                   if "site-packages" not in path)
    assert len(paths) > 600
    failures, checked = [], 0
    for path in paths[shard::SHARDS]:
        with open(path, "rb") as stream:
            data = stream.read()
        if not compiles(data, path):
            continue
        try:
            source = data.decode("utf-8")
        except UnicodeDecodeError:
            continue  # Another declared encoding.
        checked += 1
        try:
            found = differences(source, path)
        except py_parse.ParseError as error:
            found = str(error)
        if found:
            failures.append((os.path.relpath(path, LIBRARY), found[:5]))
    assert checked > 90
    assert failures == []


SAME_EXPRESSIONS = [
    "[*a for a in b if c]", "{*a for a in b}", "(*a for a in b)", "f(*a for a in b)", "f(a for a in b)(c)",
    "for x in *a, b: c", "for x in *a,: c", "for x in a, *b: c",
    "with (a) as b, c as d: e", "with (a, b) as c: d", "with (a, *b): c", "with (*a, b) as c: d",
    "with (a for a in b): c", "with (a).b as c, d: e", "with (a), (b): c", "with (a as b,): d", "with (a := b, c): d",
    "with (a as (b, c), d as e.f): h",
    "if a: b\n" + "".join(f"elif a{index}: b\n" for index in range(3000)) + "else: c",
    "Rb'a' rB'b'; Fr'{a}' rF'{b}' 'c' u'd'", "rb = tr = t = f = b = u = 1; tr, rb, t",
]


@pytest.mark.parametrize("source", SAME_EXPRESSIONS, ids=lambda source: source[:32])
def test_syntax_outside_the_library(source):
    assert compiles(source)
    unpacked = "*a for" in source
    found = differences(source, "case.py")
    # ``[*a for a in b]`` is one more clause here, over a hidden name.
    assert [item for item in found if not (unpacked and item[1] == "Starred")] == []


@pytest.mark.parametrize("source", [
    "ft'a'", "bt'a'", "bf'a'", "uf'a'", "ut'a'", "rr'a'", "tt'a'", "t'a' 'b'", "t'a' f'b'", "f'a' t'b'", "'a' b'b'",
    "b'a' f'b'", "t'{}'", "t'{a!q}'", "t'{a", "f(**a for a in b)", "f(a=b for b in c)", "f(a for a in b, c)",
    "with (a as b), c: d", "with (a b): c", "for x in *a: c", "lazy", "lazy import", "lazy x", "lazy from a", "elif a: b",
])
def test_cpython_and_the_parser_reject(source):
    if source == "lazy":
        assert compiles(source)  # An ordinary name.
        py_parse.parse(source, "case.py")
        return
    assert not compiles(source)
    with pytest.raises((py_parse.ParseError, py_parse.LexError)):
        py_parse.parse(source, "case.py")


CONTEXT = """
log = []
class Manager:
    def __init__(self, value): self.value = value
    def __enter__(self): log.append(("enter", self.value)); return self.value
    def __exit__(self, *error): log.append(("exit", self.value)); return False
class Mapping:
    def keys(self): return iter("xy")
    def __getitem__(self, key): return key * 2
"""


@pytest.mark.parametrize("source", [
    "r = [*a for a in [[1, 2], (3,), 'ab', []]]",
    "r = sorted({*a for a in [[1, 2], [2, 3]]})",
    "r = {**a for a in [{1: 2}, {3: 4, 1: 9}, Mapping()]}",
    "r = list((*a for a in [[1], [2, 3]] if len(a) > 1))",
    "r = sum(*[[*a for a in [[1, 2], [3]]]]), max(*a for a in [[1, 5], [3]])",
    "r = [*[*b for b in a] for a in [[[1], [2]], [[3]]]]",
    "try: r = [*a for a in [1]]\nexcept TypeError: r = 'not iterable'",
    "try: r = {**a for a in [1]}\nexcept TypeError as error: r = str(error)",
    "r = []\nfor x in 0, *[1, 2], 3: r.append(x)",
    "with (Manager(1)) as a, Manager((2, 3)) as (b, c): r = (a, b, c, list(log))",
    "with (Manager(1), Manager(2)): r = list(log)",
    "with (Manager(1) as a, Manager(2) as b,): r = (a, b)",
    "x = 2\nif x == 0: r = 0\nelif x == 1: r = 1\nelif x == 2: r = 2\nelse: r = 3",
    "lazy = [5]; r = lazy [0]",
])
def test_new_forms_run_as_cpython_runs_them(source):
    expected, actual = {}, {}
    exec(CONTEXT + source, expected)
    _pcc_eval.run_exec((CONTEXT + source, actual), {})
    assert actual["r"] == expected["r"]


def test_template_string_fields_keep_their_source():
    text = "t'a{ b }{c.d !s:x}{e!r}{ f = }{g,}{h:{i}}' rt'\\n'"
    fields = [part for part in py_parse.parse(text).body[0].expr.parts if isinstance(part, py_parse._TStringField)]
    expected = [part for part in ast.parse(text).body[0].value.values if isinstance(part, ast.Interpolation)]
    assert [field.source for field in fields] == [part.str for part in expected]
    assert [ord(field.conversion or "\0") or -1 for field in fields] == [part.conversion for part in expected]
    assert [field.spec is None for field in fields] == [part.format_spec is None for part in expected]


@pytest.mark.parametrize("source,code", [
    ("lazy import os.path as p, sys", "PCC-PY-LAZY-IMPORT-UNIMPLEMENTED"),
    ("lazy from ..a import (b, c as d)", "PCC-PY-LAZY-IMPORT-UNIMPLEMENTED"),
    ("x = t'a{b}'", "PCC-PY-TEMPLATE-STRING-UNIMPLEMENTED"),
    ("x = f'{t\"{a}\"}'", "PCC-PY-TEMPLATE-STRING-UNIMPLEMENTED"),
])
def test_parsed_but_unimplemented_syntax_has_its_own_diagnostic(source, code):
    module = py_parse.parse(source, "case.py")
    with pytest.raises(LiftError, match=code):
        lift_module(module, "case.py", "case")
    with pytest.raises(NotImplementedError, match="lazy imports|template strings"):
        _pcc_eval.run_exec((source, {}), {})
