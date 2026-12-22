"""Marking passes in a row: each keeps what the next one needs."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.collection import or_cases
from pcc.proof.collector_marking import Known, Knows, slot_word
from pcc.proof.collector_progress import (
    Grown, Settled, covered_stays, grown_same, grown_twice, one, open_, room, room_shrinks, seen, seen_stays,
)
from pcc.proof.collector_reach import Reach, fixed, mark_reachable_marks
from pcc.proof.collector_refinement import (
    Index, Indexed, Layout, Nodes, NoSlots, Plain, Reads, Scratch, Strong, Weak, branch, covered, look, scratch_word, step,
    true_is_false,
)
from pcc.proof.collector_seeds import leaves_twice
from pcc.proof.collector_source import pcc_gc_backend0_mark_reachable
from pcc.proof.collector_worklist import Paint, Painted, Setting, later
from pcc.proof.memory import At, Cell, Done, Field, Flags, Gone, Memory, Out, Ptr, Slot, bind, is_gone, is_null, is_tagged
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, linear, suc


# -- what holds between two passes -------------------------------------------

def Fresh(m: Memory) -> Type:
    """No storage from the next block on."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[m.next <= b, True], Eq[m.heap(b)(o), Gone()]]]]


class Stands[s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory](Data):
    """The nodes have the flags ``g``, and ``base`` differs from ``m`` in scratch words only."""


@dataclass(frozen=True)
class Stand[s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory](Stands[s, base, g, m]):
    painted: Painted[s, g, m]
    old: Fresh(base)
    fresh: Fresh(m)
    more: Eq[base.next <= m.next, True]
    kept: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[b < base.next, True], Eq[s.k.is_node(b) and scratch_word(o), False], Eq[m.heap(b)(o), base.heap(b)(o)],
    ]]]


class Passed[s: Setting, base: Memory, f: Fn[Nat, Flags], aim: Fn[Nat, Bool], A: Type, out: Out[A]](Data):
    """``out`` is a normal end; whatever the verdict covers in ``aim`` is marked, and new marks are closed."""


@dataclass(frozen=True)
class Pass[s: Setting, base: Memory, f: Fn[Nat, Flags], aim: Fn[Nat, Bool], A: Type, out: Out[A]](
    Passed[s, base, f, aim, A, out]
):
    after: Memory
    value: A
    g: Fn[Nat, Flags]
    ended: Eq[out, Done(after, value)]
    stands: Stands[s, base, g, after]
    grown: Grown(f, g)
    leaves: Pi[Nat, lambda v: Fn[
        Eq[seen(g(v)), True], Or[Eq[seen(f(v)), True], Settled(s.k, s.active, s.refs, g, v)]
    ]]
    sees: Pi[Nat, lambda v: Fn[
        Eq[aim(v), True], Eq[covered(s.k, s.active, f, v), True], Eq[seen(g(v)), True]
    ]]


def nobody(v: Nat) -> Bool:
    return False


def false_is_true(e: Eq[False, True]) -> Empty:
    return true_is_false(False, e, Refl())


def nothing_done[A: Type](
    s: Setting, base: Memory, f: Fn[Nat, Flags], m: Memory, x: A, out: Out[A], e: Eq[out, Done(m, x)], stands: Stands[s, base, f, m]
) -> Passed[s, base, f, lambda v: nobody(v), A, out]:
    return Pass(
        m, x, f, e, stands, grown_same(f), lambda v: lambda e: Inl(e),
        lambda v: lambda e: lambda _: absurd(false_is_true(e)),
    )


def ends_as[A: Type](
    s: Setting, base: Memory, f: Fn[Nat, Flags], aim: Fn[Nat, Bool], out: Out[A], end: Out[A], e: Eq[out, end],
    p: Passed[s, base, f, aim, A, end],
) -> Passed[s, base, f, aim, A, out]:
    match p:
        case Pass(after, x, g, ended, stands, grown, leaves, sees):
            return Pass(after, x, g, trans(e, ended), stands, grown, leaves, sees)


def aims[A: Type](
    s: Setting, base: Memory, f: Fn[Nat, Flags], aim: Fn[Nat, Bool], wider: Fn[Nat, Bool], out: Out[A],
    inside: Pi[Nat, lambda v: Fn[Eq[aim(v), True], Eq[wider(v), True]]], p: Passed[s, base, f, wider, A, out],
) -> Passed[s, base, f, aim, A, out]:
    match p:
        case Pass(after, x, g, ended, stands, grown, leaves, sees):
            return Pass(after, x, g, ended, stands, grown, leaves, lambda v: lambda e: sees(v)(inside(v)(e)))


def sees_either(
    s: Setting, f: Fn[Nat, Flags], g: Fn[Nat, Flags], h: Fn[Nat, Flags], a: Bool, b: Bool, v: Nat, grown: Grown(f, g),
    grown2: Grown(g, h), e: Eq[a or b, True], cover: Eq[covered(s.k, s.active, f, v), True],
    first: Fn[Eq[a, True], Eq[covered(s.k, s.active, f, v), True], Eq[seen(g(v)), True]],
    second: Fn[Eq[b, True], Eq[covered(s.k, s.active, g, v), True], Eq[seen(h(v)), True]],
) -> Eq[seen(h(v)), True]:
    match or_cases(a, b, e):
        case Inl(p):
            return seen_stays(g(v), h(v), grown2(v), first(p)(cover))
        case Inr(p):
            return second(p)(trans(covered_stays(s.k, s.active, f, g, grown, v), cover))


def and_then[A: Type, B: Type](
    s: Setting, base: Memory, f: Fn[Nat, Flags], first_aim: Fn[Nat, Bool], next_aim: Fn[Nat, Bool], first: Out[A],
    then: Fn[Memory, A, Out[B]], p: Passed[s, base, f, first_aim, A, first],
    go: Pi[Memory, lambda m: Pi[A, lambda x: Pi[Fn[Nat, Flags], lambda g: Fn[
        Stands[s, base, g, m], Eq[room(s.k, s.active, g, s.every) <= room(s.k, s.active, f, s.every), True],
        Passed[s, base, g, next_aim, B, then(m)(x)],
    ]]]],
) -> Passed[s, base, f, lambda v: first_aim(v) or next_aim(v), B, bind(first, then)]:
    match p:
        case Pass(middle, x, g, ended, stands, grown, leaves, sees):
            match go(middle)(x)(g)(stands)(room_shrinks(s.k, s.active, f, g, grown, s.every)):
                case Pass(after, y, h, ended2, stands2, grown2, leaves2, sees2):
                    return Pass(
                        after, y, h, step(ended, ended2), stands2, grown_twice(f, g, h, grown, grown2),
                        lambda v: lambda e: leaves_twice(
                            s.k, s.active, s.refs, f, g, h, v, grown2, leaves(v), leaves2(v)(e)
                        ),
                        lambda v: lambda e: lambda cover: sees_either(
                            s, f, g, h, first_aim(v), next_aim(v), v, grown, grown2, e, cover, sees(v), sees2(v)
                        ),
                    )


# -- words that no pass writes -----------------------------------------------

def not_free(n: Nat, b: Nat, e: Eq[b < n, False]) -> Eq[n <= b, True]:
    return linear(e)


def gone_there(c: Cell, some: Eq[is_gone(c), False], e: Eq[c, Gone()]) -> Empty:
    return true_is_false(is_gone(c), cong(lambda c: is_gone(c), e), some)


def in_use(m: Memory, fresh: Fresh(m), b: Nat, o: Nat, some: Eq[is_gone(m.heap(b)(o)), False]) -> Eq[b < m.next, True]:
    match look(b < m.next):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(gone_there(m.heap(b)(o), some, fresh(b)(o)(not_free(m.next, b, no))))


def word_now(
    s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, g, m], b: Nat, o: Nat, c: Cell,
    apart: Eq[s.k.is_node(b) and scratch_word(o), False], some: Eq[is_gone(c), False], word: Eq[base.heap(b)(o), c],
) -> Eq[m.heap(b)(o), c]:
    """A word of ``base`` that is no scratch word is still there."""
    match stands:
        case Stand(_, old, _, _, kept):
            return trans(
                kept(b)(o)(in_use(base, old, b, o, trans(cong(lambda c: is_gone(c), word), some)))(apart), word
            )


def global_now(
    s: Setting, base: Memory, g: Fn[Nat, Flags], m: Memory, stands: Stands[s, base, g, m], x: Nat, c: Cell,
    word: Eq[s.k.words(x), c],
) -> Eq[m.globals(x), c]:
    match stands:
        case Stand(Paint(_, _, _, _, _, _, words), _, _, _, _):
            return trans(words(x), word)


# -- one object --------------------------------------------------------------

def high(k: Layout, n: Nat) -> Layout:
    """The same nodes, with everything below ``n`` in use."""
    return Nodes(k.tracked, k.node, k.is_node, n, k.words)


def room_high(k: Layout, n: Nat, active: Flags, f: Fn[Nat, Flags], every: List[Nat]) -> Eq[
    room(high(k, n), active, f, every), room(k, active, f, every)
]:
    match every:
        case Nil():
            return Refl()
        case Cons(v, rest):
            return cong(
                lambda r: one(open_(k, active, f, v)) + r, room_high(k, n, active, f, rest)
            )


def reads_now(
    s: Setting, f: Fn[Nat, Flags], m: Memory, slots: List[Slot], refs: List[Nat], known: Known[s], painted: Painted[s, f, m],
    reads: Reads[s.k, s.before, slots, refs],
) -> Reads[high(s.k, m.next), m, slots, refs]:
    match slots, refs, reads:
        case (Nil(), Nil(), NoSlots()):
            return NoSlots()
        case (Cons(Field(place, role), rest), _, Weak(weak, more)):
            return Weak(weak, reads_now(s, f, m, rest, refs, known, painted, more))
        case (Cons(Field(At(b, o), role), rest), _, Plain(q, strong, apart, word, plain, more)):
            return Plain(
                q, strong, apart, slot_word(s, f, m, painted, known, b, o, q, apart, word), plain,
                reads_now(s, f, m, rest, refs, known, painted, more),
            )
        case (Cons(Field(At(b, o), role), rest), Cons(child, below), Strong(strong, apart, word, more)):
            return Strong(
                strong, apart, slot_word(s, f, m, painted, known, b, o, At(child, 0), apart, word),
                reads_now(s, f, m, rest, below, known, painted, more),
            )


def less_later(b: Nat, a: Nat, n: Nat, p: Eq[b < a, True], q: Eq[a <= n, True]) -> Eq[b < n, True]:
    return linear(p, q)


def index_now(s: Setting, n: Nat, index: Indexed[s.w, s.k], more: Eq[s.k.limit <= n, True]) -> Indexed[s.w, high(s.k, n)]:
    match index:
        case Index(find, miss, marked, alone, below):
            return Index(find, miss, marked, alone, lambda b: lambda e: less_later(b, s.k.limit, n, below(b)(e), more))


def same_seen(x: Nat, v: Nat, h: Fn[Nat, Flags], e: Eq[v == x, True], p: Eq[seen(h(x)), True]) -> Eq[seen(h(v)), True]:
    return subst(lambda u: Eq[seen(h(u)), True], sym(nat_eq_true(v, x, e)), p)


def same_cover(s: Setting, x: Nat, v: Nat, f: Fn[Nat, Flags], e: Eq[v == x, True], p: Eq[
    covered(s.k, s.active, f, v), True
]) -> Eq[covered(s.k, s.active, f, x), True]:
    return subst(lambda u: Eq[covered(s.k, s.active, f, u), True], nat_eq_true(v, x, e), p)


def le_self(n: Nat) -> Eq[n <= n, True]:
    return linear()


def marks_object(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], x: Nat, known: Known[s],
    stands: Stands[s, base, f, m], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True],
) -> Passed[s, base, f, lambda v: v == x, Unit, pcc_gc_backend0_mark_reachable(fuel, s.w, m, At(x, 0))]:
    match stands, known:
        case (
            Stand(Paint(counts, states, subset, single, limit, low, words), old, fresh, more, kept),
            Knows(index, reads, members, clear),
        ):
            match mark_reachable_marks(
                fuel, s.w, high(s.k, m.next), s.active, s.refs, s.every, m, s.left, m, f, x,
                Knows(
                    index_now(s, m.next, index, limit),
                    lambda v: lambda t: reads_now(
                        s, f, m, s.w.slots_of(At(v, 0)), s.refs(v), Knows(index, reads, members, clear),
                        Paint(counts, states, subset, single, limit, low, words), reads(v)(t),
                    ),
                    members, fresh,
                ),
                Scratch(counts, states, subset, single, le_self(m.next), fresh, words),
                lambda b: lambda o: lambda _: Refl(),
                subst(lambda r: Eq[r < fuel, True], sym(room_high(s.k, m.next, s.active, f, s.every)), enough),
            ):
                case Reach(after, g, ended, Scratch(counts2, states2, subset2, single2, limit2, clear2, words2), frame, grown, leaves, sees):
                    return Pass(
                        after, Tt(), g, ended,
                        Stand(
                            Paint(
                                counts2, states2, subset2, single2, later(s.k.limit, m.next, after.next, limit, limit2),
                                lambda b: lambda o: lambda e: lambda apart: trans(frame(b)(o)(apart), low(b)(o)(e)(apart)), words2,
                            ),
                            old, lambda b: lambda o: lambda e: clear2(b)(o)(later(m.next, after.next, b, limit2, e)),
                            later(base.next, m.next, after.next, more, limit2),
                            lambda b: lambda o: lambda e: lambda apart: trans(frame(b)(o)(apart), kept(b)(o)(e)(apart)),
                        ),
                        grown, leaves,
                        lambda v: lambda e: lambda cover: same_seen(x, v, g, e, sees(same_cover(s, x, v, f, e, cover))),
                    )


def marks_nothing(
    fuel: Nat, s: Setting, base: Memory, m: Memory, f: Fn[Nat, Flags], p: Ptr, stands: Stands[s, base, f, m],
    plain: Eq[is_null(p) or is_tagged(p), True],
) -> Passed[s, base, f, lambda v: nobody(v), Unit, pcc_gc_backend0_mark_reachable(fuel, s.w, m, p)]:
    return nothing_done(s, base, f, m, Tt(), pcc_gc_backend0_mark_reachable(fuel, s.w, m, p), branch(plain, Refl()), stands)
