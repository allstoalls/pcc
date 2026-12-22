"""``mark_runtime_roots`` as a whole marks every object that the runtime holds."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.collector_frames import StackFrames, in_frames, itself_plus, labor, visits_native
from pcc.proof.collector_lists import Chain, Pairs, marks_chain, marks_pairs, negated, positive, some_pinned
from pcc.proof.collector_marking import Known
from pcc.proof.collector_passes import Passed, Stand, Stands, and_then, ends_as, global_now, nothing_done
from pcc.proof.collector_progress import room
from pcc.proof.collector_refinement import Layout, branch, otherwise, reads_count, reads_flags, reads_ptr, step
from pcc.proof.collector_roots import (
    Frames, Handles, Slots, closing, in_groups, many, marks_array, marks_frames_3, marks_frames_4, marks_handles, named, work,
)
from pcc.proof.collector_source import (
    mark_root_slots, mark_runtime_roots, mark_runtime_roots_loop1, mark_runtime_roots_loop2, mark_runtime_roots_loop3,
    mark_runtime_roots_loop4, pcc_gc_visit_native_root_frames, visit_scheduler_root_slots, visit_scheduler_root_slots_loop1,
)
from pcc.proof.collector_worklist import Paint, Setting
from pcc.proof.memory import (
    At, Count, Done, Fault, Flags, Global, Link, Memory, Null, Out, Ptr, State, Unfinished, World, bind, flags_zero, is_null,
    load_i64, load_number, load_ptr,
)
from pcc.proof.prelude import Eq, List, Maybe, Nil, Refl, Tt, Unit
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Type, linear, nonneg


# -- the runtime's roots -----------------------------------------------------

class Roots(Data):
    """What each kind of root names."""


@dataclass(frozen=True)
class Kinds(Roots):
    pins: List[Maybe[Nat]]
    slots: List[Maybe[Nat]]
    stack: List[List[List[Maybe[Nat]]]]
    frames: List[List[Maybe[Nat]]]
    waiting: List[List[Maybe[Nat]]]
    handles: List[Maybe[Nat]]


def is_root(r: Roots, own: Fn[Nat, Flags], v: Nat) -> Bool:
    return some_pinned(own, v, r.pins) or (named(v, r.slots) or (in_frames(v, r.stack) or (
        in_groups(v, r.frames) or (in_groups(v, r.waiting) or named(v, r.handles))
    )))


def effort(r: Roots) -> Nat:
    return many(r.pins) + (many(r.slots) + (labor(r.stack) + (work(r.frames) + (work(r.waiting) + many(r.handles)))))


class Listed[s: Setting, base: Memory, own: Fn[Nat, Flags], pins: List[Maybe[Nat]]](Data):
    """Where the pass finds the pinned objects."""


@dataclass(frozen=True)
class ByRecords[s: Setting, base: Memory, own: Fn[Nat, Flags], pins: List[Maybe[Nat]]](Listed[s, base, own, pins]):
    """The verdict is about a subset, which has a record for each object."""
    b: Nat
    o: Nat
    some: Eq[flags_zero(s.active), False]
    pairs: Eq[s.k.words(2), Link(At(b, o))]
    size: Eq[s.k.words(5), Count(nonneg(many(pins)))]
    records: Pairs[s.w, s.k, base, own, b, o, 0, pins]


@dataclass(frozen=True)
class ByNodes[s: Setting, base: Memory, own: Fn[Nat, Flags], pins: List[Maybe[Nat]]](Listed[s, base, own, pins]):
    """The verdict is about every node."""
    p: Ptr
    all_: Eq[flags_zero(s.active), True]
    head: Eq[s.k.words(6), Link(p)]
    chain: Chain[s.k, base, own, p, pins]


class Registry[k: Layout, m: Memory, slots: List[Maybe[Nat]]](Data):
    """The array of registered slots."""


@dataclass(frozen=True)
class NoRegistry[k: Layout, m: Memory](Registry[k, m, Nil()]):
    none: Eq[k.words(7), Link(Null())]


@dataclass(frozen=True)
class SomeRegistry[k: Layout, m: Memory, slots: List[Maybe[Nat]]](Registry[k, m, slots]):
    b: Nat
    o: Nat
    has_slots: Eq[k.words(7), Link(At(b, o))]
    size: Eq[k.words(8), Count(nonneg(many(slots)))]
    few: Eq[many(slots) <= 100000, True]
    rows: Slots[k, m, b, o, 0, slots]


class Rooted[s: Setting, base: Memory, own: Fn[Nat, Flags], r: Roots](Data):
    """``base`` holds the roots ``r``, and the world is stopped."""


@dataclass(frozen=True)
class Rooting[s: Setting, base: Memory, own: Fn[Nat, Flags], r: Roots](Rooted[s, base, own, r]):
    number: Int
    frame: Ptr
    wait: Ptr
    handle: Ptr
    stopped: Eq[s.w.stopped, True]
    oldify: Eq[s.k.words(4), Count(number)]
    has_frame: Eq[s.k.words(9), Link(frame)]
    has_wait: Eq[s.k.words(10), Link(wait)]
    has_handle: Eq[s.k.words(3), Link(handle)]
    pins: Listed[s, base, own, r.pins]
    slots: Registry[s.k, base, r.slots]
    stack: StackFrames[s.k, base, s.w.frames, r.stack]
    frames: Frames[s.k, base, frame, r.frames]
    waiting: Frames[s.k, base, wait, r.waiting]
    handles: Handles[s.k, base, handle, r.handles]


# -- the parts of the function -----------------------------------------------

def pins_part(fuel: Nat, w: World, m: Memory, active: Flags) -> Out[Unit]:
    return bind(load_i64(m, Global(5), 0), lambda m: lambda n: bind(
        mark_runtime_roots_loop1(fuel, w, m, n, nonneg(0)), lambda m: lambda _: Done(m, Tt())
    )) if not flags_zero(active) else bind(load_ptr(m, Global(6), 0), lambda m: lambda p: bind(
        mark_runtime_roots_loop2(fuel, w, m, p), lambda m: lambda _: Done(m, Tt())
    ))


def slots_part(fuel: Nat, w: World, m: Memory, q: Ptr) -> Out[Unit]:
    return bind(load_number(m, Global(8), 0), lambda m: lambda n: bind(
        mark_root_slots(fuel, w, m, q, n), lambda m: lambda _: Done(m, Tt())
    )) if not is_null(q) else Done(m, Tt())


def from_handles(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(visit_scheduler_root_slots(fuel, w, m), lambda m: lambda _: Done(m, Tt()))


def from_waiting(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(load_ptr(m, Global(10), 0), lambda m: lambda p: bind(
        mark_runtime_roots_loop4(fuel, w, m, p), lambda m: lambda _: from_handles(fuel, w, m)
    ))


def from_frames(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(load_ptr(m, Global(9), 0), lambda m: lambda p: bind(
        mark_runtime_roots_loop3(fuel, w, m, p), lambda m: lambda _: from_waiting(fuel, w, m)
    ))


def from_stack(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(
        pcc_gc_visit_native_root_frames(fuel, w, m, nonneg(6), nonneg(0)), lambda m: lambda _: from_frames(fuel, w, m)
    )


def from_slots(fuel: Nat, w: World, m: Memory) -> Out[Unit]:
    return bind(load_ptr(m, Global(7), 0), lambda m: lambda q: bind(
        slots_part(fuel, w, m, q), lambda m: lambda _: from_stack(fuel, w, m)
    ))


def global_link(
    s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, g, m], x: Nat, q: Ptr,
    word: Eq[s.k.words(x), Link(q)],
) -> Eq[load_ptr(m, Global(x), 0), Done(m, q)]:
    return reads_ptr(m, Global(x), 0, q, global_now(s, base, g, m, stands, x, Link(q), word))


def a_part(r: Nat, a: Nat, b: Nat, fuel: Nat, e: Eq[r + (a + b) < fuel, True]) -> Eq[r + a < fuel, True]:
    return linear(e)


def the_rest(q: Nat, r: Nat, a: Nat, b: Nat, fuel: Nat, p: Eq[q <= r, True], e: Eq[r + (a + b) < fuel, True]) -> Eq[
    q + b < fuel, True
]:
    return linear(p, e)


def paint_active(s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, g, m]) -> Eq[
    m.globals(0), State(s.active)
]:
    match stands:
        case Stand(Paint(_, _, subset, _, _, _, _), _, _, _, _):
            return subset


def marks_pins(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], pins: List[Maybe[Nat]],
    listed: Listed[s, base, own, pins], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(pins) < fuel, True],
) -> Passed[s, base, f, lambda v: some_pinned(own, v, pins), Unit, pins_part(fuel, s.w, m, s.active)]:
    match listed:
        case ByRecords(b, o, some, pairs, size, records):
            return ends_as(
                s, base, f, lambda v: some_pinned(own, v, pins), pins_part(fuel, s.w, m, s.active),
                bind(
                    mark_runtime_roots_loop1(fuel, s.w, m, nonneg(many(pins)), nonneg(0)), lambda m: lambda _: Done(m, Tt())
                ),
                branch(negated(flags_zero(s.active), some), step(
                    reads_count(m, Global(5), 0, nonneg(many(pins)), global_now(
                        s, base, f, m, stands, 5, Count(nonneg(many(pins))), size
                    )),
                    Refl(),
                )),
                closing(
                    s, base, f, lambda v: some_pinned(own, v, pins), lambda _: Tt(),
                    marks_pairs(
                        fuel, s, base, m, f, own, b, o, 0, many(pins), pins, pairs, records, itself_plus(many(pins)), known, stands,
                        enough,
                    ),
                ),
            )
        case ByNodes(p, all_, head, chain):
            return ends_as(
                s, base, f, lambda v: some_pinned(own, v, pins), pins_part(fuel, s.w, m, s.active),
                bind(mark_runtime_roots_loop2(fuel, s.w, m, p), lambda m: lambda _: Done(m, Tt())),
                otherwise(positive(flags_zero(s.active), all_), step(global_link(s, base, f, m, stands, 6, p, head), Refl())),
                closing(
                    s, base, f, lambda v: some_pinned(own, v, pins), lambda _: Tt(),
                    marks_chain(fuel, s, base, m, f, own, p, pins, chain, known, stands, enough),
                ),
            )


def marks_registry(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], slots: List[Maybe[Nat]],
    registry: Registry[s.k, base, slots], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(slots) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, slots), Unit, bind(
    load_ptr(m, Global(7), 0), lambda m: lambda q: slots_part(fuel, s.w, m, q)
)]:
    match slots, registry:
        case (Nil(), NoRegistry(none)):
            return nothing_done(
                s, base, f, m, Tt(), bind(load_ptr(m, Global(7), 0), lambda m: lambda q: slots_part(fuel, s.w, m, q)),
                step(global_link(s, base, f, m, stands, 7, Null(), none), Refl()), stands,
            )
        case (_, SomeRegistry(b, o, has_slots, size, few, rows)):
            return ends_as(
                s, base, f, lambda v: named(v, slots),
                bind(load_ptr(m, Global(7), 0), lambda m: lambda q: slots_part(fuel, s.w, m, q)),
                bind(
                    mark_root_slots(fuel, s.w, m, At(b, o), nonneg(many(slots))), lambda m: lambda _: Done(m, Tt())
                ),
                step(global_link(s, base, f, m, stands, 7, At(b, o), has_slots), step(
                    reads_count(m, Global(8), 0, nonneg(many(slots)), global_now(
                        s, base, f, m, stands, 8, Count(nonneg(many(slots))), size
                    )),
                    Refl(),
                )),
                closing(
                    s, base, f, lambda v: named(v, slots), lambda _: Tt(),
                    marks_array(fuel, s, base, m, f, b, o, slots, rows, few, known, stands, enough),
                ),
            )


def inner_step[A: Type, B: Type, C: Type](
    first: Out[A], m: Memory, x: A, then: Fn[Memory, A, Out[B]], last: Fn[Memory, B, Out[C]], e: Eq[first, Done(m, x)],
) -> Eq[bind(bind(first, then), last), bind(then(m)(x), last)]:
    match e:
        case Refl():
            return Refl()


def regroup[A: Type, B: Type, C: Type](first: Out[A], then: Fn[Memory, A, Out[B]], last: Fn[Memory, B, Out[C]]) -> Eq[
    bind(first, lambda m: lambda x: bind(then(m)(x), last)), bind(bind(first, then), last)
]:
    match first:
        case Done(m, x):
            return Refl()
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def marks_from_handles(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], p: Ptr, items: List[Maybe[Nat]],
    has: Eq[s.k.words(3), Link(p)], handles: Handles[s.k, base, p, items], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + many(items) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, items), Unit, from_handles(fuel, s.w, m)]:
    return ends_as(
        s, base, f, lambda v: named(v, items), from_handles(fuel, s.w, m),
        bind(
            bind(visit_scheduler_root_slots_loop1(fuel, s.w, m, nonneg(0), p), lambda m: lambda x: Done(m, x)),
            lambda m: lambda _: Done(m, Tt()),
        ),
        inner_step(
            load_ptr(m, Global(3), 0), m, p,
            lambda m: lambda p: bind(
                visit_scheduler_root_slots_loop1(fuel, s.w, m, nonneg(0), p), lambda m: lambda x: Done(m, x)
            ),
            lambda m: lambda _: Done(m, Tt()), global_link(s, base, f, m, stands, 3, p, has),
        ),
        closing(
            s, base, f, lambda v: named(v, items), lambda _: Tt(),
            closing(
                s, base, f, lambda v: named(v, items), lambda x: x,
                marks_handles(fuel, s, base, m, f, p, nonneg(0), items, handles, known, stands, enough),
            ),
        ),
    )


def marks_from_waiting(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], r: Roots, rooted: Rooted[s, base, own, r],
    known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + (work(r.waiting) + many(r.handles)) < fuel, True],
) -> Passed[s, base, f, lambda v: in_groups(v, r.waiting) or named(v, r.handles), Unit, from_waiting(fuel, s.w, m)]:
    match rooted:
        case Rooting(number, frame, wait, handle, _, _, _, has_wait, has_handle, _, _, _, _, waiting, handles):
            return ends_as(
                s, base, f, lambda v: in_groups(v, r.waiting) or named(v, r.handles), from_waiting(fuel, s.w, m),
                bind(mark_runtime_roots_loop4(fuel, s.w, m, wait), lambda m: lambda _: from_handles(fuel, s.w, m)),
                step(global_link(s, base, f, m, stands, 10, wait, has_wait), Refl()),
                and_then(
                    s, base, f, lambda v: in_groups(v, r.waiting), lambda v: named(v, r.handles),
                    mark_runtime_roots_loop4(fuel, s.w, m, wait), lambda m: lambda _: from_handles(fuel, s.w, m),
                    marks_frames_4(
                        fuel, s, base, m, f, wait, r.waiting, waiting, known, stands,
                        a_part(room(s.k, s.active, f, s.every), work(r.waiting), many(r.handles), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: marks_from_handles(
                        fuel, s, base, m2, g, handle, r.handles, has_handle, handles, known, stands2,
                        the_rest(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), work(r.waiting), many(r.handles), fuel,
                            less, enough,
                        ),
                    ),
                ),
            )


def marks_from_frames(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], r: Roots, rooted: Rooted[s, base, own, r],
    known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + (work(r.frames) + (work(r.waiting) + many(r.handles))) < fuel, True],
) -> Passed[
    s, base, f, lambda v: in_groups(v, r.frames) or (in_groups(v, r.waiting) or named(v, r.handles)), Unit,
    from_frames(fuel, s.w, m),
]:
    match rooted:
        case Rooting(number, frame, wait, handle, _, _, has_frame, _, _, _, _, _, frames, _, _):
            return ends_as(
                s, base, f, lambda v: in_groups(v, r.frames) or (in_groups(v, r.waiting) or named(v, r.handles)),
                from_frames(fuel, s.w, m),
                bind(mark_runtime_roots_loop3(fuel, s.w, m, frame), lambda m: lambda _: from_waiting(fuel, s.w, m)),
                step(global_link(s, base, f, m, stands, 9, frame, has_frame), Refl()),
                and_then(
                    s, base, f, lambda v: in_groups(v, r.frames), lambda v: in_groups(v, r.waiting) or named(v, r.handles),
                    mark_runtime_roots_loop3(fuel, s.w, m, frame), lambda m: lambda _: from_waiting(fuel, s.w, m),
                    marks_frames_3(
                        fuel, s, base, m, f, frame, r.frames, frames, known, stands,
                        a_part(
                            room(s.k, s.active, f, s.every), work(r.frames), work(r.waiting) + many(r.handles), fuel, enough
                        ),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: marks_from_waiting(
                        fuel, s, base, m2, g, own, r, rooted, known, stands2,
                        the_rest(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), work(r.frames),
                            work(r.waiting) + many(r.handles), fuel, less, enough,
                        ),
                    ),
                ),
            )


def after_stack(r: Roots, v: Nat) -> Bool:
    return in_groups(v, r.frames) or (in_groups(v, r.waiting) or named(v, r.handles))


def stack_effort(r: Roots) -> Nat:
    return work(r.frames) + (work(r.waiting) + many(r.handles))


def marks_from_stack(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], r: Roots, rooted: Rooted[s, base, own, r],
    known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + (labor(r.stack) + stack_effort(r)) < fuel, True],
) -> Passed[s, base, f, lambda v: in_frames(v, r.stack) or after_stack(r, v), Unit, from_stack(fuel, s.w, m)]:
    match rooted:
        case Rooting(number, _, _, _, stopped, oldify, _, _, _, _, _, stack, _, _, _):
            return and_then(
                s, base, f, lambda v: in_frames(v, r.stack), lambda v: after_stack(r, v),
                pcc_gc_visit_native_root_frames(fuel, s.w, m, nonneg(6), nonneg(0)),
                lambda m: lambda _: from_frames(fuel, s.w, m),
                visits_native(
                    fuel, s, base, m, f, r.stack, number, stack, stopped, oldify, known, stands,
                    a_part(room(s.k, s.active, f, s.every), labor(r.stack), stack_effort(r), fuel, enough),
                ),
                lambda m2: lambda _: lambda g: lambda stands2: lambda less: marks_from_frames(
                    fuel, s, base, m2, g, own, r, rooted, known, stands2,
                    the_rest(
                        room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), labor(r.stack), stack_effort(r), fuel,
                        less, enough,
                    ),
                ),
            )


def after_slots(r: Roots, v: Nat) -> Bool:
    return in_frames(v, r.stack) or after_stack(r, v)


def slots_effort(r: Roots) -> Nat:
    return labor(r.stack) + stack_effort(r)


def marks_from_slots(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], r: Roots, rooted: Rooted[s, base, own, r],
    known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + (many(r.slots) + slots_effort(r)) < fuel, True],
) -> Passed[s, base, f, lambda v: named(v, r.slots) or after_slots(r, v), Unit, from_slots(fuel, s.w, m)]:
    match rooted:
        case Rooting(_, _, _, _, _, _, _, _, _, _, registry, _, _, _, _):
            return ends_as(
                s, base, f, lambda v: named(v, r.slots) or after_slots(r, v), from_slots(fuel, s.w, m),
                bind(
                    bind(load_ptr(m, Global(7), 0), lambda m: lambda q: slots_part(fuel, s.w, m, q)),
                    lambda m: lambda _: from_stack(fuel, s.w, m),
                ),
                regroup(
                    load_ptr(m, Global(7), 0), lambda m: lambda q: slots_part(fuel, s.w, m, q),
                    lambda m: lambda _: from_stack(fuel, s.w, m),
                ),
                and_then(
                    s, base, f, lambda v: named(v, r.slots), lambda v: after_slots(r, v),
                    bind(load_ptr(m, Global(7), 0), lambda m: lambda q: slots_part(fuel, s.w, m, q)),
                    lambda m: lambda _: from_stack(fuel, s.w, m),
                    marks_registry(
                        fuel, s, base, m, f, r.slots, registry, known, stands,
                        a_part(room(s.k, s.active, f, s.every), many(r.slots), slots_effort(r), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: marks_from_stack(
                        fuel, s, base, m2, g, own, r, rooted, known, stands2,
                        the_rest(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(r.slots), slots_effort(r), fuel,
                            less, enough,
                        ),
                    ),
                ),
            )


def marks_runtime_roots(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], own: Fn[Nat, Flags], r: Roots, rooted: Rooted[s, base, own, r],
    known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + effort(r) < fuel, True],
) -> Passed[s, base, f, lambda v: is_root(r, own, v), Unit, mark_runtime_roots(fuel, s.w, m)]:
    match rooted:
        case Rooting(_, _, _, _, _, _, _, _, _, listed, _, _, _, _, _):
            return ends_as(
                s, base, f, lambda v: is_root(r, own, v), mark_runtime_roots(fuel, s.w, m),
                bind(pins_part(fuel, s.w, m, s.active), lambda m: lambda _: from_slots(fuel, s.w, m)),
                step(reads_flags(m, Global(0), 0, s.active, paint_active(s, base, f, m, stands)), Refl()),
                and_then(
                    s, base, f, lambda v: some_pinned(own, v, r.pins), lambda v: named(v, r.slots) or after_slots(r, v),
                    pins_part(fuel, s.w, m, s.active), lambda m: lambda _: from_slots(fuel, s.w, m),
                    marks_pins(
                        fuel, s, base, m, f, own, r.pins, listed, known, stands,
                        a_part(room(s.k, s.active, f, s.every), many(r.pins), many(r.slots) + slots_effort(r), fuel, enough),
                    ),
                    lambda m2: lambda _: lambda g: lambda stands2: lambda less: marks_from_slots(
                        fuel, s, base, m2, g, own, r, rooted, known, stands2,
                        the_rest(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), many(r.pins),
                            many(r.slots) + slots_effort(r), fuel, less, enough,
                        ),
                    ),
                ),
            )
