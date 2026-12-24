"""The counting of compiled code, as moves of the heap model.

``heap_safety`` proves that no run of its moves frees what a program can reach.
Here is why the counting that ``pcc/ir/objects.py`` emits is such a run.

``Ends`` is what the emitted ``end`` does with an object that has its last
count: it gives up each slot, puts what loses its last count on a waiting list,
gives the object back or keeps it, and goes on with the list. ``ends_run`` turns
every such execution into allowed moves. So counts are exact when it is over,
and nothing reachable has ended. ``can_end`` says that there always is one: the
loop comes to an end for a heap of any shape, cycles included.

The waiting list and the pool are owners, as a stack is. A dead object that the
code keeps is a live one with one owner and no slots, so keeping it is no move at
all. A constant owns itself, and nothing ever gives that count up.

``Doing`` has the other operations, with the collections at the gates of the
allocator between them, and ``stays_reachable`` is the result for all of it.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_refl, nat_eq_true
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Action, Edge, First, Later, Member, Passed, Ref, clash, inside, into, look, tally
from pcc.proof.heap_safety import (
    Acquire, Allocate, Allowed, Collect, Dispose, Good, Heap, Link, Move, Owned, Reach, Release, Run, Sound, State, Stop, Then, Unlink,
    edge_counts, empty_good, empty_heap, in_nothing, lower, move_good, named_is_live, only, perform, released, remove, run_good,
    surviving,
)
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, suc


# -- runs --------------------------------------------------------------------

def one(h: Heap, move: Move, allowed: Allowed(h, move)) -> Run[h, perform(h, move)]:
    return Then(move, allowed, Stop())


def longer(h: Heap, middle: Heap, after: Heap, first: Run[h, middle], more: Run[middle, after]) -> Run[h, after]:
    match first:
        case Stop():
            return more
        case Then(move, allowed, rest):
            return Then(move, allowed, longer(perform(h, move), middle, after, rest, more))


# -- the end of an object ----------------------------------------------------

class Kids[edges: List[Edge], v: Nat, kids: List[Nat]](Data):
    """The slots of ``v`` name these objects, in the order in which they are visited."""


@dataclass(frozen=True)
class NoMore[edges: List[Edge], v: Nat](Kids[edges, v, Nil()]):
    none: Pi[Nat, lambda t: Fn[Member[Ref(v, t), edges], Empty]]


@dataclass(frozen=True)
class Kid[edges: List[Edge], v: Nat, c: Nat, rest: List[Nat]](Kids[edges, v, Cons(c, rest)]):
    edge: Member[Ref(v, c), edges]
    more: Kids[remove(edges, v, c), v, rest]


def passed_on(h: Heap, v: Nat, c: Nat) -> Heap:
    """A reference in a slot becomes one of the code: the count stays."""
    return perform(perform(h, Acquire(c)), Unlink(v, c))


def drop(last: Bool, h: Heap, v: Nat, c: Nat) -> Heap:
    return passed_on(h, v, c) if last else perform(h, Unlink(v, c))


def dropped(h: Heap, v: Nat, c: Nat) -> Heap:
    """One slot. A last count goes to the waiting list."""
    return drop(h.counts(c) == 1, h, v, c)


def queue(last: Bool, c: Nat, waiting: List[Nat]) -> List[Nat]:
    return Cons(c, waiting) if last else waiting


def waits(h: Heap, c: Nat, waiting: List[Nat]) -> List[Nat]:
    return queue(h.counts(c) == 1, c, waiting)


def all_dropped(h: Heap, v: Nat, kids: List[Nat]) -> Heap:
    match kids:
        case Nil():
            return h
        case Cons(c, rest):
            return all_dropped(dropped(h, v, c), v, rest)


def all_waiting(h: Heap, v: Nat, kids: List[Nat], waiting: List[Nat]) -> List[Nat]:
    match kids:
        case Nil():
            return waiting
        case Cons(c, rest):
            return all_waiting(dropped(h, v, c), v, rest, waits(h, c, waiting))


def discarded(h: Heap, v: Nat, keep: Bool) -> Heap:
    """A kept object passes from the code to its pool. Any other gives up its last count and its storage."""
    return h if keep else perform(perform(h, Release(v)), Dispose(v))


class Ends[h: Heap, v: Nat, waiting: List[Nat], after: Heap](Data):
    """``v`` has its last count. The emitted code ends it, then all that waits."""


@dataclass(frozen=True)
class Last[h: Heap, v: Nat, waiting: List[Nat], after: Heap](Ends[h, v, waiting, after]):
    kids: List[Nat]
    keep: Bool
    slots: Kids[h.edges, v, kids]
    empty: Eq[all_waiting(h, v, kids, waiting), Nil()]
    done: Eq[discarded(all_dropped(h, v, kids), v, keep), after]


@dataclass(frozen=True)
class Next[h: Heap, v: Nat, waiting: List[Nat], after: Heap](Ends[h, v, waiting, after]):
    kids: List[Nat]
    keep: Bool
    next: Nat
    rest: List[Nat]
    slots: Kids[h.edges, v, kids]
    some: Eq[all_waiting(h, v, kids, waiting), Cons(next, rest)]
    more: Ends[discarded(all_dropped(h, v, kids), v, keep), next, rest, after]


# -- what the waiting list may rely on ---------------------------------------

class Single[h: Heap, x: Nat](Data):
    """One owner has the only count of ``x``."""


@dataclass(frozen=True)
class IsSingle[h: Heap, x: Nat](Single[h, x]):
    count: Eq[h.counts(x), 1]
    owner: Eq[1 <= h.owners(x), True]
    unrooted: Eq[h.rooted(x), False]


class Line[h: Heap, items: List[Nat]](Data):
    """Each of the items has its last count, and none comes twice."""


@dataclass(frozen=True)
class Nobody[h: Heap](Line[h, Nil()]):
    pass


@dataclass(frozen=True)
class InLine[h: Heap, x: Nat, rest: List[Nat]](Line[h, Cons(x, rest)]):
    single: Single[h, x]
    others: Pi[Nat, lambda y: Fn[Member[y, rest], Eq[x == y, False]]]
    more: Line[h, rest]


def same_count(hit: Bool, n: Nat) -> Eq[lower(hit, tally(hit, n)), n]:
    match hit:
        case True:
            return Refl()
        case False:
            return Refl()


def more_owners(hit: Bool, n: Nat, e: Eq[1 <= n, True]) -> Eq[1 <= tally(hit, n), True]:
    match hit:
        case True:
            return Refl()
        case False:
            return e


def unhit(hit: Bool, n: Nat, no: Eq[hit, False]) -> Eq[lower(hit, n), n]:
    match no:
        case Refl():
            return Refl()


def full(o: Nat, i: Nat, held: Bool, e: Eq[1, counted(o, i, held)], p: Eq[1 <= o, True], q: Eq[1 <= i, True]) -> Empty:
    """An object with an owner and a reference in the heap has more than one count."""
    match held:
        case True:
            return linear(e, p, q)
        case False:
            return linear(e, p, q)


def not_named(h: Heap, s: Nat, x: Nat, good: Sound[h], edge: Member[Ref(s, x), h.edges], single: Single[h, x]) -> Empty:
    match good, single:
        case (Good(exact, _, _, _, _, _), IsSingle(count, owner, _)):
            return full(h.owners(x), into(h.edges, x), h.held(x), trans(sym(count), exact(x)), owner, edge_counts(h.edges, s, x, edge))


def other(h: Heap, v: Nat, c: Nat, x: Nat, good: Sound[h], edge: Member[Ref(v, c), h.edges], single: Single[h, x]) -> Eq[c == x, False]:
    """What a slot names is not one of the waiting objects."""
    match look(c == x):
        case Inr(no):
            return no
        case Inl(yes):
            match nat_eq_true(c, x, yes):
                case Refl():
                    return absurd(not_named(h, v, x, good, edge, single))


def turned(x: Nat, y: Nat, no: Eq[x == y, False]) -> Eq[y == x, False]:
    match look(y == x):
        case Inr(other):
            return other
        case Inl(yes):
            match nat_eq_true(y, x, yes):
                case Refl():
                    return absurd(clash(x == x, nat_eq_refl(x), no))


# -- one slot ----------------------------------------------------------------

def single_stays(last: Bool, h: Heap, v: Nat, c: Nat, x: Nat, apart: Eq[c == x, False], single: Single[h, x]) -> Single[drop(last, h, v, c), x]:
    match last, single:
        case (True, IsSingle(count, owner, unrooted)):
            return IsSingle(trans(same_count(c == x, h.counts(x)), count), more_owners(c == x, h.owners(x), owner), unrooted)
        case (False, IsSingle(count, owner, unrooted)):
            return IsSingle(trans(unhit(c == x, h.counts(x), apart), count), owner, unrooted)


def line_stays(
    last: Bool, h: Heap, v: Nat, c: Nat, items: List[Nat], good: Sound[h], edge: Member[Ref(v, c), h.edges], line: Line[h, items],
) -> Line[drop(last, h, v, c), items]:
    match items, line:
        case (Nil(), _):
            return Nobody()
        case (Cons(x, rest), InLine(single, others, more)):
            return InLine(
                single_stays(last, h, v, c, x, other(h, v, c, x, good, edge, single), single), others, line_stays(last, h, v, c, rest, good, edge, more)
            )


def new_single(h: Heap, v: Nat, c: Nat, count: Eq[h.counts(c), 1], unrooted: Eq[h.rooted(c), False]) -> Single[passed_on(h, v, c), c]:
    return IsSingle(trans(same_count(c == c, h.counts(c)), count), cong(lambda hit: 1 <= tally(hit, h.owners(c)), nat_eq_refl(c)), unrooted)


def not_waiting_at(
    h: Heap, v: Nat, c: Nat, items: List[Nat], good: Sound[h], edge: Member[Ref(v, c), h.edges], line: Line[h, items], y: Nat, m: Member[y, items],
) -> Eq[c == y, False]:
    match items, line, m:
        case (Cons(x, _), InLine(single, _, _), First()):
            return other(h, v, c, x, good, edge, single)
        case (Cons(_, rest), InLine(_, _, more), Later(below)):
            return not_waiting_at(h, v, c, rest, good, edge, more, y, below)


def not_waiting(h: Heap, v: Nat, c: Nat, items: List[Nat], good: Sound[h], edge: Member[Ref(v, c), h.edges], line: Line[h, items]) -> Pi[
    Nat, lambda y: Fn[Member[y, items], Eq[c == y, False]]
]:
    return lambda y: lambda m: not_waiting_at(h, v, c, items, good, edge, line, y, m)


def Bare(h: Heap) -> Type:
    """No borrowed root names an object that the code counts."""
    return Pi[Nat, lambda x: Eq[h.rooted(x), False]]


def past_new(v: Nat, c: Nat, waiting: List[Nat], y: Nat, m: Member[y, Cons(c, waiting)], new: Eq[v == c, False], others: Pi[Nat, lambda y: Fn[
    Member[y, waiting], Eq[v == y, False]
]]) -> Eq[v == y, False]:
    match m:
        case First():
            return new
        case Later(below):
            return others(y)(below)


def queue_line(
    last: Bool, h: Heap, v: Nat, c: Nat, waiting: List[Nat], good: Sound[h], edge: Member[Ref(v, c), h.edges], bare: Bare(h),
    line: Line[h, Cons(v, waiting)], count: Fn[Eq[last, True], Eq[h.counts(c), 1]],
) -> Line[drop(last, h, v, c), Cons(v, queue(last, c, waiting))]:
    match last, line:
        case (False, _):
            return line_stays(False, h, v, c, Cons(v, waiting), good, edge, line)
        case (True, InLine(single, others, more)):
            return InLine(
                single_stays(True, h, v, c, v, other(h, v, c, v, good, edge, single), single),
                lambda y: lambda m: past_new(v, c, waiting, y, m, turned(c, v, other(h, v, c, v, good, edge, single)), others),
                InLine(
                    new_single(h, v, c, count(Refl()), bare(c)), not_waiting(h, v, c, waiting, good, edge, more),
                    line_stays(True, h, v, c, waiting, good, edge, more),
                ),
            )


def target_lives(h: Heap, s: Nat, t: Nat, good: Sound[h], edge: Member[Ref(s, t), h.edges]) -> Eq[h.live(t), True]:
    match good:
        case Good(_, _, targets, _, _, _):
            return targets(s)(t)(edge)


def drop_run(last: Bool, h: Heap, v: Nat, c: Nat, good: Sound[h], edge: Member[Ref(v, c), h.edges]) -> Run[h, drop(last, h, v, c)]:
    match last:
        case True:
            return Then(Acquire(c), target_lives(h, v, c, good, edge), Then(Unlink(v, c), edge, Stop()))
        case False:
            return Then(Unlink(v, c), edge, Stop())


def drop_edges(last: Bool, h: Heap, v: Nat, c: Nat) -> Eq[remove(h.edges, v, c), drop(last, h, v, c).edges]:
    match last:
        case True:
            return Refl()
        case False:
            return Refl()


def drop_bare(last: Bool, h: Heap, v: Nat, c: Nat, bare: Bare(h)) -> Bare(drop(last, h, v, c)):
    match last:
        case True:
            return bare
        case False:
            return bare


def kids_of(a: List[Edge], b: List[Edge], v: Nat, kids: List[Nat], e: Eq[a, b], k: Kids[a, v, kids]) -> Kids[b, v, kids]:
    match e:
        case Refl():
            return k


# -- all slots of one object -------------------------------------------------

class Emptied[h: Heap, v: Nat, kids: List[Nat], waiting: List[Nat]](Data):
    pass


@dataclass(frozen=True)
class Empties[h: Heap, v: Nat, kids: List[Nat], waiting: List[Nat]](Emptied[h, v, kids, waiting]):
    run: Run[h, all_dropped(h, v, kids)]
    good: Sound[all_dropped(h, v, kids)]
    line: Line[all_dropped(h, v, kids), Cons(v, all_waiting(h, v, kids, waiting))]
    bare: Bare(all_dropped(h, v, kids))
    none: Pi[Nat, lambda t: Fn[Member[Ref(v, t), all_dropped(h, v, kids).edges], Empty]]


def empties(
    h: Heap, v: Nat, kids: List[Nat], waiting: List[Nat], good: Sound[h], bare: Bare(h), slots: Kids[h.edges, v, kids],
    line: Line[h, Cons(v, waiting)],
) -> Emptied[h, v, kids, waiting]:
    """When the slots are done, the object names nothing, and what waits has one count each."""
    match kids, slots:
        case (Nil(), NoMore(none)):
            return Empties(Stop(), good, line, bare, none)
        case (Cons(c, rest), Kid(edge, more)):
            match empties(
                dropped(h, v, c), v, rest, waits(h, c, waiting),
                run_good(h, dropped(h, v, c), drop_run(h.counts(c) == 1, h, v, c, good, edge), good),
                drop_bare(h.counts(c) == 1, h, v, c, bare),
                kids_of(remove(h.edges, v, c), dropped(h, v, c).edges, v, rest, drop_edges(h.counts(c) == 1, h, v, c), more),
                queue_line(h.counts(c) == 1, h, v, c, waiting, good, edge, bare, line, lambda yes: nat_eq_true(h.counts(c), 1, yes)),
            ):
                case Empties(run, good2, line2, bare2, none):
                    return Empties(
                        longer(h, dropped(h, v, c), all_dropped(h, v, kids), drop_run(h.counts(c) == 1, h, v, c, good, edge), run), good2, line2,
                        bare2, none,
                    )


# -- the object itself -------------------------------------------------------

def names_none(edges: List[Edge], v: Nat, x: Nat, none: Pi[Nat, lambda t: Fn[Member[Ref(v, t), edges], Empty]]) -> Eq[
    inside(only(v), edges, x), 0
]:
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            match look(v == s):
                case Inr(no):
                    return trans(cong(lambda b: tally(b and t == x, inside(only(v), rest, x)), no), names_none(
                        rest, v, x, lambda t: lambda m: none(t)(Later(m))
                    ))
                case Inl(yes):
                    match nat_eq_true(v, s, yes):
                        case Refl():
                            return absurd(none(t)(First()))


def last_given(h: Heap, v: Nat, single: Single[h, v]) -> Eq[perform(h, Release(v)).counts(v), 0]:
    match single:
        case IsSingle(count, _, _):
            return trans(cong(lambda hit: lower(hit, h.counts(v)), nat_eq_refl(v)), cong(lambda n: monus(n, 1), count))


def give_run(h: Heap, v: Nat, single: Single[h, v]) -> Run[h, discarded(h, v, False)]:
    match single:
        case IsSingle(_, owner, unrooted):
            return Then(Release(v), owner, Then(Dispose(v), Both(last_given(h, v, single), unrooted), Stop()))


def untouched(v: Nat, x: Nat, count: Nat, gone: Nat, apart: Eq[v == x, False], none: Eq[gone, 0]) -> Eq[
    released(v == x, lower(v == x, count), gone), count
]:
    match none:
        case Refl():
            return trans(cong(lambda hit: released(hit, lower(hit, count), 0), apart), Refl())


def give_single(
    h: Heap, v: Nat, x: Nat, none: Pi[Nat, lambda t: Fn[Member[Ref(v, t), h.edges], Empty]], apart: Eq[v == x, False], single: Single[h, x],
) -> Single[discarded(h, v, False), x]:
    match single:
        case IsSingle(count, owner, unrooted):
            return IsSingle(
                trans(untouched(v, x, h.counts(x), inside(only(v), h.edges, x), apart, names_none(h.edges, v, x, none)), count),
                trans(cong(lambda hit: 1 <= lower(hit, h.owners(x)), apart), owner), unrooted,
            )


def give_line(
    h: Heap, v: Nat, items: List[Nat], none: Pi[Nat, lambda t: Fn[Member[Ref(v, t), h.edges], Empty]],
    apart: Pi[Nat, lambda y: Fn[Member[y, items], Eq[v == y, False]]], line: Line[h, items],
) -> Line[discarded(h, v, False), items]:
    match items, line:
        case (Nil(), _):
            return Nobody()
        case (Cons(x, rest), InLine(single, others, more)):
            return InLine(
                give_single(h, v, x, none, apart(x)(First()), single), others,
                give_line(h, v, rest, none, lambda y: lambda m: apart(y)(Later(m)), more),
            )


class Discarded[h: Heap, v: Nat, keep: Bool, rest: List[Nat]](Data):
    pass


@dataclass(frozen=True)
class Discards[h: Heap, v: Nat, keep: Bool, rest: List[Nat]](Discarded[h, v, keep, rest]):
    run: Run[h, discarded(h, v, keep)]
    good: Sound[discarded(h, v, keep)]
    line: Line[discarded(h, v, keep), rest]
    bare: Bare(discarded(h, v, keep))


def discards(
    h: Heap, v: Nat, keep: Bool, rest: List[Nat], good: Sound[h], bare: Bare(h), none: Pi[Nat, lambda t: Fn[Member[Ref(v, t), h.edges], Empty]],
    line: Line[h, Cons(v, rest)],
) -> Discarded[h, v, keep, rest]:
    match keep, line:
        case (True, InLine(_, _, more)):
            return Discards(Stop(), good, more, bare)
        case (False, InLine(single, others, more)):
            return Discards(
                give_run(h, v, single), run_good(h, discarded(h, v, False), give_run(h, v, single), good), give_line(h, v, rest, none, others, more),
                bare,
            )


# -- the whole of it ---------------------------------------------------------

class Ended[h: Heap, after: Heap](Data):
    pass


@dataclass(frozen=True)
class EndsWell[h: Heap, after: Heap](Ended[h, after]):
    run: Run[h, after]
    good: Sound[after]
    bare: Bare(after)


def same_line(h: Heap, v: Nat, a: List[Nat], b: List[Nat], e: Eq[a, b], line: Line[h, Cons(v, a)]) -> Line[h, Cons(v, b)]:
    match e:
        case Refl():
            return line


def ends_run(
    h: Heap, v: Nat, waiting: List[Nat], after: Heap, good: Sound[h], bare: Bare(h), line: Line[h, Cons(v, waiting)],
    ends: Ends[h, v, waiting, after],
) -> Ended[h, after]:
    """Every execution of ``end`` is a run of allowed moves, and counts are exact after it."""
    match ends:
        case Last(kids, keep, slots, empty, done):
            match empties(h, v, kids, waiting, good, bare, slots, line):
                case Empties(run, good2, line2, bare2, none):
                    match discards(
                        all_dropped(h, v, kids), v, keep, Nil(), good2, bare2, none,
                        same_line(all_dropped(h, v, kids), v, all_waiting(h, v, kids, waiting), Nil(), empty, line2),
                    ):
                        case Discards(run2, good3, _, bare3):
                            match done:
                                case Refl():
                                    return EndsWell(
                                        longer(h, all_dropped(h, v, kids), discarded(all_dropped(h, v, kids), v, keep), run, run2), good3, bare3
                                    )
        case Next(kids, keep, next, rest, slots, some, more):
            match empties(h, v, kids, waiting, good, bare, slots, line):
                case Empties(run, good2, line2, bare2, none):
                    match discards(
                        all_dropped(h, v, kids), v, keep, Cons(next, rest), good2, bare2, none,
                        same_line(all_dropped(h, v, kids), v, all_waiting(h, v, kids, waiting), Cons(next, rest), some, line2),
                    ):
                        case Discards(run2, good3, line3, bare3):
                            match ends_run(
                                discarded(all_dropped(h, v, kids), v, keep), next, rest, after, good3, bare3, line3, more
                            ):
                                case EndsWell(run4, good4, bare4):
                                    return EndsWell(
                                        longer(
                                            h, all_dropped(h, v, kids), after, run,
                                            longer(all_dropped(h, v, kids), discarded(all_dropped(h, v, kids), v, keep), after, run2, run4),
                                        ), good4, bare4,
                                    )


# -- the loop comes to an end ------------------------------------------------

class HasKids[edges: List[Edge], v: Nat](Data):
    pass


@dataclass(frozen=True)
class TheKids[edges: List[Edge], v: Nat](HasKids[edges, v]):
    kids: List[Nat]
    slots: Kids[edges, v, kids]


def cut_later(a: Nat, b: Nat, rest: List[Edge], v: Nat, c: Nat, apart: Eq[a == v, False]) -> Eq[
    Cons(Ref(a, b), remove(rest, v, c)), remove(Cons(Ref(a, b), rest), v, c)
]:
    return sym(cong(lambda hit: rest if hit and b == c else Cons(Ref(a, b), remove(rest, v, c)), apart))


def cut_here(b: Nat, rest: List[Edge], v: Nat) -> Eq[rest, remove(Cons(Ref(v, b), rest), v, b)]:
    return sym(cong(lambda hit: rest if hit else Cons(Ref(v, b), remove(rest, v, b)), both(nat_eq_refl(v), nat_eq_refl(b))))


def not_first(a: Nat, b: Nat, rest: List[Edge], v: Nat, t: Nat, apart: Eq[a == v, False], none: Pi[Nat, lambda t: Fn[Member[Ref(v, t), rest], Empty]], m: Member[
    Ref(v, t), Cons(Ref(a, b), rest)
]) -> Empty:
    match m:
        case First():
            return clash(v == v, nat_eq_refl(v), apart)
        case Later(below):
            return none(t)(below)


def under(a: Nat, b: Nat, rest: List[Edge], v: Nat, kids: List[Nat], apart: Eq[a == v, False], slots: Kids[rest, v, kids]) -> Kids[
    Cons(Ref(a, b), rest), v, kids
]:
    match kids, slots:
        case (Nil(), NoMore(none)):
            return NoMore(lambda t: lambda m: not_first(a, b, rest, v, t, apart, none, m))
        case (Cons(c, more_kids), Kid(edge, more)):
            return Kid(Later(edge), kids_of(
                Cons(Ref(a, b), remove(rest, v, c)), remove(Cons(Ref(a, b), rest), v, c), v, more_kids, cut_later(a, b, rest, v, c, apart),
                under(a, b, remove(rest, v, c), v, more_kids, apart, more),
            ))


def kids_exist(edges: List[Edge], v: Nat) -> HasKids[edges, v]:
    match edges:
        case Nil():
            return TheKids(Nil(), NoMore(lambda t: lambda m: in_nothing(Ref(v, t), m)))
        case Cons(Ref(a, b), rest):
            match kids_exist(rest, v), look(a == v):
                case (TheKids(kids, slots), Inr(no)):
                    return TheKids(kids, under(a, b, rest, v, kids, no, slots))
                case (TheKids(kids, slots), Inl(yes)):
                    match nat_eq_true(a, v, yes):
                        case Refl():
                            return TheKids(Cons(b, kids), Kid(First(), kids_of(rest, remove(Cons(Ref(a, b), rest), a, b), a, kids, cut_here(b, rest, a), slots)))


def many[A: Type](items: List[A]) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(many(rest))


def cut_size(edges: List[Edge], v: Nat, c: Nat, edge: Member[Ref(v, c), edges]) -> Eq[suc(many(remove(edges, v, c))), many(edges)]:
    match edges:
        case Nil():
            return impossible(edge)
        case Cons(Ref(a, b), rest):
            match look(a == v and b == c):
                case Inl(yes):
                    return cong(lambda hit: suc(many(rest if hit else Cons(Ref(a, b), remove(rest, v, c)))), yes)
                case Inr(no):
                    match edge:
                        case First():
                            return absurd(clash(v == v and c == c, both(nat_eq_refl(v), nat_eq_refl(c)), no))
                        case Later(below):
                            return trans(
                                cong(lambda hit: suc(many(rest if hit else Cons(Ref(a, b), remove(rest, v, c)))), no),
                                cong(lambda n: suc(n), cut_size(rest, v, c, below)),
                            )


def queue_size(last: Bool, c: Nat, waiting: List[Nat]) -> Eq[many(queue(last, c, waiting)) <= suc(many(waiting)), True]:
    match last:
        case True:
            return linear()
        case False:
            return linear()


def slot_size(edges: Nat, cut: Nat, more: Nat, waiting: Nat, all: Nat, a: Eq[suc(cut), edges], b: Eq[more <= suc(waiting), True], c: Eq[
    all <= cut + more, True
]) -> Eq[all <= edges + waiting, True]:
    return linear(a, b, c)


def itself(n: Nat) -> Eq[n <= n, True]:
    return linear()


def slots_size(h: Heap, v: Nat, kids: List[Nat], waiting: List[Nat], slots: Kids[h.edges, v, kids]) -> Eq[
    many(all_dropped(h, v, kids).edges) + many(all_waiting(h, v, kids, waiting)) <= many(h.edges) + many(waiting), True
]:
    """Each slot takes one reference away and lets at most one object wait."""
    match kids, slots:
        case (Nil(), _):
            return itself(many(h.edges) + many(waiting))
        case (Cons(c, rest), Kid(edge, more)):
            return slot_size(
                many(h.edges), many(remove(h.edges, v, c)), many(waits(h, c, waiting)), many(waiting),
                many(all_dropped(dropped(h, v, c), v, rest).edges) + many(all_waiting(dropped(h, v, c), v, rest, waits(h, c, waiting))),
                cut_size(h.edges, v, c, edge), queue_size(h.counts(c) == 1, c, waiting), trans(
                    cong(
                        lambda edges: many(all_dropped(dropped(h, v, c), v, rest).edges) + many(all_waiting(dropped(h, v, c), v, rest, waits(h, c, waiting)))
                        <= many(edges) + many(waits(h, c, waiting)), drop_edges(h.counts(c) == 1, h, v, c)
                    ),
                    slots_size(dropped(h, v, c), v, rest, waits(h, c, waiting), kids_of(
                        remove(h.edges, v, c), dropped(h, v, c).edges, v, rest, drop_edges(h.counts(c) == 1, h, v, c), more
                    )),
                ),
            )


def one_edge(gone: Bool, s: Nat, t: Nat, left: List[Edge], rest: List[Edge], e: Eq[many(left) <= many(rest), True]) -> Eq[
    many(left if gone else Cons(Ref(s, t), left)) <= suc(many(rest)), True
]:
    match gone:
        case True:
            return linear(e)
        case False:
            return linear(e)


def fewer_edges(dead: Fn[Nat, Bool], edges: List[Edge]) -> Eq[many(surviving(dead, edges)) <= many(edges), True]:
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            return one_edge(dead(s), s, t, surviving(dead, rest), rest, fewer_edges(dead, rest))


def discard_size(h: Heap, v: Nat, keep: Bool) -> Eq[many(discarded(h, v, keep).edges) <= many(h.edges), True]:
    match keep:
        case True:
            return itself(many(h.edges))
        case False:
            return fewer_edges(only(v), h.edges)


class CanEnd[h: Heap, v: Nat, waiting: List[Nat]](Data):
    pass


@dataclass(frozen=True)
class ItEnds[h: Heap, v: Nat, waiting: List[Nat]](CanEnd[h, v, waiting]):
    after: Heap
    ends: Ends[h, v, waiting, after]


def less_left(fuel: Nat, edges: Nat, left: Nat, given: Nat, waiting: Nat, rest: Nat, enough: Eq[edges + waiting < suc(fuel), True], a: Eq[
    left + suc(rest) <= edges + waiting, True
], b: Eq[given <= left, True]) -> Eq[given + rest < fuel, True]:
    return linear(enough, a, b)


def no_steps(n: Nat, e: Eq[n < 0, True]) -> Empty:
    return linear(e)


def next_one(
    keep: Fn[Nat, Bool], h: Heap, v: Nat, waiting: List[Nat], kids: List[Nat], slots: Kids[h.edges, v, kids], items: List[Nat],
    same: Eq[all_waiting(h, v, kids, waiting), items],
    go: Pi[Nat, lambda next: Pi[List[Nat], lambda rest: Fn[
        Eq[all_waiting(h, v, kids, waiting), Cons(next, rest)], CanEnd[discarded(all_dropped(h, v, kids), v, keep(v)), next, rest]
    ]]],
) -> CanEnd[h, v, waiting]:
    match items:
        case Nil():
            return ItEnds(discarded(all_dropped(h, v, kids), v, keep(v)), Last(kids, keep(v), slots, same, Refl()))
        case Cons(next, rest):
            match go(next)(rest)(same):
                case ItEnds(after, more):
                    return ItEnds(after, Next(kids, keep(v), next, rest, slots, same, more))


def can_end(fuel: Nat, keep: Fn[Nat, Bool], h: Heap, v: Nat, waiting: List[Nat], enough: Eq[many(h.edges) + many(waiting) < fuel, True]) -> CanEnd[
    h, v, waiting
]:
    """The loop ends after at most as many objects as there are references, whatever the heap looks like and whatever the pools keep."""
    match fuel:
        case 0:
            return absurd(no_steps(many(h.edges) + many(waiting), enough))
        case _:
            match kids_exist(h.edges, v):
                case TheKids(kids, slots):
                    return next_one(
                        keep, h, v, waiting, kids, slots, all_waiting(h, v, kids, waiting), Refl(),
                        lambda next: lambda rest: lambda some: can_end(
                            fuel - 1, keep, discarded(all_dropped(h, v, kids), v, keep(v)), next, rest, less_left(
                                fuel - 1, many(h.edges), many(all_dropped(h, v, kids).edges), many(discarded(all_dropped(h, v, kids), v, keep(v)).edges),
                                many(waiting), many(rest), enough,
                                trans(cong(lambda items: many(all_dropped(h, v, kids).edges) + many(items) <= many(h.edges) + many(waiting), sym(some)),
                                      slots_size(h, v, kids, waiting, slots)),
                                discard_size(all_dropped(h, v, kids), v, keep(v)),
                            )
                        ),
                    )


def in_nobody(v: Nat, y: Nat, m: Member[y, Nil()]) -> Eq[v == y, False]:
    return impossible(m)
