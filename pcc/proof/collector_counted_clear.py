"""The clearing of a counted object, by the runtime's own visitor.

``clears_counted`` says that the walk of an object that is given up is the visit
that the theorems about the disposal speak of. Each slot that names an object is
emptied once, the object loses one count for it, and no other word changes.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import suc_add, zero_add
from pcc.proof.collector_clear import (
    Clears, CutChild, CutEnd, Cuts, Pays, Tagged, clear_all, clears_slots, cut, frees, joined, pays_first, plus, second_false,
)
from pcc.proof.collector_counted_slots import slot_at, walk
from pcc.proof.collector_counted_walk import (
    Leaves, Sane, after_slots, child_of, fill_child, fill_word, holds, in_front, is_word, kids, one_further, reported, same_done,
    same_word, walks_all, within, word_at,
)
from pcc.proof.collector_disposal_source import pcc_gc_backend0_clear_slot
from pcc.proof.collector_ground import Ground, Keeps, Kept, Parted
from pcc.proof.collector_hold import both_false, left_false
from pcc.proof.collector_refinement import differ
from pcc.proof.memory import At, Done, Field, Flags, Memory, Null, Out, Ptr, Slot, State, World, visit_slots
from pcc.proof.prelude import Cons, Empty, Eq, List, Nil, Refl, Tt, Unit, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, impossible, linear, nonneg, suc


# -- the clearing ------------------------------------------------------------

def gone_too(
    m: Memory, b: Nat, start: Nat, i: Nat, n: Nat, done: Fn[Nat, Nat, Bool],
) -> Fn[Nat, Nat, Bool]:
    """The slots in ``done`` and those among these ``n`` that name an object."""
    match n:
        case 0:
            return done
        case _:
            return gone_too(m, b, start, suc(i), n - 1, plus(done, b, start + i * 8) if holds(word_at(m, b, start, i)) else done)


class Owned[s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, start: Nat, all: Nat](Data):
    """The layout of a counted object, as the disposal needs it."""


@dataclass(frozen=True)
class Owns[s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, start: Nat, all: Nat](Owned[s, done, b, start, all]):
    sane: Sane(s.base, b, start, all)
    spots: Pi[Nat, lambda j: Fn[Eq[j < all, True], Eq[holds(word_at(s.base, b, start, j)), True], Eq[s.spot(b)(start + j * 8), True]]]
    fresh: Pi[Nat, lambda j: Fn[Eq[j < all, True], Eq[done(b)(start + j * 8), False]]]
    things: Pi[Nat, lambda j: Fn[
        Eq[j < all, True], Eq[holds(word_at(s.base, b, start, j)), True], Eq[s.thing(child_of(word_at(s.base, b, start, j))), True]
    ]]
    node: Eq[s.k.is_node(b), False]
    count: Pi[Nat, lambda j: Fn[Eq[j < all, True], Eq[s.thing(b) and start + j * 8 == 0, False]]]


def choose_cuts(
    s: Ground, done: Fn[Nat, Nat, Bool], c: Bool, slot: Slot, slots: List[Slot], child: Nat, below: List[Nat], b: Nat, o: Nat,
    rest: Fn[Fn[Nat, Nat, Bool], Fn[Nat, Nat, Bool]],
    yes: Fn[Eq[c, True], Cuts[s, done, Cons(slot, slots), Cons(child, below), rest(plus(done, b, o))]],
    no: Fn[Eq[c, False], Cuts[s, done, slots, below, rest(done)]],
) -> Cuts[s, done, Cons(slot, slots) if c else slots, Cons(child, below) if c else below, rest(plus(done, b, o) if c else done)]:
    match c:
        case True:
            return yes(Refl())
        case False:
            return no(Refl())


def far_apart(start: Nat, i: Nat, j: Nat, more: Eq[i < j, True], same: Eq[start + j * 8, start + i * 8]) -> Empty:
    return linear(more, same)


def still_fresh(
    done: Fn[Nat, Nat, Bool], b: Nat, start: Nat, i: Nat, j: Nat, more: Eq[i < j, True], fresh: Eq[done(b)(start + j * 8), False],
) -> Eq[plus(done, b, start + i * 8)(b)(start + j * 8), False]:
    return both_false(done(b)(start + j * 8), b == b and start + j * 8 == start + i * 8, fresh, second_false(
        b == b, start + j * 8 == start + i * 8, differ(start + j * 8, start + i * 8, lambda same: far_apart(start, i, j, more, same))
    ))


def itself(i: Nat) -> Eq[i <= i, True]:
    return linear()


def below(i: Nat, j: Nat, e: Eq[suc(i) <= j, True]) -> Eq[i < j, True]:
    return linear(e)


def low(i: Nat, j: Nat, e: Eq[suc(i) <= j, True]) -> Eq[i <= j, True]:
    return linear(e)


def cuts_reported(
    s: Ground, b: Nat, start: Nat, all: Nat, sane: Sane(s.base, b, start, all),
    spots: Pi[Nat, lambda j: Fn[Eq[j < all, True], Eq[holds(word_at(s.base, b, start, j)), True], Eq[s.spot(b)(start + j * 8), True]]],
    things: Pi[Nat, lambda j: Fn[
        Eq[j < all, True], Eq[holds(word_at(s.base, b, start, j)), True], Eq[s.thing(child_of(word_at(s.base, b, start, j))), True]
    ]],
    done: Fn[Nat, Nat, Bool], i: Nat, n: Nat, size: Eq[all, i + n],
    fresh: Pi[Nat, lambda j: Fn[Eq[i <= j, True], Eq[j < all, True], Eq[done(b)(start + j * 8), False]]],
) -> Cuts[s, done, reported(s.base, b, start, i, n), kids(s.base, b, start, i, n), gone_too(s.base, b, start, i, n, done)]:
    """Each slot that names an object comes once."""
    match n:
        case 0:
            return CutEnd()
        case _:
            return choose_cuts(
                s, done, holds(word_at(s.base, b, start, i)), Field(slot_at(b, start, i), nonneg(1)), reported(s.base, b, start, suc(i), n - 1),
                child_of(word_at(s.base, b, start, i)), kids(s.base, b, start, suc(i), n - 1), b, start + i * 8,
                lambda done: gone_too(s.base, b, start, suc(i), n - 1, done),
                lambda yes: CutChild(
                    Refl(), spots(i)(in_front(i, n - 1, all, size))(yes), fresh(i)(itself(i))(in_front(i, n - 1, all, size)),
                    fill_child(word_at(s.base, b, start, i), sane(i)(in_front(i, n - 1, all, size)), yes),
                    things(i)(in_front(i, n - 1, all, size))(yes),
                    cuts_reported(
                        s, b, start, all, sane, spots, things, plus(done, b, start + i * 8), suc(i), n - 1, one_further(i, n - 1, all, size),
                        lambda j: lambda more: lambda here: still_fresh(done, b, start, i, j, below(i, j, more), fresh(j)(low(i, j, more))(here)),
                    ),
                ),
                lambda no: cuts_reported(
                    s, b, start, all, sane, spots, things, done, suc(i), n - 1, one_further(i, n - 1, all, size),
                    lambda j: lambda more: lambda here: fresh(j)(low(i, j, more))(here),
                ),
            )


# -- the first slots of an object --------------------------------------------

def put_child(c: Bool, x: Nat, a: List[Nat], b: List[Nat], all: List[Nat], e: Eq[all, joined(a, b)]) -> Eq[
    Cons(x, all) if c else all, joined(Cons(x, a) if c else a, b)
]:
    match c, e:
        case (True, Refl()):
            return Refl()
        case (False, Refl()):
            return Refl()


def kids_from(m: Memory, b: Nat, start: Nat, i: Nat, j: Nat, n: Nat, e: Eq[i, j]) -> Eq[kids(m, b, start, i, n), kids(m, b, start, j, n)]:
    match e:
        case Refl():
            return Refl()


def kids_split(m: Memory, b: Nat, start: Nat, i: Nat, n: Nat, k: Nat) -> Eq[
    kids(m, b, start, i, n + k), joined(kids(m, b, start, i, n), kids(m, b, start, i + n, k))
]:
    match n:
        case 0:
            return cong(lambda k: kids(m, b, start, i, k), zero_add(k))
        case _:
            return trans(
                cong(lambda n: kids(m, b, start, i, n), suc_add(n - 1, k)),
                put_child(
                    holds(word_at(m, b, start, i)), child_of(word_at(m, b, start, i)), kids(m, b, start, suc(i), n - 1),
                    kids(m, b, start, i + n, k), kids(m, b, start, suc(i), (n - 1) + k),
                    trans(kids_split(m, b, start, suc(i), n - 1, k), cong(
                        lambda more: joined(kids(m, b, start, suc(i), n - 1), more), kids_from(m, b, start, suc(i) + (n - 1), i + n, k, suc_add(i, n - 1))
                    )),
                ),
            )


def pays_same(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], a: List[Nat], b: List[Nat], e: Eq[a, b], pays: Pays(d, counts, a)) -> Pays(d, counts, b):
    match e:
        case Refl():
            return pays


def pays_part(
    d: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, b: Nat, start: Nat, all: Nat, j: Nat, k: Nat, size: Eq[j + k, all],
    pays: Pays(d, counts, kids(m, b, start, 0, all)),
) -> Pays(d, counts, kids(m, b, start, 0, j)):
    """What pays for all slots pays for the first of them."""
    match size:
        case Refl():
            return pays_first(d, counts, kids(m, b, start, 0, j), kids(m, b, start, 0 + j, k), pays_same(
                d, counts, kids(m, b, start, 0, j + k), joined(kids(m, b, start, 0, j), kids(m, b, start, 0 + j, k)),
                kids_split(m, b, start, 0, j, k), pays,
            ))


def within_all(j: Nat, all: Nat, here: Eq[j < all, True]) -> Eq[j <= all, True]:
    return linear(here)


def rest_of(j: Nat, all: Nat, here: Eq[j <= all, True]) -> Eq[j + monus(all, j), all]:
    match j, all:
        case (0, _):
            return zero_add(all)
        case (_, 0):
            return impossible(here)
        case (_, _):
            return trans(suc_add(j - 1, monus(all - 1, j - 1)), cong(lambda n: suc(n), rest_of(j - 1, all - 1, here)))


# -- the walk ----------------------------------------------------------------

def shifted(i: Nat, n: Nat, j: Nat, e: Eq[i + suc(n) <= j, True]) -> Eq[suc(i) + n <= j, True]:
    return linear(e)


def in_order(i: Nat, n: Nat, j: Nat, e: Eq[i + suc(n) <= j, True]) -> Eq[i < j, True]:
    return linear(e)


def from_zero(j: Nat) -> Eq[0 + j <= j, True]:
    return linear()


def either_fresh(
    c: Bool, done: Fn[Nat, Nat, Bool], b: Nat, start: Nat, i: Nat, j: Nat, more: Eq[i < j, True], fresh: Eq[done(b)(start + j * 8), False],
) -> Eq[(plus(done, b, start + i * 8) if c else done)(b)(start + j * 8), False]:
    match c:
        case True:
            return still_fresh(done, b, start, i, j, more, fresh)
        case False:
            return fresh


def words_of(
    s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, start: Nat, all: Nat, owned: Owned[s, done, b, start, all], j: Nat, here: Eq[j < all, True],
) -> Eq[is_word(word_at(s.base, b, start, j)), True]:
    match owned:
        case Owns(sane, _, _, _, _, _):
            return fill_word(word_at(s.base, b, start, j), sane(j)(here))

def clearing(w: World) -> Fn[Memory, Ptr, Int, Out[Unit]]:
    return lambda m: lambda slot: lambda role: pcc_gc_backend0_clear_slot(w, m, slot, role, Null())


def later_fresh(
    s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, start: Nat, all: Nat, i: Nat, n: Nat, j: Nat, before: Eq[i + n <= j, True],
    fresh: Eq[done(b)(start + j * 8), False],
) -> Eq[gone_too(s.base, b, start, i, n, done)(b)(start + j * 8), False]:
    """A slot that the walk has not reached is not cleared."""
    match n:
        case 0:
            return fresh
        case _:
            return later_fresh(
                s, plus(done, b, start + i * 8) if holds(word_at(s.base, b, start, i)) else done, b, start, all, suc(i), n - 1, j,
                shifted(i, n - 1, j, before),
                either_fresh(holds(word_at(s.base, b, start, i)), done, b, start, i, j, in_order(i, n - 1, j, before), fresh),
            )


def clear_still(
    s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory, b: Nat,
    start: Nat, all: Nat, apart: Parted[s], kept: Kept[cut(s, done), g, counts, m], subset: Eq[s.base.globals(0), State(active)],
    tags: Tagged[s, kind], owned: Owned[s, done, b, start, all],
    pays: Pays(lambda v: frees(s.k, active, g, kind, v), counts, kids(s.base, b, start, 0, all)), j: Nat, now: Memory,
    here: Eq[j < all, True], reached: Eq[after_slots(clearing(s.w), s.base, m, b, start, j), Done(now, Tt())],
) -> Eq[word_at(now, b, start, j), word_at(s.base, b, start, j)]:
    match owned:
        case Owns(sane, spots, fresh, things, node, count):
            match clears_slots(
                s, done, gone_too(s.base, b, start, 0, j, done), active, g, kind, counts, m, reported(s.base, b, start, 0, j),
                kids(s.base, b, start, 0, j), apart, kept, subset, tags,
                cuts_reported(
                    s, b, start, j, lambda i: lambda low: sane(i)(within(i, j, all, low, here)),
                    lambda i: lambda low: spots(i)(within(i, j, all, low, here)), lambda i: lambda low: things(i)(within(i, j, all, low, here)),
                    done, 0, j, sym(zero_add(j)), lambda i: lambda _: lambda low: fresh(i)(within(i, j, all, low, here)),
                ),
                pays_part(
                    lambda v: frees(s.k, active, g, kind, v), counts, s.base, b, start, all, j, monus(all, j), rest_of(j, all, within_all(j, all, here)), pays
                ),
            ):
                case Clears(after, ended, Keeps(_, _, same, _, _, _)):
                    return same_word(
                        after, now, b, start + j * 8, word_at(s.base, b, start, j), same_done(after, now, trans(sym(ended), reached)),
                        same(b)(start + j * 8)(both_false(
                            s.k.is_node(b) and start + j * 8 == 16,
                            (s.thing(b) and start + j * 8 == 0) or (s.spot(b)(start + j * 8) and gone_too(s.base, b, start, 0, j, done)(b)(start + j * 8)),
                            left_false(s.k.is_node(b), start + j * 8 == 16, node),
                            both_false(
                                s.thing(b) and start + j * 8 == 0,
                                s.spot(b)(start + j * 8) and gone_too(s.base, b, start, 0, j, done)(b)(start + j * 8), count(j)(here),
                                second_false(
                                    s.spot(b)(start + j * 8), gone_too(s.base, b, start, 0, j, done)(b)(start + j * 8),
                                    later_fresh(s, done, b, start, all, 0, j, j, from_zero(j), fresh(j)(here)),
                                ),
                            ),
                        )),
                    )


def clears_counted(
    s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory, b: Nat,
    start: Nat, all: Nat, apart: Parted[s], kept: Kept[cut(s, done), g, counts, m], subset: Eq[s.base.globals(0), State(active)],
    tags: Tagged[s, kind], owned: Owned[s, done, b, start, all],
    pays: Pays(lambda v: frees(s.k, active, g, kind, v), counts, kids(s.base, b, start, 0, all)),
) -> Eq[walk(clearing(s.w), m, b, start, 0, all), clear_all(s.w, m, reported(s.base, b, start, 0, all))]:
    """The last pass: every slot that names an object is emptied, and none twice."""
    return walks_all(clearing(s.w), s.base, m, b, start, all, Leaves(
        lambda j: lambda here: words_of(s, done, b, start, all, owned, j, here),
        lambda j: lambda now: lambda here: lambda reached: clear_still(
            s, done, active, g, kind, counts, m, b, start, all, apart, kept, subset, tags, owned, pays, j, now, here, reached
        ),
    ))
