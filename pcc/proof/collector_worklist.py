"""The marking pass's queue in memory, and what each operation on it changes."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true, zero_add
from pcc.proof.collector_batch import choose_cell, pick_state, poked_elsewhere, same_node
from pcc.proof.collector_progress import lit, paint, size
from pcc.proof.collector_refinement import (
    Clear, Indexed, Layout, apart_from, branch, differ, look, missed, no_flags, node_low, or_right, otherwise,
    scratch_word,
)
from pcc.proof.memory import (
    At, Cell, Count, Done, Fault, Flags, Gone, Link, Mem, Memory, Out, Raw, State, World, Zero, carve, carved, cleared,
    copied, copy_words, free, is_gone, present, put, same_kind, same_ptr, store,
)
from pcc.proof.prelude import (
    And, Both, Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


class Setting(Data):
    """What stays the same during one marking pass."""


@dataclass(frozen=True)
class Fixed(Setting):
    """``desk`` and ``inline`` are the blocks of the two local arrays."""
    w: World
    k: Layout
    active: Flags
    refs: Fn[Nat, List[Nat]]
    every: List[Nat]
    before: Memory
    left: Fn[Nat, Int]
    desk: Nat
    inline: Nat


# -- nodes -------------------------------------------------------------------

class Painted[s: Setting, g: Fn[Nat, Flags], m: Memory](Data):
    """The storage from before the pass: the nodes have the flags ``g`` and nothing else differs."""


@dataclass(frozen=True)
class Paint[s: Setting, g: Fn[Nat, Flags], m: Memory](Painted[s, g, m]):
    counts: Pi[Nat, lambda v: Fn[Eq[s.k.tracked(v), True], Eq[m.heap(s.k.node(v))(8), Count(s.left(v))]]]
    states: Pi[Nat, lambda v: Fn[Eq[s.k.tracked(v), True], Eq[m.heap(s.k.node(v))(16), State(g(v))]]]
    subset: Eq[m.globals(0), State(s.active)]
    single: Eq[m.globals(1), State(no_flags())]
    limit: Eq[s.k.limit <= m.next, True]
    low: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[b < s.k.limit, True], Eq[s.k.is_node(b) and scratch_word(o), False],
        Eq[m.heap(b)(o), s.before.heap(b)(o)],
    ]]]
    words: Pi[Nat, lambda x: Eq[m.globals(x), s.k.words(x)]]


def Below(limit: Nat, m: Memory, after: Memory) -> Type:
    """The old storage is as it was."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[b < limit, True], Eq[after.heap(b)(o), m.heap(b)(o)]]]]


def later(limit: Nat, a: Nat, b: Nat, p: Eq[limit <= a, True], q: Eq[a <= b, True]) -> Eq[limit <= b, True]:
    return linear(p, q)


def painted_keep(
    s: Setting, g: Fn[Nat, Flags], m: Memory, after: Memory, index: Indexed[s.w, s.k], painted: Painted[s, g, m],
    same: Below(s.k.limit, m, after), names: Pi[Nat, lambda x: Eq[after.globals(x), m.globals(x)]], more: Eq[m.next <= after.next, True],
) -> Painted[s, g, after]:
    match painted:
        case Paint(counts, states, subset, single, limit, low, words):
            return Paint(
                lambda v: lambda t: trans(same(s.k.node(v))(8)(node_low(s.k, index, v, t)), counts(v)(t)),
                lambda v: lambda t: trans(same(s.k.node(v))(16)(node_low(s.k, index, v, t)), states(v)(t)),
                trans(names(0), subset), trans(names(1), single),
                later(s.k.limit, m.next, after.next, limit, more),
                lambda b: lambda o: lambda old: lambda apart: trans(same(b)(o)(old), low(b)(o)(old)(apart)),
                lambda x: trans(names(x), words(x)),
            )


def lit_node(m: Memory, node: Nat, f: Flags) -> Memory:
    return put(m, At(node, 0), 16, State(lit(f)))


def painted_step(
    s: Setting, g: Fn[Nat, Flags], m: Memory, u: Nat, index: Indexed[s.w, s.k], painted: Painted[s, g, m],
    tu: Eq[s.k.tracked(u), True],
) -> Painted[s, paint(g, u), lit_node(m, s.k.node(u), g(u))]:
    match painted:
        case Paint(counts, states, subset, single, limit, low, words):
            return Paint(
                counts,
                lambda v: lambda t: trans(
                    choose_cell(
                        s.k.node(v) == s.k.node(u), v == u, State(lit(g(u))), m.heap(s.k.node(v))(16),
                        same_node(s.w, s.k, u, v, index, tu, t),
                    ),
                    pick_state(v == u, lit(g(u)), g(v), m.heap(s.k.node(v))(16), states(v)(t)),
                ),
                subset, single, limit,
                lambda b: lambda o: lambda old: lambda apart: trans(
                    poked_elsewhere(
                        s.w, s.k, u, b, o, State(lit(g(u))), m.heap(b)(o), index, tu, apart, o == 16,
                        lambda yes: or_right(o == 8, o == 16, yes),
                    ),
                    low(b)(o)(old)(apart),
                ),
                words,
            )


# -- cells -------------------------------------------------------------------

def usable(c: Cell) -> Bool:
    """Whether a pointer may be stored there."""
    match c:
        case Raw():
            return True
        case Link(_):
            return True
        case _:
            return False


def usable_present(c: Cell, e: Eq[usable(c), True]) -> Eq[is_gone(c), False]:
    match c:
        case Gone():
            return impossible(e)
        case Raw():
            return Refl()
        case Link(_):
            return Refl()
        case Count(_):
            return Refl()
        case State(_):
            return Refl()
        case Zero():
            return impossible(e)


def usable_takes(c: Cell, x: Nat, e: Eq[usable(c), True]) -> Eq[same_kind(c, Link(At(x, 0))), True]:
    match c:
        case Raw():
            return Refl()
        case Link(_):
            return Refl()
        case Gone():
            return impossible(e)
        case Count(_):
            return impossible(e)
        case State(_):
            return impossible(e)
        case Zero():
            return impossible(e)


def usable_poked(ours: Bool, here: Bool, x: Nat, old: Cell, e: Eq[usable(old), True]) -> Eq[
    usable((Link(At(x, 0)) if here else old) if ours else old), True
]:
    match ours, here:
        case (True, True):
            return Refl()
        case (True, False):
            return e
        case (False, _):
            return e


def usable_same(a: Cell, b: Cell, same: Eq[a, b], e: Eq[usable(b), True]) -> Eq[usable(a), True]:
    return trans(cong(lambda c: usable(c), same), e)


# -- where the blocks are ----------------------------------------------------

class Placed[limit: Nat, next: Nat, c: Nat, n: Nat, b: Nat](Data):
    """The arrays are new storage; ``b``, which holds the queue, may be the inline array ``n``."""


@dataclass(frozen=True)
class Place[limit: Nat, next: Nat, c: Nat, n: Nat, b: Nat](Placed[limit, next, c, n, b]):
    new_c: Eq[limit <= c, True]
    new_n: Eq[limit <= n, True]
    new_b: Eq[limit <= b, True]
    old_c: Eq[c < next, True]
    old_n: Eq[n < next, True]
    old_b: Eq[b < next, True]
    apart_n: Eq[c == n, False]
    apart_b: Eq[c == b, False]


def no(e: Eq[True, False]) -> Empty:
    return impossible(e)


def not_itself(b: Nat, e: Eq[b == b, False]) -> Empty:
    return no(trans(sym(nat_eq_refl(b)), e))


def clash(a: Nat, b: Nat, e: Eq[a == b, False], same: Eq[b, a]) -> Empty:
    match same:
        case Refl():
            return not_itself(b, e)


def flip(a: Nat, b: Nat, e: Eq[a == b, False]) -> Eq[b == a, False]:
    return differ(b, a, lambda same: clash(a, b, e, same))


# -- the queue ---------------------------------------------------------------

def Stacked(k: Layout, row: Fn[Nat, Cell], gray: List[Nat]) -> Type:
    """``row`` starts with the queue. Its last entry is the head of ``gray``."""
    match gray:
        case Nil():
            return Unit
        case Cons(x, rest):
            return And[Eq[row(size(rest) * 8), Link(At(x, 0))], And[Eq[k.tracked(x), True], Stacked(k, row, rest)]]


def Alike(row: Fn[Nat, Cell], other: Fn[Nat, Cell], n: Nat) -> Type:
    return Pi[Nat, lambda j: Fn[Eq[j < n, True], Eq[other(j * 8), row(j * 8)]]]


def below_suc(n: Nat, m: Nat, e: Eq[suc(n) <= m, True]) -> Eq[n < m, True]:
    return linear(e)


def below_more(n: Nat, m: Nat, e: Eq[suc(n) <= m, True]) -> Eq[n <= m, True]:
    return linear(e)


def stacked_same(
    k: Layout, row: Fn[Nat, Cell], other: Fn[Nat, Cell], gray: List[Nat], n: Nat, fits: Eq[size(gray) <= n, True],
    same: Alike(row, other, n), stack: Stacked(k, row, gray),
) -> Stacked(k, other, gray):
    match gray:
        case Nil():
            return Tt()
        case Cons(x, rest):
            match stack:
                case Both(top, Both(known, below)):
                    return Both(
                        trans(same(size(rest))(below_suc(size(rest), n, fits)), top),
                        Both(known, stacked_same(k, row, other, rest, n, below_more(size(rest), n, fits), same, below)),
                    )


class Queued[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](Data):
    """The queue ``gray`` in block ``b``, which has space for ``cap`` entries."""


@dataclass(frozen=True)
class Queue[s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat]](Queued[s, m, b, cap, gray]):
    items: Eq[m.heap(s.desk)(0), Link(At(b, 0))]
    count: Eq[m.heap(s.desk)(8), Count(nonneg(size(gray)))]
    capacity: Eq[m.heap(s.desk)(16), Count(nonneg(cap))]
    first: Eq[m.heap(s.desk)(24), Link(At(s.inline, 0))]
    stack: Stacked(s.k, m.heap(b), gray)
    space: Pi[Nat, lambda i: Fn[Eq[i < cap, True], Eq[usable(m.heap(b)(i * 8)), True]]]
    base: Eq[usable(m.heap(s.inline)(0)), True]
    fits: Eq[size(gray) <= cap, True]
    some: Eq[1 <= cap, True]
    placed: Placed[s.k.limit, m.next, s.desk, s.inline, b]
    clear: Pi[Nat, lambda x: Pi[Nat, lambda o: Fn[
        Eq[s.k.limit <= x, True], Eq[x == s.desk, False], Eq[x == s.inline, False], Eq[x == b, False],
        Eq[m.heap(x)(o), Gone()],
    ]]]


def Above(limit: Nat, m: Memory, after: Memory) -> Type:
    """The new storage is as it was."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[limit <= b, True], Eq[after.heap(b)(o), m.heap(b)(o)]]]]


def queue_keep(
    s: Setting, m: Memory, after: Memory, b: Nat, cap: Nat, gray: List[Nat], queue: Queued[s, m, b, cap, gray],
    same: Above(s.k.limit, m, after), next: Eq[after.next, m.next],
) -> Queued[s, after, b, cap, gray]:
    match queue:
        case Queue(items, count, capacity, first, stack, space, base, fits, some, placed, clear):
            match placed:
                case Place(new_c, new_n, new_b, _, _, _, _, _):
                    return Queue(
                        trans(same(s.desk)(0)(new_c), items), trans(same(s.desk)(8)(new_c), count),
                        trans(same(s.desk)(16)(new_c), capacity), trans(same(s.desk)(24)(new_c), first),
                        stacked_same(
                            s.k, m.heap(b), after.heap(b), gray, cap, fits, lambda j: lambda _: same(b)(j * 8)(new_b), stack
                        ),
                        lambda i: lambda e: usable_same(
                            after.heap(b)(i * 8), m.heap(b)(i * 8), same(b)(i * 8)(new_b), space(i)(e)
                        ),
                        usable_same(after.heap(s.inline)(0), m.heap(s.inline)(0), same(s.inline)(0)(new_n), base),
                        fits, some, subst(lambda x: Placed[s.k.limit, x, s.desk, s.inline, b], sym(next), placed),
                        lambda x: lambda o: lambda new: lambda p: lambda q: lambda r: trans(
                            same(x)(o)(new), clear(x)(o)(new)(p)(q)(r)
                        ),
                    )


def lit_above(
    s: Setting, m: Memory, u: Nat, f: Flags, index: Indexed[s.w, s.k], tu: Eq[s.k.tracked(u), True],
) -> Above(s.k.limit, m, lit_node(m, s.k.node(u), f)):
    return lambda b: lambda o: lambda new: missed(
        o == 16, b == s.k.node(u), State(lit(f)), m.heap(b)(o), m.heap(b)(o),
        apart_from(b, s.k.node(u), s.k.limit, new, node_low(s.k, index, u, tu)), Refl(),
    )


# -- adding an entry ---------------------------------------------------------

def whole(n: Nat) -> Eq[n <= n, True]:
    return linear()


def up(n: Nat, cap: Nat, e: Eq[n < cap, True]) -> Eq[suc(n) <= cap, True]:
    return linear(e)


def pushed(m: Memory, c: Nat, b: Nat, n: Nat, x: Nat) -> Memory:
    return put(put(m, At(b, n * 8), 0, Link(At(x, 0))), At(c, 0), 8, Count(nonneg(suc(n))))


def times_clash(j: Nat, n: Nat, less: Eq[j < n, True], e: Eq[j * 8, n * 8]) -> Empty:
    return linear(less, e)


def times_apart(j: Nat, n: Nat, less: Eq[j < n, True]) -> Eq[j * 8 == n * 8, False]:
    return differ(j * 8, n * 8, lambda e: times_clash(j, n, less, e))


def written(here: Nat, n: Nat, b: Nat, new: Cell, old: Cell, at: Eq[here, n]) -> Eq[
    (new if b == b else old) if here == n else old, new
]:
    match at:
        case Refl():
            return branch(nat_eq_refl(here), branch(nat_eq_refl(b), Refl()))


def beside(ours: Bool, here: Bool, new: Cell, old: Cell, end: Cell, e: Eq[ours, False], rest: Eq[old, end]) -> Eq[
    (new if here else old) if ours else old, end
]:
    """A write to another offset."""
    match e:
        case Refl():
            return rest


def pushed_row(m: Memory, c: Nat, b: Nat, n: Nat, x: Nat, o: Nat, cell: Cell, apart: Eq[b == c, False], rest: Eq[
    put(m, At(b, n * 8), 0, Link(At(x, 0))).heap(b)(o), cell
]) -> Eq[pushed(m, c, b, n, x).heap(b)(o), cell]:
    return missed(
        o == 8, b == c, Count(nonneg(suc(n))), put(m, At(b, n * 8), 0, Link(At(x, 0))).heap(b)(o), cell, apart, rest
    )


def queue_push(
    s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat], x: Nat, queue: Queued[s, m, b, cap, gray],
    known: Eq[s.k.tracked(x), True], space_left: Eq[size(gray) < cap, True],
) -> Queued[s, pushed(m, s.desk, b, size(gray), x), b, cap, Cons(x, gray)]:
    match queue:
        case Queue(items, count, capacity, first, stack, space, base, fits, some, placed, clear):
            match placed:
                case Place(new_c, new_n, new_b, old_c, old_n, old_b, apart_n, apart_b):
                    return Queue(
                        missed(0 == size(gray) * 8, s.desk == b, Link(At(x, 0)), m.heap(s.desk)(0), Link(At(b, 0)), apart_b, items),
                        branch(nat_eq_refl(s.desk), Refl()),
                        missed(16 == size(gray) * 8, s.desk == b, Link(At(x, 0)), m.heap(s.desk)(16), Count(nonneg(cap)), apart_b, capacity),
                        missed(24 == size(gray) * 8, s.desk == b, Link(At(x, 0)), m.heap(s.desk)(24), Link(At(s.inline, 0)), apart_b, first),
                        Both(
                            pushed_row(m, s.desk, b, size(gray), x, size(gray) * 8, Link(At(x, 0)), flip(s.desk, b, apart_b), written(
                                size(gray) * 8, size(gray) * 8, b, Link(At(x, 0)), m.heap(b)(size(gray) * 8), Refl()
                            )),
                            Both(known, stacked_same(
                                s.k, m.heap(b), pushed(m, s.desk, b, size(gray), x).heap(b), gray, size(gray), whole(size(gray)),
                                lambda j: lambda less: pushed_row(
                                    m, s.desk, b, size(gray), x, j * 8, m.heap(b)(j * 8), flip(s.desk, b, apart_b),
                                    beside(
                                        j * 8 == size(gray) * 8, b == b, Link(At(x, 0)), m.heap(b)(j * 8), m.heap(b)(j * 8),
                                        times_apart(j, size(gray), less), Refl(),
                                    ),
                                ),
                                stack,
                            )),
                        ),
                        lambda i: lambda e: usable_same(
                            pushed(m, s.desk, b, size(gray), x).heap(b)(i * 8),
                            put(m, At(b, size(gray) * 8), 0, Link(At(x, 0))).heap(b)(i * 8),
                            pushed_row(
                                m, s.desk, b, size(gray), x, i * 8, put(m, At(b, size(gray) * 8), 0, Link(At(x, 0))).heap(b)(i * 8),
                                flip(s.desk, b, apart_b), Refl(),
                            ),
                            usable_poked(i * 8 == size(gray) * 8, b == b, x, m.heap(b)(i * 8), space(i)(e)),
                        ),
                        usable_poked(0 == size(gray) * 8, s.inline == b, x, m.heap(s.inline)(0), base),
                        up(size(gray), cap, space_left), some, placed,
                        lambda y: lambda o: lambda new: lambda p: lambda q: lambda r: missed(
                            o == 8, y == s.desk, Count(nonneg(suc(size(gray)))),
                            put(m, At(b, size(gray) * 8), 0, Link(At(x, 0))).heap(y)(o), Gone(), p,
                            missed(o == size(gray) * 8, y == b, Link(At(x, 0)), m.heap(y)(o), Gone(), r, clear(y)(o)(new)(p)(q)(r)),
                        ),
                    )


def pushed_below(s: Setting, m: Memory, b: Nat, n: Nat, x: Nat, placed: Placed[s.k.limit, m.next, s.desk, s.inline, b]) -> Below(
    s.k.limit, m, pushed(m, s.desk, b, n, x)
):
    match placed:
        case Place(new_c, _, new_b, _, _, _, _, _):
            return lambda y: lambda o: lambda old: missed(
                o == 8, y == s.desk, Count(nonneg(suc(n))), put(m, At(b, n * 8), 0, Link(At(x, 0))).heap(y)(o), m.heap(y)(o),
                flip(s.desk, y, apart_from(s.desk, y, s.k.limit, new_c, old)),
                missed(
                    o == n * 8, y == b, Link(At(x, 0)), m.heap(y)(o), m.heap(y)(o),
                    flip(b, y, apart_from(b, y, s.k.limit, new_b, old)), Refl(),
                ),
            )


# -- taking an entry ---------------------------------------------------------

def popped(m: Memory, c: Nat, n: Nat) -> Memory:
    return put(m, At(c, 0), 8, Count(nonneg(n)))


def queue_pop(
    s: Setting, m: Memory, b: Nat, cap: Nat, x: Nat, gray: List[Nat], queue: Queued[s, m, b, cap, Cons(x, gray)],
) -> Queued[s, popped(m, s.desk, size(gray)), b, cap, gray]:
    match queue:
        case Queue(items, count, capacity, first, Both(top, Both(known, stack)), space, base, fits, some, placed, clear):
            match placed:
                case Place(new_c, new_n, new_b, old_c, old_n, old_b, apart_n, apart_b):
                    return Queue(
                        items, branch(nat_eq_refl(s.desk), Refl()), capacity, first,
                        stacked_same(
                            s.k, m.heap(b), popped(m, s.desk, size(gray)).heap(b), gray, size(gray), whole(size(gray)),
                            lambda j: lambda _: missed(
                                j * 8 == 8, b == s.desk, Count(nonneg(size(gray))), m.heap(b)(j * 8), m.heap(b)(j * 8),
                                flip(s.desk, b, apart_b), Refl(),
                            ),
                            stack,
                        ),
                        lambda i: lambda e: usable_same(
                            popped(m, s.desk, size(gray)).heap(b)(i * 8), m.heap(b)(i * 8),
                            missed(
                                i * 8 == 8, b == s.desk, Count(nonneg(size(gray))), m.heap(b)(i * 8), m.heap(b)(i * 8),
                                flip(s.desk, b, apart_b), Refl(),
                            ),
                            space(i)(e),
                        ),
                        base, below_more(size(gray), cap, fits), some, placed,
                        lambda y: lambda o: lambda new: lambda p: lambda q: lambda r: missed(
                            o == 8, y == s.desk, Count(nonneg(size(gray))), m.heap(y)(o), Gone(), p, clear(y)(o)(new)(p)(q)(r)
                        ),
                    )


def popped_below(s: Setting, m: Memory, b: Nat, n: Nat, placed: Placed[s.k.limit, m.next, s.desk, s.inline, b]) -> Below(
    s.k.limit, m, popped(m, s.desk, n)
):
    match placed:
        case Place(new_c, _, _, _, _, _, _, _):
            return lambda y: lambda o: lambda old: missed(
                o == 8, y == s.desk, Count(nonneg(n)), m.heap(y)(o), m.heap(y)(o),
                flip(s.desk, y, apart_from(s.desk, y, s.k.limit, new_c, old)), Refl(),
            )
