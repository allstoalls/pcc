"""A record equals its constructor applied to its fields."""

from __future__ import annotations

import pytest

from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.recheck import Rejected, recheck
from pcc.proof.terms import App, Const, Field, Leaf, NatLit, Pi, Sort, Var
from tests.proof.support import check, rejects

POINT = """
class Point(Data): pass

@dataclass(frozen=True)
class At(Point):
    x: Nat
    y: Nat

def swap(p: Point) -> Point:
    match p:
        case At(x, y):
            return At(y, x)
"""


def exported(session):
    return recheck(certificate_lines(session.kernel)).checker


def test_a_record_is_what_its_fields_say(tmp_path):
    session = check(
        tmp_path,
        POINT
        + """
def whole(p: Point) -> Eq[p, At(p.x, p.y)]:
    return Refl()

def back(p: Point) -> Eq[At(p.x, p.y), p]:
    return Refl()

def twice(p: Point) -> Eq[swap(swap(p)), p]:
    return Refl()

def reads(p: Point) -> Eq[swap(p).x, p.y]:
    return Refl()

def under(f: Fn[Nat, Point]) -> Eq[f, lambda n: At(f(n).x, f(n).y)]:
    return Refl()

def packed(p: And[Nat, Point]) -> Eq[p, Both(p.left, At(p.right.x, p.right.y))]:
    return Refl()
""",
    )
    assert session.kernel.sig.datas["sample.Point"].record
    assert exported(session).families["sample.Point"].record


@pytest.mark.parametrize("claim", [
    "Eq[p, At(p.y, p.x)]",
    "Eq[p, At(p.x, 0)]",
    "Eq[p, At(suc(p.x), p.y)]",
    "Eq[p.x, p.y]",
    "Eq[swap(p), p]",
])
def test_rejects_other_fields(tmp_path, claim):
    rejects(tmp_path, POINT + f"\ndef wrong(p: Point) -> {claim}:\n    return Refl()\n", "is required")


def test_recursion_through_a_field(tmp_path):
    check(
        tmp_path,
        """
class Rose(Data): pass

@dataclass(frozen=True)
class Tip(Rose): pass

@dataclass(frozen=True)
class Fork(Rose):
    both: And[Rose, Rose]

def tips(t: Rose) -> Nat:
    match t:
        case Tip():
            return 1
        case Fork(both):
            return tips(both.left) + tips(both.right)
""",
    )


def test_rejects_recursion_on_a_rebuilt_record(tmp_path):
    rejects(
        tmp_path,
        POINT + "\ndef loop(p: Point) -> Empty:\n    return loop(At(p.x, p.y))\n",
        "not structurally decreasing",
    )


def test_rejects_recursion_on_a_field_of_something_else(tmp_path):
    rejects(
        tmp_path,
        """
class Rose(Data): pass

@dataclass(frozen=True)
class Tip(Rose): pass

@dataclass(frozen=True)
class Fork(Rose):
    both: And[Rose, Rose]

def endless(t: Rose) -> Nat:
    match t:
        case Tip():
            return 1
        case Fork(both):
            return endless(Both(t, both).left)
""",
        "not structurally decreasing",
    )


@pytest.mark.parametrize("source, name", [
    # A value may contain another one.
    ("class R(Data): pass\n\n@dataclass(frozen=True)\nclass C(R):\n    n: Nat\n    r: List[R]\n", "R"),
    # Two constructors.
    ("class R(Data): pass\n\n@dataclass(frozen=True)\nclass C(R):\n    n: Nat\n\n"
     "@dataclass(frozen=True)\nclass D(R):\n    n: Nat\n", "R"),
    # An index.
    ("class R[n: Nat](Data): pass\n\n@dataclass(frozen=True)\nclass C(R[0]):\n    n: Nat\n", "R"),
    # No field.
    ("class R(Data): pass\n\n@dataclass(frozen=True)\nclass C(R): pass\n", "R"),
    # Members of one group.
    ("class R(Data): pass\n\nclass S(Data): pass\n\n@dataclass(frozen=True)\nclass C(R):\n    s: S\n\n"
     "@dataclass(frozen=True)\nclass D(S):\n    r: R\n", "R"),
])
def test_what_is_not_a_record(tmp_path, source, name):
    session = check(tmp_path, source)
    assert not session.kernel.sig.datas[f"sample.{name}"].record
    assert not exported(session).families[f"sample.{name}"].record


def test_an_equation_with_its_own_field_is_not_absurd(tmp_path):
    """``p = At(p.x, p.y)`` holds, so matching on a proof of it may not close the case."""
    rejects(
        tmp_path,
        """
def wrong[A: Type, B: Type](p: And[A, B], e: Eq[p, Both(p.left, p.right)]) -> Empty:
    return impossible(e)
""",
        "it can be Refl",
    )


NAT = Const("Nat")
PAIR = Const("Pair")


def pairs():
    kernel = Kernel()
    kernel.add_data("Nat", 0, Sort(0), [("zero", NAT), ("suc", Pi("n", NAT, NAT))])
    kernel.add_data("Pair", 0, Sort(0), [("pair", Pi("a", NAT, Pi("b", NAT, PAIR)))])
    return kernel


@pytest.mark.parametrize("field, subject, message", [
    (Field("pair", 2), Var(0), "has no field 2"),
    (Field("pair", -1), Var(0), "has no field -1"),
    (Field("suc", 0), NatLit(3), "has no field 0"),
    (Field("missing", 0), Var(0), "has no field 0"),
    (Field("pair", 0), NatLit(3), "is read as a Pair but has type Nat"),
])
def test_the_kernel_refuses_a_field_that_is_not_there(field, subject, message):
    kernel = pairs()
    with pytest.raises(KernelError, match=message):
        kernel.add_function("f", Pi("p", PAIR, NAT), 1, Leaf(App(field, subject)))


def test_the_kernel_accepts_a_field():
    pairs().add_function("f", Pi("p", PAIR, NAT), 1, Leaf(App(Field("pair", 1), Var(0))))


def test_the_kernel_refuses_a_field_by_itself():
    with pytest.raises(KernelError, match="not a core term"):
        pairs().add_function("f", Pi("p", PAIR, NAT), 1, Leaf(Field("pair", 0)))


def test_a_changed_field_is_refused_by_the_second_checker(tmp_path):
    lines = certificate_lines(
        check(tmp_path, POINT + "\ndef first(p: Point) -> Eq[p.x, At(p.x, p.y).x]:\n    return Refl()\n").kernel
    )
    recheck(lines)
    places = [i for i, line in enumerate(lines) if line.startswith("f ")]
    for index in places:
        for bad in ("7", "-1", "x"):
            head = lines[index].rsplit(" ", 1)[0]
            with pytest.raises(Rejected):
                recheck(lines[:index] + [f"{head} {bad}"] + lines[index + 1 :])


def test_a_type_read_from_a_record(tmp_path):
    check(
        tmp_path,
        POINT
        + """
def kind(p: Point) -> Type:
    match p:
        case At(_, _):
            return Nat

def step(p: Point) -> Type:
    match p:
        case At(_, _):
            return Fn[Nat, Nat]

def value(p: Point) -> kind(p):
    return p.x

def used(p: Point, f: step(p), n: kind(p)) -> Nat:
    return f(n)

def split(p: Point, n: kind(p)) -> Nat:
    match n:
        case 0:
            return 1
        case _:
            return 2

def nested(p: Point) -> Eq[swap(swap(p)).x, p.x]:
    return Refl()
""",
    )
