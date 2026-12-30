"""Each way to a branch can take the branch itself.

Several ways bring an answer to a block that only branches on it. ``joined``
is what then runs: the block gets the answer of the way that was taken, and
goes on with ``yes`` or with ``no``. ``threaded`` is each way with a branch of
its own. ``same_way_on``: both go on in the same place, whatever the answers
are and whichever way was taken. ``same_value``: a phi behind the branch had
one value for the join, and now has that value for each of the ways, so it
gets the same. ``known``: a way whose answer is a constant needs no branch.

That the block does nothing else and that nobody else reads its answer is what
``pcc/ir/optimization/indexed_joins.py`` asks before.
"""
from __future__ import annotations

from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Nat


def answer_of(way: Nat, answers: list[Bool]) -> Bool:
    """The phi: the answer of the way that was taken."""
    match answers:
        case []:
            return False
        case [first, *others]:
            match way:
                case 0:
                    return first
                case _:
                    return answer_of(way - 1, others)


def branch(answer: Bool, yes: Nat, no: Nat) -> Nat:
    if answer:
        return yes
    return no


def joined(way: Nat, answers: list[Bool], yes: Nat, no: Nat) -> Nat:
    return branch(answer_of(way, answers), yes, no)


def threaded(way: Nat, answers: list[Bool], yes: Nat, no: Nat) -> Nat:
    match answers:
        case []:
            return no
        case [first, *others]:
            match way:
                case 0:
                    return branch(first, yes, no)
                case _:
                    return threaded(way - 1, others, yes, no)


def same_way_on(way: Nat, answers: list[Bool], yes: Nat, no: Nat) -> Eq[threaded(way, answers, yes, no), joined(way, answers, yes, no)]:
    match answers:
        case []:
            return Refl()
        case [first, *others]:
            match way:
                case 0:
                    return Refl()
                case _:
                    return same_way_on(way - 1, others, yes, no)


def brought(way: Nat, ways: list[Nat], value: Nat) -> Nat:
    """The phi behind the branch, with ``value`` for each of the ways."""
    match ways:
        case []:
            return value
        case [_, *others]:
            match way:
                case 0:
                    return value
                case _:
                    return brought(way - 1, others, value)


def same_value(way: Nat, ways: list[Nat], value: Nat) -> Eq[brought(way, ways, value), value]:
    match ways:
        case []:
            return Refl()
        case [_, *others]:
            match way:
                case 0:
                    return Refl()
                case _:
                    return same_value(way - 1, others, value)


def known(yes: Nat, no: Nat, answer: Bool, settled: Eq[answer, True]) -> Eq[branch(answer, yes, no), yes]:
    match settled:
        case Refl():
            return Refl()


def known_not(yes: Nat, no: Nat, answer: Bool, settled: Eq[answer, False]) -> Eq[branch(answer, yes, no), no]:
    match settled:
        case Refl():
            return Refl()
