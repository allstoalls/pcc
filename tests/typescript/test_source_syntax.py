"""The TypeScript parser: tokens, semicolon insertion, expressions, types, declarations and diagnostics."""
import json
from pathlib import Path
import sys

import pytest

from pcc.frontends.source_tree import SourceError
from pcc.frontends.typescript import parse_source

ROOT = Path(__file__).resolve().parents[2]


def name(text):
    return ("identifier", text)


A, B, C, D, E, X = (name(letter) for letter in "abcdex")
ONE, TWO = ("number", 1.0), ("number", 2.0)
T, U, V = (("type_reference", name(letter)) for letter in "TUV")
STRING, NUMBER, VOID = (("keyword_type", word) for word in ("string", "number", "void"))
OPTIONAL, REST = ("optional",), ("rest",)


def statements(text, filename="t.ts"):
    return list(parse_source(text, filename).shape()[2:])


def statement(text, filename="t.ts"):
    found, = statements(text, filename)
    return found


def run(expression):
    return ("expression_statement", expression)


def expression(text, filename="t.ts"):
    kind, found = statement(text, filename)
    assert kind == "expression_statement"
    return found


def type_of(text):
    kind, alias, found = statement(f"type Z = {text}")
    assert (kind, alias) == ("type_alias", name("Z"))
    return found


def failure(text, filename="t.ts"):
    """Line, column, code and message of the first error."""
    with pytest.raises(SourceError) as caught:
        parse_source(text, filename)
    error = caught.value
    return error.position.line, error.position.column, error.code, str(error).removeprefix(f"{error.position}: ")


def binary(operator, left, right):
    return ("binary", operator, left, right)


def assign(left, right, operator="="):
    return ("assignment", operator, left, right)


def call(function, *arguments):
    return ("call", function, ("arguments", *arguments))


def member(target, field, link=None):
    return ("member", *([link] if link else []), target, name(field))


def param(target, *rest):
    return ("parameter", target, *rest)


def params(*items):
    return ("parameters", *(param(item) if item[0] == "identifier" else item for item in items))


def arrow(parameters, *rest):
    return ("arrow_function", params(*parameters), *rest)


def annotated(kind):
    return ("type_annotation", kind)


def returns(kind):
    return ("return_type", kind)


def let(target, value=None, keyword="let"):
    return ("variables", keyword, ("variable", target, *([("initializer", value)] if value else [])))


def modifier(word):
    return ("modifier", word)


# Tokens.

@pytest.mark.parametrize("text, value", [
    ("0", 0.0), ("1_000.5_0e1_0", 1000.5e10), (".5", 0.5), ("5.", 5.0), ("0xfF_f", 4095.0), ("0b1_01", 5.0),
    ("0O17", 15.0), ("9007199254740993", 9007199254740992.0), ("1e400", float("inf")),
])
def test_numbers(text, value):
    assert expression(text) == ("number", value)


def test_bigints_are_exact():
    assert expression("9007199254740993n") == ("bigint", 9007199254740993)
    assert expression("0xffn") == ("bigint", 255)


@pytest.mark.parametrize("text, units", [
    (r"'a\n\x41\u0042\u{43}\0\q'", "a\nABC\0q"), ('"it\'s \\\n joined"', "it's  joined"),
    (r"'\u{1F600}'", "\U0001F600"), (r"'\ud83d\ude00'", "\U0001F600"), ("'\U0001F600'", "\U0001F600"),
    (r"'\ud83d'", "\ud83d"), (r"'\ude00\ud83d'", "\ude00\ud83d"), ("'\u2028'", "\u2028"),
])
def test_strings_hold_utf16_code_units(text, units):
    kind, value = expression(text)
    assert kind == "string"
    assert value.encode("utf-16-le", "surrogatepass") == units.encode("utf-16-le", "surrogatepass")


def test_templates_keep_the_raw_text():
    assert expression("`a\\n${b}\r\n${`${c}`}`") == (
        "template", ("template_text", ("a\n", "a\\n")), B, ("template_text", ("\n", "\n")),
        ("template", ("template_text", ("", "")), C, ("template_text", ("", ""))), ("template_text", ("", "")))
    assert expression("a`\\ud800${{b}}\\unicode`") == (
        "tagged_template", A, ("template", ("template_text", ("\ud800", "\\ud800")), ("object", ("shorthand", B)),
                               ("template_text", (None, "\\unicode"))))


def test_names_with_escapes_are_not_keywords():
    assert expression(r"\u0061\u{62}") == name("ab")
    assert expression(r"a.\u0069f") == member(A, "if")
    assert statements("var ñ, 变量, _$, \U0001d4b3")[0][2:] == tuple(
        ("variable", name(word)) for word in ("ñ", "变量", "_$", "\U0001d4b3"))
    assert failure(r"\u0069f (a) b")[:2] == (1, 1)


@pytest.mark.parametrize("text, expected", [
    ("a / b / c", binary("/", binary("/", A, B), C)),
    ("a = /=[/\\]]\\//gu", assign(A, ("regular_expression", ("=[/\\]]\\/", "gu")))),
    ("a++ / b", binary("/", ("postfix_update", "++", A), B)),
    ("(a) / b", binary("/", ("parenthesized", A), B)),
    ("a[1] /b/ c", binary("/", binary("/", ("index", A, ONE), B), C)),
    ("`${a / b}` / c", binary(
        "/", ("template", ("template_text", ("", "")), binary("/", A, B), ("template_text", ("", ""))), C)),
    ("typeof /a/", ("unary", "typeof", ("regular_expression", ("a", "")))),
])
def test_a_slash_divides_or_starts_a_regular_expression(text, expected):
    assert expression(text) == expected


def test_a_regular_expression_can_follow_a_block_or_a_condition():
    pattern = ("regular_expression", ("b", ""))
    assert statements("{} /b/.c\nif (a) /b/") == [("block",), run(member(pattern, "c")), ("if", A, run(pattern))]


# Semicolon insertion.

@pytest.mark.parametrize("text, expected", [
    ("a\nb", [run(A), run(B)]),
    ("a\n++b", [run(A), run(("prefix_update", "++", B))]),
    ("a\n(b)", [run(call(A, B))]),
    ("a\n[b]", [run(("index", A, B))]),
    ("a\n/b/c", [run(binary("/", binary("/", A, B), C))]),
    ("a\n`b`", [run(("tagged_template", A, ("template", ("template_text", ("b", "b")))))]),
    ("a /* \n */ b", [run(A), run(B)]),
    ("{ a }", [("block", run(A))]),
    ("do a; while (b) c", [("do_while", run(A), B), run(C)]),
    ("a\nas\nb", [run(A), run(name("as")), run(B)]),
    ("a\n! b", [run(A), run(("unary", "!", B))]),
])
def test_line_ends_and_semicolons(text, expected):
    assert statements(text) == expected


def test_restricted_productions():
    assert statement("function a() { return\nb }")[-1] == ("block", ("return",), run(B))
    assert statement("a: while (b) { continue\na; break a }") == (
        "labeled", A, ("while", B, ("block", ("continue",), run(A), ("break", A))))
    assert statement("function* a() { yield\nb; yield c }")[-1] == ("block", run(("yield",)), run(B), run(("yield", C)))
    assert statements("async\nfunction a() {}")[0] == run(name("async"))
    assert statements("async\na => b") == [run(name("async")), run(arrow([A], B))]
    assert failure("throw\na") == (2, 1, None, "expected an expression on the line of 'throw', found 'a'")
    assert failure("(a)\n=> b") == (2, 1, None, "expected an expression, found '=>'")


def test_contextual_words_are_names_before_a_line_end():
    for word in ("type", "declare", "namespace", "abstract", "interface", "module"):
        assert statements(f"{word}\na") == [run(name(word)), run(A)]
    assert statements("type = 1; type(a); declare.b; namespace[c]") == [
        run(assign(name("type"), ONE)), run(call(name("type"), A)), run(member(name("declare"), "b")),
        run(("index", name("namespace"), C))]
    assert statements("using(a); await(b)") == [run(call(name("using"), A)), run(call(name("await"), B))]


@pytest.mark.parametrize("text, where", [("a b", (1, 3)), ("a = 1 b = 2", (1, 7)), ("if (a) b else c", (1, 10)),
                                         ("let a = 1 let b", (1, 11)), ("do a while (b)", (1, 6))])
def test_a_semicolon_is_missing(text, where):
    line, column, code, message = failure(text)
    assert (line, column) == where and code is None and message.startswith("expected ';', found")


# Expressions.

@pytest.mark.parametrize("text, expected", [
    ("a + b * c - d", binary("-", binary("+", A, binary("*", B, C)), D)),
    ("a ** b ** c", binary("**", A, binary("**", B, C))),
    ("a || b && c | d", binary("||", A, binary("&&", B, binary("|", C, D)))),
    ("a ?? b ?? c", binary("??", binary("??", A, B), C)),
    ("a = b += c", assign(A, assign(B, C, "+="))),
    ("a >>>= b >>> c", assign(A, binary(">>>", B, C), ">>>=")),
    ("a >= b > c", binary(">", binary(">=", A, B), C)),
    ("a in b instanceof c", binary("instanceof", binary("in", A, B), C)),
    ("a ? b : c ? d : e", ("conditional", A, B, ("conditional", C, D, E))),
    ("a?.5:b", ("conditional", A, ("number", 0.5), B)),
    ("a, b, c", ("sequence", A, B, C)),
    ("-a - -b", binary("-", ("unary", "-", A), ("unary", "-", B))),
    ("a as T as U + b", binary("+", ("as", ("as", A, T), U), B)),
])
def test_operators(text, expected):
    assert expression(text) == expected


def test_calls_and_members():
    assert expression("a.b?.[c]?.(d)!.e") == member(
        ("non_null", ("call", "?.", ("index", "?.", member(A, "b"), C), ("arguments", D))), "e")
    assert expression("new a.b(c).d") == member(("new", member(A, "b"), ("arguments", C)), "d")
    assert expression("new new a()()") == ("new", ("new", A, ("arguments",)), ("arguments",))
    assert expression("new a") == ("new", A)
    assert expression("a(...b, c,)") == call(A, ("spread", B), C)
    assert expression("[a, , ...b, ]") == ("array", A, ("hole",), ("spread", B))
    assert expression("this.#a in b") == binary("in", ("member", ("this",), ("private_name", "#a")), B)
    assert expression("import('a', { with: b })") == (
        "import_call", ("arguments", ("string", "a"), ("object", ("property", name("with"), B))))
    assert expression("import.meta.a") == member(("meta_property", "import.meta"), "a")


def test_long_chains_do_not_nest_the_parser():
    count = 3000
    for text in ("a" + ".b()" * count, "a" + " + a" * count, "a ? b : " * count + "c", "if (a) {} else " * count + "{}",
                 "type Z = " + "T extends U ? V : " * count + "T", "a, " * count + "a"):
        assert len(parse_source(text, "t.ts").children) == 1
    assert failure("(" * count + ")" * count)[2] == "typescript.unsupported.nesting-depth"


def test_object_literals():
    assert expression("""({ a, b: 1, 'c': 2, [d]: e, ...x, get a() { return b }, set a(b) {}, async *c() {},
                            get: 1, async, if: 2 })""") == (
        "parenthesized", (
            "object", ("shorthand", A), ("property", B, ONE), ("property", ("string", "c"), TWO),
            ("property", ("computed_name", D), E), ("spread", X),
            ("getter", A, ("parameters",), ("block", ("return", B))), ("setter", A, params(B), ("block",)),
            ("method", "generator", modifier("async"), C, ("parameters",), ("block",)),
            ("property", name("get"), ONE), ("shorthand", name("async")), ("property", name("if"), TWO)))


def test_destructuring_assignment():
    assert expression("[a, { b = 1 }] = c") == assign(
        ("array", A, ("object", ("shorthand", B, ("initializer", ONE)))), C)
    assert failure("a({ b = 1 })") == (1, 7, None, "a default value is allowed only in a pattern")
    assert failure("[...a, b] = c") == (1, 2, None, "a rest element must be the last one")
    assert failure("({ a: 1 } = b)") == (1, 7, None, "invalid assignment target")
    assert failure("a?.b = c") == (1, 1, None, "an optional chain cannot be an assignment target")
    assert failure("a + b = c") == (1, 1, None, "invalid assignment target")


@pytest.mark.parametrize("text, expected", [
    ("() => a", arrow([], A)),
    ("a => ({}).b", arrow([A], member(("parenthesized", ("object",)), "b"))),
    ("(a, b) => c", arrow([A, B], C)),
    ("(a, b)", ("parenthesized", ("sequence", A, B))),
    ("(a?: T, ...b: U) => c", arrow([param(A, OPTIONAL, annotated(T)), ("parameter", REST, B, annotated(U))], C)),
    ("({ a, b: [c] }, d = 1) => x", arrow([
        param(("object_pattern", ("binding", A), ("binding", B, ("array_pattern", ("binding", C))))),
        param(D, ("initializer", ONE))], X)),
    ("async (a): Promise => await a", ("arrow_function", modifier("async"), params(A),
                                      returns(("type_reference", name("Promise"))), ("await", A))),
    ("async (a)", call(name("async"), A)),
    ("async a => a", ("arrow_function", modifier("async"), params(A), A)),
    ("a ? (b) : c => d", ("conditional", A, ("parenthesized", B), arrow([C], D))),
    ("a ? (b) => c : d", ("conditional", A, arrow([B], C), D)),
    ("a ? (b): T => c : d", ("conditional", A, arrow([B], returns(T), C), D)),
    ("<T>(a: T): a is U => b", ("arrow_function", ("type_parameters", ("type_parameter", name("T"))),
                               params(param(A, annotated(T))), returns(("type_predicate", A, U)), B)),
])
def test_arrow_functions(text, expected):
    assert expression(text) == expected


@pytest.mark.parametrize("text, expected", [
    ("a<T>(b)", ("call", A, ("type_arguments", T), ("arguments", B))),
    ("a<T, U<V>>(b)", ("call", A, ("type_arguments", T, ("type_reference", name("U"), ("type_arguments", V))),
                       ("arguments", B))),
    ("a < b > c", binary(">", binary("<", A, B), C)),
    ("a(b < c, d > e)", call(A, binary("<", B, C), binary(">", D, E))),
    ("a<T>", ("instantiation", A, ("type_arguments", T))),
    ("a<T>`b`", ("tagged_template", A, ("type_arguments", T), ("template", ("template_text", ("b", "b"))))),
    ("new a<T>(b)", ("new", A, ("type_arguments", T), ("arguments", B))),
    ("a?.<T>(b)", ("call", "?.", A, ("type_arguments", T), ("arguments", B))),
    ("a<<T>() => void>(b)", ("call", A, ("type_arguments", (
        "function_type", ("type_parameters", ("type_parameter", name("T"))), ("parameters",), returns(VOID))),
        ("arguments", B))),
    ("a < b >> c", binary("<", A, binary(">>", B, C))),
    ("<T>a.b", ("type_assertion", T, member(A, "b"))),
    ("a as const", ("as", A, ("const_type",))),
    ("a as T[] satisfies U", ("satisfies", ("as", A, ("array_type", T)), U)),
    ("(a as T).b = c", assign(member(("parenthesized", ("as", A, T)), "b"), C)),
])
def test_type_arguments_and_assertions(text, expected):
    assert expression(text) == expected


def test_await_depends_on_the_file_being_a_module():
    assert statements("await (a)") == [run(call(name("await"), A))]
    assert statements("await (a); export {}")[0] == run(("await", ("parenthesized", A)))
    assert parse_source("await a", "t.ts").value == "script"
    assert failure("function a() { await b }") == (
        1, 16, None, "'await' is allowed only in an async function or a module")


# Types.

@pytest.mark.parametrize("text, expected", [
    ("| T | U & V", ("union_type", T, ("intersection_type", U, V))),
    ("readonly T[][1]", ("type_operator", "readonly", (
        "indexed_access_type", ("array_type", T), ("literal_type", ONE)))),
    ("keyof typeof a.b", ("type_operator", "keyof", ("type_query", ("qualified_name", A, B)))),
    ("-1 | 'a' | null | true", ("union_type", ("literal_type", ("unary", "-", ONE)), ("literal_type", ("string", "a")),
                               ("keyword_type", "null"), ("literal_type", ("true",)))),
    ("[a: T, b?: U, ...c: V]", ("tuple_type", ("named_tuple_member", A, T), ("named_tuple_member", B, OPTIONAL, U),
                               ("named_tuple_member", REST, C, V))),
    ("[T, U?, ...V]", ("tuple_type", T, ("optional_type", U), ("rest_type", V))),
    ("(a, b?: T) => a is U", ("function_type", params(A, param(B, OPTIONAL, annotated(T))),
                              returns(("type_predicate", A, U)))),
    ("abstract new () => T", ("constructor_type", modifier("abstract"), ("parameters",), returns(T))),
    ("(T)", ("parenthesized_type", T)),
    ("`a${T}`", ("template_literal_type", ("template_text", ("a", "a")), T, ("template_text", ("", "")))),
    ("typeof import('a').b<T>", ("import_type", "typeof", ("string", "a"), ("qualifier", B), ("type_arguments", T))),
    ("T extends U ? V : T extends V ? U : T", ("conditional_type", T, U, V, ("conditional_type", T, V, U, T))),
    ("T extends (infer a extends U)[] ? a : V", (
        "conditional_type", T, ("array_type", ("parenthesized_type", ("infer_type", A, ("constraint", U)))),
        ("type_reference", A), V)),
    ("T extends infer a extends U ? V : T", ("conditional_type", T, ("infer_type", A, ("constraint", U)), V, T)),
    ("T extends () => T extends U ? 1 : 2 ? U : V", (
        "conditional_type", T, ("function_type", ("parameters",), returns(
            ("conditional_type", T, U, ("literal_type", ONE), ("literal_type", TWO)))), U, V)),
    ("{ -readonly [a in T as U]+?: V }", ("mapped_type", ("readonly", "-"), ("mapped_parameter", A, T),
                                        ("name_type", U), ("optional", "+"), annotated(V))),
])
def test_types(text, expected):
    assert type_of(text) == expected


def test_members_of_object_types():
    assert type_of("""{ a: T; b?(): U, readonly [c: string]: V; new (): T
                        <T>(): U; get d(): T; set d(a); get: T; readonly?: U }""") == (
        "object_type", ("property_signature", A, annotated(T)),
        ("method_signature", B, OPTIONAL, ("parameters",), returns(U)),
        ("index_signature", modifier("readonly"), params(param(C, annotated(STRING))), annotated(V)),
        ("construct_signature", ("parameters",), returns(T)),
        ("call_signature", ("type_parameters", ("type_parameter", name("T"))), ("parameters",), returns(U)),
        ("getter", D, ("parameters",), returns(T)), ("setter", D, params(A)),
        ("property_signature", name("get"), annotated(T)),
        ("property_signature", name("readonly"), OPTIONAL, annotated(U)))


def test_assertion_signatures():
    assert statement("function a(b): asserts b is T;") == (
        "function_declaration", A, params(B), returns(("type_predicate", "asserts", B, T)))
    assert statement("function a(): asserts this;")[-1] == returns(("type_predicate", "asserts", ("this_type",)))
    assert statement("function a(asserts): asserts is T;")[-1] == returns(("type_predicate", name("asserts"), T))


def test_closing_brackets_of_type_arguments_are_split():
    assert statement("let a: T<U<V>>= b") == ("variables", "let", ("variable", A, annotated(
        ("type_reference", name("T"), ("type_arguments", ("type_reference", name("U"), ("type_arguments", V))))),
        ("initializer", B)))


# Statements.

def test_loops():
    empty = ("empty",)
    assert statements("""for (;;); for (let a = (b in c); a;); for (a.b in c); for (const a of b);
                         for (var a in b, c);""") == [
        ("for", ("omitted",), ("omitted",), ("omitted",), empty),
        ("for", let(A, ("parenthesized", binary("in", B, C))), A, ("omitted",), empty),
        ("for_in", member(A, "b"), C, empty), ("for_of", let(A, keyword="const"), B, empty),
        ("for_in", let(A, keyword="var"), ("sequence", B, C), empty)]
    assert expression("async () => { for await (a of b); }")[-1] == ("block", ("for_of", "await", A, B, empty))
    assert statement("for (using of a);") == ("for_of", name("using"), A, empty)
    assert statement("for await (const [a] of b);")[1:3] == (
        "await", ("variables", "const", ("variable", ("array_pattern", ("binding", A)))))


def test_other_statements():
    assert statement("switch (a) { case b: c; default: }") == ("switch", A, ("case", B, run(C)), ("default",))
    assert statement("try {} catch ({ a }) {} finally {}") == (
        "try", ("block",), ("catch", ("variable", ("object_pattern", ("binding", A))), ("block",)),
        ("finally", ("block",)))
    assert statements("using a = b; { await using c = d }") == [
        let(A, B, "using"), ("block", let(C, D, "await using"))]
    assert statement("let { a, b: [, c = 1], ...d } = x, e!: T") == (
        "variables", "let", ("variable", (
            "object_pattern", ("binding", A),
            ("binding", B, ("array_pattern", ("hole",), ("binding", C, ("initializer", ONE)))),
            ("binding", REST, D)), ("initializer", X)), ("variable", E, ("definite",), annotated(T)))


# Declarations.

def test_classes():
    text = """abstract class A<in out T> extends B<U> implements C, D.E {
        static #a = 1; declare readonly b?: T; accessor c; d!: U; static { a }
        constructor(private a, readonly b?: T);
        protected abstract get e(): T
        static async *[x]() {}
        [a: string]: T
        get; static
        override a() {};
    }"""
    assert statement(text) == (
        "class_declaration", modifier("abstract"), name("A"),
        ("type_parameters", ("type_parameter", modifier("in"), modifier("out"), name("T"))),
        ("extends", ("heritage", name("B"), ("type_arguments", U))),
        ("implements", ("heritage", name("C")), ("heritage", ("qualified_name", name("D"), name("E")))),
        ("class_body",
         ("property", modifier("static"), ("private_name", "#a"), ("initializer", ONE)),
         ("property", modifier("declare"), modifier("readonly"), B, OPTIONAL, annotated(T)),
         ("property", modifier("accessor"), C), ("property", D, ("definite",), annotated(U)),
         ("static_block", ("block", run(A))),
         ("constructor", params(param(modifier("private"), A), param(modifier("readonly"), B, OPTIONAL, annotated(T)))),
         ("getter", modifier("protected"), modifier("abstract"), E, ("parameters",), returns(T)),
         ("method", "generator", modifier("static"), modifier("async"), ("computed_name", X), ("parameters",),
          ("block",)),
         ("index_signature", params(param(A, annotated(STRING))), annotated(T)),
         ("property", name("get")),
         ("method", modifier("static"), modifier("override"), A, ("parameters",), ("block",)), ("empty",)))


def test_decorators():
    assert statement("@a.b(c) @(d) export class E { @a b; @a() c(@b d) {} }") == (
        "class_declaration", ("decorator", call(member(A, "b"), C)), ("decorator", ("parenthesized", D)),
        modifier("export"), name("E"), ("class_body", ("property", ("decorator", A), B),
                    ("method", ("decorator", call(A)), C, params(param(("decorator", B), D)), ("block",))))
    assert failure("@a function b() {}") == (1, 4, None, "expected a class after the decorator, found 'function'")


def test_ambient_and_type_declarations():
    assert statement("declare module 'a' { const b: T; export = b }") == (
        "namespace", "module", modifier("declare"), ("string", "a"),
        ("block", ("variables", "const", ("variable", B, annotated(T))), ("export_assignment", B)))
    assert statement("namespace a.b { export const enum c { d = 1, 'e' } }") == (
        "namespace", "namespace", ("qualified_name", A, B), ("block", (
            "enum", modifier("export"), modifier("const"), C, ("enum_member", D, ("initializer", ONE)),
            ("enum_member", ("string", "e")))))
    assert statement("interface a<T = U> extends b, c.d<T> { x: T }") == (
        "interface", A, ("type_parameters", ("type_parameter", name("T"), ("default_type", U))),
        ("extends", ("heritage", B), ("heritage", ("qualified_name", C, D), ("type_arguments", T))),
        ("object_type", ("property_signature", X, annotated(T))))
    assert statement("declare global { var a: T }")[1:4] == ("global", modifier("declare"), name("global"))
    assert statement("const a: T", "t.d.ts") == ("variables", "const", ("variable", A, annotated(T)))
    assert failure("const a: T") == (1, 11, None, "expected an initializer, found the end of the file")


def test_overloads():
    assert statements("function a(b: T): U\nfunction a(b) {}") == [
        ("function_declaration", A, params(param(B, annotated(T))), returns(U)),
        ("function_declaration", A, params(B), ("block",))]


def test_imports():
    source = ("string", "x")
    assert statements("""import a, { b as c, type d, type as e, type as as as } from "x" with { type: "json" }
        import type { a } from "x"; import type a from "x"; import type, * as b from "x"; import "x"
        import a = require("x"); import type b = c.d; import defer * as e from "x" """) == [
        ("import", ("default_import", A),
         ("named_imports", ("import_specifier", B, C), ("import_specifier", "type", D),
          ("import_specifier", name("type"), E), ("import_specifier", "type", name("as"), name("as"))), source,
         ("import_attributes", "with", ("import_attribute", name("type"), ("string", "json")))),
        ("import", "type", ("named_imports", ("import_specifier", A)), source),
        ("import", "type", ("default_import", A), source),
        ("import", ("default_import", name("type")), ("namespace_import", B), source), ("import", source),
        ("import_equals", A, ("external_module", source)), ("import_equals", "type", B, ("qualified_name", C, D)),
        ("import", "defer", ("namespace_import", E), source)]
    assert parse_source("import.meta", "t.ts").value == "module"


def test_exports():
    source = ("string", "x")
    assert statements("""export { a, b as default, type c }; export type { a } from "x"; export * from "x"
        export * as b from "x"; export default a => b; export default abstract class {}
        export as namespace c; export async function d() {} export type e = T; export import a = b.c""") == [
        ("export", ("named_exports", ("export_specifier", A), ("export_specifier", B, name("default")),
                    ("export_specifier", "type", C))),
        ("export", "type", ("named_exports", ("export_specifier", A)), source), ("export", ("export_all",), source),
        ("export", ("export_all", B), source), ("export_default", arrow([A], B)),
        ("class_declaration", modifier("export"), modifier("default"), modifier("abstract"), ("class_body",)),
        ("export_as_namespace", C),
        ("function_declaration", modifier("export"), modifier("async"), D, ("parameters",), ("block",)),
        ("type_alias", modifier("export"), E, T), ("import_equals", modifier("export"), A, ("qualified_name", B, C))]


# Diagnostics.

@pytest.mark.parametrize("text, line, column, message", [
    ("let a = 'b\n'", 1, 9, "unterminated string"),
    ("a\n/* b", 2, 1, "unterminated comment"),
    ("`a${b}", 1, 6, "unterminated template"),
    ("a = /b", 1, 5, "unterminated regular expression"),
    ("/a/gg", 1, 5, "repeated regular expression flag 'g'"),
    ("017", 1, 1, "a decimal number cannot start with 0"),
    ("1_", 1, 2, "a numeric separator needs a digit on both sides"),
    ("3in a", 1, 2, "a name cannot directly follow a number"),
    ("'\\01'", 1, 2, "octal escapes are not allowed"),
    ("`\\u{110000}`", 1, 2, "the Unicode escape is above 10FFFF"),
    ("a # b", 1, 3, "unexpected character '#'"),
    ("a ?? b || c", 1, 1, "'??' needs parentheses next to '||' and '&&'"),
    ("-a ** b", 1, 1, "the left operand of '**' needs parentheses"),
    ("(a, b: T, c.d) => 1", 1, 12, "expected ')', found '.'"),
    ("a ? b", 1, 6, "expected ':', found the end of the file"),
    ("let a: { b: }", 1, 13, "expected a type, found '}'"),
    ("type A = T | () => void", 1, 14, "expected a type; a function type needs parentheses here, found '('"),
    ("class A { static public a }", 1, 18, "the modifier 'public' cannot follow 'static'"),
    ("class A { abstract a }", 1, 11, "an abstract member needs an abstract class"),
    ("class A { get a(b) {} }", 1, 16, "a getter has no parameter"),
    ("function a(...b, c) {}", 1, 16, "expected ')', found ','"),
    ("function a(b?, c) {}", 1, 16, "a required parameter cannot follow an optional one"),
    ("if (a) let b = c", 1, 8, "a declaration needs a block here"),
    ("{ export {} }", 1, 3, "an import or export must be at the top level of a file or namespace"),
    ("return a", 1, 1, "a return must be inside a function"),
    ("try {}", 1, 7, "expected 'catch' or 'finally', found the end of the file"),
    ("for (let a, b of c);", 1, 6, "a 'for...of' declares one variable"),
    ("}", 1, 1, "expected an expression, found '}'"),
])
def test_invalid_source(text, line, column, message):
    assert failure(text) == (line, column, None, message)


def test_markup_is_not_supported():
    assert expression("a < b", "t.tsx") == binary("<", A, B)
    assert expression("<T,>(a) => b", "t.tsx")[0] == "arrow_function"
    for text in ("a = <b />", "(a = <b />) => c"):
        assert failure(text, "t.tsx") == (1, 5 if text[0] == "a" else 6, "typescript.unsupported.jsx",
                                          "markup in an expression is not supported")


def test_positions_count_code_points():
    tree = parse_source("'\U0001F600';\n  a\n  .b(c)", "t.ts")
    called = tree.children[1].children[0]
    assert str(called.position) == "t.ts:2:3"
    assert str(called.children[0].children[1].position) == "t.ts:3:4"


def node_sources():
    sys.path.insert(0, str(ROOT / "scripts"))
    from source_frontier import project_root
    return project_root("typescript") is not None


@pytest.mark.pcc_gate(probe=node_sources)
def test_the_frontier_record_matches_the_parser():
    from source_frontier import blocker, record_path, sources
    record = json.loads(record_path("typescript").read_text(encoding="utf-8"))
    names = sources("typescript")
    assert record["files"] == len(names) and set(record["blocked"]) <= set(names)
    root = "semantics/tag-runtime/"
    for item in ("commonjs", "console_table", "event_metadata", "node_child_process", "node_fetch", "node_fs_sync",
                 "node_http_message", "node_http_server", "node_net_socket", "node_process", "node_readable",
                 "node_web_stream"):
        path = f"{root}{item}.ts"
        assert path in names and blocker("typescript", path) == (path, record["blocked"].get(path))
