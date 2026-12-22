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
    """``x`` would be ``g(y)`` where the type of ``y`` mentions ``x``."""
    rejects(
        tmp_path,
        """
def circle[P: Fn[Nat, Type], x: Nat](g: Fn[P(x), Nat], y: P(x), e: Eq[x, g(y)]) -> Eq[x, g(y)]:
    match e:
        case Refl():
            return Refl()
""",
        "cannot decide whether e can be Refl",
    )


# -- equality between types --------------------------------------------------

SAME = """
class Same[A: Type, B: Type](Data):
    pass

@dataclass(frozen=True)
class Identical[A: Type](Same[A, A]):
    pass

def cast[A: Type, B: Type](p: Same[A, B], x: A) -> B:
    match p:
        case Identical():
            return x

"""


def test_types_can_be_compared_and_stored(tmp_path):
    check(
        tmp_path,
        SAME
        + """
class Monoid(Data):
    pass

@dataclass(frozen=True)
class MkMonoid(Monoid):
    carrier: Type
    unit: carrier
    join: Fn[carrier, Fn[carrier, carrier]]
    left_unit: Pi[carrier, lambda x: Eq[join(unit)(x), x]]

def unit_of(m: Monoid) -> m.carrier:
    return m.unit

def flip_flip(b: Bool) -> Eq[not (not b), b]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()

# A theorem may take univalence, here for functions that undo each other.
def from_equivalence(
    ua: Pi[Type, lambda A: Pi[Type, lambda B: Pi[Fn[A, B], lambda f: Pi[Fn[B, A], lambda g:
        Fn[Pi[A, lambda x: Eq[g(f(x)), x]],
           Fn[Pi[B, lambda y: Eq[f(g(y)), y]], Same[A, B]]]]]]],
) -> Same[Bool, Bool]:
    return ua(Bool)(Bool)(lambda b: not b)(lambda b: not b)(flip_flip)(flip_flip)
""",
    )


@pytest.mark.parametrize(
    ("body", "message"),
    [
        # Each of these would refute univalence, which swaps True and False.
        (
            "def only(p: Same[Bool, Bool]) -> Eq[cast(p, True), True]:\n"
            "    match p:\n        case Identical():\n            return Refl()\n",
            "cannot decide whether p can be Identical",
        ),
        (
            "def apart(p: Same[Bool, Nat]) -> Empty:\n"
            "    match p:\n        case _:\n            return impossible(p)\n",
            "Identical",
        ),
        (
            "def inside[A: Type, B: Type](p: Same[List[A], List[B]]) -> Same[A, B]:\n"
            "    match p:\n        case Identical():\n            return Identical()\n",
            "cannot decide whether p can be Identical",
        ),
    ],
)
def test_nothing_is_concluded_from_an_equality_of_types(tmp_path, body, message):
    rejects(tmp_path, SAME + body, message)


def test_descent_needs_a_declared_data_type(tmp_path):
    """The loop that univalence turns into a proof of ``Empty``.

    ``Only`` is equivalent to ``Fn[Empty, Only]``.  Matching ``p`` makes ``X``
    the type ``Only``, and then ``f`` looks like a part of ``x``.
    """
    source = SAME + """
class Only(Data):
    pass

@dataclass(frozen=True)
class Wrap(Only):
    inner: Fn[Empty, Only]

def never(X: Type, p: Same[Only, X], x: X, e: Same[Only, Fn[Empty, Only]]) -> Empty:
    match p:
        case Identical():
            match x:
                case Wrap(f):
                    return never(Fn[Empty, Only], e, f, e)
"""
    rejects(tmp_path, source, "not structurally decreasing")


def test_a_family_that_stores_types_cannot_store_itself_as_one(tmp_path):
    rejects(
        tmp_path,
        """
class Code(Data):
    pass

@dataclass(frozen=True)
class MkCode(Code):
    carrier: Type

def self_code() -> Code:
    return MkCode(Code)
""",
        "is required",
    )
