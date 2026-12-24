"""OCaml programs compiled to machine code.

Each `.expected` file holds what the program printed when OCaml's own compiler
built it: standard output, the exit status and standard error.
"""
from pathlib import Path

import pytest

from pcc.frontends.ocaml.structures import elaborate
from pcc.frontends.source_tree import SourceError
from pcc.ir.functional import compile_program
from tests.functional.execution import HOST, UNAVAILABLE, execute

PROGRAMS = Path(__file__).with_name("programs")
native = pytest.mark.skipif(UNAVAILABLE is not None, reason=str(UNAVAILABLE))


@native
@pytest.mark.parametrize("name", sorted(path.stem for path in PROGRAMS.glob("*.ml")))
def test_a_program_prints_what_ocaml_prints(tmp_path, name):
    source = (PROGRAMS / (name + ".ml")).read_text()
    expected = (PROGRAMS / (name + ".expected")).read_text()
    outcome = execute(compile_program(elaborate(source, name + ".ml"), HOST), tmp_path)
    assert outcome.output + f"--- status {outcome.status}\n" + outcome.errors == expected
    if outcome.status == 0:
        assert outcome.growth == (0, 0)


def refused(source):
    with pytest.raises(SourceError) as caught:
        elaborate(source, "a.ml")
    return caught.value


@pytest.mark.parametrize("source, message", [
    ("let x = 1 + \"a\"", "this has type string but an expression was expected of type int"),
    ("let f x = x x", "a type cannot contain itself"),
    ("let r = ref [] let () = r := [1] let () = r := [\"a\"]", "type string"),
    ("let f = fun (x : int) -> x let _ = f 1 2", "applied to too many arguments"),
    ("let _ = y", "unbound value y"),
    ("type t = A of int let _ = A", "expects 1 argument(s)"),
    ("let f : 'a. 'a -> 'a = fun x -> x + 1", "less general"),
    ("let f (Some x | None) = 1", "must occur on both sides"),
    ("type r = { a : int } let f r = r.a <- 1", "not mutable"),
    ("module M : sig val x : int end = struct let y = 1 end", "the value x is required"),
    ("module M : sig val f : 'a -> 'a end = struct let f x = x + 1 end", "the signature requires"),
    ("module M : sig end = struct let x = 1 end let _ = M.x", "unbound value x"),
    ("let _ = Printf.printf \"%d\" \"a\"", "type string"),
    ("let _ = List.text_size", "unbound value"), ("let _ = text_size \"a\"", "unbound value text_size"),
    ("let _ = 4611686018427387904", "exceeds the range"),
])
def test_an_ill_typed_program_is_refused(source, message):
    error = refused(source)
    assert message in str(error) and error.code is None


@pytest.mark.parametrize("source, code", [
    ("let _ = object end", "object"), ("let _ = `A", "variant"), ("let f ?x () = x", "optional-argument"),
    ("let _ = 1L", "boxed-integer"), ("let _ = Printf.printf \"%f\" 1.0", "format"),
    ("external f : int -> int = \"my_stub\"", "external"),
    ("module rec A : sig end = struct end", "rec-module"), ("class c = object end", "class"),
])
def test_an_unsupported_construct_has_a_code(source, code):
    assert refused(source).code == "ocaml.unsupported." + code
