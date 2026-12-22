"""Marks that cover every seed and are closed under references make a batch's disposal safe.

The theorems about the source end in the two facts that ``Marked`` holds. The
rest is about the model alone: with them, the unmarked objects of the batch
have no owner, no root and no reference from an object that stays.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both, le_add, le_add_left, le_trans, not_of_false
from pcc.proof.collection import (
    Edge, Exact, Member, Ref, below_one, clash, inside, kept, kept_when_owned, look, not_true, or_left, outside,
    outside_counts, reclaimed, tally_hit,
)
from pcc.proof.candidate_revalidation import positive, residual
from pcc.proof.collector_verdict import from_object, graph, join, listed
from pcc.proof.heap_safety import Good, Heap, Sound, State, retire, retire_good
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, absurd, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, impossible


class Marked[
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
](Data):
    """Every seed of the batch is marked, and marks spread along the batch's references."""


@dataclass(frozen=True)
class Marks[
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
](Marked[batch, edges, counts, held, rooted, finalized, marked]):
    seeds: Pi[Nat, lambda v: Fn[
        Eq[batch(v), True], Eq[kept(batch, edges, counts, held, rooted, finalized, v), True], Eq[marked(v), True]
    ]]
    spreads: Pi[Nat, lambda u: Pi[Nat, lambda v: Fn[
        Member[Ref(u, v), edges], Eq[batch(u), True], Eq[batch(v), True], Eq[marked(u), True], Eq[marked(v), True]
    ]]]


def no_seed(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
    done: Marked[batch, edges, counts, held, rooted, finalized, marked], v: Nat, gone: Eq[reclaimed(batch, marked, v), True],
    seed: Eq[kept(batch, edges, counts, held, rooted, finalized, v), True],
) -> Empty:
    match done:
        case Marks(seeds, _):
            return clash(
                marked(v), seeds(v)(band_left(batch(v), not marked(v), gone))(seed),
                not_true(marked(v), band_right(batch(v), not marked(v), gone)),
            )


def unowned(
    batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool], exact: Exact(edges, owners, counts, held),
    done: Marked[batch, edges, counts, held, rooted, finalized, marked], v: Nat, gone: Eq[reclaimed(batch, marked, v), True],
) -> Eq[owners(v), 0]:
    match look(1 <= owners(v)):
        case Inr(none):
            return below_one(owners(v), none)
        case Inl(owned):
            return absurd(no_seed(
                batch, edges, counts, held, rooted, finalized, marked, done, v, gone,
                kept_when_owned(
                    batch, edges, owners, counts, held, rooted, finalized, exact, v,
                    le_trans(
                        1, owners(v), owners(v) + outside(batch, edges, v), owned, le_add(owners(v), outside(batch, edges, v))
                    ),
                ),
            ))


def unrooted(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
    done: Marked[batch, edges, counts, held, rooted, finalized, marked], v: Nat, gone: Eq[reclaimed(batch, marked, v), True],
) -> Eq[rooted(v), False]:
    match look(rooted(v)):
        case Inr(none):
            return none
        case Inl(root):
            return absurd(no_seed(
                batch, edges, counts, held, rooted, finalized, marked, done, v, gone,
                or_left(
                    rooted(v),
                    positive(residual(counts(v), inside(batch, edges, v), held(v)))
                    or (not batch(v) or (counts(v) == 0 and not finalized(v))),
                    root,
                ),
            ))


def closed(
    batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool], exact: Exact(edges, owners, counts, held),
    done: Marked[batch, edges, counts, held, rooted, finalized, marked], u: Nat, v: Nat, edge: Member[Ref(u, v), edges],
    gone: Eq[reclaimed(batch, marked, v), True],
) -> Eq[reclaimed(batch, marked, u), True]:
    match look(batch(u)):
        case Inr(out):
            return absurd(no_seed(
                batch, edges, counts, held, rooted, finalized, marked, done, v, gone,
                kept_when_owned(
                    batch, edges, owners, counts, held, rooted, finalized, exact, v,
                    le_trans(
                        1, outside(batch, edges, v), owners(v) + outside(batch, edges, v),
                        outside_counts(batch, edges, u, v, edge, out), le_add_left(owners(v), outside(batch, edges, v)),
                    ),
                ),
            ))
        case Inl(chosen):
            match look(marked(u)), done:
                case (Inr(unmarked), _):
                    return both(chosen, not_of_false(marked(u), unmarked))
                case (Inl(reached), Marks(_, spreads)):
                    return absurd(clash(
                        marked(v), spreads(u)(v)(edge)(chosen)(band_left(batch(v), not marked(v), gone))(reached),
                        not_true(marked(v), band_right(batch(v), not marked(v), gone)),
                    ))


def disposal_is_safe(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    edges: List[Edge], batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
    good: Sound[State(live, owners, counts, held, rooted, edges)],
    done: Marked[batch, edges, counts, held, rooted, finalized, marked],
) -> Sound[retire(State(live, owners, counts, held, rooted, edges), lambda v: reclaimed(batch, marked, v))]:
    """After the unmarked objects are gone, every count is exact and whatever is named has storage."""
    match good:
        case Good(exact, sources, targets, owned, borrowed, holds):
            return retire_good(
                State(live, owners, counts, held, rooted, edges), lambda v: reclaimed(batch, marked, v),
                Good(exact, sources, targets, owned, borrowed, holds),
                lambda v: lambda gone: unowned(batch, edges, owners, counts, held, rooted, finalized, marked, exact, done, v, gone),
                lambda v: lambda gone: unrooted(batch, edges, counts, held, rooted, finalized, marked, done, v, gone),
                lambda u: lambda v: lambda edge: lambda gone: closed(
                    batch, edges, owners, counts, held, rooted, finalized, marked, exact, done, u, v, edge, gone
                ),
            )
