"""The collector's verdict and every interleaving around it: theorems, mutants, runs."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from pcc.proof import collection, heap_safety
from pcc.proof.collection import Ref, Scan, Seed
from pcc.proof.heap_safety import (
    Acquire, Allocate, Collect, Dispose, Give, Hold, Link, Release, Root, Take, Unhold, Unlink, Unroot,
    empty_heap, perform,
)
from pcc.proof.prelude import Cons, Nil
from pcc.proof.session import CheckError, Session
from tests.proof.support import check, rejects


def test_the_theorems_check():
    session = Session()
    session.check_source("example", (
        "from pcc.proof.collection import only_reclaimed_refer, pending_release_is_kept\n"
        "from pcc.proof.heap_safety import no_reference_dangles, reachable_is_live\n"
    ))
    assert {"pcc.proof.collection", "pcc.proof.heap_safety"} <= set(session.modules)


# A run that allocates one object, makes it refer to itself, drops the owner
# and collects it. The premises of every move are proved, so ``Run`` with a
# collection in it is not empty and the theorems speak about something.
COLLECTED_CYCLE = """
from pcc.proof.collection import Pass, kept, marks_after
from pcc.proof.heap_safety import (
    Allocate, Collect, Heap, Link, Release, Run, Stop, Then, empty_heap, only, perform,
)

def never() -> Fn[Nat, Bool]:
    return lambda _: False

def garbage() -> Heap:
    return perform(perform(perform(empty_heap(), Allocate(0)), Link(0, 0)), Release(0))

def no_seed(x: Nat, chosen: Eq[0 == x, True], seed: Eq[
    kept(only(0), garbage().edges, garbage().counts, garbage().held, garbage().rooted, never(), x), True
]) -> Eq[marks_after(only(0), garbage().edges, Nil()).marked(x), True]:
    match x:
        case 0:
            return impossible(seed)
        case _:
            return impossible(chosen)

def collected() -> Run[empty_heap(), perform(garbage(), Collect(only(0), never(), Nil()))]:
    return Then(Allocate(0), Refl(), Then(Link(0, 0), Both(Refl(), Refl()), Then(
        Release(0), Refl(), Then(Collect(only(0), never(), Nil()), Pass(
            Refl(), lambda x: lambda chosen: lambda seed: no_seed(x, chosen, seed)
        ), Stop())
    )))

def storage_is_gone() -> Eq[perform(garbage(), Collect(only(0), never(), Nil())).live(0), False]:
    return Refl()
"""


def test_a_run_can_collect_a_cycle(tmp_path):
    check(tmp_path, COLLECTED_CYCLE)


def test_a_run_cannot_collect_an_owned_object(tmp_path):
    """Without the release the object is a seed, and an empty pass has skipped it."""
    owned = COLLECTED_CYCLE.replace(
        "perform(perform(perform(empty_heap(), Allocate(0)), Link(0, 0)), Release(0))",
        "perform(perform(empty_heap(), Allocate(0)), Link(0, 0))",
    )
    assert owned != COLLECTED_CYCLE
    error = rejects(tmp_path, owned, "impossible")
    assert "impossible(seed)" in (tmp_path / "sample.py").read_text().splitlines()[error.line - 1]


@pytest.mark.parametrize(("module", "original", "unsafe"), [
    # Free only a part of the batch whose references were subtracted. This is
    # what the runtime did after finalizers until it rechecked just the batch.
    (heap_safety, "return lambda x: reclaimed(batch, marks_after(batch, h.edges, order).marked, x)",
     "return lambda x: h.held(x) and reclaimed(batch, marks_after(batch, h.edges, order).marked, x)"),
    # Free storage while its references still count.
    (heap_safety, "return 0 if dead else monus(count, dropped)", "return 0 if dead else count"),
    # Free an object that a thread still counts.
    (heap_safety, "return And[Eq[h.counts(v), 0], Eq[h.rooted(v), False]]",
     "return And[Eq[h.rooted(v), False], Eq[h.rooted(v), False]]"),
    # Take a reference to an object without storage.
    (heap_safety, "case Root(v):\n            return Eq[h.live(v), True]",
     "case Root(v):\n            return Eq[h.live(v), False]"),
    # Mark an object and forget to queue it.
    (collection, "Working(insert(w.marked, x), Cons(x, w.gray)) if fresh", "Working(insert(w.marked, x), w.gray) if fresh"),
    # Drop a queued object without reading its references.
    (collection, "return visit(batch, u, edges, Working(marked, rest))\n\n\ndef act", "return Working(marked, rest)\n\n\ndef act"),
    # Follow a reference only when its target is outside the batch.
    (collection, "return push(batch(x) and not w.marked(x), w, x)", "return push(not batch(x) and not w.marked(x), w, x)"),
    # Reclaim what was marked.
    (collection, "return batch(x) and not marked(x)", "return batch(x)"),
])
def test_an_unsafe_collector_fails_in_the_kernel(module, original, unsafe):
    source = Path(module.__file__).read_text(encoding="utf-8")
    assert source.count(original) == 1
    with pytest.raises(CheckError):
        Session().check_source("broken", source.replace(original, unsafe))


# -- the model as a running program ------------------------------------------

def to_list(items):
    result = Nil()
    for item in reversed(items):
        result = Cons(item, result)
    return result


def from_list(items):
    result = []
    while isinstance(items, Cons):
        result.append(items.head)
        items = items.tail
    return result


def settled(heap, size):
    """The same state with its functions as tables, so that they stay cheap."""
    def table(f):
        values = [f(x) for x in range(size)]
        return lambda x: values[x]
    return heap_safety.State(
        table(heap.live), table(heap.owners), table(heap.counts), table(heap.held),
        table(heap.rooted), heap.edges,
    )


def reachable(heap, size):
    """An independent search from the owners and the roots."""
    edges = [(e.source, e.target) for e in from_list(heap.edges)]
    found = {x for x in range(size) if heap.owners(x) or heap.rooted(x)}
    while True:
        more = {t for s, t in edges if s in found} - found
        if not more:
            return found
        found |= more


def verdict(heap, batch, size, rng):
    """A complete marking order: every seed, with the scans mixed in."""
    never = lambda _: False  # noqa: E731
    chosen = lambda x: x in batch  # noqa: E731
    seeds = [x for x in range(size) if x in batch and collection.kept(
        chosen, heap.edges, heap.counts, heap.held, heap.rooted, never, x
    )]
    rng.shuffle(seeds)
    order = []
    for x in seeds:
        order.append(Seed(x))
        order.extend(Scan() for _ in range(rng.randrange(3)))
    order.extend(Scan() for _ in range(size))
    done = collection.marks_after(chosen, heap.edges, to_list(order))
    assert isinstance(done.gray, Nil) and all(done.marked(x) for x in seeds)
    return Collect(chosen, never, to_list(order))


def allowed_moves(heap, size):
    live = [x for x in range(size) if heap.live(x)]
    moves = [Allocate(x) for x in range(size) if not heap.live(x)][:1]
    for x in live:
        moves += [Acquire(x), Root(x), Unroot(x), Link(x, live[0]), Link(live[-1], x)]
        if heap.owners(x):
            moves += [Release(x)] * 3 + [Give(live[0], x)]
        moves.append(Unhold(x) if heap.held(x) else Hold(x))
        if heap.counts(x) == 0 and not heap.rooted(x):
            moves.append(Dispose(x))
    return moves + [move(e.source, e.target) for e in from_list(heap.edges) for move in (Unlink, Take)]


def test_random_interleavings_agree_with_a_search():
    size, collected = 6, 0
    for seed in range(60):
        rng = random.Random(seed)
        heap = empty_heap()
        for _ in range(60):
            if rng.random() < 0.15:
                batch = {x for x in range(size) if heap.live(x) and rng.random() < 0.8}
                move = verdict(heap, batch, size, rng)
            else:
                move = rng.choice(allowed_moves(heap, size))
            before = heap
            heap = settled(perform(heap, move), size)
            live = {x for x in range(size) if heap.live(x)}
            edges = [(e.source, e.target) for e in from_list(heap.edges)]
            assert reachable(heap, size) <= live, (seed, move)
            assert all(s in live and t in live for s, t in edges), (seed, move)
            for x in range(size):
                inside = sum(t == x for _, t in edges)
                assert heap.counts(x) == heap.owners(x) + inside + heap.held(x), (seed, move)
            if isinstance(move, Collect):
                freed = {x for x in range(size) if before.live(x)} - live
                assert freed <= batch and not freed & reachable(before, size)
                collected += len(freed)
    assert collected > 50


def test_a_finalizer_that_stores_its_object_in_garbage():
    """Object 1 is the batch; its finalizer stores it in object 0, whose owner goes away."""
    heap = empty_heap()
    for move in [Allocate(0), Link(0, 0), Allocate(1), Link(1, 1), Release(1), Hold(1),
                 Link(0, 1), Release(0)]:
        heap = settled(perform(heap, move), 2)
    assert reachable(heap, 2) == set()
    rng = random.Random(0)
    # The batch alone: object 0 is garbage, yet it owns object 1 until it is
    # collected itself.
    after = perform(heap, verdict(heap, {1}, 2, rng))
    assert after.live(0) and after.live(1) and Ref(0, 1) in from_list(after.edges)
    # Both together may go.
    after = perform(heap, verdict(heap, {0, 1}, 2, rng))
    assert not after.live(0) and not after.live(1)
    # A verdict on both that frees only the held one leaves a dangling reference.
    dead = heap_safety.dying(heap, lambda x: True, verdict(heap, {0, 1}, 2, rng).order)
    wrong = heap_safety.retire(heap, lambda x: heap.held(x) and dead(x))
    assert Ref(0, 1) in from_list(wrong.edges) and wrong.live(0) and not wrong.live(1)
