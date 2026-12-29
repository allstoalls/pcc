"""Objects that compiled code counts itself: what is proved, and that a wrong runtime source has no proof."""

from __future__ import annotations

from pathlib import Path
import random

import pytest

from pcc.proof import extract, extract_counted
from pcc.proof.collection import Ref
from pcc.proof.collector_counted_heap import all_dropped, all_waiting, discarded
from pcc.proof.heap_safety import State as Heap
from pcc.proof.prelude import Cons, Nil
from pcc.proof.session import CheckError, Session

PROOF = Path(extract_counted.__file__).parent
RUNTIME = Path(extract.RUNTIME)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "collector_counted_source.py").read_text("utf-8") == extract_counted.translate(), (
        "run python -m pcc.proof.extract_counted > pcc/proof/collector_counted_source.py and repair the proofs"
    )


# -- the claims --------------------------------------------------------------

# The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
SLOTS = '''
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_counted_slots import Counted, Shape, begun, leaves, total, visits_slots, walk
from pcc.proof.collector_counted_source import pcc_gc_visit_object_slots
from pcc.proof.collector_counted_walk import Sane, reported, subtracts_counted
from pcc.proof.collector_refinement import Frame, Indexed, Layout, Scratched, subtracts
from pcc.proof.memory import At, Flags, Memory, Out, Ptr, World, bind, visit_slots
from pcc.proof.prelude import Eq, Unit
from pcc.proof.runtime import Bool, Fn, Int, Nat, suc


def the_visitor_walks_over_all_slots(
    spare: Nat, w: World, h: Host, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, b: Nat, s: Shape,
    object: Counted[m, b, s], low: Eq[b < m.next, True], known: Eq[s.descriptor < m.next, True],
    room: Eq[total(s) <= 9223372036854775807, True],
) -> Eq[
    pcc_gc_visit_object_slots(spare + suc(total(s)), w, h, m, At(b, 0), visitor, context),
    bind(walk(visitor, begun(m), b, 0 + s.start, 0, total(s)), leaves(m.next, total(s))),
]:
    return visits_slots(spare, w, h, m, visitor, context, b, s, object, low, known, room)


def the_verdict_sees_each_reference_once(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int], b: Nat, start: Nat,
    all: Nat, index: Indexed[w, k], sane: Sane(before, b, start, all), apart: Eq[k.is_node(b), False],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
) -> Eq[walk(subtracts(w), m, b, start, 0, all), visit_slots(subtracts(w), m, reported(before, b, start, 0, all))]:
    return subtracts_counted(w, k, active, flags, before, m, left, b, start, all, index, sane, apart, scratch, frame)
'''

PASSES = '''
from pcc.proof.collector_clear import Pays, Tagged, clear_all, cut, frees
from pcc.proof.collector_counted_clear import Owned, clearing, clears_counted
from pcc.proof.collector_counted_passes import marks_counted
from pcc.proof.collector_counted_slots import walk
from pcc.proof.collector_counted_walk import Sane, kids, reported
from pcc.proof.collector_ground import Ground, Kept, Parted
from pcc.proof.collector_marking import Known, marks
from pcc.proof.collector_progress import room
from pcc.proof.collector_worklist import Painted, Queued, Setting
from pcc.proof.memory import At, Flags, Memory, State, visit_slots
from pcc.proof.prelude import Eq, List
from pcc.proof.runtime import Bool, Fn, Int, Nat


def the_marking_sees_each_reference(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], q: Nat, cap: Nat, known: Known[s], painted: Painted[s, f, m],
    queue: Queued[s, m, q, cap, gray], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True], b: Nat, start: Nat, all: Nat,
    sane: Sane(s.before, b, start, all), apart: Eq[s.k.is_node(b), False],
) -> Eq[
    walk(marks(fuel, s.w, At(s.desk, 0)), m, b, start, 0, all),
    visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, reported(s.before, b, start, 0, all)),
]:
    return marks_counted(fuel, s, m, f, gray, q, cap, known, painted, queue, enough, b, start, all, sane, apart)


def the_disposal_empties_each_slot_once(
    s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory, b: Nat,
    start: Nat, all: Nat, apart: Parted[s], kept: Kept[cut(s, done), g, counts, m], subset: Eq[s.base.globals(0), State(active)],
    tags: Tagged[s, kind], owned: Owned[s, done, b, start, all],
    pays: Pays(lambda v: frees(s.k, active, g, kind, v), counts, kids(s.base, b, start, 0, all)),
) -> Eq[walk(clearing(s.w), m, b, start, 0, all), clear_all(s.w, m, reported(s.base, b, start, 0, all))]:
    return clears_counted(s, done, active, g, kind, counts, m, b, start, all, apart, kept, subset, tags, owned, pays)
'''

STORAGE = '''
from pcc.proof.collector_counted_alloc import (
    Described, Fits, Form, Ready, allocates, answer, given_back, holds_nothing, is_object, made, made_other, refuses, shape, size_of,
    turns_back,
)
from pcc.proof.collector_counted_free import Freed, Head, frees, frees_once
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_counted_slots import Counted, total
from pcc.proof.collector_counted_source import pcc_rt_object_alloc, pcc_rt_object_free
from pcc.proof.collector_counted_walk import reported
from pcc.proof.memory import At, Done, Fault, Flags, Gone, Memory, Null, World
from pcc.proof.prelude import Eq, Nil
from pcc.proof.runtime import Int, Nat, nonneg


def a_new_object(
    fuel: Nat, w: World, h: Host, m: Memory, f: Form, elements: Nat, here: Described[m, f], there: Described[h.gate(m), f],
    fits: Fits[f, elements], ready: Ready[m], room: Eq[w.room(h.gate(m).next), True], known: Eq[f.descriptor < h.gate(m).next, True],
    accepted: Eq[answer(h, At(h.gate(m).next, 0)) < nonneg(0), False],
) -> Eq[
    pcc_rt_object_alloc(fuel, w, h, m, At(f.descriptor, 0), nonneg(elements)),
    Done(made(h.gate(m), f, elements), At(h.gate(m).next, 0)),
]:
    return allocates(fuel, w, h, m, f, elements, here, there, fits, ready, room, known, accepted)


def no_storage(
    fuel: Nat, w: World, h: Host, m: Memory, f: Form, elements: Nat, here: Described[m, f], fits: Fits[f, elements], ready: Ready[m],
    full: Eq[w.room(h.gate(m).next), False],
) -> Eq[pcc_rt_object_alloc(fuel, w, h, m, At(f.descriptor, 0), nonneg(elements)), Done(h.gate(m), Null())]:
    return refuses(fuel, w, h, m, f, elements, here, fits, ready, full)


def no_index(
    fuel: Nat, w: World, h: Host, m: Memory, f: Form, elements: Nat, here: Described[m, f], fits: Fits[f, elements], ready: Ready[m],
    room: Eq[w.room(h.gate(m).next), True], refused: Eq[answer(h, At(h.gate(m).next, 0)) < nonneg(0), True],
) -> Eq[pcc_rt_object_alloc(fuel, w, h, m, At(f.descriptor, 0), nonneg(elements)), Done(given_back(h.gate(m), f, elements), Null())]:
    return turns_back(fuel, w, h, m, f, elements, here, fits, ready, room, refused)


def the_collector_can_read_it(n: Memory, f: Form, elements: Nat, there: Described[n, f], known: Eq[f.descriptor < n.next, True]) -> Counted[
    made(n, f, elements), n.next, shape(f, elements)
]:
    return is_object(n, f, elements, there, known)


def it_names_nothing_yet(
    n: Memory, f: Form, elements: Nat, first: Eq[32 <= f.start, True],
    inside: Eq[f.start + total(shape(f, elements)) * 8 <= size_of(f, elements), True],
) -> Eq[reported(made(n, f, elements), n.next, f.start, 0, total(shape(f, elements))), Nil()]:
    return holds_nothing(n, f, elements, first, inside)


def the_rest_is_as_it_was(n: Memory, f: Form, elements: Nat, b: Nat, o: Nat, apart: Eq[b == n.next, False]) -> Eq[
    made(n, f, elements).heap(b)(o), n.heap(b)(o)
]:
    return made_other(n, f, elements, b, o, apart)


def one_block_ends(w: World, h: Host, m: Memory, b: Nat, f: Flags, head: Head[m, b, f]) -> Freed[m, b, pcc_rt_object_free(w, h, m, At(b, 0))]:
    return frees(w, h, m, b, f, head)


def and_only_once(w: World, h: Host, m: Memory, b: Nat, gone: Eq[m.heap(b)(12), Gone()]) -> Eq[pcc_rt_object_free(w, h, m, At(b, 0)), Fault()]:
    return frees_once(w, h, m, b, gone)
'''

THREAD = '''
from pcc.proof.collector_counted_memory import Host
from pcc.proof.collector_counted_source import pcc_gc_backend0_full_set_concurrent, pcc_gc_backend0_full_worker_main, prepare
from pcc.proof.collector_counted_thread import (
    At_, Fair, Prepared, Step, Switch, Worker, barred_stays, ends_quietly, never_again, play, prepares, takes,
)
from pcc.proof.memory import Count, Done, Global, Memory, Null, Ptr, World, put
from pcc.proof.prelude import Eq, List
from pcc.proof.runtime import Bool, Int, Nat, nonneg, suc


def no_batch_beside_counted_objects(first: Switch, worker: Worker, steps: List[Step], ready: Eq[
    play(At_(first, worker, False), steps).ready, True
]) -> Eq[takes(play(At_(first, worker, False), steps).worker), False]:
    return never_again(first, worker, steps, ready)


def nobody_lifts_the_bar(
    fuel: Nat, w: World, h: Host, m: Memory, enabled: Int, p: Int, word: Eq[m.globals(12), Count(p)], low: Eq[p < nonneg(0), True],
) -> Eq[pcc_gc_backend0_full_set_concurrent(suc(fuel), w, h, m, enabled), Done(m, nonneg(0))]:
    return barred_stays(fuel, w, h, m, enabled, p, word, low)


def a_late_thread_leaves(
    fuel: Nat, w: World, h: Host, m: Memory, arg: Ptr, stop: Int, p: Int, alive: Int, shutdown: Eq[m.globals(11), Count(stop)],
    word: Eq[m.globals(12), Count(p)], low: Eq[p < nonneg(0), True], lives: Eq[m.globals(14), Count(alive)],
) -> Eq[pcc_gc_backend0_full_worker_main(suc(fuel), w, h, m, arg), Done(put(m, Global(14), 0, Count(nonneg(0))), Null())]:
    return ends_quietly(fuel, w, h, m, arg, stop, p, alive, shutdown, word, low, lives)


def the_preparation(
    fuel: Nat, w: World, h: Host, m: Memory, fair: Fair(h), frozen: Int, p: Int, alive: Int, ready: Int, fixed: Eq[m.globals(15), Count(frozen)],
    word: Eq[m.globals(12), Count(p)], lives: Eq[m.globals(14), Count(alive)], flag: Eq[m.globals(16), Count(ready)],
) -> Prepared[prepare(suc(suc(fuel)), w, h, m)]:
    return prepares(fuel, w, h, m, fair, frozen, p, alive, ready, fixed, word, lives, flag)
'''

PROGRAMS = '''
from pcc.proof.collection import Action
from pcc.proof.collector_counted_garbage import FromKept, Garbage
from pcc.proof.collector_counted_heap import CanEnd, can_end, many
from pcc.proof.collector_counted_programs import Doing, lost_cycle_goes, stays_reachable
from pcc.proof.heap_safety import Collect, Heap, Reach, empty_heap, perform
from pcc.proof.prelude import Eq, List
from pcc.proof.runtime import Bool, Fn, Nat


def nothing_in_use_ends(after: Heap, doing: Doing[empty_heap(), after], v: Nat, reach: Reach[after, v]) -> Eq[after.live(v), True]:
    return stays_reachable(after, doing, v, reach)


def a_lost_cycle_ends(
    after: Heap, doing: Doing[empty_heap(), after], set: Fn[Nat, Bool], batch: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
    garbage: Garbage[set, batch, after.edges, after.owners, after.counts, after.rooted],
    seeds: FromKept(batch, after.edges, after.counts, after.held, after.rooted, finalized, order), x: Nat, member: Eq[set(x), True],
) -> Eq[perform(after, Collect(batch, finalized, order)).live(x), False]:
    return lost_cycle_goes(after, doing, set, batch, finalized, order, garbage, seeds, x, member)


def the_loop_ends(fuel: Nat, keep: Fn[Nat, Bool], h: Heap, v: Nat, waiting: List[Nat], enough: Eq[
    many(h.edges) + many(waiting) < fuel, True
]) -> CanEnd[h, v, waiting]:
    return can_end(fuel, keep, h, v, waiting, enough)
'''


@pytest.mark.parametrize("claims", [SLOTS, PASSES, STORAGE, THREAD, PROGRAMS], ids=["slots", "passes", "storage", "thread", "programs"])
def test_the_claims_hold(claims):
    Session()._check_source("<claims>", "claims", claims)


# -- wrong sources -----------------------------------------------------------

LAYOUT, INCREMENTAL, OBJECTS = (
    "freestanding_gc_described_layout.py", "freestanding_gc_backend0_incremental.py", "py_counted_objects.py",
)
#: The file, the theorems that must fail, the text and the wrong text.
MUTANTS = {
    "a constant is taken for a reference": (LAYOUT, "slots", "value != 0 and (value & 3) == 0", "value != 0"),
    "the slots of the elements are left out": (
        LAYOUT, "slots", "    total: i64 = (load_i64(descriptor, _COUNTED_SLOTS)\n"
        "                  + load_i64(descriptor, _COUNTED_ELEMENT_SLOTS) * load_i64(owner, _OBJECT_REPEAT_COUNT_OFFSET))\n",
        "    total: i64 = load_i64(descriptor, _COUNTED_SLOTS)\n",
    ),
    "the last slot is left out": (
        LAYOUT, "slots", "    while cursor < total and examined < limit:\n        value", "    while cursor + 1 < total and examined < limit:\n        value",
    ),
    "the object is cleared after its descriptor is written": (
        OBJECTS, "alloc", "    memset(made, 0, size)\n    store_ptr(made, _DESCRIPTOR, descriptor)\n",
        "    store_ptr(made, _DESCRIPTOR, descriptor)\n    memset(made, 0, size)\n",
    ),
    "the collector does not hear of an object with slots": (OBJECTS, "alloc", "        py_gc_track(made)\n", "        py_gc_untrack(made)\n"),
    "a refused object is not freed": (OBJECTS, "alloc", "        free(made)\n        return null()\n", "        return null()\n"),
    "the memory is not given back": (OBJECTS, "free", "    pcc_gc_free_object_memory(dead)\n", ""),
    "the bar is only a pause": (INCREMENTAL, "thread", "        value = -1\n", "        value = 0\n"),
    "a barred switch can be written": (
        INCREMENTAL, "thread", "    while previous >= 0 and settled == 0:\n", "    while settled == 0:\n",
    ),
    "the thread goes on behind the bar": (
        INCREMENTAL, "thread", 'atomic_load_i32(global_addr("pcc_gc_full_concurrent"), 0, "acquire") > 0\n'
        '            and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0',
        'atomic_load_i32(global_addr("pcc_gc_full_concurrent"), 0, "acquire") != 0\n'
        '            and atomic_load_i32(global_addr("pcc_gc_full_phase"), 0, "acquire") != 0',
    ),
    "objects may exist before the thread has ended": (
        OBJECTS, "thread", '    pcc_gc_backend0_full_end_concurrent()\n    atomic_store_i32(global_addr("pcc_counted_objects_ready"), 0, 1, "release")\n',
        '    atomic_store_i32(global_addr("pcc_counted_objects_ready"), 0, 1, "release")\n    pcc_gc_backend0_full_end_concurrent()\n',
    ),
}


def checked_with(tmp_path, edit, part):
    """Check the theorems of ``part`` about a translation of an edited runtime."""
    for name, _ in extract_counted.COUNTED:
        (tmp_path / name).write_text((RUNTIME / name).read_text("utf-8"), "utf-8")
    edit(tmp_path)
    session = Session()
    session._check_source("<mutant>", "edited_source", extract_counted.translate(str(tmp_path)))
    text = (PROOF / f"collector_counted_{part}.py").read_text("utf-8")
    session._check_source("<theorem>", "edited", text.replace("pcc.proof.collector_counted_source", "edited_source"))


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_source_has_no_proof(name, tmp_path):
    file, part, old, new = MUTANTS[name]

    def edit(directory):
        text = (directory / file).read_text("utf-8")
        assert text.count(old) == 1, text.count(old)
        (directory / file).write_text(text.replace(old, new), "utf-8")

    with pytest.raises(CheckError, match="<theorem>"):
        checked_with(tmp_path, edit, part)


@pytest.mark.parametrize("part", ["slots", "alloc", "free", "thread"])
def test_the_unchanged_source_passes_the_same_way(part, tmp_path):
    checked_with(tmp_path, lambda _: None, part)


# -- the model's end of an object beside a count from scratch ----------------

def as_list(items):
    result = Nil()
    for one in reversed(items):
        result = Cons(one, result)
    return result


def items_of(items):
    while isinstance(items, Cons):
        yield items.head
        items = items.tail


def reached(size, edges, owners):
    found = {x for x in range(size) if owners[x]}
    while more := {t for s, t in edges if s in found} - found:
        found |= more
    return found


def test_the_model_of_end_gives_up_what_only_the_object_kept():
    """On random graphs without cycles, what an owner still reaches lives with its exact count, and the rest is gone."""
    rng = random.Random("end")
    ended = 0
    for _ in range(200):
        size = rng.randrange(2, 8)
        owners = [1, *(int(rng.random() < 0.3) for _ in range(size - 1))]
        edges = [(s, t) for s, t in ((rng.randrange(size), rng.randrange(size)) for _ in range(3 * size)) if s < t]
        alive = reached(size, edges, owners)
        edges = [(s, t) for s, t in edges if s in alive]
        counts = [owners[x] + sum(t == x for _, t in edges) if x in alive else 0 for x in range(size)]
        heap = Heap(
            lambda x: x in alive, lambda x: owners[x], lambda x: counts[x], lambda x: False, lambda x: False,
            as_list([Ref(s, t) for s, t in edges]),
        )
        left = reached(size, edges, [0, *owners[1:]])
        waiting, current = Nil(), 0
        while current is not None:
            kids = as_list([edge.target for edge in items_of(heap.edges) if edge.source == current])
            heap, waiting = discarded(all_dropped(heap, current, kids), current, False), all_waiting(heap, current, kids, waiting)
            ended += 1
            current, waiting = (waiting.head, waiting.tail) if isinstance(waiting, Cons) else (None, waiting)
        rest = [(edge.source, edge.target) for edge in items_of(heap.edges)]
        for x in range(size):
            assert heap.live(x) == (x in left)
            if x in left:
                assert heap.counts(x) == owners[x] + sum(t == x for _, t in rest)
    assert ended >= 300, ended
