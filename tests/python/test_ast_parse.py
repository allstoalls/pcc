"""``ast.parse`` of the owned ``ast`` module agrees with CPython's.

The parser builds nodes through ``_ast`` and reads tokens from ``_tokenize``.
Under CPython those names give CPython's own modules, so the first tests
compare the parser alone with ``ast.parse``: every field and position. The
owned node classes are then compared through ``dump``, and the last test does
the same with a compiled program.
"""
from __future__ import annotations

import ast
import glob
import os
import subprocess
import sys
import types
import warnings

import pytest

from tests.python import host_evaluator

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
STDLIB = os.path.join(ROOT, "pcc", "stdlib")

VALID = [
    "",
    "x = y = 1; z: int; (w): int = 2; a.b: str = 'c'; q @= r\n",
    "a, *b = c,\ndel a, (b, [c.d]), e[0]\n",
    "import a.b as c, d\nfrom . import (e, f as g,)\nfrom ...h.i import *\nlazy import j\n",
    "global a, b\nassert a, b\nraise a from b\nraise\npass; break; continue\n",
    "if a:\n  b\nelif c: d\nelse:\n  e\nwhile f: g\nelse: h\n",
    "for a, *b in c, *d: e\nasync def f():\n  async for g in h: await i ** -j\n  async with k as l, m: n\n",
    "with (a as b, c): d\nwith (a, b): c\nwith (a): b\nwith (a) as b, c as (d, e): f\n",
    "try: a\nexcept b as c: d\nexcept e, f: g\nexcept: h\nelse: i\nfinally: j\ntry: a\nexcept* b: c\n",
    "@a.b(c)\n@d\nclass E[T: int = str, *Ts = *u, **P](F, *g, k=l, **m):\n  'doc'\n",
    "def f(a, /, b: int, c=1, *d: *e, f, g=2, **h) -> i: return\ndef j(*, k): return l, *m\n",
    "type A[T] = B\ntype = 1\ntype (a)\nmatch = case = 2\nmatch(a)\nmatch[a]: int\nlazy\n",
    "match a, *b:\n  case -1 | +2 | 3-4j | 'x' 'y' | None | c.d: e\n  case [f, *_, (g)] | (h, i,) | (): j\n"
    "  case {'k': l, m.n: _, **o} if p: q\n  case R(s, t=u) as v: w\n  case x, y: z\n  case _: a\n",
    "lambda: 1\nlambda a, /, *b, c=2, **d: (yield)\na if b else c if d else e\n(f := g)\n[h := 1, i]\n",
    "a or b and not c or d\na < b <= c is not d not in e in f is g != h\n",
    "a + b * c ** -d ** e // f @ g % h << i >> j & k ^ l | ~m - +n\n(a) + (b)\n((a).b)(c)[d]\n",
    "a[1:2, ::3, :, *b, c:]\na[*b]\na[b := 1]\na[1:2]\na[b,]\n",
    "f(a for b in c)\nf(a, *b, c=d, **e, g=h)\nf((a for b in c), d)\n",
    "[a for b, c in d if e if f for g in h]\n{a for b in c}\n{a: b for c in d}\n{**a, b: c, }\n{a, *b}\n{}\n",
    "[*a for a in b]\n{*a for a in b}\n{**a for a in b}\n(*a for a in b)\n()\n(a,)\n[]\n",
    "0xFF, 0o1_7, 0b1, 1_000, 1.5e-3, .5, 1., 2J, 1e5j, 00\n",
    "'a' \"b\" '''c\nd'''\nr'\\n' u'e' '\\x41\\101\\u00e9\\N{BULLET}\\\n\\q'\nb'\\xff\\'' rb'\\0'\n",
    "f'a{b}c{d!r:>{e}.{f}}{{g}}' 'h' f'{i=}{j = !s}{k=:x}'\nf'''{\nl\n}'''\nrf'\\{m}\\n' f'{{{n}}}' f''\n",
    "t'a{b.c }{d!s:e}' t'{{'\nt\"\"\"{ a = !r}{\n b # c\n }{(d) :e}\"\"\"\nf\"\"\"{ a # b\n = }\"\"\"\n",
    "\u03c0 = '\u4e2d\u6587' + \u53d8\u91cf; f'\u00e9{a}\u00e9'; \ufb01 = 1\n",
    "async def f():\n  return [a async for b in c]\n\n\n# comment\n",
    "if a:\n\tb\n\n\t# note\n\tc\n\\\nd\n",
]

INVALID = [
    "a b", "a = ", "(a", "a)", "f(a=1, b)", "f(**a, *b)", "f(a for b in c, d)", "1 = a", "f() = 1",
    "a + 1 += 2", "(a, b): int", "del f()", "def f(a=1, b): pass", "def f(*): pass", "def f(a, /, /): pass",
    "class A: pass pass", "if a:\nb", "  a", "if a:\n    b\n  c", "try: a", "try: a\nexcept b: c\nexcept* d: e",
    "import a.b.c as d.e", "from a import", "from a import (b", "lambda *: 1", "(*a)", "a if b", "not",
    "'a' b'b'", "'\\x4'", "'\\N{no such name}'", "b'\u00e9'", "f'{a! r}'", "f'{a!q}'", "f'{}'", "t'a' 'b'", "007",
    "match a:\n  case b.c | : d", "match a:\n  case A(b=c, d): e", "match a:\n  case b as _: c",
    "match a:\n  case {b: c}: d", "match a:\n  case (*b): c", "return = 1", "None = 1", "for a b: c",
    "with a as f(): b", "@a\nb = 1", "x: int: str", "from __future__ import nothing_like_it", "'abc", "a\0b",
]


@pytest.fixture(scope="module")
def parse_source():
    return host_evaluator.parser.parse_source


def _files():
    chosen = sorted(glob.glob(os.path.join(ROOT, "pcc", "proof", "*.py")))
    chosen += sorted(glob.glob(os.path.join(ROOT, "pcc", "stdlib", "*.py")))
    return [path for path in chosen if os.path.getsize(path) < 300_000]


def _parse(parse, source):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        return parse(source)


@pytest.mark.parametrize("source", VALID)
def test_trees_and_positions(parse_source, source):
    expected = _parse(ast.parse, source)
    actual = parse_source(source, "sample.py", "exec")
    assert ast.dump(actual, include_attributes=True, indent=1) == ast.dump(
        expected, include_attributes=True, indent=1
    )


@pytest.mark.parametrize("source", INVALID)
def test_invalid_source(parse_source, source):
    with pytest.raises((SyntaxError, ValueError)):
        _parse(ast.parse, source)
    with pytest.raises(SyntaxError):
        parse_source(source, "sample.py", "exec")


def test_modes_bytes_and_newlines(parse_source):
    for source, mode in [
        ("a + 1", "eval"), ("a,\n\n", "eval"), ("a = 1\n", "single"), ("if a:\n  b\n\n", "single"),
        (b"\xef\xbb\xbfa = '\xc3\xa9'\r\nb\r", "exec"),
        (b"#!/bin/x\n# -*- coding: latin-1 -*-\na = '\xe9'\n", "exec"),
    ]:
        expected = ast.dump(ast.parse(source, mode=mode), include_attributes=True)
        assert ast.dump(parse_source(source, "s", mode), include_attributes=True) == expected
    for source, mode in [("a = 1", "eval"), ("a\nb\n", "single"), (b"# coding: nope\n", "exec")]:
        with pytest.raises(SyntaxError):
            ast.parse(source, mode=mode)
        with pytest.raises(SyntaxError):
            parse_source(source, "s", mode)


def test_plain_expression_covers_whole_tokens_and_locations(parse_source):
    parser = host_evaluator.parser
    for operator in ("+", "-", "*", "**", "/", "//", "%", "@", "|", "^", "&", "<<", ">>"):
        for left, right in (("x2", "10"), ("0", "_"), ("1234", "1234"), ("alpha", "beta")):
            for space in ("", "\t ", "   "):
                source = left + space + operator + space + right + space
                expected = ast.dump(ast.parse(source, mode="eval"), include_attributes=True)
                direct = parser._plain_expression(source, 15)
                assert direct is not None, source
                assert ast.dump(direct, include_attributes=True) == expected
                assert ast.dump(parse_source(source, "s", "eval"), include_attributes=True) == expected
    for source in ("x", "_20 ", "9\t", "12345678901234567890"):
        a = parse_source(source, "s", "eval")
        b = parse_source(source, "s", "eval")
        assert a is not b and a.body is not b.body
        assert ast.dump(a, include_attributes=True) == ast.dump(
            ast.parse(source, mode="eval"), include_attributes=True)
    assert parser._plain_expression("a@b", 4) is None


def test_plain_expression_leaves_diagnostics_and_precedence_to_parser(parse_source):
    for source in ("", " ", " x", "a+", "a * b + c", "1+2**3", "1+-2", "01", "04+0",
                   "x.thing", "True", "yield", "x in y", "λ<<x", "0xF", "1_2", "2e-3",
                   "42j", "not x", "0 and f()", "x >> = 4", "x\n", "y # comment", "(x)",
                   "x" * 129, "1\f+2", "x\x00y", "True + 1", "0b101 + 1", "None + y"):
        assert host_evaluator.parser._plain_expression(source, 15) is None, source
        try:
            expected = ast.parse(source, mode="eval")
        except SyntaxError:
            with pytest.raises(SyntaxError):
                parse_source(source, "s", "eval")
        else:
            actual = parse_source(source, "s", "eval")
            assert ast.dump(actual, include_attributes=True) == ast.dump(expected, include_attributes=True)


def test_real_files(parse_source):
    for path in _files():
        with open(path, "rb") as handle:
            source = handle.read()
        expected = _parse(ast.parse, source)
        assert ast.dump(parse_source(source, path, "exec"), include_attributes=True) == ast.dump(
            expected, include_attributes=True
        ), path


def _owned():
    """pcc's ``ast`` over its own node classes, and the parser that makes them."""
    nodes = host_evaluator.load("_ast")
    owned = host_evaluator.load("ast", {"_ast": nodes})
    return owned, host_evaluator.load("_ast_parser", {"_ast": nodes, "_tokenize": host_evaluator.tokenizer})


def _made(kind):
    with warnings.catch_warnings(record=True) as given:
        warnings.simplefilter("always")
        try:
            result = {name: type(value).__name__ for name, value in vars(kind()).items()}
        except TypeError as error:
            result = str(error)
    return result, [str(item.message) for item in given]


def test_owned_nodes_match_cpython(monkeypatch):
    owned, parser = _owned()
    monkeypatch.setitem(sys.modules, "_pcc_warn", types.SimpleNamespace(
        warn=lambda category, text: warnings.warn(text, category, 2)))
    kinds = [
        name for name, kind in vars(owned).items()
        if isinstance(kind, type) and issubclass(kind, owned.AST)
    ]
    assert len(kinds) > 110
    for name in kinds:
        mine, theirs = getattr(owned, name), getattr(ast, name)
        assert [mine.__name__, mine.__qualname__, mine.__module__, mine.__doc__, mine.__match_args__] == [
            theirs.__name__, theirs.__qualname__, theirs.__module__, theirs.__doc__, theirs.__match_args__], name
        assert (mine._fields, mine._attributes) == (theirs._fields, theirs._attributes), name
        assert mine.__annotations__.keys() == theirs.__annotations__.keys(), name
        for field, text in theirs.__annotations__.items():
            assert repr(mine.__annotations__[field]) == repr(text), (name, field)
        assert _made(mine) == _made(theirs), name
    for source in VALID:
        expected = _parse(ast.parse, source)
        actual = parser.parse_source(source, "sample.py", "exec")
        for options in (
            {}, {"include_attributes": True, "indent": 2}, {"annotate_fields": False},
            {"show_empty": True},
        ):
            assert owned.dump(actual, **options) == ast.dump(expected, **options)
        assert repr(actual) == repr(expected)
        assert [type(node).__name__ for node in owned.walk(actual)] == [
            type(node).__name__ for node in ast.walk(expected)
        ]
        assert owned.get_docstring(actual) == ast.get_docstring(expected)


def test_literal_eval_of_nodes():
    owned, parser = _owned()
    for source in ["1", "-2.5", "1+2j", "(1, ['a', {b'c': None}], {3}, set())", "f(1)", "x", "1+2", "{**a}", "+True"]:
        outcomes = []
        for module, tree in (
            (ast, ast.parse(source, mode="eval")), (owned, parser.parse_source(source, "s", "eval"))
        ):
            try:
                outcomes.append(module.literal_eval(tree))
            except ValueError as error:
                outcomes.append(str(error))
        assert outcomes[0] == outcomes[1], source


NATIVE = '''\
import ast
import sys


class Names(ast.NodeVisitor):
    def __init__(self):
        self.found = []

    def visit_Name(self, node):
        self.found.append(node.id)


class Rename(ast.NodeTransformer):
    def visit_Name(self, node):
        return ast.copy_location(ast.Name(node.id + "_", node.ctx), node)


sys.setrecursionlimit(20000)
for path in sys.argv[1:]:
    with open(path, "rb") as handle:
        source = handle.read()
    try:
        tree = ast.parse(source)
    except SyntaxError as error:
        print("rejected")
        continue
    print(ast.dump(tree, include_attributes=True))
    names = Names()
    names.visit(tree)
    print(len(list(ast.walk(tree))), names.found)
    print(ast.dump(Rename().visit(tree)))
print(ast.literal_eval(ast.parse("[1, (2.5, -3)]", mode="eval")))
'''


def test_native_program(tmp_path, pcc_runtime_archive):
    program = tmp_path / "trees.py"
    program.write_text(NATIVE, encoding="utf-8")
    sources = []
    for index, source in enumerate(VALID + [text for text in INVALID if "\0" not in text]):
        path = tmp_path / f"case{index}.py"
        path.write_text(source, encoding="utf-8")
        sources.append(str(path))
    sources += [path for path in _files() if "proof" in path]
    binary = tmp_path / "trees"
    build = subprocess.run(
        [sys.executable, "-m", "pcc", "--backend=self", "-o", str(binary), str(program)],
        capture_output=True, text=True, timeout=600,
        env=dict(os.environ, PCC_NO_AUTO_PCC1="1", PCC_RUNTIME_ARCHIVE=str(pcc_runtime_archive)),
    )
    assert build.returncode == 0, build.stdout + build.stderr
    expected = subprocess.run(
        [sys.executable, "-W", "ignore", str(program), *sources], capture_output=True, timeout=300
    )
    actual = subprocess.run([str(binary), *sources], capture_output=True, timeout=300)
    assert expected.returncode == 0, expected.stderr
    assert actual.returncode == 0, actual.stderr[-2000:]
    assert actual.stdout == expected.stdout
