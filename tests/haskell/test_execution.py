"""Haskell programs compiled to machine code.

Each `.expected` file holds what the program printed when `ghc` 9.10 built it:
standard output, the exit status and standard error without call stacks.
"""
from pathlib import Path

import pytest

from pcc.frontends.haskell.programs import elaborate
from pcc.frontends.source_tree import SourceError
from pcc.ir.functional import compile_program
from tests.functional.execution import HOST, UNAVAILABLE, execute

PROGRAMS = Path(__file__).with_name("programs")
LIBRARIES = Path(__file__).parents[2] / "projects/ghc-9.14.2/libraries"
native = pytest.mark.skipif(UNAVAILABLE is not None, reason=str(UNAVAILABLE))
# Lazy values that refer to themselves, such as `fibs = 0 : 1 : zipWith (+) fibs (tail fibs)`, are left to a collector.
CYCLES = {"arrays", "classes", "laziness", "monads"}


def libraries(*folders):
    """The sources of GHC's libraries, by the names of their modules."""
    return {".".join(path.relative_to(LIBRARIES / folder).with_suffix("").parts): (path.read_text(encoding="utf-8"), path.name)
            for folder in folders for part in ("Control", "Data") for path in (LIBRARIES / folder / part).rglob("*.hs")}


@native
@pytest.mark.parametrize("name", sorted(path.stem for path in PROGRAMS.glob("*.hs")))
def test_a_program_prints_what_ghc_prints(tmp_path, name):
    source, given = PROGRAMS / (name + ".hs"), PROGRAMS / (name + ".input")
    sources = libraries("transformers", "mtl") if name == "monads" else None
    module = compile_program(elaborate(source.read_text(), source.name, sources), HOST)
    outcome = execute(module, tmp_path, text=given.read_text() if given.exists() else "")
    expected = (PROGRAMS / (name + ".expected")).read_text()
    assert outcome.output + f"--- status {outcome.status}\n" + outcome.errors == expected
    if outcome.status == 0:
        assert outcome.growth[0] == 0 and (outcome.growth[1] == 0 or name in CYCLES)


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
])
def test_a_wrong_program_is_refused(source, message):
    error = refused(source)
    assert message in str(error) and error.code is None


@pytest.mark.parametrize("source, code", [
    ("import Data.Missing", "module"),
    ("{-# LANGUAGE Strict #-}\nmain = print 1", "strict"),
    ("{-# LANGUAGE TypeFamilies #-}\ntype family F a", "type-family"),
    ("{-# LANGUAGE ParallelListComp #-}\nx = [(x, y) | x <- [1] | y <- [2]]", "parallel-comprehension"),
    ("{-# LANGUAGE ImplicitParams #-}\nf :: (?x :: Int) => Int\nf = ?x", "implicit-parameter"),
    ("{-# LANGUAGE MagicHash, UnboxedTuples #-}\nf :: Int -> (# Int, Int #)\nf x = (# x, x #)", "type-unboxed-tuple"),
    ("{-# LANGUAGE PatternSynonyms #-}\npattern P x = Just x", "pattern-synonym"),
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
