"""Scheme programs compiled to machine code.

`language.expected` is what Racket prints for the same file. `continuations.expected`
differs from Racket's `load` in the first lines on purpose: a file is one
R6RS program here, so a continuation includes the forms after its own. The
messages in `library.expected` are those of Chez Scheme's sources.
"""
from pathlib import Path

import pytest

from pcc.frontends.scheme.programs import elaborate
from pcc.frontends.source_tree import SourceError
from pcc.ir.functional import compile_program
from tests.functional.execution import HOST, UNAVAILABLE, execute

PROGRAMS = Path(__file__).with_name("programs")
native = pytest.mark.skipif(UNAVAILABLE is not None, reason=str(UNAVAILABLE))


def run(source, directory):
    return execute(compile_program(elaborate(source, "a.ss"), HOST), directory)


@native
@pytest.mark.parametrize("name", sorted(path.stem for path in PROGRAMS.glob("*.ss")))
def test_a_program_prints_what_scheme_prints(tmp_path, name):
    outcome = run((PROGRAMS / (name + ".ss")).read_text(), tmp_path)
    expected = (PROGRAMS / (name + ".expected")).read_text()
    assert outcome.output.rstrip("\n") + f"\n--- status {outcome.status}\n" + outcome.errors == expected


@native
def test_a_macro_neither_captures_nor_is_captured(tmp_path):
    source = """
    (define-syntax twice (syntax-rules () ((_ e) (let ((x 1) (if list)) (+ x (+ e e))))))
    (define-syntax unless2 (syntax-rules () ((_ c e) (if c #f e))))
    (let ((x 10) (if vector)) (display (twice x)) (display (unless2 #f 5)))
    (let-syntax ((cons (syntax-rules () ((_ a b) (list b a))))) (display (cons 1 2)))
    """
    assert run(source, tmp_path).output == "215(2 1)"


@native
@pytest.mark.parametrize("source, message", [
    ("(car '())", "Exception in car: () is not a pair\n"),
    ("(+ 1 'a)", "Exception in +: a is not a number\n"),
    ("((lambda (x) x))", "Exception: incorrect argument count in a call\n"),
    ("(5 5)", "Exception: attempt to apply non-procedure\n"),
    ("(define (f) y) (f) (define y 1)", "Exception: variable y is not bound\n"),
    ("(letrec ((a b) (b 1)) a)", "Exception: variable b is not bound\n"),
    ("(raise 'oops)", "Exception occurred with non-condition value oops\n"),
])
def test_an_error_ends_the_program(tmp_path, source, message):
    outcome = run(source, tmp_path)
    assert (outcome.status, outcome.errors) == (255, message)


@native
@pytest.mark.parametrize("source", ["(* 4611686018427387 4611686018427387)", "(/ 1 3)", "(display 1.5)"])
def test_a_missing_kind_of_number_is_not_a_wrong_result(tmp_path, source):
    outcome = run(source, tmp_path)
    assert (outcome.status, outcome.output) == (70, "") and "not supported yet" in outcome.errors


@pytest.mark.parametrize("source, code", [
    ("1/2", "number"), ("12345678901234567890", "number"), ("\"\u4e2d\"", "wide-string"),
    ("(define-syntax m (lambda (x) x))", "transformer"), ("'#u8(1)", None), ("'#vu8(1)", "bytevector"),
    ("(define-record-type p (fields x) 5)", None),
    ("(if)", None), ("(let ((x 1) (x 2)) x)", None), ("(set! car 1)", None), ("(lambda (x) (define y 1))", None),
])
def test_what_cannot_be_expanded_is_refused(source, code):
    with pytest.raises(SourceError) as caught:
        elaborate(source, "a.ss")
    assert caught.value.code == (code and "scheme.unsupported." + code)
