"""No interleaving of a program and its cycle collector frees a reachable object.

``Heap`` is the state both share. ``Move`` lists everything that can happen to
it: a thread takes or drops a reference, writes or clears a field, moves the
reference of a field to itself or its own into a field, allocates, registers
a borrowed root, or frees an object whose count reached zero; the
collector takes a hold, drops it, or reclaims a batch. A run is any finite
sequence of allowed moves, so every order in which threads and the collector
can take turns is a run. A finalizer is a sequence of moves like any other.

``reachable_is_live`` says that after every run an object with a path from an
owner or a borrowed root still has its storage.

The moves are atomic here. That the runtime makes them so, with its locks,
atomic counts and stops, is an obligation outside this proof, and so is that
the collector's slot visitors report every strong reference. That a second
collection does not begin while the first runs is proved in
``collection_entry.py``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import (
    add_cong_right, band_left, band_right, both, cong_suc, le_rewrite_right, nat_eq_refl,
    nat_eq_true, not_of_false, suc_add,
)
from pcc.proof.candidate_revalidation import cancel_internal, counted
from pcc.proof.collection import (
    Action, Edge, Exact, First, Later, Member, Passed, Ref, clash, inside, into, look,
    marks_after, only_reclaimed_refer, or_cases, or_left, or_right, outside, reclaimed,
    reclaimed_is_no_root, reclaimed_is_unowned, regroup, tally, tally_hit, tally_more,
)
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, Unit, absurd, monus, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, suc


# -- the shared state --------------------------------------------------------

class Heap(Data):
    pass


@dataclass(frozen=True)
class State(Heap):
    live: Fn[Nat, Bool]
    """The object has storage."""
    owners: Fn[Nat, Nat]
    """Counted references from stacks, globals, handles and other threads."""
    counts: Fn[Nat, Nat]
    """The reference count in the object's header."""
    held: Fn[Nat, Bool]
    """The collector's own counted reference to a member of its batch."""
    rooted: Fn[Nat, Bool]
    """A registered root names the object without a count."""
    edges: List[Edge]
    """The strong references stored in objects."""


class Sound[h: Heap](Data):
    """Counts are exact, and whatever is named has storage."""


@dataclass(frozen=True)
class Good[h: Heap](Sound[h]):
    exact: Exact(h.edges, h.owners, h.counts, h.held)
    sources: Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[Member[Ref(s, v), h.edges], Eq[h.live(s), True]]]]
    targets: Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[Member[Ref(s, v), h.edges], Eq[h.live(v), True]]]]
    owned: Pi[Nat, lambda v: Fn[Eq[1 <= h.owners(v), True], Eq[h.live(v), True]]]
    borrowed: Pi[Nat, lambda v: Fn[Eq[h.rooted(v), True], Eq[h.live(v), True]]]
    holds: Pi[Nat, lambda v: Fn[Eq[h.held(v), True], Eq[h.live(v), True]]]


# -- the moves ---------------------------------------------------------------

def lower(hit: Bool, n: Nat) -> Nat:
    return monus(n, 1) if hit else n


def raised(f: Fn[Nat, Nat], v: Nat) -> Fn[Nat, Nat]:
    return lambda x: tally(v == x, f(x))


def lowered(f: Fn[Nat, Nat], v: Nat) -> Fn[Nat, Nat]:
    return lambda x: lower(v == x, f(x))


def with_one(f: Fn[Nat, Bool], v: Nat) -> Fn[Nat, Bool]:
    return lambda x: v == x or f(x)


def without(f: Fn[Nat, Bool], dead: Fn[Nat, Bool]) -> Fn[Nat, Bool]:
    return lambda x: not dead(x) and f(x)


def only(v: Nat) -> Fn[Nat, Bool]:
    return lambda x: v == x


def remove(edges: List[Edge], s: Nat, v: Nat) -> List[Edge]:
    """Clear one reference from ``s`` to ``v``."""
    match edges:
        case Nil():
            return Nil()
        case Cons(Ref(a, b), rest):
            return rest if a == s and b == v else Cons(Ref(a, b), remove(rest, s, v))


def surviving(dead: Fn[Nat, Bool], edges: List[Edge]) -> List[Edge]:
    match edges:
        case Nil():
            return Nil()
        case Cons(Ref(s, t), rest):
            return surviving(dead, rest) if dead(s) else Cons(Ref(s, t), surviving(dead, rest))


def released(dead: Bool, count: Nat, dropped: Nat) -> Nat:
    return 0 if dead else monus(count, dropped)


def retire(h: Heap, dead: Fn[Nat, Bool]) -> Heap:
    """Clear the references of the dead objects, then free their storage."""
    return State(
        without(h.live, dead), h.owners,
        lambda x: released(dead(x), h.counts(x), inside(dead, h.edges, x)),
        without(h.held, dead), h.rooted, surviving(dead, h.edges),
    )


class Move(Data):
    pass


@dataclass(frozen=True)
class Acquire(Move):
    target: Nat


@dataclass(frozen=True)
class Release(Move):
    target: Nat


@dataclass(frozen=True)
class Link(Move):
    source: Nat
    target: Nat


@dataclass(frozen=True)
class Unlink(Move):
    source: Nat
    target: Nat


@dataclass(frozen=True)
class Take(Move):
    """Empty a field and keep the reference it had. No count changes."""

    source: Nat
    target: Nat


@dataclass(frozen=True)
class Give(Move):
    """Store a reference that the thread owns and no longer own it. No count changes."""

    source: Nat
    target: Nat


@dataclass(frozen=True)
class Allocate(Move):
    target: Nat


@dataclass(frozen=True)
class Root(Move):
    target: Nat


@dataclass(frozen=True)
class Unroot(Move):
    target: Nat


@dataclass(frozen=True)
class Hold(Move):
    target: Nat


@dataclass(frozen=True)
class Unhold(Move):
    target: Nat


@dataclass(frozen=True)
class Dispose(Move):
    """The thread that dropped the last reference frees the object."""

    target: Nat


@dataclass(frozen=True)
class Collect(Move):
    """The world is stopped: the verdict on ``batch``, then its disposal."""

    batch: Fn[Nat, Bool]
    finalized: Fn[Nat, Bool]
    order: List[Action]


def dying(h: Heap, batch: Fn[Nat, Bool], order: List[Action]) -> Fn[Nat, Bool]:
    return lambda x: reclaimed(batch, marks_after(batch, h.edges, order).marked, x)


def perform(h: Heap, move: Move) -> Heap:
    match move:
        case Acquire(v):
            return State(h.live, raised(h.owners, v), raised(h.counts, v), h.held, h.rooted, h.edges)
        case Release(v):
            return State(h.live, lowered(h.owners, v), lowered(h.counts, v), h.held, h.rooted, h.edges)
        case Link(s, v):
            return State(
                h.live, h.owners, raised(h.counts, v), h.held, h.rooted, Cons(Ref(s, v), h.edges)
            )
        case Unlink(s, v):
            return State(
                h.live, h.owners, lowered(h.counts, v), h.held, h.rooted, remove(h.edges, s, v)
            )
        case Take(s, v):
            return State(h.live, raised(h.owners, v), h.counts, h.held, h.rooted, remove(h.edges, s, v))
        case Give(s, v):
            return State(h.live, lowered(h.owners, v), h.counts, h.held, h.rooted, Cons(Ref(s, v), h.edges))
        case Allocate(v):
            return State(
                with_one(h.live, v), raised(h.owners, v), raised(h.counts, v), h.held, h.rooted, h.edges
            )
        case Root(v):
            return State(h.live, h.owners, h.counts, h.held, with_one(h.rooted, v), h.edges)
        case Unroot(v):
            return State(h.live, h.owners, h.counts, h.held, without(h.rooted, only(v)), h.edges)
        case Hold(v):
            return State(h.live, h.owners, raised(h.counts, v), with_one(h.held, v), h.rooted, h.edges)
        case Unhold(v):
            return State(
                h.live, h.owners, lowered(h.counts, v), without(h.held, only(v)), h.rooted, h.edges
            )
        case Dispose(v):
            return retire(h, only(v))
        case Collect(batch, _, order):
            return retire(h, dying(h, batch, order))


def Allowed(h: Heap, move: Move) -> Type:
    """What the runtime must ensure before it makes the move."""
    match move:
        case Acquire(v):
            return Eq[h.live(v), True]
        case Release(v):
            return Eq[1 <= h.owners(v), True]
        case Link(s, v):
            return And[Eq[h.live(s), True], Eq[h.live(v), True]]
        case Unlink(s, v):
            return Member[Ref(s, v), h.edges]
        case Take(s, v):
            return Member[Ref(s, v), h.edges]
        case Give(s, v):
            return And[Eq[h.live(s), True], Eq[1 <= h.owners(v), True]]
        case Allocate(v):
            return Eq[h.live(v), False]
        case Root(v):
            return Eq[h.live(v), True]
        case Unroot(_):
            return Unit
        case Hold(v):
            return And[Eq[h.live(v), True], Eq[h.held(v), False]]
        case Unhold(v):
            return Eq[h.held(v), True]
        case Dispose(v):
            return And[Eq[h.counts(v), 0], Eq[h.rooted(v), False]]
        case Collect(batch, finalized, order):
            return Passed[batch, h.edges, h.counts, h.held, h.rooted, finalized, order]


# -- counting ----------------------------------------------------------------

def owner_out(o: Nat, i: Nat, held: Bool) -> Eq[suc(counted(o, i, held)), counted(suc(o), i, held)]:
    match held:
        case True:
            return cong_suc(sym(suc_add(o, i)))
        case False:
            return sym(suc_add(o, i))


def count_owner(hit: Bool, c: Nat, o: Nat, i: Nat, held: Bool, e: Eq[c, counted(o, i, held)]) -> Eq[
    tally(hit, c), counted(tally(hit, o), i, held)
]:
    match hit:
        case False:
            return e
        case True:
            return trans(cong_suc(e), owner_out(o, i, held))


def lower_suc(n: Nat, m: Nat, e: Eq[n, suc(m)]) -> Eq[monus(n, 1), m]:
    match e:
        case Refl():
            return Refl()


def zero_owner(e: Eq[False, True]) -> Empty:
    return impossible(e)


def uncount_owner(
    hit: Bool, c: Nat, o: Nat, i: Nat, held: Bool, e: Eq[c, counted(o, i, held)],
    some: Fn[Eq[hit, True], Eq[1 <= o, True]],
) -> Eq[lower(hit, c), counted(lower(hit, o), i, held)]:
    match hit:
        case False:
            return e
        case True:
            match o:
                case 0:
                    return absurd(zero_owner(some(Refl())))
                case _:
                    return lower_suc(
                        c, counted(o - 1, i, held), trans(e, sym(owner_out(o - 1, i, held)))
                    )


def count_edge(hit: Bool, c: Nat, o: Nat, i: Nat, held: Bool, e: Eq[c, counted(o, i, held)]) -> Eq[
    tally(hit, c), counted(o, tally(hit, i), held)
]:
    match hit, held:
        case (False, _):
            return e
        case (True, True):
            return cong_suc(e)
        case (True, False):
            return cong_suc(e)


def uncount_edge(
    hit: Bool, c: Nat, o: Nat, i: Nat, after: Nat, held: Bool, e: Eq[c, counted(o, i, held)],
    cut: Eq[i, tally(hit, after)],
) -> Eq[lower(hit, c), counted(o, after, held)]:
    match cut:
        case Refl():
            match hit, held:
                case (False, _):
                    return e
                case (True, True):
                    return lower_suc(c, suc(o + after), e)
                case (True, False):
                    return lower_suc(c, o + after, e)


def edge_to_owner(
    hit: Bool, c: Nat, o: Nat, i: Nat, after: Nat, held: Bool, e: Eq[c, counted(o, i, held)],
    cut: Eq[i, tally(hit, after)],
) -> Eq[c, counted(tally(hit, o), after, held)]:
    match cut:
        case Refl():
            match hit, held:
                case (False, _):
                    return e
                case (True, True):
                    return trans(e, owner_out(o, after, True))
                case (True, False):
                    return trans(e, owner_out(o, after, False))


def owner_to_edge(
    hit: Bool, c: Nat, o: Nat, i: Nat, held: Bool, e: Eq[c, counted(o, i, held)],
    some: Fn[Eq[hit, True], Eq[1 <= o, True]],
) -> Eq[c, counted(lower(hit, o), tally(hit, i), held)]:
    match hit:
        case False:
            return e
        case True:
            match o:
                case 0:
                    return absurd(zero_owner(some(Refl())))
                case _:
                    match held:
                        case True:
                            return trans(e, sym(owner_out(o - 1, i, True)))
                        case False:
                            return trans(e, sym(owner_out(o - 1, i, False)))


def count_hold(
    hit: Bool, c: Nat, o: Nat, i: Nat, held: Bool, e: Eq[c, counted(o, i, held)],
    free: Fn[Eq[hit, True], Eq[held, False]],
) -> Eq[tally(hit, c), counted(o, i, hit or held)]:
    match hit, held:
        case (False, _):
            return e
        case (True, False):
            return cong_suc(e)
        case (True, True):
            return absurd(zero_owner(sym(free(Refl()))))


def uncount_hold(
    hit: Bool, c: Nat, o: Nat, i: Nat, held: Bool, e: Eq[c, counted(o, i, held)],
    taken: Fn[Eq[hit, True], Eq[held, True]],
) -> Eq[lower(hit, c), counted(o, i, not hit and held)]:
    match hit, held:
        case (False, _):
            return e
        case (True, True):
            return lower_suc(c, o + i, e)
        case (True, False):
            return absurd(zero_owner(taken(Refl())))


def moved_true(f: Fn[Nat, Bool], v: Nat, x: Nat, same: Eq[v == x, True], e: Eq[f(v), True]) -> Eq[f(x), True]:
    match nat_eq_true(v, x, same):
        case Refl():
            return e


def moved_false(f: Fn[Nat, Bool], v: Nat, x: Nat, same: Eq[v == x, True], e: Eq[f(v), False]) -> Eq[
    f(x), False
]:
    match nat_eq_true(v, x, same):
        case Refl():
            return e


def moved_some(f: Fn[Nat, Nat], v: Nat, x: Nat, same: Eq[v == x, True], e: Eq[1 <= f(v), True]) -> Eq[
    1 <= f(x), True
]:
    match nat_eq_true(v, x, same):
        case Refl():
            return e


def lower_some(hit: Bool, n: Nat, e: Eq[1 <= lower(hit, n), True]) -> Eq[1 <= n, True]:
    match hit:
        case False:
            return e
        case True:
            match n:
                case 0:
                    return impossible(e)
                case _:
                    return Refl()


# -- the edges after a move --------------------------------------------------

def edge_counts(edges: List[Edge], s: Nat, v: Nat, edge: Member[Ref(s, v), edges]) -> Eq[
    1 <= into(edges, v), True
]:
    match edges, edge:
        case (Cons(_, rest), First()):
            return tally_hit(v == v, into(rest, v), nat_eq_refl(v))
        case (Cons(Ref(_, b), rest), Later(below)):
            return tally_more(b == v, into(rest, v), edge_counts(rest, s, v, below))


def same_target(b: Nat, v: Nat, x: Nat, n: Nat, e: Eq[b == v, True]) -> Eq[tally(b == x, n), tally(v == x, n)]:
    match nat_eq_true(b, v, e):
        case Refl():
            return Refl()


def tally_swap(p: Bool, q: Bool, n: Nat, m: Nat, e: Eq[n, tally(q, m)]) -> Eq[
    tally(p, n), tally(q, tally(p, m))
]:
    match e:
        case Refl():
            match p, q:
                case (True, True):
                    return Refl()
                case (True, False):
                    return Refl()
                case (False, _):
                    return Refl()


def remove_here(
    a: Nat, b: Nat, rest: List[Edge], s: Nat, v: Nat, x: Nat, hit: Bool, yes: Eq[hit, True],
    same: Eq[b == v, True],
) -> Eq[
    tally(b == x, into(rest, x)),
    tally(v == x, into(rest if hit else Cons(Ref(a, b), remove(rest, s, v)), x)),
]:
    match yes:
        case Refl():
            return same_target(b, v, x, into(rest, x), same)


def remove_later(
    a: Nat, b: Nat, rest: List[Edge], s: Nat, v: Nat, x: Nat, hit: Bool, no: Eq[hit, False],
    below: Eq[into(rest, x), tally(v == x, into(remove(rest, s, v), x))],
) -> Eq[
    tally(b == x, into(rest, x)),
    tally(v == x, into(rest if hit else Cons(Ref(a, b), remove(rest, s, v)), x)),
]:
    match no:
        case Refl():
            return tally_swap(b == x, v == x, into(rest, x), into(remove(rest, s, v), x), below)


def remove_counts(edges: List[Edge], s: Nat, v: Nat, x: Nat, edge: Member[Ref(s, v), edges]) -> Eq[
    into(edges, x), tally(v == x, into(remove(edges, s, v), x))
]:
    match edges:
        case Nil():
            return impossible(edge)
        case Cons(Ref(a, b), rest):
            match look(a == s and b == v):
                case Inl(yes):
                    return remove_here(a, b, rest, s, v, x, a == s and b == v, yes,
                                       band_right(a == s, b == v, yes))
                case Inr(no):
                    match edge:
                        case First():
                            return absurd(clash(
                                s == s and v == v, both(nat_eq_refl(s), nat_eq_refl(v)), no
                            ))
                        case Later(below):
                            return remove_later(a, b, rest, s, v, x, a == s and b == v, no,
                                                remove_counts(rest, s, v, x, below))


def removed_member(edges: List[Edge], s: Nat, v: Nat, edge: Edge, m: Member[edge, remove(edges, s, v)]) -> Member[
    edge, edges
]:
    match edges:
        case Nil():
            return m
        case Cons(Ref(a, b), rest):
            match a == s and b == v:
                case True:
                    return Later(m)
                case False:
                    match m:
                        case First():
                            return First()
                        case Later(below):
                            return Later(removed_member(rest, s, v, edge, below))


def tally_same(hit: Bool, a: Nat, b: Nat, e: Eq[a, b]) -> Eq[tally(hit, a), tally(hit, b)]:
    match e:
        case Refl():
            return Refl()


def surviving_counts(dead: Fn[Nat, Bool], edges: List[Edge], x: Nat) -> Eq[
    into(surviving(dead, edges), x), outside(dead, edges, x)
]:
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            match dead(s):
                case True:
                    return surviving_counts(dead, rest, x)
                case False:
                    return tally_same(
                        t == x, into(surviving(dead, rest), x), outside(dead, rest, x),
                        surviving_counts(dead, rest, x),
                    )


def surviving_member(
    dead: Fn[Nat, Bool], edges: List[Edge], s: Nat, v: Nat, m: Member[Ref(s, v), surviving(dead, edges)],
) -> And[Member[Ref(s, v), edges], Eq[dead(s), False]]:
    match edges:
        case Nil():
            return impossible(m)
        case Cons(Ref(a, b), rest):
            return surviving_front(dead, a, b, rest, s, v, dead(a), Refl(), m)


def surviving_front(
    dead: Fn[Nat, Bool], a: Nat, b: Nat, rest: List[Edge], s: Nat, v: Nat, hit: Bool,
    same: Eq[hit, dead(a)],
    m: Member[Ref(s, v), surviving(dead, rest) if hit else Cons(Ref(a, b), surviving(dead, rest))],
) -> And[Member[Ref(s, v), Cons(Ref(a, b), rest)], Eq[dead(s), False]]:
    match hit:
        case True:
            match surviving_member(dead, rest, s, v, m):
                case Both(below, alive):
                    return Both(Later(below), alive)
        case False:
            match m:
                case First():
                    return Both(First(), sym(same))
                case Later(tail):
                    match surviving_member(dead, rest, s, v, tail):
                        case Both(below, alive):
                            return Both(Later(below), alive)


def and_false_left(a: Bool, b: Bool, e: Eq[a, False]) -> Eq[a and b, False]:
    match e:
        case Refl():
            return Refl()


def and_false_right(a: Bool, b: Bool, e: Eq[b, False]) -> Eq[a and b, False]:
    match a:
        case True:
            return e
        case False:
            return Refl()


def tally_miss(hit: Bool, n: Nat, no: Eq[hit, False]) -> Eq[tally(hit, n), n]:
    match no:
        case Refl():
            return Refl()


def front_source(
    dead: Fn[Nat, Bool], s: Nat, t: Nat, rest: List[Edge], x: Nat, same: Eq[t == x, True],
    closed: Pi[Nat, lambda a: Fn[Member[Ref(a, x), Cons(Ref(s, t), rest)], Eq[dead(a), True]]],
) -> Eq[dead(s), True]:
    match nat_eq_true(t, x, same):
        case Refl():
            return closed(s)(First())


def not_alive(a: Bool, e: Eq[a, True]) -> Eq[not a, False]:
    match e:
        case Refl():
            return Refl()


def outside_zero(
    dead: Fn[Nat, Bool], edges: List[Edge], x: Nat,
    closed: Pi[Nat, lambda a: Fn[Member[Ref(a, x), edges], Eq[dead(a), True]]],
) -> Eq[outside(dead, edges, x), 0]:
    """When every object that refers to ``x`` dies, no reference survives."""
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            below = outside_zero(dead, rest, x, lambda a: lambda m: closed(a)(Later(m)))
            match look(t == x):
                case Inr(no):
                    return trans(
                        tally_miss(
                            not dead(s) and t == x, outside(dead, rest, x),
                            and_false_right(not dead(s), t == x, no),
                        ),
                        below,
                    )
                case Inl(yes):
                    return trans(
                        tally_miss(
                            not dead(s) and t == x, outside(dead, rest, x),
                            and_false_left(
                                not dead(s), t == x,
                                not_alive(dead(s), front_source(dead, s, t, rest, x, yes, closed)),
                            ),
                        ),
                        below,
                    )


# -- freeing a set of objects ------------------------------------------------

def counted_same(a: Nat, b: Nat, i: Nat, held: Bool, e: Eq[a, b]) -> Eq[counted(a, i, held), counted(b, i, held)]:
    match e:
        case Refl():
            return Refl()


def monus_same(a: Nat, b: Nat, n: Nat, e: Eq[a, b]) -> Eq[monus(a, n), monus(b, n)]:
    match e:
        case Refl():
            return Refl()


def cancel_counted(external: Nat, dropped: Nat, held: Bool) -> Eq[
    monus(counted(external, dropped, held), dropped), suc(external) if held else external
]:
    match held:
        case False:
            return cancel_internal(external, dropped)
        case True:
            return trans(
                monus_same(suc(external + dropped), suc(external) + dropped, dropped,
                           sym(suc_add(external, dropped))),
                cancel_internal(suc(external), dropped),
            )


def zero_count(o: Nat, left: Nat, p: Eq[o, 0], q: Eq[left, 0]) -> Eq[0, counted(o, left, False)]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def retired_count(
    hit: Bool, c: Nat, dropped: Nat, o: Nat, left: Nat, held: Bool,
    gone: Fn[Eq[hit, True], And[Eq[o, 0], Eq[left, 0]]],
    before: Eq[c, counted(o + left, dropped, held)],
) -> Eq[released(hit, c, dropped), counted(o, left, not hit and held)]:
    match hit:
        case True:
            match gone(Refl()):
                case Both(none, nothing_left):
                    return zero_count(o, left, none, nothing_left)
        case False:
            return trans(
                monus_same(c, counted(o + left, dropped, held), dropped, before),
                cancel_counted(o + left, dropped, held),
            )


def Unowned(h: Heap, dead: Fn[Nat, Bool]) -> Type:
    return Pi[Nat, lambda v: Fn[Eq[dead(v), True], Eq[h.owners(v), 0]]]


def Unrooted(h: Heap, dead: Fn[Nat, Bool]) -> Type:
    return Pi[Nat, lambda v: Fn[Eq[dead(v), True], Eq[h.rooted(v), False]]]


def Closed(h: Heap, dead: Fn[Nat, Bool]) -> Type:
    """Only dead objects refer to a dead one."""
    return Pi[Nat, lambda s: Pi[Nat, lambda v: Fn[
        Member[Ref(s, v), h.edges], Eq[dead(v), True], Eq[dead(s), True]
    ]]]


def retire_exact(
    h: Heap, dead: Fn[Nat, Bool], good: Sound[h], unowned: Unowned(h, dead), closed: Closed(h, dead), x: Nat,
) -> Eq[
    released(dead(x), h.counts(x), inside(dead, h.edges, x)),
    counted(h.owners(x), into(surviving(dead, h.edges), x), not dead(x) and h.held(x)),
]:
    match good:
        case Good(exact, _, _, _, _, _):
            return retired_count(
                dead(x), h.counts(x), inside(dead, h.edges, x), h.owners(x),
                into(surviving(dead, h.edges), x), h.held(x),
                lambda gone: Both(unowned(x)(gone), trans(
                    surviving_counts(dead, h.edges, x),
                    outside_zero(dead, h.edges, x, lambda a: lambda m: closed(a)(x)(m)(gone)),
                )),
                trans(exact(x), trans(
                    regroup(dead, h.edges, h.owners(x), h.held(x), x),
                    counted_same(
                        h.owners(x) + outside(dead, h.edges, x),
                        h.owners(x) + into(surviving(dead, h.edges), x),
                        inside(dead, h.edges, x), h.held(x),
                        add_cong_right(
                            h.owners(x), outside(dead, h.edges, x), into(surviving(dead, h.edges), x),
                            sym(surviving_counts(dead, h.edges, x)),
                        ),
                    ),
                )),
            )


def spared(dead: Bool, live: Bool, e: Eq[live, True], no: Eq[dead, False]) -> Eq[not dead and live, True]:
    return both(not_of_false(dead, no), e)


def spared_source(
    h: Heap, dead: Fn[Nat, Bool], good: Sound[h], s: Nat, v: Nat,
    m: Member[Ref(s, v), surviving(dead, h.edges)],
) -> Eq[not dead(s) and h.live(s), True]:
    match good, surviving_member(dead, h.edges, s, v, m):
        case (Good(_, sources, _, _, _, _), Both(edge, alive)):
            return spared(dead(s), h.live(s), sources(s)(v)(edge), alive)


def spared_target(
    h: Heap, dead: Fn[Nat, Bool], good: Sound[h], closed: Closed(h, dead), s: Nat, v: Nat,
    m: Member[Ref(s, v), surviving(dead, h.edges)],
) -> Eq[not dead(v) and h.live(v), True]:
    match good, surviving_member(dead, h.edges, s, v, m):
        case (Good(_, _, targets, _, _, _), Both(edge, alive)):
            match look(dead(v)):
                case Inr(stays):
                    return spared(dead(v), h.live(v), targets(s)(v)(edge), stays)
                case Inl(gone):
                    return absurd(clash(dead(s), closed(s)(v)(edge)(gone), alive))


def owner_clash(n: Nat, some: Eq[1 <= n, True], none: Eq[n, 0]) -> Empty:
    match none:
        case Refl():
            return impossible(some)


def spared_owned(
    h: Heap, dead: Fn[Nat, Bool], good: Sound[h], unowned: Unowned(h, dead), v: Nat,
    some: Eq[1 <= h.owners(v), True],
) -> Eq[not dead(v) and h.live(v), True]:
    match good:
        case Good(_, _, _, owned, _, _):
            match look(dead(v)):
                case Inr(stays):
                    return spared(dead(v), h.live(v), owned(v)(some), stays)
                case Inl(gone):
                    return absurd(owner_clash(h.owners(v), some, unowned(v)(gone)))


def spared_root(
    h: Heap, dead: Fn[Nat, Bool], good: Sound[h], unrooted: Unrooted(h, dead), v: Nat,
    root: Eq[h.rooted(v), True],
) -> Eq[not dead(v) and h.live(v), True]:
    match good:
        case Good(_, _, _, _, borrowed, _):
            match look(dead(v)):
                case Inr(stays):
                    return spared(dead(v), h.live(v), borrowed(v)(root), stays)
                case Inl(gone):
                    return absurd(clash(h.rooted(v), root, unrooted(v)(gone)))


def spared_hold(
    h: Heap, dead: Fn[Nat, Bool], good: Sound[h], v: Nat, e: Eq[not dead(v) and h.held(v), True],
) -> Eq[not dead(v) and h.live(v), True]:
    match good:
        case Good(_, _, _, _, _, holds):
            return both(
                band_left(not dead(v), h.held(v), e),
                holds(v)(band_right(not dead(v), h.held(v), e)),
            )


def retire_good(
    h: Heap, dead: Fn[Nat, Bool], good: Sound[h],
    unowned: Unowned(h, dead), unrooted: Unrooted(h, dead), closed: Closed(h, dead),
) -> Sound[retire(h, dead)]:
    return Good(
        lambda x: retire_exact(h, dead, good, unowned, closed, x),
        lambda s: lambda v: lambda m: spared_source(h, dead, good, s, v, m),
        lambda s: lambda v: lambda m: spared_target(h, dead, good, closed, s, v, m),
        lambda v: lambda some: spared_owned(h, dead, good, unowned, v, some),
        lambda v: lambda root: spared_root(h, dead, good, unrooted, v, root),
        lambda v: lambda e: spared_hold(h, dead, good, v, e),
    )


# -- every move keeps the heap sound -----------------------------------------

def tail_edge(
    s: Nat, v: Nat, a: Nat, b: Nat, edges: List[Edge], P: Fn[Nat, Nat, Bool],
    m: Member[Ref(a, b), Cons(Ref(s, v), edges)], front: Eq[P(s)(v), True],
    rest: Fn[Member[Ref(a, b), edges], Eq[P(a)(b), True]],
) -> Eq[P(a)(b), True]:
    match m:
        case First():
            return front
        case Later(below):
            return rest(below)


def grown(f: Fn[Nat, Bool], v: Nat, x: Nat, e: Eq[f(x), True]) -> Eq[v == x or f(x), True]:
    return or_right(v == x, f(x), e)


def raised_owned(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], v: Nat, x: Nat, alive: Eq[live(v), True],
    owned: Fn[Eq[1 <= owners(x), True], Eq[live(x), True]], some: Eq[1 <= tally(v == x, owners(x)), True],
) -> Eq[live(x), True]:
    match look(v == x):
        case Inl(same):
            return moved_true(live, v, x, same, alive)
        case Inr(other):
            return owned(le_rewrite_right(
                1, tally(v == x, owners(x)), owners(x), some, tally_miss(v == x, owners(x), other)
            ))


def acquire_good(h: Heap, v: Nat, good: Sound[h], alive: Eq[h.live(v), True]) -> Sound[perform(h, Acquire(v))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: count_owner(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), h.held(x), exact(x)
                ),
                sources, targets,
                lambda x: lambda some: raised_owned(
                    h.live, h.owners, v, x, alive, lambda e: owned(x)(e), some
                ),
                borrowed, holds,
            )


def release_good(h: Heap, v: Nat, good: Sound[h], some: Eq[1 <= h.owners(v), True]) -> Sound[
    perform(h, Release(v))
]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: uncount_owner(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), h.held(x), exact(x),
                    lambda same: moved_some(h.owners, v, x, same, some),
                ),
                sources, targets,
                lambda x: lambda e: owned(x)(lower_some(v == x, h.owners(x), e)),
                borrowed, holds,
            )


def link_good(
    h: Heap, s: Nat, v: Nat, good: Sound[h], from_live: Eq[h.live(s), True], to_live: Eq[h.live(v), True],
) -> Sound[perform(h, Link(s, v))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: count_edge(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), h.held(x), exact(x)
                ),
                lambda a: lambda b: lambda m: tail_edge(
                    s, v, a, b, h.edges, lambda p: lambda q: h.live(p), m, from_live, sources(a)(b)
                ),
                lambda a: lambda b: lambda m: tail_edge(
                    s, v, a, b, h.edges, lambda p: lambda q: h.live(q), m, to_live, targets(a)(b)
                ),
                owned, borrowed, holds,
            )


def unlink_good(h: Heap, s: Nat, v: Nat, good: Sound[h], edge: Member[Ref(s, v), h.edges]) -> Sound[
    perform(h, Unlink(s, v))
]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: uncount_edge(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), into(remove(h.edges, s, v), x),
                    h.held(x), exact(x), remove_counts(h.edges, s, v, x, edge),
                ),
                lambda a: lambda b: lambda m: sources(a)(b)(removed_member(h.edges, s, v, Ref(a, b), m)),
                lambda a: lambda b: lambda m: targets(a)(b)(removed_member(h.edges, s, v, Ref(a, b), m)),
                owned, borrowed, holds,
            )


def take_good(h: Heap, s: Nat, v: Nat, good: Sound[h], edge: Member[Ref(s, v), h.edges]) -> Sound[
    perform(h, Take(s, v))
]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: edge_to_owner(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), into(remove(h.edges, s, v), x),
                    h.held(x), exact(x), remove_counts(h.edges, s, v, x, edge),
                ),
                lambda a: lambda b: lambda m: sources(a)(b)(removed_member(h.edges, s, v, Ref(a, b), m)),
                lambda a: lambda b: lambda m: targets(a)(b)(removed_member(h.edges, s, v, Ref(a, b), m)),
                lambda x: lambda some: raised_owned(
                    h.live, h.owners, v, x, targets(s)(v)(edge), lambda e: owned(x)(e), some
                ),
                borrowed, holds,
            )


def give_good(
    h: Heap, s: Nat, v: Nat, good: Sound[h], from_live: Eq[h.live(s), True], some: Eq[1 <= h.owners(v), True],
) -> Sound[perform(h, Give(s, v))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: owner_to_edge(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), h.held(x), exact(x),
                    lambda same: moved_some(h.owners, v, x, same, some),
                ),
                lambda a: lambda b: lambda m: tail_edge(
                    s, v, a, b, h.edges, lambda p: lambda q: h.live(p), m, from_live, sources(a)(b)
                ),
                lambda a: lambda b: lambda m: tail_edge(
                    s, v, a, b, h.edges, lambda p: lambda q: h.live(q), m, owned(v)(some), targets(a)(b)
                ),
                lambda x: lambda e: owned(x)(lower_some(v == x, h.owners(x), e)),
                borrowed, holds,
            )


def allocate_good(h: Heap, v: Nat, good: Sound[h]) -> Sound[perform(h, Allocate(v))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: count_owner(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), h.held(x), exact(x)
                ),
                lambda a: lambda b: lambda m: grown(h.live, v, a, sources(a)(b)(m)),
                lambda a: lambda b: lambda m: grown(h.live, v, b, targets(a)(b)(m)),
                lambda x: lambda some: raised_owned(
                    with_one(h.live, v), h.owners, v, x, or_left(v == v, h.live(v), nat_eq_refl(v)),
                    lambda e: grown(h.live, v, x, owned(x)(e)), some,
                ),
                lambda x: lambda e: grown(h.live, v, x, borrowed(x)(e)),
                lambda x: lambda e: grown(h.live, v, x, holds(x)(e)),
            )


def added_live(
    live: Fn[Nat, Bool], f: Fn[Nat, Bool], v: Nat, x: Nat, alive: Eq[live(v), True],
    named: Fn[Eq[f(x), True], Eq[live(x), True]], e: Eq[v == x or f(x), True],
) -> Eq[live(x), True]:
    match or_cases(v == x, f(x), e):
        case Inl(same):
            return moved_true(live, v, x, same, alive)
        case Inr(old):
            return named(old)


def root_good(h: Heap, v: Nat, good: Sound[h], alive: Eq[h.live(v), True]) -> Sound[perform(h, Root(v))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                exact, sources, targets, owned,
                lambda x: lambda e: added_live(h.live, h.rooted, v, x, alive, borrowed(x), e), holds,
            )


def unroot_good(h: Heap, v: Nat, good: Sound[h]) -> Sound[perform(h, Unroot(v))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                exact, sources, targets, owned,
                lambda x: lambda e: borrowed(x)(band_right(not (v == x), h.rooted(x), e)), holds,
            )


def hold_good(h: Heap, v: Nat, good: Sound[h], alive: Eq[h.live(v), True], free: Eq[h.held(v), False]) -> Sound[
    perform(h, Hold(v))
]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: count_hold(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), h.held(x), exact(x),
                    lambda same: moved_false(h.held, v, x, same, free),
                ),
                sources, targets, owned, borrowed,
                lambda x: lambda e: added_live(h.live, h.held, v, x, alive, holds(x), e),
            )


def unhold_good(h: Heap, v: Nat, good: Sound[h], taken: Eq[h.held(v), True]) -> Sound[perform(h, Unhold(v))]:
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return Good(
                lambda x: uncount_hold(
                    v == x, h.counts(x), h.owners(x), into(h.edges, x), h.held(x), exact(x),
                    lambda same: moved_true(h.held, v, x, same, taken),
                ),
                sources, targets, owned, borrowed,
                lambda x: lambda e: holds(x)(band_right(not (v == x), h.held(x), e)),
            )


def nothing_counted(c: Nat, o: Nat, i: Nat, held: Bool, e: Eq[c, counted(o, i, held)], zero: Eq[c, 0]) -> And[
    Eq[o, 0], Eq[i, 0]
]:
    match zero:
        case Refl():
            match held, i, o:
                case (True, _, _):
                    return impossible(e)
                case (False, 0, 0):
                    return Both(Refl(), Refl())
                case (False, 0, _):
                    return impossible(e)
                case (False, _, _):
                    return impossible(e)


def moved_zero(f: Fn[Nat, Nat], v: Nat, x: Nat, same: Eq[v == x, True], e: Eq[f(v), 0]) -> Eq[f(x), 0]:
    match nat_eq_true(v, x, same):
        case Refl():
            return e


def uncounted(h: Heap, v: Nat, good: Sound[h], zero: Eq[h.counts(v), 0]) -> And[
    Eq[h.owners(v), 0], Eq[into(h.edges, v), 0]
]:
    match good:
        case Good(exact, _, _, _, _, _):
            return nothing_counted(
                h.counts(v), h.owners(v), into(h.edges, v), h.held(v), exact(v), zero
            )


def dispose_good(h: Heap, v: Nat, good: Sound[h], zero: Eq[h.counts(v), 0], free: Eq[h.rooted(v), False]) -> Sound[
    perform(h, Dispose(v))
]:
    match uncounted(h, v, good, zero):
        case Both(unowned, unreferenced):
            return retire_good(
                h, only(v), good,
                lambda x: lambda same: moved_zero(h.owners, v, x, same, unowned),
                lambda x: lambda same: moved_false(h.rooted, v, x, same, free),
                lambda a: lambda x: lambda m: lambda same: absurd(owner_clash(
                    into(h.edges, x), edge_counts(h.edges, a, x, m),
                    moved_zero(lambda y: into(h.edges, y), v, x, same, unreferenced),
                )),
            )


def collect_good(
    h: Heap, batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action], good: Sound[h],
    passed: Passed[batch, h.edges, h.counts, h.held, h.rooted, finalized, order],
) -> Sound[perform(h, Collect(batch, finalized, order))]:
    match good:
        case Good(exact, _, _, _, _, _):
            return retire_good(
                h, dying(h, batch, order), good,
                lambda v: lambda gone: reclaimed_is_unowned(
                    batch, h.edges, h.owners, h.counts, h.held, h.rooted, finalized, order,
                    exact, passed, v, gone,
                ),
                lambda v: lambda gone: reclaimed_is_no_root(
                    batch, h.edges, h.counts, h.held, h.rooted, finalized, order, passed, v, gone
                ),
                lambda s: lambda v: lambda edge: lambda gone: only_reclaimed_refer(
                    batch, h.edges, h.owners, h.counts, h.held, h.rooted, finalized, order,
                    exact, passed, s, v, edge, gone,
                ),
            )


def move_good(h: Heap, move: Move, good: Sound[h], allowed: Allowed(h, move)) -> Sound[perform(h, move)]:
    match move:
        case Acquire(v):
            return acquire_good(h, v, good, allowed)
        case Release(v):
            return release_good(h, v, good, allowed)
        case Link(s, v):
            match allowed:
                case Both(from_live, to_live):
                    return link_good(h, s, v, good, from_live, to_live)
        case Unlink(s, v):
            return unlink_good(h, s, v, good, allowed)
        case Take(s, v):
            return take_good(h, s, v, good, allowed)
        case Give(s, v):
            match allowed:
                case Both(from_live, some):
                    return give_good(h, s, v, good, from_live, some)
        case Allocate(v):
            return allocate_good(h, v, good)
        case Root(v):
            return root_good(h, v, good, allowed)
        case Unroot(v):
            return unroot_good(h, v, good)
        case Hold(v):
            match allowed:
                case Both(alive, free):
                    return hold_good(h, v, good, alive, free)
        case Unhold(v):
            return unhold_good(h, v, good, allowed)
        case Dispose(v):
            match allowed:
                case Both(zero, unrooted):
                    return dispose_good(h, v, good, zero, unrooted)
        case Collect(batch, finalized, order):
            return collect_good(h, batch, finalized, order, good, allowed)


# -- runs --------------------------------------------------------------------

class Run[h: Heap, after: Heap](Data):
    """Any finite interleaving of allowed moves, from ``h`` to ``after``."""


@dataclass(frozen=True)
class Stop[h: Heap](Run[h, h]):
    pass


@dataclass(frozen=True)
class Then[h: Heap, after: Heap](Run[h, after]):
    move: Move
    allowed: Allowed(h, move)
    rest: Run[perform(h, move), after]


def run_good(h: Heap, after: Heap, run: Run[h, after], good: Sound[h]) -> Sound[after]:
    match run:
        case Stop():
            return good
        case Then(move, allowed, rest):
            return run_good(perform(h, move), after, rest, move_good(h, move, good, allowed))


def empty_heap() -> Heap:
    return State(
        lambda _: False, lambda _: 0, lambda _: 0, lambda _: False, lambda _: False, Nil()
    )


def in_nothing(edge: Edge, m: Member[edge, Nil()]) -> Empty:
    return impossible(m)


def empty_good() -> Sound[empty_heap()]:
    return Good(
        lambda x: Refl(),
        lambda s: lambda v: lambda m: absurd(in_nothing(Ref(s, v), m)),
        lambda s: lambda v: lambda m: absurd(in_nothing(Ref(s, v), m)),
        lambda v: lambda e: e, lambda v: lambda e: e, lambda v: lambda e: e,
    )


class Reach[h: Heap, v: Nat](Data):
    """A path of strong references leads from an owner or a root to ``v``."""


@dataclass(frozen=True)
class Owned[h: Heap, v: Nat](Reach[h, v]):
    some: Eq[1 <= h.owners(v), True]


@dataclass(frozen=True)
class Borrowed[h: Heap, v: Nat](Reach[h, v]):
    root: Eq[h.rooted(v), True]


@dataclass(frozen=True)
class Through[h: Heap, v: Nat](Reach[h, v]):
    source: Nat
    path: Reach[h, source]
    edge: Member[Ref(source, v), h.edges]


def named_is_live(h: Heap, v: Nat, reach: Reach[h, v], good: Sound[h]) -> Eq[h.live(v), True]:
    match good, reach:
        case (Good(_, _, _, owned, _, _), Owned(some)):
            return owned(v)(some)
        case (Good(_, _, _, _, borrowed, _), Borrowed(root)):
            return borrowed(v)(root)
        case (Good(_, _, targets, _, _, _), Through(s, _, edge)):
            return targets(s)(v)(edge)


def reachable_is_live(after: Heap, run: Run[empty_heap(), after], v: Nat, reach: Reach[after, v]) -> Eq[
    after.live(v), True
]:
    """After any interleaving, an object that the program can reach has its storage."""
    return named_is_live(after, v, reach, run_good(empty_heap(), after, run, empty_good()))


def no_reference_dangles(
    after: Heap, run: Run[empty_heap(), after], s: Nat, v: Nat, edge: Member[Ref(s, v), after.edges],
) -> Eq[after.live(v), True]:
    """Even garbage that still waits for its collection refers only to live storage."""
    match run_good(empty_heap(), after, run, empty_good()):
        case Good(_, _, targets, _, _, _):
            return targets(s)(v)(edge)
