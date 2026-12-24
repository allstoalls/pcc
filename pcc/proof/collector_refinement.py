"""The runtime's own verdict code does what the model says."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_of_eq, nat_eq_refl, nat_eq_true
from pcc.proof.collector_source import in_collection, pcc_gc_backend0_subtract_slot
from pcc.proof.integer import int_sub
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Fault, Field, Flags, Global, Gone, Link, Memory, Null, Out, Ptr, Slot, State,
    World, as_count, as_flags, as_ptr, bind, cell, flags_zero, is_null, is_tagged, load_i32, load_i64,
    load_ptr, put, same_kind, store, visit_slots,
)
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, Tt, Unit, absurd, cong, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg


def step[
    A: Type, B: Type, first: Out[A], m: Memory, x: A, then: Fn[Memory, A, Out[B]], end: Out[B],
](e: Eq[first, Done(m, x)], rest: Eq[then(m)(x), end]) -> Eq[bind(first, then), end]:
    """Run the first operation of a ``bind`` and go on with the rest."""
    match e:
        case Refl():
            return rest


def reads_flags(m: Memory, p: Ptr, o: Nat, f: Flags, e: Eq[cell(m, p, o), State(f)]) -> Eq[
    load_i32(m, p, o), Done(m, f)
]:
    return cong(lambda c: as_flags(m, c), e)


def reads_count(m: Memory, p: Ptr, o: Nat, n: Int, e: Eq[cell(m, p, o), Count(n)]) -> Eq[
    load_i64(m, p, o), Done(m, n)
]:
    return cong(lambda c: as_count(m, c), e)


def reads_ptr(m: Memory, p: Ptr, o: Nat, q: Ptr, e: Eq[cell(m, p, o), Link(q)]) -> Eq[
    load_ptr(m, p, o), Done(m, q)
]:
    return cong(lambda c: as_ptr(m, c), e)


def stored(m: Memory, p: Ptr, o: Nat, new: Cell, old: Cell) -> Out[Unit]:
    return Done(put(m, p, o, new), Tt()) if same_kind(old, new) else Fault()


def stores_count(m: Memory, p: Ptr, o: Nat, old: Int, new: Int, e: Eq[cell(m, p, o), Count(old)]) -> Eq[
    store(m, p, o, Count(new)), Done(put(m, p, o, Count(new)), Tt())
]:
    return cong(lambda c: stored(m, p, o, Count(new), c), e)


def stores_state(m: Memory, p: Ptr, o: Nat, old: Flags, new: Flags, e: Eq[cell(m, p, o), State(old)]) -> Eq[
    store(m, p, o, State(new)), Done(put(m, p, o, State(new)), Tt())
]:
    return cong(lambda c: stored(m, p, o, State(new), c), e)


def or_right(a: Bool, b: Bool, e: Eq[b, True]) -> Eq[a or b, True]:
    match a:
        case True:
            return Refl()
        case False:
            return e


def chosen(active: Flags, f: Flags) -> Bool:
    """Whether the verdict covers a node with these flags."""
    match f:
        case Bits(_, _, b2, _, _, _, b6):
            return not b6 and (flags_zero(active) or b2)


def one_if(b: Bool) -> Int:
    return nonneg(1) if b else nonneg(0)


def only(b2: Bool) -> Flags:
    return Bits(False, False, b2, False, False, False, False)


def last_test(m: Memory, everything: Bool, b2: Bool) -> Eq[
    Done(m, nonneg(1)) if everything else Done(m, nonneg(1) if not flags_zero(only(b2)) else nonneg(0)),
    Done(m, one_if(everything or b2)),
]:
    match everything, b2:
        case (True, _):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


def in_collection_result(
    w: World, m: Memory, n: Nat, o: Nat, f: Flags, active: Flags,
    state: Eq[cell(m, At(n, o), 16), State(f)], subset: Eq[cell(m, Global(0), 0), State(active)],
) -> Eq[in_collection(w, m, At(n, o)), Done(m, one_if(chosen(active, f)))]:
    match f:
        case Bits(b0, b1, b2, b3, b4, b5, b6):
            match b6:
                case True:
                    return step(reads_flags(m, At(n, o), 16, Bits(b0, b1, b2, b3, b4, b5, True), state), Refl())
                case False:
                    return step(
                        reads_flags(m, At(n, o), 16, Bits(b0, b1, b2, b3, b4, b5, False), state),
                        step(reads_flags(m, Global(0), 0, active, subset), last_test(m, flags_zero(active), b2)),
                    )


# -- one slot ----------------------------------------------------------------

def branch[A: Type, c: Bool, yes: A, no: A, end: A](e: Eq[c, True], rest: Eq[yes, end]) -> Eq[yes if c else no, end]:
    match e:
        case Refl():
            return rest


def otherwise[A: Type, c: Bool, yes: A, no: A, end: A](e: Eq[c, False], rest: Eq[no, end]) -> Eq[yes if c else no, end]:
    match e:
        case Refl():
            return rest


def lowered(m: Memory, n: Nat, left: Int, hit: Bool) -> Memory:
    return put(m, At(n, 0), 8, Count(left - nonneg(1))) if hit else m


def take_one(m: Memory, node: Ptr, found: Int) -> Out[Unit]:
    """What the source does to a node once it knows whether the verdict covers it."""
    return bind(
        bind(load_i64(m, node, 8), lambda m: lambda t: bind(
            store(m, node, 8, Count(t - nonneg(1))), lambda m: lambda _: Done(m, Tt())
        )) if not (found == nonneg(0)) else Done(m, Tt()),
        lambda m: lambda _: Done(m, Tt()),
    )


def at_node(w: World, m: Memory, node: Ptr) -> Out[Unit]:
    return bind(in_collection(w, m, node), lambda m: lambda found: take_one(m, node, found))


def lower(m: Memory, n: Nat, left: Int, hit: Bool, scratch: Eq[cell(m, At(n, 0), 8), Count(left)]) -> Eq[
    take_one(m, At(n, 0), one_if(hit)),
    Done(lowered(m, n, left, hit), Tt()),
]:
    match hit:
        case False:
            return Refl()
        case True:
            return step(
                step(reads_count(m, At(n, 0), 8, left, scratch), step(
                    stores_count(m, At(n, 0), 8, left, left - nonneg(1), scratch), Refl()
                )),
                Refl(),
            )


def find_step(
    w: World, m: Memory, child: Ptr, node: Ptr, end: Out[Unit],
    tracked: Eq[w.node_of(child), node], rest: Eq[at_node(w, m, node), end],
) -> Eq[at_node(w, m, w.node_of(child)), end]:
    return trans(cong(lambda p: at_node(w, m, p), tracked), rest)


def subtract_slot_result(
    w: World, m: Memory, slot: Ptr, role: Int, child: Nat, n: Nat, f: Flags, active: Flags, left: Int,
    strong: Eq[role == nonneg(3), False],
    holds: Eq[cell(m, slot, 0), Link(At(child, 0))],
    tracked: Eq[w.node_of(At(child, 0)), At(n, 0)],
    scratch: Eq[cell(m, At(n, 0), 8), Count(left)],
    state: Eq[cell(m, At(n, 0), 16), State(f)], subset: Eq[cell(m, Global(0), 0), State(active)],
) -> Eq[
    pcc_gc_backend0_subtract_slot(w, m, slot, role, Null()),
    Done(lowered(m, n, left, chosen(active, f)), Tt()),
]:
    """A strong slot takes one from its child's scratch count, and does nothing else."""
    return otherwise(strong, step(reads_ptr(m, slot, 0, At(child, 0), holds), find_step(
        w, m, At(child, 0), At(n, 0), Done(lowered(m, n, left, chosen(active, f)), Tt()), tracked,
        step(
            in_collection_result(w, m, n, 0, f, active, state, subset),
            lower(m, n, left, chosen(active, f), scratch),
        ),
    )))


# -- how the heap is laid out ------------------------------------------------

class Layout(Data):
    """Which objects have a node, where it is, and which blocks are nodes.

    Nothing is allocated from block ``limit`` on. The verdict reads the
    ``words`` of the named globals and writes none of them.
    """


@dataclass(frozen=True)
class Nodes(Layout):
    tracked: Fn[Nat, Bool]
    node: Fn[Nat, Nat]
    is_node: Fn[Nat, Bool]
    limit: Nat
    words: Fn[Nat, Cell]


def covered(k: Layout, active: Flags, flags: Fn[Nat, Flags], v: Nat) -> Bool:
    """Whether the verdict covers object ``v``."""
    return k.tracked(v) and chosen(active, flags(v))


class Indexed[w: World, k: Layout](Data):
    """The index finds each node, and no two objects share one."""


@dataclass(frozen=True)
class Index[w: World, k: Layout](Indexed[w, k]):
    find: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[w.node_of(At(v, 0)), At(k.node(v), 0)]]]
    miss: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), False], Eq[w.node_of(At(v, 0)), Null()]]]
    marked: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[k.is_node(k.node(v)), True]]]
    alone: Pi[Nat, lambda u: Pi[Nat, lambda v: Fn[
        Eq[k.tracked(u), True], Eq[k.tracked(v), True], Eq[k.node(u), k.node(v)], Eq[u, v]
    ]]]
    below: Pi[Nat, lambda b: Fn[Eq[k.is_node(b), True], Eq[b < k.limit, True]]]


def no_flags() -> Flags:
    return Bits(False, False, False, False, False, False, False)


def Clear(k: Layout, m: Memory) -> Type:
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[k.limit <= b, True], Eq[m.heap(b)(o), Gone()]]]]


class Scratched[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](Data):
    """Every node holds these flags and this scratch count."""


@dataclass(frozen=True)
class Scratch[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    Scratched[k, active, flags, m, left]
):
    counts: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[m.heap(k.node(v))(8), Count(left(v))]]]
    states: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[m.heap(k.node(v))(16), State(flags(v))]]]
    subset: Eq[m.globals(0), State(active)]
    single: Eq[m.globals(1), State(no_flags())]
    limit: Eq[k.limit <= m.next, True]
    clear: Clear(k, m)
    names: Pi[Nat, lambda x: Eq[m.globals(x), k.words(x)]]


def scratch_word(o: Nat) -> Bool:
    """The offsets of a node that the verdict writes."""
    return o == 8 or o == 16


def Frame(k: Layout, before: Memory, after: Memory) -> Type:
    """Unit but scratch counts differs."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[
        Eq[k.is_node(b) and scratch_word(o), False], Eq[after.heap(b)(o), before.heap(b)(o)]
    ]]]


def less(n: Int, hit: Bool) -> Int:
    return n - nonneg(1) if hit else n


def once(k: Layout, active: Flags, flags: Fn[Nat, Flags], left: Fn[Nat, Int], c: Nat) -> Fn[Nat, Int]:
    return lambda v: less(left(v), v == c and covered(k, active, flags, c))


# -- one reference keeps the description -------------------------------------

def look(b: Bool) -> Or[Eq[b, True], Eq[b, False]]:
    match b:
        case True:
            return Inl(Refl())
        case False:
            return Inr(Refl())


def differ(a: Nat, b: Nat, no: Fn[Eq[a, b], Empty]) -> Eq[a == b, False]:
    match look(a == b):
        case Inl(same):
            return absurd(no(nat_eq_true(a, b, same)))
        case Inr(other):
            return other


def true_is_false(b: Bool, yes: Eq[b, True], no: Eq[b, False]) -> Empty:
    match b:
        case True:
            return impossible(no)
        case False:
            return impossible(yes)


def distinct(a: Nat, b: Nat, other: Eq[a == b, False], same: Eq[a, b]) -> Empty:
    return true_is_false(a == b, nat_eq_of_eq(a, b, same), other)


def and_false(a: Bool) -> Eq[a and False, False]:
    match a:
        case True:
            return Refl()
        case False:
            return Refl()


def and_left_false(a: Bool, b: Bool, e: Eq[a, False]) -> Eq[a and b, False]:
    match e:
        case Refl():
            return Refl()


def both_false(a: Bool, b: Bool, p: Eq[a, False], q: Eq[b, False]) -> Eq[a or b, False]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def alone[w: World, k: Layout](
    index: Indexed[w, k], u: Nat, v: Nat, tu: Eq[k.tracked(u), True], tv: Eq[k.tracked(v), True],
    e: Eq[k.node(u), k.node(v)],
) -> Eq[u, v]:
    match index:
        case Index(_, _, _, one, _):
            return one(u)(v)(tu)(tv)(e)


def less_same(n: Int, a: Bool, b: Bool, e: Eq[a, b]) -> Eq[Count(less(n, a)), Count(less(n, b))]:
    match e:
        case Refl():
            return Refl()


def written(n: Nat, c: Nat, old: Cell, left: Fn[Nat, Int]) -> Eq[
    Count(left(c) - nonneg(1)) if n == n else old, Count(less(left(c), c == c and True))
]:
    return trans(
        branch(nat_eq_refl(n), Refl()),
        less_same(left(c), True, c == c and True, sym(both(nat_eq_refl(c), Refl()))),
    )


def lowered_count(
    w: World, k: Layout, m: Memory, left: Fn[Nat, Int], c: Nat, v: Nat, hit: Bool, index: Indexed[w, k],
    old: Eq[m.heap(k.node(v))(8), Count(left(v))], tc: Eq[k.tracked(c), True], tv: Eq[k.tracked(v), True],
) -> Eq[
    lowered(m, k.node(c), left(c), hit).heap(k.node(v))(8),
    Count(less(left(v), v == c and hit)),
]:
    match hit:
        case False:
            return trans(old, less_same(left(v), False, v == c and False, sym(and_false(v == c))))
        case True:
            match look(v == c):
                case Inl(same):
                    return subst(
                        lambda x: Eq[
                            lowered(m, k.node(c), left(c), True).heap(k.node(x))(8),
                            Count(less(left(x), x == c and True)),
                        ],
                        sym(nat_eq_true(v, c, same)),
                        written(k.node(c), c, m.heap(k.node(c))(8), left),
                    )
                case Inr(other):
                    return trans(
                        otherwise(
                            differ(k.node(v), k.node(c), lambda e: distinct(v, c, other, alone(index, v, c, tv, tc, e))),
                            old,
                        ),
                        less_same(left(v), False, v == c and True, sym(and_left_false(v == c, True, other))),
                    )


def lowered_state(
    k: Layout, m: Memory, n: Nat, count: Int, hit: Bool, b: Nat, f: Cell, old: Eq[m.heap(b)(16), f],
) -> Eq[lowered(m, n, count, hit).heap(b)(16), f]:
    match hit:
        case True:
            return old
        case False:
            return old


def lowered_global(m: Memory, n: Nat, count: Int, hit: Bool, s: Nat, f: Cell, old: Eq[m.globals(s), f]) -> Eq[
    lowered(m, n, count, hit).globals(s), f
]:
    match hit:
        case True:
            return old
        case False:
            return old


def lowered_next(m: Memory, n: Nat, count: Int, hit: Bool, limit: Nat, old: Eq[limit <= m.next, True]) -> Eq[
    limit <= lowered(m, n, count, hit).next, True
]:
    match hit:
        case True:
            return old
        case False:
            return old


def below_itself(n: Nat, limit: Nat, high: Eq[limit <= n, True], low: Eq[n < limit, True]) -> Empty:
    return linear(high, low)


def apart_from(b: Nat, n: Nat, limit: Nat, high: Eq[limit <= b, True], low: Eq[n < limit, True]) -> Eq[b == n, False]:
    return differ(b, n, lambda e: below_itself(n, limit, subst(lambda x: Eq[limit <= x, True], e, high), low))


def missed(ours: Bool, here: Bool, new: Cell, old: Cell, end: Cell, e: Eq[here, False], rest: Eq[old, end]) -> Eq[
    (new if here else old) if ours else old, end
]:
    """A write to another block."""
    match ours, e:
        case (True, Refl()):
            return rest
        case (False, Refl()):
            return rest


def poked_other(m: Memory, a: Nat, p: Nat, new: Cell, b: Nat, o: Nat, apart: Eq[b == a, False]) -> Eq[
    put(m, At(a, 0), p, new).heap(b)(o), m.heap(b)(o)
]:
    return missed(o == 0 + p, b == a, new, m.heap(b)(o), m.heap(b)(o), apart, Refl())


def node_low[w: World](k: Layout, index: Indexed[w, k], c: Nat, tc: Eq[k.tracked(c), True]) -> Eq[
    k.node(c) < k.limit, True
]:
    match index:
        case Index(_, _, marked, _, below):
            return below(k.node(c))(marked(c)(tc))


def lowered_clear(
    w: World, k: Layout, m: Memory, c: Nat, count: Int, hit: Bool, index: Indexed[w, k], tc: Eq[k.tracked(c), True],
    clear: Clear(k, m), b: Nat, o: Nat, high: Eq[k.limit <= b, True],
) -> Eq[lowered(m, k.node(c), count, hit).heap(b)(o), Gone()]:
    match hit:
        case False:
            return clear(b)(o)(high)
        case True:
            return missed(
                o == 8, b == k.node(c), Count(count - nonneg(1)), m.heap(b)(o), Gone(),
                apart_from(b, k.node(c), k.limit, high, node_low(k, index, c, tc)), clear(b)(o)(high),
            )


def covered_child(k: Layout, active: Flags, flags: Fn[Nat, Flags], c: Nat, tc: Eq[k.tracked(c), True]) -> Eq[
    covered(k, active, flags, c), chosen(active, flags(c))
]:
    return cong(lambda b: b and chosen(active, flags(c)), tc)


def same_hit(n: Int, a: Bool, x: Bool, y: Bool, e: Eq[x, y]) -> Eq[Count(less(n, a and y)), Count(less(n, a and x))]:
    match e:
        case Refl():
            return Refl()


def lowered_scratch(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int], c: Nat,
    index: Indexed[w, k], scratch: Scratched[k, active, flags, m, left], tc: Eq[k.tracked(c), True],
) -> Scratched[
    k, active, flags, lowered(m, k.node(c), left(c), chosen(active, flags(c))), once(k, active, flags, left, c)
]:
    match scratch:
        case Scratch(counts, states, subset, single, limit, clear, names):
            return Scratch(
                lambda v: lambda tv: trans(
                    lowered_count(w, k, m, left, c, v, chosen(active, flags(c)), index, counts(v)(tv), tc, tv),
                    same_hit(
                        left(v), v == c, covered(k, active, flags, c), chosen(active, flags(c)),
                        covered_child(k, active, flags, c, tc),
                    ),
                ),
                lambda v: lambda tv: lowered_state(
                    k, m, k.node(c), left(c), chosen(active, flags(c)), k.node(v), State(flags(v)), states(v)(tv)
                ),
                lowered_global(m, k.node(c), left(c), chosen(active, flags(c)), 0, State(active), subset),
                lowered_global(m, k.node(c), left(c), chosen(active, flags(c)), 1, State(no_flags()), single),
                lowered_next(m, k.node(c), left(c), chosen(active, flags(c)), k.limit, limit),
                lambda b: lambda o: lambda high: lowered_clear(
                    w, k, m, c, left(c), chosen(active, flags(c)), index, tc, clear, b, o, high
                ),
                lambda x: lowered_global(m, k.node(c), left(c), chosen(active, flags(c)), x, k.words(x), names(x)),
            )


def bor_left(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def not_a_node(
    w: World, k: Layout, c: Nat, b: Nat, o: Nat, index: Indexed[w, k], tc: Eq[k.tracked(c), True],
    here: Eq[scratch_word(o), True], apart: Eq[k.is_node(b) and scratch_word(o), False], e: Eq[b, k.node(c)],
) -> Empty:
    match index:
        case Index(_, _, marked, _, _):
            return true_is_false(
                k.is_node(b) and scratch_word(o),
                both(trans(cong(lambda x: k.is_node(x), e), marked(c)(tc)), here), apart,
            )


def lowered_frame(
    w: World, k: Layout, before: Memory, m: Memory, c: Nat, count: Int, hit: Bool, index: Indexed[w, k],
    tc: Eq[k.tracked(c), True], frame: Frame(k, before, m),
    b: Nat, o: Nat, apart: Eq[k.is_node(b) and scratch_word(o), False],
) -> Eq[lowered(m, k.node(c), count, hit).heap(b)(o), before.heap(b)(o)]:
    match hit:
        case False:
            return frame(b)(o)(apart)
        case True:
            match look(o == 8):
                case Inr(elsewhere):
                    return otherwise(elsewhere, frame(b)(o)(apart))
                case Inl(here):
                    return branch(here, otherwise(
                        differ(b, k.node(c), lambda e: not_a_node(w, k, c, b, o, index, tc, bor_left(o == 8, o == 16, here), apart, e)),
                        frame(b)(o)(apart),
                    ))


# -- the slots of one object -------------------------------------------------

class Reads[k: Layout, m: Memory, slots: List[Slot], refs: List[Nat]](Data):
    """The slots, and the objects that the strong ones among them name."""


@dataclass(frozen=True)
class NoSlots[k: Layout, m: Memory](Reads[k, m, Nil(), Nil()]):
    pass


@dataclass(frozen=True)
class Weak[k: Layout, m: Memory, place: Ptr, role: Int, slots: List[Slot], refs: List[Nat]](
    Reads[k, m, Cons(Field(place, role), slots), refs]
):
    """Role 3 is metadata that owns nothing."""
    weak: Eq[role == nonneg(3), True]
    more: Reads[k, m, slots, refs]


@dataclass(frozen=True)
class Plain[k: Layout, m: Memory, b: Nat, o: Nat, role: Int, slots: List[Slot], refs: List[Nat]](
    Reads[k, m, Cons(Field(At(b, o), role), slots), refs]
):
    """A slot that names no object."""
    q: Ptr
    strong: Eq[role == nonneg(3), False]
    apart: Eq[k.is_node(b), False]
    word: Eq[m.heap(b)(o), Link(q)]
    plain: Eq[is_null(q) or is_tagged(q), True]
    more: Reads[k, m, slots, refs]


@dataclass(frozen=True)
class Strong[k: Layout, m: Memory, b: Nat, o: Nat, role: Int, child: Nat, slots: List[Slot], refs: List[Nat]](
    Reads[k, m, Cons(Field(At(b, o), role), slots), Cons(child, refs)]
):
    strong: Eq[role == nonneg(3), False]
    apart: Eq[k.is_node(b), False]
    word: Eq[m.heap(b)(o), Link(At(child, 0))]
    more: Reads[k, m, slots, refs]


def without(k: Layout, active: Flags, flags: Fn[Nat, Flags], left: Fn[Nat, Int], refs: List[Nat]) -> Fn[Nat, Int]:
    """The scratch counts after subtracting each of ``refs``."""
    match refs:
        case Nil():
            return left
        case Cons(c, rest):
            return without(k, active, flags, once(k, active, flags, left, c), rest)


class Ran[
    k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, left: Fn[Nat, Int], out: Out[Unit],
](Data):
    """``out`` is a normal end that leaves these scratch counts and changes nothing else."""


@dataclass(frozen=True)
class Ok[
    k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, left: Fn[Nat, Int], out: Out[Unit],
](Ran[k, active, flags, before, left, out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    scratch: Scratched[k, active, flags, after, left]
    frame: Frame(k, before, after)


def subtracts(w: World) -> Fn[Memory, Ptr, Int, Out[Unit]]:
    return lambda m: lambda slot: lambda role: pcc_gc_backend0_subtract_slot(w, m, slot, role, Null())


def go_on[
    k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, left: Fn[Nat, Int],
](
    first: Out[Unit], middle: Memory, then: Fn[Memory, Out[Unit]],
    e: Eq[first, Done(middle, Tt())], rest: Ran[k, active, flags, before, left, then(middle)],
) -> Ran[k, active, flags, before, left, bind(first, lambda m: lambda _: then(m))]:
    match rest:
        case Ok(after, ended, scratch, frame):
            return Ok(after, step(e, ended), scratch, frame)


def not_covered(k: Layout, active: Flags, flags: Fn[Nat, Flags], c: Nat, tc: Eq[k.tracked(c), False]) -> Eq[
    covered(k, active, flags, c), False
]:
    return cong(lambda b: b and chosen(active, flags(c)), tc)


def unlowered(
    k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int], c: Nat,
    scratch: Scratched[k, active, flags, m, left], tc: Eq[k.tracked(c), False],
) -> Scratched[k, active, flags, m, once(k, active, flags, left, c)]:
    """A child without a node has no scratch count to lower."""
    match scratch:
        case Scratch(counts, states, subset, single, limit, clear, names):
            return Scratch(
                lambda v: lambda tv: trans(counts(v)(tv), less_same(
                    left(v), False, v == c and covered(k, active, flags, c),
                    sym(trans(
                        cong(lambda b: v == c and b, not_covered(k, active, flags, c, tc)), and_false(v == c)
                    )),
                )),
                states, subset, single, limit, clear, names,
            )


def missing[w: World, k: Layout](index: Indexed[w, k], v: Nat, t: Eq[k.tracked(v), False]) -> Eq[
    w.node_of(At(v, 0)), Null()
]:
    match index:
        case Index(_, miss, _, _, _):
            return miss(v)(t)


def found[w: World, k: Layout](index: Indexed[w, k], v: Nat, t: Eq[k.tracked(v), True]) -> Eq[
    w.node_of(At(v, 0)), At(k.node(v), 0)
]:
    match index:
        case Index(find, _, _, _, _):
            return find(v)(t)


def count_of[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    scratch: Scratched[k, active, flags, m, left], v: Nat, t: Eq[k.tracked(v), True],
) -> Eq[m.heap(k.node(v))(8), Count(left(v))]:
    match scratch:
        case Scratch(counts, _, _, _, _, _, _):
            return counts(v)(t)


def state_of[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    scratch: Scratched[k, active, flags, m, left], v: Nat, t: Eq[k.tracked(v), True],
) -> Eq[m.heap(k.node(v))(16), State(flags(v))]:
    match scratch:
        case Scratch(_, states, _, _, _, _, _):
            return states(v)(t)


def subset_of[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    scratch: Scratched[k, active, flags, m, left],
) -> Eq[m.globals(0), State(active)]:
    match scratch:
        case Scratch(_, _, subset, _, _, _, _):
            return subset


def visits(
    w: World, k: Layout, active: Flags, flags: Fn[Nat, Flags], before: Memory, m: Memory, left: Fn[Nat, Int],
    slots: List[Slot], refs: List[Nat], index: Indexed[w, k], reads: Reads[k, before, slots, refs],
    scratch: Scratched[k, active, flags, m, left], frame: Frame(k, before, m),
) -> Ran[k, active, flags, before, without(k, active, flags, left, refs), visit_slots(subtracts(w), m, slots)]:
    """Visiting an object's slots subtracts each strong reference once."""
    match slots, refs, reads:
        case (Nil(), Nil(), NoSlots()):
            return Ok(m, Refl(), scratch, frame)
        case (Cons(Field(place, role), rest), _, Weak(weak, more)):
            return go_on(
                subtracts(w)(m)(place)(role), m, lambda a: visit_slots(subtracts(w), a, rest),
                branch(weak, Refl()),
                visits(w, k, active, flags, before, m, left, rest, refs, index, more, scratch, frame),
            )
        case (Cons(Field(At(b, o), role), rest), _, Plain(q, strong, apart, word, plain, more)):
            return go_on(
                subtracts(w)(m)(At(b, o))(role), m, lambda a: visit_slots(subtracts(w), a, rest),
                otherwise(strong, step(
                    reads_ptr(m, At(b, o), 0, q, trans(frame(b)(o)(and_left_false(k.is_node(b), scratch_word(o), apart)), word)),
                    branch(plain, Refl()),
                )),
                visits(w, k, active, flags, before, m, left, rest, refs, index, more, scratch, frame),
            )
        case (Cons(Field(At(b, o), role), rest), Cons(child, below), Strong(strong, apart, word, more)):
            match look(k.tracked(child)):
                case Inr(plain):
                    return go_on(
                        subtracts(w)(m)(At(b, o))(role), m, lambda a: visit_slots(subtracts(w), a, rest),
                        otherwise(strong, step(
                            reads_ptr(
                                m, At(b, o), 0, At(child, 0),
                                trans(frame(b)(o)(and_left_false(k.is_node(b), scratch_word(o), apart)), word),
                            ),
                            find_step(w, m, At(child, 0), Null(), Done(m, Tt()), missing(index, child, plain), Refl()),
                        )),
                        visits(
                            w, k, active, flags, before, m, once(k, active, flags, left, child), rest, below, index,
                            more, unlowered(k, active, flags, m, left, child, scratch, plain), frame,
                        ),
                    )
                case Inl(known):
                    return go_on(
                        subtracts(w)(m)(At(b, o))(role),
                        lowered(m, k.node(child), left(child), chosen(active, flags(child))),
                        lambda a: visit_slots(subtracts(w), a, rest),
                        subtract_slot_result(
                            w, m, At(b, o), role, child, k.node(child), flags(child), active, left(child), strong,
                            trans(frame(b)(o)(and_left_false(k.is_node(b), scratch_word(o), apart)), word),
                            found(index, child, known), count_of(scratch, child, known),
                            state_of(scratch, child, known), subset_of(scratch),
                        ),
                        visits(
                            w, k, active, flags, before,
                            lowered(m, k.node(child), left(child), chosen(active, flags(child))),
                            once(k, active, flags, left, child), rest, below, index, more,
                            lowered_scratch(w, k, active, flags, m, left, child, index, scratch, known),
                            lambda b: lambda o: lambda e: lowered_frame(
                                w, k, before, m, child, left(child), chosen(active, flags(child)), index, known,
                                frame, b, o, e,
                            ),
                        ),
                    )


def single_of[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    scratch: Scratched[k, active, flags, m, left],
) -> Eq[m.globals(1), State(no_flags())]:
    match scratch:
        case Scratch(_, _, _, single, _, _, _):
            return single


def limit_of[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    scratch: Scratched[k, active, flags, m, left],
) -> Eq[k.limit <= m.next, True]:
    match scratch:
        case Scratch(_, _, _, _, limit, _, _):
            return limit


def clear_of[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    scratch: Scratched[k, active, flags, m, left],
) -> Clear(k, m):
    match scratch:
        case Scratch(_, _, _, _, _, clear, _):
            return clear


def names_of[k: Layout, active: Flags, flags: Fn[Nat, Flags], m: Memory, left: Fn[Nat, Int]](
    scratch: Scratched[k, active, flags, m, left],
) -> Pi[Nat, lambda x: Eq[m.globals(x), k.words(x)]]:
    match scratch:
        case Scratch(_, _, _, _, _, _, names):
            return names
