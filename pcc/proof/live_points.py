"""Values with no common point do not need separate registers.

``self_backend_x86_mir.allocate_x86_mir`` walks each block from its end. It
counts the definitions and the clobbering instructions that it meets; each is a
point. A value is held at a point if it is live there or defined there. The
walk keeps for each value the runs of points that hold it, and a register the
points that hold its values, the clobbering ones from the start. A value may
have a register when none of its points is held already. ``_values_apart``
gives the values without a register their homes in the frame in the same way.

``rows_hold`` reads the walk from one value: the rows it is left with hold a
point exactly when the value is live or defined there. ``never_two``: whatever
order the values are taken in, a register holds no point for two of them, and
none at which it is clobbered. An instruction defines its value at a point that
holds all that is live after it, so two values that are live or defined together
have a common point and no common register.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import le_refl, nat_eq_of_eq, nat_eq_true
from pcc.proof.collection import or_right
from pcc.proof.joined_ranges import one_after_another
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, cong, sym, trans
from pcc.proof.range_test import both
from pcc.proof.runtime import Bool, Data, Nat, impossible, linear, rewrite


class Step(Data):
    """What the walk meets, seen from one value."""


@dataclass(frozen=True)
class Needed(Step):
    """The value is live above here."""


@dataclass(frozen=True)
class Left(Step):
    """The value is not live at the end of the next block."""


@dataclass(frozen=True)
class Defined(Step):
    """A point: the instruction that defines the value."""


@dataclass(frozen=True)
class Passed(Step):
    """A point: another definition, or an instruction that clobbers."""


def held(steps: list[Step], live: Bool, now: Nat, point: Nat) -> Bool:
    """Whether the value is live or defined at ``point``; the next one is ``now``."""
    match steps:
        case []:
            return False
        case [Needed(), *rest]:
            return held(rest, True, now, point)
        case [Left(), *rest]:
            return held(rest, False, now, point)
        case [Defined(), *rest]:
            return now == point or held(rest, False, now + 1, point)
        case [Passed(), *rest]:
            return (live and now == point) or held(rest, live, now + 1, point)


def rows(steps: list[Step], live: Bool, begin: Nat, now: Nat) -> list[tuple[Nat, Nat]]:
    """The runs that the walk writes; ``begin`` is where the open one began."""
    match steps:
        case []:
            last: list[tuple[Nat, Nat]] = [(begin, now)]
            return last if live else []
        case [Needed(), *rest]:
            return rows(rest, True, begin if live else now, now)
        case [Left(), *rest]:
            closed: list[tuple[Nat, Nat]] = [(begin, now), *rows(rest, False, begin, now)]
            return closed if live else rows(rest, False, begin, now)
        case [Defined(), *rest]:
            return [(begin if live else now, now + 1), *rows(rest, False, begin, now + 1)]
        case [Passed(), *rest]:
            return rows(rest, live, begin, now + 1)


def within(point: Nat, runs: list[tuple[Nat, Nat]]) -> Bool:
    match runs:
        case []:
            return False
        case [(begin, end), *rest]:
            return (begin <= point and point < end) or within(point, rest)


def no_point(now: Nat, point: Nat) -> Eq[now <= point and point < now, False]:
    match known(now <= point):
        case Inl(yes):
            none: Eq[point < now, False] = linear(yes)
            return rewrite(yes, none)
        case Inr(no):
            return rewrite(no, Refl())


def apart(now: Nat, point: Nat, other: Eq[now == point, False], above: Eq[point < now, False]) -> Eq[now + 1 <= point, True]:
    match known(now + 1 <= point):
        case Inl(yes):
            return yes
        case Inr(no):
            same: Eq[now, point] = linear(no, above)
            both_ways: Eq[True, False] = trans(sym(nat_eq_of_eq(now, point, same)), other)
            return impossible(both_ways)


def not_the_last(now: Nat, point: Nat, other: Eq[now == point, False]) -> Eq[point < now + 1, point < now]:
    match known(point < now):
        case Inl(below):
            more: Eq[point < now + 1, True] = linear(below)
            return trans(more, sym(below))
        case Inr(above):
            less: Eq[point < now + 1, False] = linear(above, apart(now, point, other, above))
            return trans(less, sym(above))


def or_nothing(a: Bool) -> Eq[a or False, a]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def up_to_now(begin: Nat, now: Nat, point: Nat, order: Eq[begin <= now, True]) -> Eq[
    begin <= point and point < now + 1, (begin <= point and point < now) or now == point
]:
    """One point more ends the run behind ``now``."""
    match known(now == point):
        case Inl(here):
            same = nat_eq_true(now, point, here)
            inside: Eq[begin <= point and point < now + 1, True] = both(
                begin <= point, point < now + 1, linear(order, same), linear(same))
            return trans(inside, sym(or_right(begin <= point and point < now, now == point, here)))
        case Inr(other):
            return trans(
                cong(lambda below: begin <= point and below, not_the_last(now, point, other)),
                sym(rewrite(other, or_nothing(begin <= point and point < now))))


def rows_hold(steps: list[Step], live: Bool, begin: Nat, now: Nat, point: Nat, order: Eq[begin <= now, True]) -> Eq[
    within(point, rows(steps, live, begin, now)), (live and (begin <= point and point < now)) or held(steps, live, now, point)
]:
    """The rows hold what the open run held and what is live or defined from here on."""
    later: Eq[begin <= now + 1, True] = linear(order)
    match steps:
        case []:
            match live:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case [Needed(), *rest]:
            match live:
                case True:
                    return rows_hold(rest, True, begin, now, point, order)
                case False:
                    return trans(
                        rows_hold(rest, True, now, now, point, le_refl(now)),
                        cong(lambda before: before or held(rest, True, now, point), no_point(now, point)))
        case [Left(), *rest]:
            shut = rows_hold(rest, False, begin, now, point, order)
            match live:
                case True:
                    return cong(lambda after: (begin <= point and point < now) or after, shut)
                case False:
                    return shut
        case [Defined(), *rest]:
            above = rows_hold(rest, False, begin, now + 1, point, later)
            after = held(rest, False, now + 1, point)
            match live:
                case True:
                    return trans(
                        cong(lambda kept: (begin <= point and point < now + 1) or kept, above),
                        trans(
                            cong(lambda run: run or after, up_to_now(begin, now, point, order)),
                            one_after_another(begin <= point and point < now, now == point, after)))
                case False:
                    alone: Eq[now <= point and point < now + 1, now == point] = trans(
                        up_to_now(now, now, point, le_refl(now)),
                        cong(lambda before: before or now == point, no_point(now, point)))
                    return trans(
                        cong(lambda kept: (now <= point and point < now + 1) or kept, above),
                        cong(lambda run: run or after, alone))
        case [Passed(), *rest]:
            kept = rows_hold(rest, live, begin, now + 1, point, later)
            match live:
                case True:
                    after_it = held(rest, True, now + 1, point)
                    return trans(kept, trans(
                        cong(lambda run: run or after_it, up_to_now(begin, now, point, order)),
                        one_after_another(begin <= point and point < now, now == point, after_it)))
                case False:
                    return kept


def fits(taken: Bool, values: list[Bool]) -> Bool:
    """Whether a register takes these values one after another. Each says if it
    is held at one point, and ``taken`` if the register is taken there already."""
    match values:
        case []:
            return True
        case [here, *rest]:
            return not (taken and here) and fits(taken or here, rest)


def number(taken: Bool, values: list[Bool]) -> Nat:
    match values:
        case []:
            return 1 if taken else 0
        case [here, *rest]:
            return 1 + number(taken, rest) if here else number(taken, rest)


def one_is_that(values: list[Bool]) -> Eq[1 + number(False, values), number(True, values)]:
    """The value that took the point counts as the point being taken."""
    match values:
        case []:
            return Refl()
        case [here, *rest]:
            match here:
                case True:
                    return cong(lambda n: 1 + n, one_is_that(rest))
                case False:
                    return one_is_that(rest)


def never_two(taken: Bool, values: list[Bool], fit: Eq[fits(taken, values), True]) -> Eq[number(taken, values) <= 1, True]:
    """A point of a register belongs to one value, or to none if an
    instruction clobbers the register there."""
    match values:
        case []:
            match taken:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case [here, *rest]:
            match taken, here:
                case (True, True):
                    return impossible(fit)
                case (True, False):
                    return never_two(True, rest, fit)
                case (False, True):
                    return trans(cong(lambda n: n <= 1, one_is_that(rest)), never_two(True, rest, fit))
                case (False, False):
                    return never_two(False, rest, fit)
