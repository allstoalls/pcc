"""Declarations that occur in themselves, given by one family."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import rules_positive as rules
from pcc.proof.session import CheckError, Session

#: A family under a list, taken to the general family and back.
CLAIMS = """
from dataclasses import dataclass
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Pair, Refl, Tt, Unit, absurd
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type
from pcc.proof.rules_positive import (
    Again, Box, Declared, Everywhere, Contents, Either, Field, Holds, Member, Members, Nested, Plain, Then, With, again_in, again_out,
    both_in, both_out, box, first, induct, make, member_in, member_out, nested_in, nested_out, plain_in, second, then_in, then_out, take,
)


class Rose(Data):
    pass


@dataclass(frozen=True)
class Branch(Rose):
    kids: List[Rose]


type Slot = Or[Unit, Unit]


def list_case(more: Bool) -> Field[Slot]:
    match more:
        case True:
            return With(Again(Inl(Tt())), Again(Inr(Tt())))
        case False:
            return Plain(Unit)


def list_field(j: Unit) -> Field[Slot]:
    return Then(Bool, lambda more: list_case(more))


def rose_field(i: Unit) -> Field[Unit]:
    return Nested(Unit, lambda j: list_field(j), Tt())


type Coded[i: Unit] = Declared[Unit, lambda k: rose_field(k), i]
type Kids[X: Fn[Unit, Type]] = Members[Unit, Unit, lambda j: box(list_field(j)), X, Tt()]


def held(X: Fn[Unit, Type]) -> Fn[Slot, Type]:
    return lambda x: Either(X, lambda k: Members[Unit, Unit, lambda j: box(list_field(j)), X, k], x)


def nil(X: Fn[Unit, Type]) -> Kids[X]:
    return member_in(X, lambda j: box(list_field(j)), Tt(), then_in(
        held(X), Bool,
        lambda more: box(list_case(more)), False, plain_in(
            held(X), Unit, Tt()
        ),
    ))


def cons(X: Fn[Unit, Type], x: X(Tt()), rest: Kids[X]) -> Kids[X]:
    return member_in(X, lambda j: box(list_field(j)), Tt(), then_in(
        held(X), Bool,
        lambda more: box(list_case(more)), True, both_in(
            held(X),
            box(Again(Inl(Tt()))), box(Again(Inr(Tt()))), Pair(Tt(), lambda p: x), Pair(Tt(), lambda p: rest),
        ),
    ))


def coded_list(kids: List[Rose]) -> Kids[lambda i: Coded[i]]:
    match kids:
        case Nil():
            return nil(lambda i: Coded[i])
        case Cons(t, rest):
            return cons(lambda i: Coded[i], coded(t), coded_list(rest))


def coded(t: Rose) -> Coded[Tt()]:
    match t:
        case Branch(kids):
            return make(lambda i: rose_field(i), Tt(), nested_in(lambda i: Coded[i], lambda j: box(list_field(j)), Tt(), coded_list(kids)))


def as_list(k: Unit, m: Members[Unit, Unit, lambda j: box(list_field(j)), lambda i: Rose, k]) -> List[Rose]:
    match k, m:
        case (Tt(), Member(Pair(True, s), own, inner)):
            return Cons(own(Inl(Tt()))(Tt())(Refl()), as_list(Tt(), inner(Inr(Tt()))(Tt())(Refl())))
        case (_, _):
            return Nil()


def shown(x: Coded[Tt()]) -> Rose:
    return induct(lambda i: rose_field(i), lambda i: lambda y: Rose, lambda i: lambda h: lambda each: Branch(as_list(Tt(), nested_out(
        lambda k: Rose, lambda j: box(list_field(j)), Tt(), Pair(first(h), lambda p: each(p))
    ))), Tt(), x)


def it_comes_back() -> Eq[
    shown(coded(Branch(Cons(Branch(Nil()), Cons(Branch(Cons(Branch(Nil()), Nil())), Nil()))))),
    Branch(Cons(Branch(Nil()), Cons(Branch(Cons(Branch(Nil()), Nil())), Nil()))),
]:
    return Refl()
"""


def test_a_nested_declaration_is_an_instance():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_a_field_may_not_take_fields():
    old, new = "    to: Fn[A, Field[I]]", "    to: Fn[Field[I], A]"
    text = Path(rules.__file__).read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(CheckError, match="occurs negatively"):
        Session()._check_source("<mutant>", "mutant", text.replace(old, new))
