"""``pcc_gc_backend0_mark_reachable``: all of it, from its local arrays to their end."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collection import First, Later, Member
from pcc.proof.collector_growth import drop, drop_other, frees, later_old, next_is_old, old_is_not_next
from pcc.proof.collector_marking import (
    Drain, Drained, Known, Knows, Leaves, Marked, Marks, drain, drain_leaves, grown_of, has_first, is_covered, kept_block,
    loop, lower_room, mark_child, mark_slots, marks, queue_placed, read_settles, release, release_result,
)
from pcc.proof.collector_progress import (
    Grown, Onward, Progress, Settled, grown_same, grown_twice, paint, paint_grows, paint_sees, paint_uses_room, painted_fresh,
    room, seen, seen_stays, settled_stays, size,
)
from pcc.proof.collector_refinement import (
    Clear, Frame, Indexed, Layout, Scratch, Scratched, apart_from, branch, chosen, clear_of, covered, found,
    in_collection_result, limit_of, look, missed, missing, no_flags, not_covered, one_if, otherwise, reads_count, reads_flags,
    reads_ptr, scratch_word, single_of, state_of, step, stores_state, subset_of, true_is_false,
)
from pcc.proof.collector_source import in_collection, pcc_gc_backend0_mark_reachable
from pcc.proof.collector_worklist import (
    Below, Fixed, Paint, Painted, Place, Placed, Queue, Queued, Setting, clash, flip, lit_above, lit_node, painted_keep,
    painted_step, usable, usable_present, usable_same,
)
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Flags, Global, Gone, Link, Mem, Memory, Null, Out, Ptr, Raw, State, World, bind, carve,
    carved, cell, cleared, flags_and, flags_or, flags_zero, free, is_gone, load_i32, load_i64, load_ptr, put, same_kind,
    same_ptr, store, visit_slots,
)
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, suc


# -- the source, in named parts ----------------------------------------------

def sweep(fuel: Nat, w: World, m: Memory, o: Ptr, desk: Ptr, inline: Ptr) -> Out[Unit]:
    """Mark the slots of ``o``, then everything in the queue, and end the queue's block."""
    return bind(visit_slots(marks(fuel, w, desk), m, w.slots_of(o)), lambda m: lambda _: bind(
        load_i64(m, desk, 8), lambda m: lambda count: bind(
            loop(fuel, w, m, desk, count), lambda m: lambda _: bind(
                load_ptr(m, desk, 0), lambda m: lambda items: bind(
                    release(m, items, same_ptr(items, inline)), lambda m: lambda _: Done(m, Tt())
                )
            )
        )
    ))


def body(fuel: Nat, w: World, m: Memory, o: Ptr, desk: Ptr, inline: Ptr) -> Out[Unit]:
    return bind(store(m, desk, 0, Link(inline)), lambda m: lambda _: bind(
        store(m, desk, 8, Count(nonneg(0))), lambda m: lambda _: bind(
            store(m, desk, 16, Count(nonneg(64))), lambda m: lambda _: bind(
                store(m, desk, 24, Link(inline)), lambda m: lambda _: sweep(fuel, w, m, o, desk, inline)
            )
        )
    ))


def arrays(fuel: Nat, w: World, m: Memory, o: Ptr) -> Out[Unit]:
    return bind(carve(m, nonneg(32)), lambda m: lambda desk: bind(
        bind(carve(m, nonneg(512)), lambda m: lambda inline: bind(
            body(fuel, w, m, o, desk, inline),
            lambda m: lambda end: bind(free(m, inline), lambda m: lambda _: Done(m, end)),
        )),
        lambda m: lambda end: bind(free(m, desk), lambda m: lambda _: Done(m, end)),
    ))


def ending(first: Out[Unit], c: Nat, n: Nat) -> Out[Unit]:
    """End both arrays after ``first``."""
    return bind(
        bind(first, lambda m: lambda end: bind(free(m, At(n, 0)), lambda m: lambda _: Done(m, end))),
        lambda m: lambda end: bind(free(m, At(c, 0)), lambda m: lambda _: Done(m, end)),
    )


def after_look(fuel: Nat, w: World, m: Memory, o: Ptr, node: Ptr, skip: Bool) -> Out[Unit]:
    return Done(m, Tt()) if skip else bind(load_i32(m, node, 16), lambda m: lambda bits: bind(
        store(m, node, 16, State(flags_or(bits, Bits(True, False, False, False, False, False, False)))),
        lambda m: lambda _: arrays(fuel, w, m, o),
    ))


def look_at(fuel: Nat, w: World, m: Memory, o: Ptr, node: Ptr, inside: Int) -> Out[Unit]:
    return bind(
        Done(m, True) if inside == nonneg(0) else bind(load_i32(m, node, 16), lambda m: lambda bits: Done(
            m, not flags_zero(flags_and(bits, Bits(True, False, False, False, False, False, False)))
        )),
        lambda m: lambda skip: after_look(fuel, w, m, o, node, skip),
    )


def enter(fuel: Nat, w: World, m: Memory, o: Ptr, node: Ptr) -> Out[Unit]:
    return bind(in_collection(w, m, node), lambda m: lambda inside: look_at(fuel, w, m, o, node, inside))


# -- the local arrays --------------------------------------------------------

def two_blocks(m: Memory) -> Memory:
    """The memory with the worklist record and the inline array."""
    return Mem(carved(carved(m.heap, m.next, 32), suc(m.next), 512), m.globals, suc(suc(m.next)))


def set_up(m: Memory, c: Nat, n: Nat) -> Memory:
    return put(put(put(put(
        m, At(c, 0), 0, Link(At(n, 0))
    ), At(c, 0), 8, Count(nonneg(0))), At(c, 0), 16, Count(nonneg(64))), At(c, 0), 24, Link(At(n, 0)))


def stores_raw(m: Memory, c: Nat, o: Nat, new: Cell, e: Eq[m.heap(c)(0 + o), Raw()]) -> Eq[
    store(m, At(c, 0), o, new), Done(put(m, At(c, 0), o, new), Tt())
]:
    return branch(cong(lambda old: same_kind(old, new), e), Refl())


def set_up_other(m: Memory, c: Nat, n: Nat, b: Nat, o: Nat, end: Cell, apart: Eq[b == c, False], rest: Eq[
    m.heap(b)(o), end
]) -> Eq[set_up(m, c, n).heap(b)(o), end]:
    return missed(
        o == 24, b == c, Link(At(n, 0)),
        put(put(put(m, At(c, 0), 0, Link(At(n, 0))), At(c, 0), 8, Count(nonneg(0))), At(c, 0), 16, Count(nonneg(64))).heap(b)(o),
        end, apart, missed(
            o == 16, b == c, Count(nonneg(64)),
            put(put(m, At(c, 0), 0, Link(At(n, 0))), At(c, 0), 8, Count(nonneg(0))).heap(b)(o), end, apart, missed(
                o == 8, b == c, Count(nonneg(0)), put(m, At(c, 0), 0, Link(At(n, 0))).heap(b)(o), end, apart,
                missed(o == 0, b == c, Link(At(n, 0)), m.heap(b)(o), end, apart, rest),
            ),
        ),
    )


def two_steps(limit: Nat, next: Nat, e: Eq[limit <= next, True]) -> Eq[limit <= suc(next), True]:
    return linear(e)


def two_more(next: Nat) -> Eq[next <= suc(suc(next)), True]:
    return linear()


def second_apart(next: Nat) -> Eq[next == suc(next), False]:
    return old_is_not_next(next, suc(next), next_is_old(next))


def inline_fits(i: Nat, e: Eq[i < 64, True]) -> Eq[i * 8 + 8 <= 512, True]:
    return linear(e)


def desk_raw(m: Memory, o: Nat, fits: Eq[o + 8 <= 32, True]) -> Eq[two_blocks(m).heap(m.next)(o), Raw()]:
    return otherwise(second_apart(m.next), branch(nat_eq_refl(m.next), branch(fits, Refl())))


def inline_raw(m: Memory, i: Nat, e: Eq[i < 64, True]) -> Eq[
    set_up(two_blocks(m), m.next, suc(m.next)).heap(suc(m.next))(i * 8), Raw()
]:
    return set_up_other(
        two_blocks(m), m.next, suc(m.next), suc(m.next), i * 8, Raw(), flip(m.next, suc(m.next), second_apart(m.next)),
        branch(nat_eq_refl(suc(m.next)), branch(inline_fits(i, e), Refl())),
    )


def first_queue(s: Setting, m: Memory, desk: Eq[s.desk, m.next], inline: Eq[s.inline, suc(m.next)], limit: Eq[
    s.k.limit <= m.next, True
], clear: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[s.k.limit <= b, True], Eq[m.heap(b)(o), Gone()]]]]) -> Queued[
    s, set_up(two_blocks(m), s.desk, s.inline), s.inline, 64, Nil()
]:
    match s, desk, inline:
        case (Fixed(_, _, _, _, _, _, _, _, _), Refl(), Refl()):
            return Queue(
                branch(nat_eq_refl(m.next), Refl()), branch(nat_eq_refl(m.next), Refl()),
                branch(nat_eq_refl(m.next), Refl()), branch(nat_eq_refl(m.next), Refl()), Tt(),
                lambda i: lambda e: usable_same(
                    set_up(two_blocks(m), m.next, suc(m.next)).heap(suc(m.next))(i * 8), Raw(), inline_raw(m, i, e), Refl()
                ),
                usable_same(
                    set_up(two_blocks(m), m.next, suc(m.next)).heap(suc(m.next))(0), Raw(), inline_raw(m, 0, Refl()), Refl()
                ),
                Refl(), Refl(),
                Place(
                    limit, two_steps(s.k.limit, m.next, limit), two_steps(s.k.limit, m.next, limit),
                    later_old(m.next, suc(m.next), next_is_old(m.next)), next_is_old(suc(m.next)), next_is_old(suc(m.next)),
                    second_apart(m.next), second_apart(m.next),
                ),
                lambda x: lambda o: lambda new: lambda p: lambda q: lambda _: set_up_other(
                    two_blocks(m), m.next, suc(m.next), x, o, Gone(), p, otherwise(q, otherwise(p, clear(x)(o)(new)))
                ),
            )


def set_up_below(k: Layout, m: Memory, limit: Eq[k.limit <= m.next, True]) -> Below(
    k.limit, m, set_up(two_blocks(m), m.next, suc(m.next))
):
    return lambda b: lambda o: lambda old: set_up_other(
        two_blocks(m), m.next, suc(m.next), b, o, m.heap(b)(o), flip(m.next, b, apart_from(m.next, b, k.limit, limit, old)),
        otherwise(
            flip(suc(m.next), b, apart_from(suc(m.next), b, k.limit, two_steps(k.limit, m.next, limit), old)),
            otherwise(flip(m.next, b, apart_from(m.next, b, k.limit, limit, old)), Refl()),
        ),
    )


# -- the end of the arrays ---------------------------------------------------

def closed(m: Memory, b: Nat, n: Nat, c: Nat, keep: Bool) -> Memory:
    return Mem(cleared(cleared(drop(m.heap, b, keep), n), c), m.globals, m.next)


def closed_low(
    k: Layout, m: Memory, b: Nat, n: Nat, c: Nat, keep: Bool, next: Nat, placed: Placed[k.limit, next, c, n, b],
) -> Below(k.limit, m, closed(m, b, n, c, keep)):
    match placed:
        case Place(new_c, new_n, new_b, _, _, _, _, _):
            return lambda x: lambda o: lambda old: otherwise(
                flip(c, x, apart_from(c, x, k.limit, new_c, old)), otherwise(
                    flip(n, x, apart_from(n, x, k.limit, new_n, old)),
                    drop_other(m.heap, b, keep, x, o, flip(b, x, apart_from(b, x, k.limit, new_b, old))),
                )
            )


def dropped(m: Memory, b: Nat, n: Nat, keep: Bool, same: Eq[b == n, keep], x: Nat, o: Nat, other: Eq[x == n, False], rest: Fn[
    Eq[x == b, False], Eq[m.heap(x)(o), Gone()]
]) -> Eq[drop(m.heap, b, keep)(x)(o), Gone()]:
    match look(x == b):
        case Inr(apart):
            return trans(drop_other(m.heap, b, keep, x, o, apart), rest(apart))
        case Inl(here):
            match keep:
                case False:
                    return branch(here, Refl())
                case True:
                    return absurd(clash(x, n, other, sym(trans(nat_eq_true(x, b, here), nat_eq_true(b, n, same)))))


def cleared_twice(h: Fn[Nat, Nat, Cell], n: Nat, c: Nat, x: Nat, o: Nat, rest: Fn[
    Eq[x == c, False], Eq[x == n, False], Eq[h(x)(o), Gone()]
]) -> Eq[cleared(cleared(h, n), c)(x)(o), Gone()]:
    match look(x == c):
        case Inl(first):
            return branch(first, Refl())
        case Inr(p):
            match look(x == n):
                case Inl(second):
                    return otherwise(p, branch(second, Refl()))
                case Inr(q):
                    return otherwise(p, otherwise(q, rest(p)(q)))


def closed_high(
    s: Setting, m: Memory, b: Nat, cap: Nat, keep: Bool, same: Eq[b == s.inline, keep], queue: Queued[s, m, b, cap, Nil()],
) -> Clear(s.k, closed(m, b, s.inline, s.desk, keep)):
    match queue:
        case Queue(_, _, _, _, _, _, _, _, _, _, clear):
            return lambda x: lambda o: lambda new: cleared_twice(
                drop(m.heap, b, keep), s.inline, s.desk, x, o,
                lambda p: lambda q: dropped(m, b, s.inline, keep, same, x, o, q, lambda r: clear(x)(o)(new)(p)(q)(r)),
            )


# -- the pass ----------------------------------------------------------------

class Swept[s: Setting, f: Fn[Nat, Flags], x: Nat, out: Out[Unit]](Data):
    """``out`` is a normal end; only the queue's own arrays are still there."""


@dataclass(frozen=True)
class Sweep[s: Setting, f: Fn[Nat, Flags], x: Nat, out: Out[Unit]](Swept[s, f, x, out]):
    last: Memory
    g: Fn[Nat, Flags]
    b: Nat
    cap: Nat
    ended: Eq[out, Done(kept_block(last, b, b == s.inline), Tt())]
    painted: Painted[s, g, last]
    queue: Queued[s, last, b, cap, Nil()]
    grown: Grown(paint(f, x), g)
    leaves: Leaves(s, f, g)


def sweep_leaves(
    s: Setting, f: Fn[Nat, Flags], h: Fn[Nat, Flags], x: Nat, v: Nat, settled: Settled(s.k, s.active, s.refs, h, x),
    old: Or[Eq[seen(paint(f, x)(v)), True], Settled(s.k, s.active, s.refs, h, v)],
) -> Or[Eq[seen(f(v)), True], Settled(s.k, s.active, s.refs, h, v)]:
    match old:
        case Inr(done):
            return Inr(done)
        case Inl(marked):
            match painted_fresh(f, x, v, marked):
                case Inr(before):
                    return Inl(before)
                case Inl(same):
                    return Inr(subst(lambda u: Settled(s.k, s.active, s.refs, h, u), sym(same), settled))


def queue_items[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](queue: Queued[s, m, b, cap, gray]) -> Eq[
    m.heap(s.desk)(0), Link(At(b, 0))
]:
    match queue:
        case Queue(items, _, _, _, _, _, _, _, _, _, _):
            return items


def queue_first_cell(
    s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat], queue: Queued[s, m, b, cap, gray],
) -> Eq[
    is_gone(m.heap(b)(0)), False
]:
    match queue:
        case Queue(_, _, _, _, _, space, _, _, some, _, _):
            return usable_present(m.heap(b)(0), space(0)(has_first(cap, some)))


def queue_base(
    s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat], queue: Queued[s, m, b, cap, gray],
) -> Eq[
    is_gone(m.heap(s.inline)(0)), False
]:
    match queue:
        case Queue(_, _, _, _, _, _, base, _, _, _, _):
            return usable_present(m.heap(s.inline)(0), base)


def queue_counts(
    s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat], queue: Queued[s, m, b, cap, gray],
) -> Eq[
    load_i64(m, At(s.desk, 0), 8), Done(m, nonneg(size(gray)))
]:
    match queue:
        case Queue(_, count, _, _, _, _, _, _, _, _, _):
            return reads_count(m, At(s.desk, 0), 8, nonneg(size(gray)), count)


def plus_none(a: Nat, n: Nat, b: Nat, fuel: Nat, p: Eq[a + n <= b + 0, True], q: Eq[b < fuel, True]) -> Eq[
    a + n < fuel, True
]:
    return linear(p, q)


def swept(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], x: Nat, b: Nat, cap: Nat, known: Known[s],
    painted: Painted[s, paint(f, x), m], queue: Queued[s, m, b, cap, Nil()], tx: Eq[s.k.tracked(x), True],
    enough: Eq[room(s.k, s.active, paint(f, x), s.every) < fuel, True],
) -> Swept[s, f, x, sweep(fuel, s.w, m, At(x, 0), At(s.desk, 0), At(s.inline, 0))]:
    match known:
        case Knows(_, reads, _, _):
            match mark_slots(
                fuel, s, m, paint(f, x), Nil(), b, cap, s.w.slots_of(At(x, 0)), s.refs(x), known, painted, queue, reads(x)(tx),
                enough,
                lambda m2: lambda f2: lambda gray2: lambda b2: lambda cap2: lambda slot2: lambda role2: lambda x2: lambda p2:
                lambda q2: lambda s2: lambda h2: lambda e2: mark_child(
                    fuel, s, m2, f2, gray2, b2, cap2, slot2, role2, x2, known, p2, q2, s2, h2, e2
                ),
            ):
                case Marks(after, g, more, b1, cap1, ended, painted1, queue1, Onward(grown, _, fresh, work), sees):
                    match drain(
                        fuel, s, after, g, more, b1, cap1, known, painted1, queue1,
                        plus_none(
                            room(s.k, s.active, g, s.every), size(more), room(s.k, s.active, paint(f, x), s.every), fuel, work,
                            enough,
                        ),
                    ):
                        case Drain(last, h, b9, cap9, ended9, painted9, queue9, grown9, leaves, done):
                            return Sweep(
                                last, h, b9, cap9,
                                step(ended, step(queue_counts(s, after, b1, cap1, more, queue1), step(ended9, step(
                                    reads_ptr(last, At(s.desk, 0), 0, At(b9, 0), queue_items(queue9)),
                                    step(release_result(last, b9, b9 == s.inline, queue_first_cell(s, last, b9, cap9, Nil(), queue9)), Refl()),
                                )))),
                                painted9, queue9, grown_twice(paint(f, x), g, h, grown, grown9),
                                lambda v: lambda e: sweep_leaves(
                                    s, f, h, x, v,
                                    settled_stays(
                                        s.k, s.active, s.refs, g, h, grown9, x, read_settles(s, paint(f, x), g, x, grown, sees)
                                    ),
                                    drain_leaves(s, paint(f, x), g, h, more, v, grown9, done(v), fresh(v), leaves(v)(e)),
                                ),
                            )


# -- the whole function ------------------------------------------------------

class Reached[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], before: Memory, left: Fn[Nat, Int], f: Fn[Nat, Flags], x: Nat,
    out: Out[Unit],
](Data):
    """``out`` is a normal end, the marks grew, and no other memory differs.

    If the verdict covers ``x``, it is marked. Every object with a new mark
    has all of its covered references marked as well.
    """


@dataclass(frozen=True)
class Reach[
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], before: Memory, left: Fn[Nat, Int], f: Fn[Nat, Flags], x: Nat,
    out: Out[Unit],
](Reached[k, active, refs, before, left, f, x, out]):
    after: Memory
    g: Fn[Nat, Flags]
    ended: Eq[out, Done(after, Tt())]
    scratch: Scratched[k, active, g, after, left]
    frame: Frame(k, before, after)
    grown: Grown(f, g)
    leaves: Pi[Nat, lambda v: Fn[
        Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Settled(k, active, refs, g, v)]
    ]]
    sees: Fn[Eq[covered(k, active, f, x), True], Eq[seen(g(x)), True]]


def scratch_paint(
    s: Setting, f: Fn[Nat, Flags], m: Memory, scratch: Scratched[s.k, s.active, f, m, s.left], frame: Frame(s.k, s.before, m),
) -> Painted[s, f, m]:
    match scratch:
        case Scratch(counts, states, subset, single, limit, _, names):
            return Paint(
                counts, states, subset, single, limit, lambda b: lambda o: lambda _: lambda apart: frame(b)(o)(apart), names
            )


def limited(b: Nat, limit: Nat, e: Eq[b < limit, False]) -> Eq[limit <= b, True]:
    return linear(e)


def paint_scratch(
    s: Setting, g: Fn[Nat, Flags], m: Memory, index: Indexed[s.w, s.k], painted: Painted[s, g, m], clear: Clear(s.k, m),
) -> Scratched[s.k, s.active, g, m, s.left]:
    match painted:
        case Paint(counts, states, subset, single, limit, _, words):
            return Scratch(counts, states, subset, single, limit, clear, words)


def paint_frame(
    s: Setting, g: Fn[Nat, Flags], m: Memory, painted: Painted[s, g, m], clear: Clear(s.k, m), old: Clear(s.k, s.before),
    b: Nat, o: Nat, apart: Eq[s.k.is_node(b) and scratch_word(o), False],
) -> Eq[m.heap(b)(o), s.before.heap(b)(o)]:
    match painted:
        case Paint(_, _, _, _, _, low, _):
            match look(b < s.k.limit):
                case Inl(below):
                    return low(b)(o)(below)(apart)
                case Inr(above):
                    return trans(clear(b)(o)(limited(b, s.k.limit, above)), sym(old(b)(o)(limited(b, s.k.limit, above))))


def inline_there(
    s: Setting, m: Memory, b: Nat, keep: Bool, same: Eq[b == s.inline, keep], there: Eq[is_gone(m.heap(s.inline)(0)), False],
) -> Eq[is_gone(drop(m.heap, b, keep)(s.inline)(0)), False]:
    match keep:
        case True:
            return there
        case False:
            return trans(
                cong(lambda c: is_gone(c), drop_other(m.heap, b, False, s.inline, 0, flip(b, s.inline, same))), there
            )


def closes(
    s: Setting, m: Memory, b: Nat, cap: Nat, queue: Queued[s, m, b, cap, Nil()], keep: Bool, same: Eq[b == s.inline, keep],
) -> Eq[
    bind(bind(Done(kept_block(m, b, keep), Tt()), lambda m: lambda end: bind(
        free(m, At(s.inline, 0)), lambda m: lambda _: Done(m, end)
    )), lambda m: lambda end: bind(free(m, At(s.desk, 0)), lambda m: lambda _: Done(m, end))),
    Done(closed(m, b, s.inline, s.desk, keep), Tt()),
]:
    match queue_placed(queue):
        case Place(_, _, _, _, _, _, apart_n, apart_b):
            return step(
                step(frees(kept_block(m, b, keep), s.inline, inline_there(s, m, b, keep, same, queue_base(s, m, b, cap, Nil(), queue))), Refl()),
                step(
                    frees(
                        Mem(cleared(drop(m.heap, b, keep), s.inline), m.globals, m.next), s.desk,
                        trans(
                            cong(lambda c: is_gone(c), otherwise(apart_n, drop_other(m.heap, b, keep, s.desk, 0, apart_b))),
                            cong(lambda c: is_gone(c), queue_items(queue)),
                        ),
                    ),
                    Refl(),
                ),
            )


# -- what the pass was asked to mark -----------------------------------------

def fixed(
    w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], before: Memory, left: Fn[Nat, Int],
    m: Memory,
) -> Setting:
    return Fixed(w, k, active, refs, every, before, left, m.next, suc(m.next))


def leaves_same(s: Setting, f: Fn[Nat, Flags]) -> Leaves(s, f, f):
    return lambda v: lambda e: Inl(e)


def reach_ends(
    k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], before: Memory, left: Fn[Nat, Int], f: Fn[Nat, Flags], x: Nat,
    out: Out[Unit], end: Out[Unit], e: Eq[out, end], r: Reached[k, active, refs, before, left, f, x, end],
) -> Reached[k, active, refs, before, left, f, x, out]:
    match r:
        case Reach(after, g, ended, scratch, frame, grown, leaves, sees):
            return Reach(after, g, trans(e, ended), scratch, frame, grown, leaves, sees)


def runs_body(fuel: Nat, w: World, m: Memory, o: Ptr, c: Nat, n: Nat, e0: Eq[m.heap(c)(0), Raw()], e8: Eq[
    m.heap(c)(8), Raw()
], e16: Eq[m.heap(c)(16), Raw()], e24: Eq[m.heap(c)(24), Raw()]) -> Eq[
    body(fuel, w, m, o, At(c, 0), At(n, 0)), sweep(fuel, w, set_up(m, c, n), o, At(c, 0), At(n, 0))
]:
    return step(stores_raw(m, c, 0, Link(At(n, 0)), e0), step(
        stores_raw(put(m, At(c, 0), 0, Link(At(n, 0))), c, 8, Count(nonneg(0)), e8), step(
            stores_raw(
                put(put(m, At(c, 0), 0, Link(At(n, 0))), At(c, 0), 8, Count(nonneg(0))), c, 16, Count(nonneg(64)), e16
            ),
            step(
                stores_raw(
                    put(put(put(
                        m, At(c, 0), 0, Link(At(n, 0))
                    ), At(c, 0), 8, Count(nonneg(0))), At(c, 0), 16, Count(nonneg(64))),
                    c, 24, Link(At(n, 0)), e24,
                ),
                Refl(),
            ),
        ),
    ))


def le_same(n: Nat) -> Eq[n <= n, True]:
    return linear()


def closed_painted(
    s: Setting, g: Fn[Nat, Flags], m: Memory, b: Nat, cap: Nat, index: Indexed[s.w, s.k], painted: Painted[s, g, m],
    queue: Queued[s, m, b, cap, Nil()],
) -> Painted[s, g, closed(m, b, s.inline, s.desk, b == s.inline)]:
    return painted_keep(
        s, g, m, closed(m, b, s.inline, s.desk, b == s.inline), index, painted,
        closed_low(s.k, m, b, s.inline, s.desk, b == s.inline, m.next, queue_placed(queue)), lambda _: Refl(), le_same(m.next),
    )


def arrays_reach(
    fuel: Nat, w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], before: Memory,
    left: Fn[Nat, Int], m: Memory, f: Fn[Nat, Flags], x: Nat,
    known: Known[fixed(w, k, active, refs, every, before, left, m)],
    painted: Painted[fixed(w, k, active, refs, every, before, left, m), paint(f, x), m],
    limit: Eq[k.limit <= m.next, True], clear: Clear(k, m), tx: Eq[k.tracked(x), True],
    enough: Eq[room(k, active, paint(f, x), every) < fuel, True],
) -> Reached[k, active, refs, before, left, f, x, arrays(fuel, w, m, At(x, 0))]:
    match known:
        case Knows(index, _, _, old):
            match swept(
                fuel, fixed(w, k, active, refs, every, before, left, m), set_up(two_blocks(m), m.next, suc(m.next)), f, x,
                suc(m.next), 64, known,
                painted_keep(
                    fixed(w, k, active, refs, every, before, left, m), paint(f, x), m, set_up(two_blocks(m), m.next, suc(m.next)),
                    index, painted, set_up_below(k, m, limit), lambda _: Refl(), two_more(m.next),
                ),
                first_queue(fixed(w, k, active, refs, every, before, left, m), m, Refl(), Refl(), limit, clear), tx, enough,
            ):
                case Sweep(last, g, b, cap, ended, painted9, queue, grown, leaves):
                    return Reach(
                        closed(last, b, suc(m.next), m.next, b == suc(m.next)), g,
                        trans(
                            cong(lambda out: ending(out, m.next, suc(m.next)), trans(
                                runs_body(
                                    fuel, w, two_blocks(m), At(x, 0), m.next, suc(m.next), desk_raw(m, 0, Refl()),
                                    desk_raw(m, 8, Refl()), desk_raw(m, 16, Refl()), desk_raw(m, 24, Refl()),
                                ),
                                ended,
                            )),
                            closes(
                                fixed(w, k, active, refs, every, before, left, m), last, b, cap, queue, b == suc(m.next), Refl()
                            ),
                        ),
                        paint_scratch(
                            fixed(w, k, active, refs, every, before, left, m), g,
                            closed(last, b, suc(m.next), m.next, b == suc(m.next)), index,
                            closed_painted(
                                fixed(w, k, active, refs, every, before, left, m), g, last, b, cap, index, painted9, queue
                            ),
                            closed_high(
                                fixed(w, k, active, refs, every, before, left, m), last, b, cap, b == suc(m.next), Refl(), queue
                            ),
                        ),
                        lambda y: lambda o: lambda apart: paint_frame(
                            fixed(w, k, active, refs, every, before, left, m), g,
                            closed(last, b, suc(m.next), m.next, b == suc(m.next)),
                            closed_painted(
                                fixed(w, k, active, refs, every, before, left, m), g, last, b, cap, index, painted9, queue
                            ),
                            closed_high(
                                fixed(w, k, active, refs, every, before, left, m), last, b, cap, b == suc(m.next), Refl(), queue
                            ),
                            old, y, o, apart,
                        ),
                        grown_twice(f, paint(f, x), g, lambda v: paint_grows(f, x, v), grown), leaves,
                        lambda _: seen_stays(paint(f, x)(x), g(x), grown(x), paint_sees(f, x, x, Refl())),
                    )


def stays(
    w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], before: Memory, left: Fn[Nat, Int], m: Memory,
    f: Fn[Nat, Flags], x: Nat, scratch: Scratched[k, active, f, m, left], frame: Frame(k, before, m),
    sees: Fn[Eq[covered(k, active, f, x), True], Eq[seen(f(x)), True]],
) -> Reached[k, active, refs, before, left, f, x, Done(m, Tt())]:
    return Reach(m, f, Refl(), scratch, frame, grown_same(f), lambda v: lambda e: Inl(e), sees)


def enters(
    fuel: Nat, w: World, m: Memory, x: Nat, node: Ptr, single: Eq[m.globals(1), State(no_flags())],
    tracked: Eq[w.node_of(At(x, 0)), node],
) -> Eq[pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0)), enter(fuel, w, m, At(x, 0), node)]:
    return step(
        reads_flags(m, Global(1), 0, no_flags(), single), cong(lambda p: enter(fuel, w, m, At(x, 0), p), tracked)
    )


def looks(
    fuel: Nat, w: World, k: Layout, active: Flags, m: Memory, f: Fn[Nat, Flags], left: Fn[Nat, Int], x: Nat,
    scratch: Scratched[k, active, f, m, left], tx: Eq[k.tracked(x), True], hit: Bool,
    inside: Eq[chosen(active, f(x)), hit],
) -> Eq[
    enter(fuel, w, m, At(x, 0), At(k.node(x), 0)), look_at(fuel, w, m, At(x, 0), At(k.node(x), 0), one_if(hit))
]:
    return step(
        trans(
            in_collection_result(w, m, k.node(x), 0, f(x), active, state_of(scratch, x, tx), subset_of(scratch)),
            cong(lambda h: Done(m, one_if(h)), inside),
        ),
        Refl(),
    )


def tests(
    fuel: Nat, w: World, k: Layout, active: Flags, m: Memory, f: Fn[Nat, Flags], left: Fn[Nat, Int], x: Nat,
    scratch: Scratched[k, active, f, m, left], tx: Eq[k.tracked(x), True], skip: Bool, e: Eq[seen(f(x)), skip],
) -> Eq[
    look_at(fuel, w, m, At(x, 0), At(k.node(x), 0), one_if(True)),
    after_look(fuel, w, m, At(x, 0), At(k.node(x), 0), skip),
]:
    return step(
        step(reads_flags(m, At(k.node(x), 0), 16, f(x), state_of(scratch, x, tx)), Refl()),
        cong(lambda b: after_look(fuel, w, m, At(x, 0), At(k.node(x), 0), b), e),
    )


def lights(
    fuel: Nat, w: World, k: Layout, active: Flags, m: Memory, f: Fn[Nat, Flags], left: Fn[Nat, Int], x: Nat,
    scratch: Scratched[k, active, f, m, left], tx: Eq[k.tracked(x), True],
) -> Eq[
    after_look(fuel, w, m, At(x, 0), At(k.node(x), 0), False),
    arrays(fuel, w, lit_node(m, k.node(x), f(x)), At(x, 0)),
]:
    return step(reads_flags(m, At(k.node(x), 0), 16, f(x), state_of(scratch, x, tx)), step(
        stores_state(
            m, At(k.node(x), 0), 16, f(x), flags_or(f(x), Bits(True, False, False, False, False, False, False)),
            state_of(scratch, x, tx),
        ),
        Refl(),
    ))


def less_room(a: Nat, b: Nat, fuel: Nat, p: Eq[suc(a) <= b, True], q: Eq[b < fuel, True]) -> Eq[a < fuel, True]:
    return linear(p, q)


def mark_reachable_marks(
    fuel: Nat, w: World, k: Layout, active: Flags, refs: Fn[Nat, List[Nat]], every: List[Nat], before: Memory,
    left: Fn[Nat, Int], m: Memory, f: Fn[Nat, Flags], x: Nat,
    known: Known[fixed(w, k, active, refs, every, before, left, m)], scratch: Scratched[k, active, f, m, left],
    frame: Frame(k, before, m), enough: Eq[room(k, active, f, every) < fuel, True],
) -> Reached[k, active, refs, before, left, f, x, pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0))]:
    """The source function marks ``x`` and everything it leads to, and leaves no other trace."""
    match known:
        case Knows(index, _, listed, _):
            match look(k.tracked(x)):
                case Inr(plain):
                    return reach_ends(
                        k, active, refs, before, left, f, x, pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0)), Done(m, Tt()),
                        trans(enters(fuel, w, m, x, Null(), single_of(scratch), missing(index, x, plain)), Refl()),
                        stays(
                            w, k, active, refs, before, left, m, f, x, scratch, frame, lambda e: absurd(true_is_false(
                                covered(k, active, f, x), e, not_covered(k, active, f, x, plain)
                            )),
                        ),
                    )
                case Inl(tx):
                    match look(chosen(active, f(x))):
                        case Inr(other):
                            return reach_ends(
                                k, active, refs, before, left, f, x, pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0)),
                                Done(m, Tt()),
                                trans(
                                    enters(fuel, w, m, x, At(k.node(x), 0), single_of(scratch), found(index, x, tx)),
                                    trans(looks(fuel, w, k, active, m, f, left, x, scratch, tx, False, other), Refl()),
                                ),
                                stays(
                                    w, k, active, refs, before, left, m, f, x, scratch, frame,
                                    lambda e: absurd(true_is_false(
                                        covered(k, active, f, x), e,
                                        is_covered(fixed(w, k, active, refs, every, before, left, m), f, x, tx, False, other),
                                    )),
                                ),
                            )
                        case Inl(inside):
                            match look(seen(f(x))):
                                case Inl(old):
                                    return reach_ends(
                                        k, active, refs, before, left, f, x,
                                        pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0)), Done(m, Tt()),
                                        trans(
                                            enters(fuel, w, m, x, At(k.node(x), 0), single_of(scratch), found(index, x, tx)),
                                            trans(
                                                looks(fuel, w, k, active, m, f, left, x, scratch, tx, True, inside),
                                                tests(fuel, w, k, active, m, f, left, x, scratch, tx, True, old),
                                            ),
                                        ),
                                        stays(w, k, active, refs, before, left, m, f, x, scratch, frame, lambda _: old),
                                    )
                                case Inr(new):
                                    return reach_ends(
                                        k, active, refs, before, left, f, x,
                                        pcc_gc_backend0_mark_reachable(fuel, w, m, At(x, 0)),
                                        arrays(fuel, w, lit_node(m, k.node(x), f(x)), At(x, 0)),
                                        trans(
                                            enters(fuel, w, m, x, At(k.node(x), 0), single_of(scratch), found(index, x, tx)),
                                            trans(
                                                looks(fuel, w, k, active, m, f, left, x, scratch, tx, True, inside),
                                                trans(
                                                    tests(fuel, w, k, active, m, f, left, x, scratch, tx, False, new),
                                                    lights(fuel, w, k, active, m, f, left, x, scratch, tx),
                                                ),
                                            ),
                                        ),
                                        arrays_reach(
                                            fuel, w, k, active, refs, every, before, left, lit_node(m, k.node(x), f(x)), f, x,
                                            known,
                                            painted_step(
                                                fixed(w, k, active, refs, every, before, left, m), f, m, x, index,
                                                scratch_paint(
                                                    fixed(w, k, active, refs, every, before, left, m), f, m, scratch, frame
                                                ),
                                                tx,
                                            ),
                                            limit_of(scratch),
                                            lambda b: lambda o: lambda new_: trans(
                                                lit_above(
                                                    fixed(w, k, active, refs, every, before, left, m), m, x, f(x), index, tx
                                                )(b)(o)(new_),
                                                clear_of(scratch)(b)(o)(new_),
                                            ),
                                            tx,
                                            less_room(
                                                room(k, active, paint(f, x), every), room(k, active, f, every), fuel,
                                                paint_uses_room(
                                                    k, active, f, x, every, listed(x)(tx),
                                                    is_covered(
                                                        fixed(w, k, active, refs, every, before, left, m), f, x, tx, True, inside
                                                    ),
                                                    new,
                                                ),
                                                enough,
                                            ),
                                        ),
                                    )
