"""Haskell programs compiled to machine code.

Each `.expected` file holds what the program printed when `ghc` 9.6.7 built it:
standard output, the exit status and standard error without call stacks.
"""
from pathlib import Path

import pytest

from pcc.frontends.haskell.packages import read_package
from pcc.frontends.haskell.programs import elaborate
from pcc.frontends.source_tree import SourceError
from pcc.ir.functional import compile_program
from tests.functional.execution import DARWIN, HOST, PROGRAM, UNAVAILABLE, c_object, execute, programs

PROGRAMS = Path(__file__).with_name("programs")
LIBRARIES = Path(__file__).parents[2] / "projects/ghc-9.14.2/libraries"
native = pytest.mark.pcc_gate(unavailable=UNAVAILABLE)
# Lazy values that refer to themselves, such as `fibs = 0 : 1 : zipWith (+) fibs (tail fibs)`, are left to a collector.
CYCLES = {"arrays", "classes", "containers", "laziness", "monads", "sequences"}
CABAL = {"containers": "containers/containers/containers.cabal", **{
    name: f"{name}/{name}.cabal" for name in ("binary", "bytestring", "mtl", "text", "transformers")}}
PACKAGES = {  # The packages of GHC that a program needs. They are compiled from their own sources.
    "monads": ("transformers", "mtl"), "containers": ("containers",), "sequences": ("containers",),
    "bytestrings": ("bytestring",), "texts": ("containers", "bytestring", "binary", "text")}
C_LIBRARY = ("reading", "memory", "bytestrings", "texts")  # Programs that call functions of the platform's C library.


def package(name):
    return read_package(LIBRARIES / CABAL[name], "darwin" if HOST == DARWIN else "linux",
                        "aarch64" if HOST == DARWIN else "x86_64", {"simdutf": False})


def libraries(*names):
    """The sources of packages, by the names of their modules."""
    return {module: source for name in names for module, source in package(name).sources().items()}


def c_objects(*names):
    """The C code of packages."""
    found = []
    for name in names:
        files, options = package(name).c_code()
        found.extend(c_object(path.name, path, path.read_text(encoding="utf-8"), **options) for path in files)
    return found


@native
@pytest.mark.parametrize("name", programs(PROGRAMS, ".hs", *C_LIBRARY))
def test_a_program_prints_what_ghc_prints(tmp_path, name):
    source, given = PROGRAMS / (name + ".hs"), PROGRAMS / (name + ".input")
    packages = PACKAGES.get(name, ())
    module = compile_program(elaborate(source.read_text(), source.name, libraries(*packages)), HOST)
    outcome = execute(module, tmp_path, text=given.read_text() if given.exists() else "", objects=c_objects(*packages))
    expected = (PROGRAMS / (name + ".expected")).read_bytes().decode()  # One program writes other ends of lines.
    assert outcome.output + f"--- status {outcome.status}\n" + outcome.errors.replace(PROGRAM + ": ", "program: ") == expected
    if outcome.status == 0:
        assert outcome.growth[0] == 0 and (outcome.growth[1] == 0 or name in CYCLES)


@native
def test_a_long_action(tmp_path):
    """Every statement is inside of the one before it, and Python's own limit is about 60 of them."""
    steps = "".join(f"  x{i} <- readIORef r\n  if x{i} < 0 then print x{i} else writeIORef r (x{i} + {i})\n" for i in range(150))
    source = "import Data.IORef\nmain = do\n  r <- newIORef (1 :: Int)\n" + steps + "  readIORef r >>= print\n"
    outcome = execute(compile_program(elaborate(source), HOST), tmp_path)
    assert (outcome.output, outcome.growth) == ("11176\n", (0, 0))


def refused(source):
    with pytest.raises(SourceError) as caught:
        elaborate(source)
    return caught.value


@pytest.mark.parametrize("source, message", [
    ('main = print (1 + "a")', "1:17: no instance for Num [Char]"),
    ("main = print (length 5)", "1:15: ambiguous type in Foldable t0"),
    ('f :: Int -> Int\nf x = x ++ "a"', "2:7: the type is [t0], but Int is needed here"),
    ("main = print y", "1:14: variable not in scope: y"),
    ("f :: a -> a\nf x = x + 1", "2:9: no instance for Num a"),
    ("f x = x x", "1:9: the type t0 -> t1 would contain itself"),
    ("data T = A Int\nmain = print (A 1)", "2:8: no instance for Show T"),
    ("import Data.List (nothing)", "1:19: the module Data.List does not export nothing"),
    ("data T = A\nf (A x) = x", "2:4: the constructor A has 0 arguments"),
    ("f :: Int", "1:6: the signature of f lacks a definition"),
    ("x = 1\nx = 2", "2:1: x is defined twice"),
    ("f 1 = 1\nf 1 2 = 3", "1:1: the clauses have different numbers of arguments"),
    ("f = 1", "does not define main"),
    ("{-# LANGUAGE TypeFamilies #-}\ntype family F a\ntype instance F Int = Bool\nf :: F Int\nf = 'c'",
     "5:5: the type is Char, but Bool is needed here"),
    ("{-# LANGUAGE TypeFamilies #-}\ntype family F a\nf :: F a -> Int\nf _ = 1\nmain = print (f True)",
     "5:15: ambiguous type in F t0 ~ Bool"),
    ("import Data.Coerce\ndata A = A Int\nmain = print (coerce (A 1) :: Int)", "3:15: no instance for Coercible A Int"),
    ("import Data.Typeable\nf :: a -> TypeRep\nf = typeOf", "3:5: no instance for Typeable a"),
    ("{-# LANGUAGE PatternSynonyms #-}\npattern P x <- Just x\nmain = print (P 1)", "3:15: P can only be used in patterns"),
    ("class C a where m :: a -> Int\ninstance C Bool where { m :: Int -> Int; m _ = 1 }",
     "2:42: the type is Int -> Int, but Bool -> Int is needed here"),
])
def test_a_wrong_program_is_refused(source, message):
    error = refused(source)
    assert message in str(error) and error.code is None


@pytest.mark.parametrize("source, code", [
    ("import Data.Missing", "module"),
    ("{-# LANGUAGE RebindableSyntax #-}\nmain = print 1", "rebindable-syntax"),
    ("{-# LANGUAGE TypeFamilies #-}\ndata family F a", "data-family"),
    ("{-# LANGUAGE ParallelListComp #-}\nx = [(x, y) | x <- [1] | y <- [2]]", "parallel-comprehension"),
    ("{-# LANGUAGE ImplicitParams #-}\nf :: (?x :: Int) => Int\nf = ?x", "implicit-parameter"),
    ("{-# LANGUAGE UnboxedSums #-}\nf :: (# Int | Bool #) -> Int\nf x = 1", "type-unboxed-sum"),
    ("{-# LANGUAGE PatternSynonyms #-}\npattern P {x} = Just x", "pattern-synonym-fields"),
    ("{-# LANGUAGE TemplateHaskellQuotes #-}\nmain = [| 1 |]", "template-haskell"),
    ("{-# LANGUAGE Arrows #-}\nf = proc x -> id -< x", "expression-proc"),
    ("{-# LANGUAGE TemplateHaskell #-}\nmain = $(x)", "expression-splice"),
])
def test_an_unsupported_construct_has_a_code(source, code):
    assert refused(source).code == "haskell.unsupported." + code


def test_the_type_checker_takes_real_libraries():
    """The state monad of GHC's own sources, with a superclass that holds for every monad."""
    sources = libraries("transformers", "mtl")
    program = elaborate("import Control.Monad.State\nmain = print (runState (modify (+ 1) >> gets (* 2)) 5)", sources=sources)
    assert program.definitions
