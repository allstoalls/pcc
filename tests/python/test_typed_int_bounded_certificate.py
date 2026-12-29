"""Kernel-checked certificates for bounded typed-int loops.

Three things are checked here: that the loop model in
``pcc.proof.bounded_loop`` means what the source loop does, that the kernel
accepts honest certificates and refuses wrong claims, and that certificate
mode lets only accepted loops keep the raw i64 ABI.
"""

from __future__ import annotations

import dataclasses
import random
import re
import textwrap

import pytest

from pcc.frontends.python import py_parse
from pcc.frontends.python.codegen import typed_int_bounded_certificate as certificates
from pcc.frontends.python.codegen.typed_int_bounded_proof import (
    compute_bounded_int_abi_function_names,
)
from pcc.frontends.python.py_ast import Call, FuncDef, Name
from pcc.frontends.python.py_lift import lift_module
from pcc.proof import bounded_loop as model

I64_MAX = (1 << 63) - 1
K = 4_000_000_000_000_000_000


def _module(source: str):
    text = textwrap.dedent(source)
    return lift_module(py_parse.parse(text, filename="case.py"), "case.py", "case")


def _function_and_calls(source: str, name: str = "bench"):
    module = _module(source)
    function = next(s for s in module.body if isinstance(s, FuncDef) and s.name == name)
    calls = []

    def walk(node):
        if isinstance(node, Call) and isinstance(node.func, Name) and node.func.ident == name:
            calls.append(node)
        if dataclasses.is_dataclass(node):
            for field in dataclasses.fields(node):
                walk(getattr(node, field.name))
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(module)
    return function, calls


def _loop(increment: str, call: int, *, first: bool = False, start: int = 0, initial: int = 0) -> str:
    turn = ["acc = acc + " + increment, "i = i + 1"]
    if first:
        turn.reverse()
    body = "\n".join("        " + line for line in turn)
    return (
        "def bench(n: int) -> int:\n"
        f"    acc: int = {initial}\n"
        f"    i: int = {start}\n"
        "    while i < n:\n"
        f"{body}\n"
        "    return acc\n\n"
        f"print(bench({call}))\n"
    )


_CANONICAL = _loop("(i % 7) + (i // 13)", 10000)


# -- the model means what the loop does ------------------------------------------

def _python_value(e, i, seen):
    """Python's own arithmetic on the expression, recording every value."""
    if isinstance(e, model.Lit):
        value = e.number
    elif isinstance(e, model.Counter):
        value = i
    elif isinstance(e, model.Add):
        value = _python_value(e.left, i, seen) + _python_value(e.right, i, seen)
    elif isinstance(e, model.Mul):
        value = _python_value(e.left, i, seen) * _python_value(e.right, i, seen)
    else:
        left = _python_value(e.left, i, seen)
        seen.append(e.below + 1)
        value = left % (e.below + 1) if isinstance(e, model.Mod) else left // (e.below + 1)
    seen.append(value)
    return value


def _python_run_fits(n, start, initial, e, first, top):
    """Run the loop with Python ints; whether every value stays at most ``top``."""
    seen = [start, initial, n]
    i, acc = start, initial
    while i < n:
        if first:
            i = i + 1
            seen.append(i)
            acc = acc + _python_value(e, i, seen)
        else:
            acc = acc + _python_value(e, i, seen)
            i = i + 1
            seen.append(i)
        seen.append(acc)
    return max(seen) <= top


def _random_expr(rng, depth):
    if depth == 0 or rng.random() < 0.3:
        return model.Counter() if rng.random() < 0.5 else model.Lit(rng.randrange(6))
    kind = rng.randrange(4)
    if kind == 0:
        return model.Add(_random_expr(rng, depth - 1), _random_expr(rng, depth - 1))
    if kind == 1:
        return model.Mul(_random_expr(rng, depth - 1), _random_expr(rng, depth - 1))
    if kind == 2:
        return model.Mod(_random_expr(rng, depth - 1), rng.randrange(4))
    return model.Div(_random_expr(rng, depth - 1), rng.randrange(4))


@pytest.mark.parametrize("seed", range(4))
def test_the_model_reads_the_loop_like_python(seed):
    rng = random.Random(seed)
    for _ in range(300):
        e = _random_expr(rng, 3)
        n, start, initial = rng.randrange(7), rng.randrange(4), rng.randrange(6)
        first, top = rng.random() < 0.5, rng.randrange(40)
        expected = _python_run_fits(n, start, initial, e, first, top)
        assert model.runs_safely(n, start, initial, e, first, top) == expected, (
            e, n, start, initial, first, top,
        )


def test_the_model_divides_like_python():
    for n in range(40):
        for below in range(6):
            assert model.mod(n, below) == n % (below + 1)
            assert model.div(n, below) == n // (below + 1)


# -- reading the loop ------------------------------------------------------------

def test_the_canonical_loop_is_read_in_source_order():
    function, calls = _function_and_calls(_CANONICAL)
    loop = certificates.read_loop_model(function, calls)
    assert loop is not None
    assert (loop.start, loop.initial, loop.first, loop.limit) == (0, 0, False, 10000)
    assert certificates.certificate_source(loop, certificates.claims_for(loop)).count(
        "INCREMENT: Expr = Add(Mod(Counter(), 6), Div(Counter(), 12))"
    ) == 1


def test_a_counter_that_moves_first_is_read_as_such():
    function, calls = _function_and_calls(_loop(f"i * {K}", 1, first=True))
    loop = certificates.read_loop_model(function, calls)
    assert loop.first and loop.limit == 1


@pytest.mark.parametrize(
    "source",
    (
        # a helper call
        """
        def step(i: int) -> int:
            return i % 7

        def bench(n: int) -> int:
            acc: int = 0
            i: int = 0
            while i < n:
                acc = acc + step(i)
                i = i + 1
            return acc

        print(bench(10))
        """,
        # the increment reads the accumulator
        _loop("acc * 2", 10),
        # subtraction
        _loop("(i - 1)", 10),
        # a negative argument
        _loop("i", -3),
        # the loop bound is not the parameter
        _loop("i", 10).replace("while i < n", "while i < 5"),
    ),
    ids=("helper_call", "reads_accumulator", "subtraction", "negative_argument", "constant_bound"),
)
def test_shapes_outside_the_model_are_not_read(source):
    function, calls = _function_and_calls(source)
    assert certificates.read_loop_model(function, calls) is None


# -- the kernel's verdict ----------------------------------------------------------

def _certificate(source, claims=None):
    function, calls = _function_and_calls(source)
    loop = certificates.read_loop_model(function, calls)
    assert loop is not None
    return loop, certificates.certificate_source(loop, claims or certificates.claims_for(loop))


@pytest.mark.parametrize(
    "source",
    (
        _CANONICAL,
        _loop(f"i * {K}", 2),
        _loop(f"i * {K}", 1, first=True),
        _loop("(i * i) % 1000 + 3", 100000, start=5, initial=7),
    ),
    ids=("canonical", "counter_last_reads_up_to_n_minus_1", "counter_first", "square_mod"),
)
def test_honest_certificates_are_accepted(source):
    _, text = _certificate(source)
    assert certificates.check_certificate(text) is None


def test_a_loop_that_overflows_has_no_certificate():
    # The counter moves first, so the second turn adds 2 * K: 3 * K > 2**63 - 1.
    loop, text = _certificate(_loop(f"i * {K}", 2, first=True))
    assert not model.runs_safely(2, 0, 0, model.Mul(model.Counter(), model.Lit(K)), True, I64_MAX)
    assert certificates.check_certificate(text) is not None


@pytest.mark.parametrize(
    "tamper",
    (
        lambda claims: certificates.Claims(claims.r, claims.h - 1),
        lambda claims: certificates.Claims(claims.r - 1, claims.h),
    ),
    ids=("increment_bound", "counter_bound"),
)
def test_claims_below_the_truth_are_refused(tamper):
    loop, _ = _certificate(_CANONICAL)
    claims = certificates.claims_for(loop)
    _, text = _certificate(_CANONICAL, tamper(claims))
    reason = certificates.check_certificate(text)
    assert reason is not None and "is required" in reason


def test_reading_the_counter_before_its_increment_is_refused():
    # The range analysis once read a counter-first loop as if the counter
    # moved last: reads up to n - 1 instead of n.  Those claims are refused.
    source = _loop(f"i * {K}", 2, first=True).replace(f"{K}", "1000")
    loop, _ = _certificate(source)
    wrong = certificates.Claims(r=loop.limit - 1, h=(loop.limit - 1) * 1000)
    _, text = _certificate(source, wrong)
    assert certificates.check_certificate(text) is not None
    _, honest = _certificate(source)
    assert certificates.check_certificate(honest) is None


# -- certificate mode in the compiler ---------------------------------------------

_HELPER_LOOP = """
def bump(x: int) -> int:
    return x + 2

def bench(n: int) -> int:
    total: int = 0
    i: int = 0
    while i < n:
        total = total + bump(i % 7)
        i = i + 1
    return total

print(bench(2100000))
"""


def test_certificate_mode_keeps_certified_loops(monkeypatch):
    assert compute_bounded_int_abi_function_names(_module(_CANONICAL)) == ["bench"]
    monkeypatch.setenv("PCC_PYTHON_BOUNDED_INT_CERTIFICATE", "1")
    assert compute_bounded_int_abi_function_names(_module(_CANONICAL)) == ["bench"]


def test_certificate_mode_drops_loops_without_a_certificate(monkeypatch):
    assert compute_bounded_int_abi_function_names(_module(_HELPER_LOOP)) == ["bench", "bump"]
    monkeypatch.setenv("PCC_PYTHON_BOUNDED_INT_CERTIFICATE", "1")
    assert compute_bounded_int_abi_function_names(_module(_HELPER_LOOP)) == []


@pytest.mark.usefixtures("host_compiler")  # the checker, pcc.proof, runs on the host Python only
def test_certified_loop_compiles_to_the_raw_i64_abi(tmp_path, monkeypatch):
    from pcc.frontends.python.pipeline import compile_python

    monkeypatch.setenv("PCC_PYTHON_BOUNDED_INT_CERTIFICATE", "1")
    source = tmp_path / "certified_loop.py"
    out = tmp_path / "certified_loop.ll"
    source.write_text(_CANONICAL, encoding="utf-8")
    compile_python(str(source), str(out), emit_llvm_only=True)
    ir_text = out.read_text(encoding="utf-8")
    assert re.search(
        r"define\s+(?:external\s+)?i64\s+@user_[A-Za-z0-9_]*_bench\s*\(i64\s+%n\)",
        ir_text,
    ), ir_text
