"""The automatic collections go through three generations, as those of CPython do.

``as_cpython``: the generation that is due is the one that CPython's
``gc_select_generation`` picks for the same counts. ``never_less``: what the
runtime takes for CPython's count of the new old objects does not fall below
zero, and after a big drop it grows again with the first ones that come, from
``counted_from_there``. ``soon``: a young
collection runs alone only while no more than ``threshold1`` ran before it.

``looked_at_again``: what a young collection keeps is young once more in the
next middle collection, however many young ones run before that, unless it
died or was untracked, so a cycle that dies after its first collection waits
for no full one. ``only_what_lives``: a remembered address where no tracked
object lives any more is not touched. ``one_node``: a running full collection,
whose nodes stand in the index, meets no remembered object, so none would need
a second node or stays young without one.

Which objects a collection looks at does not decide what it frees: any
selection is safe (``candidate_revalidation.py``, ``handover.py``).

``generations_source.py`` has the decision and what each step does to the list
of the remembered addresses. That the world is stopped for each step is a
premise.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.generations_source import Begin, Finish, Middle, Step, Young, based, due, noted, pended, rejoined, running
from pcc.proof.lists import append
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, subst, sym
from pcc.proof.runtime import Bool, Fn, Int, Nat, impossible, linear, rewrite


def selected(count1: Int, count2: Int, pending: Int, quarter_of_total: Int, threshold1: Int, threshold2: Int) -> Nat:
    """``gc_select_generation`` of CPython: from the oldest generation down,
    the first whose count is over its threshold, but the oldest only if what
    has come to it is a quarter of what the last full collection left."""
    return 2 if threshold2 < count2 and not (pending < quarter_of_total) else (1 if threshold1 < count1 else 0)


def member(x: Nat, places: list[Nat]) -> Bool:
    match places:
        case []:
            return False
        case [place, *rest]:
            return x == place or member(x, rest)


def turned(a: Int, b: Int) -> Eq[b <= a, not (a < b)]:
    match known(a < b):
        case Inl(less):
            return rewrite(less, linear(less))
        case Inr(other):
            return rewrite(other, linear(other))


def as_cpython(young_runs: Int, middle_runs: Int, pending: Int, quarter: Int, threshold1: Int, threshold2: Int) -> Eq[
        due(young_runs, middle_runs, pending, quarter, threshold1, threshold2),
        selected(young_runs, middle_runs, pending, quarter, threshold1, threshold2)]:
    return rewrite(turned(pending, quarter), Refl())


def never_less(base: Int, tracked: Int) -> Eq[0 <= pended(base, tracked), True]:
    match known(tracked < base):
        case Inl(less):
            return rewrite(less, Refl())
        case Inr(other):
            return rewrite(other, linear(other))


def counted_from_there(base: Int, dropped: Int, later: Int, less: Eq[dropped < base, True], more: Eq[dropped <= later, True]) -> Eq[
        pended(based(base, dropped), later), later - dropped]:
    """After a drop to ``dropped`` objects a later population counts from there."""
    match known(later < dropped):
        case Inl(under):
            return absurd(linear(under, more))
        case Inr(other):
            return rewrite(less, rewrite(other, Refl()))


def neither(full: Bool, middle: Bool, alone: Eq[2 if full else (1 if middle else 0), 0]) -> Eq[middle, False]:
    match full:
        case True:
            return absurd(linear(alone))
        case False:
            match middle:
                case True:
                    return absurd(linear(alone))
                case False:
                    return Refl()


def soon(young_runs: Int, middle_runs: Int, pending: Int, quarter: Int, threshold1: Int, threshold2: Int,
         alone: Eq[due(young_runs, middle_runs, pending, quarter, threshold1, threshold2), 0]) -> Eq[threshold1 < young_runs, False]:
    return neither(threshold2 < middle_runs and quarter <= pending, threshold1 < young_runs, alone)


def in_first(x: Nat, places: list[Nat], more: list[Nat], there: Eq[member(x, places), True]) -> Eq[member(x, append(places, more)), True]:
    match places:
        case []:
            return impossible(there)
        case [place, *rest]:
            match known(x == place):
                case Inl(yes):
                    return rewrite(yes, Refl())
                case Inr(no):
                    return rewrite(no, in_first(x, rest, more, subst(lambda b: Eq[b or member(x, rest), True], no, there)))


def in_second(x: Nat, places: list[Nat], more: list[Nat], there: Eq[member(x, more), True]) -> Eq[member(x, append(places, more)), True]:
    match places:
        case []:
            return there
        case [place, *rest]:
            match known(x == place):
                case Inl(yes):
                    return rewrite(yes, Refl())
                case Inr(no):
                    return rewrite(no, in_second(x, rest, more, there))


def after_young(runs: list[list[Nat]], middle: list[Nat]) -> list[Nat]:
    """What is remembered after young collections that kept these."""
    match runs:
        case []:
            return middle
        case [kept, *later]:
            return after_young(later, noted(False, middle, Young(kept)))


def still_there(x: Nat, runs: list[list[Nat]], middle: list[Nat], there: Eq[member(x, middle), True]) -> Eq[member(x, after_young(runs, middle)), True]:
    match runs:
        case []:
            return there
        case [kept, *later]:
            return still_there(x, later, append(kept, middle), in_second(x, kept, middle, there))


def it_joins(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], x: Nat, middle: list[Nat],
             there: Eq[member(x, middle), True], lives: Eq[(cell(x) or large(x)) and tracked(x), True]) -> Eq[
        member(x, rejoined(cell, large, tracked, middle)), True]:
    match middle:
        case []:
            return impossible(there)
        case [address, *rest]:
            match known(x == address):
                case Inl(yes):
                    same: Eq[x, address] = nat_eq_true(x, address, yes)
                    its: Eq[(cell(address) or large(address)) and tracked(address), True] = subst(
                        lambda a: Eq[(cell(a) or large(a)) and tracked(a), True], same, lives)
                    return rewrite(its, rewrite(yes, Refl()))
                case Inr(no):
                    later = it_joins(cell, large, tracked, x, rest, subst(lambda b: Eq[b or member(x, rest), True], no, there), lives)
                    match known((cell(address) or large(address)) and tracked(address)):
                        case Inl(also):
                            return rewrite(also, rewrite(no, later))
                        case Inr(gone):
                            return rewrite(gone, later)


def looked_at_again(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], x: Nat, kept: list[Nat], middle: list[Nat],
                    later: list[list[Nat]], there: Eq[member(x, kept), True], lives: Eq[(cell(x) or large(x)) and tracked(x), True]) -> Eq[
        member(x, rejoined(cell, large, tracked, after_young(later, noted(False, middle, Young(kept))))), True]:
    """What a young collection kept is young once more in the next middle collection."""
    return it_joins(cell, large, tracked, x, after_young(later, append(kept, middle)),
                    still_there(x, later, append(kept, middle), in_first(x, kept, middle, there)), lives)


def rejoins(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], address: Nat, rest: list[Nat], yes: Bool) -> list[Nat]:
    return [address, *rejoined(cell, large, tracked, rest)] if yes else rejoined(cell, large, tracked, rest)


def only_what_lives(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], x: Nat, middle: list[Nat],
                    joins: Eq[member(x, rejoined(cell, large, tracked, middle)), True]) -> Eq[(cell(x) or large(x)) and tracked(x), True]:
    """An address that joins is that of a tracked object that lives."""
    match middle:
        case []:
            return impossible(joins)
        case [address, *rest]:
            match known((cell(address) or large(address)) and tracked(address)):
                case Inr(gone):
                    return only_what_lives(cell, large, tracked, x, rest, subst(lambda b: Eq[member(x, rejoins(cell, large, tracked, address, rest, b)), True], gone, joins))
                case Inl(also):
                    match known(x == address):
                        case Inl(yes):
                            return subst(lambda a: Eq[(cell(a) or large(a)) and tracked(a), True], sym(nat_eq_true(x, address, yes)), also)
                        case Inr(no):
                            return only_what_lives(
                                cell, large, tracked, x, rest, subst(
                                    lambda b: Eq[b or member(x, rejoined(cell, large, tracked, rest)), True], no,
                                    subst(lambda b: Eq[member(x, rejoins(cell, large, tracked, address, rest, b)), True], also, joins)))


def one_node(full: Bool, middle: list[Nat], step: Step, before: Eq[middle if full else [], []]) -> Eq[
        noted(full, middle, step) if running(full, step) else [], []]:
    """A full collection that has nodes finds no address remembered."""
    match step:
        case Young(kept):
            match full:
                case True:
                    return before
                case False:
                    return Refl()
        case Middle():
            match full:
                case True:
                    return before
                case False:
                    return Refl()
        case Begin():
            return Refl()
        case Finish():
            return Refl()
