"""The source's marking of one child, of an object's slots, and of the whole queue."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_of_eq, nat_eq_true, zero_add
from pcc.proof.collection import First, Later, Member
from pcc.proof.collector_growth import (
    carved_memory, copied_memory, copied_present, copies, drop, frees, moved, moved_other, old_is_not_next, queue_grow,
    widened, widened_below,
)
from pcc.proof.collector_progress import (
    Grown, Onward, Progress, Settled, at_most_itself, covered_stays, grown_same, grown_twice, lit_seen, onward, paint,
    paint_grows, paint_sees, paint_uses_room, pushes, room, room_shrinks, scans, seen, seen_stays, settled_stays, size, stand,
)
from pcc.proof.collector_refinement import (
    Clear, Indexed, Layout, NoSlots, Plain, Reads, Strong, Weak, and_left_false, branch, chosen, covered, covered_child,
    found, in_collection_result, look, missed, missing, not_covered, one_if, otherwise, reads_count, reads_flags, reads_ptr,
    scratch_word, step, stores_count, stores_state, true_is_false,
)
from pcc.proof.collector_source import (
    in_collection, pcc_gc_backend0_mark_reachable_loop1, pcc_gc_backend0_mark_slot,
)
from pcc.proof.collector_worklist import (
    Paint, Painted, Place, Placed, Queue, Queued, Setting, flip, lit_above, lit_node, painted_keep, painted_step, popped,
    popped_below, pushed, pushed_below, queue_keep, queue_pop, queue_push, usable, usable_same, usable_takes, whole,
)
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Field, Flags, Gone, Link, Mem, Memory, Null, Out, Ptr, Slot, State, World, bind, cell,
    copy_words, flags_and, flags_or, flags_zero, free, is_gone, is_null, is_tagged, item, load_i32, load_i64, load_ptr, malloc, put,
    same_ptr, store, visit_slots,
)
from pcc.proof.prelude import (
    Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- the source, in named parts ----------------------------------------------

def marks(fuel: Nat, w: World, context: Ptr) -> Fn[Memory, Ptr, Int, Out[Unit]]:
    return lambda m: lambda slot: lambda role: pcc_gc_backend0_mark_slot(fuel, w, m, slot, role, context)


def write_entry(m: Memory, context: Ptr, place: Ptr, child: Ptr, count: Int) -> Out[Unit]:
    return bind(store(m, place, 0, Link(child)), lambda m: lambda _: bind(
        store(m, context, 8, Count(count + nonneg(1))), lambda m: lambda _: Done(m, Tt())
    ))


def append(m: Memory, context: Ptr, child: Ptr, count: Int) -> Out[Unit]:
    return bind(load_ptr(m, context, 0), lambda m: lambda items: write_entry(
        m, context, item(items, count * nonneg(8)), child, count
    ))


def release(m: Memory, items: Ptr, keep: Bool) -> Out[Unit]:
    return bind(free(m, items), lambda m: lambda _: Done(m, Tt())) if not keep else Done(m, Tt())


def grow(m: Memory, context: Ptr, child: Ptr, count: Int, capacity: Int, grown: Ptr) -> Out[Unit]:
    return bind(load_ptr(m, context, 0), lambda m: lambda items: bind(
        copy_words(m, grown, items, capacity), lambda m: lambda _: bind(
            load_ptr(m, context, 24), lambda m: lambda inline: bind(
                release(m, items, same_ptr(items, inline)), lambda m: lambda _: bind(
                    store(m, context, 0, Link(grown)), lambda m: lambda _: bind(
                        store(m, context, 16, Count(capacity * nonneg(2))),
                        lambda m: lambda _: append(m, context, child, count),
                    )
                )
            )
        )
    ))


def read_now(fuel: Nat, w: World, m: Memory, child: Ptr, context: Ptr) -> Out[Unit]:
    """There is no storage for a larger queue: mark the child's slots by recursion."""
    return bind(visit_slots(marks(fuel, w, context), m, w.slots_of(child)), lambda m: lambda _: Done(m, Tt()))


def full(fuel: Nat, w: World, m: Memory, child: Ptr, context: Ptr, count: Int, capacity: Int) -> Out[Unit]:
    return bind(malloc(w, m, capacity * nonneg(16)), lambda m: lambda grown: (
        read_now(fuel, w, m, child, context) if is_null(grown) else grow(m, context, child, count, capacity, grown)
    ))


def place_child(fuel: Nat, w: World, m: Memory, child: Ptr, context: Ptr, count: Int, capacity: Int) -> Out[Unit]:
    return (
        full(fuel, w, m, child, context, count, capacity) if count == capacity else append(m, context, child, count)
    )


def enqueue(fuel: Nat, w: World, m: Memory, child: Ptr, context: Ptr) -> Out[Unit]:
    return bind(load_i64(m, context, 8), lambda m: lambda count: bind(
        load_i64(m, context, 16), lambda m: lambda capacity: place_child(fuel, w, m, child, context, count, capacity)
    ))


def after_test(fuel: Nat, w: World, m: Memory, child: Ptr, context: Ptr, node: Ptr, skip: Bool) -> Out[Unit]:
    return Done(m, Tt()) if skip else bind(load_i32(m, node, 16), lambda m: lambda bits: bind(
        store(m, node, 16, State(flags_or(bits, Bits(True, False, False, False, False, False, False)))),
        lambda m: lambda _: enqueue(fuel, w, m, child, context),
    ))


def decide(fuel: Nat, w: World, m: Memory, child: Ptr, context: Ptr, node: Ptr, inside: Int) -> Out[Unit]:
    return bind(
        Done(m, True) if inside == nonneg(0) else bind(load_i32(m, node, 16), lambda m: lambda bits: Done(
            m, not flags_zero(flags_and(bits, Bits(True, False, False, False, False, False, False)))
        )),
        lambda m: lambda skip: after_test(fuel, w, m, child, context, node, skip),
    )


def seek(fuel: Nat, w: World, m: Memory, child: Ptr, context: Ptr, node: Ptr) -> Out[Unit]:
    return bind(in_collection(w, m, node), lambda m: lambda inside: decide(fuel, w, m, child, context, node, inside))


# -- each part's result ------------------------------------------------------

def entry_place(b: Nat, n: Nat) -> Eq[item(At(b, 0), nonneg(n * 8)), At(b, n * 8)]:
    return cong(lambda o: At(b, o), zero_add(n * 8))


def stores_link(m: Memory, b: Nat, o: Nat, x: Nat, e: Eq[usable(m.heap(b)(o)), True]) -> Eq[
    store(m, At(b, o), 0, Link(At(x, 0))), Done(put(m, At(b, o), 0, Link(At(x, 0))), Tt())
]:
    return branch(usable_takes(m.heap(b)(o), x, e), Refl())


def append_result(
    s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat], x: Nat, queue: Queued[s, m, b, cap, gray],
    left: Eq[size(gray) < cap, True],
) -> Eq[
    append(m, At(s.desk, 0), At(x, 0), nonneg(size(gray))), Done(pushed(m, s.desk, b, size(gray), x), Tt())
]:
    match queue:
        case Queue(items, count, _, _, _, space, _, _, _, Place(_, _, _, _, _, _, _, apart_b), _):
            return step(reads_ptr(m, At(s.desk, 0), 0, At(b, 0), items), trans(
                cong(
                    lambda p: write_entry(m, At(s.desk, 0), p, At(x, 0), nonneg(size(gray))), entry_place(b, size(gray))
                ),
                step(stores_link(m, b, size(gray) * 8, x, space(size(gray))(left)), step(
                    stores_count(
                        put(m, At(b, size(gray) * 8), 0, Link(At(x, 0))), At(s.desk, 0), 8, nonneg(size(gray)),
                        nonneg(suc(size(gray))),
                        missed(
                            8 == size(gray) * 8, s.desk == b, Link(At(x, 0)), m.heap(s.desk)(8),
                            Count(nonneg(size(gray))), apart_b, count,
                        ),
                    ),
                    Refl(),
                )),
            ))


def kept_block(m: Memory, b: Nat, keep: Bool) -> Memory:
    """The memory once the old entries' block ended, unless it is the inline array."""
    return Mem(drop(m.heap, b, keep), m.globals, m.next)


def release_result(m: Memory, b: Nat, keep: Bool, there: Eq[is_gone(m.heap(b)(0)), False]) -> Eq[
    release(m, At(b, 0), keep), Done(kept_block(m, b, keep), Tt())
]:
    match m, keep:
        case (Mem(_, _, _), True):
            return Refl()
        case (_, False):
            return step(frees(m, b, there), Refl())


def has_first(cap: Nat, e: Eq[1 <= cap, True]) -> Eq[0 < cap, True]:
    return linear(e)


def grow_result(
    s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat], x: Nat, queue: Queued[s, m, b, cap, gray], keep: Bool,
    same: Eq[b == s.inline, keep],
) -> Eq[
    grow(carved_memory(m, cap), At(s.desk, 0), At(x, 0), nonneg(size(gray)), nonneg(cap), At(m.next, 0)),
    append(widened(m, s.desk, b, cap, keep), At(s.desk, 0), At(x, 0), nonneg(size(gray))),
]:
    match queue:
        case Queue(items, count, capacity, first, _, space, _, _, some, Place(_, _, _, old_c, _, old_b, _, apart_b), _):
            return step(
                reads_ptr(
                    carved_memory(m, cap), At(s.desk, 0), 0, At(b, 0),
                    otherwise(old_is_not_next(s.desk, m.next, old_c), items),
                ),
                step(copies(m, b, cap, old_is_not_next(b, m.next, old_b), space), step(
                    reads_ptr(
                        copied_memory(m, b, cap), At(s.desk, 0), 24, At(s.inline, 0),
                        otherwise(
                            old_is_not_next(s.desk, m.next, old_c),
                            otherwise(old_is_not_next(s.desk, m.next, old_c), first),
                        ),
                    ),
                    step(
                        trans(
                            cong(lambda k: release(copied_memory(m, b, cap), At(b, 0), k), same),
                            release_result(copied_memory(m, b, cap), b, keep, copied_present(
                                m, b, cap, old_is_not_next(b, m.next, old_b), space(0)(has_first(cap, some))
                            )),
                        ),
                        step(
                            stores_link(
                                kept_block(copied_memory(m, b, cap), b, keep), s.desk, 0, m.next,
                                usable_same(
                                    moved(m, b, cap, keep).heap(s.desk)(0), Link(At(b, 0)),
                                    trans(
                                        moved_other(m, b, cap, keep, s.desk, 0, old_is_not_next(s.desk, m.next, old_c), apart_b),
                                        items,
                                    ),
                                    Refl(),
                                ),
                            ),
                            step(
                                stores_count(
                                    put(moved(m, b, cap, keep), At(s.desk, 0), 0, Link(At(m.next, 0))), At(s.desk, 0), 16,
                                    nonneg(cap), nonneg(cap * 2),
                                    trans(
                                        moved_other(m, b, cap, keep, s.desk, 16, old_is_not_next(s.desk, m.next, old_c), apart_b),
                                        capacity,
                                    ),
                                ),
                                Refl(),
                            ),
                        ),
                    ),
                )),
            )


# -- how a part ends ---------------------------------------------------------

class Marked[s: Setting, f: Fn[Nat, Flags], gray: List[Nat], wanted: List[Nat], out: Out[Unit]](Data):
    """``out`` is a normal end. Whatever the verdict covers among ``wanted`` is marked."""


@dataclass(frozen=True)
class Marks[s: Setting, f: Fn[Nat, Flags], gray: List[Nat], wanted: List[Nat], out: Out[Unit]](
    Marked[s, f, gray, wanted, out]
):
    after: Memory
    g: Fn[Nat, Flags]
    more: List[Nat]
    b: Nat
    cap: Nat
    ended: Eq[out, Done(after, Tt())]
    painted: Painted[s, g, after]
    queue: Queued[s, after, b, cap, more]
    progress: Progress[s.k, s.active, s.refs, s.every, f, gray, g, more]
    sees: Pi[Nat, lambda v: Fn[Member[v, wanted], Eq[covered(s.k, s.active, f, v), True], Eq[seen(g(v)), True]]]


class Known[s: Setting](Data):
    """What the pass may rely on: the index, and the references of each tracked object."""


@dataclass(frozen=True)
class Knows[s: Setting](Known[s]):
    index: Indexed[s.w, s.k]
    reads: Pi[Nat, lambda v: Fn[
        Eq[s.k.tracked(v), True], Reads[s.k, s.before, s.w.slots_of(At(v, 0)), s.refs(v)]
    ]]
    listed: Pi[Nat, lambda v: Fn[Eq[s.k.tracked(v), True], Member[v, s.every]]]
    clear: Clear(s.k, s.before)


def ends(
    s: Setting, f: Fn[Nat, Flags], gray: List[Nat], wanted: List[Nat], out: Out[Unit], end: Out[Unit],
    e: Eq[out, end], r: Marked[s, f, gray, wanted, end],
) -> Marked[s, f, gray, wanted, out]:
    match r:
        case Marks(after, g, more, b, cap, ended, painted, queue, progress, sees):
            return Marks(after, g, more, b, cap, trans(e, ended), painted, queue, progress, sees)


def grown_of(
    s: Setting, f: Fn[Nat, Flags], gray: List[Nat], g: Fn[Nat, Flags], more: List[Nat],
    p: Progress[s.k, s.active, s.refs, s.every, f, gray, g, more],
) -> Grown(f, g):
    match p:
        case Onward(grown, _, _, _):
            return grown


def empty(v: Nat, m: Member[v, Nil()]) -> Empty:
    return impossible(m)


def only_one(s: Setting, f: Fn[Nat, Flags], g: Fn[Nat, Flags], x: Nat, v: Nat, m: Member[v, Cons(x, Nil())], e: Fn[
    Eq[covered(s.k, s.active, f, x), True], Eq[seen(g(x)), True]
]) -> Fn[Eq[covered(s.k, s.active, f, v), True], Eq[seen(g(v)), True]]:
    match m:
        case First():
            return e
        case Later(rest):
            return absurd(empty(v, rest))


def stays_put(
    s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, x: Nat, out: Out[Unit],
    e: Eq[out, Done(m, Tt())], painted: Painted[s, f, m], queue: Queued[s, m, b, cap, gray],
    sees: Fn[Eq[covered(s.k, s.active, f, x), True], Eq[seen(f(x)), True]],
) -> Marked[s, f, gray, Cons(x, Nil()), out]:
    return Marks(
        m, f, gray, b, cap, e, painted, queue, stand(s.k, s.active, s.refs, s.every, f, gray),
        lambda v: lambda here: only_one(s, f, f, x, v, here, sees),
    )


# -- one child ---------------------------------------------------------------

def marked_by_paint(s: Setting, f: Fn[Nat, Flags], x: Nat) -> Eq[seen(paint(f, x)(x)), True]:
    return paint_sees(f, x, x, Refl())


def lower_room(a: Nat, b: Nat, n: Nat, p: Eq[suc(a) <= b, True], q: Eq[b < suc(n), True]) -> Eq[a < n, True]:
    return linear(p, q)


def fits_twice(n: Nat, cap: Nat, some: Eq[1 <= cap, True], full: Eq[n, cap]) -> Eq[n < cap * 2, True]:
    return linear(some, full)


def meet(n: Nat, cap: Nat, fits: Eq[n <= cap, True], no: Eq[n < cap, False]) -> Eq[n, cap]:
    return linear(fits, no)


def not_full(n: Nat, cap: Nat, fits: Eq[n <= cap, True], e: Eq[n == cap, False]) -> Eq[n < cap, True]:
    match look(n < cap):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(true_is_false(n == cap, nat_eq_of_eq(n, cap, meet(n, cap, fits, no)), e))


def grown_room(cap: Nat, some: Eq[1 <= cap, True]) -> Eq[cap < cap * 2, True]:
    return linear(some)


def queue_placed[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](queue: Queued[s, m, b, cap, gray]) -> Placed[
    s.k.limit, m.next, s.desk, s.inline, b
]:
    match queue:
        case Queue(_, _, _, _, _, _, _, _, _, placed, _):
            return placed


def queue_fits[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](queue: Queued[s, m, b, cap, gray]) -> Eq[
    size(gray) <= cap, True
]:
    match queue:
        case Queue(_, _, _, _, _, _, _, fits, _, _, _):
            return fits


def queue_some[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](queue: Queued[s, m, b, cap, gray]) -> Eq[
    1 <= cap, True
]:
    match queue:
        case Queue(_, _, _, _, _, _, _, _, some, _, _):
            return some


def queue_count[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](queue: Queued[s, m, b, cap, gray]) -> Eq[
    m.heap(s.desk)(8), Count(nonneg(size(gray)))
]:
    match queue:
        case Queue(_, count, _, _, _, _, _, _, _, _, _):
            return count


def queue_capacity[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](queue: Queued[s, m, b, cap, gray]) -> Eq[
    m.heap(s.desk)(16), Count(nonneg(cap))
]:
    match queue:
        case Queue(_, _, capacity, _, _, _, _, _, _, _, _):
            return capacity


def appended(
    s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, x: Nat, known: Known[s],
    painted: Painted[s, paint(f, x), m], queue: Queued[s, m, b, cap, gray], left: Eq[size(gray) < cap, True],
    cover: Eq[covered(s.k, s.active, f, x), True], new: Eq[seen(f(x)), False], tx: Eq[s.k.tracked(x), True],
) -> Marked[s, f, gray, Cons(x, Nil()), append(m, At(s.desk, 0), At(x, 0), nonneg(size(gray)))]:
    match known:
        case Knows(index, _, listed, _):
            return Marks(
                pushed(m, s.desk, b, size(gray), x), paint(f, x), Cons(x, gray), b, cap,
                append_result(s, m, b, cap, gray, x, queue, left),
                painted_keep(
                    s, paint(f, x), m, pushed(m, s.desk, b, size(gray), x), index, painted,
                    pushed_below(s, m, b, size(gray), x, queue_placed(queue)), lambda _: Refl(), at_most_itself(m.next),
                ),
                queue_push(s, m, b, cap, gray, x, queue, tx, left),
                pushes(s.k, s.active, s.refs, s.every, f, gray, x, listed(x)(tx), cover, new),
                lambda v: lambda here: only_one(s, f, paint(f, x), x, v, here, lambda _: marked_by_paint(s, f, x)),
            )


def one_more(n: Nat) -> Eq[n <= suc(n), True]:
    return linear()


def grows(
    s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, x: Nat, known: Known[s],
    painted: Painted[s, paint(f, x), m], queue: Queued[s, m, b, cap, gray], full: Eq[size(gray), cap], keep: Bool,
    same: Eq[b == s.inline, keep],
    cover: Eq[covered(s.k, s.active, f, x), True], new: Eq[seen(f(x)), False], tx: Eq[s.k.tracked(x), True],
) -> Marked[
    s, f, gray, Cons(x, Nil()),
    grow(carved_memory(m, cap), At(s.desk, 0), At(x, 0), nonneg(size(gray)), nonneg(cap), At(m.next, 0)),
]:
    match known:
        case Knows(index, _, _, _):
            return ends(
                s, f, gray, Cons(x, Nil()),
                grow(carved_memory(m, cap), At(s.desk, 0), At(x, 0), nonneg(size(gray)), nonneg(cap), At(m.next, 0)),
                append(widened(m, s.desk, b, cap, keep), At(s.desk, 0), At(x, 0), nonneg(size(gray))),
                grow_result(s, m, b, cap, gray, x, queue, keep, same),
                appended(
                    s, widened(m, s.desk, b, cap, keep), f, gray, m.next, cap * 2, x, known,
                    painted_keep(
                        s, paint(f, x), m, widened(m, s.desk, b, cap, keep), index, painted,
                        widened_below(s, m, b, cap, keep, queue_placed(queue)), lambda _: Refl(), one_more(m.next),
                    ),
                    queue_grow(s, m, b, cap, gray, queue, keep, same), fits_twice(size(gray), cap, queue_some(queue), full),
                    cover, new, tx,
                ),
            )


def read_settles(
    s: Setting, f: Fn[Nat, Flags], g: Fn[Nat, Flags], x: Nat, grown: Grown(f, g),
    sees: Pi[Nat, lambda v: Fn[Member[v, s.refs(x)], Eq[covered(s.k, s.active, f, v), True], Eq[seen(g(v)), True]]],
) -> Settled(s.k, s.active, s.refs, g, x):
    return lambda t: lambda edge: lambda cover: sees(t)(edge)(
        trans(sym(covered_stays(s.k, s.active, f, g, grown, t)), cover)
    )


def read_at_once(
    s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], x: Nat, known: Known[s], fuel: Nat,
    cover: Eq[covered(s.k, s.active, f, x), True], new: Eq[seen(f(x)), False], tx: Eq[s.k.tracked(x), True],
    r: Marked[s, paint(f, x), gray, s.refs(x), visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, s.w.slots_of(At(x, 0)))],
) -> Marked[s, f, gray, Cons(x, Nil()), read_now(fuel, s.w, m, At(x, 0), At(s.desk, 0))]:
    match known, r:
        case (Knows(_, _, listed, _), Marks(after, g, more, b, cap, ended, painted, queue, progress, sees)):
            return Marks(
                after, g, more, b, cap, step(ended, Refl()), painted, queue,
                scans(
                    s.k, s.active, s.refs, s.every, f, gray, x, g, more, listed(x)(tx), cover, new, progress,
                    read_settles(s, paint(f, x), g, x, grown_of(s, paint(f, x), gray, g, more, progress), sees),
                ),
                lambda v: lambda here: only_one(s, f, g, x, v, here, lambda _: seen_stays(
                    paint(f, x)(x), g(x), grown_of(s, paint(f, x), gray, g, more, progress)(x), marked_by_paint(s, f, x)
                )),
            )


def placed_child(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, x: Nat, known: Known[s],
    painted: Painted[s, paint(f, x), m], queue: Queued[s, m, b, cap, gray],
    cover: Eq[covered(s.k, s.active, f, x), True], new: Eq[seen(f(x)), False], tx: Eq[s.k.tracked(x), True],
    deep: Marked[s, paint(f, x), gray, s.refs(x), visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, s.w.slots_of(At(x, 0)))],
) -> Marked[
    s, f, gray, Cons(x, Nil()),
    place_child(fuel, s.w, m, At(x, 0), At(s.desk, 0), nonneg(size(gray)), nonneg(cap)),
]:
    match look(size(gray) == cap):
        case Inr(space):
            return ends(
                s, f, gray, Cons(x, Nil()),
                place_child(fuel, s.w, m, At(x, 0), At(s.desk, 0), nonneg(size(gray)), nonneg(cap)),
                append(m, At(s.desk, 0), At(x, 0), nonneg(size(gray))), otherwise(space, Refl()),
                appended(
                    s, m, f, gray, b, cap, x, known, painted, queue, not_full(size(gray), cap, queue_fits(queue), space),
                    cover, new, tx,
                ),
            )
        case Inl(same):
            match look(s.w.room(m.next)):
                case Inl(room):
                    return ends(
                        s, f, gray, Cons(x, Nil()),
                        place_child(fuel, s.w, m, At(x, 0), At(s.desk, 0), nonneg(size(gray)), nonneg(cap)),
                        grow(
                            carved_memory(m, cap), At(s.desk, 0), At(x, 0), nonneg(size(gray)), nonneg(cap), At(m.next, 0)
                        ),
                        branch(same, step(branch(room, Refl()), Refl())),
                        grows(
                            s, m, f, gray, b, cap, x, known, painted, queue, nat_eq_true(size(gray), cap, same),
                            b == s.inline, Refl(), cover, new, tx,
                        ),
                    )
                case Inr(none):
                    return ends(
                        s, f, gray, Cons(x, Nil()),
                        place_child(fuel, s.w, m, At(x, 0), At(s.desk, 0), nonneg(size(gray)), nonneg(cap)),
                        read_now(fuel, s.w, m, At(x, 0), At(s.desk, 0)),
                        branch(same, step(otherwise(none, Refl()), Refl())),
                        read_at_once(s, m, f, gray, x, known, fuel, cover, new, tx, deep),
                    )


def enqueued(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, x: Nat, known: Known[s],
    painted: Painted[s, paint(f, x), m], queue: Queued[s, m, b, cap, gray],
    cover: Eq[covered(s.k, s.active, f, x), True], new: Eq[seen(f(x)), False], tx: Eq[s.k.tracked(x), True],
    deep: Marked[s, paint(f, x), gray, s.refs(x), visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, s.w.slots_of(At(x, 0)))],
) -> Marked[s, f, gray, Cons(x, Nil()), enqueue(fuel, s.w, m, At(x, 0), At(s.desk, 0))]:
    return ends(
        s, f, gray, Cons(x, Nil()), enqueue(fuel, s.w, m, At(x, 0), At(s.desk, 0)),
        place_child(fuel, s.w, m, At(x, 0), At(s.desk, 0), nonneg(size(gray)), nonneg(cap)),
        step(
            reads_count(m, At(s.desk, 0), 8, nonneg(size(gray)), queue_count(queue)),
            step(reads_count(m, At(s.desk, 0), 16, nonneg(cap), queue_capacity(queue)), Refl()),
        ),
        placed_child(fuel, s, m, f, gray, b, cap, x, known, painted, queue, cover, new, tx, deep),
    )


# -- an object's slots -------------------------------------------------------

def Each(fuel: Nat, s: Setting) -> Type:
    """What the visitor does to one strong slot that holds ``x``."""
    return Pi[Memory, lambda m: Pi[Fn[Nat, Flags], lambda f: Pi[List[Nat], lambda gray: Pi[Nat, lambda b: Pi[Nat, lambda cap: Pi[
        Ptr, lambda slot: Pi[Int, lambda role: Pi[Nat, lambda x: Fn[
            Painted[s, f, m], Queued[s, m, b, cap, gray], Eq[role == nonneg(3), False],
            Eq[cell(m, slot, 0), Link(At(x, 0))], Eq[room(s.k, s.active, f, s.every) < fuel, True],
            Marked[s, f, gray, Cons(x, Nil()), pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0))],
        ]]]
    ]]]]]]


def under(a: Nat, b: Nat, n: Nat, p: Eq[a <= b, True], q: Eq[b < n, True]) -> Eq[a < n, True]:
    return linear(p, q)


def gone_is_link(q: Ptr, e: Eq[Gone(), Link(q)]) -> Empty:
    return impossible(e)


def not_below(b: Nat, limit: Nat, e: Eq[b < limit, False]) -> Eq[limit <= b, True]:
    return linear(e)


def in_old(k: Layout, m: Memory, clear: Clear(k, m), b: Nat, o: Nat, q: Ptr, word: Eq[m.heap(b)(o), Link(q)]) -> Eq[
    b < k.limit, True
]:
    """A block that holds a reference is not free storage."""
    match look(b < k.limit):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(gone_is_link(q, trans(sym(clear(b)(o)(not_below(b, k.limit, no))), word)))


def slot_word(
    s: Setting, f: Fn[Nat, Flags], m: Memory, painted: Painted[s, f, m], known: Known[s], b: Nat, o: Nat, q: Ptr,
    apart: Eq[s.k.is_node(b), False], word: Eq[s.before.heap(b)(o), Link(q)],
) -> Eq[m.heap(b)(o), Link(q)]:
    match painted, known:
        case (Paint(_, _, _, _, _, low, _), Knows(_, _, _, clear)):
            return trans(
                low(b)(o)(in_old(s.k, s.before, clear, b, o, q, word))(and_left_false(s.k.is_node(b), scratch_word(o), apart)),
                word,
            )


def nothing_wanted(s: Setting, f: Fn[Nat, Flags], g: Fn[Nat, Flags], v: Nat, m: Member[v, Nil()]) -> Fn[
    Eq[covered(s.k, s.active, f, v), True], Eq[seen(g(v)), True]
]:
    return absurd(empty(v, m))


def both_seen(
    s: Setting, f: Fn[Nat, Flags], g: Fn[Nat, Flags], h: Fn[Nat, Flags], x: Nat, rest: List[Nat], v: Nat,
    p: Grown(f, g), q: Grown(g, h), here: Member[v, Cons(x, rest)],
    first: Fn[Eq[covered(s.k, s.active, f, x), True], Eq[seen(g(x)), True]],
    others: Fn[Member[v, rest], Eq[covered(s.k, s.active, g, v), True], Eq[seen(h(v)), True]],
) -> Fn[Eq[covered(s.k, s.active, f, v), True], Eq[seen(h(v)), True]]:
    match here:
        case First():
            return lambda e: seen_stays(g(x), h(x), q(x), first(e))
        case Later(below):
            return lambda e: others(below)(trans(covered_stays(s.k, s.active, f, g, p, v), e))


def then_more(
    s: Setting, f: Fn[Nat, Flags], gray: List[Nat], g: Fn[Nat, Flags], more: List[Nat], x: Nat, rest: List[Nat],
    first: Out[Unit], middle: Memory, then: Fn[Memory, Out[Unit]], e: Eq[first, Done(middle, Tt())],
    progress: Progress[s.k, s.active, s.refs, s.every, f, gray, g, more],
    sees: Fn[Eq[covered(s.k, s.active, f, x), True], Eq[seen(g(x)), True]],
    r: Marked[s, g, more, rest, then(middle)],
) -> Marked[s, f, gray, Cons(x, rest), bind(first, lambda m: lambda _: then(m))]:
    match r:
        case Marks(after, h, most, b, cap, ended, painted, queue, progress2, sees2):
            return Marks(
                after, h, most, b, cap, step(e, ended), painted, queue,
                onward(s.k, s.active, s.refs, s.every, f, gray, g, more, h, most, progress, progress2),
                lambda v: lambda here: both_seen(
                    s, f, g, h, x, rest, v, grown_of(s, f, gray, g, more, progress), grown_of(s, g, more, h, most, progress2),
                    here, sees, sees2(v),
                ),
            )


def no_fuel(n: Nat, e: Eq[n < 0, True]) -> Empty:
    return linear(e)


def weak_slot(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], slot: Ptr, role: Int,
    enough: Eq[room(s.k, s.active, f, s.every) < fuel, True], weak: Eq[role == nonneg(3), True],
) -> Eq[pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0)), Done(m, Tt())]:
    match fuel:
        case 0:
            return absurd(no_fuel(room(s.k, s.active, f, s.every), enough))
        case _:
            return branch(weak, Refl())


def plain_slot(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], slot: Ptr, role: Int, q: Ptr,
    enough: Eq[room(s.k, s.active, f, s.every) < fuel, True], strong: Eq[role == nonneg(3), False],
    holds: Eq[cell(m, slot, 0), Link(q)], plain: Eq[is_null(q) or is_tagged(q), True],
) -> Eq[pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0)), Done(m, Tt())]:
    match fuel:
        case 0:
            return absurd(no_fuel(room(s.k, s.active, f, s.every), enough))
        case _:
            return otherwise(strong, step(reads_ptr(m, slot, 0, q, holds), branch(plain, Refl())))


def mark_slots(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, slots: List[Slot],
    refs: List[Nat], known: Known[s], painted: Painted[s, f, m], queue: Queued[s, m, b, cap, gray],
    reads: Reads[s.k, s.before, slots, refs], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True], each: Each(fuel, s),
) -> Marked[s, f, gray, refs, visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, slots)]:
    match slots, refs, reads:
        case (Nil(), Nil(), NoSlots()):
            return Marks(
                m, f, gray, b, cap, Refl(), painted, queue, stand(s.k, s.active, s.refs, s.every, f, gray),
                lambda v: lambda here: nothing_wanted(s, f, f, v, here),
            )
        case (Cons(Field(place, role), rest), _, Weak(weak, more)):
            return ends(
                s, f, gray, refs, visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, Cons(Field(place, role), rest)),
                visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, rest),
                step(weak_slot(fuel, s, m, f, place, role, enough, weak), Refl()),
                mark_slots(fuel, s, m, f, gray, b, cap, rest, refs, known, painted, queue, more, enough, each),
            )
        case (Cons(Field(At(x, o), role), rest), _, Plain(q, strong, apart, word, plain, more)):
            return ends(
                s, f, gray, refs, visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, Cons(Field(At(x, o), role), rest)),
                visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, rest),
                step(
                    plain_slot(fuel, s, m, f, At(x, o), role, q, enough, strong, slot_word(s, f, m, painted, known, x, o, q, apart, word), plain),
                    Refl(),
                ),
                mark_slots(fuel, s, m, f, gray, b, cap, rest, refs, known, painted, queue, more, enough, each),
            )
        case (Cons(Field(At(x, o), role), rest), Cons(child, below), Strong(strong, apart, word, more)):
            match each(m)(f)(gray)(b)(cap)(At(x, o))(role)(child)(painted)(queue)(strong)(
                slot_word(s, f, m, painted, known, x, o, At(child, 0), apart, word)
            )(enough):
                case Marks(after, g, gray2, b2, cap2, ended, painted2, queue2, progress, sees):
                    return then_more(
                        s, f, gray, g, gray2, child, below,
                        pcc_gc_backend0_mark_slot(fuel, s.w, m, At(x, o), role, At(s.desk, 0)), after,
                        lambda a: visit_slots(marks(fuel, s.w, At(s.desk, 0)), a, rest), ended, progress,
                        sees(child)(First()),
                        mark_slots(
                            fuel, s, after, g, gray2, b2, cap2, rest, below, known, painted2, queue2, more,
                            under(
                                room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), fuel,
                                room_shrinks(s.k, s.active, f, g, grown_of(s, f, gray, g, gray2, progress), s.every), enough,
                            ),
                            each,
                        ),
                    )


# -- the child of one slot ---------------------------------------------------

def reaches_node(
    fuel: Nat, w: World, m: Memory, slot: Ptr, role: Int, context: Nat, x: Nat, node: Ptr, end: Out[Unit],
    strong: Eq[role == nonneg(3), False], holds: Eq[cell(m, slot, 0), Link(At(x, 0))],
    tracked: Eq[w.node_of(At(x, 0)), node], rest: Eq[seek(fuel, w, m, At(x, 0), At(context, 0), node), end],
) -> Eq[pcc_gc_backend0_mark_slot(suc(fuel), w, m, slot, role, At(context, 0)), end]:
    return otherwise(strong, step(reads_ptr(m, slot, 0, At(x, 0), holds), trans(
        cong(lambda p: seek(fuel, w, m, At(x, 0), At(context, 0), p), tracked), rest
    )))


def paint_states[s: Setting, f: Fn[Nat, Flags], m: Memory](painted: Painted[s, f, m], v: Nat, t: Eq[s.k.tracked(v), True]) -> Eq[
    m.heap(s.k.node(v))(16), State(f(v))
]:
    match painted:
        case Paint(_, states, _, _, _, _, _):
            return states(v)(t)


def paint_subset[s: Setting, f: Fn[Nat, Flags], m: Memory](painted: Painted[s, f, m]) -> Eq[m.globals(0), State(s.active)]:
    match painted:
        case Paint(_, _, subset, _, _, _, _):
            return subset


def seeks(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], x: Nat, painted: Painted[s, f, m], tx: Eq[s.k.tracked(x), True],
    hit: Bool, inside: Eq[chosen(s.active, f(x)), hit], end: Out[Unit],
    rest: Eq[decide(fuel, s.w, m, At(x, 0), At(s.desk, 0), At(s.k.node(x), 0), one_if(hit)), end],
) -> Eq[seek(fuel, s.w, m, At(x, 0), At(s.desk, 0), At(s.k.node(x), 0)), end]:
    return step(
        trans(
            in_collection_result(s.w, m, s.k.node(x), 0, f(x), s.active, paint_states(painted, x, tx), paint_subset(painted)),
            cong(lambda h: Done(m, one_if(h)), inside),
        ),
        rest,
    )


def tested(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], x: Nat, painted: Painted[s, f, m], tx: Eq[s.k.tracked(x), True],
    skip: Bool, e: Eq[seen(f(x)), skip],
) -> Eq[
    decide(fuel, s.w, m, At(x, 0), At(s.desk, 0), At(s.k.node(x), 0), one_if(True)),
    after_test(fuel, s.w, m, At(x, 0), At(s.desk, 0), At(s.k.node(x), 0), skip),
]:
    return step(step(reads_flags(m, At(s.k.node(x), 0), 16, f(x), paint_states(painted, x, tx)), Refl()), cong(
        lambda b: after_test(fuel, s.w, m, At(x, 0), At(s.desk, 0), At(s.k.node(x), 0), b), e
    ))


def paints(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], x: Nat, painted: Painted[s, f, m], tx: Eq[s.k.tracked(x), True],
) -> Eq[
    after_test(fuel, s.w, m, At(x, 0), At(s.desk, 0), At(s.k.node(x), 0), False),
    enqueue(fuel, s.w, lit_node(m, s.k.node(x), f(x)), At(x, 0), At(s.desk, 0)),
]:
    return step(reads_flags(m, At(s.k.node(x), 0), 16, f(x), paint_states(painted, x, tx)), step(
        stores_state(
            m, At(s.k.node(x), 0), 16, f(x), flags_or(f(x), Bits(True, False, False, False, False, False, False)),
            paint_states(painted, x, tx),
        ),
        Refl(),
    ))


def is_covered(
    s: Setting, f: Fn[Nat, Flags], x: Nat, tx: Eq[s.k.tracked(x), True], hit: Bool, inside: Eq[chosen(s.active, f(x)), hit],
) -> Eq[covered(s.k, s.active, f, x), hit]:
    return trans(covered_child(s.k, s.active, f, x, tx), inside)


def mark_child(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, slot: Ptr, role: Int, x: Nat,
    known: Known[s], painted: Painted[s, f, m], queue: Queued[s, m, b, cap, gray],
    strong: Eq[role == nonneg(3), False], holds: Eq[cell(m, slot, 0), Link(At(x, 0))],
    enough: Eq[room(s.k, s.active, f, s.every) < fuel, True],
) -> Marked[s, f, gray, Cons(x, Nil()), pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0))]:
    match fuel, known:
        case (0, _):
            return absurd(no_fuel(room(s.k, s.active, f, s.every), enough))
        case (_, Knows(index, reads, listed, _)):
            match look(s.k.tracked(x)):
                case Inr(plain):
                    return stays_put(
                        s, m, f, gray, b, cap, x, pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0)),
                        reaches_node(
                            fuel - 1, s.w, m, slot, role, s.desk, x, Null(), Done(m, Tt()), strong, holds,
                            missing(index, x, plain), Refl(),
                        ),
                        painted, queue,
                        lambda e: absurd(true_is_false(
                            covered(s.k, s.active, f, x), e, not_covered(s.k, s.active, f, x, plain)
                        )),
                    )
                case Inl(tx):
                    match look(chosen(s.active, f(x))):
                        case Inr(other):
                            return stays_put(
                                s, m, f, gray, b, cap, x, pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0)),
                                reaches_node(
                                    fuel - 1, s.w, m, slot, role, s.desk, x, At(s.k.node(x), 0), Done(m, Tt()), strong, holds,
                                    found(index, x, tx),
                                    seeks(fuel - 1, s, m, f, x, painted, tx, False, other, Done(m, Tt()), Refl()),
                                ),
                                painted, queue,
                                lambda e: absurd(true_is_false(
                                    covered(s.k, s.active, f, x), e, is_covered(s, f, x, tx, False, other)
                                )),
                            )
                        case Inl(inside):
                            match look(seen(f(x))):
                                case Inl(old):
                                    return stays_put(
                                        s, m, f, gray, b, cap, x,
                                        pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0)),
                                        reaches_node(
                                            fuel - 1, s.w, m, slot, role, s.desk, x, At(s.k.node(x), 0), Done(m, Tt()), strong,
                                            holds, found(index, x, tx),
                                            seeks(
                                                fuel - 1, s, m, f, x, painted, tx, True, inside, Done(m, Tt()),
                                                tested(fuel - 1, s, m, f, x, painted, tx, True, old),
                                            ),
                                        ),
                                        painted, queue, lambda _: old,
                                    )
                                case Inr(new):
                                    return ends(
                                        s, f, gray, Cons(x, Nil()),
                                        pcc_gc_backend0_mark_slot(fuel, s.w, m, slot, role, At(s.desk, 0)),
                                        enqueue(fuel - 1, s.w, lit_node(m, s.k.node(x), f(x)), At(x, 0), At(s.desk, 0)),
                                        reaches_node(
                                            fuel - 1, s.w, m, slot, role, s.desk, x, At(s.k.node(x), 0),
                                            enqueue(fuel - 1, s.w, lit_node(m, s.k.node(x), f(x)), At(x, 0), At(s.desk, 0)),
                                            strong, holds, found(index, x, tx),
                                            seeks(
                                                fuel - 1, s, m, f, x, painted, tx, True, inside,
                                                enqueue(fuel - 1, s.w, lit_node(m, s.k.node(x), f(x)), At(x, 0), At(s.desk, 0)),
                                                trans(
                                                    tested(fuel - 1, s, m, f, x, painted, tx, False, new),
                                                    paints(fuel - 1, s, m, f, x, painted, tx),
                                                ),
                                            ),
                                        ),
                                        enqueued(
                                            fuel - 1, s, lit_node(m, s.k.node(x), f(x)), f, gray, b, cap, x, known,
                                            painted_step(s, f, m, x, index, painted, tx),
                                            queue_keep(
                                                s, m, lit_node(m, s.k.node(x), f(x)), b, cap, gray, queue,
                                                lit_above(s, m, x, f(x), index, tx), Refl(),
                                            ),
                                            is_covered(s, f, x, tx, True, inside), new, tx,
                                            mark_slots(
                                                fuel - 1, s, lit_node(m, s.k.node(x), f(x)), paint(f, x), gray, b, cap,
                                                s.w.slots_of(At(x, 0)), s.refs(x), known,
                                                painted_step(s, f, m, x, index, painted, tx),
                                                queue_keep(
                                                    s, m, lit_node(m, s.k.node(x), f(x)), b, cap, gray, queue,
                                                    lit_above(s, m, x, f(x), index, tx), Refl(),
                                                ),
                                                reads(x)(tx),
                                                lower_room(
                                                    room(s.k, s.active, paint(f, x), s.every), room(s.k, s.active, f, s.every),
                                                    fuel - 1,
                                                    paint_uses_room(
                                                        s.k, s.active, f, x, s.every, listed(x)(tx),
                                                        is_covered(s, f, x, tx, True, inside), new,
                                                    ),
                                                    enough,
                                                ),
                                                lambda m2: lambda f2: lambda gray2: lambda b2: lambda cap2: lambda slot2:
                                                lambda role2: lambda x2: lambda p2: lambda q2: lambda s2: lambda h2:
                                                lambda e2: mark_child(
                                                    fuel - 1, s, m2, f2, gray2, b2, cap2, slot2, role2, x2, known, p2, q2,
                                                    s2, h2, e2,
                                                ),
                                            ),
                                        ),
                                    )


# -- the whole queue ---------------------------------------------------------

def Leaves(s: Setting, f: Fn[Nat, Flags], g: Fn[Nat, Flags]) -> Type:
    """Each new mark is on an object whose references are all marked."""
    return Pi[Nat, lambda v: Fn[Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Settled(s.k, s.active, s.refs, g, v)]]]


class Drained[s: Setting, f: Fn[Nat, Flags], gray: List[Nat], out: Out[Unit]](Data):
    """``out`` is a normal end with an empty queue, and nothing that was queued is left unread."""


@dataclass(frozen=True)
class Drain[s: Setting, f: Fn[Nat, Flags], gray: List[Nat], out: Out[Unit]](Drained[s, f, gray, out]):
    after: Memory
    g: Fn[Nat, Flags]
    b: Nat
    cap: Nat
    ended: Eq[out, Done(after, Tt())]
    painted: Painted[s, g, after]
    queue: Queued[s, after, b, cap, Nil()]
    grown: Grown(f, g)
    leaves: Leaves(s, f, g)
    done: Pi[Nat, lambda v: Fn[Member[v, gray], Settled(s.k, s.active, s.refs, g, v)]]


def loop(fuel: Nat, w: World, m: Memory, context: Ptr, count: Int) -> Out[Unit]:
    return pcc_gc_backend0_mark_reachable_loop1(fuel, w, m, context, count)


def take(fuel: Nat, w: World, m: Memory, context: Ptr, place: Ptr) -> Out[Unit]:
    """Read the entry at ``place``, mark its slots, and go on with the loop."""
    return bind(load_ptr(m, place, 0), lambda m: lambda x: bind(
        visit_slots(marks(suc(fuel), w, context), m, w.slots_of(x)), lambda m: lambda _: bind(
            load_i64(m, context, 8), lambda m: lambda count: loop(fuel, w, m, context, count)
        )
    ))


def pop(fuel: Nat, w: World, m: Memory, context: Ptr, count: Int) -> Out[Unit]:
    return bind(store(m, context, 8, Count(count)), lambda m: lambda _: bind(
        load_ptr(m, context, 0), lambda m: lambda items: take(fuel, w, m, context, item(items, count * nonneg(8)))
    ))


def takes(
    fuel: Nat, w: World, m: Memory, context: Ptr, place: Ptr, x: Ptr, end: Out[Unit], e: Eq[cell(m, place, 0), Link(x)],
    rest: Eq[bind(visit_slots(marks(suc(fuel), w, context), m, w.slots_of(x)), lambda m: lambda _: bind(
        load_i64(m, context, 8), lambda m: lambda count: loop(fuel, w, m, context, count)
    )), end],
) -> Eq[take(fuel, w, m, context, place), end]:
    return step(reads_ptr(m, place, 0, x, e), rest)


def one_less(n: Nat) -> Eq[nonneg(suc(n)) - nonneg(1), nonneg(n)]:
    return linear()


def at_place(
    fuel: Nat, w: World, m: Memory, context: Ptr, b: Nat, n: Nat, x: Ptr, end: Out[Unit],
    e: Eq[cell(m, At(b, n * 8), 0), Link(x)],
    rest: Eq[bind(visit_slots(marks(suc(fuel), w, context), m, w.slots_of(x)), lambda m: lambda _: bind(
        load_i64(m, context, 8), lambda m: lambda count: loop(fuel, w, m, context, count)
    )), end],
) -> Eq[take(fuel, w, m, context, item(At(b, 0), nonneg(n * 8))), end]:
    return subst(
        lambda p: Eq[take(fuel, w, m, context, p), end], sym(entry_place(b, n)),
        takes(fuel, w, m, context, At(b, n * 8), x, end, e, rest),
    )


def pop_result(
    fuel: Nat, s: Setting, m: Memory, b: Nat, cap: Nat, x: Nat, gray: List[Nat], end: Out[Unit],
    queue: Queued[s, m, b, cap, Cons(x, gray)],
    rest: Eq[bind(
        visit_slots(marks(suc(fuel), s.w, At(s.desk, 0)), popped(m, s.desk, size(gray)), s.w.slots_of(At(x, 0))),
        lambda m: lambda _: bind(
            load_i64(m, At(s.desk, 0), 8), lambda m: lambda count: loop(fuel, s.w, m, At(s.desk, 0), count)
        ),
    ), end],
) -> Eq[loop(suc(fuel), s.w, m, At(s.desk, 0), nonneg(suc(size(gray)))), end]:
    match queue:
        case Queue(items, count, _, _, Both(top, _), _, _, _, _, Place(_, _, _, _, _, _, _, apart_b), _):
            return trans(cong(lambda n: pop(fuel, s.w, m, At(s.desk, 0), n), one_less(size(gray))), step(
                stores_count(m, At(s.desk, 0), 8, nonneg(suc(size(gray))), nonneg(size(gray)), count),
                step(reads_ptr(popped(m, s.desk, size(gray)), At(s.desk, 0), 0, At(b, 0), items), at_place(
                    fuel, s.w, popped(m, s.desk, size(gray)), At(s.desk, 0), b, size(gray), At(x, 0), end,
                    missed(
                        size(gray) * 8 == 8, b == s.desk, Count(nonneg(size(gray))), m.heap(b)(size(gray) * 8),
                        Link(At(x, 0)), flip(s.desk, b, apart_b), top,
                    ),
                    rest,
                )),
            ))


def first_known[s: Setting, m: Memory, b: Nat, cap: Nat, x: Nat, gray: List[Nat]](
    queue: Queued[s, m, b, cap, Cons(x, gray)],
) -> Eq[s.k.tracked(x), True]:
    match queue:
        case Queue(_, _, _, _, Both(_, Both(known, _)), _, _, _, _, _, _):
            return known


def drain_leaves(
    s: Setting, f: Fn[Nat, Flags], g: Fn[Nat, Flags], h: Fn[Nat, Flags], more: List[Nat], v: Nat, q: Grown(g, h),
    done: Fn[Member[v, more], Settled(s.k, s.active, s.refs, h, v)],
    fresh: Fn[Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Or[Member[v, more], Settled(s.k, s.active, s.refs, g, v)]]],
    last: Or[Eq[seen(g(v)), True], Settled(s.k, s.active, s.refs, h, v)],
) -> Or[Eq[seen(f(v)), True], Settled(s.k, s.active, s.refs, h, v)]:
    match last:
        case Inr(settled):
            return Inr(settled)
        case Inl(old):
            match fresh(old):
                case Inl(older):
                    return Inl(older)
                case Inr(Inl(queued)):
                    return Inr(done(queued))
                case Inr(Inr(settled)):
                    return Inr(settled_stays(s.k, s.active, s.refs, g, h, q, v, settled))


def drain_done(
    s: Setting, g: Fn[Nat, Flags], h: Fn[Nat, Flags], x: Nat, gray: List[Nat], more: List[Nat], v: Nat, q: Grown(g, h),
    here: Member[v, Cons(x, gray)], settled: Settled(s.k, s.active, s.refs, g, x),
    queue: Fn[Member[v, gray], Member[v, more]], done: Fn[Member[v, more], Settled(s.k, s.active, s.refs, h, v)],
) -> Settled(s.k, s.active, s.refs, h, v):
    match here:
        case First():
            return settled_stays(s.k, s.active, s.refs, g, h, q, x, settled)
        case Later(below):
            return done(queue(below))


def loop_room(a: Nat, n: Nat, b: Nat, k: Nat, fuel: Nat, p: Eq[a + n <= b + k, True], q: Eq[b + suc(k) < suc(fuel), True]) -> Eq[
    a + n < fuel, True
]:
    return linear(p, q)


def slot_room(b: Nat, k: Nat, fuel: Nat, q: Eq[b + k < fuel, True]) -> Eq[b < fuel, True]:
    return linear(q)


def drain(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], b: Nat, cap: Nat, known: Known[s],
    painted: Painted[s, f, m], queue: Queued[s, m, b, cap, gray],
    enough: Eq[room(s.k, s.active, f, s.every) + size(gray) < fuel, True],
) -> Drained[s, f, gray, loop(fuel, s.w, m, At(s.desk, 0), nonneg(size(gray)))]:
    match fuel, gray, known:
        case (0, _, _):
            return absurd(no_fuel(room(s.k, s.active, f, s.every) + size(gray), enough))
        case (_, Nil(), _):
            return Drain(
                m, f, b, cap, Refl(), painted, queue, grown_same(f), lambda v: lambda e: Inl(e),
                lambda v: lambda here: absurd(empty(v, here)),
            )
        case (_, Cons(x, rest), Knows(index, reads, _, _)):
            match mark_slots(
                fuel, s, popped(m, s.desk, size(rest)), f, rest, b, cap, s.w.slots_of(At(x, 0)), s.refs(x), known,
                painted_keep(
                    s, f, m, popped(m, s.desk, size(rest)), index, painted, popped_below(s, m, b, size(rest), queue_placed(queue)),
                    lambda _: Refl(), at_most_itself(m.next),
                ),
                queue_pop(s, m, b, cap, x, rest, queue), reads(x)(first_known(queue)),
                slot_room(room(s.k, s.active, f, s.every), suc(size(rest)), fuel, enough),
                lambda m2: lambda f2: lambda gray2: lambda b2: lambda cap2: lambda slot2: lambda role2: lambda x2: lambda p2:
                lambda q2: lambda s2: lambda h2: lambda e2: mark_child(
                    fuel, s, m2, f2, gray2, b2, cap2, slot2, role2, x2, known, p2, q2, s2, h2, e2
                ),
            ):
                case Marks(after, g, more, b1, cap1, ended, painted1, queue1, Onward(grown, still, fresh, work), sees):
                    match drain(
                        fuel - 1, s, after, g, more, b1, cap1, known, painted1, queue1,
                        loop_room(
                            room(s.k, s.active, g, s.every), size(more), room(s.k, s.active, f, s.every), size(rest),
                            fuel - 1, work, enough,
                        ),
                    ):
                        case Drain(last, h, b9, cap9, ended9, painted9, queue9, grown9, leaves, done):
                            return Drain(
                                last, h, b9, cap9,
                                pop_result(
                                    fuel - 1, s, m, b, cap, x, rest, Done(last, Tt()), queue,
                                    step(ended, step(
                                        reads_count(after, At(s.desk, 0), 8, nonneg(size(more)), queue_count(queue1)), ended9
                                    )),
                                ),
                                painted9, queue9, grown_twice(f, g, h, grown, grown9),
                                lambda v: lambda e: drain_leaves(s, f, g, h, more, v, grown9, done(v), fresh(v), leaves(v)(e)),
                                lambda v: lambda here: drain_done(
                                    s, g, h, x, rest, more, v, grown9, here, read_settles(s, f, g, x, grown, sees), still(v), done(v)
                                ),
                            )
