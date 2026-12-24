"""What each operation of compiled code on its objects does, against the model.

``Operation`` says of a piece of the code in ``collector_counted_code`` that it
ends normally, that what it did is ``Doing`` of ``collector_counted_programs``,
and that memory shows the heap after it. So the two theorems of that module hold
for programs made of these operations: ``retains`` and ``releases``, and
``reuses`` for an object that comes out of a pool.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import First, Later, Member, clash, into, look, tally
from pcc.proof.collector_counted_code import end, end_object, fixed_2, obtain, release, retain
from pcc.proof.collector_counted_compiled import on_open_shelf, quiet_block, same_heap
from pcc.proof.collector_counted_discard import reads, stores_word
from pcc.proof.collector_counted_ends import Ending, ItEnded, it_ends, line_apart, owner_lives
from pcc.proof.collector_counted_heap import Bare, InLine, IsSingle, Line, Nobody, in_nobody, many, turned
from pcc.proof.collector_counted_kept import by_value
from pcc.proof.collector_counted_memory import Address, Host, Number, Word, word_plain
from pcc.proof.collector_counted_programs import Doing, EndsOne, GivesUp, Rests, Retains
from pcc.proof.collector_counted_shown import OnePool, Pool, Showing, Shown, StaysHere, form_moves, shelf_moves
from pcc.proof.collector_counted_slot_loop import Counts, NobodyWaits, Quiet, loads, one_less, put_elsewhere, put_here, quiet_put
from pcc.proof.collector_counted_words import is_number, load_at, minus, plus, store_at
from pcc.proof.collector_refinement import branch, otherwise, step
from pcc.proof.heap_safety import (
    Acquire, Good, Heap, Reach, Release, Sound, State, and_false_right, lower, lowered, move_good, named_is_live, perform, raised, run_good,
)
from pcc.proof.memory import At, Count, Done, Memory, Out, World, bind, put
from pcc.proof.prelude import Cons, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible, linear, nonneg, suc


class Operation[a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, out: Fn[Nat, Out[Unit]]](Data):
    pass


@dataclass(frozen=True)
class Operates[a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, out: Fn[Nat, Out[Unit]]](Operation[a, m, open, empty, pools, out]):
    then: Heap
    after: Memory
    steps: Nat
    opened: Fn[Nat, Bool]
    home: Fn[Nat, Nat]
    did: Doing[a, then]
    runs: Pi[Nat, lambda spare: Eq[out(spare + steps), Done(after, Tt())]]
    shown: Showing[then, after, opened, home, empty, pools, Nil()]


# -- another count of one object ----------------------------------------------

def recount(a: Heap, owners: Fn[Nat, Nat], counts: Fn[Nat, Nat]) -> Heap:
    return State(a.live, owners, counts, a.held, a.rooted, a.edges)


def line_recounted(
    a: Heap, owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], v: Nat, items: List[Nat],
    same: Pi[Nat, lambda p: Fn[Eq[v == p, False], Eq[counts(p), a.counts(p)]]], own: Pi[Nat, lambda p: Fn[Eq[v == p, False], Eq[owners(p), a.owners(p)]]],
    apart: Pi[Nat, lambda p: Fn[Member[p, items], Eq[v == p, False]]], line: Line[a, items],
) -> Line[recount(a, owners, counts), items]:
    match items, line:
        case (Nil(), _):
            return Nobody()
        case (Cons(x, rest), InLine(IsSingle(count, owner, unrooted), others, more)):
            return InLine(
                IsSingle(
                    trans(same(x)(apart(x)(First())), count), trans(cong(lambda n: 1 <= n, own(x)(apart(x)(First()))), owner), unrooted,
                ), others, line_recounted(a, owners, counts, v, rest, same, own, lambda p: lambda t: apart(p)(Later(t)), more),
            )


def pool_recounted(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, i: Nat, owners: Fn[Nat, Nat],
    counts: Fn[Nat, Nat], v: Nat, same: Pi[Nat, lambda p: Fn[Eq[v == p, False], Eq[counts(p), a.counts(p)]]],
    own: Pi[Nat, lambda p: Fn[Eq[v == p, False], Eq[owners(p), a.owners(p)]]], filled: Eq[open(v), False], quiet: Quiet(a.live, m, k),
    no_pool: Eq[a.live(pools), False], pool: Pool[a, m, open, home, empty, pools, i],
) -> Pool[recount(a, owners, counts), k, open, home, empty, pools, i]:
    match pool:
        case OnePool(head, space, items, top, left, shelf, line, closed):
            return OnePool(
                head, space, items, trans(quiet(pools)(i * 16)(and_false_right(i * 16 == 0, a.live(pools), no_pool)), top),
                trans(quiet(pools)(i * 16 + 8)(and_false_right(i * 16 + 8 == 0, a.live(pools), no_pool)), left), shelf_moves(
                    m, k, a.live, a.live, open, open, home, home, empty, i, head, items,
                    lambda p: lambda _: lambda _: lambda _: StaysHere(quiet_block(a.live, m, k, quiet, p), Refl(), Refl(), Refl()), shelf,
                ), line_recounted(a, owners, counts, v, items, same, own, lambda p: lambda t: turned(p, v, by_value(
                    open, p, v, on_open_shelf(m, a.live, open, home, empty, i, head, items, shelf, p, t), filled
                )), line), closed,
            )


def recounted(
    a: Heap, m: Memory, k: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], v: Nat,
    same: Pi[Nat, lambda p: Fn[Eq[v == p, False], Eq[counts(p), a.counts(p)]]], own: Pi[Nat, lambda p: Fn[Eq[v == p, False], Eq[owners(p), a.owners(p)]]],
    filled: Eq[open(v), False], quiet: Quiet(a.live, m, k), good2: Sound[recount(a, owners, counts)], counts2: Counts(recount(a, owners, counts), k, Nil()),
    shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Showing[recount(a, owners, counts), k, open, home, empty, pools, Nil()]:
    """The count of an object that is in no pool changes, and nothing else."""
    match shown:
        case Shown(_, bare, _, forms, settled, no_object, no_pool, pooled):
            return Shown(
                good2, bare, counts2, lambda b: lambda lives: lambda closed: form_moves(
                    m, k, a.live, a.live, a.edges, a.edges, pools, b, quiet_block(a.live, m, k, quiet, b),
                    lambda d: lambda _: lambda _: quiet_block(a.live, m, k, quiet, d), lambda d: lambda static: static, Refl(), forms(b)(lives)(closed),
                ), settled, no_object, no_pool, lambda i: lambda low: pool_recounted(
                    a, m, k, open, home, empty, pools, i, owners, counts, v, same, own, filled, quiet, no_pool, pooled(i)(low)
                ),
            )


# -- a count more ------------------------------------------------------------

def in_none(b: Nat, y: Nat, t: Member[y, Nil()]) -> Eq[b == y, False]:
    return impossible(t)


def more_count(
    a: Heap, m: Memory, v: Nat, counts: Counts(a, m, Nil()), b: Nat, lives: Eq[a.live(b), True],
) -> Eq[put(m, At(v, 0), 0, Count(nonneg(suc(a.counts(v))))).heap(b)(0), Count(nonneg(tally(v == b, a.counts(b))))]:
    match look(b == v):
        case Inl(yes):
            match nat_eq_true(b, v, yes):
                case Refl():
                    return trans(put_here(m, v, Count(nonneg(suc(a.counts(v))))), sym(
                        cong(lambda hit: Count(nonneg(tally(hit, a.counts(v)))), nat_eq_refl(v))
                    ))
        case Inr(no):
            return trans(put_elsewhere(m, v, Count(nonneg(suc(a.counts(v)))), b, no), trans(counts(b)(lives)(lambda y: lambda t: in_none(b, y, t)), sym(
                cong(lambda hit: Count(nonneg(tally(hit, a.counts(b)))), turned(b, v, no))
            )))


def adds_one(m: Memory, n: Nat) -> Eq[plus(m, Number(nonneg(n)), Number(nonneg(1))), Done(m, Number(nonneg(suc(n))))]:
    return Refl()


def retains(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, reach: Reach[a, v],
    filled: Eq[open(v), False], shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Operation[a, m, open, empty, pools, lambda _: retain(w, h, m, empty, pools, Address(At(v, 0)))]:
    """``retain`` of an object that the code can reach is ``Acquire``."""
    match shown:
        case Shown(good, _, counts, _, _, _, _, _):
            return Operates(
                perform(a, Acquire(v)), put(m, At(v, 0), 0, Count(nonneg(suc(a.counts(v))))), 0, open, home, Retains(v, reach, Rests()),
                lambda _: step(
                    loads(m, v, 0, Count(nonneg(a.counts(v))), Number(nonneg(a.counts(v))), counts(v)(named_is_live(a, v, reach, good))(
                        lambda y: lambda t: in_none(v, y, t)
                    ), Refl()), step(adds_one(m, a.counts(v)), step(stores_word(
                        m, v, 0, 0, Number(nonneg(suc(a.counts(v)))), Count(nonneg(a.counts(v))), counts(v)(named_is_live(a, v, reach, good))(
                            lambda y: lambda t: in_none(v, y, t)
                        ), Refl()
                    ), Refl()))
                ), recounted(
                    a, m, put(m, At(v, 0), 0, Count(nonneg(suc(a.counts(v))))), open, home, empty, pools, raised(a.owners, v), raised(a.counts, v), v,
                    lambda p: lambda no: cong(lambda hit: tally(hit, a.counts(p)), no), lambda p: lambda no: cong(lambda hit: tally(hit, a.owners(p)), no),
                    filled, quiet_put(
                        a.live, m, m, v, Count(nonneg(suc(a.counts(v)))), lambda b: lambda o: lambda _: Refl(), named_is_live(a, v, reach, good)
                    ), move_good(a, Acquire(v), good, named_is_live(a, v, reach, good)),
                    lambda b: lambda lives: lambda _: more_count(a, m, v, counts, b, lives), shown,
                ),
            )


# -- a count less ------------------------------------------------------------

def counted_owner(n: Nat, owners: Nat, named: Nat, held: Bool, exact: Eq[n, counted(owners, named, held)], some: Eq[1 <= owners, True]) -> Eq[1 <= n, True]:
    match held:
        case True:
            return linear(exact, some)
        case False:
            return linear(exact, some)


def owned_count(a: Heap, v: Nat, good: Sound[a], owner: Eq[1 <= a.owners(v), True]) -> Eq[1 <= a.counts(v), True]:
    match good:
        case Good(exact, _, _, _, _, _):
            return counted_owner(a.counts(v), a.owners(v), into(a.edges, v), a.held(v), exact(v), owner)


def owned_live(a: Heap, v: Nat, good: Sound[a], owner: Eq[1 <= a.owners(v), True]) -> Eq[a.live(v), True]:
    match good:
        case Good(_, _, _, owned, _, _):
            return owned(v)(owner)


def less_count(
    a: Heap, m: Memory, v: Nat, some: Eq[1 <= a.counts(v), True], counts: Counts(a, m, Nil()), b: Nat, lives: Eq[a.live(b), True],
) -> Eq[put(m, At(v, 0), 0, Count(nonneg(a.counts(v)) - nonneg(1))).heap(b)(0), Count(nonneg(lower(v == b, a.counts(b))))]:
    match look(b == v):
        case Inl(yes):
            match nat_eq_true(b, v, yes):
                case Refl():
                    return trans(put_here(m, v, Count(nonneg(a.counts(v)) - nonneg(1))), trans(
                        cong(lambda i: Count(i), one_less(a.counts(v), some)),
                        sym(cong(lambda hit: Count(nonneg(lower(hit, a.counts(v)))), nat_eq_refl(v))),
                    ))
        case Inr(no):
            return trans(put_elsewhere(m, v, Count(nonneg(a.counts(v)) - nonneg(1)), b, no), trans(
                counts(b)(lives)(lambda y: lambda t: in_none(b, y, t)), sym(cong(lambda hit: Count(nonneg(lower(hit, a.counts(b)))), turned(b, v, no)))
            ))


def takes_one_off(m: Memory, n: Nat) -> Eq[minus(m, Number(nonneg(n)), Number(nonneg(1))), Done(m, Number(nonneg(n) - nonneg(1)))]:
    return Refl()


def is_last(m: Memory, n: Nat) -> Eq[is_number(m, Number(nonneg(n)), 1), Done(m, n == 1)]:
    return Refl()


def gives_one_up(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, owner: Eq[1 <= a.owners(v), True],
    several: Eq[a.counts(v) == 1, False], filled: Eq[open(v), False], shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Operation[a, m, open, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, Address(At(v, 0)))]:
    match shown:
        case Shown(good, _, counts, _, _, _, _, _):
            return Operates(
                perform(a, Release(v)), put(m, At(v, 0), 0, Count(nonneg(a.counts(v)) - nonneg(1))), 0, open, home, GivesUp(v, owner, several, Rests()),
                lambda _: step(
                    loads(m, v, 0, Count(nonneg(a.counts(v))), Number(nonneg(a.counts(v))), counts(v)(owned_live(a, v, good, owner))(
                        lambda y: lambda t: in_none(v, y, t)
                    ), Refl()), step(is_last(m, a.counts(v)), branch(cong(lambda last: not last, several), step(takes_one_off(m, a.counts(v)), step(
                        stores_word(
                            m, v, 0, 0, Number(nonneg(a.counts(v)) - nonneg(1)), Count(nonneg(a.counts(v))), counts(v)(owned_live(a, v, good, owner))(
                                lambda y: lambda t: in_none(v, y, t)
                            ), Refl()
                        ), Refl()
                    ))))
                ), recounted(
                    a, m, put(m, At(v, 0), 0, Count(nonneg(a.counts(v)) - nonneg(1))), open, home, empty, pools, lowered(a.owners, v), lowered(a.counts, v),
                    v, lambda p: lambda no: cong(lambda hit: lower(hit, a.counts(p)), no),
                    lambda p: lambda no: cong(lambda hit: lower(hit, a.owners(p)), no), filled, quiet_put(
                        a.live, m, m, v, Count(nonneg(a.counts(v)) - nonneg(1)), lambda b: lambda o: lambda _: Refl(), owned_live(a, v, good, owner)
                    ), move_good(a, Release(v), good, owner),
                    lambda b: lambda lives: lambda _: less_count(a, m, v, owned_count(a, v, good, owner), counts, b, lives), shown,
                ),
            )


def less_than_next(n: Nat) -> Eq[n + 0 < suc(n), True]:
    return linear()


def none_open(open: Fn[Nat, Bool], y: Nat, t: Member[y, Nil()]) -> Eq[open(y), False]:
    return impossible(t)


def ends_it(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, owner: Eq[1 <= a.owners(v), True],
    last: Eq[a.counts(v) == 1, True], filled: Eq[open(v), False], shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Operation[a, m, open, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, Address(At(v, 0)))]:
    match shown:
        case Shown(good, bare, counts, _, _, _, _, _):
            match it_ends(
                suc(many(a.edges)), w, h, a, m, open, home, empty, pools, v, Nil(), Number(nonneg(0)),
                InLine(IsSingle(nat_eq_true(a.counts(v), 1, last), owner, bare(v)), lambda y: lambda t: in_none(v, y, t), Nobody()), filled,
                lambda y: lambda t: none_open(open, y, t), NobodyWaits(), shown, less_than_next(many(a.edges)),
            ):
                case ItEnded(then, after, steps, opened, home2, ends, runs, shown2):
                    return Operates(
                        then, after, steps, opened, home2, EndsOne(v, owner, nat_eq_true(a.counts(v), 1, last), then, ends, Rests()), lambda spare: step(
                            loads(m, v, 0, Count(nonneg(a.counts(v))), Number(nonneg(a.counts(v))), counts(v)(owned_live(a, v, good, owner))(
                                lambda y: lambda t: in_none(v, y, t)
                            ), Refl()),
                            step(is_last(m, a.counts(v)), otherwise(cong(lambda last: not last, last), step(runs(spare), Refl()))),
                        ), shown2,
                    )


def releases(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, owner: Eq[1 <= a.owners(v), True],
    filled: Eq[open(v), False], shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Operation[a, m, open, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, Address(At(v, 0)))]:
    """``release`` of an object that the code owns is ``Release``, or the end of all that this was the last count of."""
    match look(a.counts(v) == 1):
        case Inl(last):
            return ends_it(w, h, a, m, open, home, empty, pools, v, owner, last, filled, shown)
        case Inr(several):
            return gives_one_up(w, h, a, m, open, home, empty, pools, v, owner, several, filled, shown)


# -- a constant of the language ----------------------------------------------

def retains_constant(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, x: Word, constant: Eq[word_plain(x), False],
    shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Operation[a, m, open, empty, pools, lambda _: retain(w, h, m, empty, pools, x)]:
    return Operates(a, m, 0, open, home, Rests(), lambda _: otherwise(constant, Refl()), shown)


def releases_constant(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, x: Word, constant: Eq[word_plain(x), False],
    shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Operation[a, m, open, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, x)]:
    return Operates(a, m, 0, open, home, Rests(), lambda _: otherwise(constant, Refl()), shown)
