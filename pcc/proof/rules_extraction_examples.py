"""Closed computations from raw declarations, including the earlier family's permission."""
from __future__ import annotations

from pcc.proof.prelude import Cons, Eq, Just, Nil, Refl
from pcc.proof.rules_extraction import answer, extract
from pcc.proof.rules_mutual import Build, Family, Group, Mutual
from pcc.proof.rules_terms import App, Lam, Num, Prod, Sort, Succ, Var, Zero


ROLL: Group = Mutual(Nil(), Cons(Family(Cons(Num(), Nil()), 0), Nil()),
                     Cons(Build(0, Cons(App(Var(0), Zero()), Nil()), App(Var(1), Zero())), Nil()))
BAD: Group = Mutual(Nil(), Cons(Family(Cons(Sort(0), Nil()), 1), Cons(Family(Nil(), 0), Nil())),
                    Cons(Build(0, Nil(), App(Var(0), Var(1))), Nil()))


def indexed() -> Eq[answer(Nil(), ROLL, extract(2, 1, Nil(), ROLL)), Just(True)]:
    return Refl()


def sibling() -> Eq[answer(Nil(), BAD, extract(2, 1, Nil(), BAD)), Just(False)]:
    return Refl()


FAM: Group = Mutual(Cons(Prod(Num(), Sort(0)), Nil()), Cons(Family(Nil(), 0), Nil()),
                    Cons(Build(0, Cons(App(Var(0), Zero()), Nil()), App(Var(2), Var(1))), Nil()))
TREE: Group = Mutual(Nil(), Cons(Family(Nil(), 0), Nil()),
                     Cons(Build(0, Cons(App(Var(1), Lam(Num(), Var(1))), Nil()), Var(1)), Nil()))
NEG: Group = Mutual(Nil(), Cons(Family(Nil(), 0), Nil()),
                    Cons(Build(0, Cons(App(Var(1), Lam(Num(), Prod(Var(1), Num()))), Nil()), Var(1)), Nil()))


def positive_slot() -> Eq[answer(Cons(FAM, Nil()), TREE, extract(3, 1, Cons(FAM, Nil()), TREE)), Just(True)]:
    return Refl()


def negative_body() -> Eq[answer(Cons(FAM, Nil()), NEG, extract(3, 1, Cons(FAM, Nil()), NEG)), Just(False)]:
    return Refl()


INDEXED: Group = Mutual(
    Nil(), Cons(Family(Cons(Num(), Nil()), 0), Cons(Family(Cons(Num(), Nil()), 0), Nil())),
    Cons(Build(0, Nil(), App(Var(0), Zero())),
         Cons(Build(0, Cons(Num(), Cons(App(Var(2), Var(0)), Nil())), App(Var(2), Succ(Var(1)))),
              Cons(Build(1, Cons(Num(), Cons(App(Var(1), Var(0)), Nil())), App(Var(3), Succ(Var(1)))), Nil()))),
)


def mutual() -> Eq[answer(Nil(), INDEXED, extract(2, 1, Nil(), INDEXED)), Just(True)]:
    return Refl()
