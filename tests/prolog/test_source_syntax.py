"""The Prolog reader: tokens, terms, operators, directives, diagnostics and Scryer's own conformity table."""
import json
import math
from pathlib import Path
import sys

import pytest

from pcc.frontends.prolog import module_operators, parse_source
from pcc.frontends.prolog.operators import Operator, declared_operators
from pcc.frontends.source_tree import SourceError

ROOT = Path(__file__).resolve().parents[2]
SCRYER = ROOT / "projects/scryer-prolog-0.10.0"
A, B, C, X = ("atom", "a"), ("atom", "b"), ("atom", "c"), ("var", "X")
NIL, MINUS = ("atom", "[]"), ("atom", "-")
UNKNOWN = "prolog.unsupported.unknown-imported-operators"


def n(value):
    return "float" if isinstance(value, float) else "integer", value


def f(name, *arguments):
    return ("compound", name, *arguments)


def items(text, libraries=None):
    return [item.shape() for item in parse_source(text, "t.pl", libraries).children]


def argument(text, before=""):
    """The shape of a term, read as the argument of a fact that follows `before`."""
    *_, (kind, (_, name, term)) = items(f"{before} t({text}).")
    assert (kind, name) == ("fact", "t")
    return term


def failure(text, libraries=None):
    """Line, column, code and message of the first error."""
    with pytest.raises(SourceError) as caught:
        parse_source(text, "t.pl", libraries)
    error = caught.value
    return error.position.line, error.position.column, error.code, str(error).removeprefix(f"{error.position}: ")


@pytest.mark.parametrize("text, value", [
    ("1_000 ", 1000), ("1_ /* gap */\n 2", 12), ("0x1F", 31), ("0o17", 15), ("0b101", 5), ("007", 7),
    ("1.5", 1.5), ("1_0.25e-1", 1.025), ("2.0E3", 2000.0), ("- 1", -1), ("-1", -1), ("'-'1", -1), ("- /* */ 2.5", -2.5),
    ("0'a", 97), ("0' ", 32), ("0'''", 39), ("0'\\'", 39), ("0'\"", 34), ("0'\\n", 10), ("0'\\x41\\", 65),
    ("0'\\101\\", 65),
])
def test_numbers(text, value):
    assert argument(text) == n(value)


def test_the_limits_of_numbers():
    assert argument("9" * 5000)[1] == 10 ** 5000 - 1  # int() alone refuses this text.
    assert math.copysign(1, argument("-0.0")[1]) == -1


@pytest.mark.parametrize("text, expected", [
    ("1xfoo 2", f("xfoo", n(1), n(2))), ("0xfoo 2", f("oo", n(15), n(2))), ("0oo 2", f("oo", n(0), n(2))),
    ("1.0e 2", f("e", n(1.0), n(2))), ("1.0e- 2", f("e", n(1.0), n(-2))), ("0''2", f("", n(0), n(2))),
    ("0'\\\n'2", f("", n(0), n(2))), ("1.a", ("list", "|", n(1), A)),
])
def test_a_number_ends_before_a_name(text, expected):
    assert argument(text, ":- op(700, xfx, [xfoo, oo, e, '', '.']).") == expected


@pytest.mark.parametrize("text, name", [
    ("'it''s'", "it's"), (r"'\x41\\102\\t\\'", "AB\t\\"), ("'a\\\nb'", "ab"), ("'\"`'", "\"`"),
    ("'hello world'", "hello world"),
    ("+=\\*", "+=\\*"), ("a_B9", "a_B9"), ("été", "été"), ("'→'", "→"), ("[ ]", "[]"), ("{ }", "{}"), ("'[]'", "[]"),
    (";", ";"), ("!", "!"), ("(|)", "|"), (".", "."),
])
def test_atoms(text, name):
    assert argument(text) == ("atom", name)


def test_strings_follow_the_double_quotes_flag():
    text = ('t("a""\\x42\\\\\nc"). :- set_prolog_flag(double_quotes, codes). t("ab"). '
            ':- set_prolog_flag(double_quotes, atom). "t"("ab"). a "=" b.')
    assert [item for item in items(text) if item[0] == "fact"] == [
        ("fact", f("t", ("string", 'a"Bc'))), ("fact", f("t", ("codes", "ab"))), ("fact", f("t", ("atom", "ab"))),
        ("fact", f("=", A, B))]


def test_comments_and_layout():
    text = "\ufeff/* one\n * / */ a. % two\n/**/b.%three\n/***/ c. % four"
    program = parse_source(text, "t.pl")
    assert program.shape() == ("program", ("fact", A), ("fact", B), ("fact", C))
    assert [(item.position.line, item.position.column) for item in program.children] == [(2, 9), (3, 5), (4, 7)]


@pytest.mark.parametrize("text, expected", [
    ("[a, b|X]", ("list", "|", A, B, X)), ("[a|[b, c]]", ("list", A, B, C)), ("[a|[]]", ("list", A)),
    ("[a|[b|X]]", ("list", "|", A, B, X)), ("'.'(a, [b])", ("list", A, B)), (".(a, X)", ("list", "|", A, X)),
    ("{a, b}", f("{}", f(",", A, B))), ("{}(a)", f("{}", A)), ("[](a)", f("[]", A)),
    ("[(a, b), -]", ("list", f(",", A, B), MINUS)),
    ("f(;, '|', [-|-])", f("f", ("atom", ";"), ("atom", "|"), ("list", "|", MINUS, MINUS))),
    ("a:b:c", f(":", A, f(":", B, C))), ("1 rdiv 3", f("rdiv", n(1), n(3))), ("_", ("var", "_")),
    ("{-}", f("{}", MINUS)),
])
def test_compound_terms(text, expected):
    assert argument(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("a - 1", f("-", A, n(1))), ("a -1", f("-", A, n(1))), ("a - -1", f("-", A, n(-1))), ("a-(-1)", f("-", A, n(-1))),
    ("-(1)", f("-", n(1))), ("- (1)", f("-", n(1))), ("-(-(1))", f("-", f("-", n(1)))), ("- -1", f("-", n(-1))),
    ("-a", f("-", A)), ("-(a)", f("-", A)), ("-(a, b)", f("-", A, B)), ("- (a, b)", f("-", f(",", A, B))),
    ("+1", f("+", n(1))),
    ("-1^2", f("^", n(-1), n(2))), ("- 1^2", f("^", n(-1), n(2))), ("-a^2", f("-", f("^", A, n(2)))),
    ("-(1)^2", f("^", f("-", n(1)), n(2))), ("- (1)^2", f("-", f("^", n(1), n(2)))), ("-a+b", f("+", f("-", A), B)),
    ("[-]", ("list", MINUS)), ("- (-)", f("-", MINUS)), ("(-)-(-)", f("-", MINUS, MINUS)),
    ("\\+a=b", f("\\+", f("=", A, B))),
])
def test_signs_and_prefix_operators(text, expected):
    assert argument(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("a-b-c", f("-", f("-", A, B), C)), ("a^b^c", f("^", A, f("^", B, C))), ("a-b*c", f("-", A, f("*", B, C))),
    ("a*b-c", f("-", f("*", A, B), C)), ("(a:-b,c;a->b)", f(":-", A, f(";", f(",", B, C), f("->", A, B)))),
    ("a= \\ b", f("=", A, f("\\", B))), ("a=(b)", f("=", A, B)), ("a = =(b, c)", f("=", A, f("=", B, C))),
])
def test_priorities_and_grouping(text, expected):
    assert argument(text) == expected


@pytest.mark.parametrize("operators, text, expected", [
    ("9, fy, p). :- op(9, yf, q", "p a q", f("p", f("q", A))),
    ("9, fy, p). :- op(9, yfx, q", "p a q b", f("p", f("q", A, B))),
    ("9, fx, p). :- op(9, yfx, q", "p a q b", f("q", f("p", A), B)),
    ("9, xfy, p). :- op(9, yfx, q", "a p b q c", f("p", A, f("q", B, C))),
    ("9, fy, p). :- op(9, xfy, p", "a p p p b", f("p", A, f("p", f("p", B)))),
    ("9, fy, p). :- op(9, yf, p", "p a p", f("p", f("p", A))),
    ("9, xf, [p, q]", "a p - b q", f("-", f("p", A), f("q", B))), ("700, xfx, var", "a var X", f("var", A, X)),
    ("9, xfx, 'x y'", "a'x y'b", f("x y", A, B)), ("0, xfx, =", "[=, '=']", ("list", ("atom", "="), ("atom", "="))),
    ("1100, xfy, '|'", "[(a|b)|c]", ("list", "|", f("|", A, B), C)), ("200, xfy, '.'", "a.b", ("list", "|", A, B)),
    # A prefix operator before a parenthesis that holds no arguments takes the term in it.
    ("900, fy, p", "p(a->b, c)", f("p", f("->", A, f(",", B, C)))), ("900, fy, p", "p(a, b)", f("p", A, B)),
])
def test_declared_operators(operators, text, expected):
    assert argument(text, f":- op({operators}).") == expected


def test_clauses_and_positions():
    program = parse_source("p(X) :-\n  q(X), X = 1.\np --> [a], q.\n:- initialization(main).\n", "t.pl")
    q = f("q", X)
    assert program.shape() == (
        "program", ("rule", f("p", X), f(",", q, f("=", X, n(1)))),
        ("grammar_rule", ("atom", "p"), f(",", ("list", A), ("atom", "q"))),
        ("directive", f("initialization", ("atom", "main"))))
    goals = program.children[0].children[1]
    positions = [(node.position.line, node.position.column) for node in (goals, *goals.children)]
    assert positions == [(2, 7), (2, 3), (2, 11)]


def test_queries_and_their_answers_are_no_clauses():
    text = "?- p(X).\n   X = 1\n;  false.\n?- q.\n   true.\ntrue.\nr. false. end_of_file. ) not read"
    assert [item[0] for item in items(text)] == [
        "query", "answer", "query", "answer", "answer", "fact", "fact", "end_of_file"]


def test_imports_supply_operators():
    library = ":- module(m, [p/1, op(700, xfx, ===>), op(200, fy, ~)]). :- op(700, xfx, private)."
    text = ":- use_module(library(sub/m)). a ===> ~b."
    expected = ("fact", f("===>", A, f("~", B)))
    assert module_operators(library, "m.pl") == [Operator(700, "xfx", "===>"), Operator(200, "fy", "~")]
    assert module_operators(":- op(9, xf, p). a p.", "plain.pl") == [Operator(9, "xf", "p")]
    for source in (library, module_operators(library, "m.pl"), [(700, "xfx", "===>"), (200, "fy", "~")]):
        assert items(text, {"library(sub/m)": source})[1] == expected
    assert items(text.replace("library(sub/m)", "'../m'"), {"../m": library})[1] == expected
    only = ":- use_module(library(m), [op(200, fy, ~), op(9, xf, absent)])."
    assert items(only + " ~a.", {"library(m)": library})[1] == ("fact", f("~", A))
    assert failure(only + " a absent.", {"library(m)": library})[1:3] == (67, None)
    back = ":- use_module(library(m)). :- use_module(library(m), []). a ===> b."
    assert failure(back, {"library(m)": library})[1:3] == (61, None)
    assert items(":- module(n, [op(700, xfx, ===>)]). a ===> b.")[1] == ("fact", f("===>", A, B))


def test_unknown_imported_operators_have_a_code():
    text = ":- use_module(library(m)). :- use_module(n). a. b ===> c."
    assert failure(text) == (1, 51, UNKNOWN, "an operator is missing before ===>; "
                                             "the operators of library(m) and 1 more imported files are not known")
    assert parse_source(text[:48], "t.pl").value == ("library(m)", "n")
    # An import list without op/3 brings no operators, whatever the file exports.
    assert failure(":- use_module(library(m), [p/1]). b ===> c.")[2] is None
    assert items(":- use_module(library(m), [op(9, xf, p)]). a p.")[1] == ("fact", f("p", A))


@pytest.mark.parametrize("text, line, column, message", [
    ("a b.", 1, 3, "an operator is missing before b"), ("f (a).", 1, 3, "an operator is missing before ("),
    ("X(a).", 1, 2, "an operator is missing before ("), ("f(a)(b).", 1, 5, "an operator is missing before ("),
    ("f(,).", 1, 3, "a term is missing before ,"), ("f().", 1, 3, "a term is missing before )"),
    ("a :- b,.", 1, 8, "a term is missing before the end of the clause"), ("[a|].", 1, 4, "a term is missing before ]"),
    ("[a|b|c].", 1, 5, "| cannot follow the tail of a list"), ("(a|b).", 1, 3, "an operator is missing before |"),
    ("[a).", 1, 3, "] is missing before )"), ("f(a.", 1, 4, ") is missing before the end of the clause"),
    ("a).", 1, 2, ") closes nothing"), ("((a)(b).", 1, 5, "an operator is missing before ("),
    ("a = b = c.", 1, 7, "a term of priority 700 cannot stand before = (700, xfx)"),
    ("a = \\+ b.", 1, 5, "a term of priority 900 cannot stand after = (700, xfx)"),
    ("f(a :- b).", 1, 5, "a term of priority 1200 needs parentheses here"),
    ("[a -> b|c].", 1, 4, "a term of priority 1050 needs parentheses here"),
    ("- = a.", 1, 3, "the operator = has no left operand; an operator that is an operand needs parentheses"),
    ("a = - .", 1, 7, "a term is missing before the end of the clause"),
    ("a\n:- b\n\n:- c.", 4, 1, "a term of priority 1200 cannot stand before :- (1200, xfx)"),
    ("a :- b", 1, 7, "the text ends before the '.' that ends this clause"),
    ("X.", 1, 1, "a clause must be a callable term"),
    (":- 9001.", 1, 4, "a directive must be a callable term"),
])
def test_terms_that_do_not_read(text, line, column, message):
    assert failure(text) == (line, column, None, message)


@pytest.mark.parametrize("text, column, message", [
    ("a. /* b", 4, "this block comment has no end"), ("f('ab).", 3, "this quoted text has no closing '"),
    ("f(\"a\nb\").", 5, "a line break in quoted text needs a backslash before it"),
    ("f('\\e').", 4, "unknown escape sequence"),
    ("f('a\tb').", 5, "the character U+0009 in quoted text must be written as an escape"),
    ("f('\\x41').", 4, "a numeric escape needs digits and a closing backslash"),
    ("f('\\xD800\\').", 4, "this escape is not a Unicode character"), ("f(`a`).", 3, "back-quoted text is not a term"),
    ("f(1_a).", 4, "a digit must follow '_' in a number"), ("f(1.0e999).", 3, "this number is too large for a float"),
    ("f(1e10).", 4, "an operator is missing before e10"), ("f(→).", 3, "unexpected character U+2192"),
    ("f(a\u00a0).", 4, "unexpected character U+00A0"),
])
def test_text_that_has_no_tokens(text, column, message):
    assert failure(text) == (1, column, None, message)


def test_a_mark_at_the_start_of_a_name_has_a_code():
    assert failure("f(\u093e).")[1:3] == (3, "prolog.unsupported.name-starts-with-mark")


@pytest.mark.parametrize("goal, column, message", [
    ("op(4000, xfx, a)", 7, "the priority 4000 is not between 0 and 1200"),
    ("op(P, xfx, a)", 7, "the priority of an operator must be an integer"),
    ("op(9, moin, a)", 10, "the type of an operator must be xfx, xfy, yfx, fx, fy, xf or yf"),
    ("op(9, xfx, [a, X])", 19, "the name of an operator must be an atom"),
    ("op(9, xfx, {})", 15, "'{}' cannot be declared as an operator"),
    ("op(9, xfx, ',')", 15, "',' cannot be declared as an operator"),
    ("op(1000, xfy, '|')", 18, "'|' can only be an infix operator with a priority above 1000"),
    ("op(9, xf, +)", 4, "+ cannot be both an infix and a postfix operator"),
    ("module(m, X)", 14, "a list of exports is expected here"),
    ("use_module(X)", 15, "a module file must be a name, a path of names or library(...)"),
    ("set_prolog_flag(double_quotes, X)", 35, "the flag double_quotes must be chars, codes or atom"),
])
def test_directives_that_the_reader_cannot_apply(goal, column, message):
    assert failure(f":- {goal}.") == (1, column, None, message)


def test_long_and_deep_clauses_do_not_recurse():
    size = 20_000
    for text in (", ".join(["b"] * size), "[" + ", ".join(["b"] * size) + "]", "(" * size + "b" + ")" * size,
                 "[" * size + "]" * size, "- " * size + "b", "f(" * size + "b" + ")" * size):
        assert len(parse_source(f"a :- {text}.", "t.pl").children) == 1


def conformity_cases():
    """The texts that Scryer's conformity table reads or rejects, each after the op/3 goals that precede it."""
    path = "tests-pl/iso-conformity-tests.pl"
    program = parse_source((SCRYER / path).read_text(encoding="utf-8"), path, {"library(dcgs)": [(1105, "xfy", "|")]})
    for item in program.children:
        if item.kind != "rule" or not str(item.children[0].value).startswith("test_"):
            continue
        directives, goals = "", [item.children[1]]
        while goals:
            goal = goals.pop()
            if goal.kind != "compound":
                continue
            name, arguments = goal.value, goal.children
            if name == "op" and arguments[0].kind == "integer":
                try:
                    for operator in declared_operators(goal):
                        quoted = operator.name.replace("\\", "\\\\").replace("'", "\\'")
                        directives += f":- op({operator.priority}, {operator.type}, '{quoted}').\n"
                except SourceError:
                    pass  # The table checks here that op/3 refuses this operator.
            elif name in ("read_from_chars", "test_syntax_error") and arguments[0].kind == "string":
                yield item.children[0].value, directives + arguments[0].value, name == "read_from_chars"
            else:
                goals.extend(reversed(arguments))


def test_scryers_conformity_table():
    wrong, count = [], 0
    for name, text, reads in conformity_cases():
        count += 1
        try:
            parse_source(text, name)
        except SourceError as error:
            if reads:
                wrong.append(str(error))
        else:
            if not reads:
                wrong.append(f"{name} was read")
    assert wrong == [] and count == 171


def test_the_frontier_record_matches_the_reader():
    sys.path.insert(0, str(ROOT / "scripts"))
    from source_frontier import blocker, record_path, sources
    record = json.loads(record_path("prolog").read_text(encoding="utf-8"))
    names = sources("prolog")
    assert record["files"] == len(names) and set(record["blocked"]) <= set(names)
    for name in ("lib/clpz.pl", "lib/clpb.pl", "lib/crypto.pl", "lib/builtins.pl", "lib/lists.pl", "lib/dcgs.pl",
                 "lib/format.pl", "lib/ops_and_meta_predicates.pl", "lib/when.pl", "loader.pl", "toplevel.pl",
                 "examples/utf8.pl", "tests/builtins.pl"):
        assert blocker("prolog", name) == (name, record["blocked"].get(name))


def test_a_file_needs_the_operators_of_the_files_it_imports():
    root = SCRYER / "src/lib"
    libraries = {f"library({path.relative_to(root).with_suffix('').as_posix()})": path.read_text(encoding="utf-8")
                 for path in root.rglob("*.pl")}
    for name in ("clpz", "clpb", "crypto", "when", "simplex", "tabling/trie"):
        source = libraries[f"library({name})"]
        with pytest.raises(SourceError) as caught:
            parse_source(source, name)
        assert caught.value.code == UNKNOWN
        assert parse_source(source, name, libraries).kind == "program"
