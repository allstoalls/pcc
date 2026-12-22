"""The runtime's roots: the visit of every native frame, from the record it carves to the record it frees."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_marking import Known, Knows
from pcc.proof.collector_native import Held, NoRange, Ranges, held_word, visits_ranges
from pcc.proof.collector_passes import (
    Fresh, Pass, Passed, Stand, Stands, false_is_true, global_now, le_self, less_later, nobody, nothing_done, sees_either,
    word_now,
)
from pcc.proof.collector_progress import Grown, Settled, grown_same, grown_twice, room, room_shrinks, seen
from pcc.proof.collector_refinement import (
    Indexed, Index, Layout, branch, covered, differ, look, otherwise, reads_count, reads_ptr, scratch_word, step,
    stored, stores_count,
)
from pcc.proof.collector_roots import in_groups, many, none_left, plain_apart, work
from pcc.proof.collector_seeds import leaves_twice
from pcc.proof.collector_source import (
    pcc_gc_visit_native_root_frames, pcc_gc_visit_one_native_root_frame, pcc_gc_visit_one_native_root_frame_loop1,
)
from pcc.proof.collector_worklist import Paint, Painted, Setting, later, painted_keep
from pcc.proof.memory import (
    At, Cell, Count, Done, Fault, Flags, Global, Link, Mem, Memory, Null, Out, Ptr, Raw, World, bind, carved, cell, cleared, free,
    is_gone, put, store, visit_frames,
)
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, Inl, Inr, List, Maybe, Nil, Or, Refl, Tt, Unit, absurd, cong, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, suc


# -- a block that only the visit uses ----------------------------------------

def not_both(b: Nat, c: Nat, limit: Nat, low: Eq[b < limit, True], high: Eq[limit <= c, True], e: Eq[b, c]) -> Empty:
    return linear(low, high, e)


def below_other(b: Nat, c: Nat, limit: Nat, low: Eq[b < limit, True], high: Eq[limit <= c, True]) -> Eq[b == c, False]:
    return differ(b, c, lambda e: not_both(b, c, limit, low, high, e))


def not_over(b: Nat, c: Nat, n: Nat, high: Eq[n <= b, True], used: Eq[c < n, True], e: Eq[b, c]) -> Empty:
    return linear(high, used, e)


def over_other(b: Nat, c: Nat, n: Nat, high: Eq[n <= b, True], used: Eq[c < n, True]) -> Eq[b == c, False]:
    return differ(b, c, lambda e: not_over(b, c, n, high, used, e))


def Beside(c: Nat, m: Memory, after: Memory) -> Type:
    """Only block ``c`` changed."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[b == c, False], Eq[after.heap(b)(o), m.heap(b)(o)]]]]


def aside(
    s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, after: Memory, c: Nat, known: Known[s],
    stands: Stands[s, base, g, m], high: Eq[s.k.limit <= c, True], above: Eq[base.next <= c, True],
    used: Eq[c < after.next, True], same: Beside(c, m, after), names: Pi[Nat, lambda x: Eq[after.globals(x), m.globals(x)]],
    more: Eq[m.next <= after.next, True],
) -> Stands[s, base, g, after]:
    match stands, known:
        case (Stand(painted, old, fresh, more0, kept), Knows(index, _, _, _)):
            return Stand(
                painted_keep(
                    s, g, m, after, index, painted,
                    lambda b: lambda o: lambda e: same(b)(o)(below_other(b, c, s.k.limit, e, high)), names, more,
                ),
                old,
                lambda b: lambda o: lambda e: trans(
                    same(b)(o)(over_other(b, c, after.next, e, used)), fresh(b)(o)(later(m.next, after.next, b, more, e))
                ),
                later(base.next, m.next, after.next, more0, more),
                lambda b: lambda o: lambda e: lambda apart: trans(
                    same(b)(o)(below_other(b, c, base.next, e, above)), kept(b)(o)(e)(apart)
                ),
            )


def restart(s: Setting, base: Memory, f: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, f, m]) -> Stands[s, m, f, m]:
    match stands:
        case Stand(painted, _, fresh, _, _):
            return Stand(painted, fresh, fresh, le_self(m.next), lambda b: lambda o: lambda _: lambda _: Refl())


def rejoin(
    s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], g: Fn[Nat, Flags], after: Memory, stands: Stands[s, base, f, m],
    inner: Stands[s, m, g, after],
) -> Stands[s, base, g, after]:
    match stands, inner:
        case (Stand(_, old, _, more, kept), Stand(painted, _, fresh, more2, kept2)):
            return Stand(
                painted, old, fresh, later(base.next, m.next, after.next, more, more2),
                lambda b: lambda o: lambda e: lambda apart: trans(
                    kept2(b)(o)(less_later(b, base.next, m.next, e, more))(apart), kept(b)(o)(e)(apart)
                ),
            )


def elsewhere(at: Bool, here: Bool, new: Cell, old: Cell, e: Eq[here, False]) -> Eq[(new if here else old) if at else old, old]:
    match at:
        case True:
            return otherwise(e, Refl())
        case False:
            return Refl()


def not_a_block(k: Layout, w: World, index: Indexed[w, k], c: Nat, high: Eq[k.limit <= c, True]) -> Eq[k.is_node(c), False]:
    match look(k.is_node(c)), index:
        case (Inr(no), _):
            return no
        case (Inl(yes), Index(_, _, _, _, below)):
            return absurd(not_both(c, c, k.limit, below(c)(yes), high, Refl()))


# -- the record --------------------------------------------------------------

class Record[m: Memory, c: Nat, r: Int](Data):
    """Block ``c`` tells the visitor what to do, and holds its sum."""


@dataclass(frozen=True)
class Holding[m: Memory, c: Nat, r: Int](Record[m, c, r]):
    mode: Eq[m.heap(c)(0), Count(nonneg(6))]
    resolve: Eq[m.heap(c)(8), Count(nonneg(0))]
    total: Eq[m.heap(c)(16), Count(r)]
    used: Eq[c < m.next, True]


class Kept[s: Setting, base: Memory, f: Fn[Nat, Flags], aim: Fn[Nat, Bool], c: Nat, out: Out[Unit]](Data):
    """A pass that leaves the record in place."""


@dataclass(frozen=True)
class Keep[s: Setting, base: Memory, f: Fn[Nat, Flags], aim: Fn[Nat, Bool], c: Nat, out: Out[Unit]](
    Kept[s, base, f, aim, c, out]
):
    after: Memory
    r: Int
    g: Fn[Nat, Flags]
    ended: Eq[out, Done(after, Tt())]
    stands: Stands[s, base, g, after]
    grown: Grown(f, g)
    leaves: Pi[Nat, lambda v: Fn[
        Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Settled(s.k, s.active, s.refs, g, v)]
    ]]
    sees: Pi[Nat, lambda v: Fn[
        Eq[aim(v), True], Eq[covered(s.k, s.active, f, v), True], Eq[seen(g(v)), True]
    ]]
    record: Record[after, c, r]


# -- one frame ---------------------------------------------------------------

class StackFrame[k: Layout, m: Memory, p: Ptr, groups: List[List[Maybe[Nat]]]](Data):
    """A native frame and what the slots of its ranges name."""


@dataclass(frozen=True)
class EmptyFrame[k: Layout, m: Memory, a: Nat, d: Nat](StackFrame[k, m, At(a, d), Nil()]):
    table: Ptr
    outside: Eq[k.is_node(a), False]
    has_table: Eq[m.heap(a)(d + 8), Link(table)]
    has_size: Eq[m.heap(a)(d + 16), Count(nonneg(0))]


@dataclass(frozen=True)
class FullFrame[k: Layout, m: Memory, a: Nat, d: Nat, groups: List[List[Maybe[Nat]]]](StackFrame[k, m, At(a, d), groups]):
    b: Nat
    o: Nat
    outside: Eq[k.is_node(a), False]
    has_table: Eq[m.heap(a)(d + 8), Link(At(b, o))]
    has_size: Eq[m.heap(a)(d + 16), Count(nonneg(many(groups)))]
    table: Ranges[k, m, b, o, 0, groups]


def one_frame(fuel: Nat, w: World, m: Memory, p: Ptr, c: Nat) -> Out[Unit]:
    return pcc_gc_visit_one_native_root_frame(fuel, w, m, p, At(c, 0))


def walk(fuel: Nat, w: World, m: Memory, p: Ptr, table: Ptr) -> Out[Int]:
    return pcc_gc_visit_one_native_root_frame_loop1(fuel, w, m, p, nonneg(6), nonneg(0), table, nonneg(0), nonneg(0))


def itself_plus(n: Nat) -> Eq[n, 0 + n]:
    return linear()


def summed(m: Memory, c: Nat, r: Int) -> Memory:
    return put(m, At(c, 0), 16, Count(r))


def record_word(
    s: Setting, m: Memory, g: Fn[Nat, Flags], after: Memory, c: Nat, o: Nat, r: Int, index: Indexed[s.w, s.k],
    high: Eq[s.k.limit <= c, True], inner: Stands[s, m, g, after], word: Eq[m.heap(c)(o), Count(r)],
) -> Eq[after.heap(c)(o), Count(r)]:
    return word_now(
        s, m, g, after, inner, c, o, Count(r),
        plain_apart(s.k.is_node(c), scratch_word(o), not_a_block(s.k, s.w, index, c, high)), Refl(), word,
    )


def still_used(s: Setting, m: Memory, g: Fn[Nat, Flags], after: Memory, c: Nat, used: Eq[c < m.next, True], inner: Stands[
    s, m, g, after
]) -> Eq[c < after.next, True]:
    match inner:
        case Stand(_, _, _, more, _):
            return less_later(c, m.next, after.next, used, more)


def stores_over(m: Memory, c: Nat, old: Int, new: Int, e: Eq[m.heap(c)(16), Count(old)]) -> Eq[
    store(m, At(c, 0), 16, Count(new)), Done(summed(m, c, new), Tt())
]:
    return stores_count(m, At(c, 0), 16, old, new, e)


def holds_now(s: Setting, base: Memory, f: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, f, m]) -> Held(s, base, m):
    return lambda b: lambda o: lambda c: lambda apart: lambda some: lambda word: word_now(
        s, base, f, m, stands, b, o, c, apart, some, word
    )


def ends_frame(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], c: Nat, r: Int, a: Nat, d: Nat, table: Ptr,
    aim: Fn[Nat, Bool], outside: Eq[s.k.is_node(a), False], has_table: Eq[base.heap(a)(d + 8), Link(table)],
    high: Eq[s.k.limit <= c, True], above: Eq[base.next <= c, True], record: Record[m, c, r], known: Known[s],
    stands: Stands[s, base, f, m], p: Passed[s, m, f, aim, Int, walk(fuel, s.w, m, At(a, d), table)],
) -> Kept[s, base, f, aim, c, one_frame(fuel, s.w, m, At(a, d), c)]:
    match p, record, known:
        case (Pass(after, x, g, ended, inner, grown, leaves, sees), Holding(mode, resolve, total, used), Knows(index, _, _, _)):
            return Keep(
                summed(after, c, r + x), r + x, g,
                step(reads_count(m, At(c, 0), 0, nonneg(6), mode), step(
                    reads_count(m, At(c, 0), 8, nonneg(0), resolve), step(
                        reads_ptr(m, At(a, d), 8, table, word_now(
                            s, base, f, m, stands, a, d + 8, Link(table), plain_apart(s.k.is_node(a), scratch_word(d + 8), outside),
                            Refl(), has_table,
                        )),
                        step(ended, step(
                            reads_count(after, At(c, 0), 16, r, record_word(s, m, g, after, c, 16, r, index, high, inner, total)),
                            step(
                                stores_over(
                                    after, c, r, r + x, record_word(s, m, g, after, c, 16, r, index, high, inner, total)
                                ),
                                Refl(),
                            ),
                        )),
                    ),
                )),
                aside(
                    s, base, g, after, summed(after, c, r + x), c, known, rejoin(s, base, m, f, g, after, stands, inner),
                    high, above, still_used(s, m, g, after, c, used, inner),
                    lambda b: lambda o: lambda e: elsewhere(o == 16, b == c, Count(r + x), after.heap(b)(o), e),
                    lambda x: Refl(), le_self(after.next),
                ),
                grown, leaves, sees,
                Holding(
                    record_word(s, m, g, after, c, 0, nonneg(6), index, high, inner, mode),
                    record_word(s, m, g, after, c, 8, nonneg(0), index, high, inner, resolve),
                    branch(nat_eq_refl(c), Refl()), still_used(s, m, g, after, c, used, inner),
                ),
            )


def walks_nothing(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], a: Nat, d: Nat, table: Ptr,
    outside: Eq[s.k.is_node(a), False], has_size: Eq[base.heap(a)(d + 16), Count(nonneg(0))], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + 0 < fuel, True],
) -> Passed[s, m, f, lambda v: nobody(v), Int, walk(fuel, s.w, m, At(a, d), table)]:
    match fuel:
        case 0:
            return absurd(none_left(room(s.k, s.active, f, s.every) + 0, enough))
        case _:
            return nothing_done(
                s, m, f, m, nonneg(0), walk(fuel, s.w, m, At(a, d), table),
                step(
                    reads_count(m, At(a, d), 16, nonneg(0), word_now(
                        s, base, f, m, stands, a, d + 16, Count(nonneg(0)),
                        plain_apart(s.k.is_node(a), scratch_word(d + 16), outside), Refl(), has_size,
                    )),
                    Refl(),
                ),
                restart(s, base, f, m, stands),
            )


def visits_frame(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], c: Nat, r: Int, p: Ptr, groups: List[List[Maybe[Nat]]],
    frame: StackFrame[s.k, base, p, groups], high: Eq[s.k.limit <= c, True], above: Eq[base.next <= c, True],
    record: Record[m, c, r], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + work(groups) < fuel, True],
) -> Kept[s, base, f, lambda v: in_groups(v, groups), c, one_frame(fuel, s.w, m, p, c)]:
    match p, groups, frame:
        case (At(a, d), Nil(), EmptyFrame(table, outside, has_table, has_size)):
            return ends_frame(
                fuel, s, base, m, f, c, r, a, d, table, lambda v: in_groups(v, groups), outside, has_table, high, above, record,
                known, stands,
                walks_nothing(fuel, s, base, m, f, a, d, table, outside, has_size, stands, enough),
            )
        case (At(a, d), _, FullFrame(b, o, outside, has_table, has_size, table)):
            return ends_frame(
                fuel, s, base, m, f, c, r, a, d, At(b, o), lambda v: in_groups(v, groups), outside, has_table, high, above, record,
                known, stands,
                visits_ranges(
                    fuel, s, base, m, holds_now(s, base, f, m, stands), m, f, a, d, b, o, 0, many(groups), nonneg(0), groups,
                    outside, has_size, table, itself_plus(many(groups)), known, restart(s, base, f, m, stands), enough,
                ),
            )


# -- every frame -------------------------------------------------------------

def in_frames(v: Nat, stack: List[List[List[Maybe[Nat]]]]) -> Bool:
    match stack:
        case Nil():
            return False
        case Cons(first, rest):
            return in_groups(v, first) or in_frames(v, rest)


def labor(stack: List[List[List[Maybe[Nat]]]]) -> Nat:
    """A bound for the steps of a visit to every frame."""
    match stack:
        case Nil():
            return 0
        case Cons(first, rest):
            return work(first) + labor(rest)


class StackFrames[k: Layout, m: Memory, frames: List[Ptr], stack: List[List[List[Maybe[Nat]]]]](Data):
    """The native frames of all threads."""


@dataclass(frozen=True)
class NoStack[k: Layout, m: Memory](StackFrames[k, m, Nil(), Nil()]):
    pass


@dataclass(frozen=True)
class OnStack[
    k: Layout, m: Memory, p: Ptr, frames: List[Ptr], groups: List[List[Maybe[Nat]]], stack: List[List[List[Maybe[Nat]]]]
](StackFrames[k, m, Cons(p, frames), Cons(groups, stack)]):
    frame: StackFrame[k, m, p, groups]
    more: StackFrames[k, m, frames, stack]


def first_labor(r: Nat, a: Nat, b: Nat, fuel: Nat, e: Eq[r + (a + b) < fuel, True]) -> Eq[r + a < fuel, True]:
    return linear(e)


def rest_labor(q: Nat, r: Nat, a: Nat, b: Nat, fuel: Nat, p: Eq[q <= r, True], e: Eq[r + (a + b) < fuel, True]) -> Eq[
    q + b < fuel, True
]:
    return linear(p, e)


def each_frame(fuel: Nat, w: World, c: Nat) -> Fn[Memory, Ptr, Out[Unit]]:
    return lambda m: lambda frame: pcc_gc_visit_one_native_root_frame(fuel, w, m, frame, At(c, 0))


def visits_frames(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], c: Nat, r: Int, frames: List[Ptr],
    stack: List[List[List[Maybe[Nat]]]], all_: StackFrames[s.k, base, frames, stack], high: Eq[s.k.limit <= c, True],
    above: Eq[base.next <= c, True], record: Record[m, c, r], known: Known[s], stands: Stands[s, base, f, m],
    enough: Eq[room(s.k, s.active, f, s.every) + labor(stack) < fuel, True],
) -> Kept[s, base, f, lambda v: in_frames(v, stack), c, visit_frames(each_frame(fuel, s.w, c), m, frames)]:
    match frames, stack, all_:
        case (Nil(), Nil(), NoStack()):
            return Keep(
                m, r, f, Refl(), stands, grown_same(f), lambda v: lambda e: Inl(e),
                lambda v: lambda e: lambda _: absurd(false_is_true(e)), record,
            )
        case (Cons(p, others), Cons(groups, rest), OnStack(frame, more)):
            match visits_frame(
                fuel, s, base, m, f, c, r, p, groups, frame, high, above, record, known, stands,
                first_labor(room(s.k, s.active, f, s.every), work(groups), labor(rest), fuel, enough),
            ):
                case Keep(middle, r1, g, ended, stands1, grown, leaves, sees, record1):
                    match visits_frames(
                        fuel, s, base, middle, g, c, r1, others, rest, more, high, above, record1, known, stands1,
                        rest_labor(
                            room(s.k, s.active, g, s.every), room(s.k, s.active, f, s.every), work(groups), labor(rest), fuel,
                            room_shrinks(s.k, s.active, f, g, grown, s.every), enough,
                        ),
                    ):
                        case Keep(after, r2, h, ended2, stands2, grown2, leaves2, sees2, record2):
                            return Keep(
                                after, r2, h, step(ended, ended2), stands2, grown_twice(f, g, h, grown, grown2),
                                lambda v: lambda e: leaves_twice(
                                    s.k, s.active, s.refs, f, g, h, v, grown2, leaves(v), leaves2(v)(e)
                                ),
                                lambda v: lambda e: lambda cover: sees_either(
                                    s, f, g, h, in_groups(v, groups), in_frames(v, rest), v, grown, grown2, e, cover, sees(v),
                                    sees2(v),
                                ),
                                record2,
                            )


# -- from the record's start to its end --------------------------------------

def fills(m: Memory, p: Ptr, o: Nat, new: Cell, e: Eq[cell(m, p, o), Raw()]) -> Eq[store(m, p, o, new), Done(put(m, p, o, new), Tt())]:
    return cong(lambda c: stored(m, p, o, new, c), e)


def bare(m: Memory) -> Memory:
    """``m`` with an unwritten record."""
    return Mem(carved(m.heap, m.next, 24), m.globals, suc(m.next))


def with_mode(m: Memory) -> Memory:
    return put(bare(m), At(m.next, 0), 0, Count(nonneg(6)))


def with_resolve(m: Memory) -> Memory:
    return put(with_mode(m), At(m.next, 0), 8, Count(nonneg(0)))


def recorded(m: Memory) -> Memory:
    return put(with_resolve(m), At(m.next, 0), 16, Count(nonneg(0)))


def ended_record(m: Memory, c: Nat) -> Memory:
    return Mem(cleared(m.heap, c), m.globals, m.next)


def freed(m: Memory, c: Nat, first: Cell) -> Out[Unit]:
    return Fault() if is_gone(first) else Done(ended_record(m, c), Tt())


def frees(m: Memory, c: Nat, n: Int, e: Eq[m.heap(c)(0), Count(n)]) -> Eq[free(m, At(c, 0)), Done(ended_record(m, c), Tt())]:
    return cong(lambda x: freed(m, c, x), e)


def stopped_here(b: Bool, e: Eq[b, True]) -> Eq[(nonneg(1) if b else nonneg(0)) == nonneg(0), False]:
    match e:
        case Refl():
            return Refl()


def below_next(n: Nat) -> Eq[n < suc(n), True]:
    return linear()


def one_up(n: Nat) -> Eq[n <= suc(n), True]:
    return linear()


def record_starts(m: Memory, b: Nat, o: Nat, e: Eq[b == m.next, False]) -> Eq[recorded(m).heap(b)(o), m.heap(b)(o)]:
    return trans(
        elsewhere(o == 16, b == m.next, Count(nonneg(0)), with_resolve(m).heap(b)(o), e),
        trans(
            elsewhere(o == 8, b == m.next, Count(nonneg(0)), with_mode(m).heap(b)(o), e),
            trans(elsewhere(o == 0, b == m.next, Count(nonneg(6)), bare(m).heap(b)(o), e), otherwise(e, Refl())),
        ),
    )


def bounds(s: Setting, base: Memory, f: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, f, m]) -> And[
    Eq[s.k.limit <= m.next, True], Eq[base.next <= m.next, True]
]:
    match stands:
        case Stand(Paint(_, _, _, _, limit, _, _), _, _, more, _):
            return Both(limit, more)


def visits_native(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], stack: List[List[List[Maybe[Nat]]]], number: Int,
    all_: StackFrames[s.k, base, s.w.frames, stack], stopped: Eq[s.w.stopped, True], oldify: Eq[s.k.words(4), Count(number)],
    known: Known[s], stands: Stands[s, base, f, m], enough: Eq[room(s.k, s.active, f, s.every) + labor(stack) < fuel, True],
) -> Passed[
    s, base, f, lambda v: in_frames(v, stack), Int, pcc_gc_visit_native_root_frames(fuel, s.w, m, nonneg(6), nonneg(0))
]:
    match bounds(s, base, f, m, stands):
        case Both(high, above):
            match visits_frames(
                fuel, s, base, recorded(m), f, m.next, nonneg(0), s.w.frames, stack, all_, high, above,
                Holding(
                    branch(nat_eq_refl(m.next), Refl()), branch(nat_eq_refl(m.next), Refl()),
                    branch(nat_eq_refl(m.next), Refl()), below_next(m.next),
                ),
                known,
                aside(
                    s, base, f, m, recorded(m), m.next, known, stands, high, above, below_next(m.next),
                    lambda b: lambda o: lambda e: record_starts(m, b, o, e), lambda x: Refl(), one_up(m.next),
                ),
                enough,
            ):
                case Keep(after, r, g, ended, stands2, grown, leaves, sees, Holding(mode, resolve, total, used)):
                    return Pass(
                        ended_record(after, m.next), r, g,
                        otherwise(stopped_here(s.w.stopped, stopped), step(
                            reads_count(m, Global(4), 0, number, global_now(s, base, f, m, stands, 4, Count(number), oldify)),
                            step(
                                step(
                                    fills(bare(m), At(m.next, 0), 0, Count(nonneg(6)), branch(nat_eq_refl(m.next), Refl())),
                                    step(
                                        fills(
                                            with_mode(m), At(m.next, 0), 8, Count(nonneg(0)), branch(nat_eq_refl(m.next), Refl())
                                        ),
                                        step(
                                            fills(
                                                with_resolve(m), At(m.next, 0), 16, Count(nonneg(0)),
                                                branch(nat_eq_refl(m.next), Refl()),
                                            ),
                                            step(ended, step(reads_count(after, At(m.next, 0), 16, r, total), Refl())),
                                        ),
                                    ),
                                ),
                                step(frees(after, m.next, nonneg(6), mode), Refl()),
                            ),
                        )),
                        aside(
                            s, base, g, after, ended_record(after, m.next), m.next, known, stands2, high, above, used,
                            lambda b: lambda o: lambda e: otherwise(e, Refl()), lambda x: Refl(), le_self(after.next),
                        ),
                        grown, leaves, sees,
                    )
