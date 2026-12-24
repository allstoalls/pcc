"""The Scheme reader: data, lexical extensions, diagnostics and upstream's own checks."""
import json
import math
from pathlib import Path
import sys

import pytest

from pcc.frontends.scheme import parse_source
from pcc.frontends.source_tree import SourceError

from .upstream_numbers import checks, decide

ROOT = Path(__file__).resolve().parents[2]
CHEZ = ROOT / "projects/ChezScheme-10.4.1"


def data(text):
    return [item.shape() for item in parse_source(text, "t.ss").children]


def symbols(*names):
    return tuple(("symbol", name) for name in names)


@pytest.mark.parametrize("text, expected", [
    ("", []),
    ("a (b [c]) ()", [("symbol", "a"), ("list", ("symbol", "b"), ("list", ("symbol", "c"))), ("list",)]),
    ("(a . b) [a b . (c)]", [("dotted", *symbols("a", "b")), ("dotted", *symbols("a", "b"), ("list", ("symbol", "c")))]),
    ("'a `(b ,c ,@d)", [("list", *symbols("quote", "a")),
                        ("list", ("symbol", "quasiquote"),
                         ("list", ("symbol", "b"), ("list", *symbols("unquote", "c")),
                          ("list", *symbols("unquote-splicing", "d"))))]),
    ("#'a #`b #,c #,@d", [("list", *symbols(name, item)) for name, item in
                          (("syntax", "a"), ("quasisyntax", "b"), ("unsyntax", "c"), ("unsyntax-splicing", "d"))]),
    ("#(a 1) #3(a) #&a", [("vector", ("symbol", "a"), ("number", 1)), ("vector", 3, ("symbol", "a")),
                          ("box", ("symbol", "a"))]),
    ("#vu8(0 255) #vfx(-1) #vfl(1.5) #2vfx(7) #5vs(a b)",
     [("bytevector", ("number", 0), ("number", 255)), ("fxvector", ("number", -1)), ("flvector", ("number", 1.5)),
      ("fxvector", 2, ("number", 7)), ("stencil-vector", 5, *symbols("a", "b"))]),
    ("#0=(a . #0#)", [("mark", 0, ("dotted", ("symbol", "a"), ("reference", 0)))]),
    ("#%car #3%cdr", [("list", *symbols("$primitive", "car")),
                      ("list", ("symbol", "$primitive"), ("number", 3), ("symbol", "cdr"))]),
    ("#[point 1 2] #[#{point u-1} 1]", [("record", "point", ("number", 1), ("number", 2)),
                                        ("record", ("point", "u-1"), ("number", 1))]),
    ("#{g0 unique-1} #:g1", [("gensym", ("g0", "unique-1")), ("gensym", ("g1", None))]),
    ("#t #f #true #FALSE", [("boolean", True), ("boolean", False), ("boolean", True), ("boolean", False)]),
    ("(#!eof) #!bwp a #!eof ( not read", [("list", ("constant", "eof")), ("constant", "bwp"), ("symbol", "a")]),
])
def test_data(text, expected):
    assert data(text) == expected


@pytest.mark.parametrize("text, name", [
    ("->x", "->x"), ("+", "+"), ("-", "-"), ("...", "..."), ("..", ".."), ("1+", "1+"), ("-1+", "-1+"),
    ("a.b", "a.b"), ("|a b|", "a b"), ("a|B c|d", "aB cd"), (r"\x41;b", "Ab"), (r"a\ b", "a b"), ("{", "{"),
    ("$x!", "$x!"), ("λ", "λ"), ("2.0e10a", "2.0e10a"), ("1/2|5", "1/2|5"), ("@a", "@a"), ("a", "a"),
    ("1/0x", "1/0x"),
])
def test_symbols(text, name):
    assert data(text) == [("symbol", name)]


def test_a_symbol_ends_before_a_delimiter():
    assert data("a#t b'c d\"e\"") == [("symbol", "a"), ("boolean", True), ("symbol", "b"),
                                       ("list", *symbols("quote", "c")), ("symbol", "d"), ("string", "e")]


@pytest.mark.parametrize("text, character", [
    (r"#\a", "a"), (r"#\(", "("), (r"#\space", " "), (r"#\x", "x"), (r"#\x41", "A"), (r"#\nul", "\0"),
    (r"#\101", "A"), (r"#\7", "7"), (r"#\λ", "λ"), (r"#\newline", "\n"), (r"#\;", ";"),
])
def test_characters(text, character):
    assert data(text + " a") == [("char", character), ("symbol", "a")]


@pytest.mark.parametrize("text, value", [
    (r'"a\n\t\"\\"', 'a\n\t"\\'), (r'"\x41;b"', "Ab"), (r'"\101"', "A"), ('"a\\  \n   b"', "ab"),
    ('"a\r\nb"', "a\nb"), ('"a;b#|c"', "a;b#|c"),
])
def test_strings(text, value):
    assert data(text) == [("string", value)]


def test_comments_have_no_datum():
    assert data("a ; b\n #| c #| d |# e |# f #;(g h) i (j #;k #;l m) (n . #;o p)") == [
        *symbols("a", "f", "i"), ("list", *symbols("j", "m")), ("dotted", *symbols("n", "p"))]
    assert data("#;#;a b c") == [("symbol", "c")]


def test_reader_modes_change_the_text_after_them():
    assert data("Ab #!fold-case Ab |Ab| #\\SPACE #!no-fold-case Ab") == [
        *symbols("Ab", "ab", "Ab"), ("char", " "), ("symbol", "Ab")]
    assert data("#!r6rs (a) #!chezscheme #&b") == [("list", ("symbol", "a")), ("box", ("symbol", "b"))]


def test_a_script_header_is_a_node_of_its_own():
    assert data("#! /usr/bin/scheme --script\n(a)") == [
        ("script-header", "/usr/bin/scheme --script"), ("list", ("symbol", "a"))]


def test_positions_count_code_points():
    inner = parse_source("λ\n  (a \"é\" b)", "t.ss").children[1]
    assert [str(node.position) for node in (inner, *inner.children)] == ["t.ss:2:3", "t.ss:2:4", "t.ss:2:6", "t.ss:2:10"]


def test_nesting_is_not_bounded_by_the_python_stack():
    node, depth = parse_source("(" * 50_000 + "'" * 50_000 + "a" + ")" * 50_000, "t.ss").children[0], 0
    while node.children:
        node, depth = node.children[-1], depth + 1
    assert (depth, node.value) == (100_000, "a")


@pytest.mark.parametrize("text, message", [
    ("(a", "1:1: unexpected end of file reading a list"),
    ("(a [b", "1:4: unexpected end of file reading a bracketed list"),
    ("(a]", "1:1: parenthesized list terminated by bracket"),
    ("[a)", "1:1: bracketed list terminated by parenthesis"),
    (")", "1:1: unexpected close parenthesis"),
    ("(')", "1:3: unexpected close parenthesis"),
    ("(. a)", "1:2: unexpected dot (.)"),
    ("(a .)", "1:5: expected one item after dot (.)"),
    ("(a . b c)", "1:8: more than one item found after dot (.)"),
    ("(a . b . c)", "1:8: unexpected dot (.)"),
    ("#(a . b)", "1:5: unexpected dot (.)"),
    ("'", "1:1: unexpected end of file reading a quote"),
    ('a "b', "1:3: unexpected end of file reading a string"),
    ("#| a #| b |#", "1:1: unexpected end of file reading a block comment"),
    (r'"\q"', "1:2: invalid string character \\q"),
    (r'"\xD800;"', "1:2: invalid code point value in string hex escape: D800"),
    (r"#\spac", "1:1: invalid character name #\\spac"),
    (r"#\400", "1:1: invalid character #\\400"),
    ("#ta", "1:1: invalid boolean #ta"),
    ("#t1", "1:1: invalid delimiter 1 for boolean"),
    ("#vu8(256)", "1:6: invalid value found in bytevector"),
    ("#vfx(1.0)", "1:6: non-fixnum found in fxvector"),
    ("#vfl(1)", "1:6: non-flonum found in flvector"),
    ("#1(a b)", "1:1: too many vector elements supplied"),
    ("#5vs(a)", "1:1: not enough stencil vector elements supplied"),
    ("#vs(a)", "1:1: mask required for stencil vector"),
    ("#vq(a)", "1:1: invalid syntax #vq"),
    ("(a #1#)", "1:4: mark #1= missing"),
    ("(#1=a #1=b)", "1:7: duplicate mark #1= seen"),
    ("#[1 2]", "1:1: non-symbol found after #["),
    ("#!foo", "1:1: invalid syntax #!foo"),
    ("#?", "1:1: invalid sharp-sign prefix #?"),
    ("#{a b c}", "1:1: expected close brace terminating gensym syntax"),
    ("#xg", "1:1: invalid number syntax #xg"),
    ("1/0", "1:1: cannot represent 1/0"),
    ("#e+inf.0", "1:1: cannot represent #e+inf.0"),
    ("#!r6rs #&a", "1:8: #& box syntax is not allowed in #!r6rs mode"),
    ("#!r6rs 1#", "1:9: unexpected end of file reading a # prefix"),
    ("#!r6rs |a|", "1:8: |...| symbol escape syntax is not allowed in #!r6rs mode"),
])
def test_diagnostics_name_the_position(text, message):
    with pytest.raises(SourceError) as caught:
        parse_source(text, "t.ss")
    assert str(caught.value) == "t.ss:" + message and caught.value.code is None


@pytest.mark.parametrize("text, value", [
    ("12", 12), ("-7", -7), ("#xFf", 255), ("#36rZz", 1295), ("6/4", ("/", 3, 2)), ("#e1.25", ("/", 5, 4)),
    ("1.5", 1.5), (".5", 0.5), ("1e3", 1000.0), ("#i1/4", 0.25), ("-0.0", -0.0), ("1e999", math.inf),
    ("1e-999999999999", 0.0), ("+inf.0", math.inf), ("1+2i", ("rectangular", 1, 2)), ("-i", ("rectangular", 0, -1)),
    ("1.5-i", ("rectangular", 1.5, -1.0)), ("2@0", 2), ("1@1", ("polar", 1.0, 1.0)), ("1#.#", 10.0),
])
def test_numbers(text, value):
    (kind, found), = data(text)
    assert kind == "number" and repr(found) == repr(value)


def test_upstream_number_checks_hold():
    """Chez Scheme's expected values in mats/5_3.ms, as far as reading alone decides them."""
    path = "mats/5_3.ms"
    program = parse_source((CHEZ / path).read_text(encoding="utf-8"), path)
    decided = [(check.position.line, result) for _, check in checks(program) if (result := decide(check)) is not None]
    assert [line for line, result in decided if not result] == []
    assert len(decided) == 583


def test_the_frontier_record_matches_the_reader():
    sys.path.insert(0, str(ROOT / "scripts"))
    from source_frontier import blocker, record_path, sources
    record = json.loads(record_path("scheme").read_text(encoding="utf-8"))
    names = sources("scheme")
    assert record["files"] == len(names) and set(record["blocked"]) <= set(names)
    for name in (*record["blocked"], "s/read.ss", "s/strnum.ss", "s/library.ss", "s/syntax.ss", "mats/io.ms",
                 "nanopass/nanopass/helpers.ss", "s/cmacros.ss", "unicode/extract-info.ss"):
        assert blocker("scheme", name) == (name, record["blocked"].get(name))
