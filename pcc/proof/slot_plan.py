"""The optimizer's check of a promotion is enough.

``mem2reg.plan_slot_values`` decides which slots of a function become
registers, and checks the plan before it gives it out. ``slot_check.py`` has
that check. Here a function is its blocks, and ``same_function`` says: if
the check accepts the plan of every slot, the function without the slots comes
to the same places and reads the same values there, whatever its other
instructions do (``slot_values.py``).

What else it rests on is in ``Input``: that the function was in SSA form, that
the names of the new PHIs were not in use, and that the lists of blocks are
those of the function. That an instruction which mentions a slot in any other
way than to load or store it keeps the slot in memory, and that the names are
then replaced in every instruction, is how the two programs are made, and is
read and not proved.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, bor_left, bor_right, both, nat_eq_of_eq, nat_eq_refl, nat_eq_true, not_false, not_true
from pcc.proof.collection import clash, or_cases, or_left, or_right
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Empty, Eq, Inl, Inr, Or, Refl, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, rewrite
from pcc.proof.slot_check import (
    Access, Answer, Asked, Ended, Ends, Going, Join, Joins, More, Reads, Refused, Stops, Wanted, Wants, Writes, Wrong, accessed, ask, asks,
    closed, enter, entered, go_on, holds, join_on, joined, known_at, looped, none_of, resolved, rounds,
)
from pcc.proof.slot_values import (
    Code, Fits, FitsIt, Has, Held, Item, Joins as JoinsAt, JoinsIt, Known, Load, Never, Nothing, Plan, Planned, Program, Step, Store, Takes, TakesIt,
    after_it, among, before_it, left, over, reads, same_name, same_program, same_way, some, steps, walk, way_with, way_without, writes, wrote,
)


def says(held: Held, value: Nat) -> Bool:
    match held:
        case Nothing():
            return False
        case Has(name):
            return name == value


def says_it(held: Held, value: Nat, yes: Eq[says(held, value), True]) -> Eq[held, Has(value)]:
    match held:
        case Nothing():
            return impossible(yes)
        case Has(name):
            return cong(lambda k: Has(k), nat_eq_true(name, value, yes))


def it_says(held: Held, value: Nat, is_it: Eq[held, Has(value)]) -> Eq[says(held, value), True]:
    return rewrite(is_it, nat_eq_refl(value))


def wanted(block: Nat, value: Nat, starts: list[Wanted]) -> Bool:
    """Whether somebody asks that the slot holds the value on entry to the block."""
    match starts:
        case []:
            return False
        case [Wants(other, asked), *rest]:
            return other == block and asked == value or wanted(block, value, rest)


# -- the accesses of one block --------------------------------------------------------

def accesses(items: list[Item], slot: Nat, replacement: Fn[Nat, Nat]) -> list[Access]:
    """The loads and stores of one slot."""
    match items:
        case []:
            return []
        case [Step(_, _), *rest]:
            return accesses(rest, slot, replacement)
        case [Store(stored, value), *rest]:
            return [Writes(value), *accesses(rest, slot, replacement)] if stored == slot else accesses(rest, slot, replacement)
        case [Load(loaded, name), *rest]:
            return [Reads(replacement(name)), *accesses(rest, slot, replacement)] if loaded == slot else accesses(rest, slot, replacement)


def no_join(slot: Nat) -> Held:
    return Nothing()


def held_after(items: list[Item], slot: Nat, held: Held) -> Held:
    """What the slot holds after the instructions, if it held ``held`` before them."""
    match items:
        case []:
            return held
        case [item, *rest]:
            return held_after(rest, slot, left(item, lambda s: Nothing(), held, slot))


def Expected(expects: list[Nat], start: Held) -> Type:
    """The slot holds on entry what the loads of the block expect there."""
    return Pi[Nat, lambda v: Fn[Eq[among(v, expects), True], Eq[start, Has(v)]]]


def wrong_ends(last: Held, all_expects: list[Nat], is_it: Eq[Wrong(), Ended(last, all_expects)]) -> Empty:
    return impossible(is_it)


def same_expects(end: Held, expects: list[Nat], last: Held, all_expects: list[Nat], v: Nat,
                 is_it: Eq[Ended(end, expects), Ended(last, all_expects)], here: Eq[among(v, expects), True]) -> Eq[among(v, all_expects), True]:
    match is_it:
        case Refl():
            return here


def still_expected(accesses_left: list[Access], end: Held, expects: list[Nat], last: Held, all_expects: list[Nat], v: Nat,
                   is_it: Eq[accessed(accesses_left, end, expects), Ended(last, all_expects)], here: Eq[among(v, expects), True]) -> Eq[
        among(v, all_expects), True]:
    match accesses_left:
        case []:
            return same_expects(end, expects, last, all_expects, v, is_it, here)
        case [Writes(value), *rest]:
            return still_expected(rest, Has(value), expects, last, all_expects, v, is_it, here)
        case [Reads(value), *rest]:
            match end:
                case Nothing():
                    return still_expected(rest, Has(value), [value, *expects], last, all_expects, v, is_it,
                                          or_right(value == v, among(v, expects), here))
                case Has(had):
                    match known(had == value):
                        case Inl(same):
                            goes: Eq[accessed(rest, Has(had), expects), Ended(last, all_expects)] = subst(
                                lambda b: Eq[accessed(rest, Has(had), expects) if b else Wrong(), Ended(last, all_expects)], same, is_it)
                            return still_expected(rest, Has(had), expects, last, all_expects, v, goes, here)
                        case Inr(other):
                            return absurd(wrong_ends(last, all_expects, subst(
                                lambda b: Eq[accessed(rest, Has(had), expects) if b else Wrong(), Ended(last, all_expects)], other, is_it)))


class Stepped[item: Item, rest: list[Item], slot: Nat, replacement: Fn[Nat, Nat], end: Held, start: Held, last: Held, all_expects: list[Nat]](Data):
    """The check goes on behind an instruction with what the slot then holds."""


@dataclass(frozen=True)
class SteppedTo[item: Item, rest: list[Item], slot: Nat, replacement: Fn[Nat, Nat], end: Held, start: Held, last: Held, all_expects: list[Nat]](
        Stepped[item, rest, slot, replacement, end, start, last, all_expects]):
    then: Held
    expects: list[Nat]
    goes: Eq[accessed(accesses(rest, slot, replacement), then, expects), Ended(last, all_expects)]
    same: Eq[left(item, no_join, over(end, start), slot), over(then, start)]


def over_has(value: Nat, start: Held) -> Eq[over(Has(value), start), Has(value)]:
    return Refl()


def read_step(value: Nat, rest: list[Access], end: Held, expects: list[Nat], start: Held, last: Held, all_expects: list[Nat],
              is_it: Eq[accessed([Reads(value), *rest], end, expects), Ended(last, all_expects)], expected: Expected(all_expects, start)) -> Eq[
        over(end, start), Has(value)]:
    """The value that the plan puts in place of a load is the one that the slot holds there."""
    match end:
        case Nothing():
            return expected(value)(still_expected(rest, Has(value), [value, *expects], last, all_expects, value, is_it,
                                                  or_left(value == value, among(value, expects), nat_eq_refl(value))))
        case Has(had):
            match known(had == value):
                case Inl(same):
                    return cong(lambda k: Has(k), nat_eq_true(had, value, same))
                case Inr(other):
                    return absurd(wrong_ends(last, all_expects, subst(
                        lambda b: Eq[accessed(rest, Has(had), expects) if b else Wrong(), Ended(last, all_expects)], other, is_it)))


def expects_then(value: Nat, end: Held, expects: list[Nat]) -> list[Nat]:
    match end:
        case Nothing():
            return [value, *expects]
        case Has(_):
            return expects


def read_goes(value: Nat, rest: list[Access], end: Held, expects: list[Nat], last: Held, all_expects: list[Nat],
              is_it: Eq[accessed([Reads(value), *rest], end, expects), Ended(last, all_expects)]) -> Eq[
        accessed(rest, Has(value), expects_then(value, end, expects)), Ended(last, all_expects)]:
    match end:
        case Nothing():
            return is_it
        case Has(had):
            match known(had == value):
                case Inl(same):
                    goes: Eq[accessed(rest, Has(had), expects), Ended(last, all_expects)] = subst(
                        lambda b: Eq[accessed(rest, Has(had), expects) if b else Wrong(), Ended(last, all_expects)], same, is_it)
                    return subst(lambda k: Eq[accessed(rest, Has(k), expects), Ended(last, all_expects)], nat_eq_true(had, value, same), goes)
                case Inr(other):
                    return absurd(wrong_ends(last, all_expects, subst(
                        lambda b: Eq[accessed(rest, Has(had), expects) if b else Wrong(), Ended(last, all_expects)], other, is_it)))


def stepped(item: Item, rest: list[Item], slot: Nat, replacement: Fn[Nat, Nat], end: Held, expects: list[Nat], start: Held, last: Held,
            all_expects: list[Nat], is_it: Eq[accessed(accesses([item, *rest], slot, replacement), end, expects), Ended(last, all_expects)],
            expected: Expected(all_expects, start)) -> Stepped[item, rest, slot, replacement, end, start, last, all_expects]:
    match item:
        case Step(_, _):
            return SteppedTo(end, expects, is_it, Refl())
        case Store(stored, value):
            match known(stored == slot):
                case Inl(this):
                    goes: Eq[accessed([Writes(value), *accesses(rest, slot, replacement)], end, expects), Ended(last, all_expects)] = subst(
                        lambda b: Eq[accessed([Writes(value), *accesses(rest, slot, replacement)] if b else accesses(rest, slot, replacement), end, expects),
                                     Ended(last, all_expects)], this, is_it)
                    return SteppedTo(Has(value), expects, goes, rewrite(this, Refl()))
                case Inr(other):
                    passes: Eq[accessed(accesses(rest, slot, replacement), end, expects), Ended(last, all_expects)] = subst(
                        lambda b: Eq[accessed([Writes(value), *accesses(rest, slot, replacement)] if b else accesses(rest, slot, replacement), end, expects),
                                     Ended(last, all_expects)], other, is_it)
                    return SteppedTo(end, expects, passes, rewrite(other, Refl()))
        case Load(loaded, name):
            more = accesses(rest, slot, replacement)
            value = replacement(name)
            match known(loaded == slot):
                case Inl(this):
                    reads: Eq[accessed([Reads(value), *more], end, expects), Ended(last, all_expects)] = subst(
                        lambda b: Eq[accessed([Reads(value), *more] if b else more, end, expects), Ended(last, all_expects)], this, is_it)
                    return SteppedTo(Has(value), expects_then(value, end, expects), read_goes(value, more, end, expects, last, all_expects, reads),
                                     read_step(value, more, end, expects, start, last, all_expects, reads, expected))
                case Inr(other):
                    goes_on: Eq[accessed(more, end, expects), Ended(last, all_expects)] = subst(
                        lambda b: Eq[accessed([Reads(value), *more] if b else more, end, expects), Ended(last, all_expects)], other, is_it)
                    return SteppedTo(end, expects, goes_on, Refl())


def same_last(end: Held, expects: list[Nat], last: Held, all_expects: list[Nat], start: Held,
              is_it: Eq[Ended(end, expects), Ended(last, all_expects)]) -> Eq[over(end, start), over(last, start)]:
    match is_it:
        case Refl():
            return Refl()


def end_is(items: list[Item], slot: Nat, replacement: Fn[Nat, Nat], end: Held, expects: list[Nat], start: Held, last: Held,
           all_expects: list[Nat], is_it: Eq[accessed(accesses(items, slot, replacement), end, expects), Ended(last, all_expects)],
           expected: Expected(all_expects, start)) -> Eq[held_after(items, slot, over(end, start)), over(last, start)]:
    """What the check takes for the end of a block is what the slot holds there."""
    match items:
        case []:
            return same_last(end, expects, last, all_expects, start, is_it)
        case [item, *rest]:
            match stepped(item, rest, slot, replacement, end, expects, start, last, all_expects, is_it, expected):
                case SteppedTo(then, more, goes, same):
                    return rewrite(same, end_is(rest, slot, replacement, then, more, start, last, all_expects, goes, expected))


def nth(items: list[Item], i: Nat) -> Item:
    match items:
        case []:
            return Step([], lambda name: False)
        case [item, *rest]:
            match i:
                case 0:
                    return item
                case _:
                    return nth(rest, i - 1)


def up_to(items: list[Item], i: Nat) -> list[Item]:
    """The instructions before the one at ``i``."""
    match items:
        case []:
            return []
        case [item, *rest]:
            match i:
                case 0:
                    return []
                case _:
                    return [item, *up_to(rest, i - 1)]


def first_load(item: Item, rest: list[Item], slot: Nat, replacement: Fn[Nat, Nat], end: Held, expects: list[Nat], start: Held, last: Held,
               all_expects: list[Nat], is_it: Eq[accessed(accesses([item, *rest], slot, replacement), end, expects), Ended(last, all_expects)],
               expected: Expected(all_expects, start), name: Nat, here: Eq[item, Load(slot, name)]) -> Eq[over(end, start), Has(replacement(name))]:
    more = accesses(rest, slot, replacement)
    this: Eq[accessed(accesses([Load(slot, name), *rest], slot, replacement), end, expects), Ended(last, all_expects)] = subst(
        lambda it: Eq[accessed(accesses([it, *rest], slot, replacement), end, expects), Ended(last, all_expects)], here, is_it)
    reads: Eq[accessed([Reads(replacement(name)), *more], end, expects), Ended(last, all_expects)] = subst(
        lambda b: Eq[accessed([Reads(replacement(name)), *more] if b else more, end, expects), Ended(last, all_expects)], nat_eq_refl(slot), this)
    return read_step(replacement(name), more, end, expects, start, last, all_expects, reads, expected)


def load_is(items: list[Item], slot: Nat, replacement: Fn[Nat, Nat], end: Held, expects: list[Nat], start: Held, last: Held,
            all_expects: list[Nat], is_it: Eq[accessed(accesses(items, slot, replacement), end, expects), Ended(last, all_expects)],
            expected: Expected(all_expects, start), i: Nat, name: Nat, here: Eq[nth(items, i), Load(slot, name)]) -> Eq[
        held_after(up_to(items, i), slot, over(end, start)), Has(replacement(name))]:
    """At a load the slot holds what the plan puts in place of it."""
    match items:
        case []:
            return impossible(here)
        case [item, *rest]:
            match i:
                case 0:
                    return first_load(item, rest, slot, replacement, end, expects, start, last, all_expects, is_it, expected, name, here)
                case _:
                    match stepped(item, rest, slot, replacement, end, expects, start, last, all_expects, is_it, expected):
                        case SteppedTo(then, more, goes, same):
                            return rewrite(same, load_is(rest, slot, replacement, then, more, start, last, all_expects, goes, expected, i - 1, name, here))


# -- what the check asks for ----------------------------------------------------------

class World(Data):
    """What the check knows of the function and of one slot."""


@dataclass(frozen=True)
class Knows(World):
    ends: Fn[Nat, Held]
    befores: Fn[Nat, list[Nat]]
    reachable: Fn[Nat, Bool]
    apart: Fn[Nat, Bool]
    entry: Nat
    unwritten: Nat


def Leaves(w: World, entering: Fn[Nat, Held], before: Nat, value: Nat) -> Type:
    """A block that the function comes to leaves the value in the slot."""
    return Fn[Eq[w.reachable(before), True], Or[
        Eq[w.ends(before), Has(value)], And[Eq[w.ends(before), Nothing()], Eq[says(entering(before), value), True]]]]


def Asks(w: World, before: Nat, value: Nat, starts: list[Wanted]) -> Type:
    return Fn[Eq[w.reachable(before), True], Or[
        Eq[w.ends(before), Has(value)], And[Eq[w.ends(before), Nothing()], Eq[wanted(before, value, starts), True]]]]


def same_more(a: list[Wanted], b: list[Wanted], is_it: Eq[More(a), More(b)]) -> Eq[a, b]:
    match is_it:
        case Refl():
            return Refl()


def not_more(b: list[Wanted], is_it: Eq[Stops(), More(b)]) -> Empty:
    return impossible(is_it)


def left_it(w: World, value: Fn[Nat, Nat], before: Nat, rest: list[Nat], starts: list[Wanted], more: list[Wanted], had: Nat,
            at: Eq[w.ends(before), Has(had)], is_it: Eq[asks(w.ends, w.reachable, value, [before, *rest], starts), More(more)]) -> And[
        Eq[had, value(before)], Eq[asks(w.ends, w.reachable, value, rest, starts), More(more)]]:
    open_it: Eq[ask(w.ends, w.reachable, value, before, rest, starts, Has(had)), More(more)] = subst(
        lambda end: Eq[ask(w.ends, w.reachable, value, before, rest, starts, end), More(more)], at, is_it)
    match known(had == value(before)):
        case Inl(same):
            return Both(nat_eq_true(had, value(before), same), subst(
                lambda b: Eq[asks(w.ends, w.reachable, value, rest, starts) if b else Stops(), More(more)], same, open_it))
        case Inr(other):
            return absurd(not_more(more, subst(
                lambda b: Eq[asks(w.ends, w.reachable, value, rest, starts) if b else Stops(), More(more)], other, open_it)))


def asked_it(w: World, value: Fn[Nat, Nat], before: Nat, rest: list[Nat], starts: list[Wanted], more: list[Wanted],
             at: Eq[w.ends(before), Nothing()], is_it: Eq[asks(w.ends, w.reachable, value, [before, *rest], starts), More(more)]) -> Eq[
        asks(w.ends, w.reachable, value, rest, [Wants(before, value(before)), *starts] if w.reachable(before) else starts), More(more)]:
    return subst(lambda end: Eq[ask(w.ends, w.reachable, value, before, rest, starts, end), More(more)], at, is_it)


def keeps_asking(w: World, value: Fn[Nat, Nat], befores: list[Nat], starts: list[Wanted], more: list[Wanted],
                 is_it: Eq[asks(w.ends, w.reachable, value, befores, starts), More(more)], b: Nat, v: Nat,
                 here: Eq[wanted(b, v, starts), True]) -> Eq[wanted(b, v, more), True]:
    match befores:
        case []:
            return subst(lambda s: Eq[wanted(b, v, s), True], same_more(starts, more, is_it), here)
        case [before, *rest]:
            return keeps_on(w, value, before, rest, starts, more, w.ends(before), Refl(), is_it, b, v, here)


def keeps_on(w: World, value: Fn[Nat, Nat], before: Nat, rest: list[Nat], starts: list[Wanted], more: list[Wanted], end: Held,
             at: Eq[w.ends(before), end], is_it: Eq[asks(w.ends, w.reachable, value, [before, *rest], starts), More(more)], b: Nat, v: Nat,
             here: Eq[wanted(b, v, starts), True]) -> Eq[wanted(b, v, more), True]:
    match end:
        case Has(had):
            return keeps_asking(w, value, rest, starts, more, left_it(w, value, before, rest, starts, more, had, at, is_it).right, b, v, here)
        case Nothing():
            asked = asked_it(w, value, before, rest, starts, more, at, is_it)
            match known(w.reachable(before)):
                case Inl(comes):
                    goes: Eq[asks(w.ends, w.reachable, value, rest, [Wants(before, value(before)), *starts]), More(more)] = subst(
                        lambda r: Eq[asks(w.ends, w.reachable, value, rest, [Wants(before, value(before)), *starts] if r else starts), More(more)], comes, asked)
                    return keeps_asking(w, value, rest, [Wants(before, value(before)), *starts], more, goes, b, v,
                                        or_right(before == b and value(before) == v, wanted(b, v, starts), here))
                case Inr(never):
                    passes: Eq[asks(w.ends, w.reachable, value, rest, starts), More(more)] = subst(
                        lambda r: Eq[asks(w.ends, w.reachable, value, rest, [Wants(before, value(before)), *starts] if r else starts), More(more)], never, asked)
                    return keeps_asking(w, value, rest, starts, more, passes, b, v, here)


def asked_now(w: World, value: Fn[Nat, Nat], before: Nat, rest: list[Nat], starts: list[Wanted], more: list[Wanted],
              comes: Eq[w.reachable(before), True],
              asked: Eq[asks(w.ends, w.reachable, value, rest, [Wants(before, value(before)), *starts] if w.reachable(before) else starts), More(more)]) -> Eq[
        wanted(before, value(before), more), True]:
    goes: Eq[asks(w.ends, w.reachable, value, rest, [Wants(before, value(before)), *starts]), More(more)] = subst(
        lambda r: Eq[asks(w.ends, w.reachable, value, rest, [Wants(before, value(before)), *starts] if r else starts), More(more)], comes, asked)
    return keeps_asking(w, value, rest, [Wants(before, value(before)), *starts], more, goes, before, value(before),
                        or_left(before == before and value(before) == value(before), wanted(before, value(before), starts),
                                both(nat_eq_refl(before), nat_eq_refl(value(before)))))


def each_asked(w: World, value: Fn[Nat, Nat], befores: list[Nat], starts: list[Wanted], more: list[Wanted],
               is_it: Eq[asks(w.ends, w.reachable, value, befores, starts), More(more)], p: Nat, here: Eq[among(p, befores), True]) -> Asks(
        w, p, value(p), more):
    """Every block before leaves the value, or is asked for it."""
    match befores:
        case []:
            return impossible(here)
        case [before, *rest]:
            return each_on(w, value, before, rest, starts, more, w.ends(before), Refl(), is_it, p, here)


def each_on(w: World, value: Fn[Nat, Nat], before: Nat, rest: list[Nat], starts: list[Wanted], more: list[Wanted], end: Held,
            at: Eq[w.ends(before), end], is_it: Eq[asks(w.ends, w.reachable, value, [before, *rest], starts), More(more)], p: Nat,
            here: Eq[among(p, [before, *rest]), True]) -> Asks(w, p, value(p), more):
    match end:
        case Has(had):
            goes = left_it(w, value, before, rest, starts, more, had, at, is_it)
            match or_cases(before == p, among(p, rest), here):
                case Inl(this):
                    return subst(lambda k: Asks(w, k, value(k), more), nat_eq_true(before, p, this), lambda comes: Inl(
                        trans(at, cong(lambda k: Has(k), goes.left))))
                case Inr(later):
                    return each_asked(w, value, rest, starts, more, goes.right, p, later)
        case Nothing():
            asked = asked_it(w, value, before, rest, starts, more, at, is_it)
            match or_cases(before == p, among(p, rest), here):
                case Inr(later):
                    return each_asked(w, value, rest, [Wants(before, value(before)), *starts] if w.reachable(before) else starts, more, asked, p, later)
                case Inl(this):
                    return subst(lambda k: Asks(w, k, value(k), more), nat_eq_true(before, p, this), lambda comes: Inr(Both(
                        at, asked_now(w, value, before, rest, starts, more, comes, asked))))


# -- the loop ------------------------------------------------------------------------

def run(w: World, fuel: Nat, entering: Fn[Nat, Held], starts: list[Wanted]) -> Answer:
    return rounds(fuel, w.ends, w.befores, w.reachable, w.apart, w.entry, w.unwritten, entering, starts)


def not_going(final: Fn[Nat, Held], left_over: list[Wanted], is_it: Eq[Refused(), Going(final, left_over)]) -> Empty:
    return impossible(is_it)


def barred(w: World, block: Nat, value: Nat) -> Bool:
    return w.apart(block) or block == w.entry and (not value == w.unwritten)


class Turn[w: World, fuel: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted]](Data):
    """What one accepted round of the loop did."""


@dataclass(frozen=True)
class Had[w: World, fuel: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted]](
        Turn[w, fuel, entering, block, value, rest, final, left_over]):
    """The block was entered with this value before."""
    known_before: Eq[says(entering(block), value), True]
    goes: Eq[run(w, fuel, entering, rest), Going(final, left_over)]


@dataclass(frozen=True)
class New[w: World, fuel: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted]](
        Turn[w, fuel, entering, block, value, rest, final, left_over]):
    more: list[Wanted]
    unknown: Eq[entering(block), Nothing()]
    free: Eq[barred(w, block, value), False]
    asked: Eq[asks(w.ends, w.reachable, lambda before: value, w.befores(block), rest), More(more)]
    goes: Eq[run(w, fuel, entered(entering, block, value), more), Going(final, left_over)]


def turn_new(w: World, fuel: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
             at: Eq[entering(block), Nothing()], free: Eq[barred(w, block, value), False], asked: Asked,
             same: Eq[asks(w.ends, w.reachable, lambda before: value, w.befores(block), rest), asked],
             is_it: Eq[go_on(fuel, w.ends, w.befores, w.reachable, w.apart, w.entry, w.unwritten, entered(entering, block, value), asked), Going(final, left_over)]) -> Turn[
        w, fuel, entering, block, value, rest, final, left_over]:
    match asked:
        case Stops():
            return absurd(not_going(final, left_over, is_it))
        case More(more):
            return New(more, at, free, same, is_it)


def turn_at(w: World, fuel: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
            held: Held, at: Eq[entering(block), held],
            is_it: Eq[enter(fuel, w.ends, w.befores, w.reachable, w.apart, w.entry, w.unwritten, entering, block, value, rest, held), Going(final, left_over)]) -> Turn[
        w, fuel, entering, block, value, rest, final, left_over]:
    match held:
        case Has(had):
            match known(had == value):
                case Inl(same):
                    return Had(rewrite(at, same), subst(
                        lambda b: Eq[run(w, fuel, entering, rest) if b else Refused(), Going(final, left_over)], same, is_it))
                case Inr(other):
                    return absurd(not_going(final, left_over, subst(
                        lambda b: Eq[run(w, fuel, entering, rest) if b else Refused(), Going(final, left_over)], other, is_it)))
        case Nothing():
            asked = asks(w.ends, w.reachable, lambda before: value, w.befores(block), rest)
            on = go_on(fuel, w.ends, w.befores, w.reachable, w.apart, w.entry, w.unwritten, entered(entering, block, value), asked)
            match known(barred(w, block, value)):
                case Inl(stops):
                    return absurd(not_going(final, left_over, subst(
                        lambda b: Eq[Refused() if b else on, Going(final, left_over)], stops, is_it)))
                case Inr(free):
                    return turn_new(w, fuel, entering, block, value, rest, final, left_over, at, free, asked, Refl(), subst(
                        lambda b: Eq[Refused() if b else on, Going(final, left_over)], free, is_it))


def turn(w: World, fuel: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
         is_it: Eq[run(w, fuel + 1, entering, [Wants(block, value), *rest]), Going(final, left_over)]) -> Turn[
        w, fuel, entering, block, value, rest, final, left_over]:
    return turn_at(w, fuel, entering, block, value, rest, final, left_over, entering(block), Refl(), is_it)


def Settled(entering: Fn[Nat, Held], starts: list[Wanted], b: Nat, v: Nat) -> Type:
    return Or[Eq[says(entering(b), v), True], Eq[wanted(b, v, starts), True]]


def same_final(a: Fn[Nat, Held], b: Fn[Nat, Held], s: list[Wanted], t: list[Wanted], is_it: Eq[Going(a, s), Going(b, t)]) -> Eq[a, b]:
    match is_it:
        case Refl():
            return Refl()


def says_too(a: Fn[Nat, Held], other: Fn[Nat, Held], same: Eq[a, other], b: Nat, v: Nat, yes: Eq[says(a(b), v), True]) -> Eq[says(other(b), v), True]:
    match same:
        case Refl():
            return yes


def entered_here(entering: Fn[Nat, Held], block: Nat, value: Nat) -> Eq[says(entered(entering, block, value)(block), value), True]:
    return rewrite(nat_eq_refl(block), nat_eq_refl(value))


def entered_other(entering: Fn[Nat, Held], block: Nat, value: Nat, b: Nat, v: Nat, unknown: Eq[entering(block), Nothing()],
                  had: Eq[says(entering(b), v), True]) -> Eq[says(entered(entering, block, value)(b), v), True]:
    match known(block == b):
        case Inr(other):
            return rewrite(other, had)
        case Inl(this):
            there: Eq[says(entering(block), v), True] = subst(lambda k: Eq[says(entering(k), v), True], sym(nat_eq_true(block, b, this)), had)
            none: Eq[False, True] = subst(lambda held: Eq[says(held, v), True], unknown, there)
            return impossible(none)


def answered_end(entering: Fn[Nat, Held], final: Fn[Nat, Held], left_over: list[Wanted], is_it: Eq[Going(entering, []), Going(final, left_over)],
                 b: Nat, v: Nat, here: Settled(entering, [], b, v)) -> Eq[says(final(b), v), True]:
    match here:
        case Inl(had):
            return says_too(entering, final, same_final(entering, final, [], left_over, is_it), b, v, had)
        case Inr(none):
            return impossible(none)


def these(entering: Fn[Nat, Held], block: Nat, value: Nat, b: Nat, v: Nat, this: Eq[block == b and value == v, True],
          before: Eq[says(entering(block), value), True]) -> Eq[says(entering(b), v), True]:
    same_block = nat_eq_true(block, b, band_left(block == b, value == v, this))
    same_value = nat_eq_true(value, v, band_right(block == b, value == v, this))
    return subst(lambda k: Eq[says(entering(b), k), True], same_value, subst(lambda k: Eq[says(entering(k), value), True], same_block, before))


def had_settles(entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], before: Eq[says(entering(block), value), True],
                b: Nat, v: Nat, here: Settled(entering, [Wants(block, value), *rest], b, v)) -> Settled(entering, rest, b, v):
    match here:
        case Inl(had):
            return Inl(had)
        case Inr(asked):
            match or_cases(block == b and value == v, wanted(b, v, rest), asked):
                case Inr(later):
                    return Inr(later)
                case Inl(this):
                    return Inl(these(entering, block, value, b, v, this, before))


def new_settles(w: World, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], more: list[Wanted],
                unknown: Eq[entering(block), Nothing()], asked: Eq[asks(w.ends, w.reachable, lambda before: value, w.befores(block), rest), More(more)],
                b: Nat, v: Nat, here: Settled(entering, [Wants(block, value), *rest], b, v)) -> Settled(entered(entering, block, value), more, b, v):
    match here:
        case Inl(had):
            return Inl(entered_other(entering, block, value, b, v, unknown, had))
        case Inr(wants):
            match or_cases(block == b and value == v, wanted(b, v, rest), wants):
                case Inr(later):
                    return Inr(keeps_asking(w, lambda before: value, w.befores(block), rest, more, asked, b, v, later))
                case Inl(this):
                    return Inl(these(entered(entering, block, value), block, value, b, v, this, entered_here(entering, block, value)))


def answered(w: World, fuel: Nat, entering: Fn[Nat, Held], starts: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
             is_it: Eq[run(w, fuel, entering, starts), Going(final, left_over)], b: Nat, v: Nat, here: Settled(entering, starts, b, v)) -> Eq[
        says(final(b), v), True]:
    """Whatever was asked for holds when the loop is over."""
    match fuel:
        case 0:
            return absurd(not_going(final, left_over, is_it))
        case _:
            match starts:
                case []:
                    return answered_end(entering, final, left_over, is_it, b, v, here)
                case [Wants(block, value), *rest]:
                    match turn(w, fuel - 1, entering, block, value, rest, final, left_over, is_it):
                        case Had(before, goes):
                            return answered(w, fuel - 1, entering, rest, final, left_over, goes, b, v, had_settles(entering, block, value, rest, before, b, v, here))
                        case New(more, unknown, free, asked, goes):
                            return answered(w, fuel - 1, entered(entering, block, value), more, final, left_over, goes, b, v,
                                            new_settles(w, entering, block, value, rest, more, unknown, asked, b, v, here))


def Good(w: World, final: Fn[Nat, Held], b: Nat, v: Nat) -> Type:
    """A block may be entered with the value: each block before leaves it in the slot."""
    return And[Eq[barred(w, b, v), False], Pi[Nat, lambda p: Fn[Eq[among(p, w.befores(b)), True], Leaves(w, final, p, v)]]]


def left_by(w: World, fuel: Nat, entering: Fn[Nat, Held], starts: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
            goes: Eq[run(w, fuel, entering, starts), Going(final, left_over)], p: Nat, value: Nat,
            asked: Or[Eq[w.ends(p), Has(value)], And[Eq[w.ends(p), Nothing()], Eq[wanted(p, value, starts), True]]]) -> Or[
        Eq[w.ends(p), Has(value)], And[Eq[w.ends(p), Nothing()], Eq[says(final(p), value), True]]]:
    match asked:
        case Inl(ends):
            return Inl(ends)
        case Inr(Both(none, wants)):
            return Inr(Both(none, answered(w, fuel, entering, starts, final, left_over, goes, p, value, Inr(wants))))


def new_entry(w: World, fuel: Nat, entering: Fn[Nat, Held], block: Nat, value: Nat, rest: list[Wanted], more: list[Wanted],
              final: Fn[Nat, Held], left_over: list[Wanted], free: Eq[barred(w, block, value), False],
              asked: Eq[asks(w.ends, w.reachable, lambda before: value, w.befores(block), rest), More(more)],
              goes: Eq[run(w, fuel, entered(entering, block, value), more), Going(final, left_over)], b: Nat, v: Nat,
              now: Eq[says(entered(entering, block, value)(b), v), True]) -> Or[Eq[says(entering(b), v), True], Good(w, final, b, v)]:
    match known(block == b):
        case Inr(other):
            before: Eq[says(entering(b), v), True] = subst(lambda c: Eq[says(Has(value) if c else entering(b), v), True], other, now)
            return Inl(before)
        case Inl(this):
            written: Eq[says(Has(value), v), True] = subst(lambda c: Eq[says(Has(value) if c else entering(b), v), True], this, now)
            good: Good(w, final, block, value) = Both(free, lambda p: lambda there: lambda comes: left_by(
                w, fuel, entered(entering, block, value), more, final, left_over, goes, p, value,
                each_asked(w, lambda before: value, w.befores(block), rest, more, asked, p, there)(comes)))
            return Inr(subst(lambda k: Good(w, final, b, k), nat_eq_true(value, v, written),
                             subst(lambda k: Good(w, final, k, value), nat_eq_true(block, b, this), good)))


def entered_well(w: World, fuel: Nat, entering: Fn[Nat, Held], starts: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
                 is_it: Eq[run(w, fuel, entering, starts), Going(final, left_over)], b: Nat, v: Nat, here: Eq[says(final(b), v), True]) -> Or[
        Eq[says(entering(b), v), True], Good(w, final, b, v)]:
    """A value that the loop wrote down is left by every block before."""
    match fuel:
        case 0:
            return absurd(not_going(final, left_over, is_it))
        case _:
            match starts:
                case []:
                    return Inl(says_too(final, entering, sym(same_final(entering, final, [], left_over, is_it)), b, v, here))
                case [Wants(block, value), *rest]:
                    match turn(w, fuel - 1, entering, block, value, rest, final, left_over, is_it):
                        case Had(before, goes):
                            return entered_well(w, fuel - 1, entering, rest, final, left_over, goes, b, v, here)
                        case New(more, unknown, free, asked, goes):
                            match entered_well(w, fuel - 1, entered(entering, block, value), more, final, left_over, goes, b, v, here):
                                case Inr(good):
                                    return Inr(good)
                                case Inl(now):
                                    return new_entry(w, fuel - 1, entering, block, value, rest, more, final, left_over, free, asked, goes, b, v, now)


# -- the new PHIs -----------------------------------------------------------------------

def phi_of(rows: list[Join], b: Nat) -> Held:
    """The new name of the slot in a block."""
    match rows:
        case []:
            return Nothing()
        case [Joins(block, value, _), *rest]:
            return Has(value) if block == b else phi_of(rest, b)


def arrives_of(rows: list[Join], b: Nat) -> Fn[Nat, Nat]:
    """What that name takes from each block before."""
    match rows:
        case []:
            return lambda p: 0
        case [Joins(block, _, arriving), *rest]:
            return lambda p: arriving(p) if block == b else arrives_of(rest, b)(p)


def enter_joins(w: World, rows: list[Join], entering: Fn[Nat, Held], starts: list[Wanted]) -> Answer:
    return joined(w.ends, w.befores, w.reachable, w.apart, w.entry, rows, entering, starts)


class JoinTurn[w: World, block: Nat, value: Nat, arriving: Fn[Nat, Nat], rest: list[Join], entering: Fn[Nat, Held], starts: list[Wanted],
               then: Fn[Nat, Held], asked_then: list[Wanted]](Data):
    """What the check did with one PHI."""


@dataclass(frozen=True)
class JoinedOne[w: World, block: Nat, value: Nat, arriving: Fn[Nat, Nat], rest: list[Join], entering: Fn[Nat, Held], starts: list[Wanted],
                then: Fn[Nat, Held], asked_then: list[Wanted]](JoinTurn[w, block, value, arriving, rest, entering, starts, then, asked_then]):
    more: list[Wanted]
    free: Eq[block == w.entry or w.apart(block), False]
    unknown: Eq[entering(block), Nothing()]
    asked: Eq[asks(w.ends, w.reachable, arriving, w.befores(block), starts), More(more)]
    goes: Eq[enter_joins(w, rest, entered(entering, block, value), more), Going(then, asked_then)]


def not_known(held: Held, no: Eq[known_at(held), False]) -> Eq[held, Nothing()]:
    match held:
        case Nothing():
            return Refl()
        case Has(_):
            return impossible(no)


def join_new(w: World, block: Nat, value: Nat, arriving: Fn[Nat, Nat], rest: list[Join], entering: Fn[Nat, Held], starts: list[Wanted],
             then: Fn[Nat, Held], asked_then: list[Wanted], free: Eq[block == w.entry or w.apart(block) or known_at(entering(block)), False],
             asked: Asked, same: Eq[asks(w.ends, w.reachable, arriving, w.befores(block), starts), asked],
             is_it: Eq[join_on(w.ends, w.befores, w.reachable, w.apart, w.entry, rest, entered(entering, block, value), asked), Going(then, asked_then)]) -> JoinTurn[
        w, block, value, arriving, rest, entering, starts, then, asked_then]:
    match asked:
        case Stops():
            return absurd(not_going(then, asked_then, is_it))
        case More(more):
            return JoinedOne(more, bor_left(block == w.entry or w.apart(block), known_at(entering(block)), free),
                             not_known(entering(block), bor_right(block == w.entry or w.apart(block), known_at(entering(block)), free)), same, is_it)


def join_turn(w: World, block: Nat, value: Nat, arriving: Fn[Nat, Nat], rest: list[Join], entering: Fn[Nat, Held], starts: list[Wanted],
              then: Fn[Nat, Held], asked_then: list[Wanted],
              is_it: Eq[enter_joins(w, [Joins(block, value, arriving), *rest], entering, starts), Going(then, asked_then)]) -> JoinTurn[
        w, block, value, arriving, rest, entering, starts, then, asked_then]:
    asked = asks(w.ends, w.reachable, arriving, w.befores(block), starts)
    on = join_on(w.ends, w.befores, w.reachable, w.apart, w.entry, rest, entered(entering, block, value), asked)
    match known(block == w.entry or w.apart(block) or known_at(entering(block))):
        case Inl(stops):
            return absurd(not_going(then, asked_then, subst(lambda b: Eq[Refused() if b else on, Going(then, asked_then)], stops, is_it)))
        case Inr(free):
            return join_new(w, block, value, arriving, rest, entering, starts, then, asked_then, free, asked, Refl(),
                            subst(lambda b: Eq[Refused() if b else on, Going(then, asked_then)], free, is_it))


def same_starts(a: Fn[Nat, Held], b: Fn[Nat, Held], s: list[Wanted], t: list[Wanted], is_it: Eq[Going(a, s), Going(b, t)]) -> Eq[s, t]:
    match is_it:
        case Refl():
            return Refl()


def joins_ask(w: World, rows: list[Join], entering: Fn[Nat, Held], starts: list[Wanted], then: Fn[Nat, Held], asked_then: list[Wanted],
              is_it: Eq[enter_joins(w, rows, entering, starts), Going(then, asked_then)], b: Nat, v: Nat, here: Eq[wanted(b, v, starts), True]) -> Eq[
        wanted(b, v, asked_then), True]:
    match rows:
        case []:
            return subst(lambda s: Eq[wanted(b, v, s), True], same_starts(entering, then, starts, asked_then, is_it), here)
        case [Joins(block, value, arriving), *rest]:
            match join_turn(w, block, value, arriving, rest, entering, starts, then, asked_then, is_it):
                case JoinedOne(more, free, unknown, asked, goes):
                    return joins_ask(w, rest, entered(entering, block, value), more, then, asked_then, goes, b, v,
                                     keeps_asking(w, arriving, w.befores(block), starts, more, asked, b, v, here))


def joins_keep(w: World, rows: list[Join], entering: Fn[Nat, Held], starts: list[Wanted], then: Fn[Nat, Held], asked_then: list[Wanted],
               is_it: Eq[enter_joins(w, rows, entering, starts), Going(then, asked_then)], b: Nat, v: Nat, here: Eq[says(entering(b), v), True]) -> Eq[
        says(then(b), v), True]:
    match rows:
        case []:
            return says_too(entering, then, same_final(entering, then, starts, asked_then, is_it), b, v, here)
        case [Joins(block, value, arriving), *rest]:
            match join_turn(w, block, value, arriving, rest, entering, starts, then, asked_then, is_it):
                case JoinedOne(more, free, unknown, asked, goes):
                    return joins_keep(w, rest, entered(entering, block, value), more, then, asked_then, goes, b, v,
                                      entered_other(entering, block, value, b, v, unknown, here))


class JoinIn[w: World, rows: list[Join], then: Fn[Nat, Held], asked_then: list[Wanted], b: Nat, y: Nat](Data):
    """A new PHI that the check has accepted so far."""


@dataclass(frozen=True)
class JoinIs[w: World, rows: list[Join], then: Fn[Nat, Held], asked_then: list[Wanted], b: Nat, y: Nat](JoinIn[w, rows, then, asked_then, b, y]):
    here: Eq[says(then(b), y), True]
    free: Eq[b == w.entry or w.apart(b), False]
    each: Pi[Nat, lambda p: Fn[Eq[among(p, w.befores(b)), True], Asks(w, p, arrives_of(rows, b)(p), asked_then)]]


def more_asked(w: World, p: Nat, v: Nat, starts: list[Wanted], more: list[Wanted], grows: Fn[Eq[wanted(p, v, starts), True], Eq[wanted(p, v, more), True]],
               it: Or[Eq[w.ends(p), Has(v)], And[Eq[w.ends(p), Nothing()], Eq[wanted(p, v, starts), True]]]) -> Or[
        Eq[w.ends(p), Has(v)], And[Eq[w.ends(p), Nothing()], Eq[wanted(p, v, more), True]]]:
    match it:
        case Inl(ends):
            return Inl(ends)
        case Inr(Both(none, asked)):
            return Inr(Both(none, grows(asked)))


def more_asks(w: World, p: Nat, v: Nat, starts: list[Wanted], more: list[Wanted], grows: Fn[Eq[wanted(p, v, starts), True], Eq[wanted(p, v, more), True]],
              it: Asks(w, p, v, starts)) -> Asks(w, p, v, more):
    return lambda comes: more_asked(w, p, v, starts, more, grows, it(comes))


def join_is(w: World, rows: list[Join], entering: Fn[Nat, Held], starts: list[Wanted], then: Fn[Nat, Held], asked_then: list[Wanted],
            is_it: Eq[enter_joins(w, rows, entering, starts), Going(then, asked_then)], b: Nat, y: Nat, here: Eq[phi_of(rows, b), Has(y)]) -> JoinIn[
        w, rows, then, asked_then, b, y]:
    match rows:
        case []:
            return impossible(here)
        case [Joins(block, value, arriving), *rest]:
            match join_turn(w, block, value, arriving, rest, entering, starts, then, asked_then, is_it):
                case JoinedOne(more, free, unknown, asked, goes):
                    return join_is_one(w, block, value, arriving, rest, entering, starts, then, asked_then, more, free, asked, goes, b, y, here)


def join_is_one(w: World, block: Nat, value: Nat, arriving: Fn[Nat, Nat], rest: list[Join], entering: Fn[Nat, Held], starts: list[Wanted],
                then: Fn[Nat, Held], asked_then: list[Wanted], more: list[Wanted], free: Eq[block == w.entry or w.apart(block), False],
                asked: Eq[asks(w.ends, w.reachable, arriving, w.befores(block), starts), More(more)],
                goes: Eq[enter_joins(w, rest, entered(entering, block, value), more), Going(then, asked_then)], b: Nat, y: Nat,
                here: Eq[Has(value) if block == b else phi_of(rest, b), Has(y)]) -> JoinIn[
        w, [Joins(block, value, arriving), *rest], then, asked_then, b, y]:
    match known(block == b):
        case Inr(other):
            later: Eq[phi_of(rest, b), Has(y)] = subst(lambda c: Eq[Has(value) if c else phi_of(rest, b), Has(y)], other, here)
            match join_is(w, rest, entered(entering, block, value), more, then, asked_then, goes, b, y, later):
                case JoinIs(there, ok, each):
                    return JoinIs(there, ok, lambda p: lambda before: rewrite(other, each(p)(before)))
        case Inl(this):
            now: Eq[Has(value), Has(y)] = subst(lambda c: Eq[Has(value) if c else phi_of(rest, b), Has(y)], this, here)
            same_block = nat_eq_true(block, b, this)
            there: Eq[says(then(block), value), True] = joins_keep(w, rest, entered(entering, block, value), more, then, asked_then, goes, block, value,
                                                                    entered_here(entering, block, value))
            return JoinIs(
                subst(lambda k: Eq[says(then(b), k), True], same_name(value, y, now), subst(lambda k: Eq[says(then(k), value), True], same_block, there)),
                subst(lambda k: Eq[k == w.entry or w.apart(k), False], same_block, free),
                lambda p: lambda before: rewrite(this, more_asks(
                    w, p, arriving(p), more, asked_then, lambda a: joins_ask(w, rest, entered(entering, block, value), more, then, asked_then, goes, p, arriving(p), a),
                    each_asked(w, arriving, w.befores(block), starts, more, asked, p,
                               subst(lambda k: Eq[among(p, w.befores(k)), True], sym(same_block), before)))))


def join_or_before(w: World, rows: list[Join], entering: Fn[Nat, Held], starts: list[Wanted], then: Fn[Nat, Held], asked_then: list[Wanted],
                   is_it: Eq[enter_joins(w, rows, entering, starts), Going(then, asked_then)], b: Nat, v: Nat, here: Eq[says(then(b), v), True]) -> Or[
        Eq[says(entering(b), v), True], Eq[phi_of(rows, b), Has(v)]]:
    match rows:
        case []:
            return Inl(says_too(then, entering, sym(same_final(entering, then, starts, asked_then, is_it)), b, v, here))
        case [Joins(block, value, arriving), *rest]:
            match join_turn(w, block, value, arriving, rest, entering, starts, then, asked_then, is_it):
                case JoinedOne(more, free, unknown, asked, goes):
                    match known(block == b):
                        case Inl(this):
                            there: Eq[says(then(block), value), True] = joins_keep(
                                w, rest, entered(entering, block, value), more, then, asked_then, goes, block, value, entered_here(entering, block, value))
                            had = says_it(then(b), value, subst(lambda k: Eq[says(then(k), value), True], nat_eq_true(block, b, this), there))
                            return Inr(rewrite(this, trans(sym(had), says_it(then(b), v, here))))
                        case Inr(other):
                            match join_or_before(w, rest, entered(entering, block, value), more, then, asked_then, goes, b, v, here):
                                case Inl(before):
                                    was: Eq[says(entering(b), v), True] = subst(
                                        lambda c: Eq[says(Has(value) if c else entering(b), v), True], other, before)
                                    return Inl(was)
                                case Inr(later):
                                    return Inr(rewrite(other, later))


# -- what an accepted slot has --------------------------------------------------------

def check(w: World, fuel: Nat, rows: list[Join], starts: list[Wanted]) -> Answer:
    return holds(fuel, w.ends, w.befores, w.reachable, w.apart, w.entry, w.unwritten, rows, starts)


class Accepted[w: World, rows: list[Join], starts: list[Wanted], final: Fn[Nat, Held]](Data):
    """``final`` says of each block what the slot holds on entry, if anything asked for it."""


@dataclass(frozen=True)
class AcceptedIt[w: World, rows: list[Join], starts: list[Wanted], final: Fn[Nat, Held]](Accepted[w, rows, starts, final]):
    expected: Pi[Nat, lambda b: Pi[Nat, lambda v: Fn[Eq[wanted(b, v, starts), True], Eq[final(b), Has(v)]]]]
    joins: Pi[Nat, lambda b: Pi[Nat, lambda y: Fn[Eq[phi_of(rows, b), Has(y)], Eq[final(b), Has(y)]]]]
    joins_free: Pi[Nat, lambda b: Pi[Nat, lambda y: Fn[Eq[phi_of(rows, b), Has(y)], Eq[b == w.entry or w.apart(b), False]]]]
    joins_take: Pi[Nat, lambda b: Pi[Nat, lambda y: Pi[Nat, lambda p: Fn[
        Eq[phi_of(rows, b), Has(y)], Eq[among(p, w.befores(b)), True], Leaves(w, final, p, arrives_of(rows, b)(p))]]]]
    others: Pi[Nat, lambda b: Pi[Nat, lambda v: Fn[Eq[phi_of(rows, b), Nothing()], Eq[final(b), Has(v)], Good(w, final, b, v)]]]


def join_final(w: World, fuel: Nat, rows: list[Join], starts: list[Wanted], then: Fn[Nat, Held], asked: list[Wanted], final: Fn[Nat, Held],
               left_over: list[Wanted], same: Eq[enter_joins(w, rows, lambda b: Nothing(), starts), Going(then, asked)],
               is_it: Eq[run(w, fuel, then, asked), Going(final, left_over)], b: Nat, y: Nat, here: Eq[phi_of(rows, b), Has(y)]) -> Eq[says(final(b), y), True]:
    match join_is(w, rows, lambda k: Nothing(), starts, then, asked, same, b, y, here):
        case JoinIs(there, _, _):
            return answered(w, fuel, then, asked, final, left_over, is_it, b, y, Inl(there))


def join_free(w: World, rows: list[Join], then: Fn[Nat, Held], asked: list[Wanted], b: Nat, y: Nat, it: JoinIn[w, rows, then, asked, b, y]) -> Eq[
        b == w.entry or w.apart(b), False]:
    match it:
        case JoinIs(_, free, _):
            return free


def join_each(w: World, rows: list[Join], then: Fn[Nat, Held], asked: list[Wanted], b: Nat, y: Nat, it: JoinIn[w, rows, then, asked, b, y],
              p: Nat, before: Eq[among(p, w.befores(b)), True]) -> Asks(w, p, arrives_of(rows, b)(p), asked):
    match it:
        case JoinIs(_, _, each):
            return each(p)(before)


def no_value(v: Nat, e: Eq[Nothing(), Has(v)]) -> Empty:
    return impossible(e)


def other_block(w: World, rows: list[Join], starts: list[Wanted], then: Fn[Nat, Held], asked: list[Wanted], final: Fn[Nat, Held],
                same: Eq[enter_joins(w, rows, lambda b: Nothing(), starts), Going(then, asked)], b: Nat, v: Nat, none: Eq[phi_of(rows, b), Nothing()],
                it: Or[Eq[says(then(b), v), True], Good(w, final, b, v)]) -> Good(w, final, b, v):
    match it:
        case Inr(good):
            return good
        case Inl(had):
            match join_or_before(w, rows, lambda k: Nothing(), starts, then, asked, same, b, v, had):
                case Inl(before):
                    return impossible(before)
                case Inr(joins):
                    return absurd(no_value(v, trans(sym(none), joins)))


def accepted_at(w: World, fuel: Nat, rows: list[Join], starts: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
                answer: Answer, same: Eq[enter_joins(w, rows, lambda b: Nothing(), starts), answer],
                is_it: Eq[looped(fuel, w.ends, w.befores, w.reachable, w.apart, w.entry, w.unwritten, answer), Going(final, left_over)]) -> Accepted[
        w, rows, starts, final]:
    match answer:
        case Refused():
            return absurd(not_going(final, left_over, is_it))
        case Going(then, asked):
            return AcceptedIt(
                lambda b: lambda v: lambda here: says_it(final(b), v, answered(
                    w, fuel, then, asked, final, left_over, is_it, b, v, Inr(joins_ask(w, rows, lambda k: Nothing(), starts, then, asked, same, b, v, here)))),
                lambda b: lambda y: lambda here: says_it(final(b), y, join_final(w, fuel, rows, starts, then, asked, final, left_over, same, is_it, b, y, here)),
                lambda b: lambda y: lambda here: join_free(w, rows, then, asked, b, y, join_is(w, rows, lambda k: Nothing(), starts, then, asked, same, b, y, here)),
                lambda b: lambda y: lambda p: lambda here: lambda before: lambda comes: left_by(
                    w, fuel, then, asked, final, left_over, is_it, p, arrives_of(rows, b)(p),
                    join_each(w, rows, then, asked, b, y, join_is(w, rows, lambda k: Nothing(), starts, then, asked, same, b, y, here), p, before)(comes)),
                lambda b: lambda v: lambda none: lambda here: other_block(
                    w, rows, starts, then, asked, final, same, b, v, none,
                    entered_well(w, fuel, then, asked, final, left_over, is_it, b, v, it_says(final(b), v, here))))


def accepted(w: World, fuel: Nat, rows: list[Join], starts: list[Wanted], final: Fn[Nat, Held], left_over: list[Wanted],
             is_it: Eq[check(w, fuel, rows, starts), Going(final, left_over)]) -> Accepted[w, rows, starts, final]:
    return accepted_at(w, fuel, rows, starts, final, left_over, enter_joins(w, rows, lambda b: Nothing(), starts), Refl(), is_it)


def not_apart_at(w: World, rows: list[Join], starts: list[Wanted], final: Fn[Nat, Held], ok: Accepted[w, rows, starts, final], b: Nat, v: Nat,
                 here: Eq[final(b), Has(v)], phi: Held, at: Eq[phi_of(rows, b), phi]) -> Eq[w.apart(b), False]:
    match phi:
        case Nothing():
            return bor_left(w.apart(b), b == w.entry and (not v == w.unwritten), ok.others(b)(v)(at)(here).left)
        case Has(y):
            return bor_right(b == w.entry, w.apart(b), ok.joins_free(b)(y)(at))


def not_apart(w: World, rows: list[Join], starts: list[Wanted], final: Fn[Nat, Held], ok: Accepted[w, rows, starts, final], b: Nat, v: Nat,
              here: Eq[final(b), Has(v)]) -> Eq[w.apart(b), False]:
    """Nothing asks for the slot where an exit in the middle of a block can lead."""
    return not_apart_at(w, rows, starts, final, ok, b, v, here, phi_of(rows, b), Refl())


# -- the function --------------------------------------------------------------------

class Function(Data):
    """Blocks are numbers. Each has its instructions and the blocks before it, the last instruction being the jump."""


@dataclass(frozen=True)
class Blocks(Function):
    """``exits``: whether an instruction can leave its block in the middle, for a handler.
    ``took``: the values that the old PHIs of a block take on a way to it. ``old_phi``: the names of those PHIs."""
    code: Fn[Nat, list[Item]]
    befores: Fn[Nat, list[Nat]]
    exits: Fn[Nat, Nat, Nat, Bool]
    took: Fn[Nat, Nat, Nat, list[Nat]]
    old_phi: Fn[Nat, Nat, Bool]
    entry: Nat
    new: Fn[Nat, Bool]
    undefined: Nat


class Place(Data):
    """A position of the function."""


@dataclass(frozen=True)
class Inside(Place):
    """Ahead of an instruction."""
    block: Nat
    index: Nat


@dataclass(frozen=True)
class Between(Place):
    """On the way from an instruction to another block, where the PHIs of that block take their values."""
    source: Nat
    index: Nat
    target: Nat


class Promotion(Data):
    """What the optimizer planned."""


@dataclass(frozen=True)
class Promotes(Promotion):
    """``holding``: what the check wrote down for a slot on entry to a block. ``slot_of``: the slot of a new name."""
    replacement: Fn[Nat, Nat]
    final: Fn[Nat, Nat]
    rows: Fn[Nat, list[Join]]
    reachable: Fn[Nat, Bool]
    apart: Fn[Nat, Bool]
    slot_of: Fn[Nat, Nat]
    holding: Fn[Nat, Nat, Held]


def count(items: list[Item]) -> Nat:
    match items:
        case []:
            return 0
        case [_, *rest]:
            return count(rest) + 1


def lasts(f: Function, b: Nat, i: Nat) -> Bool:
    return i + 1 == count(f.code(b))


def way(f: Function, p: Nat, k: Nat, q: Nat) -> Bool:
    """The last instruction of a block leads to the blocks that have it before them, and others to handlers."""
    return lasts(f, p, k) and among(p, f.befores(q)) or f.exits(p)(k)(q)


def leads(f: Function, here: Place, there: Place) -> Bool:
    match here, there:
        case (Inside(b, i), Inside(c, j)):
            return b == c and j == i + 1 and j < count(f.code(b))
        case (Inside(b, i), Between(p, k, q)):
            return b == p and i == k and way(f, p, k, q)
        case (Between(_, _, q), Inside(c, j)):
            return q == c and j == 0
        case (Between(_, _, _), Between(_, _, _)):
            return False


def instruction(f: Function, here: Place) -> Item:
    match here:
        case Inside(b, i):
            return nth(f.code(b), i)
        case Between(p, k, q):
            return Step(f.took(p)(k)(q), f.old_phi(q))


def begins(f: Function, here: Place) -> Bool:
    match here:
        case Inside(b, i):
            return b == f.entry and i == 0
        case Between(_, _, _):
            return False


def program(f: Function) -> Program[Place]:
    return Code(lambda here: instruction(f, here), lambda here: lambda there: leads(f, here, there), lambda here: begins(f, here), f.new, f.undefined)


# -- the plan for its positions ------------------------------------------------------

def comes_to(g: Promotion, b: Nat) -> Bool:
    return g.reachable(b) or g.apart(b)


def reached(f: Function, g: Promotion, here: Place) -> Bool:
    match here:
        case Inside(b, _):
            return comes_to(g, b)
        case Between(p, k, q):
            return comes_to(g, p) and comes_to(g, q) and way(f, p, k, q)


def held_if(asked: Held, held: Held) -> Held:
    match asked:
        case Nothing():
            return Nothing()
        case Has(_):
            return held


def holds_at(f: Function, g: Promotion, here: Place, s: Nat) -> Held:
    match here:
        case Inside(b, i):
            return held_after(up_to(f.code(b), i), s, g.holding(s)(b))
        case Between(p, k, q):
            return held_if(g.holding(s)(q), held_after(up_to(f.code(p), k + 1), s, g.holding(s)(p)))


def joins_at(g: Promotion, here: Place, s: Nat) -> Held:
    match here:
        case Inside(_, _):
            return Nothing()
        case Between(_, _, q):
            return phi_of(g.rows(s), q)


def named(phi: Held, name: Nat, value: Nat) -> Held:
    match phi:
        case Nothing():
            return Nothing()
        case Has(other):
            return Has(value) if other == name else Nothing()


def takes_at(g: Promotion, here: Place, name: Nat) -> Held:
    match here:
        case Inside(_, _):
            return Nothing()
        case Between(p, _, q):
            return named(phi_of(g.rows(g.slot_of(name)), q), name, arrives_of(g.rows(g.slot_of(name)), q)(p))


def planned(f: Function, g: Promotion) -> Plan[Place]:
    return Planned(lambda here: reached(f, g, here), lambda here: lambda s: holds_at(f, g, here, s), lambda here: lambda s: joins_at(g, here, s),
                   lambda here: lambda name: takes_at(g, here, name), g.final)


# -- the premises --------------------------------------------------------------------

def world(f: Function, g: Promotion, ends: Fn[Nat, Nat, Held], s: Nat) -> World:
    return Knows(ends(s), f.befores, g.reachable, g.apart, f.entry, f.undefined)


class Checked[f: Function, g: Promotion](Data):
    """The optimizer ran its check, and the check accepted each slot."""


@dataclass(frozen=True)
class CheckedIt[f: Function, g: Promotion](Checked[f, g]):
    ends: Fn[Nat, Nat, Held]
    expects: Fn[Nat, Nat, list[Nat]]
    starts: Fn[Nat, list[Wanted]]
    fuel: Fn[Nat, Nat]
    blocks: list[Nat]
    removed: list[Nat]
    scanned: Pi[Nat, lambda s: Pi[Nat, lambda b: Eq[
        accessed(accesses(f.code(b), s, g.replacement), Nothing(), []), Ended(ends(s)(b), expects(s)(b))]]]
    starting: Pi[Nat, lambda s: Pi[Nat, lambda b: Pi[Nat, lambda v: Fn[Eq[among(v, expects(s)(b)), True], Eq[wanted(b, v, starts(s)), True]]]]]
    passes: Pi[Nat, lambda s: Eq[check(world(f, g, ends, s), fuel(s), g.rows(s), starts(s)), Going(g.holding(s), [])]]
    reachable_closed: Eq[closed(blocks, g.reachable, f.befores), True]
    apart_closed: Eq[closed(blocks, g.apart, f.befores), True]
    all_blocks: Pi[Nat, lambda b: Pi[Nat, lambda p: Fn[Eq[among(p, f.befores(b)), True], Eq[among(b, blocks), True]]]]
    names_resolved: Eq[resolved(g.replacement, g.final, removed), True]
    all_removed: Pi[Nat, lambda b: Pi[Nat, lambda i: Pi[Nat, lambda s: Pi[Nat, lambda y: Fn[
        Eq[nth(f.code(b), i), Load(s, y)], Eq[among(y, removed), True]]]]]]


class Input[f: Function, g: Promotion](Data):
    """The function was in SSA form, and the names of the new PHIs were not in use."""


@dataclass(frozen=True)
class InputIs[f: Function, g: Promotion](Input[f, g]):
    entered: Eq[g.reachable(f.entry), True]
    exits_apart: Pi[Nat, lambda b: Pi[Nat, lambda i: Pi[Nat, lambda q: Fn[Eq[f.exits(b)(i)(q), True], Eq[g.apart(q), True]]]]]
    new_names: Pi[Nat, lambda s: Pi[Nat, lambda q: Pi[Nat, lambda y: Fn[
        Eq[phi_of(g.rows(s), q), Has(y)], And[Eq[g.slot_of(y), s], Eq[f.new(y), True]]]]]]
    new_written: Pi[Place, lambda n: Pi[Nat, lambda y: Fn[Eq[f.new(y), True], Eq[wrote(instruction(f, n), lambda k: Nothing(), y), False]]]]
    old_names: Pi[Place, lambda n: Pi[Nat, lambda y: Fn[Eq[reads(instruction(f, n), y), True], Eq[f.new(y), False]]]]
    stays: Pi[Place, lambda n: Pi[Nat, lambda y: Fn[
        Eq[steps(instruction(f, n)), True], Eq[writes(program(f), planned(f, g), n, y), True], Eq[g.final(y), y]]]]
    constant: Pi[Nat, lambda y: Fn[Never(program(f), planned(f, g), y), Eq[g.final(y), y]]]
    nowhere: Never(program(f), planned(f, g), f.undefined)
    dominated: Pi[Place, lambda n: Pi[list[Place], lambda past: Pi[Nat, lambda y: Fn[
        Eq[walk(program(f), n, past), True], Eq[reads(instruction(f, n), y), True], Known(program(f), planned(f, g), y, past)]]]]
    single: Pi[Place, lambda n: Pi[Place, lambda m: Pi[Place, lambda k: Pi[Nat, lambda y: Fn[
        Eq[writes(program(f), planned(f, g), n, y), True], Eq[writes(program(f), planned(f, g), m, y), True],
        Eq[leads(f, n, k), True], Eq[leads(f, m, k), True]]]]]]


# -- the instructions before one ---------------------------------------------------------

def before_first(items: list[Item]) -> Eq[up_to(items, 0), []]:
    match items:
        case []:
            return Refl()
        case [_, *_]:
            return Refl()


def before_end(items: list[Item], i: Nat, whole: Eq[i == count(items), True]) -> Eq[up_to(items, i), items]:
    match items:
        case []:
            return Refl()
        case [item, *rest]:
            match i:
                case 0:
                    return impossible(whole)
                case _:
                    return cong(lambda more: [item, *more], before_end(rest, i - 1, nat_eq_of_eq(i - 1, count(rest), linear(nat_eq_true(i, count(rest) + 1, whole)))))


def one_more(items: list[Item], i: Nat, slot: Nat, held: Held, inside: Eq[i < count(items), True]) -> Eq[
        held_after(up_to(items, i + 1), slot, held), left(nth(items, i), no_join, held_after(up_to(items, i), slot, held), slot)]:
    """One instruction further."""
    match items:
        case []:
            return impossible(inside)
        case [item, *rest]:
            match i:
                case 0:
                    return rewrite(before_first(rest), Refl())
                case _:
                    return one_more(rest, i - 1, slot, left(item, no_join, held, slot), linear(inside))


# -- blocks that the function comes to ----------------------------------------------------

def none_member(member: Fn[Nat, Bool], befores: list[Nat], p: Nat, none: Eq[none_of(member, befores), True], here: Eq[among(p, befores), True]) -> Eq[
        member(p), False]:
    match befores:
        case []:
            return impossible(here)
        case [before, *rest]:
            match or_cases(before == p, among(p, rest), here):
                case Inl(this):
                    return subst(lambda k: Eq[member(k), False], nat_eq_true(before, p, this),
                                 not_true(member(before), band_left(not member(before), none_of(member, rest), none)))
                case Inr(later):
                    return none_member(member, rest, p, band_right(not member(before), none_of(member, rest), none), later)


def closed_is(blocks: list[Nat], member: Fn[Nat, Bool], befores: Fn[Nat, list[Nat]], ok: Eq[closed(blocks, member, befores), True], b: Nat, p: Nat,
              listed: Eq[among(b, blocks), True], here: Eq[among(p, befores(b)), True], comes: Eq[member(p), True]) -> Eq[member(b), True]:
    """A block behind one of these is one of these."""
    match blocks:
        case []:
            return impossible(listed)
        case [block, *rest]:
            match or_cases(block == b, among(b, rest), listed):
                case Inr(later):
                    return closed_is(rest, member, befores, band_right(member(block) or none_of(member, befores(block)), closed(rest, member, befores), ok),
                                     b, p, later, here, comes)
                case Inl(this):
                    same = nat_eq_true(block, b, this)
                    match or_cases(member(block), none_of(member, befores(block)),
                                   band_left(member(block) or none_of(member, befores(block)), closed(rest, member, befores), ok)):
                        case Inl(yes):
                            return subst(lambda k: Eq[member(k), True], same, yes)
                        case Inr(none):
                            there: Eq[none_of(member, befores(b)), True] = subst(lambda k: Eq[none_of(member, befores(k)), True], same, none)
                            return absurd(clash(member(p), comes, none_member(member, befores(b), p, there, here)))


def resolved_is(replacement: Fn[Nat, Nat], final: Fn[Nat, Nat], removed: list[Nat], ok: Eq[resolved(replacement, final, removed), True], y: Nat,
                here: Eq[among(y, removed), True]) -> Eq[final(y), final(replacement(y))]:
    match removed:
        case []:
            return impossible(here)
        case [name, *rest]:
            match or_cases(name == y, among(y, rest), here):
                case Inl(this):
                    first = nat_eq_true(final(name), final(replacement(name)), band_left(
                        final(name) == final(replacement(name)), resolved(replacement, final, rest), ok))
                    return subst(lambda k: Eq[final(k), final(replacement(k))], nat_eq_true(name, y, this), first)
                case Inr(later):
                    return resolved_is(replacement, final, rest, band_right(
                        final(name) == final(replacement(name)), resolved(replacement, final, rest), ok), y, later)


# -- the plan fits -----------------------------------------------------------------------

def slot_ok(f: Function, g: Promotion, k: Checked[f, g], s: Nat) -> Accepted[world(f, g, k.ends, s), g.rows(s), k.starts(s), g.holding(s)]:
    return accepted(world(f, g, k.ends, s), k.fuel(s), g.rows(s), k.starts(s), g.holding(s), [], k.passes(s))


def expected_in(f: Function, g: Promotion, k: Checked[f, g], s: Nat, b: Nat) -> Expected(k.expects(s)(b), g.holding(s)(b)):
    ok = slot_ok(f, g, k, s)
    return lambda v: lambda here: ok.expected(b)(v)(k.starting(s)(b)(v)(here))


def block_end(f: Function, g: Promotion, k: Checked[f, g], s: Nat, b: Nat) -> Eq[
        held_after(f.code(b), s, g.holding(s)(b)), over(k.ends(s)(b), g.holding(s)(b))]:
    return end_is(f.code(b), s, g.replacement, Nothing(), [], g.holding(s)(b), k.ends(s)(b), k.expects(s)(b), k.scanned(s)(b),
                  expected_in(f, g, k, s, b))


def left_value(end: Held, holding: Held, v: Nat, it: Or[Eq[end, Has(v)], And[Eq[end, Nothing()], Eq[says(holding, v), True]]]) -> Eq[
        over(end, holding), Has(v)]:
    match it:
        case Inl(ends):
            return rewrite(ends, Refl())
        case Inr(Both(none, had)):
            return rewrite(none, says_it(holding, v, had))


def left_there(f: Function, g: Promotion, k: Checked[f, g], s: Nat, p: Nat, v: Nat, comes: Eq[g.reachable(p), True],
               leaves: Leaves(world(f, g, k.ends, s), g.holding(s), p, v)) -> Eq[held_after(f.code(p), s, g.holding(s)(p)), Has(v)]:
    """The check is right about what a block leaves."""
    return trans(block_end(f, g, k, s, p), left_value(k.ends(s)(p), g.holding(s)(p), v, leaves(comes)))


def reaches(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], p: Nat, n: Nat, q: Nat, goes: Eq[way(f, p, n, q), True],
            comes: Eq[comes_to(g, p), True]) -> Eq[comes_to(g, q), True]:
    match or_cases(lasts(f, p, n) and among(p, f.befores(q)), f.exits(p)(n)(q), goes):
        case Inr(out):
            return or_right(g.reachable(q), g.apart(q), i.exits_apart(p)(n)(q)(out))
        case Inl(jump):
            before = band_right(lasts(f, p, n), among(p, f.befores(q)), jump)
            listed = k.all_blocks(q)(p)(before)
            match or_cases(g.reachable(p), g.apart(p), comes):
                case Inl(there):
                    return or_left(g.reachable(q), g.apart(q), closed_is(k.blocks, g.reachable, f.befores, k.reachable_closed, q, p, listed, before, there))
                case Inr(there):
                    return or_right(g.reachable(q), g.apart(q), closed_is(k.blocks, g.apart, f.befores, k.apart_closed, q, p, listed, before, there))


class Jump[f: Function, g: Promotion, p: Nat, n: Nat, q: Nat](Data):
    """A way to a block that is not apart starts at the end of a block that the function comes to."""


@dataclass(frozen=True)
class JumpIs[f: Function, g: Promotion, p: Nat, n: Nat, q: Nat](Jump[f, g, p, n, q]):
    last: Eq[lasts(f, p, n), True]
    before: Eq[among(p, f.befores(q)), True]
    comes: Eq[g.reachable(p), True]


def jump(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], p: Nat, n: Nat, q: Nat, goes: Eq[way(f, p, n, q), True],
         comes: Eq[comes_to(g, p), True], open: Eq[g.apart(q), False]) -> Jump[f, g, p, n, q]:
    match or_cases(lasts(f, p, n) and among(p, f.befores(q)), f.exits(p)(n)(q), goes):
        case Inr(out):
            return absurd(clash(g.apart(q), i.exits_apart(p)(n)(q)(out), open))
        case Inl(both_parts):
            last = band_left(lasts(f, p, n), among(p, f.befores(q)), both_parts)
            before = band_right(lasts(f, p, n), among(p, f.befores(q)), both_parts)
            match or_cases(g.reachable(p), g.apart(p), comes):
                case Inl(there):
                    return JumpIs(last, before, there)
                case Inr(there):
                    return absurd(clash(g.apart(q), closed_is(
                        k.blocks, g.apart, f.befores, k.apart_closed, q, p, k.all_blocks(q)(p)(before), before, there), open))


def whole_block(f: Function, p: Nat, n: Nat, slot: Nat, held: Held, last: Eq[lasts(f, p, n), True]) -> Eq[
        held_after(up_to(f.code(p), n + 1), slot, held), held_after(f.code(p), slot, held)]:
    return cong(lambda items: held_after(items, slot, held), before_end(f.code(p), n + 1, last))


def arriving(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], s: Nat, p: Nat, n: Nat, q: Nat, v: Nat, goes: Eq[way(f, p, n, q), True],
             comes: Eq[comes_to(g, p), True], open: Eq[g.apart(q), False],
             leaves: Fn[Eq[among(p, f.befores(q)), True], Leaves(world(f, g, k.ends, s), g.holding(s), p, v)]) -> Eq[
        held_after(up_to(f.code(p), n + 1), s, g.holding(s)(p)), Has(v)]:
    match jump(f, g, k, i, p, n, q, goes, comes, open):
        case JumpIs(last, before, there):
            return trans(whole_block(f, p, n, s, g.holding(s)(p), last), left_there(f, g, k, s, p, v, there, leaves(before)))


def entry_value(f: Function, g: Promotion, k: Checked[f, g], s: Nat, b: Nat, v: Nat, this: Eq[b == f.entry, True],
                held: Eq[g.holding(s)(b), Has(v)], phi: Held, at: Eq[phi_of(g.rows(s), b), phi]) -> Eq[v, f.undefined]:
    ok = slot_ok(f, g, k, s)
    match phi:
        case Has(y):
            return absurd(clash(b == f.entry, this, bor_left(b == f.entry, g.apart(b), ok.joins_free(b)(y)(at))))
        case Nothing():
            free = bor_right(g.apart(b), b == f.entry and (not v == f.undefined), ok.others(b)(v)(at)(held).left)
            unwritten: Eq[not v == f.undefined, False] = subst(lambda c: Eq[c and (not v == f.undefined), False], this, free)
            return nat_eq_true(v, f.undefined, not_false(v == f.undefined, unwritten))


def fit_begins(f: Function, g: Promotion, k: Checked[f, g], n: Place, s: Nat, v: Nat, starts: Eq[begins(f, n), True],
               held: Eq[holds_at(f, g, n, s), Has(v)]) -> Eq[v, f.undefined]:
    match n:
        case Between(_, _, _):
            return impossible(starts)
        case Inside(b, j):
            first: Eq[holds_at(f, g, Inside(b, 0), s), Has(v)] = subst(
                lambda m: Eq[holds_at(f, g, Inside(b, m), s), Has(v)], nat_eq_true(j, 0, band_right(b == f.entry, j == 0, starts)), held)
            there: Eq[g.holding(s)(b), Has(v)] = subst(
                lambda items: Eq[held_after(items, s, g.holding(s)(b)), Has(v)], before_first(f.code(b)), first)
            return entry_value(f, g, k, s, b, v, band_left(b == f.entry, j == 0, starts), there, phi_of(g.rows(s), b), Refl())


def held_there(asked: Held, held: Held, v: Nat, it: Eq[held_if(asked, held), Has(v)]) -> Eq[held, Has(v)]:
    match asked:
        case Nothing():
            return impossible(it)
        case Has(_):
            return it


def asked_there(asked: Held, held: Held, v: Nat, it: Eq[held_if(asked, held), Has(v)]) -> Eq[some(asked), True]:
    match asked:
        case Nothing():
            return impossible(it)
        case Has(_):
            return Refl()


def not_apart_some(f: Function, g: Promotion, k: Checked[f, g], s: Nat, q: Nat, asked: Held, same: Eq[g.holding(s)(q), asked],
                   yes: Eq[some(asked), True]) -> Eq[g.apart(q), False]:
    match asked:
        case Nothing():
            return impossible(yes)
        case Has(v):
            return not_apart(world(f, g, k.ends, s), g.rows(s), k.starts(s), g.holding(s), slot_ok(f, g, k, s), q, v, same)


def inside_of(f: Function, b: Nat, j: Nat, more: Eq[j + 1 < count(f.code(b)), True]) -> Eq[j < count(f.code(b)), True]:
    return linear(more)


def last_inside(f: Function, b: Nat, j: Nat, last: Eq[lasts(f, b, j), True]) -> Eq[j < count(f.code(b)), True]:
    return linear(nat_eq_true(j + 1, count(f.code(b)), last))


def flows_out(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], b: Nat, j: Nat, p: Nat, h: Nat, q: Nat, s: Nat, v: Nat,
              there: Eq[comes_to(g, b), True], same_block: Eq[b, p], same_index: Eq[j, h], goes: Eq[way(f, p, h, q), True],
              held: Eq[held_if(g.holding(s)(q), held_after(up_to(f.code(p), h + 1), s, g.holding(s)(p))), Has(v)]) -> Eq[
        left(nth(f.code(b), j), no_join, held_after(up_to(f.code(b), j), s, g.holding(s)(b)), s), Has(v)]:
    match same_block, same_index:
        case (Refl(), Refl()):
            entering = g.holding(s)(q)
            here = held_after(up_to(f.code(b), j + 1), s, g.holding(s)(b))
            open = not_apart_some(f, g, k, s, q, entering, Refl(), asked_there(entering, here, v, held))
            match jump(f, g, k, i, b, j, q, goes, there, open):
                case JumpIs(last, before, _):
                    return trans(sym(one_more(f.code(b), j, s, g.holding(s)(b), last_inside(f, b, j, last))), held_there(entering, here, v, held))


def flows_in(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], p: Nat, h: Nat, q: Nat, s: Nat, v: Nat,
             there: Eq[comes_to(g, p) and comes_to(g, q) and way(f, p, h, q), True], entering: Eq[g.holding(s)(q), Has(v)],
             phi: Held, at: Eq[phi_of(g.rows(s), q), phi]) -> Eq[
        over(phi, held_if(g.holding(s)(q), held_after(up_to(f.code(p), h + 1), s, g.holding(s)(p)))), Has(v)]:
    ok = slot_ok(f, g, k, s)
    match phi:
        case Has(y):
            return trans(sym(ok.joins(q)(y)(at)), entering)
        case Nothing():
            goes = band_right(comes_to(g, p) and comes_to(g, q), way(f, p, h, q), there)
            comes = band_left(comes_to(g, p), comes_to(g, q), band_left(comes_to(g, p) and comes_to(g, q), way(f, p, h, q), there))
            open = not_apart(world(f, g, k.ends, s), g.rows(s), k.starts(s), g.holding(s), ok, q, v, entering)
            return rewrite(entering, arriving(f, g, k, i, s, p, h, q, v, goes, comes, open, lambda before: ok.others(q)(v)(at)(entering).right(p)(before)))


def fit_flows(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], n: Place, m: Place, s: Nat, v: Nat, there: Eq[reached(f, g, n), True],
              goes: Eq[leads(f, n, m), True], held: Eq[holds_at(f, g, m, s), Has(v)]) -> Eq[
        left(instruction(f, n), lambda t: joins_at(g, n, t), holds_at(f, g, n, s), s), Has(v)]:
    match n, m:
        case (Inside(b, j), Inside(c, h)):
            inside = band_right(b == c and h == j + 1, h < count(f.code(b)), goes)
            places = band_left(b == c and h == j + 1, h < count(f.code(b)), goes)
            same_block = nat_eq_true(b, c, band_left(b == c, h == j + 1, places))
            next_one = nat_eq_true(h, j + 1, band_right(b == c, h == j + 1, places))
            here: Eq[held_after(up_to(f.code(b), j + 1), s, g.holding(s)(b)), Has(v)] = subst(
                lambda t: Eq[held_after(up_to(f.code(b), t), s, g.holding(s)(b)), Has(v)], next_one,
                subst(lambda t: Eq[held_after(up_to(f.code(t), h), s, g.holding(s)(t)), Has(v)], sym(same_block), held))
            within: Eq[j + 1 < count(f.code(b)), True] = subst(lambda t: Eq[t < count(f.code(b)), True], next_one, inside)
            return trans(sym(one_more(f.code(b), j, s, g.holding(s)(b), inside_of(f, b, j, within))), here)
        case (Inside(b, j), Between(p, h, q)):
            places_too = band_left(b == p and j == h, way(f, p, h, q), goes)
            return flows_out(f, g, k, i, b, j, p, h, q, s, v, there, nat_eq_true(b, p, band_left(b == p, j == h, places_too)),
                             nat_eq_true(j, h, band_right(b == p, j == h, places_too)), band_right(b == p and j == h, way(f, p, h, q), goes), held)
        case (Between(p, h, q), Inside(c, j)):
            first: Eq[holds_at(f, g, Inside(c, 0), s), Has(v)] = subst(
                lambda t: Eq[holds_at(f, g, Inside(c, t), s), Has(v)], nat_eq_true(j, 0, band_right(q == c, j == 0, goes)), held)
            in_target: Eq[g.holding(s)(c), Has(v)] = subst(
                lambda items: Eq[held_after(items, s, g.holding(s)(c)), Has(v)], before_first(f.code(c)), first)
            entering: Eq[g.holding(s)(q), Has(v)] = subst(
                lambda t: Eq[g.holding(s)(t), Has(v)], sym(nat_eq_true(q, c, band_left(q == c, j == 0, goes))), in_target)
            return flows_in(f, g, k, i, p, h, q, s, v, there, entering, phi_of(g.rows(s), q), Refl())
        case (Between(_, _, _), Between(_, _, _)):
            return impossible(goes)


def fit_first(f: Function, g: Promotion, i: Input[f, g], n: Place, starts: Eq[begins(f, n), True]) -> Eq[reached(f, g, n), True]:
    match n:
        case Between(_, _, _):
            return impossible(starts)
        case Inside(b, j):
            there: Eq[g.reachable(b), True] = subst(
                lambda t: Eq[g.reachable(t), True], sym(nat_eq_true(b, f.entry, band_left(b == f.entry, j == 0, starts))), i.entered)
            return or_left(g.reachable(b), g.apart(b), there)


def fit_next(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], n: Place, m: Place, there: Eq[reached(f, g, n), True],
             goes: Eq[leads(f, n, m), True]) -> Eq[reached(f, g, m), True]:
    match n, m:
        case (Inside(b, j), Inside(c, h)):
            same_block = nat_eq_true(b, c, band_left(b == c, h == j + 1, band_left(b == c and h == j + 1, h < count(f.code(b)), goes)))
            return subst(lambda t: Eq[comes_to(g, t), True], same_block, there)
        case (Inside(b, j), Between(p, h, q)):
            ways = band_right(b == p and j == h, way(f, p, h, q), goes)
            comes: Eq[comes_to(g, p), True] = subst(
                lambda t: Eq[comes_to(g, t), True], nat_eq_true(b, p, band_left(b == p, j == h, band_left(b == p and j == h, way(f, p, h, q), goes))), there)
            return both(both(comes, reaches(f, g, k, i, p, h, q, ways, comes)), ways)
        case (Between(p, h, q), Inside(c, j)):
            comes_too = band_right(comes_to(g, p), comes_to(g, q), band_left(comes_to(g, p) and comes_to(g, q), way(f, p, h, q), there))
            return subst(lambda t: Eq[comes_to(g, t), True], nat_eq_true(q, c, band_left(q == c, j == 0, goes)), comes_too)
        case (Between(_, _, _), Between(_, _, _)):
            return impossible(goes)


def fit_joined(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], n: Place, s: Nat, y: Nat, there: Eq[reached(f, g, n), True],
               joins: Eq[joins_at(g, n, s), Has(y)]) -> And[
        Eq[takes_at(g, n, y), holds_at(f, g, n, s)], Eq[some(holds_at(f, g, n, s)), True]]:
    match n:
        case Inside(_, _):
            return absurd(no_value(y, joins))
        case Between(p, h, q):
            ok = slot_ok(f, g, k, s)
            value = arrives_of(g.rows(s), q)(p)
            goes = band_right(comes_to(g, p) and comes_to(g, q), way(f, p, h, q), there)
            comes = band_left(comes_to(g, p), comes_to(g, q), band_left(comes_to(g, p) and comes_to(g, q), way(f, p, h, q), there))
            entering = ok.joins(q)(y)(joins)
            open = bor_right(q == f.entry, g.apart(q), ok.joins_free(q)(y)(joins))
            left_it_there = arriving(f, g, k, i, s, p, h, q, value, goes, comes, open, lambda before: ok.joins_take(q)(y)(p)(joins)(before))
            holds_it: Eq[holds_at(f, g, Between(p, h, q), s), Has(value)] = rewrite(entering, left_it_there)
            takes: Eq[takes_at(g, Between(p, h, q), y), Has(value)] = subst(
                lambda t: Eq[named(phi_of(g.rows(t), q), y, arrives_of(g.rows(t), q)(p)), Has(value)], sym(i.new_names(s)(q)(y)(joins).left),
                rewrite(joins, rewrite(nat_eq_refl(y), Refl())))
            return Both(trans(takes, sym(holds_it)), rewrite(holds_it, Refl()))


def named_is(phi: Held, name: Nat, value: Nat, yes: Eq[some(named(phi, name, value)), True]) -> Eq[phi, Has(name)]:
    match phi:
        case Nothing():
            return impossible(yes)
        case Has(other):
            match known(other == name):
                case Inl(this):
                    return cong(lambda t: Has(t), nat_eq_true(other, name, this))
                case Inr(no):
                    none: Eq[False, True] = subst(lambda c: Eq[some(Has(value) if c else Nothing()), True], no, yes)
                    return impossible(none)


def fit_brought(f: Function, g: Promotion, n: Place, y: Nat, takes: Eq[some(takes_at(g, n, y)), True]) -> JoinsAt[program(f), planned(f, g), n, y]:
    match n:
        case Inside(_, _):
            return impossible(takes)
        case Between(p, h, q):
            return JoinsIt(g.slot_of(y), named_is(phi_of(g.rows(g.slot_of(y)), q), y, arrives_of(g.rows(g.slot_of(y)), q)(p), takes))


def fit_loads(f: Function, g: Promotion, k: Checked[f, g], n: Place, s: Nat, y: Nat, here: Eq[instruction(f, n), Load(s, y)]) -> Takes[
        program(f), planned(f, g), n, s, y]:
    match n:
        case Between(_, _, _):
            return impossible(here)
        case Inside(b, j):
            return TakesIt(
                g.replacement(y),
                load_is(f.code(b), s, g.replacement, Nothing(), [], g.holding(s)(b), k.ends(s)(b), k.expects(s)(b), k.scanned(s)(b),
                        expected_in(f, g, k, s, b), j, y, here),
                resolved_is(g.replacement, g.final, k.removed, k.names_resolved, y, k.all_removed(b)(j)(s)(y)(here)))


def own_at(f: Function, g: Promotion, i: Input[f, g], n: Place, s: Nat, y: Nat, slot: Eq[g.slot_of(y), s], is_new: Eq[f.new(y), True],
           wrote_it: Eq[writes(program(f), planned(f, g), n, y), True]) -> Eq[joins_at(g, n, s), Has(y)]:
    old = i.new_written(n)(y)(is_new)
    match n:
        case Inside(b, j):
            return absurd(clash(wrote(nth(f.code(b), j), lambda t: Nothing(), y), wrote_it, old))
        case Between(p, h, q):
            match or_cases(some(takes_at(g, Between(p, h, q), y)), f.old_phi(q)(y), wrote_it):
                case Inr(given):
                    return absurd(clash(f.old_phi(q)(y), given, old))
                case Inl(takes):
                    return subst(lambda t: Eq[phi_of(g.rows(t), q), Has(y)], slot,
                                 named_is(phi_of(g.rows(g.slot_of(y)), q), y, arrives_of(g.rows(g.slot_of(y)), q)(p), takes))


def fit_own(f: Function, g: Promotion, i: Input[f, g], n: Place, m: Place, s: Nat, y: Nat, joins: Eq[joins_at(g, m, s), Has(y)],
            wrote_it: Eq[writes(program(f), planned(f, g), n, y), True]) -> Eq[joins_at(g, n, s), Has(y)]:
    match m:
        case Inside(_, _):
            return absurd(no_value(y, joins))
        case Between(_, _, q):
            names = i.new_names(s)(q)(y)(joins)
            return own_at(f, g, i, n, s, y, names.left, names.right, wrote_it)


def fit_fresh(f: Function, g: Promotion, i: Input[f, g], n: Place, y: Nat, takes: Eq[some(takes_at(g, n, y)), True]) -> Eq[f.new(y), True]:
    match n:
        case Inside(_, _):
            return impossible(takes)
        case Between(p, h, q):
            return i.new_names(g.slot_of(y))(q)(y)(named_is(
                phi_of(g.rows(g.slot_of(y)), q), y, arrives_of(g.rows(g.slot_of(y)), q)(p), takes)).right


def fits(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g]) -> Fits[program(f), planned(f, g)]:
    """An accepted plan has what the theorem about the values of slots asks for."""
    return FitsIt(
        lambda n: lambda starts: fit_first(f, g, i, n, starts),
        lambda n: lambda m: lambda there: lambda goes: fit_next(f, g, k, i, n, m, there, goes),
        lambda n: lambda s: lambda v: lambda starts: lambda held: fit_begins(f, g, k, n, s, v, starts, held),
        lambda n: lambda m: lambda s: lambda v: lambda there: lambda goes: lambda held: fit_flows(f, g, k, i, n, m, s, v, there, goes, held),
        lambda n: lambda s: lambda y: lambda there: lambda joins: fit_joined(f, g, k, i, n, s, y, there, joins),
        lambda n: lambda y: lambda takes: fit_brought(f, g, n, y, takes),
        lambda n: lambda s: lambda y: lambda there: lambda here: fit_loads(f, g, k, n, s, y, here),
        i.stays, i.constant, i.nowhere, i.dominated, i.single,
        lambda n: lambda m: lambda s: lambda y: lambda joins: lambda wrote_it: fit_own(f, g, i, n, m, s, y, joins, wrote_it),
        lambda n: lambda y: lambda takes: fit_fresh(f, g, i, n, y, takes),
        i.old_names)


# -- the theorem ------------------------------------------------------------------------

def same_function(f: Function, g: Promotion, k: Checked[f, g], i: Input[f, g], tells: Fn[list[Nat], Nat, Nat], goes: Fn[list[Nat], Place],
                  env: Fn[Nat, Nat], rounds_run: Nat) -> And[
        Eq[way_with(program(f), tells, goes, env, Inside(f.entry, 0), rounds_run),
           way_without(program(f), planned(f, g), tells, goes, env, Inside(f.entry, 0), rounds_run)],
        Eq[before_it(program(f), tells, env, way_with(program(f), tells, goes, env, Inside(f.entry, 0), rounds_run)).seen,
           after_it(program(f), planned(f, g), tells, env, way_without(program(f), planned(f, g), tells, goes, env, Inside(f.entry, 0), rounds_run)).seen]]:
    """After any number of instructions both functions came the same way and read the same values.

    ``tells`` and ``goes`` are any functions of all that was read: what the other
    instructions give, the memory outside the slots included, and where a jump leads."""
    start = both(nat_eq_refl(f.entry), nat_eq_refl(0))
    w = fits(f, g, k, i)
    return Both(same_way(program(f), planned(f, g), w, tells, goes, env, Inside(f.entry, 0), rounds_run, start),
                same_program(program(f), planned(f, g), w, tells, goes, env, Inside(f.entry, 0), rounds_run, start))


def unused(w_befores: Fn[Nat, list[Nat]], reachable: Fn[Nat, Bool], apart: Fn[Nat, Bool], entry: Nat, unwritten: Nat) -> Eq[
        check(Knows(lambda b: Nothing(), w_befores, reachable, apart, entry, unwritten), 1, [], []), Going(lambda b: Nothing(), [])]:
    """A number that is no slot of the function is accepted too."""
    return Refl()
