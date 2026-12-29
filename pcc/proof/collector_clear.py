"""``_collect`` clears the slots of the dead objects and lowers the counts of the live ones they named."""
from __future__ import annotations

from pcc.proof.collector_disposal_kind import deferred_kind

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_refl, nat_eq_true, not_of_false, not_of_true, suc_add, zero_add
from pcc.proof.collection import tally
from pcc.proof.collector_batch import at, inside_array, length, next_size, past_array
from pcc.proof.collector_disposal_source import (
    collect_clear_loop1, pcc_gc_backend0_clear_referents, pcc_gc_backend0_clear_slot, pcc_gc_backend0_is_unreachable,
)
from pcc.proof.collector_ground import (
    Apart, Ground, Keeps, Kept, Parted, Site, emptied, last_or, recounted, restated, touched,
)
from pcc.proof.collector_hold import (
    Spread, SpreadBlank, SpreadEnd, SpreadGone, SpreadObject, link_now, names_object, over, own_now, state_now, tests_gone, tests_node,
    thing_of,
)
from pcc.proof.collector_refinement import (
    Index, Indexed, Layout, and_left_false, both_false, branch, chosen, covered, in_collection_result, look, one_if, otherwise, reads_count,
    reads_flags, reads_ptr, step, stores_count, stores_state, true_is_false,
)
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_source import in_collection
from pcc.proof.collector_verdict import at_other, at_same
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Field, Flags, Global, Link, Memory, Null, Out, Ptr, Slot, State, World, bind, cell, flags_and, flags_not, is_null, is_tagged, load_i32,
    load_number, load_ptr, put, release, same_kind, store, visit_slots,
)
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, Tt, Unit, absurd, cong, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


def dead(k: Layout, active: Flags, g: Fn[Nat, Flags], v: Nat) -> Bool:
    """The verdict covers the object and left it without a mark."""
    return covered(k, active, g, v) and unmarked(g(v))


def frees(k: Layout, active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], v: Nat) -> Bool:
    """The collection frees the object itself. A dead class dies by its count instead."""
    return dead(k, active, g, v) and not (deferred_kind(kind(v)))


# -- the test for a dead child -----------------------------------------------

def as_one(m: Memory, b: Bool) -> Eq[Done(m, nonneg(1)) if b else Done(m, nonneg(0)), Done(m, one_if(b))]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def ask_node(w: World, m: Memory, node: Ptr) -> Out[Int]:
    """The source's question about a node."""
    return bind(in_collection(w, m, node), lambda m: lambda t: Done(m, nonneg(0)) if t == nonneg(0) else bind(
        load_i32(m, node, 16), lambda m: lambda f: Done(m, nonneg(1)) if unmarked(f) else Done(m, nonneg(0))
    ))


def asks_node(w: World, m: Memory, p: Ptr, q: Ptr, e: Eq[p, q]) -> Eq[ask_node(w, m, p), ask_node(w, m, q)]:
    return cong(lambda x: ask_node(w, m, x), e)


def answers_test(m: Memory, covers: Bool, f: Flags, n: Nat, state: Eq[m.heap(n)(16), State(f)]) -> Eq[
    Done(m, nonneg(0)) if one_if(covers) == nonneg(0) else bind(
        load_i32(m, At(n, 0), 16), lambda m: lambda t: Done(m, nonneg(1)) if unmarked(t) else Done(m, nonneg(0))
    ),
    Done(m, one_if(covers and unmarked(f))),
]:
    match covers:
        case False:
            return Refl()
        case True:
            return step(reads_flags(m, At(n, 0), 16, f, state), as_one(m, unmarked(f)))


def is_dead(
    w: World, k: Layout, active: Flags, g: Fn[Nat, Flags], m: Memory, c: Nat, index: Indexed[w, k],
    states: Pi[Nat, lambda v: Fn[Eq[k.tracked(v), True], Eq[m.heap(k.node(v))(16), State(g(v))]]],
    subset: Eq[m.globals(0), State(active)],
) -> Eq[pcc_gc_backend0_is_unreachable(w, m, At(c, 0)), Done(m, one_if(dead(k, active, g, c)))]:
    match index, look(k.tracked(c)):
        case (Index(find, _, _, _, _), Inl(t)):
            return trans(
                asks_node(w, m, w.node_of(At(c, 0)), At(k.node(c), 0), find(c)(t)),
                trans(
                    step(in_collection_result(w, m, k.node(c), 0, g(c), active, states(c)(t), subset), answers_test(
                        m, chosen(active, g(c)), g(c), k.node(c), states(c)(t)
                    )),
                    cong(lambda b: Done(m, one_if((b and chosen(active, g(c))) and unmarked(g(c)))), sym(t)),
                ),
            )
        case (Index(_, miss, _, _, _), Inr(no)):
            return trans(
                asks_node(w, m, w.node_of(At(c, 0)), Null(), miss(c)(no)),
                cong(lambda b: Done(m, one_if((b and chosen(active, g(c))) and unmarked(g(c)))), sym(no)),
            )


# -- each slot is visited once -----------------------------------------------

def cut(s: Ground, done: Fn[Nat, Nat, Bool]) -> Ground:
    """The slots in ``done`` are cleared already."""
    return Site(s.w, s.k, s.thing, lambda b: lambda o: s.spot(b)(o) and done(b)(o), s.base)


def plus(done: Fn[Nat, Nat, Bool], b: Nat, o: Nat) -> Fn[Nat, Nat, Bool]:
    return lambda c: lambda p: done(c)(p) or (c == b and p == o)


class Cuts[s: Ground, done: Fn[Nat, Nat, Bool], slots: List[Slot], kids: List[Nat], end: Fn[Nat, Nat, Bool]](Data):
    """The owned slots of a list are not in ``done`` and come once; ``kids`` are the objects that they name."""


@dataclass(frozen=True)
class CutEnd[s: Ground, done: Fn[Nat, Nat, Bool]](Cuts[s, done, Nil(), Nil(), done]):
    pass


@dataclass(frozen=True)
class CutOther[s: Ground, done: Fn[Nat, Nat, Bool], place: Ptr, role: Int, slots: List[Slot], kids: List[Nat], end: Fn[Nat, Nat, Bool]](
    Cuts[s, done, Cons(Field(place, role), slots), kids, end]
):
    """The class of an object, its bases and borrowed slots stay."""
    other: Eq[role == nonneg(1), False]
    more: Cuts[s, done, slots, kids, end]


@dataclass(frozen=True)
class CutPlain[
    s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, o: Nat, role: Int, slots: List[Slot], kids: List[Nat], end: Fn[Nat, Nat, Bool],
](Cuts[s, done, Cons(Field(At(b, o), role), slots), kids, end]):
    """An owned slot that names no counted object."""
    q: Ptr
    owned: Eq[role == nonneg(1), True]
    here: Eq[s.spot(b)(o), True]
    fresh: Eq[done(b)(o), False]
    word: Eq[s.base.heap(b)(o), Link(q)]
    plain: Eq[is_null(q) or is_tagged(q), True]
    more: Cuts[s, plus(done, b, o), slots, kids, end]


@dataclass(frozen=True)
class CutChild[
    s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, o: Nat, role: Int, c: Nat, slots: List[Slot], kids: List[Nat], end: Fn[Nat, Nat, Bool],
](Cuts[s, done, Cons(Field(At(b, o), role), slots), Cons(c, kids), end]):
    owned: Eq[role == nonneg(1), True]
    here: Eq[s.spot(b)(o), True]
    fresh: Eq[done(b)(o), False]
    word: Eq[s.base.heap(b)(o), Link(At(c, 0))]
    thing: Eq[s.thing(c), True]
    more: Cuts[s, plus(done, b, o), slots, kids, end]


def and_left(a: Bool, b: Bool, e: Eq[a and b, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return e


def second_false(a: Bool, b: Bool, e: Eq[b, False]) -> Eq[a and b, False]:
    match a:
        case True:
            return e
        case False:
            return Refl()


def cut_apart(s: Ground, done: Fn[Nat, Nat, Bool], apart: Parted[s]) -> Parted[cut(s, done)]:
    match apart:
        case Apart(index, things, nodes, clean, counts):
            return Apart(
                index, things, nodes,
                lambda b: lambda o: lambda e: clean(b)(o)(and_left(s.spot(b)(o), done(b)(o), e)),
                lambda b: lambda o: lambda e: counts(b)(o)(and_left(s.spot(b)(o), done(b)(o), e)),
            )


def fewer(a: Bool, x: Bool, y: Bool, e: Eq[a and y, False], less: Fn[Eq[y, False], Eq[x, False]]) -> Eq[a and x, False]:
    match a:
        case False:
            return Refl()
        case True:
            return less(e)


def yes_is_no(e: Eq[True, False]) -> Empty:
    return impossible(e)


def rest_false(a: Bool, b: Bool, e: Eq[a or b, False]) -> Eq[b, False]:
    match a:
        case True:
            return absurd(yes_is_no(e))
        case False:
            return e


def head_false(a: Bool, b: Bool, e: Eq[a or b, False]) -> Eq[a, False]:
    match a:
        case True:
            return e
        case False:
            return Refl()


def free_before(s: Ground, done: Fn[Nat, Nat, Bool], c: Nat, p: Nat, b: Nat, o: Nat, e: Eq[
    touched(cut(s, plus(done, c, p)), b, o), False
]) -> Eq[touched(cut(s, done), b, o), False]:
    return both_false(
        s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or (s.spot(b)(o) and done(b)(o)),
        head_false(s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or (s.spot(b)(o) and (done(b)(o) or (b == c and o == p))), e),
        both_false(
            s.thing(b) and o == 0, s.spot(b)(o) and done(b)(o),
            head_false(s.thing(b) and o == 0, s.spot(b)(o) and (done(b)(o) or (b == c and o == p)), rest_false(
                s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or (s.spot(b)(o) and (done(b)(o) or (b == c and o == p))), e
            )),
            fewer(
                s.spot(b)(o), done(b)(o), done(b)(o) or (b == c and o == p),
                rest_false(s.thing(b) and o == 0, s.spot(b)(o) and (done(b)(o) or (b == c and o == p)), rest_false(
                    s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or (s.spot(b)(o) and (done(b)(o) or (b == c and o == p))), e
                )),
                lambda f: head_false(done(b)(o), b == c and o == p, f),
            ),
        ),
    )


def older(a: Bool, d: Bool, x: Bool, e: Eq[a and (d or x), True], no: Eq[x, False]) -> Eq[a and d, True]:
    match a, d:
        case (False, _):
            return e
        case (True, True):
            return Refl()
        case (True, False):
            return trans(sym(no), e)


def slot_free(
    s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, o: Nat, apart: Parted[s], here: Eq[s.spot(b)(o), True],
    fresh: Eq[done(b)(o), False],
) -> Eq[touched(cut(s, done), b, o), False]:
    """A slot that waits for its turn has the word from the start."""
    match apart:
        case Apart(_, _, _, clean, counts):
            return both_false(
                s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or (s.spot(b)(o) and done(b)(o)),
                and_left_false(s.k.is_node(b), o == 16, clean(b)(o)(here)),
                both_false(
                    s.thing(b) and o == 0, s.spot(b)(o) and done(b)(o), counts(b)(o)(here),
                    second_false(s.spot(b)(o), done(b)(o), fresh),
                ),
            )


def cleared(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, b: Nat, o: Nat, apart: Parted[s],
    kept: Kept[cut(s, done), g, counts, m], here: Eq[s.spot(b)(o), True], fresh: Eq[done(b)(o), False],
) -> Kept[cut(s, plus(done, b, o)), g, counts, put(m, At(b, o), 0, Link(Null()))]:
    match kept:
        case Keeps(states, counted, same, names, next, empty):
            return emptied(
                cut(s, plus(done, b, o)), g, counts, m, b, o, cut_apart(s, plus(done, b, o), apart), states, counted,
                lambda c: lambda p: lambda e: same(c)(p)(free_before(s, done, b, o, c, p, e)), names, next,
                lambda c: lambda p: lambda slot: lambda other: empty(c)(p)(
                    older(s.spot(c)(p), done(c)(p), c == b and p == o, slot, other)
                ),
                both(here, last_or(done(b)(o), b == b and o == o, both(nat_eq_refl(b), nat_eq_refl(o)))),
            )


# -- the counts --------------------------------------------------------------

def drop(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], kids: List[Nat]) -> Fn[Nat, Nat]:
    """One count less for each live child."""
    match kids:
        case Nil():
            return counts
        case Cons(c, rest):
            return drop(d, counts if d(c) else at(c, monus(counts(c), 1), counts), rest)


def refs_to(v: Nat, kids: List[Nat]) -> Nat:
    match kids:
        case Nil():
            return 0
        case Cons(c, rest):
            return tally(v == c, refs_to(v, rest))


def Pays(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], kids: List[Nat]) -> Type:
    """A live child has a count for each reference that is cleared."""
    return Pi[Nat, lambda v: Fn[Eq[d(v), False], Eq[refs_to(v, kids) <= counts(v), True]]]


def one_paid(a: Bool, n: Nat, c: Nat, e: Eq[tally(a, n) <= c, True], yes: Eq[a, True]) -> Eq[0 < c, True]:
    match yes:
        case Refl():
            return linear(e)


def under_one(n: Nat, c: Nat, e: Eq[suc(n) <= c, True]) -> Eq[n <= monus(c, 1), True]:
    match c:
        case 0:
            return impossible(e)
        case _:
            return e


def paid_less(a: Bool, n: Nat, c: Nat, x: Nat, e: Eq[tally(a, n) <= c, True], same: Fn[Eq[a, True], Eq[x, c]]) -> Eq[
    n <= (monus(x, 1) if a else c), True
]:
    match a:
        case False:
            return e
        case True:
            return subst(lambda y: Eq[n <= monus(y, 1), True], sym(same(Refl())), under_one(n, c, e))


def paid_dead(a: Bool, n: Nat, c: Nat, e: Eq[tally(a, n) <= c, True]) -> Eq[n <= c, True]:
    match a:
        case False:
            return e
        case True:
            return linear(e)


def spends(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], c: Nat) -> Fn[Nat, Nat]:
    return counts if d(c) else at(c, monus(counts(c), 1), counts)


def same_at[A: Type](f: Fn[Nat, A], u: Nat, v: Nat, e: Eq[v == u, True]) -> Eq[f(u), f(v)]:
    return sym(cong(lambda x: f(x), nat_eq_true(v, u, e)))


def spends_dead(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], c: Nat, e: Eq[d(c), True]) -> Eq[spends(d, counts, c), counts]:
    return branch(e, Refl())


def spends_live(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], c: Nat, e: Eq[d(c), False]) -> Eq[
    spends(d, counts, c), at(c, monus(counts(c), 1), counts)
]:
    return otherwise(e, Refl())


def enough(f: Fn[Nat, Nat], v: Nat, rest: List[Nat]) -> Type:
    return Eq[refs_to(v, rest) <= f(v), True]


def pays_next(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], c: Nat, rest: List[Nat], pays: Pays(d, counts, Cons(c, rest))) -> Pays(
    d, spends(d, counts, c), rest
):
    match look(d(c)):
        case Inl(gone):
            return lambda v: lambda e: subst(
                lambda f: enough(f, v, rest), sym(spends_dead(d, counts, c, gone)),
                paid_dead(v == c, refs_to(v, rest), counts(v), pays(v)(e)),
            )
        case Inr(live):
            return lambda v: lambda e: subst(
                lambda f: enough(f, v, rest), sym(spends_live(d, counts, c, live)),
                paid_less(v == c, refs_to(v, rest), counts(v), counts(c), pays(v)(e), lambda same: same_at(counts, c, v, same)),
            )


def can_pay(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], c: Nat, rest: List[Nat], pays: Pays(d, counts, Cons(c, rest)), live: Eq[
    d(c), False
]) -> Eq[0 < counts(c), True]:
    return one_paid(c == c, refs_to(c, rest), counts(c), pays(c)(live), nat_eq_refl(c))


# -- one slot ----------------------------------------------------------------

def inner_verdict(m: Memory, c: Nat, d: Bool, n: Int, tag: Eq[m.heap(c)(8), Count(n)]) -> Eq[
    bind(load_number(m, At(c, 0), 8), lambda m: lambda tag: Done(m, not (deferred_kind(tag)))) if not (one_if(d) == nonneg(0))
    else Done(m, False),
    Done(m, d and not (deferred_kind(n))),
]:
    match d:
        case False:
            return Refl()
        case True:
            return step(reads_count(m, At(c, 0), 8, n, tag), Refl())


def let_go(w: World, m: Memory, child: Ptr) -> Out[Unit]:
    """What the source does with the object that a cleared slot named."""
    return Done(m, Tt()) if is_null(child) or is_tagged(child) else bind(
        pcc_gc_backend0_is_unreachable(w, m, child), lambda m: lambda t: bind(
            bind(load_number(m, child, 8), lambda m: lambda tag: Done(m, not (deferred_kind(tag)))) if not (t == nonneg(0))
            else Done(m, False),
            lambda m: lambda b: Done(m, Tt()) if b else bind(release(m, child), lambda m: lambda _: Done(m, Tt())),
        )
    )


def by_answer(
    m: Memory, p: Ptr, a: Bool, b: Bool, end: Out[Unit], e: Eq[a, b],
    rest: Eq[Done(m, Tt()) if b else bind(release(m, p), lambda m: lambda _: Done(m, Tt())), end],
) -> Eq[Done(m, Tt()) if a else bind(release(m, p), lambda m: lambda _: Done(m, Tt())), end]:
    match e:
        case Refl():
            return rest


def then_goes(
    w: World, m: Memory, c: Nat, d: Bool, n: Int, b: Bool, end: Out[Unit],
    test: Eq[pcc_gc_backend0_is_unreachable(w, m, At(c, 0)), Done(m, one_if(d))], tag: Eq[m.heap(c)(8), Count(n)],
    e: Eq[d and not (deferred_kind(n)), b],
    rest: Eq[Done(m, Tt()) if b else bind(release(m, At(c, 0)), lambda m: lambda _: Done(m, Tt())), end],
) -> Eq[let_go(w, m, At(c, 0)), end]:
    return step(test, step(inner_verdict(m, c, d, n, tag), by_answer(m, At(c, 0), d and not (deferred_kind(n)), b, end, e, rest)))


def releases(m: Memory, c: Nat, n: Nat, e: Eq[m.heap(c)(0), Count(nonneg(n))], some: Eq[0 < n, True]) -> Eq[
    release(m, At(c, 0)), Done(put(m, At(c, 0), 0, Count(nonneg(monus(n, 1)))), Tt())
]:
    match n:
        case 0:
            return impossible(some)
        case _:
            return step(reads_count(m, At(c, 0), 0, nonneg(n), e), stores_count(m, At(c, 0), 0, nonneg(n), nonneg(n - 1), e))


def lets_live(
    w: World, m: Memory, c: Nat, n: Nat, d: Bool, tag: Int, test: Eq[pcc_gc_backend0_is_unreachable(w, m, At(c, 0)), Done(m, one_if(d))],
    kind: Eq[m.heap(c)(8), Count(tag)], stays: Eq[d and not (deferred_kind(tag)), False], e: Eq[m.heap(c)(0), Count(nonneg(n))],
    some: Eq[0 < n, True],
) -> Eq[let_go(w, m, At(c, 0)), Done(put(m, At(c, 0), 0, Count(nonneg(monus(n, 1)))), Tt())]:
    return then_goes(
        w, m, c, d, tag, False, Done(put(m, At(c, 0), 0, Count(nonneg(monus(n, 1)))), Tt()), test, kind, stays,
        step(releases(m, c, n, e, some), Refl()),
    )


def lets_dead(
    w: World, m: Memory, c: Nat, d: Bool, tag: Int, test: Eq[pcc_gc_backend0_is_unreachable(w, m, At(c, 0)), Done(m, one_if(d))],
    kind: Eq[m.heap(c)(8), Count(tag)], goes: Eq[d and not (deferred_kind(tag)), True],
) -> Eq[let_go(w, m, At(c, 0)), Done(m, Tt())]:
    return then_goes(w, m, c, d, tag, True, Done(m, Tt()), test, kind, goes, Refl())


def stores_link(m: Memory, b: Nat, o: Nat, p: Ptr, q: Ptr, e: Eq[m.heap(b)(o), Link(p)]) -> Eq[
    store(m, At(b, o), 0, Link(q)), Done(put(m, At(b, o), 0, Link(q)), Tt())
]:
    return branch(cong(lambda c: same_kind(c, Link(q)), e), Refl())


def slot_goes(
    w: World, m: Memory, b: Nat, o: Nat, role: Int, q: Ptr, after: Memory, owned: Eq[role == nonneg(1), True],
    word: Eq[m.heap(b)(o), Link(q)], goes: Eq[let_go(w, put(m, At(b, o), 0, Link(Null())), q), Done(after, Tt())],
) -> Eq[pcc_gc_backend0_clear_slot(w, m, At(b, o), role, Null()), Done(after, Tt())]:
    return otherwise(not_of_true(role == nonneg(1), owned), step(reads_ptr(m, At(b, o), 0, q, word), step(
        stores_link(m, b, o, q, Null(), word), goes
    )))


def slot_stays(w: World, m: Memory, place: Ptr, role: Int, other: Eq[role == nonneg(1), False]) -> Eq[
    pcc_gc_backend0_clear_slot(w, m, place, role, Null()), Done(m, Tt())
]:
    return branch(not_of_false(role == nonneg(1), other), Refl())


# -- the slots of one object -------------------------------------------------

class Cleared[s: Ground, end: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], out: Out[Unit]](Data):
    """``out`` is a normal end with the slots of ``end`` cleared and these counts."""


@dataclass(frozen=True)
class Clears[s: Ground, end: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], out: Out[Unit]](
    Cleared[s, end, g, counts, out]
):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    kept: Kept[cut(s, end), g, counts, after]


def clear_all(w: World, m: Memory, slots: List[Slot]) -> Out[Unit]:
    return visit_slots(lambda m: lambda slot: lambda role: pcc_gc_backend0_clear_slot(w, m, slot, role, Null()), m, slots)


def clears_first(
    s: Ground, end: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], less: Fn[Nat, Nat], out: Out[Unit],
    rest: Out[Unit], runs: Eq[out, rest], same: Eq[counts, less], more: Cleared[s, end, g, less, rest],
) -> Cleared[s, end, g, counts, out]:
    match runs, same:
        case (Refl(), Refl()):
            return more


def waits(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, b: Nat, o: Nat, q: Ptr,
    apart: Parted[s], kept: Kept[cut(s, done), g, counts, m], here: Eq[s.spot(b)(o), True], fresh: Eq[done(b)(o), False],
    word: Eq[s.base.heap(b)(o), Link(q)],
) -> Eq[m.heap(b)(o), Link(q)]:
    return link_now(cut(s, done), g, counts, m, b, o, Link(q), kept, slot_free(s, done, b, o, apart, here, fresh), word)


def cut_free(s: Ground, done: Fn[Nat, Nat, Bool], b: Nat, o: Nat, e: Eq[touched(s, b, o), False]) -> Eq[
    touched(cut(s, done), b, o), False
]:
    return both_false(
        s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or (s.spot(b)(o) and done(b)(o)),
        head_false(s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or s.spot(b)(o), e),
        both_false(
            s.thing(b) and o == 0, s.spot(b)(o) and done(b)(o),
            head_false(s.thing(b) and o == 0, s.spot(b)(o), rest_false(
                s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or s.spot(b)(o), e
            )),
            and_left_false(s.spot(b)(o), done(b)(o), rest_false(s.thing(b) and o == 0, s.spot(b)(o), rest_false(
                s.k.is_node(b) and o == 16, (s.thing(b) and o == 0) or s.spot(b)(o), e
            ))),
        ),
    )


class Tagged[s: Ground, kind: Fn[Nat, Int]](Data):
    """The type tag of each object, which the disposal reads and never changes."""


@dataclass(frozen=True)
class Tags[s: Ground, kind: Fn[Nat, Int]](Tagged[s, kind]):
    word: Pi[Nat, lambda v: Fn[Eq[s.thing(v), True], Eq[s.base.heap(v)(8), Count(kind(v))]]]
    bare: Pi[Nat, lambda v: Fn[Eq[s.thing(v), True], Eq[touched(s, v, 8), False]]]


def tag_now(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory, c: Nat,
    kept: Kept[cut(s, done), g, counts, m], tags: Tagged[s, kind], thing: Eq[s.thing(c), True],
) -> Eq[m.heap(c)(8), Count(kind(c))]:
    match tags:
        case Tags(word, bare):
            return link_now(
                cut(s, done), g, counts, m, c, 8, Count(kind(c)), kept, cut_free(s, done, c, 8, bare(c)(thing)), word(c)(thing)
            )


def dead_child(
    s: Ground, done: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, c: Nat,
    apart: Parted[s], kept: Kept[cut(s, done), g, counts, m], subset: Eq[s.base.globals(0), State(active)],
) -> Eq[pcc_gc_backend0_is_unreachable(s.w, m, At(c, 0)), Done(m, one_if(dead(s.k, active, g, c)))]:
    match apart, kept:
        case (Apart(index, _, _, _, _), Keeps(states, _, _, names, _, _)):
            return is_dead(s.w, s.k, active, g, m, c, index, states, trans(names(0), subset))


def clears_slots(
    s: Ground, done: Fn[Nat, Nat, Bool], end: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory,
    slots: List[Slot], kids: List[Nat], apart: Parted[s], kept: Kept[cut(s, done), g, counts, m],
    subset: Eq[s.base.globals(0), State(active)], tags: Tagged[s, kind], cuts: Cuts[s, done, slots, kids, end],
    pays: Pays(lambda v: frees(s.k, active, g, kind, v), counts, kids),
) -> Cleared[s, end, g, drop(lambda v: frees(s.k, active, g, kind, v), counts, kids), clear_all(s.w, m, slots)]:
    match slots, cuts:
        case (Nil(), CutEnd()):
            return Clears(m, Refl(), kept)
        case (Cons(Field(place, role), rest), CutOther(other, more)):
            return clears_first(
                s, end, g, drop(lambda v: frees(s.k, active, g, kind, v), counts, kids),
                drop(lambda v: frees(s.k, active, g, kind, v), counts, kids), clear_all(s.w, m, Cons(Field(place, role), rest)),
                clear_all(s.w, m, rest), step(slot_stays(s.w, m, place, role, other), Refl()), Refl(),
                clears_slots(s, done, end, active, g, kind, counts, m, rest, kids, apart, kept, subset, tags, more, pays),
            )
        case (Cons(Field(At(b, o), role), rest), CutPlain(q, owned, here, fresh, word, plain, more)):
            return clears_first(
                s, end, g, drop(lambda v: frees(s.k, active, g, kind, v), counts, kids),
                drop(lambda v: frees(s.k, active, g, kind, v), counts, kids), clear_all(s.w, m, Cons(Field(At(b, o), role), rest)),
                clear_all(s.w, put(m, At(b, o), 0, Link(Null())), rest),
                step(slot_goes(
                    s.w, m, b, o, role, q, put(m, At(b, o), 0, Link(Null())), owned,
                    waits(s, done, g, counts, m, b, o, q, apart, kept, here, fresh, word), branch(plain, Refl()),
                ), Refl()), Refl(),
                clears_slots(
                    s, plus(done, b, o), end, active, g, kind, counts, put(m, At(b, o), 0, Link(Null())), rest, kids, apart,
                    cleared(s, done, g, counts, m, b, o, apart, kept, here, fresh), subset, tags, more, pays,
                ),
            )
        case (Cons(Field(At(b, o), role), rest), CutChild(owned, here, fresh, word, thing, more)):
            match kids:
                case Cons(c, others):
                    match look(frees(s.k, active, g, kind, c)), cleared(s, done, g, counts, m, b, o, apart, kept, here, fresh):
                        case (Inl(gone), Keeps(states, counted, same, names, next, empty)):
                            return clears_first(
                                s, end, g, drop(lambda v: frees(s.k, active, g, kind, v), counts, Cons(c, others)),
                                drop(lambda v: frees(s.k, active, g, kind, v), counts, others),
                                clear_all(s.w, m, Cons(Field(At(b, o), role), rest)),
                                clear_all(s.w, put(m, At(b, o), 0, Link(Null())), rest),
                                step(slot_goes(
                                    s.w, m, b, o, role, At(c, 0), put(m, At(b, o), 0, Link(Null())), owned,
                                    waits(s, done, g, counts, m, b, o, At(c, 0), apart, kept, here, fresh, word),
                                    lets_dead(
                                        s.w, put(m, At(b, o), 0, Link(Null())), c, dead(s.k, active, g, c), kind(c), dead_child(
                                            s, plus(done, b, o), active, g, counts, put(m, At(b, o), 0, Link(Null())), c, apart,
                                            Keeps(states, counted, same, names, next, empty), subset,
                                        ),
                                        tag_now(
                                            s, plus(done, b, o), g, kind, counts, put(m, At(b, o), 0, Link(Null())), c,
                                            Keeps(states, counted, same, names, next, empty), tags, thing,
                                        ), gone,
                                    ),
                                ), Refl()),
                                cong(lambda f: drop(lambda v: frees(s.k, active, g, kind, v), f, others), spends_dead(lambda v: frees(s.k, active, g, kind, v), counts, c, gone)),
                                clears_slots(
                                    s, plus(done, b, o), end, active, g, kind, counts, put(m, At(b, o), 0, Link(Null())), rest,
                                    others, apart, Keeps(states, counted, same, names, next, empty), subset, tags, more,
                                    subst(
                                        lambda f: Pays(lambda v: frees(s.k, active, g, kind, v), f, others), spends_dead(lambda v: frees(s.k, active, g, kind, v), counts, c, gone),
                                        pays_next(lambda v: frees(s.k, active, g, kind, v), counts, c, others, pays),
                                    ),
                                ),
                            )
                        case (Inr(live), Keeps(states, counted, same, names, next, empty)):
                            return clears_first(
                                s, end, g, drop(lambda v: frees(s.k, active, g, kind, v), counts, Cons(c, others)),
                                drop(lambda v: frees(s.k, active, g, kind, v), at(c, monus(counts(c), 1), counts), others),
                                clear_all(s.w, m, Cons(Field(At(b, o), role), rest)),
                                clear_all(
                                    s.w,
                                    put(put(m, At(b, o), 0, Link(Null())), At(c, 0), 0, Count(nonneg(monus(counts(c), 1)))), rest,
                                ),
                                step(slot_goes(
                                    s.w, m, b, o, role, At(c, 0),
                                    put(put(m, At(b, o), 0, Link(Null())), At(c, 0), 0, Count(nonneg(monus(counts(c), 1)))), owned,
                                    waits(s, done, g, counts, m, b, o, At(c, 0), apart, kept, here, fresh, word),
                                    lets_live(
                                        s.w, put(m, At(b, o), 0, Link(Null())), c, counts(c), dead(s.k, active, g, c), kind(c), dead_child(
                                            s, plus(done, b, o), active, g, counts, put(m, At(b, o), 0, Link(Null())), c, apart,
                                            Keeps(states, counted, same, names, next, empty), subset,
                                        ),
                                        tag_now(
                                            s, plus(done, b, o), g, kind, counts, put(m, At(b, o), 0, Link(Null())), c,
                                            Keeps(states, counted, same, names, next, empty), tags, thing,
                                        ), live,
                                        counted(c)(thing), can_pay(
                                            lambda v: frees(s.k, active, g, kind, v), counts, c, others, pays, live
                                        ),
                                    ),
                                ), Refl()),
                                cong(lambda f: drop(lambda v: frees(s.k, active, g, kind, v), f, others), spends_live(lambda v: frees(s.k, active, g, kind, v), counts, c, live)),
                                clears_slots(
                                    s, plus(done, b, o), end, active, g, kind, at(c, monus(counts(c), 1), counts),
                                    put(put(m, At(b, o), 0, Link(Null())), At(c, 0), 0, Count(nonneg(monus(counts(c), 1)))), rest,
                                    others, apart,
                                    recounted(
                                        cut(s, plus(done, b, o)), g, counts, put(m, At(b, o), 0, Link(Null())), c,
                                        monus(counts(c), 1), cut_apart(s, plus(done, b, o), apart), Keeps(states, counted, same, names, next, empty), thing,
                                    ),
                                    subset, tags, more,
                                    subst(
                                        lambda f: Pays(lambda v: frees(s.k, active, g, kind, v), f, others), spends_live(lambda v: frees(s.k, active, g, kind, v), counts, c, live),
                                        pays_next(lambda v: frees(s.k, active, g, kind, v), counts, c, others, pays),
                                    ),
                                ),
                            )


# -- the flags of the members ------------------------------------------------

def washed(f: Flags) -> Flags:
    """Without the bits that this collection set: a finalizer ran, weak references may go, the member is held."""
    return flags_and(f, flags_not(Bits(False, False, False, True, True, True, False)))


def washed_unmarked(f: Flags) -> Eq[unmarked(washed(f)), unmarked(f)]:
    match f:
        case Bits(b0, _, _, _, _, _, _):
            match b0:
                case True:
                    return Refl()
                case False:
                    return Refl()


def washed_chosen(active: Flags, f: Flags) -> Eq[chosen(active, washed(f)), chosen(active, f)]:
    match f:
        case Bits(_, _, b2, _, _, _, b6):
            match b2, b6:
                case (True, True):
                    return Refl()
                case (True, False):
                    return Refl()
                case (False, True):
                    return Refl()
                case (False, False):
                    return Refl()


def three(a: Bool, b: Bool, c: Bool, d: Bool, e: Bool, p: Eq[b, d], q: Eq[c, e]) -> Eq[(a and b) and c, (a and d) and e]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def Alike(k: Layout, active: Flags, f: Fn[Nat, Flags], g: Fn[Nat, Flags]) -> Type:
    """The same objects are dead."""
    return Pi[Nat, lambda v: Eq[dead(k, active, g, v), dead(k, active, f, v)]]


def washed_at(test: Fn[Flags, Bool], g: Fn[Nat, Flags], u: Nat, v: Nat, e: Eq[test(washed(g(u))), test(g(u))]) -> Eq[
    test(at(u, washed(g(u)), g)(v)), test(g(v))
]:
    match look(v == u):
        case Inl(same):
            return trans(cong(lambda f: test(f), at_same(u, washed(g(u)), g, v, same)), trans(
                e, cong(lambda x: test(g(x)), sym(nat_eq_true(v, u, same)))
            ))
        case Inr(other):
            return cong(lambda f: test(f), at_other(u, washed(g(u)), g, v, other))


def wash_alike(k: Layout, active: Flags, g: Fn[Nat, Flags], u: Nat) -> Alike(k, active, g, at(u, washed(g(u)), g)):
    return lambda v: three(
        k.tracked(v), chosen(active, at(u, washed(g(u)), g)(v)), unmarked(at(u, washed(g(u)), g)(v)), chosen(active, g(v)),
        unmarked(g(v)), washed_at(lambda f: chosen(active, f), g, u, v, washed_chosen(active, g(u))),
        washed_at(lambda f: unmarked(f), g, u, v, washed_unmarked(g(u))),
    )


# -- the loop over the members -----------------------------------------------

def joined(a: List[Nat], b: List[Nat]) -> List[Nat]:
    match a:
        case Nil():
            return b
        case Cons(c, rest):
            return Cons(c, joined(rest, b))


def kids_of(d: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]]) -> List[Nat]:
    """What the cleared slots of the dead members name, in order."""
    match items:
        case Nil():
            return Nil()
        case Cons(Nothing(), rest):
            return kids_of(d, refs, rest)
        case Cons(Just(u), rest):
            return joined(refs(u), kids_of(d, refs, rest)) if d(u) else kids_of(d, refs, rest)


class Lists[
    s: Ground, refs: Fn[Nat, List[Nat]], d: Fn[Nat, Bool], done: Fn[Nat, Nat, Bool], items: List[Maybe[Nat]], end: Fn[Nat, Nat, Bool],
](Data):
    """The slots of the dead members, one member after the other."""


@dataclass(frozen=True)
class ListsEnd[s: Ground, refs: Fn[Nat, List[Nat]], d: Fn[Nat, Bool], done: Fn[Nat, Nat, Bool]](
    Lists[s, refs, d, done, Nil(), done]
):
    pass


@dataclass(frozen=True)
class ListsNothing[
    s: Ground, refs: Fn[Nat, List[Nat]], d: Fn[Nat, Bool], done: Fn[Nat, Nat, Bool], rest: List[Maybe[Nat]], end: Fn[Nat, Nat, Bool],
](Lists[s, refs, d, done, Cons(Nothing(), rest), end]):
    more: Lists[s, refs, d, done, rest, end]


@dataclass(frozen=True)
class ListsAlive[
    s: Ground, refs: Fn[Nat, List[Nat]], d: Fn[Nat, Bool], done: Fn[Nat, Nat, Bool], u: Nat, rest: List[Maybe[Nat]], end: Fn[Nat, Nat, Bool],
](Lists[s, refs, d, done, Cons(Just(u), rest), end]):
    alive: Eq[d(u), False]
    more: Lists[s, refs, d, done, rest, end]


@dataclass(frozen=True)
class ListsDead[
    s: Ground, refs: Fn[Nat, List[Nat]], d: Fn[Nat, Bool], done: Fn[Nat, Nat, Bool], u: Nat, rest: List[Maybe[Nat]], end: Fn[Nat, Nat, Bool],
](Lists[s, refs, d, done, Cons(Just(u), rest), end]):
    gone: Eq[d(u), True]
    middle: Fn[Nat, Nat, Bool]
    cuts: Cuts[s, done, s.w.slots_of(At(u, 0)), refs(u), middle]
    more: Lists[s, refs, d, middle, rest, end]


def paid_part(a: Nat, b: Nat, c: Nat, n: Nat, e: Eq[c, a + b], f: Eq[c <= n, True]) -> Eq[a <= n, True]:
    return linear(e, f)


def tally_in(b: Bool, n: Nat, m: Nat) -> Eq[tally(b, n + m), tally(b, n) + m]:
    match b:
        case True:
            return sym(suc_add(n, m))
        case False:
            return Refl()


def refs_append(v: Nat, a: List[Nat], b: List[Nat]) -> Eq[refs_to(v, joined(a, b)), refs_to(v, a) + refs_to(v, b)]:
    match a:
        case Nil():
            return sym(zero_add(refs_to(v, b)))
        case Cons(c, rest):
            return trans(cong(lambda n: tally(v == c, n), refs_append(v, rest, b)), tally_in(
                v == c, refs_to(v, rest), refs_to(v, b)
            ))


def pays_first(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], a: List[Nat], b: List[Nat], pays: Pays(d, counts, joined(a, b))) -> Pays(
    d, counts, a
):
    return lambda v: lambda e: paid_part(
        refs_to(v, a), refs_to(v, b), refs_to(v, joined(a, b)), counts(v), refs_append(v, a, b), pays(v)(e)
    )


def pays_rest(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], a: List[Nat], b: List[Nat], pays: Pays(d, counts, joined(a, b))) -> Pays(
    d, drop(d, counts, a), b
):
    match a:
        case Nil():
            return pays
        case Cons(c, rest):
            return pays_rest(d, spends(d, counts, c), rest, b, pays_next(d, counts, c, joined(rest, b), pays))


def drop_append(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], a: List[Nat], b: List[Nat]) -> Eq[
    drop(d, counts, joined(a, b)), drop(d, drop(d, counts, a), b)
]:
    match a:
        case Nil():
            return Refl()
        case Cons(c, rest):
            return drop_append(d, spends(d, counts, c), rest, b)


def washes(m: Memory, n: Nat, f: Flags, state: Eq[m.heap(n)(16), State(f)]) -> Eq[
    bind(load_i32(m, At(n, 0), 16), lambda m: lambda t: bind(
        store(m, At(n, 0), 16, State(washed(t))), lambda m: lambda _: Done(m, Tt())
    )),
    Done(put(m, At(n, 0), 16, State(washed(f))), Tt()),
]:
    return step(reads_flags(m, At(n, 0), 16, f, state), step(stores_state(m, At(n, 0), 16, f, washed(f), state), Refl()))


def referents(
    w: World, m: Memory, u: Nat, kind: Int, after: Memory, tag: Eq[m.heap(u)(8), Count(kind)],
    ended: Eq[clear_all(w, m, w.slots_of(At(u, 0))), Done(after, Tt())],
) -> Eq[pcc_gc_backend0_clear_referents(w, m, At(u, 0)), Done(after, Tt())]:
    return step(reads_count(m, At(u, 0), 8, kind, tag), step(ended, Refl()))


def clears_object(
    w: World, m: Memory, n: Nat, u: Nat, after: Memory, b: Bool, yes: Eq[b, True],
    owner: Eq[load_ptr(m, At(n, 0), 0), Done(m, At(u, 0))],
    goes: Eq[pcc_gc_backend0_clear_referents(w, m, At(u, 0)), Done(after, Tt())],
) -> Eq[
    bind(load_ptr(m, At(n, 0), 0), lambda m: lambda t: bind(Done(m, t), lambda m: lambda obj: bind(
        pcc_gc_backend0_clear_referents(w, m, obj), lambda m: lambda _: Done(m, Tt())
    ))) if b else Done(m, Tt()),
    Done(after, Tt()),
]:
    return branch(yes, step(owner, step(goes, Refl())))


def spends_alike(d: Fn[Nat, Bool], e: Fn[Nat, Bool], counts: Fn[Nat, Nat], c: Nat, same: Eq[d(c), e(c)]) -> Eq[
    spends(d, counts, c), spends(e, counts, c)
]:
    match look(e(c)):
        case Inl(yes):
            return trans(spends_dead(d, counts, c, trans(same, yes)), sym(spends_dead(e, counts, c, yes)))
        case Inr(no):
            return trans(spends_live(d, counts, c, trans(same, no)), sym(spends_live(e, counts, c, no)))


def drop_alike(
    d: Fn[Nat, Bool], e: Fn[Nat, Bool], counts: Fn[Nat, Nat], kids: List[Nat], same: Pi[Nat, lambda v: Eq[d(v), e(v)]],
) -> Eq[drop(d, counts, kids), drop(e, counts, kids)]:
    match kids:
        case Nil():
            return Refl()
        case Cons(c, rest):
            return trans(
                cong(lambda f: drop(d, f, rest), spends_alike(d, e, counts, c, same(c))),
                drop_alike(d, e, spends(e, counts, c), rest, same),
            )


def washed_kept(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, apart: Parted[s],
    kept: Kept[cut(s, done), g, counts, m], known: Eq[s.k.tracked(u), True],
) -> Kept[cut(s, done), at(u, washed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(washed(g(u))))]:
    return restated(cut(s, done), g, counts, m, u, washed(g(u)), cut_apart(s, done, apart), kept, known)


def washed_state(
    s: Ground, done: Fn[Nat, Nat, Bool], g: Fn[Nat, Flags], counts: Fn[Nat, Nat], m: Memory, u: Nat, apart: Parted[s],
    kept: Kept[cut(s, done), g, counts, m], known: Eq[s.k.tracked(u), True],
) -> Eq[put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))).heap(s.k.node(u))(16), State(washed(g(u)))]:
    return trans(
        state_now(cut(s, done), at(u, washed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), u, washed_kept(s, done, g, counts, m, u, apart, kept, known), known),
        cong(lambda f: State(f), at_same(u, washed(g(u)), g, u, nat_eq_refl(u))),
    )


def test_washed(g: Fn[Nat, Flags], test: Fn[Nat, Bool], u: Nat, marks: Pi[Nat, lambda v: Eq[unmarked(g(v)), test(v)]]) -> Pi[
    Nat, lambda v: Eq[unmarked(at(u, washed(g(u)), g)(v)), test(v)]
]:
    return lambda v: trans(washed_at(lambda f: unmarked(f), g, u, v, washed_unmarked(g(u))), marks(v))


def gone_washed(
    k: Layout, active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], gone: Fn[Nat, Bool], u: Nat,
    dies: Pi[Nat, lambda v: Eq[frees(k, active, g, kind, v), gone(v)]],
) -> Pi[Nat, lambda v: Eq[frees(k, active, at(u, washed(g(u)), g), kind, v), gone(v)]]:
    return lambda v: trans(cong(lambda b: b and not (deferred_kind(kind(v))), wash_alike(k, active, g, u)(v)), dies(v))


def pays_alike(
    d: Fn[Nat, Bool], e: Fn[Nat, Bool], counts: Fn[Nat, Nat], kids: List[Nat], same: Pi[Nat, lambda v: Eq[e(v), d(v)]],
    pays: Pays(d, counts, kids),
) -> Pays(e, counts, kids):
    return lambda v: lambda no: pays(v)(trans(sym(same(v)), no))


def kids_alive(test: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], u: Nat, rest: List[Maybe[Nat]], no: Eq[test(u), False]) -> Eq[
    kids_of(test, refs, Cons(Just(u), rest)), kids_of(test, refs, rest)
]:
    return otherwise(no, Refl())


def kids_dead(test: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]], u: Nat, rest: List[Maybe[Nat]], yes: Eq[test(u), True]) -> Eq[
    kids_of(test, refs, Cons(Just(u), rest)), joined(refs(u), kids_of(test, refs, rest))
]:
    return branch(yes, Refl())


def clears_batch(
    s: Ground, done: Fn[Nat, Nat, Bool], end: Fn[Nat, Nat, Bool], active: Flags, g: Fn[Nat, Flags], kind: Fn[Nat, Int], counts: Fn[Nat, Nat], m: Memory, array: Nat,
    start: Nat, i: Nat, n: Nat, items: List[Maybe[Nat]], spare: Nat, refs: Fn[Nat, List[Nat]], test: Fn[Nat, Bool], gone: Fn[Nat, Bool],
    apart: Parted[s], desk: Pi[Nat, lambda o: Eq[touched(s, array, o), False]], cells: Spread[s, array, start, i, items],
    kept: Kept[cut(s, done), g, counts, m], lists: Lists[s, refs, test, done, items, end],
    subset: Eq[s.base.globals(0), State(active)], tags: Tagged[s, kind], marks: Pi[Nat, lambda v: Eq[unmarked(g(v)), test(v)]],
    dies: Pi[Nat, lambda v: Eq[frees(s.k, active, g, kind, v), gone(v)]], pays: Pays(gone, counts, kids_of(test, refs, items)),
    size: Eq[n, i + length(items)],
) -> Cleared[
    s, end, over(lambda f: washed(f), g, items), drop(gone, counts, kids_of(test, refs, items)),
    collect_clear_loop1(spare + suc(length(items)), s.w, m, nonneg(n), At(array, start), nonneg(i)),
]:
    """Each unmarked member loses its slots, and each live object one count for each of them that named it."""
    match items, cells, lists:
        case (Nil(), SpreadEnd(), ListsEnd()):
            return Clears(m, otherwise(past_array(i, n, size), Refl()), kept)
        case (Cons(Nothing(), rest), SpreadBlank(word, more), ListsNothing(later)):
            return clears_first(
                s, end, over(lambda f: washed(f), g, rest), drop(gone, counts, kids_of(test, refs, rest)), drop(gone, counts, kids_of(test, refs, rest)),
                collect_clear_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_clear_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(reads_ptr(m, At(array, start + i * 8), 0, Null(), link_now(cut(s, done), g, counts, m, array, start + i * 8, Link(Null()), kept, cut_free(s, done, array, start + i * 8, desk(start + i * 8)), word)), Refl())), Refl(),
                clears_batch(
                    s, done, end, active, g, kind, counts,
                    m, array, start, suc(i), n, rest, spare, refs, test, gone, apart, desk, more,
                    kept, later, subset, tags, marks, dies,
                    pays, next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Nothing(), rest), SpreadGone(b, word, empty, free, more), ListsNothing(later)):
            return clears_first(
                s, end, over(lambda f: washed(f), g, rest), drop(gone, counts, kids_of(test, refs, rest)), drop(gone, counts, kids_of(test, refs, rest)),
                collect_clear_loop1(spare + suc(length(Cons(Nothing(), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_clear_loop1(spare + suc(length(rest)), s.w, m, nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(b, 0), link_now(cut(s, done), g, counts, m, array, start + i * 8, Link(At(b, 0)), kept, cut_free(s, done, array, start + i * 8, desk(start + i * 8)), word)),
                    step(names_object(m, b, Null(), reads_ptr(m, At(b, 0), 0, Null(), link_now(cut(s, done), g, counts, m, b, 0, Link(Null()), kept, cut_free(s, done, b, 0, free), empty))), step(tests_gone(m, b, reads_ptr(m, At(b, 0), 0, Null(), link_now(cut(s, done), g, counts, m, b, 0, Link(Null()), kept, cut_free(s, done, b, 0, free), empty))), Refl())),
                )), Refl(),
                clears_batch(
                    s, done, end, active, g, kind, counts,
                    m, array, start, suc(i), n, rest, spare, refs, test, gone, apart, desk, more,
                    kept, later, subset, tags, marks, dies,
                    pays, next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Just(u), rest), SpreadObject(known, word, owner, more), ListsAlive(alive, later)):
            return clears_first(
                s, end, over(lambda f: washed(f), at(u, washed(g(u)), g), rest), drop(gone, counts, kids_of(test, refs, Cons(Just(u), rest))), drop(gone, counts, kids_of(test, refs, rest)),
                collect_clear_loop1(spare + suc(length(Cons(Just(u), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                collect_clear_loop1(spare + suc(length(rest)), s.w, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), nonneg(n), At(array, start), nonneg(suc(i))),
                branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(s.k.node(u), 0), link_now(cut(s, done), g, counts, m, array, start + i * 8, Link(At(s.k.node(u), 0)), kept, cut_free(s, done, array, start + i * 8, desk(start + i * 8)), word)),
                    step(names_object(m, s.k.node(u), At(u, 0), own_now(cut(s, done), g, counts, m, u, cut_apart(s, done, apart), kept, known, owner)), step(
                        washes(m, s.k.node(u), g(u), state_now(cut(s, done), g, counts, m, u, kept, known)),
                        step(
                            tests_node(
                                put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), s.k.node(u), u, washed(g(u)),
                                own_now(cut(s, done), at(u, washed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), u, cut_apart(s, done, apart), washed_kept(s, done, g, counts, m, u, apart, kept, known), known, owner),
                                washed_state(s, done, g, counts, m, u, apart, kept, known),
                            ),
                            step(otherwise(trans(washed_unmarked(g(u)), trans(marks(u), alive)), Refl()), Refl()),
                        ),
                    )),
                )),
                cong(lambda x: drop(gone, counts, x), kids_alive(test, refs, u, rest, alive)),
                clears_batch(
                    s, done, end, active, at(u, washed(g(u)), g), kind, counts,
                    put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), array, start, suc(i), n, rest, spare, refs, test, gone, apart, desk, more,
                    washed_kept(s, done, g, counts, m, u, apart, kept, known), later, subset, tags, test_washed(g, test, u, marks), gone_washed(s.k, active, g, kind, gone, u, dies),
                    subst(lambda x: Pays(gone, counts, x), kids_alive(test, refs, u, rest, alive), pays), next_size(i, n, length(rest), size),
                ),
            )
        case (Cons(Just(u), rest), SpreadObject(known, word, owner, more), ListsDead(yes, middle, cuts, later)):
            match clears_slots(
                s, done, middle, active, at(u, washed(g(u)), g), kind, counts, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), s.w.slots_of(At(u, 0)), refs(u), apart, washed_kept(s, done, g, counts, m, u, apart, kept, known), subset, tags, cuts,
                pays_alike(
                    gone, lambda v: frees(s.k, active, at(u, washed(g(u)), g), kind, v), counts, refs(u), gone_washed(s.k, active, g, kind, gone, u, dies),
                    pays_first(gone, counts, refs(u), kids_of(test, refs, rest), subst(
                        lambda x: Pays(gone, counts, x), kids_dead(test, refs, u, rest, yes), pays
                    )),
                ),
            ):
                case Clears(after, ended, last):
                    return clears_first(
                        s, end, over(lambda f: washed(f), at(u, washed(g(u)), g), rest), drop(gone, counts, kids_of(test, refs, Cons(Just(u), rest))),
                        drop(gone, drop(lambda v: frees(s.k, active, at(u, washed(g(u)), g), kind, v), counts, refs(u)), kids_of(test, refs, rest)),
                        collect_clear_loop1(spare + suc(length(Cons(Just(u), rest))), s.w, m, nonneg(n), At(array, start), nonneg(i)),
                        collect_clear_loop1(spare + suc(length(rest)), s.w, after, nonneg(n), At(array, start), nonneg(suc(i))),
                        branch(inside_array(i, n, length(rest), size), step(
                    reads_ptr(m, At(array, start + i * 8), 0, At(s.k.node(u), 0), link_now(cut(s, done), g, counts, m, array, start + i * 8, Link(At(s.k.node(u), 0)), kept, cut_free(s, done, array, start + i * 8, desk(start + i * 8)), word)),
                    step(names_object(m, s.k.node(u), At(u, 0), own_now(cut(s, done), g, counts, m, u, cut_apart(s, done, apart), kept, known, owner)), step(
                        washes(m, s.k.node(u), g(u), state_now(cut(s, done), g, counts, m, u, kept, known)),
                        step(
                            tests_node(
                                put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), s.k.node(u), u, washed(g(u)),
                                own_now(cut(s, done), at(u, washed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), u, cut_apart(s, done, apart), washed_kept(s, done, g, counts, m, u, apart, kept, known), known, owner),
                                washed_state(s, done, g, counts, m, u, apart, kept, known),
                            ),
                            step(clears_object(s.w, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), s.k.node(u), u, after, unmarked(washed(g(u))), trans(washed_unmarked(g(u)), trans(marks(u), yes)), own_now(cut(s, done), at(u, washed(g(u)), g), counts, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), u, cut_apart(s, done, apart), washed_kept(s, done, g, counts, m, u, apart, kept, known), known, owner), referents(s.w, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), u, kind(u), after, tag_now(s, done, at(u, washed(g(u)), g), kind, counts, put(m, At(s.k.node(u), 0), 16, State(washed(g(u)))), u, washed_kept(s, done, g, counts, m, u, apart, kept, known), tags, thing_of(s, apart, u, known)), ended)), Refl()),
                        ),
                    )),
                )),
                        trans(
                            cong(lambda x: drop(gone, counts, x), kids_dead(test, refs, u, rest, yes)),
                            trans(drop_append(gone, counts, refs(u), kids_of(test, refs, rest)), sym(cong(
                                lambda c: drop(gone, c, kids_of(test, refs, rest)),
                                drop_alike(
                                    lambda v: frees(s.k, active, at(u, washed(g(u)), g), kind, v), gone, counts, refs(u), gone_washed(s.k, active, g, kind, gone, u, dies)
                                ),
                            ))),
                        ),
                        clears_batch(
                    s, middle, end, active, at(u, washed(g(u)), g), kind, drop(lambda v: frees(s.k, active, at(u, washed(g(u)), g), kind, v), counts, refs(u)),
                    after, array, start, suc(i), n, rest, spare, refs, test, gone, apart, desk, more,
                    last, later, subset, tags, test_washed(g, test, u, marks), gone_washed(s.k, active, g, kind, gone, u, dies),
                    subst(lambda c: Pays(gone, c, kids_of(test, refs, rest)), sym(drop_alike(lambda v: frees(s.k, active, at(u, washed(g(u)), g), kind, v), gone, counts, refs(u), gone_washed(s.k, active, g, kind, gone, u, dies))), pays_rest(gone, counts, refs(u), kids_of(test, refs, rest), subst(lambda x: Pays(gone, counts, x), kids_dead(test, refs, u, rest, yes), pays))), next_size(i, n, length(rest), size),
                ),
                    )


# -- the counts afterwards ---------------------------------------------------

def zero_monus(m: Nat) -> Eq[monus(0, m), monus(0, suc(m))]:
    match m:
        case 0:
            return Refl()
        case _:
            return Refl()


def minus_one(n: Nat, m: Nat) -> Eq[monus(monus(n, 1), m), monus(n, suc(m))]:
    match n:
        case 0:
            return zero_monus(m)
        case _:
            return Refl()


def spent(a: Bool, n: Nat, c: Nat, x: Nat, same: Fn[Eq[a, True], Eq[x, c]]) -> Eq[
    monus(monus(x, 1) if a else c, n), monus(c, tally(a, n))
]:
    match a:
        case True:
            return trans(cong(lambda y: monus(monus(y, 1), n), same(Refl())), minus_one(c, n))
        case False:
            return Refl()


def dead_is_not(d: Fn[Nat, Bool], c: Nat, v: Nat, gone: Eq[d(c), True], live: Eq[d(v), False], same: Eq[v == c, True]) -> Empty:
    return true_is_false(d(c), gone, trans(cong(lambda x: d(x), sym(nat_eq_true(v, c, same))), live))


def not_same(d: Fn[Nat, Bool], c: Nat, v: Nat, gone: Eq[d(c), True], live: Eq[d(v), False]) -> Eq[v == c, False]:
    match look(v == c):
        case Inl(same):
            return absurd(dead_is_not(d, c, v, gone, live, same))
        case Inr(other):
            return other


def live_counts(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], kids: List[Nat], v: Nat, live: Eq[d(v), False]) -> Eq[
    drop(d, counts, kids)(v), monus(counts(v), refs_to(v, kids))
]:
    """A live object has lost one count for each cleared slot that named it."""
    match kids:
        case Nil():
            return Refl()
        case Cons(c, rest):
            match look(d(c)):
                case Inl(gone):
                    return trans(
                        cong(lambda f: drop(d, f, rest)(v), spends_dead(d, counts, c, gone)),
                        trans(live_counts(d, counts, rest, v, live), cong(
                            lambda n: monus(counts(v), n), sym(otherwise(not_same(d, c, v, gone, live), Refl()))
                        )),
                    )
                case Inr(alive):
                    return trans(
                        cong(lambda f: drop(d, f, rest)(v), spends_live(d, counts, c, alive)),
                        trans(live_counts(d, at(c, monus(counts(c), 1), counts), rest, v, live), spent(
                            v == c, refs_to(v, rest), counts(v), counts(c), lambda same: same_at(counts, c, v, same)
                        )),
                    )


def not_same_dead(d: Fn[Nat, Bool], c: Nat, v: Nat, alive: Eq[d(c), False], gone: Eq[d(v), True]) -> Eq[v == c, False]:
    match look(v == c):
        case Inl(same):
            return absurd(dead_is_not(d, v, c, gone, alive, trans(cong(lambda x: c == x, nat_eq_true(v, c, same)), nat_eq_refl(c))))
        case Inr(other):
            return other


def dead_counts(d: Fn[Nat, Bool], counts: Fn[Nat, Nat], kids: List[Nat], v: Nat, gone: Eq[d(v), True]) -> Eq[
    drop(d, counts, kids)(v), counts(v)
]:
    """A dead object keeps its count until it is freed."""
    match kids:
        case Nil():
            return Refl()
        case Cons(c, rest):
            match look(d(c)):
                case Inl(both_gone):
                    return trans(
                        cong(lambda f: drop(d, f, rest)(v), spends_dead(d, counts, c, both_gone)),
                        dead_counts(d, counts, rest, v, gone),
                    )
                case Inr(alive):
                    return trans(
                        cong(lambda f: drop(d, f, rest)(v), spends_live(d, counts, c, alive)),
                        trans(
                            dead_counts(d, at(c, monus(counts(c), 1), counts), rest, v, gone),
                            at_other(c, monus(counts(c), 1), counts, v, not_same_dead(d, c, v, alive, gone)),
                        ),
                    )
