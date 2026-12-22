"""What the source computes for a batch is the model's residual count."""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_true, zero_add
from pcc.proof.candidate_revalidation import positive, residual
from pcc.proof.collection import Edge, Ref, inside, tally
from pcc.proof.collector_batch import (
    Entries, Recheck, Subset, Turn, Whole, at, counts_after, counts_batch, flags_after, held_flag, length, own_count,
    subtract_all, subtracts_batch, turned,
)
from pcc.proof.collector_refinement import (
    Frame, Indexed, Layout, Ok, Scratched, and_left_false, branch, chosen, count_of, covered, differ, distinct, less, look, once, one_if, otherwise, reads_count,
    step, without,
)
from pcc.proof.collector_source import mark_runtime_roots, recheck_batch, recheck_batch_loop1, recheck_batch_loop2, recheck_batch_loop3
from pcc.proof.integer import pick
from pcc.proof.memory import At, Bits, Count, Done, Flags, Memory, Out, World, bind, load_i64
from pcc.proof.prelude import (
    Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, Tt, cong, cong2, monus, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- counting the references -------------------------------------------------

def named(refs: List[Nat], v: Nat) -> Nat:
    """How many of ``refs`` are ``v``."""
    match refs:
        case Nil():
            return 0
        case Cons(c, rest):
            return tally(c == v, named(rest, v))


def named_by(refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], v: Nat) -> Nat:
    match items:
        case Nil():
            return 0
        case Cons(Nothing(), rest):
            return named_by(refs, rest, v)
        case Cons(Just(u), rest):
            return named(refs(u), v) + named_by(refs, rest, v)


def join(a: List[Edge], b: List[Edge]) -> List[Edge]:
    match a:
        case Nil():
            return b
        case Cons(e, rest):
            return Cons(e, join(rest, b))


def from_object(u: Nat, refs: List[Nat]) -> List[Edge]:
    match refs:
        case Nil():
            return Nil()
        case Cons(c, rest):
            return Cons(Ref(u, c), from_object(u, rest))


def graph(refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge]) -> List[Edge]:
    """The references of the batch's objects, and all the others."""
    match items:
        case Nil():
            return others
        case Cons(Nothing(), rest):
            return graph(refs, rest, others)
        case Cons(Just(u), rest):
            return join(from_object(u, refs(u)), graph(refs, rest, others))


def listed(v: Nat, items: List[Maybe[Nat]]) -> Bool:
    match items:
        case Nil():
            return False
        case Cons(Nothing(), rest):
            return listed(v, rest)
        case Cons(Just(u), rest):
            return v == u or listed(v, rest)


class All[batch: Fn[Nat, Bool], items: List[Maybe[Nat]]](Data):
    """Every object among ``items`` is in the batch."""


@dataclass(frozen=True)
class AllNil[batch: Fn[Nat, Bool]](All[batch, Nil()]):
    pass


@dataclass(frozen=True)
class AllBlank[batch: Fn[Nat, Bool], rest: List[Maybe[Nat]]](All[batch, Cons(Nothing(), rest)]):
    more: All[batch, rest]


@dataclass(frozen=True)
class AllJust[batch: Fn[Nat, Bool], u: Nat, rest: List[Maybe[Nat]]](All[batch, Cons(Just(u), rest)]):
    here: Eq[batch(u), True]
    more: All[batch, rest]


def tally_add(hit: Bool, a: Nat, b: Nat) -> Eq[tally(hit, a + b), tally(hit, a) + b]:
    match hit:
        case True:
            return linear()
        case False:
            return Refl()


def tally_same(a: Bool, b: Bool, n: Nat, k: Nat, e: Eq[a, b], f: Eq[n, k]) -> Eq[tally(a, n), tally(b, k)]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def inside_object(batch: Fn[Nat, Bool], u: Nat, refs: List[Nat], more: List[Edge], v: Nat, here: Eq[batch(u), True]) -> Eq[
    inside(batch, join(from_object(u, refs), more), v), named(refs, v) + inside(batch, more, v)
]:
    match refs:
        case Nil():
            return linear()
        case Cons(c, rest):
            return trans(
                tally_same(
                    batch(u) and c == v, c == v, inside(batch, join(from_object(u, rest), more), v),
                    named(rest, v) + inside(batch, more, v), cong(lambda b: b and c == v, here),
                    inside_object(batch, u, rest, more, v, here),
                ),
                tally_add(c == v, named(rest, v), inside(batch, more, v)),
            )


def inside_graph(
    batch: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge], v: Nat,
    all_in: All[batch, items], none: Eq[inside(batch, others, v), 0],
) -> Eq[inside(batch, graph(refs, items, others), v), named_by(refs, items, v)]:
    match items, all_in:
        case (Nil(), AllNil()):
            return none
        case (Cons(Nothing(), rest), AllBlank(more)):
            return inside_graph(batch, refs, rest, others, v, more, none)
        case (Cons(Just(u), rest), AllJust(here, more)):
            return trans(
                inside_object(batch, u, refs(u), graph(refs, rest, others), v, here),
                cong(lambda n: named(refs(u), v) + n, inside_graph(batch, refs, rest, others, v, more, none)),
            )


# -- the value the second loop leaves ----------------------------------------

def less_tally(x: Int, hit: Bool, n: Nat) -> Eq[less(x, hit) - nonneg(n), x - nonneg(tally(hit, n))]:
    match hit:
        case True:
            return linear()
        case False:
            return Refl()


def hit_self(v: Nat, b: Bool, e: Eq[b, True]) -> Eq[v == v and b, v == v]:
    match v == v, e:
        case (True, Refl()):
            return Refl()
        case (False, Refl()):
            return Refl()


def hit_other(v: Nat, c: Nat, b: Bool, e: Eq[v == c, False]) -> Eq[v == c and b, c == v]:
    return trans(
        and_left_false(v == c, b, e), sym(differ(c, v, lambda same: distinct(v, c, e, sym(same))))
    )


def hit_same(
    k: Layout, active: Flags, flags: Fn[Nat, Flags], c: Nat, v: Nat, cover: Eq[covered(k, active, flags, v), True],
) -> Eq[v == c and covered(k, active, flags, c), c == v]:
    match look(v == c):
        case Inl(same):
            return subst(
                lambda x: Eq[v == x and covered(k, active, flags, x), x == v], nat_eq_true(v, c, same),
                hit_self(v, covered(k, active, flags, v), cover),
            )
        case Inr(other):
            return hit_other(v, c, covered(k, active, flags, c), other)


def without_value(
    k: Layout, active: Flags, flags: Fn[Nat, Flags], left: Fn[Nat, Int], refs: List[Nat], v: Nat,
    cover: Eq[covered(k, active, flags, v), True],
) -> Eq[without(k, active, flags, left, refs)(v), left(v) - nonneg(named(refs, v))]:
    match refs:
        case Nil():
            return linear()
        case Cons(c, rest):
            return trans(
                without_value(k, active, flags, once(k, active, flags, left, c), rest, v, cover),
                trans(
                    cong(
                        lambda b: less(left(v), b) - nonneg(named(rest, v)), hit_same(k, active, flags, c, v, cover)
                    ),
                    less_tally(left(v), c == v, named(rest, v)),
                ),
            )


def minus_twice(x: Int, a: Nat, b: Nat) -> Eq[(x - nonneg(a)) - nonneg(b), x - nonneg(a + b)]:
    return linear()


def minus_zero(x: Int) -> Eq[x, x - nonneg(0)]:
    return linear()


def minus_more(x: Int, y: Int, z: Int, a: Nat, b: Nat, p: Eq[z, y - nonneg(b)], q: Eq[y, x - nonneg(a)]) -> Eq[
    z, x - nonneg(a + b)
]:
    match p, q:
        case (Refl(), Refl()):
            return minus_twice(x, a, b)


def subtracted_value(
    k: Layout, active: Flags, flags: Fn[Nat, Flags], refs: Fn[Nat, List[Nat]], left: Fn[Nat, Int],
    items: List[Maybe[Nat]], v: Nat, cover: Eq[covered(k, active, flags, v), True],
) -> Eq[subtract_all(k, active, flags, refs, left, items)(v), left(v) - nonneg(named_by(refs, items, v))]:
    match items:
        case Nil():
            return minus_zero(left(v))
        case Cons(Nothing(), rest):
            return subtracted_value(k, active, flags, refs, left, rest, v, cover)
        case Cons(Just(u), rest):
            return minus_more(
                left(v), without(k, active, flags, left, refs(u))(v),
                subtract_all(k, active, flags, refs, without(k, active, flags, left, refs(u)), rest)(v),
                named(refs(u), v), named_by(refs, rest, v),
                subtracted_value(k, active, flags, refs, without(k, active, flags, left, refs(u)), rest, v, cover),
                without_value(k, active, flags, left, refs(u), v, cover),
            )


# -- the value the first loop leaves -----------------------------------------

def at_same[A: Type](u: Nat, x: A, f: Fn[Nat, A], v: Nat, e: Eq[v == u, True]) -> Eq[at(u, x, f)(v), x]:
    return branch(e, Refl())


def at_other[A: Type](u: Nat, x: A, f: Fn[Nat, A], v: Nat, e: Eq[v == u, False]) -> Eq[at(u, x, f)(v), f(v)]:
    return otherwise(e, Refl())


def turned_twice(t: Turn, f: Flags) -> Eq[turned(t, turned(t, f)), turned(t, f)]:
    match f, t:
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Recheck()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Whole()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Subset()):
            match b3:
                case True:
                    match b5:
                        case True:
                            return Refl()
                        case False:
                            return Refl()
                case False:
                    match b5:
                        case True:
                            return Refl()
                        case False:
                            return Refl()


def held_flag_kept(t: Turn, f: Flags) -> Eq[held_flag(turned(t, f)), held_flag(f)]:
    match f, t:
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Recheck()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Whole()):
            return Refl()
        case (Bits(b0, b1, b2, b3, b4, b5, b6), Subset()):
            match b5:
                case True:
                    return Refl()
                case False:
                    return Refl()


def own_count_kept(t: Turn, total: Nat, f: Flags) -> Eq[own_count(total, turned(t, f)), own_count(total, f)]:
    return cong(lambda b: nonneg(total) - one_if(b), held_flag_kept(t, f))


def turned_same(t: Turn, f: Flags, g: Flags, e: Eq[f, turned(t, g)]) -> Eq[turned(t, f), turned(t, g)]:
    return trans(cong(lambda x: turned(t, x), e), turned_twice(t, g))


def own_count_same(t: Turn, total: Nat, f: Flags, g: Flags, e: Eq[f, turned(t, g)]) -> Eq[
    own_count(total, f), own_count(total, g)
]:
    match e:
        case Refl():
            return own_count_kept(t, total, g)


def flags_written(t: Turn, flags: Fn[Nat, Flags], u: Nat, v: Nat, same: Eq[v == u, True]) -> Eq[
    at(u, turned(t, flags(u)), flags)(v), turned(t, flags(v))
]:
    return trans(
        at_same(u, turned(t, flags(u)), flags, v, same),
        cong(lambda x: turned(t, flags(x)), sym(nat_eq_true(v, u, same))),
    )


def flags_step(t: Turn, flags: Fn[Nat, Flags], u: Nat, v: Nat, f: Flags, e: Eq[flags(v), turned(t, f)]) -> Eq[
    at(u, turned(t, flags(u)), flags)(v), turned(t, f)
]:
    match look(v == u):
        case Inl(same):
            return trans(flags_written(t, flags, u, v, same), turned_same(t, flags(v), f, e))
        case Inr(other):
            return trans(at_other(u, turned(t, flags(u)), flags, v, other), e)


def counts_written(
    t: Turn, flags: Fn[Nat, Flags], total: Fn[Nat, Nat], left: Fn[Nat, Int], u: Nat, v: Nat, same: Eq[v == u, True],
) -> Eq[at(u, own_count(total(u), flags(u)), left)(v), own_count(total(v), flags(v))]:
    return trans(
        at_same(u, own_count(total(u), flags(u)), left, v, same),
        cong(lambda x: own_count(total(x), flags(x)), sym(nat_eq_true(v, u, same))),
    )


def counts_step(
    t: Turn, flags: Fn[Nat, Flags], total: Fn[Nat, Nat], left: Fn[Nat, Int], u: Nat, v: Nat, f: Flags,
    e: Eq[flags(v), turned(t, f)], c: Eq[left(v), own_count(total(v), f)],
) -> Eq[at(u, own_count(total(u), flags(u)), left)(v), own_count(total(v), f)]:
    match look(v == u):
        case Inl(same):
            return trans(
                counts_written(t, flags, total, left, u, v, same), own_count_same(t, total(v), flags(v), f, e)
            )
        case Inr(other):
            return trans(at_other(u, own_count(total(u), flags(u)), left, v, other), c)


def or_other(a: Bool, b: Bool, e: Eq[a or b, True], no: Eq[a, False]) -> Eq[b, True]:
    match a:
        case True:
            return impossible(no)
        case False:
            return e


def flags_stay(t: Turn, flags: Fn[Nat, Flags], items: List[Maybe[Nat]], v: Nat, f: Flags, e: Eq[flags(v), turned(t, f)]) -> Eq[
    flags_after(t, flags, items)(v), turned(t, f)
]:
    match items:
        case Nil():
            return e
        case Cons(Nothing(), rest):
            return flags_stay(t, flags, rest, v, f, e)
        case Cons(Just(u), rest):
            return flags_stay(
                t, at(u, turned(t, flags(u)), flags), rest, v, f, flags_step(t, flags, u, v, f, e)
            )


def flags_value(t: Turn, flags: Fn[Nat, Flags], items: List[Maybe[Nat]], v: Nat, here: Eq[listed(v, items), True]) -> Eq[
    flags_after(t, flags, items)(v), turned(t, flags(v))
]:
    match items:
        case Nil():
            return impossible(here)
        case Cons(Nothing(), rest):
            return flags_value(t, flags, rest, v, here)
        case Cons(Just(u), rest):
            match look(v == u):
                case Inl(same):
                    return flags_stay(
                        t, at(u, turned(t, flags(u)), flags), rest, v, flags(v), flags_written(t, flags, u, v, same)
                    )
                case Inr(other):
                    return trans(
                        flags_value(
                            t, at(u, turned(t, flags(u)), flags), rest, v, or_other(v == u, listed(v, rest), here, other)
                        ),
                        cong(lambda f: turned(t, f), at_other(u, turned(t, flags(u)), flags, v, other)),
                    )


def counts_stay(
    t: Turn, flags: Fn[Nat, Flags], total: Fn[Nat, Nat], left: Fn[Nat, Int], items: List[Maybe[Nat]], v: Nat, f: Flags,
    e: Eq[flags(v), turned(t, f)], c: Eq[left(v), own_count(total(v), f)],
) -> Eq[counts_after(t, flags, total, left, items)(v), own_count(total(v), f)]:
    match items:
        case Nil():
            return c
        case Cons(Nothing(), rest):
            return counts_stay(t, flags, total, left, rest, v, f, e, c)
        case Cons(Just(u), rest):
            return counts_stay(
                t, at(u, turned(t, flags(u)), flags), total, at(u, own_count(total(u), flags(u)), left), rest, v, f,
                flags_step(t, flags, u, v, f, e), counts_step(t, flags, total, left, u, v, f, e, c),
            )


def counts_value(
    t: Turn, flags: Fn[Nat, Flags], total: Fn[Nat, Nat], left: Fn[Nat, Int], items: List[Maybe[Nat]], v: Nat,
    here: Eq[listed(v, items), True],
) -> Eq[counts_after(t, flags, total, left, items)(v), own_count(total(v), flags(v))]:
    match items:
        case Nil():
            return impossible(here)
        case Cons(Nothing(), rest):
            return counts_value(t, flags, total, left, rest, v, here)
        case Cons(Just(u), rest):
            match look(v == u):
                case Inl(same):
                    return counts_stay(
                        t, at(u, turned(t, flags(u)), flags), total, at(u, own_count(total(u), flags(u)), left), rest,
                        v, flags(v), flags_written(t, flags, u, v, same), counts_written(t, flags, total, left, u, v, same),
                    )
                case Inr(other):
                    return trans(
                        counts_value(
                            t, at(u, turned(t, flags(u)), flags), total, at(u, own_count(total(u), flags(u)), left),
                            rest, v, or_other(v == u, listed(v, rest), here, other),
                        ),
                        cong(
                            lambda f: own_count(total(v), f), at_other(u, turned(t, flags(u)), flags, v, other)
                        ),
                    )


# -- the seed test -----------------------------------------------------------

def positive_is(n: Nat) -> Eq[0 < n, positive(n)]:
    match n:
        case 0:
            return Refl()
        case _:
            return Refl()


def monus_zero(b: Nat) -> Eq[monus(0, b), 0]:
    match b:
        case 0:
            return Refl()
        case _:
            return Refl()


def none_left(t: Nat, b: Nat, short: Eq[b <= t, False]) -> Eq[monus(t, b), 0]:
    match t, b:
        case (_, 0):
            return impossible(short)
        case (0, _):
            return monus_zero(b)
        case (_, _):
            return none_left(t - 1, b - 1, short)


def seed_plain(t: Nat, b: Nat) -> Eq[nonneg(0) < nonneg(t) - nonneg(b), positive(monus(t, b))]:
    match b:
        case 0:
            return positive_is(t)
        case _:
            match look(b <= t):
                case Inl(enough):
                    return trans(
                        cong(lambda c: nonneg(0) < pick(c, t, b), enough), positive_is(monus(t, b))
                    )
                case Inr(short):
                    return trans(
                        cong(lambda c: nonneg(0) < pick(c, t, b), short), sym(cong(lambda n: positive(n), none_left(t, b, short)))
                    )


def seed_negative(b: Nat) -> Eq[nonneg(0) < (nonneg(0) - nonneg(1)) - nonneg(b), positive(monus(0, b))]:
    match b:
        case 0:
            return Refl()
        case _:
            return sym(cong(lambda n: positive(n), monus_zero(b)))


def seed_test(t: Nat, held: Bool, b: Nat) -> Eq[
    nonneg(0) < (nonneg(t) - one_if(held)) - nonneg(b), positive(residual(t, b, held))
]:
    """The source's test of a signed count is the model's test of a natural one."""
    match held:
        case False:
            return seed_plain(t, b)
        case True:
            match t:
                case 0:
                    return seed_negative(b)
                case _:
                    return seed_plain(t - 1, b)


# -- both loops --------------------------------------------------------------

def is_seed(m: Memory, n: Nat) -> Out[Bool]:
    """The third loop's first test on a node."""
    return bind(load_i64(m, At(n, 0), 8), lambda m: lambda count: Done(m, nonneg(0) < count))


class Residuals[
    w: World, k: Layout, before: Memory, total: Fn[Nat, Nat], flags: Fn[Nat, Flags], active: Flags,
    batch: Fn[Nat, Bool], edges: List[Edge], array: Nat, base: Nat, items: List[Maybe[Nat]], spare: Nat,
](Data):
    """The function runs its first two loops to their end and starts the third,
    whose test on each node then gives the model's answer. ``whole`` names what
    follows: that loop and the runtime's roots."""


@dataclass(frozen=True)
class Computed[
    w: World, k: Layout, before: Memory, total: Fn[Nat, Nat], flags: Fn[Nat, Flags], active: Flags,
    batch: Fn[Nat, Bool], edges: List[Edge], array: Nat, base: Nat, items: List[Maybe[Nat]], spare: Nat,
](Residuals[w, k, before, total, flags, active, batch, edges, array, base, items, spare]):
    middle: Memory
    after: Memory
    first: Eq[
        recheck_batch_loop1(
            spare + suc(length(items)), w, before, At(array, base), nonneg(length(items)), nonneg(0)
        ),
        Done(middle, Tt()),
    ]
    second: Eq[
        recheck_batch_loop2(
            spare + suc(length(items)), w, middle, At(array, base), nonneg(length(items)), nonneg(0)
        ),
        Done(after, Tt()),
    ]
    whole: Eq[
        recheck_batch(spare + suc(length(items)), w, before, At(array, base), nonneg(length(items))),
        bind(
            recheck_batch_loop3(
                spare + suc(length(items)), w, after, At(array, base), nonneg(length(items)), nonneg(0)
            ),
            lambda m: lambda _: bind(
                mark_runtime_roots(spare + suc(length(items)), w, m), lambda m: lambda _: Done(m, Tt())
            ),
        ),
    ]
    frame: Frame(k, before, after)
    seeds: Pi[Nat, lambda v: Fn[
        Eq[listed(v, items), True], Eq[k.tracked(v), True], Eq[chosen(active, turned(Recheck(), flags(v))), True],
        Eq[is_seed(after, k.node(v)), Done(
            after, positive(residual(total(v), inside(batch, edges, v), held_flag(flags(v))))
        )],
    ]]


def replace_both(z: Int, x: Int, y: Int, a: Nat, b: Nat, p: Eq[z, x - nonneg(a)], q: Eq[x, y], r: Eq[b, a]) -> Eq[
    z, y - nonneg(b)
]:
    match q, r:
        case (Refl(), Refl()):
            return p


def final_count(
    t: Turn, k: Layout, active: Flags, flags: Fn[Nat, Flags], refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat],
    left: Fn[Nat, Int], items: List[Maybe[Nat]], batch: Fn[Nat, Bool], others: List[Edge], v: Nat,
    here: Eq[listed(v, items), True], known: Eq[k.tracked(v), True],
    chosen_v: Eq[chosen(active, turned(t, flags(v))), True],
    all_in: All[batch, items], none: Eq[inside(batch, others, v), 0],
) -> Eq[
    subtract_all(k, active, flags_after(t, flags, items), refs, counts_after(t, flags, total, left, items), items)(v),
    own_count(total(v), flags(v)) - nonneg(inside(batch, graph(refs, items, others), v)),
]:
    return replace_both(
        subtract_all(k, active, flags_after(t, flags, items), refs, counts_after(t, flags, total, left, items), items)(v),
        counts_after(t, flags, total, left, items)(v), own_count(total(v), flags(v)), named_by(refs, items, v),
        inside(batch, graph(refs, items, others), v),
        subtracted_value(
            k, active, flags_after(t, flags, items), refs, counts_after(t, flags, total, left, items), items, v,
            both(known, trans(cong(lambda f: chosen(active, f), flags_value(t, flags, items, v, here)), chosen_v)),
        ),
        counts_value(t, flags, total, left, items, v, here),
        inside_graph(batch, refs, items, others, v, all_in, none),
    )


def seed_result(m: Memory, n: Nat, count: Int, t: Nat, held: Bool, b: Nat, word: Eq[m.heap(n)(8), Count(count)], e: Eq[
    count, (nonneg(t) - one_if(held)) - nonneg(b)
]) -> Eq[is_seed(m, n), Done(m, positive(residual(t, b, held)))]:
    match e:
        case Refl():
            return step(
                reads_count(m, At(n, 0), 8, count, word), cong(lambda c: Done(m, c), seed_test(t, held, b))
            )


def recheck_computes_residuals(
    w: World, k: Layout, before: Memory, refs: Fn[Nat, List[Nat]], total: Fn[Nat, Nat], flags: Fn[Nat, Flags],
    active: Flags, left: Fn[Nat, Int], batch: Fn[Nat, Bool], others: List[Edge], array: Nat, base: Nat,
    items: List[Maybe[Nat]], spare: Nat, index: Indexed[w, k],
    entries: Entries[w, k, before, refs, total, array, base, 0, items],
    scratch: Scratched[k, active, flags, before, left], apart: Eq[k.is_node(array), False],
    all_in: All[batch, items], none: Pi[Nat, lambda v: Eq[inside(batch, others, v), 0]],
) -> Residuals[w, k, before, total, flags, active, batch, graph(refs, items, others), array, base, items, spare]:
    """On any heap and batch, the runtime's code ends, writes nothing but scratch
    words of nodes, and finds exactly the seeds that the model's count check finds."""
    match counts_batch(
        w, k, active, flags, before, before, left, refs, total, array, base, 0, length(items), items, spare, index,
        entries, scratch, lambda b: lambda o: lambda e: Refl(), apart, sym(zero_add(length(items))),
    ):
        case Ok(middle, first, counted, partly):
            match subtracts_batch(
                w, k, active, flags_after(Recheck(), flags, items), before, middle, counts_after(Recheck(), flags, total, left, items), refs,
                total, array, base, 0, length(items), items, spare, index, entries, counted, partly, apart,
                sym(zero_add(length(items))),
            ):
                case Ok(after, second, last, frame):
                    return Computed(middle, after, first, second, step(first, step(second, Refl())), frame, lambda v: lambda here: lambda known: (
                        lambda chosen_v: seed_result(
                            after, k.node(v),
                            subtract_all(
                                k, active, flags_after(Recheck(), flags, items), refs, counts_after(Recheck(), flags, total, left, items),
                                items,
                            )(v),
                            total(v), held_flag(flags(v)), inside(batch, graph(refs, items, others), v),
                            count_of(last, v, known),
                            final_count(
                                Recheck(), k, active, flags, refs, total, left, items, batch, others, v, here, known, chosen_v,
                                all_in, none(v),
                            ),
                        )
                    ))
