"""Matching on equality uses no uniqueness of proofs beyond first-order data."""

from __future__ import annotations

import pytest

from tests.proof.support import check, rejects

FAMILIES = """
class Tree(Data):
    pass

@dataclass(frozen=True)
class Node(Tree):
    children: List[Tree]

class Vec[A: Type, n: Nat](Data):
    pass

@dataclass(frozen=True)
class VNil[A: Type](Vec[A, 0]):
    pass

@dataclass(frozen=True)
class VCons[A: Type, n: Nat](Vec[A, suc(n)]):
    head: A
    tail: Vec[A, n]

class Stream(Data):
    pass

@dataclass(frozen=True)
class Branch(Stream):
    next: Fn[Nat, Stream]

"""

UNIQUE = """
def unique(x: {0}, p: Eq[x, x]) -> Eq[p, Refl()]:
    match p:
        case Refl():
            return Refl()
"""


@pytest.mark.parametrize(
    "carrier",
    ["Nat", "Bool", "Tree", "List[Nat]", "Vec[Bool, 3]", "And[Nat, Or[Bool, Tree]]", "Eq[1, 2]"],
)
def test_equality_proofs_are_unique_at_first_order_data(tmp_path, carrier):
    check(tmp_path, FAMILIES + UNIQUE.format(carrier))


@pytest.mark.parametrize(
    "carrier", ["Fn[Nat, Nat]", "Stream", "List[Fn[Nat, Nat]]", "And[Nat, Stream]"]
)
def test_equality_proofs_are_not_unique_elsewhere(tmp_path, carrier):
    rejects(tmp_path, FAMILIES + UNIQUE.format(carrier), "cannot decide whether p can be Refl")


@pytest.mark.parametrize("carrier", ["A", "List[A]", "Vec[A, 2]", "Eq[a, a]"])
def test_equality_proofs_are_not_unique_at_an_unknown_type(tmp_path, carrier):
    source = UNIQUE.format(carrier).replace("unique(", "unique[A: Type](a: A, ")
    rejects(tmp_path, FAMILIES + source, "cannot decide whether p can be Refl")


def test_the_general_principle_is_rejected_in_every_form(tmp_path):
    rejects(
        tmp_path,
        """
def uip[A: Type, x: A, y: A](p: Eq[x, y], q: Eq[x, y]) -> Eq[p, q]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()
""",
        "cannot decide whether",
    )
    rejects(
        tmp_path,
        """
def k[A: Type](x: A, P: Fn[Eq[x, x], Type], base: P(Refl()), p: Eq[x, x]) -> P(p):
    match p:
        case Refl():
            return base
""",
        "cannot decide whether",
    )


def test_matching_with_a_free_end_still_works_at_any_type(tmp_path):
    check(
        tmp_path,
        """
def j[A: Type](x: A, P: Pi[A, lambda y: Fn[Eq[x, y], Type]], base: P(x)(Refl()),
               y: A, p: Eq[x, y]) -> P(y)(p):
    match p:
        case Refl():
            return base

def pair_first[A: Type, a: A, b: A, c: A, d: A](p: Eq[Both(a, b), Both(c, d)]) -> Eq[a, c]:
    match p:
        case Refl():
            return Refl()

def no_confusion[A: Type, a: A](p: Eq[Just(a), Nothing()]) -> Empty:
    match p:
        case _:
            return impossible(p)
""",
    )


def test_an_indexed_constructor_needs_unique_index_equality(tmp_path):
    source = """
def constant(k: Nat) -> Fn[Nat, Nat]:
    return lambda _: k

class At[i: {0}](Data):
    pass

@dataclass(frozen=True)
class Mk[k: Nat](At[{1}]):
    tag: Nat

def inject(n: Nat, m: Nat, p: Eq[Mk[0](n), Mk[0](m)]) -> Eq[n, m]:
    match p:
        case Refl():
            return Refl()
"""
    check(tmp_path, source.format("Nat", "suc(k)"))
    rejects(
        tmp_path, source.format("Fn[Nat, Nat]", "constant(k)"), "cannot decide whether p can be Refl"
    )


def test_a_solution_may_not_go_in_a_circle_through_types(tmp_path):
    rejects(
        tmp_path,
        """
class Fin[n: Nat](Data):
    pass

@dataclass(frozen=True)
class FZero[n: Nat](Fin[suc(n)]):
    pass

def circle(g: Pi[Nat, lambda n: Fn[Fin[n], Nat]], x: Nat, y: Fin[x], p: Eq[x, g(x)(y)]) -> Nat:
    match p:
        case Refl():
            return 0

def circle_through_type(g: Fn[Nat, Nat], F: Fn[Nat, Type], h: Pi[Nat, lambda n: Fn[F(n), Nat]],
                        x: Nat, y: F(x), p: Eq[x, h(0)(y)]) -> Nat:
    match p:
        case Refl():
            return 0
""",
        "cannot decide whether p can be Refl",
    )
