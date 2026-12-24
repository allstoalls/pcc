"""The Haskell scanner, layout algorithm, parser and fixity resolution on small sources."""
import json
from pathlib import Path

import pytest

from pcc.frontends.haskell import parse_source, resolve_fixities
from pcc.frontends.source_tree import SourceError

ROOT = Path(__file__).resolve().parents[2]
SOURCES = ROOT / "projects/ghc-9.14.2/libraries/ghc-internal/src"


def module(text, **options):
    return parse_source(text, "T.hs", **options)


def declarations(text, **options):
    """The shapes of the top-level declarations."""
    return [item.shape() for item in module(text, **options).children[-1].children]


def right_side(text, *extensions):
    """The shape of the expression e in `r = e`."""
    (function,) = module("r = " + text, extensions=extensions).children[-1].children
    (clause,) = function.children
    (expression,) = clause.children[1].children
    return expression.shape()


def written_type(text, *extensions):
    (signature,) = module("r :: " + text, extensions=extensions).children[-1].children
    return signature.children[1].shape()


def failure(text, **options):
    """(line:column, code, message) of the error."""
    with pytest.raises(SourceError) as caught:
        module(text, **options)
    position = caught.value.position
    return f"{position.line}:{position.column}", caught.value.code, str(caught.value).removeprefix(f"{position}: ")


def v(name):
    return ("var", name)


def c(name):
    return ("con", name)


def n(value):
    return ("integer", value)


def op(name):
    return ("operator", name)


def simple(name, value):
    """`name = value`"""
    return ("function", name, ("clause", ("patterns",), ("right-side", value)))


def do(*items):
    return ("do",) + tuple(item if item[0] in ("bind", "let-statement") else ("expression", item) for item in items)


def alternative(pattern, value):
    return ("alternative", ("patterns", pattern), ("right-side", value))


# Layout.

LAYOUT = {
    "in closes the block of let": (
        "r = let x = 1 in x", [simple("r", ("let", ("bindings", simple("x", n(1))), v("x")))]),
    "in closes a block of several lines": (
        "r = let x = 1\n        y = 2 in x",
        [simple("r", ("let", ("bindings", simple("x", n(1)), simple("y", n(2))), v("x")))]),
    "a parenthesis closes the block of case": (
        "r = (case x of y -> z)",
        [simple("r", ("paren", ("case", v("x"), ("alternatives", alternative(v("y"), v("z"))))))]),
    "a comma closes the block of do": (
        "r = [do a; b, c]", [simple("r", ("list", do(v("a"), v("b")), v("c")))]),
    "then and else close the block of do": (
        "r = if a then do b else c", [simple("r", ("if", v("a"), do(v("b")), v("c")))]),
    "where after a do block": (
        "r = do a\n       b\n  where b = 1",
        [("function", "r", ("clause", ("patterns",),
                            ("right-side", do(v("a"), v("b")), ("where", simple("b", n(1))))))]),
    "where at the column of the statements": (
        "r = do\n a\n where\n a = b",
        [("function", "r", ("clause", ("patterns",), ("right-side", do(v("a")), ("where", simple("a", v("b"))))))]),
    "a deeper line continues": (
        "r = do\n  a\n    b\n  c", [simple("r", do(("apply", v("a"), v("b")), v("c")))]),
    "an operator below the block ends it": (
        "r = do a\n  `f` b", [simple("r", ("operators", do(v("a")), op("f"), v("b")))]),
    "then at the column of the statements": (
        "r = do\n  if a\n  then b\n  else c", [simple("r", do(("if", v("a"), v("b"), v("c"))))]),
    "let as a statement": (
        "r = do\n  let x = 1\n      y = 2\n  z",
        [simple("r", do(("let-statement", simple("x", n(1)), simple("y", n(2))), v("z")))]),
    "blocks close together": (
        "r = do\n  case a of\n    b -> do\n      c\nq = 1",
        [simple("r", do(("case", v("a"), ("alternatives", alternative(v("b"), do(v("c"))))))), simple("q", n(1))]),
    "an empty where before a line at the margin": (
        "class C a where\ninstance C T where\nq = 1",
        [("class", ("head", "C", ("binder", "a")), ("where",)), ("instance", ("apply", c("C"), c("T")), ("where",)),
         simple("q", n(1))]),
    "explicit braces ignore the margin": (
        "r = a where { b = 1\n; q = 2 }",
        [("function", "r", ("clause", ("patterns",),
                            ("right-side", v("a"), ("where", simple("b", n(1)), simple("q", n(2))))))]),
    "tabs reach the next multiple of eight": (
        "r = do\n\ta\n        b", [simple("r", do(v("a"), v("b")))]),
    "a module with explicit braces": ("module T where {\n r = 1;\n;q = 2 }", [simple("r", n(1)), simple("q", n(2))]),
}


@pytest.mark.parametrize("name", LAYOUT)
def test_layout(name):
    text, expected = LAYOUT[name]
    assert declarations(text) == expected


def test_layout_of_extensions():
    choice = ("guarded", ("guards", ("expression", v("a"))), v("b"))
    other = ("guarded", ("guards", ("expression", v("c"))), v("d"))
    assert right_side("if | a -> b\n       | c -> d", "MultiWayIf") == ("multi-if", choice, other)
    assert right_side("\\case A -> 1; B -> 2", "LambdaCase") == (
        "lambda-case", ("alternatives", alternative(c("A"), n(1)), alternative(c("B"), n(2))))
    assert right_side("f a do\n  b", "BlockArguments") == ("apply", v("f"), v("a"), do(v("b")))
    nested = "do\n  a\n  do\n  b"
    assert right_side(nested, "NondecreasingIndentation") == do(v("a"), do(v("b")))
    assert failure("r = " + nested)[0] == "3:3"


LAYOUT_ERRORS = [
    ("r = let x = 1\n    y = 2 in x", "2:5", "expected in, found y"),
    ("r = do\n  a <- b\nq = 1", "2:3", "the last statement of a do block must be an expression"),
    ("r = do { a; let b = 1; c }", "1:26", "expected = or ::, found }"),
    ("r = (case x of { y -> z)", "1:24", "expected ; or }, found )"),
    ("r = 1 }", "1:7", "expected a declaration, found }"),
    ("r = f\nx = where", "2:5", "expected an expression, found where"),
]


@pytest.mark.parametrize("text, place, message", LAYOUT_ERRORS)
def test_layout_errors(text, place, message):
    assert failure(text) == (place, None, message)


# Tokens.

EXPRESSIONS = [
    ("0x_ff + 1_000", (), ("operators", n(255), op("+"), n(1000))),
    ("1.5e3", (), ("fraction", (15, 10, 2))),
    ('"a\\SOH\\x41\\&1\\   \\b"', (), ("string", "a\x01A1b")),
    ("'\\''", (), ("char", "'")),
    ("a' b_1", (), ("apply", v("a'"), v("b_1"))),
    ("a -- b\n  {- c {- d -} -} e --> f", (), ("operators", ("apply", v("a"), v("e")), op("-->"), v("f"))),
    ("M.N.a M..| b", (), ("operators", v("M.N.a"), op("M..|"), v("b"))),
    ("f# 1# 2##", ("MagicHash",), ("apply", v("f#"), ("primitive", ("Int#", 1)), ("primitive", ("Word#", 2)))),
    ("f -1", ("NegativeLiterals",), ("apply", v("f"), n(-1))),
    ("f #a", ("OverloadedLabels",), ("apply", v("f"), ("label", "a"))),
    ("f ?a", ("ImplicitParams",), ("apply", v("f"), ("implicit-variable", "a"))),
    ("[q|a]b|]", ("QuasiQuotes",), ("quasi-quote", ("q", "a]b"))),
    ("a.b.c", ("OverloadedRecordDot",), ("get-field", "c", ("get-field", "b", v("a")))),
    ("f ∷ Int → Int", ("UnicodeSyntax",), ("typed", v("f"), ("function", c("Int"), c("Int")))),
]
# The same spellings when the extension is off.
PLAIN = [
    ("f -1", ("operators", v("f"), op("-"), n(1))),
    ("f #a", ("operators", v("f"), op("#"), v("a"))),
    ("a.b", ("operators", v("a"), op("."), v("b"))),
    ("[q|a<-b]", ("comprehension", v("q"), ("qualifiers", ("bind", v("a"), v("b"))))),
]


@pytest.mark.parametrize("text, extensions, expected", EXPRESSIONS)
def test_tokens(text, extensions, expected):
    assert right_side(text, *extensions) == expected


@pytest.mark.parametrize("text, expected", PLAIN)
def test_tokens_without_the_extension(text, expected):
    assert right_side(text) == expected


# Expressions and patterns.

FORMS = [
    ("(+ 1)", (), ("right-section", op("+"), n(1))),
    ("(a * b +)", (), ("left-section", ("operators", v("a"), op("*"), v("b")), op("+"))),
    ("(- 1)", (), ("paren", ("operators", ("minus",), n(1)))),
    ("(`f` (,) a)", (), ("right-section", op("f"), ("apply", c("(,)"), v("a")))),
    ("(a, , b)", (), ("tuple", v("a"), ("missing",), v("b"))),
    ("(# a, b #)", ("UnboxedTuples",), ("unboxed-tuple", v("a"), v("b"))),
    ("(# | a | #)", ("UnboxedSums",), ("unboxed-alternative", (2, 3), v("a"))),
    ("[a, b ..]", (), ("range", "from-then", v("a"), v("b"))),
    ("[a | b <- c, let d = b, d | e <- f]", ("ParallelListComp",),
     ("comprehension", v("a"),
      ("qualifiers", ("bind", v("b"), v("c")), ("let-statement", simple("d", v("b"))), ("expression", v("d"))),
      ("qualifiers", ("bind", v("e"), v("f"))))),
    ("a { b = 1, c }", (), ("record-update", v("a"), ("field", "b", n(1)), ("field-pun", "c"))),
    ("A { b = 1, .. }", ("RecordWildCards",), ("record", c("A"), ("field", "b", n(1)), ("all-fields",))),
    ("\\ ~(a, !b) x@(C _) -> a", (),
     ("lambda", ("patterns", ("lazy", ("tuple", v("a"), ("bang", v("b")))),
                 ("as", "x", ("paren", ("apply", c("C"), ("wildcard",))))), v("a"))),
    ("f @Int a", (), ("apply", v("f"), ("type-argument", c("Int")), v("a"))),
    ("a :: Int", (), ("typed", v("a"), c("Int"))),
    ("[| a + $b |]", ("TemplateHaskell",), ("quoted-expression", ("operators", v("a"), op("+"), ("splice", v("b"))))),
    ("proc a -> f -< a + 1", ("Arrows",),
     ("proc", v("a"), ("arrow-application", "-<", v("f"), ("operators", v("a"), op("+"), n(1))))),
    ("mdo { rec { a <- b }; c }", ("RecursiveDo",),
     ("mdo", ("rec", ("bind", v("a"), v("b"))), ("expression", v("c")))),
    ("M.do a", ("QualifiedDo",), ("do", "M", ("expression", v("a")))),
]


@pytest.mark.parametrize("text, extensions, expected", FORMS)
def test_expressions(text, extensions, expected):
    assert right_side(text, *extensions) == expected


TYPES = [
    ("a -> [b] -> (c, ())", (), ("function", v("a"), ("function", ("list-type", v("b")), ("tuple", v("c"), c("()"))))),
    ("forall a (b :: K). (C a, D b) => a", (),
     ("forall", ("binders", ("binder", "a"), ("binder", "b", c("K"))),
      ("qualified", ("context", ("apply", c("C"), v("a")), ("apply", c("D"), v("b"))), v("a")))),
    ("forall a -> forall {b}. a", (),
     ("forall", "visible", ("binders", ("binder", "a")), ("forall", ("binders", ("inferred-binder", "b")), v("a")))),
    ("a + b `T` c ~ d", (),
     ("type-operators", v("a"), op("+"), v("b"), op("T"), v("c"), op("~"), v("d"))),
    ("P '[a, 'B] ('(,) 1 \"s\") 'c'", ("DataKinds",),
     ("apply", c("P"), ("promoted", ("list", v("a"), ("promoted", c("B")))),
      ("paren", ("apply", ("promoted", c("(,)")), n(1), ("string", "s"))), ("char", "c"))),
    ("(* -> *)", (), ("paren", ("function", ("star",), ("star",)))),
    ("a * b", ("NoStarIsType",), ("type-operators", v("a"), op("*"), v("b"))),
    ("a %1 -> b", ("LinearTypes",), ("linear-function", n(1), v("a"), v("b"))),
    ("(# a | b #)", ("UnboxedSums",), ("unboxed-sum", v("a"), v("b"))),
    ("(?a :: Int) => b", ("ImplicitParams",),
     ("qualified", ("context", ("implicit-parameter", "a", c("Int"))), v("b"))),
    ("T @K _", (), ("apply", c("T"), ("type-argument", c("K")), ("wildcard",))),
]


@pytest.mark.parametrize("text, extensions, expected", TYPES)
def test_types(text, extensions, expected):
    assert written_type(text, *extensions) == expected


# Declarations.

T_A = ("head", "T", ("binder", "a"))
DECLARATIONS = {
    "clauses of one function": ("f 0 = 1\nf a | a = 2\ng = 3\ng = 4", (), [
        ("function", "f", ("clause", ("patterns", n(0)), ("right-side", n(1))),
         ("clause", ("patterns", v("a")), ("right-side", ("guarded", ("guards", ("expression", v("a"))), n(2))))),
        simple("g", n(3)), simple("g", n(4))]),
    "infix definitions": ("a <+> b = a\n(a `f` b) c = a\n(a, b) = c\nC a = b", (), [
        ("function", "<+>", ("clause", "infix", ("patterns", v("a"), v("b")), ("right-side", v("a")))),
        ("function", "f", ("clause", "infix", ("patterns", v("a"), v("b"), v("c")), ("right-side", v("a")))),
        ("pattern-binding", ("tuple", v("a"), v("b")), ("right-side", v("c"))),
        ("pattern-binding", ("apply", c("C"), v("a")), ("right-side", v("b")))]),
    "signatures and fixities": ("f, (+) :: Int\ninfixr 5 `f`, +\ninfix <>", (), [
        ("signature", v("f"), v("+"), c("Int")), ("fixity", ("infixr", 5), op("f"), op("+")),
        ("fixity", ("infix", 9), op("<>"))]),
    "data": ("data T a = A !Int {-# UNPACK #-} !a | a :+ [a] | R { x, y :: a } deriving stock (Eq, Ord) deriving Show",
             ("DerivingStrategies",), [
        ("data", T_A, ("constructors",
                       ("constructor", "A", ("strict", c("Int")), ("unpack", ("strict", v("a")))),
                       ("infix-constructor", ":+", v("a"), ("list-type", v("a"))),
                       ("record-constructor", "R", ("field-declaration", v("x"), v("y"), v("a")))),
         ("deriving", "stock", c("Eq"), c("Ord")), ("deriving", c("Show")))]),
    "existential data": ("data T = forall a. Show a => M a", (), [
        ("data", ("head", "T"), ("constructors", ("constructor", "M", ("binders", ("binder", "a")),
                                                  ("context", ("apply", c("Show"), v("a"))), v("a"))))]),
    "generalized data": ("data T :: K where\n  A, B :: a -> T\n  R :: { x :: a } -> T\n  deriving Eq", (), [
        ("data", ("head", "T"), ("kind", c("K")), ("gadt-constructors",
         ("gadt-constructor", c("A"), c("B"), ("function", v("a"), c("T"))),
         ("gadt-constructor", c("R"), ("function", ("fields", ("field-declaration", v("x"), v("a"))), c("T")))),
         ("deriving", c("Eq")))]),
    "class": ("class C a => D a b | a -> b where\n  type F a\n  type F a = Int\n  m :: a\n  default m :: b\n  m = n\n"
              "  {-# MINIMAL m | (n, o) #-}", ("TypeFamilies", "FunctionalDependencies", "DefaultSignatures"), [
        ("class", ("context", ("apply", c("C"), v("a"))), ("head", "D", ("binder", "a"), ("binder", "b")),
         ("dependencies", ("dependency", ("variables", v("a")), ("variables", v("b")))),
         ("where", ("type-family", ("head", "F", ("binder", "a"))),
          ("type-instance", ("apply", c("F"), v("a")), c("Int")),
          ("signature", v("m"), v("a")), ("default-signature", v("m"), v("b")), simple("m", v("n")),
          ("minimal", ("any-of", v("m"), ("all-of", v("n"), v("o"))))))]),
    "instance": ("instance {-# OVERLAPPING #-} C a => D [a] where\n  data F a = G\n  m _ = 1", ("TypeFamilies",), [
        ("instance", ("overlap", "OVERLAPPING"),
         ("qualified", ("context", ("apply", c("C"), v("a"))), ("apply", c("D"), ("list-type", v("a")))),
         ("where", ("data-instance", ("apply", c("F"), v("a")), ("constructors", ("constructor", "G"))),
          ("function", "m", ("clause", ("patterns", ("wildcard",)), ("right-side", n(1))))))]),
    "type families": ("type family F a = (r :: K) | r -> a where\n  F Int = Bool\ntype a + b = T a b\ntype S :: K",
                      ("TypeFamilyDependencies",), [
        ("type-family", ("head", "F", ("binder", "a")), ("result", ("binder", "r", c("K"))),
         ("injectivity", "r", v("a")), ("equations", ("equation", ("apply", c("F"), c("Int")), c("Bool")))),
        ("type-synonym", ("head", "+", ("binder", "a"), ("binder", "b")), ("apply", c("T"), v("a"), v("b"))),
        ("kind-signature", c("S"), c("K"))]),
    "pattern synonyms": ("pattern P a <- (f -> a) where\n  P a = a\npattern a :+ b = (a, b)\npattern P :: a",
                         ("PatternSynonyms", "ViewPatterns"), [
        ("one-way-pattern", "P", ("prefix", v("a")), ("paren", ("view", v("f"), v("a"))),
         ("where", ("function", "P", ("clause", ("patterns", v("a")), ("right-side", v("a")))))),
        ("two-way-pattern", ":+", ("infix", v("a"), v("b")), ("tuple", v("a"), v("b"))),
        ("pattern-signature", c("P"), v("a"))]),
    "foreign declarations": ('foreign import ccall unsafe "math.h sin" f :: Double\n'
                             'foreign export ccall f :: Double', (), [
        ("foreign-import", ("ccall", "unsafe", "math.h sin"), v("f"), c("Double")),
        ("foreign-export", ("ccall", None, None), v("f"), c("Double"))]),
    "other declarations": ("deriving via T instance C a\ntype role T nominal _\ndefault (Int)", (
        "DerivingVia", "RoleAnnotations"), [
        ("standalone-deriving", ("via", c("T")), ("apply", c("C"), v("a"))),
        ("role-annotation", "T", ("role", "nominal"), ("role", "_")), ("default", c("Int"))]),
    "pragmas of functions": (
        "{-# INLINE [~1] f #-}\n{-# NOINLINE CONLIKE g #-}\n{-# SPECIALISE f :: Int, a #-}\n{-# COMPLETE A, B #-}\n"
        '{-# DEPRECATED f, T "old" #-}\n{-# ANN f 1 #-}', (), [
            ("inline", "INLINE", ("activation", "~1"), v("f")), ("inline", "NOINLINE CONLIKE", v("g")),
            ("specialize", v("f"), c("Int"), v("a")), ("complete", c("A"), c("B")),
            ("deprecations", ("warning", ("old",), v("f"), c("T"))), ("annotation", "value", v("f"), n(1))]),
    "rules": ('{-# RULES\n"a" [1] forall x (y :: T). f x y = x\n"b" g = h\n  #-}', (), [
        ("rules", ("rule", "a", ("activation", "1"),
                   ("binders", ("binder", "x"), ("binder", "y", c("T"))), ("apply", v("f"), v("x"), v("y")), v("x")),
         ("rule", "b", v("g"), v("h")))]),
}


@pytest.mark.parametrize("name", DECLARATIONS)
def test_declarations(name):
    text, extensions, expected = DECLARATIONS[name]
    assert declarations(text, extensions=extensions) == expected


def test_module_header():
    tree = module("{-# LANGUAGE CPP, MagicHash #-}\n{-# OPTIONS_GHC -O2 #-}\n"
                  'module M {-# WARNING "w" #-} (f#, T(.., A), type (+), module N,) where\n'
                  'import {-# SOURCE #-} safe qualified "p" N as O (T(A, b), (+))\n'
                  'import P qualified\nimport Q hiding ()\n',
                  extensions=("PackageImports", "PatternSynonyms"))
    assert tree.value == "M"
    assert [item.shape() for item in tree.children] == [
        ("pragmas", ("language", ("extension", "CPP"), ("extension", "MagicHash")),
         ("options", ("OPTIONS_GHC", "-O2"))),
        ("warned", ("w",)),
        ("exports", ("export", "f#"), ("export", "T", ("members", ("all",), c("A"))),
         ("export", "+", ("namespace", "type")), ("module-export", "N")),
        ("imports",
         ("import", "N", ("source",), ("safe",), ("qualified",), ("package", "p"), ("as", "O"),
          ("names", ("name", "T", ("members", c("A"), v("b"))), ("name", "+"))),
         ("import", "P", ("qualified",)), ("import", "Q", ("hiding",))),
        ("declarations",)]


def test_positions():
    (function,) = module("{- a\n-}\nf x =\n  g (x\n     + 1)").children[-1].children
    application = function.children[0].children[1].children[0]
    total = application.children[1].children[0]
    places = [(node.position.line, node.position.column) for node in (function, application, total, total.children[1])]
    assert places == [(3, 1), (4, 3), (4, 6), (5, 6)]


ERRORS = [
    ("r = (a", "1:7", "expected ), found end of file"),
    ("r = 'a", "1:5", "a quoted name needs the TemplateHaskellQuotes extension"),
    ('r = "a', "1:5", "unterminated string literal"),
    ("{- a\nr = 1", "1:1", "unterminated nested comment"),
    ("r = (+ 1, 2)", "1:9", "expected ), found ,"),
    ("r = [+ 1]", "1:6", "an operator section must have its own parentheses"),
    ("r = f x@y", "1:7", "an as-pattern in an expression"),
    ("r = \\case A -> 1", "1:6", "\\case needs the LambdaCase extension"),
    ("f a b", "1:1", "an expression as a declaration needs the TemplateHaskell extension"),
    ("f (g x) = 1", "1:4", "only a constructor can be applied in a pattern"),
    ("M.f = 1", "1:1", "a binding cannot define the qualified name M.f"),
    ("data T = a", "1:10", "malformed constructor in a data declaration"),
    ("class C 1", "1:9", "a parameter of a declaration must be a type variable"),
    ("infixl 10 +", "1:8", "the precedence of an operator is from 0 to 9"),
    ("r = 1\nimport M", "2:1", "an import after the first declaration"),
    ("import M (,,)", "1:11", "expected a name, found ,"),
    ("{-# LANGUAGE Nothing #-}", "1:14", "unknown language extension Nothing"),
    ("r = {-# INLINE f #-} a", "1:5", "expected an expression, found INLINE"),
    ("{-# LANGUAGE PatternSynonyms #-}\nr = a where\n  pattern P = 1", "3:3",
     "a pattern synonym must stand at the top level of a module"),
]


@pytest.mark.parametrize("text, place, message", ERRORS)
def test_errors(text, place, message):
    assert failure(text) == (place, None, message)


def test_missing_capabilities_have_codes():
    codes = {
        "{-# LANGUAGE AlternativeLayoutRule #-}": "haskell.unsupported.alternative-layout",
        "signature M where": "haskell.unsupported.module-signature",
        "r = {-# COLUMN 3 #-} 1": "haskell.unsupported.column-pragma",
        "r = " + "(" * 5000: "haskell.unsupported.nesting-depth",
        "{-# LANGUAGE CPP #-}\n#include <a.h>": "haskell.unsupported.cpp-include",
        "{-# LANGUAGE CPP #-}\n#include_next <a.h>": "haskell.unsupported.cpp-directive",
        "{-# LANGUAGE CPP #-}\n#define F(...) 1": "haskell.unsupported.cpp-variadic-macro",
    }
    assert {text: failure(text)[1] for text in codes} == codes


# Languages and extensions.

def test_default_language_and_switches():
    assert declarations("f :: forall a. a")  # GHC2021
    assert failure("f :: forall a. a", language="Haskell2010") == (
        "1:6", None, "forall in a type needs the ExplicitForAll extension")
    assert declarations("f :: forall a. a", language="Haskell2010", extensions=("RankNTypes",))
    assert declarations("{-# LANGUAGE GHC2024 #-}\nr = \\case A -> 1", language="Haskell2010")
    assert failure("{-# LANGUAGE NoTupleSections #-}\nr = (a,)", extensions=("TupleSections",))[0] == "2:8"
    with pytest.raises(ValueError, match="unknown default language Haskell"):
        module("r = 1", language="Haskell")


# The preprocessor.

def cpp(text, **options):
    return declarations("{-# LANGUAGE CPP #-}\n" + text, **options)


def test_conditional_directives():
    text = ("#if defined(A) && B >= 2 || !defined C\nr = 1\n#elif D\nr = 2\n#else\nr = 3\n#endif\n"
            "#ifdef A\nq = A\n#endif\n")
    assert cpp(text) == [simple("r", n(1))]
    assert cpp(text, definitions={"C": "1", "D": "0"}) == [simple("r", n(3))]
    assert cpp(text, definitions={"A": "7", "B": "2", "C": ""}) == [simple("r", n(1)), simple("q", n(7))]


def test_macros_keep_strings_and_line_numbers():
    text = '#define ONE 1\n#define ADD(a, b) \\\n  (a) + b\nr = ADD(ONE, "ONE")\n#undef ONE\nq = ('
    assert failure("{-# LANGUAGE CPP #-}\n" + text) == ("7:6", None, "expected an expression, found end of file")
    assert cpp(text[:-5]) == [simple("r", ("operators", ("paren", n(1)), op("+"), ("string", "ONE")))]
    assert cpp("r = MAJOR(9)\n", definitions={"MAJOR(a)": "a"}) == [simple("r", n(9))]


def test_included_headers():
    text = '#include "a.h"\n#if SIZE == 8\nr = SIZE\n#endif\n'
    assert failure("{-# LANGUAGE CPP #-}\n" + text) == (
        "2:1", "haskell.unsupported.cpp-include", "no text was supplied for the included file a.h")
    headers = {"a.h": "/* sizes */\n#include <b.h>\n", "b.h": "#define SIZE 8\n"}
    assert cpp(text, headers=headers) == [simple("r", n(8))]


@pytest.mark.parametrize("text, place, message", [
    ("#if 1\nr = 1", "2:1", "unterminated #if"),
    ("#else", "2:1", "#else without #if"),
    ("#error no way", "2:1", "#error no way"),
    ("#if F(1)\n#endif", "2:1", "the function-like macro F is not defined"),
])
def test_preprocessor_errors(text, place, message):
    assert failure("{-# LANGUAGE CPP #-}\n" + text) == (place, None, message)


# Fixities.

def grouped(node):
    """An operation as a string with all parentheses."""
    if node.kind in ("operation", "type-operation"):
        left, operator, right = node.children
        return f"({grouped(left)} {operator.value} {grouped(right)})"
    if node.kind == "negation":
        return f"(- {grouped(node.children[0])})"
    return str(node.value)


IMPORTED = {"+": ("infixl", 6), "-": ("infixl", 6), "*": ("infixl", 7), "^": ("infixr", 8), "==": ("infix", 4),
            "$": ("infixr", 0), "M.+": ("infixl", 6)}


def resolved(text, **options):
    return resolve_fixities(module(text, **options), IMPORTED).children[-1].children


@pytest.mark.parametrize("text, expected", [
    ("a + b * c - d", "((a + (b * c)) - d)"),
    ("a ^ b ^ c * d", "((a ^ (b ^ c)) * d)"),
    ("- a * b + c", "((- (a * b)) + c)"),
    ("a == - b + c", "(a == ((- b) + c))"),
    ("a : b : c + d", "(a : (b : (c + d)))"),
    ("a `f` b + c", "((a f b) + c)"),
    ("a M.+ b * c", "(a M.+ (b * c))"),
])
def test_fixities(text, expected):
    (function,) = resolved("r = " + text)
    assert grouped(function.children[0].children[1].children[0]) == expected


def test_local_fixities():
    text = ("infixl 1 <+>\n"
            "f = a <+> b + c\n"
            "g = let { infixl 9 <+>; (<+>) = h } in a <+> b + c\n"
            "h (<+>) = a <+> b + c\n"
            "type T = a <+> b + c\n"
            "class C a where { infixr 2 `m`; m :: a }\n"
            "i = a `m` b `m` c\n")
    items = {item.value: item for item in resolved(text) if item.kind == "function"}
    results = {name: item.children[0].children[1].children[0] for name, item in items.items()}
    assert grouped(results["f"]) == "(a <+> (b + c))"
    assert grouped(results["g"].children[1]) == "((a <+> b) + c)"
    assert grouped(results["h"]) == "((a <+> b) + c)"
    assert grouped(results["i"]) == "(a m (b m c))"
    (synonym,) = [item for item in resolved(text) if item.kind == "type-synonym"]
    assert grouped(synonym.children[1]) == "(a <+> (b + c))"


@pytest.mark.parametrize("text, place, message", [
    ("a == b == c", "1:12", "cannot mix == [infix 4] and == [infix 4] without parentheses"),
    ("a * - b", "1:9", "cannot apply a prefix minus after * [infixl 7]"),
    ("(a + b *)", "1:12", "the operand of this section needs parentheses: + [infixl 6] does not bind tighter than "
                          "* [infixl 7]"),
])
def test_fixity_errors(text, place, message):
    with pytest.raises(SourceError) as caught:
        resolved("r = " + text)
    assert str(caught.value) == f"T.hs:{place}: {message}"


# Real files.

FILES = ("GHC/Internal/Base.hs", "GHC/Internal/IO.hs-boot", "GHC/Internal/Data/Foldable.hs",
         "GHC/Internal/Data/Type/Equality.hs", "GHC/Internal/Data/Typeable/Internal.hs", "GHC/Internal/Generics.hs",
         "GHC/Internal/IO/Handle/Internals.hs", "GHC/Internal/List.hs", "GHC/Internal/Real.hs",
         "GHC/Internal/Show.hs", "GHC/Internal/TH/Syntax.hs", "GHC/Internal/Types.hs", "GHC/Internal/Unicode.hs")


@pytest.mark.pcc_gate(unavailable=None if SOURCES.is_dir() else "the target project is not checked out")
def test_record_of_the_target_project():
    record = json.loads((Path(__file__).with_name("source_frontier.json")).read_text(encoding="utf-8"))
    for name in FILES:
        text = (SOURCES / name).read_text(encoding="utf-8")
        try:
            tree = parse_source(text, name)
        except SourceError as error:
            place = f"{error.position.line}:{error.position.column}"
            assert record["blocked"].get(name) == [place, error.code, str(error).removeprefix(f"{error.position}: ")]
        else:
            assert name not in record["blocked"]
            assert tree.children[-1].children
