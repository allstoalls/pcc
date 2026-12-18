"""Natural number literals and the arithmetic the kernel runs natively.

A literal is a compact spelling of a ``suc`` chain.  The kernel runs prelude
arithmetic on machine integers only for functions whose definition is the
reference one, so these tests check both halves: literals behave as their
chains, and native results are the ones the case trees reach.
"""

from __future__ import annotations

import itertools

import pytest

from pcc.proof.kernel import Context, Kernel, KernelError
from pcc.proof.machine import NATIVE
from pcc.proof.session import Session
from pcc.proof.terms import App, Const, NatLit, VCon

from tests.proof.kernel_dsl import A, C, V, core, data, function, leaf, split
from tests.proof.support import check, rejects
from tests.proof.test_kernel import NAT, base_kernel, convertible, numeral, suc

PRELUDE = "pcc.proof.prelude"


def evaluate(machine, term):
    return machine.evaluate(term, ())


def prelude_session():
    session = Session()
    session.load(PRELUDE)
    return session


# -- literals are suc chains -------------------------------------------------

def test_a_literal_converts_with_its_chain():
    kernel = base_kernel()
    assert convertible(kernel, NatLit(5), numeral(5))
    assert convertible(kernel, numeral(5), NatLit(5))
    assert not convertible(kernel, NatLit(5), numeral(4))
    assert convertible(kernel, suc(NatLit(4)), NatLit(5))
    assert convertible(kernel, A(C("add"), NatLit(2), numeral(3)), NatLit(5))


def test_a_case_tree_peels_one_suc_from_a_large_literal():
    kernel = base_kernel()
    function(
        kernel,
        "pred",
        [("n", NAT)],
        NAT,
        split("n", ("zero", [], leaf(C("zero"))), ("suc", ["k"], leaf(V("k")))),
    )
    big = 10**30
    assert convertible(kernel, A(C("pred"), NatLit(big)), NatLit(big - 1))
    assert not convertible(kernel, A(C("pred"), NatLit(big)), NatLit(big))


def test_large_literals_compare_without_walking_their_chains():
    kernel = base_kernel()
    big = 10**40
    assert convertible(kernel, NatLit(big), NatLit(big))
    assert not convertible(kernel, NatLit(big), NatLit(big + 1))
    assert not convertible(kernel, suc(NatLit(big)), NatLit(big))


def test_a_literal_has_type_nat():
    kernel = base_kernel()
    machine = kernel.machine(Context())
    assert machine.conv(kernel.infer(Context(), NatLit(7)), evaluate(machine, core(NAT)), 0)


def test_literals_need_exactly_the_unary_naturals():
    with pytest.raises(KernelError, match="natural literals need Nat"):
        Kernel().infer(Context(), NatLit(1))
    kernel = Kernel()
    data(
        kernel,
        "Nat",
        [],
        [],
        [("zero", [], []), ("suc", [("n", NAT)], []), ("omega", [], [])],
    )
    with pytest.raises(KernelError, match="natural literals need Nat"):
        kernel.infer(Context(), NatLit(1))


@pytest.mark.parametrize("value", (-1, 1.5, True))
def test_a_malformed_literal_is_rejected(value):
    with pytest.raises(KernelError, match="malformed natural literal"):
        base_kernel().infer(Context(), NatLit(value))


def test_literal_indices_clash_when_they_differ():
    kernel = base_kernel()
    big = 10**25
    eq_type = A(C("Eq"), NAT, NatLit(big), NatLit(big + 1))
    function(
        kernel,
        "no_confusion",
        [("e", eq_type)],
        C("Empty"),
        split("e"),
    )
    assert kernel.sig.functions["no_confusion"].tree is not None


# -- native arithmetic -------------------------------------------------------

def test_the_prelude_arithmetic_is_accelerated():
    session = prelude_session()
    assert session.kernel.sig.accelerated == {
        f"{PRELUDE}.{name}": name for name in ("add", "mul", "monus", "lt", "le", "nat_eq")
    }


def test_native_arithmetic_handles_machine_word_sizes():
    session = prelude_session()
    machine = session.kernel.machine(Context())
    top = 2**63 - 1

    def run(name, left, right):
        return machine.force(
            evaluate(machine, App(App(Const(f"{PRELUDE}.{name}"), NatLit(left)), NatLit(right)))
        )

    assert machine.literal(run("add", top, top)) == 2 * top
    assert machine.literal(run("mul", top, top)) == top * top
    assert machine.literal(run("monus", 3, top)) == 0
    assert run("le", top, top) == VCon("true", ())
    assert run("lt", top, top) == VCon("false", ())
    assert run("nat_eq", top, top + 1) == VCon("false", ())


@pytest.mark.parametrize("operation", sorted(NATIVE))
def test_native_results_are_the_case_tree_results(operation):
    session = prelude_session()
    sig = session.kernel.sig
    machine = session.kernel.machine(Context())
    name = f"{PRELUDE}.{operation}"
    saved = dict(sig.accelerated)

    def normal(left, right):
        value = machine.force(
            evaluate(machine, App(App(Const(name), numeral_term(left)), numeral_term(right)))
        )
        number = machine.literal(value)
        return number if number is not None else value.name

    try:
        for left, right in itertools.product(range(7), repeat=2):
            sig.accelerated.clear()
            by_tree = normal(left, right)
            sig.accelerated.update(saved)
            native = NATIVE[operation](left, right)
            by_native = machine.literal(native)
            if by_native is None:
                by_native = native.name
            assert by_tree == by_native, (operation, left, right)
    finally:
        sig.accelerated.clear()
        sig.accelerated.update(saved)


def numeral_term(count):
    term = Const("zero")
    for _ in range(count):
        term = App(Const("suc"), term)
    return term


def test_only_the_reference_definition_is_accelerated():
    kernel = base_kernel()
    assert kernel.accelerate("add", "add")
    function(
        kernel,
        "almost_add",
        [("n", NAT), ("m", NAT)],
        NAT,
        split(
            "m",
            ("zero", [], leaf(V("n"))),
            ("suc", ["k"], leaf(suc(suc(A(C("almost_add"), V("n"), V("k")))))),
        ),
    )
    assert not kernel.accelerate("add", "almost_add")
    assert "almost_add" not in kernel.sig.accelerated
    assert not kernel.accelerate("le", "add")
    assert not kernel.accelerate("mul", "add", adder="add")
    with pytest.raises(KernelError, match="no native definition"):
        kernel.accelerate("pow", "add")


def test_multiplication_needs_its_accelerated_addition():
    kernel = base_kernel()
    function(
        kernel,
        "mul",
        [("n", NAT), ("m", NAT)],
        NAT,
        split(
            "m",
            ("zero", [], leaf(NatLit(0))),
            ("suc", ["k"], leaf(A(C("add"), A(C("mul"), V("n"), V("k")), V("n")))),
        ),
    )
    assert not kernel.accelerate("mul", "mul", adder="add")
    assert kernel.accelerate("add", "add")
    assert kernel.accelerate("mul", "mul", adder="add")


# -- the surface -------------------------------------------------------------

def test_machine_word_numerals_check_by_computation(tmp_path):
    check(
        tmp_path,
        """
        TOP: Nat = 9223372036854775807

        def doubled_fits() -> Eq[4000000000000000000 * 2 <= TOP, True]:
            return Refl()

        def predecessor() -> Eq[TOP - 1, 9223372036854775806]:
            return Refl()
        """,
    )


def test_a_false_numeral_claim_is_rejected(tmp_path):
    rejects(
        tmp_path,
        """
        TOP: Nat = 9223372036854775807

        def tripled_fits() -> Eq[4000000000000000000 * 3 <= TOP, True]:
            return Refl()
        """,
        "is required",
    )
