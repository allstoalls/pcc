"""The OCaml scanner and parser: literals, expressions, patterns, types, modules, classes and diagnostics."""
import json
from pathlib import Path
import sys

import pytest

from pcc.frontends.ocaml import parse_source
from pcc.frontends.source_tree import SourceError

ROOT = Path(__file__).resolve().parents[2]
ONE, TWO, THREE = ("int", "1"), ("int", "2"), ("int", "3")
A, B, C, D, X, Y = (("var", name) for name in "abcdxy")
PA, PB, PC, PX, PY = (("pat_var", name) for name in "abcxy")
T, U, INT, ALPHA = ("type_name", "t"), ("type_name", "u"), ("type_name", "int"), ("type_var", "a")
ANY = ("pat_any",)
M, N, S = ("module_name", "M"), ("module_name", "N"), ("module_type_name", "S")


def op(name, *operands):
    return ("apply", ("var", name), *operands)


def path(*names):
    """The shape of a dotted name: the last component holds the prefix."""
    shape = ("path", names[0])
    for name in names[1:]:
        shape = ("path", name, shape)
    return shape


def value(name, body):
    return ("value", ("binding", ("pat_var", name), body))


def items(text, filename="t.ml"):
    return [item.shape() for item in parse_source(text, filename).children]


def expression(text):
    [(_, (_, _, shape))] = items(f"let r = {text}")
    return shape


def pattern(text):
    [(_, (_, _, (_, (_, shape, _))))] = items(f"let r = function {text} -> 1")
    return shape


def type_of(text):
    [(_, _, shape)] = items(f"val r : {text}", "t.mli")
    return shape


def failure(text, filename="t.ml"):
    """Line, column, code and message of the first error."""
    with pytest.raises(SourceError) as caught:
        parse_source(text, filename)
    error = caught.value
    return (f"{error.position.line}:{error.position.column}", error.code,
            str(error).removeprefix(f"{error.position}: "))


@pytest.mark.parametrize("text, shape", [
    ("0xFFl, 1_000n, 0x1.8p3, 1e5", ("tuple", ("int", "0xFFl"), ("int", "1_000n"), ("float", "0x1.8p3"),
                                     ("float", "1e5"))),
    (r"""'\n', '\065', '\x41', '\o101', '"', '\''""", ("tuple", *(("char", n) for n in (10, 65, 65, 65, 34, 39)))),
    ('"a\\tb\\\n   c\\u{e9}\\"", "\u00e9"', ("tuple", ("string", b'a\tbc\xc3\xa9"'), ("string", b"\xc3\xa9"))),
    ('{|a"\\n|}, {id|x|i}|id}', ("tuple", ("string", b'a"\\n'), ("string", b"x|i}"))),
    ("""(* a (* b *) "*)" '"' {x|*)|x} *) x'""", ("var", "x'")),
    (r"\#let + e" "\u0301", op("+", ("var", "let"), ("var", "\u00e9"))),
])
def test_literals_comments_and_names(text, shape):
    assert expression(text) == shape


@pytest.mark.parametrize("text, shape", [
    ("1 + 2 * 3 ** a ** b - c", op("-", op("+", ONE, op("*", TWO, op("**", THREE, op("**", A, B)))), C)),
    ("a :: b :: c @ d ^ x", op("@", ("cons", A, ("cons", B, C)), op("^", D, X))),
    ("- x + -1 - -.2.5", op("-", op("+", op("~-", X), ("int", "-1")), ("float", "-2.5"))),
    ("a := b, c || d && x = y",
     op(":=", A, ("tuple", B, op("||", C, op("&&", D, op("=", X, Y)))))),
    ("a |> b land c >>= !d", op(">>=", op("|>", A, op("land", B, C)), op("!", D))),
    ("- a b#c.d", op("~-", ("apply", A, ("field", ("send", "c", B), ("path", "d"))))),
])
def test_operator_precedence(text, shape):
    assert expression(text) == shape


@pytest.mark.parametrize("text, shape", [
    ("a ~b ~c:1 ?d ?x:(Some 1) ~(y : t)",
     ("apply", A, ("labelled", "b", B), ("labelled", "c", ONE), ("optional", "d", D),
      ("optional", "x", ("construct", ("constructor", "Some"), ONE)),
      ("labelled", "y", ("constraint", Y, T)))),
    ("a.b.(1).[2].{c, d}.M.x", ("field", ("index", "{", ("index", "[", ("index", "(", ("field", A, ("path", "b")),
                                                                        ONE), TWO), C, D), path("M", "x"))),
    ("a.b <- x.(1) <- y", ("set_field", A, ("path", "b"), ("set_index", "(", X, ONE, Y))),
    ("a.%[b; c] <- d", op(".%[;..]<-", A, ("array", B, C), D)),
    ("{ M.a = 1; b; c : t = 2 }, { x with y }",
     ("tuple", ("record", ("record_field", path("M", "a"), ONE), ("record_field", ("path", "b"), B),
                ("record_field", ("path", "c"), ("constraint", TWO, T))),
      ("record", ("record_base", X), ("record_field", ("path", "y"), Y)))),
    ("~a:1, ~b, [| 1; 2 |], [1; 2;], M.(x), M.[y]",
     ("tuple", ("labelled", "a", ONE), ("labelled", "b", B), ("array", ONE, TWO), ("list", ONE, TWO),
      ("local_open", ("path", "M"), X), ("local_open", ("path", "M"), ("list", Y)))),
    ("(a : t); (b :> u); (c : t :> u); ()",
     ("sequence", ("constraint", A, T), ("coerce", B, U), ("coerce", C, T, U), ("constructor", "()"))),
    ("(module M : S with type t = int), new M.c, {< x = 1 >}",
     ("tuple", ("pack", M, ("package", ("path", "S"), ("with_type", ("path", "t"), INT))),
      ("new", path("M", "c")), ("override", ("override_field", "x", ONE)))),
])
def test_simple_expressions(text, shape):
    assert expression(text) == shape


@pytest.mark.parametrize("text, shape", [
    ("if a then b else if c then d; x", ("sequence", ("if", A, B, ("if", C, D)), X)),
    ("let x = 1 in a; let rec y = 2 and b = 3 in y",
     ("let", ("binding", PX, ONE),
      ("sequence", A, ("let", "rec", ("binding", PY, TWO), ("binding", PB, THREE), Y)))),
    ("match x with a | b -> 1; 2 | c when d -> function _ -> 3",
     ("match", X, ("case", ("pat_or", PA, PB), ("sequence", ONE, TWO)),
      ("case", PC, ("when", D), ("function", ("case", ANY, THREE))))),
    ("try a with _ -> .", ("try", A, ("case", ANY, ("unreachable",)))),
    ("while a do b done; for x = 1 downto 2 do c done; assert a; lazy b",
     ("sequence", ("while", A, B), ("for", "downto", PX, ONE, TWO, C), ("assert", A), ("lazy", B))),
    ("let* x = a and* y in b", ("let_operator", ("binding_operator", "let*", PX, A),
                                ("binding_operator", "and*", PY, Y), B)),
    ("let open! M in let module N = M in let exception E in x",
     ("local_declaration", ("open", ("modifier", "override"), M), ("local_declaration", ("module", "N", M), (
         "local_declaration", ("exception", ("constructor_declaration", "E")), X)))),
    ("fun x ~y ?(a = 1) (type b c) : t -> function _ -> 2",
     ("fun", ("param", PX), ("param_labelled", "y", PY), ("param_optional", "a", PA, ONE), ("param_type", "b"),
      ("param_type", "c"), ("annotation", T), ("cases", ("case", ANY, TWO)))),
])
def test_control_and_bindings(text, shape):
    assert expression(text) == shape


@pytest.mark.parametrize("text, shape", [
    ("a, b | c :: x :: _ as y", ("pat_alias", "y", ("pat_or", ("pat_tuple", PA, PB),
                                                    ("pat_cons", PC, ("pat_cons", PX, ANY))))),
    ("(exception (A 1)) | effect E x, y | 'a'..'z' | -1 | `B x | #t | lazy a",
     ("pat_or", ("pat_exception", ("pat_construct", ("pat_constructor", "A"), ("pat_constant", ONE))),
      ("pat_effect", ("pat_construct", ("pat_constructor", "E"), PX), PY),
      ("pat_interval", ("char", 97), ("char", 122)), ("pat_constant", ("int", "-1")), ("pat_variant", "B", PX),
      ("pat_type", ("path", "t")), ("pat_lazy", PA))),
    ("{ a; M.b = 1; c : t; _ }",
     ("pat_record", "open", ("pat_field", ("path", "a"), PA), ("pat_field", path("M", "b"), ("pat_constant", ONE)),
      ("pat_field", ("path", "c"), ("pat_constraint", PC, T)))),
    ("[a; [| b |]; M.(c); (module M : S); (module _)]",
     ("pat_list", PA, ("pat_array", PB), ("pat_open", ("path", "M"), PC),
      ("pat_module", "M", ("package", ("path", "S"))), ("pat_module", "_"))),
    ("~a, ~b:(C (type x) y), ..",
     ("pat_tuple", "open", ("labelled", "a", PA),
      ("labelled", "b", ("pat_construct", ("pat_constructor", "C"), ("param_type", "x"), PY)))),
])
def test_patterns(text, shape):
    assert pattern(text) == shape


@pytest.mark.parametrize("text, shape", [
    ("t -> u * int list -> t as 'a",
     ("type_alias", "a", ("type_arrow", T, ("type_arrow", ("type_tuple", U, ("type_apply", ("type_name", "list"),
                                                                             INT)), T)))),
    ("x:(t, u) M.c -> ?y:('a. 'a) -> _ #c",
     ("type_arrow", "x", ("type_apply", ("type_name", "c", ("path", "M")), T, U),
      ("type_arrow", "?y", ("type_poly", ALPHA, ALPHA), ("type_class", ("path", "c"), ("type_any",))))),
    ("[ `A | `B of int & t | u ] * [> ] * [< `C > `C ]",
     ("type_tuple", ("type_variant", "[", ("row_tag", "A"), ("row_tag", "B", INT, T), ("row_inherit", U)),
      ("type_variant", "[>"), ("type_variant", "[<", ("row_tag", "C"), ("lower_bound", ("tag", "C"))))),
    ("< m : 'a. t; u; .. > * (x:int * y:t) * F(X).t",
     ("type_tuple", ("type_object", "open", ("object_field", "m", ("type_poly", ALPHA, T)), ("type_inherit", U)),
      ("type_tuple", ("labelled", "x", INT), ("labelled", "y", T)),
      ("type_name", "t", ("path_apply", ("path", "F"), ("path", "X"))))),
    ("(module M : S with type t = int) -> (module S)",
     ("type_functor", "M", ("package", ("path", "S"), ("with_type", ("path", "t"), INT)),
      ("type_package", ("package", ("path", "S"))))),
])
def test_types(text, shape):
    assert type_of(text) == shape


@pytest.mark.parametrize("text, shapes", [
    ("type +'a t = A | B of int * u | C of { mutable x : int; y : t } | (::) of t constraint 'a = int",
     [("type", ("type_declaration", "t", ("type_param", "+", ALPHA), (
         "constructors", ("constructor_declaration", "A"),
         ("constructor_declaration", "B", ("arguments", INT, U)),
         ("constructor_declaration", "C", ("record_type", ("label_declaration", "x", ("modifier", "mutable"), INT),
                                           ("label_declaration", "y", T))),
         ("constructor_declaration", "::", ("arguments", T))), ("type_equation", ALPHA, INT)))]),
    ("type t = D : 'a. 'a -> t",
     [("type", ("type_declaration", "t", ("constructors", (
         "constructor_declaration", "D", ("quantified", ALPHA), ("arguments", ALPHA), ("result", T)))))]),
    ("type nonrec t = u = private { a : int; } [@@d] and s and ('a, _) v = ..",
     [("type", "nonrec",
       ("attributed", ("type_declaration", "t", ("modifier", "private"), ("manifest", U),
                       ("record_type", ("label_declaration", "a", INT))), ("attribute", "d")),
       ("type_declaration", "s"),
       ("type_declaration", "v", ("type_param", ALPHA), ("type_param", ("type_any",)), ("open_type",)))]),
    ('type t += A | B = M.C exception E of int external f : t = "a" "b"',
     [("type_extension", ("path", "t"), ("constructor_declaration", "A"), ("constructor_alias", "B", path("M", "C"))),
      ("exception", ("constructor_declaration", "E", ("arguments", INT))),
      ("external", "f", T, ("string", b"a"), ("string", b"b"))]),
])
def test_type_declarations(text, shapes):
    assert items(text) == shapes


@pytest.mark.parametrize("filename, text, shapes", [
    ("t.ml", "let x : 'a. 'a = y let y : type a. t = a;; f x",
     [("value", ("binding", PX, ("annotation", ("type_poly", ALPHA, ALPHA)), Y)),
      ("value", ("binding", PY, ("annotation", ("param_type", "a"), T), A)),
      ("eval", ("apply", ("var", "f"), X))]),
    ("t.ml", "module M (X : S) () : S = struct let a = 1 end include (val x : S) open struct end",
     [("module", "M", ("functor", ("functor_param", "X", S), ("functor_unit",),
                       ("module_constraint", ("structure", value("a", ONE)), S))),
      ("include", ("unpack", ("constraint", X, ("type_package", ("package", ("path", "S")))))),
      ("open", ("structure",))]),
    ("t.ml", "module rec A : S = M (N) () and B : S = N",
     [("rec_module", ("module", "A", ("module_constraint", ("module_apply_unit", ("module_apply", M, N)), S)),
       ("module", "B", ("module_constraint", N, S)))]),
    ("t.ml", "module type T = (X : S) -> S -> module type of M with type t = int and type 'a u := 'a and module M = N",
     [("module_type", "T", ("functor_type", ("functor_param", "X", S), ("functor_type", ("functor_param", "_", S), (
         "module_with", ("module_type_of", M), ("with_type", ("path", "t"), INT),
         ("with_type_substitution", ("path", "u"), ("type_param", ALPHA), ALPHA),
         ("with_module", ("path", "M"), ("path", "N"))))))]),
    ("t.mli", "val (+) : t type t := int module M : S module N = A.B module O := P(Q) open M include S",
     [("val", "+", T), ("type_substitution", ("type_declaration", "t", ("manifest", INT))),
      ("module_declaration", "M", S), ("module_alias", "N", path("A", "B")),
      ("module_substitution", "O", ("path_apply", ("path", "P"), ("path", "Q"))), ("open", ("path", "M")),
      ("include", S)]),
])
def test_modules_and_interfaces(filename, text, shapes):
    assert items(text, filename) == shapes


@pytest.mark.parametrize("text, shapes", [
    ("class virtual ['a] c x = let y = 1 in object (self : 'a) inherit! M.p as q val mutable z = 1 "
     "method private m a = b method virtual n : 'a. t method o : type a. t = c initializer d end",
     [("class", ("class_declaration", "c", ("modifier", "virtual"), ("type_param", ALPHA), ("class_fun", (
         "param", PX), ("class_let", ("binding", PY, ONE), (
             "object", ("self", ("pat_constraint", ("pat_var", "self"), ALPHA)),
             ("inherit", "q", ("modifier", "override"), ("class_name", path("M", "p"))),
             ("instance_variable", "z", ("modifier", "mutable"), ONE),
             ("method", "m", ("modifier", "private"), ("fun", ("param", PA), B)),
             ("method", "n", ("modifier", "virtual"), ("type_poly", ALPHA, T)),
             ("method", "o", ("annotation", ("param_type", "a"), T), C), ("initializer", D))))))]),
    ("class c : t -> b = [int] M.d 1 ~x class type h = object ('a) inherit i val virtual y : t constraint 'a = t end",
     [("class", ("class_declaration", "c", ("class_constraint", (
         "class_apply", ("class_name", path("M", "d"), INT), ONE, ("labelled", "x", X)),
         ("class_arrow", T, ("class_type_name", ("path", "b")))))),
      ("class_type", ("class_type_declaration", "h", (
          "class_signature", ("self_type", ALPHA), ("inherit", ("class_type_name", ("path", "i"))),
          ("instance_variable", "y", ("modifier", "virtual"), T), ("type_equation", ALPHA, T))))]),
])
def test_classes(text, shapes):
    assert items(text) == shapes


@pytest.mark.parametrize("text, shapes", [
    ("let r = a [@x] [@M.y b] + match%e [@f] x with _ -> [%g c]",
     [value("r", op("+", ("attributed", A, ("attribute", "x"), ("attribute", "M.y", ("structure", ("eval", B)))), (
         "extension", "e", ("structure", ("eval", ("attributed", ("match", X, (
             "case", ANY, ("extension", "g", ("structure", ("eval", C))))), ("attribute", "f")))))))]),
    ("[@@@a: t] [%%b? _ when c] {%%c d|x|d} let%m x = 1 [@@a]",
     [("floating_attribute", "a", ("type_payload", T)),
      ("extension_item", "b", ("pattern_payload", ANY, ("when", C))),
      ("extension_item", "c", ("structure", ("eval", ("string", b"x")))),
      ("extension_item", "m", ("structure", ("value", ("attributed", ("binding", PX, ONE), ("attribute", "a")))))]),
])
def test_attributes_and_extensions(text, shapes):
    assert items(text) == shapes


@pytest.mark.parametrize("cases", [
    [("let x = \"abc", "1:9", "string literal not terminated"),
     ("let x = 1 (* a (* b *)", "1:11", "comment not terminated"),
     (r"let x = '\999'", "1:9", "illegal escape in character: 999 is outside the range 0-255"),
     ("let ) = ''", "1:5", "unexpected `)`, expected a pattern")],  # Reported before the later lexical error.
    [("let x = (1", "1:11", "unexpected end of file, expected `)` for the `(` at line 1, column 9"),
     ("let r = [1; 2\nlet y = 3", "2:1", "unexpected `let`, expected `]` for the `[` at line 1, column 9"),
     ("let x = 1 in y; let z = 2", "1:26", "unexpected end of file, expected `in`")],
    [('# 12 "x.ml"\nlet x = )', "12:9", "unexpected `)`, expected an expression"),
     ("let f = function x when y -> .", "1:30", "unexpected `.`, expected an expression"),
     ('#use "a"', "1:1", "unexpected `#`, expected a definition or `;;`")],
    [("let r = s.[0] <- 'c'", "1:9", "strings are immutable: there is no assignment `s.[i] <- c`"),
     ("type nonrec t += A", "1:6", "`nonrec` in a type extension"),
     ("let r = (module M : S with type 'a t = int)", "1:28",
      "a package type only allows constraints of the form `with type t = u`"),
     ("class c = object method m : type a. 'a -> a = f end", "1:37",
      "the type variable 'a is in the scope of the type a")],
], ids=["lexical", "unclosed", "grammar", "rules beyond the grammar"])
def test_invalid_source_fails_at_its_position(cases):
    for text, where, message in cases:
        assert failure(text) == (where, None, message)


def test_an_interface_holds_no_definitions():
    assert failure("let x = 1", "t.mli") == ("1:1", None, "unexpected `let`, expected a declaration")


def test_missing_capabilities_have_a_code():
    assert failure("type t = (module%e M : S) -> t")[:2] == ("1:11", "ocaml.unsupported.module-parameter-extension")
    assert failure("let x = " + "(" * 5000)[1] == "ocaml.unsupported.nesting-depth"


def test_long_chains_do_not_recurse():
    for before, link, after in (("let r = [", "1; ", "]"), ("let r = 1", " ** 1", ""), ("let r = a", " :: a", ""),
                                ("let r = ", "let x = 1 in ", "x"), ("let r = ", "if a then b else ", "c"),
                                ("let f = function A", " | A", " -> 1"), ("type t = a", " -> a", ""),
                                ("", "let x = 1;; ", "")):
        assert parse_source(before + link * 5000 + after, "t.ml").kind == "implementation"


def test_a_bracketed_node_starts_at_its_bracket():
    [item] = parse_source("let r =\n  (a + b) * c", "t.ml").children
    product = item.children[0].children[1]
    assert [(node.position.line, node.position.column) for node in (product, *product.children)] == [
        (2, 3), (2, 11), (2, 3), (2, 13)]


def test_the_frontier_record_matches_the_parser():
    sys.path.insert(0, str(ROOT / "scripts"))
    from source_frontier import blocker, record_path, sources
    record = json.loads(record_path("ocaml").read_text(encoding="utf-8"))
    names = sources("ocaml")
    assert record["files"] == len(names) and set(record["blocked"]) <= set(names)
    for name in (*record["blocked"], "camlinternalFormat.ml", "camlinternalOO.ml", "effect.ml", "format.ml",
                 "gc.mli", "hashtbl.ml", "list.mli", "moreLabels.mli", "obj.ml", "scanf.ml", "stdlib.ml",
                 "stdlib.mli"):
        assert blocker("ocaml", name) == (name, record["blocked"].get(name))
