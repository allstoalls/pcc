"""Programs of compiled code that counts its own objects.

``Doing`` lists what such code does to the heap: it takes a second count, gives
one up, ends an object, makes one, stores what it owns in a slot and takes a slot
over. At a gate anything that the heap model allows can happen, a collection
above all. Two theorems hold for every program:

``stays_reachable``: what the code owns, and all that can be reached from it, has
its storage.

``lost_cycle_goes``: a set of objects that nothing outside it names is gone after
the next collection whose batch has it. So a cycle that a program has let go does
not stay.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collection import Action, Member, Ref, marks_after, reclaimed
from pcc.proof.collector_counted_garbage import FromKept, Garbage, garbage_goes
from pcc.proof.collector_counted_heap import (
    Bare, Ended, Ends, EndsWell, InLine, IsSingle, Nobody, ends_run, in_nobody, longer, one, passed_on,
)
from pcc.proof.heap_safety import (
    Acquire, Allocate, Collect, Good, Heap, Link, Reach, Release, Run, Sound, Stop, Then, Unlink, empty_good, empty_heap, named_is_live, perform,
    run_good,
)
from pcc.proof.prelude import Both, Eq, List, Nil, Refl, Unit, cong
from pcc.proof.runtime import Bool, Data, Fn, Nat


class Doing[h: Heap, after: Heap](Data):
    pass


@dataclass(frozen=True)
class Rests[h: Heap](Doing[h, h]):
    pass


@dataclass(frozen=True)
class Retains[h: Heap, after: Heap](Doing[h, after]):
    """A second count for an object that the code can reach."""
    target: Nat
    reach: Reach[h, target]
    more: Doing[perform(h, Acquire(target)), after]


@dataclass(frozen=True)
class GivesUp[h: Heap, after: Heap](Doing[h, after]):
    """One count of several."""
    target: Nat
    owner: Eq[1 <= h.owners(target), True]
    several: Eq[h.counts(target) == 1, False]
    more: Doing[perform(h, Release(target)), after]


@dataclass(frozen=True)
class EndsOne[h: Heap, after: Heap](Doing[h, after]):
    """The last count."""
    target: Nat
    owner: Eq[1 <= h.owners(target), True]
    last: Eq[h.counts(target), 1]
    ended: Heap
    ends: Ends[h, target, Nil(), ended]
    more: Doing[ended, after]


@dataclass(frozen=True)
class Makes[h: Heap, after: Heap](Doing[h, after]):
    target: Nat
    new: Eq[h.live(target), False]
    more: Doing[perform(h, Allocate(target)), after]


@dataclass(frozen=True)
class Stores[h: Heap, after: Heap](Doing[h, after]):
    """A count that the code owns goes into a slot of an object that it can reach."""
    source: Nat
    target: Nat
    reach: Reach[h, source]
    owner: Eq[1 <= h.owners(target), True]
    more: Doing[perform(perform(h, Link(source, target)), Release(target)), after]


@dataclass(frozen=True)
class TakesOver[h: Heap, after: Heap](Doing[h, after]):
    """The count of a slot becomes one of the code, when the object ends or the slot is written."""
    source: Nat
    target: Nat
    edge: Member[Ref(source, target), h.edges]
    more: Doing[passed_on(h, source, target), after]


@dataclass(frozen=True)
class Gate[h: Heap, after: Heap](Doing[h, after]):
    """The allocator gives the rest of the process and the collector their turn."""
    middle: Heap
    others: Run[h, middle]
    bare: Bare(middle)
    more: Doing[middle, after]


def owned_lives(h: Heap, v: Nat, good: Sound[h], owner: Eq[1 <= h.owners(v), True]) -> Eq[h.live(v), True]:
    match good:
        case Good(_, _, _, owned, _, _):
            return owned(v)(owner)


def named_lives(h: Heap, s: Nat, t: Nat, good: Sound[h], edge: Member[Ref(s, t), h.edges]) -> Eq[h.live(t), True]:
    match good:
        case Good(_, _, targets, _, _, _):
            return targets(s)(t)(edge)


def goes_on(h: Heap, middle: Heap, after: Heap, run: Run[h, middle], rest: Ended[middle, after]) -> Ended[h, after]:
    match rest:
        case EndsWell(more, good, bare):
            return EndsWell(longer(h, middle, after, run, more), good, bare)


def then_more(
    h: Heap, middle: Heap, after: Heap, run: Run[h, middle], good: Sound[h], bare: Bare(middle), more: Doing[middle, after],
) -> Ended[h, after]:
    return goes_on(h, middle, after, run, doing_run(middle, after, run_good(h, middle, run, good), bare, more))


def doing_run(h: Heap, after: Heap, good: Sound[h], bare: Bare(h), doing: Doing[h, after]) -> Ended[h, after]:
    """Whatever the code does is a run of allowed moves."""
    match doing:
        case Rests():
            return EndsWell(Stop(), good, bare)
        case Retains(v, reach, more):
            return then_more(h, perform(h, Acquire(v)), after, one(h, Acquire(v), named_is_live(h, v, reach, good)), good, bare, more)
        case GivesUp(v, owner, _, more):
            return then_more(h, perform(h, Release(v)), after, one(h, Release(v), owner), good, bare, more)
        case Makes(v, new, more):
            return then_more(h, perform(h, Allocate(v)), after, one(h, Allocate(v), new), good, bare, more)
        case Stores(s, v, reach, owner, more):
            return then_more(
                h, perform(perform(h, Link(s, v)), Release(v)), after,
                Then(Link(s, v), Both(named_is_live(h, s, reach, good), owned_lives(h, v, good, owner)), Then(Release(v), owner, Stop())),
                good, bare, more,
            )
        case TakesOver(s, v, edge, more):
            return then_more(
                h, passed_on(h, s, v), after, Then(Acquire(v), named_lives(h, s, v, good, edge), Then(Unlink(s, v), edge, Stop())), good, bare, more
            )
        case EndsOne(v, owner, last, ended, ends, more):
            match ends_run(h, v, Nil(), ended, good, bare, InLine(
                IsSingle(last, owner, bare(v)), lambda y: lambda m: in_nobody(v, y, m), Nobody()
            ), ends):
                case EndsWell(run, good2, bare2):
                    return goes_on(h, ended, after, run, doing_run(ended, after, good2, bare2, more))
        case Gate(middle, others, bare2, more):
            return goes_on(h, middle, after, others, doing_run(middle, after, run_good(h, middle, others, good), bare2, more))


# -- the two results ---------------------------------------------------------

def runs_well(after: Heap, doing: Doing[empty_heap(), after]) -> Ended[empty_heap(), after]:
    return doing_run(empty_heap(), after, empty_good(), lambda x: Refl(), doing)


def stays_reachable(after: Heap, doing: Doing[empty_heap(), after], v: Nat, reach: Reach[after, v]) -> Eq[after.live(v), True]:
    """No program and no collection at its gates ends an object that the program can still reach."""
    match runs_well(after, doing):
        case EndsWell(_, good, _):
            return named_is_live(after, v, reach, good)


def lost_cycle_goes(
    after: Heap, doing: Doing[empty_heap(), after], set: Fn[Nat, Bool], batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
    garbage: Garbage[set, batch, after.edges, after.owners, after.counts, after.rooted],
    seeds: FromKept(batch, after.edges, after.counts, after.held, after.rooted, finalized, order), x: Nat, member: Eq[set(x), True],
) -> Eq[perform(after, Collect(batch, finalized, order)).live(x), False]:
    """What the program has lost has no storage after the collection."""
    match runs_well(after, doing):
        case EndsWell(_, Good(exact, _, _, _, _, _), _):
            return cong(lambda gone: not gone and after.live(x), garbage_goes(
                set, batch, after.edges, after.owners, after.counts, after.held, after.rooted, finalized, order, exact, garbage, seeds, x, member
            ))
