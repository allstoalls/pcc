"""A word that still names an object nobody needs makes no collection unsafe.

A stopped thread's frame can hold a pointer whose last use is over. The
collector takes it for a root and keeps what it reaches, which may be more than
the program can reach. ``marked_with_more`` says that marks which cover the
roots together with such stale ones cover the roots alone, and
``still_safe`` that what is disposed of by those marks leaves a sound heap: no
object that has an owner, a root or a reference from one that stays is lost.

So the machine code that lets go of a frame (``ending_blocks`` in
self_backend_x86_mir_layout.py) need not clear the pointers it is done with. An
object that one of them names is only collected later.
"""
from __future__ import annotations

from pcc.proof.candidate_revalidation import positive, residual
from pcc.proof.collection import Edge, inside, kept, or_cases, or_left, or_right, reclaimed
from pcc.proof.collector_safety import Marked, Marks, disposal_is_safe
from pcc.proof.heap_safety import Sound, State, retire
from pcc.proof.prelude import Eq, Inl, Inr, List
from pcc.proof.runtime import Bool, Fn, Nat


def and_stale(rooted: Fn[Nat, Bool], stale: Fn[Nat, Bool]) -> Fn[Nat, Bool]:
    return lambda v: rooted(v) or stale(v)


def seed_with_more(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    stale: Fn[Nat, Bool], finalized: Fn[Nat, Bool], v: Nat,
    seed: Eq[kept(batch, edges, counts, held, rooted, finalized, v), True],
) -> Eq[kept(batch, edges, counts, held, and_stale(rooted, stale), finalized, v), True]:
    """Whatever starts the marking still does when more roots are read."""
    rest = positive(residual(counts(v), inside(batch, edges, v), held(v))) or (
        not batch(v) or (counts(v) == 0 and not finalized(v))
    )
    match or_cases(rooted(v), rest, seed):
        case Inl(root):
            return or_left(rooted(v) or stale(v), rest, or_left(rooted(v), stale(v), root))
        case Inr(other):
            return or_right(rooted(v) or stale(v), rest, other)


def marked_with_more(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    stale: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
    done: Marked[batch, edges, counts, held, and_stale(rooted, stale), finalized, marked],
) -> Marked[batch, edges, counts, held, rooted, finalized, marked]:
    """Marks that cover the stale roots too cover the roots alone."""
    match done:
        case Marks(seeds, spreads):
            return Marks(
                lambda v: lambda inside_: lambda seed: seeds(v)(inside_)(
                    seed_with_more(batch, edges, counts, held, rooted, stale, finalized, v, seed)
                ),
                spreads,
            )


def still_safe(
    live: Fn[Nat, Bool], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    stale: Fn[Nat, Bool], edges: List[Edge], batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], marked: Fn[Nat, Bool],
    good: Sound[State(live, owners, counts, held, rooted, edges)],
    done: Marked[batch, edges, counts, held, and_stale(rooted, stale), finalized, marked],
) -> Sound[retire(State(live, owners, counts, held, rooted, edges), lambda v: reclaimed(batch, marked, v))]:
    """A collection that also read the stale roots leaves a sound heap."""
    return disposal_is_safe(
        live, owners, counts, held, rooted, edges, batch, finalized, marked, good,
        marked_with_more(batch, edges, counts, held, rooted, stale, finalized, marked, done),
    )
