"""The batch of a disposal as it lies in memory at the start, and as the clearing leaves it."""
from __future__ import annotations

from pcc.proof.collector_disposal_kind import deferred_kind

from dataclasses import dataclass

from pcc.proof.collector_batch import at
from pcc.proof.collector_clear import (
    Tagged, cut, cut_free, joined, kids_alive, kids_dead, kids_of, tag_now, washed, washed_at, washed_unmarked,
)
from pcc.proof.collector_free import Entered, Entry, Trip, TripBlank, TripEnd, TripFreed, TripGone, TripLeft
from pcc.proof.collector_ground import Ground, Keeps, Kept, Parted, Site, touched
from pcc.proof.collector_hold import (
    Spread, SpreadBlank, SpreadEnd, SpreadGone, SpreadObject, index_of, link_now, node_free, over, state_now,
)
from pcc.proof.collector_refinement import Layout, branch, otherwise
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_settle import freed_out, left_of, stays_in
from pcc.proof.collector_yard import (
    Ending, EndingBorrowed, EndingClass, EndingEmpty, EndingNil, Fence, Yard, joins,
)
from pcc.proof.memory import At, Field, Flags, Link, Memory, Null, Ptr, Slot, is_null, is_tagged
from pcc.proof.prelude import Cons, Eq, Just, List, Maybe, Nil, Nothing, Refl, cong, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, nonneg, suc


class Job(Data):
    """One disposal."""


@dataclass(frozen=True)
class Duty(Job):
    """``cleared`` names the slots that the clearing empties, ``freed`` the objects that the loop frees.

    ``bases`` are the classes that an object refers to outside its owned slots.
    """

    s: Ground
    kind: Fn[Nat, Int]
    desk: Nat
    bag: Nat
    start: Nat
    cleared: Fn[Nat, Nat, Bool]
    freed: Fn[Nat, Bool]
    bases: Fn[Nat, List[Nat]]


def yard(j: Job, m: Memory) -> Yard:
    """The place of the freeing loop, which begins with ``m``."""
    return Fence(Site(j.s.w, j.s.k, j.s.thing, j.s.spot, m), j.kind, j.desk, j.bag)


# -- the memory at the start -------------------------------------------------

class Closing[j: Job, u: Nat, slots: List[Slot], kids: List[Nat]](Data):
    """The slots of a freed object: its owned ones are cleared, ``kids`` are the classes in the others."""


@dataclass(frozen=True)
class ClosingNil[j: Job, u: Nat](Closing[j, u, Nil(), Nil()]):
    pass


@dataclass(frozen=True)
class ClosingBorrowed[j: Job, u: Nat, place: Ptr, role: Int, slots: List[Slot], kids: List[Nat]](
    Closing[j, u, Cons(Field(place, role), slots), kids]
):
    owned: Eq[role == nonneg(1), False]
    base: Eq[role == nonneg(2), False]
    more: Closing[j, u, slots, kids]


@dataclass(frozen=True)
class ClosingCut[j: Job, u: Nat, b: Nat, o: Nat, role: Int, slots: List[Slot], kids: List[Nat]](
    Closing[j, u, Cons(Field(At(b, o), role), slots), kids]
):
    owned: Eq[role == nonneg(1), True]
    here: Eq[j.s.spot(b)(o) and j.cleared(b)(o), True]
    mine: Eq[b == u or not j.s.thing(b), True]
    apart: Eq[(j.s.thing(b) and o == 0) or (b == j.desk or b == j.bag), False]
    more: Closing[j, u, slots, kids]


@dataclass(frozen=True)
class ClosingBlank[j: Job, u: Nat, b: Nat, o: Nat, role: Int, slots: List[Slot], kids: List[Nat]](
    Closing[j, u, Cons(Field(At(b, o), role), slots), kids]
):
    """A base slot that names no object."""
    q: Ptr
    base: Eq[role == nonneg(1) or role == nonneg(2), True]
    mine: Eq[b == u or not j.s.thing(b), True]
    apart: Eq[(j.s.thing(b) and o == 0) or (b == j.desk or b == j.bag), False]
    stays: Eq[touched(j.s, b, o), False]
    word: Eq[j.s.base.heap(b)(o), Link(q)]
    plain: Eq[is_null(q) or is_tagged(q), True]
    more: Closing[j, u, slots, kids]


@dataclass(frozen=True)
class ClosingClass[j: Job, u: Nat, b: Nat, o: Nat, role: Int, c: Nat, slots: List[Slot], kids: List[Nat]](
    Closing[j, u, Cons(Field(At(b, o), role), slots), Cons(c, kids)]
):
    owned: Eq[role == nonneg(1), False]
    base: Eq[role == nonneg(2), True]
    mine: Eq[b == u or not j.s.thing(b), True]
    apart: Eq[(j.s.thing(b) and o == 0) or (b == j.desk or b == j.bag), False]
    stays: Eq[touched(j.s, b, o), False]
    word: Eq[j.s.base.heap(b)(o), Link(At(c, 0))]
    thing: Eq[j.s.thing(c), True]
    tag: Eq[deferred_kind(j.kind(c)), True]
    more: Closing[j, u, slots, kids]


class Laid[j: Job, g: Fn[Nat, Flags], i: Nat, u: Nat](Data):
    """The entry at index ``i``: a node with its object."""


@dataclass(frozen=True)
class Lays[j: Job, g: Fn[Nat, Flags], i: Nat, u: Nat](Laid[j, g, i, u]):
    known: Eq[j.s.k.tracked(u), True]
    word: Eq[j.s.base.heap(j.desk)(j.start + i * 8), Link(At(j.s.k.node(u), 0))]
    owner: Eq[j.s.base.heap(j.s.k.node(u))(0), Link(At(u, 0))]
    choice: Eq[unmarked(g(u)) and not (deferred_kind(j.kind(u))), j.freed(u)]
    node: Eq[j.s.thing(j.s.k.node(u)), False]
    away: Eq[j.s.k.node(u) == j.desk or j.s.k.node(u) == j.bag, False]
    thing: Eq[j.s.thing(u), True]
    out: Eq[u == j.desk or u == j.bag, False]


class Plan[j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], final: Fn[Nat, Bool]](Data):
    """The batch from index ``i`` on. The objects ``off`` came earlier and are freed, ``final`` are all of them."""


@dataclass(frozen=True)
class PlanEnd[j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat](Plan[j, g, off, i, Nil(), off]):
    pass


@dataclass(frozen=True)
class PlanBlank[j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, rest: List[Maybe[Nat]], final: Fn[Nat, Bool]](
    Plan[j, g, off, i, Cons(Nothing(), rest), final]
):
    word: Eq[j.s.base.heap(j.desk)(j.start + i * 8), Link(Null())]
    more: Plan[j, g, off, suc(i), rest, final]


@dataclass(frozen=True)
class PlanGone[j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, rest: List[Maybe[Nat]], final: Fn[Nat, Bool]](
    Plan[j, g, off, i, Cons(Nothing(), rest), final]
):
    """A node whose object is gone."""
    n: Nat
    word: Eq[j.s.base.heap(j.desk)(j.start + i * 8), Link(At(n, 0))]
    empty: Eq[j.s.base.heap(n)(0), Link(Null())]
    stays: Eq[touched(j.s, n, 0), False]
    node: Eq[j.s.thing(n), False]
    away: Eq[n == j.desk or n == j.bag, False]
    more: Plan[j, g, off, suc(i), rest, final]


@dataclass(frozen=True)
class PlanLeft[j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, u: Nat, rest: List[Maybe[Nat]], final: Fn[Nat, Bool]](
    Plan[j, g, off, i, Cons(Just(u), rest), final]
):
    laid: Laid[j, g, i, u]
    stays: Eq[j.freed(u), False]
    fresh: Eq[off(u), False]
    more: Plan[j, g, off, suc(i), rest, final]


@dataclass(frozen=True)
class PlanFreed[j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, u: Nat, rest: List[Maybe[Nat]], final: Fn[Nat, Bool]](
    Plan[j, g, off, i, Cons(Just(u), rest), final]
):
    laid: Laid[j, g, i, u]
    goes: Eq[j.freed(u), True]
    plain: Eq[deferred_kind(j.kind(u)), False]
    fresh: Eq[off(u), False]
    closing: Closing[j, u, j.s.w.slots_of(At(u, 0)), j.bases(u)]
    more: Plan[j, g, joins(off, u), suc(i), rest, final]


def nodes_of(k: Layout, freed: Fn[Nat, Bool], items: List[Maybe[Nat]]) -> List[Nat]:
    """The nodes of the objects that the loop frees."""
    match items:
        case Nil():
            return Nil()
        case Cons(Nothing(), rest):
            return nodes_of(k, freed, rest)
        case Cons(Just(u), rest):
            return Cons(k.node(u), nodes_of(k, freed, rest)) if freed(u) else nodes_of(k, freed, rest)


# -- as the clearing reads it ------------------------------------------------

def spread_of(
    j: Job, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], final: Fn[Nat, Bool], plan: Plan[j, g, off, i, items, final],
) -> Spread[j.s, j.desk, j.start, i, items]:
    match items, plan:
        case (Nil(), PlanEnd()):
            return SpreadEnd()
        case (Cons(Nothing(), rest), PlanBlank(word, more)):
            return SpreadBlank(word, spread_of(j, g, off, suc(i), rest, final, more))
        case (Cons(Nothing(), rest), PlanGone(n, word, empty, stays, _, _, more)):
            return SpreadGone(n, word, empty, stays, spread_of(j, g, off, suc(i), rest, final, more))
        case (Cons(Just(u), rest), PlanLeft(Lays(known, word, owner, _, _, _, _, _), _, _, more)):
            return SpreadObject(known, word, owner, spread_of(j, g, off, suc(i), rest, final, more))
        case (Cons(Just(u), rest), PlanFreed(Lays(known, word, owner, _, _, _, _, _), _, _, _, _, more)):
            return SpreadObject(known, word, owner, spread_of(j, g, joins(off, u), suc(i), rest, final, more))


# -- as the clearing leaves it -----------------------------------------------

def marks_stay(g: Fn[Nat, Flags], items: List[Maybe[Nat]], v: Nat) -> Eq[unmarked(over(lambda f: washed(f), g, items)(v)), unmarked(g(v))]:
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return marks_stay(g, rest, v)
        case Cons(Just(u), rest):
            return trans(
                marks_stay(at(u, washed(g(u)), g), rest, v), washed_at(lambda f: unmarked(f), g, u, v, washed_unmarked(g(u)))
            )


def emptied_word(
    s: Ground, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, b: Nat, o: Nat, kept: Kept[s, g, counts, m], here: Eq[s.spot(b)(o), True],
) -> Eq[m.heap(b)(o), Link(Null())]:
    match kept:
        case Keeps(_, _, _, _, _, empty):
            return empty(b)(o)(here)


def owned_first(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def ending_of(
    j: Job, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, slots: List[Slot], kids: List[Nat],
    kept: Kept[cut(j.s, j.cleared), g, counts, m], closing: Closing[j, u, slots, kids],
) -> Ending[yard(j, m), u, slots, kids]:
    match slots, closing:
        case (Nil(), ClosingNil()):
            return EndingNil()
        case (Cons(Field(_, _), rest), ClosingBorrowed(owned, base, more)):
            return EndingBorrowed(owned, base, ending_of(j, g, counts, m, u, rest, kids, kept, more))
        case (Cons(Field(At(b, o), role), rest), ClosingCut(owned, here, mine, apart, more)):
            return EndingEmpty(
                Null(), owned_first(role == nonneg(1), role == nonneg(2), owned), mine, apart,
                emptied_word(cut(j.s, j.cleared), g, counts, m, b, o, kept, here), Refl(), ending_of(j, g, counts, m, u, rest, kids, kept, more),
            )
        case (Cons(Field(At(b, o), role), rest), ClosingBlank(q, base, mine, apart, stays, word, plain, more)):
            return EndingEmpty(
                q, base, mine, apart,
                link_now(cut(j.s, j.cleared), g, counts, m, b, o, Link(q), kept, cut_free(j.s, j.cleared, b, o, stays), word), plain,
                ending_of(j, g, counts, m, u, rest, kids, kept, more),
            )
        case (Cons(Field(At(b, o), role), rest), ClosingClass(owned, base, mine, apart, stays, word, thing, tag, more)):
            match kids:
                case Cons(c, others):
                    return EndingClass(
                        owned, base, mine, apart,
                        link_now(cut(j.s, j.cleared), g, counts, m, b, o, Link(At(c, 0)), kept, cut_free(j.s, j.cleared, b, o, stays), word),
                        thing, tag, ending_of(j, g, counts, m, u, rest, others, kept, more),
                    )


def entry_of(
    j: Job, g: Fn[Nat, Flags], now: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, i: Nat, u: Nat, apart: Parted[j.s],
    tags: Tagged[j.s, j.kind], desk: Pi[Nat, lambda o: Eq[touched(j.s, j.desk, o), False]], kept: Kept[cut(j.s, j.cleared), now, counts, m],
    laid: Laid[j, g, i, u],
) -> Entered[yard(j, m), j.start, now, i, u]:
    match laid:
        case Lays(known, word, owner, _, node, away, thing, out):
            return Entry(
                link_now(
                    cut(j.s, j.cleared), now, counts, m, j.desk, j.start + i * 8, Link(At(j.s.k.node(u), 0)), kept,
                    cut_free(j.s, j.cleared, j.desk, j.start + i * 8, desk(j.start + i * 8)), word,
                ),
                link_now(
                    cut(j.s, j.cleared), now, counts, m, j.s.k.node(u), 0, Link(At(u, 0)), kept,
                    cut_free(j.s, j.cleared, j.s.k.node(u), 0, node_free(j.s, j.s.k.node(u), apart, index_of(j.s, apart, u, known))), owner,
                ),
                state_now(cut(j.s, j.cleared), now, counts, m, u, kept, known), tag_now(j.s, j.cleared, now, j.kind, counts, m, u, kept, tags, thing),
                node, away, thing, out,
            )


def choice_now(
    j: Job, g: Fn[Nat, Flags], now: Fn[Nat, Flags], i: Nat, u: Nat, b: Bool, marks: Pi[Nat, lambda v: Eq[unmarked(now(v)), unmarked(g(v))]],
    laid: Laid[j, g, i, u], e: Eq[j.freed(u), b],
) -> Eq[unmarked(now(u)) and not (deferred_kind(j.kind(u))), b]:
    match laid:
        case Lays(_, _, _, choice, _, _, _, _):
            return trans(cong(lambda x: x and not (deferred_kind(j.kind(u))), marks(u)), trans(choice, e))


def retitled(
    y: Yard, start: Nat, g: Fn[Nat, Flags], off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]], end: Fn[Nat, Bool], nodes: List[Nat],
    nodes2: List[Nat], left: List[Nat], left2: List[Nat], kids: List[Nat], kids2: List[Nat], a: Eq[nodes2, nodes], b: Eq[left2, left],
    c: Eq[kids2, kids], trip: Trip[y, start, g, off, i, items, nodes, left, kids, end],
) -> Trip[y, start, g, off, i, items, nodes2, left2, kids2, end]:
    match a, b, c:
        case (Refl(), Refl(), Refl()):
            return trip


def node_in(k: Layout, freed: Fn[Nat, Bool], u: Nat, rest: List[Maybe[Nat]], yes: Eq[freed(u), True]) -> Eq[
    nodes_of(k, freed, Cons(Just(u), rest)), Cons(k.node(u), nodes_of(k, freed, rest))
]:
    return branch(yes, Refl())


def node_out(k: Layout, freed: Fn[Nat, Bool], u: Nat, rest: List[Maybe[Nat]], no: Eq[freed(u), False]) -> Eq[
    nodes_of(k, freed, Cons(Just(u), rest)), nodes_of(k, freed, rest)
]:
    return otherwise(no, Refl())


def trip_of(
    j: Job, g: Fn[Nat, Flags], now: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, off: Fn[Nat, Bool], i: Nat, items: List[Maybe[Nat]],
    final: Fn[Nat, Bool], apart: Parted[j.s], tags: Tagged[j.s, j.kind], desk: Pi[Nat, lambda o: Eq[touched(j.s, j.desk, o), False]],
    kept: Kept[cut(j.s, j.cleared), now, counts, m], marks: Pi[Nat, lambda v: Eq[unmarked(now(v)), unmarked(g(v))]],
    plan: Plan[j, g, off, i, items, final],
) -> Trip[
    yard(j, m), j.start, now, off, i, items, nodes_of(j.s.k, j.freed, items), left_of(j.freed, items), kids_of(j.freed, j.bases, items), final
]:
    """What the freeing loop needs to know about the memory that the clearing leaves."""
    match items, plan:
        case (Nil(), PlanEnd()):
            return TripEnd()
        case (Cons(Nothing(), rest), PlanBlank(word, more)):
            return TripBlank(
                link_now(
                    cut(j.s, j.cleared), now, counts, m, j.desk, j.start + i * 8, Link(Null()), kept,
                    cut_free(j.s, j.cleared, j.desk, j.start + i * 8, desk(j.start + i * 8)), word,
                ),
                trip_of(j, g, now, counts, m, off, suc(i), rest, final, apart, tags, desk, kept, marks, more),
            )
        case (Cons(Nothing(), rest), PlanGone(n, word, empty, stays, node, away, more)):
            return TripGone(
                n,
                link_now(
                    cut(j.s, j.cleared), now, counts, m, j.desk, j.start + i * 8, Link(At(n, 0)), kept,
                    cut_free(j.s, j.cleared, j.desk, j.start + i * 8, desk(j.start + i * 8)), word,
                ),
                link_now(cut(j.s, j.cleared), now, counts, m, n, 0, Link(Null()), kept, cut_free(j.s, j.cleared, n, 0, stays), empty),
                node, away, trip_of(j, g, now, counts, m, off, suc(i), rest, final, apart, tags, desk, kept, marks, more),
            )
        case (Cons(Just(u), rest), PlanLeft(laid, stays, fresh, more)):
            return retitled(
                yard(j, m), j.start, now, off, i, Cons(Just(u), rest), final, nodes_of(j.s.k, j.freed, rest),
                nodes_of(j.s.k, j.freed, Cons(Just(u), rest)), Cons(u, left_of(j.freed, rest)), left_of(j.freed, Cons(Just(u), rest)),
                kids_of(j.freed, j.bases, rest), kids_of(j.freed, j.bases, Cons(Just(u), rest)), node_out(j.s.k, j.freed, u, rest, stays),
                stays_in(j.freed, u, rest, stays), kids_alive(j.freed, j.bases, u, rest, stays),
                TripLeft(
                    entry_of(j, g, now, counts, m, i, u, apart, tags, desk, kept, laid), choice_now(j, g, now, i, u, False, marks, laid, stays),
                    fresh, trip_of(j, g, now, counts, m, off, suc(i), rest, final, apart, tags, desk, kept, marks, more),
                ),
            )
        case (Cons(Just(u), rest), PlanFreed(laid, goes, plain, fresh, closing, more)):
            return retitled(
                yard(j, m), j.start, now, off, i, Cons(Just(u), rest), final, Cons(j.s.k.node(u), nodes_of(j.s.k, j.freed, rest)),
                nodes_of(j.s.k, j.freed, Cons(Just(u), rest)), left_of(j.freed, rest), left_of(j.freed, Cons(Just(u), rest)),
                joined(j.bases(u), kids_of(j.freed, j.bases, rest)), kids_of(j.freed, j.bases, Cons(Just(u), rest)),
                node_in(j.s.k, j.freed, u, rest, goes), freed_out(j.freed, u, rest, goes), kids_dead(j.freed, j.bases, u, rest, goes),
                TripFreed(
                    j.bases(u), kids_of(j.freed, j.bases, rest), Refl(), entry_of(j, g, now, counts, m, i, u, apart, tags, desk, kept, laid),
                    choice_now(j, g, now, i, u, True, marks, laid, goes), plain, fresh,
                    ending_of(j, now, counts, m, u, j.s.w.slots_of(At(u, 0)), j.bases(u), kept, closing),
                    trip_of(j, g, now, counts, m, joins(off, u), suc(i), rest, final, apart, tags, desk, kept, marks, more),
                ),
            )
