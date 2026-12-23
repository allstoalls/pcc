"""No count goes below zero while ``_collect`` clears, frees and releases."""
from __future__ import annotations

from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Edge, Exact, inside, into, outside, split_into
from pcc.proof.collector_clear import Pays, dead_counts, drop, kids_of, live_counts, refs_to
from pcc.proof.collector_refinement import look, otherwise, true_is_false
from pcc.proof.collector_settle import (
    Once, Split, cleared_graph, freed_graph, freed_out, held_once, inside_fewer, left_of, left_with, stays_in,
)
from pcc.proof.collector_verdict import graph, listed
from pcc.proof.collector_yard import every
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.prelude import Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, absurd, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, impossible, linear


def one_hold(held: Bool) -> Nat:
    return 1 if held else 0


def rest_pays(c: Nat, k: Nat, r: Nat, e: Eq[r + k <= c, True]) -> Eq[r <= monus(c, k), True]:
    match k:
        case 0:
            return e
        case _:
            match c:
                case 0:
                    return impossible(e)
                case _:
                    return rest_pays(c - 1, k - 1, r, e)


def adds_up(
    c: Nat, o: Nat, h: Bool, n: Nat, a: Nat, r1: Nat, r2: Nat, x: Nat, i: Nat, exact: Eq[c, counted(o, n, h)], first: Eq[n, a + r1],
    second: Eq[a, x + i], same: Eq[i, r2],
) -> Eq[(one_hold(h) + r2) + r1 <= c, True]:
    match h:
        case True:
            return linear(exact, first, second, same)
        case False:
            return linear(exact, first, second, same)


def everything(
    owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], refs: Fn[Nat, List[Nat]],
    owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge],
    exact: Exact(graph(refs, items, others), owners, counts, lambda v: listed(v, items)), split: Split(refs, owned, bases),
    less: Pi[Nat, lambda u: Fn[Eq[freed(u), True], Eq[dead(u), True]]],
    chosen: Pi[Nat, lambda u: Fn[Eq[dead(u), True], Eq[listed(u, items), True]]],
    none: Pi[Nat, lambda v: Eq[inside(lambda u: listed(u, items), others, v), 0]], v: Nat,
) -> Eq[(one_hold(listed(v, items)) + refs_to(v, kids_of(freed, bases, items))) + refs_to(v, kids_of(dead, owned, items)) <= counts(v), True]:
    """A count covers the hold, the base references of the freed objects and the owned ones of the dead."""
    return adds_up(
        counts(v), owners(v), listed(v, items), into(graph(refs, items, others), v),
        into(graph(lambda u: left_with(dead, bases, refs, u), items, others), v), refs_to(v, kids_of(dead, owned, items)),
        refs_to(v, kids_of(freed, bases, items)), outside(freed, graph(lambda u: left_with(dead, bases, refs, u), items, others), v),
        inside(freed, graph(lambda u: left_with(dead, bases, refs, u), items, others), v), exact(v),
        cleared_graph(dead, refs, owned, bases, items, others, split, v),
        split_into(freed, graph(lambda u: left_with(dead, bases, refs, u), items, others), v),
        freed_graph(dead, freed, refs, bases, items, others, less, v, inside_fewer(
            freed, lambda u: listed(u, items), others, v, lambda u: lambda gone: chosen(u)(less(u)(gone)), none(v)
        )),
    )


def Budget(dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], counts: Fn[Nat, Nat], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]], items: List[
    Maybe[Nat]
]) -> Type:
    return Pi[Nat, lambda v: Eq[
        (one_hold(listed(v, items)) + refs_to(v, kids_of(freed, bases, items))) + refs_to(v, kids_of(dead, owned, items)) <= counts(v), True
    ]]


def last_part(a: Nat, b: Nat, c: Nat, n: Nat, e: Eq[(a + b) + c <= n, True]) -> Eq[c <= n, True]:
    return linear(e)


def middle_part(a: Nat, b: Nat, c: Nat, n: Nat, e: Eq[(a + b) + c <= n, True]) -> Eq[b <= n, True]:
    return linear(e)


def two_parts(a: Nat, b: Nat, c: Nat, n: Nat, e: Eq[(a + b) + c <= n, True]) -> Eq[b + c <= n, True]:
    return linear(e)


def pays_clearing(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], counts: Fn[Nat, Nat], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]],
    items: List[Maybe[Nat]], budget: Budget(dead, freed, counts, owned, bases, items),
) -> Pays(freed, counts, kids_of(dead, owned, items)):
    return lambda v: lambda _: last_part(
        one_hold(listed(v, items)), refs_to(v, kids_of(freed, bases, items)), refs_to(v, kids_of(dead, owned, items)), counts(v), budget(v)
    )


def freeing_at(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], counts: Fn[Nat, Nat], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]],
    items: List[Maybe[Nat]], budget: Budget(dead, freed, counts, owned, bases, items), v: Nat,
) -> Eq[refs_to(v, kids_of(freed, bases, items)) <= drop(freed, counts, kids_of(dead, owned, items))(v), True]:
    match look(freed(v)):
        case Inl(gone):
            return trans(
                cong(lambda n: refs_to(v, kids_of(freed, bases, items)) <= n, dead_counts(freed, counts, kids_of(dead, owned, items), v, gone)),
                middle_part(
                    one_hold(listed(v, items)), refs_to(v, kids_of(freed, bases, items)), refs_to(v, kids_of(dead, owned, items)), counts(v),
                    budget(v),
                ),
            )
        case Inr(stays):
            return trans(
                cong(lambda n: refs_to(v, kids_of(freed, bases, items)) <= n, live_counts(freed, counts, kids_of(dead, owned, items), v, stays)),
                rest_pays(
                    counts(v), refs_to(v, kids_of(dead, owned, items)), refs_to(v, kids_of(freed, bases, items)),
                    two_parts(
                        one_hold(listed(v, items)), refs_to(v, kids_of(freed, bases, items)), refs_to(v, kids_of(dead, owned, items)),
                        counts(v), budget(v),
                    ),
                ),
            )


def pays_freeing(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], counts: Fn[Nat, Nat], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]],
    items: List[Maybe[Nat]], budget: Budget(dead, freed, counts, owned, bases, items),
) -> Pays(lambda v: every(v), drop(freed, counts, kids_of(dead, owned, items)), kids_of(freed, bases, items)):
    return lambda v: lambda _: freeing_at(dead, freed, counts, owned, bases, items, budget, v)


def not_left(freed: Fn[Nat, Bool], items: List[Maybe[Nat]], v: Nat, gone: Eq[freed(v), True]) -> Eq[refs_to(v, left_of(freed, items)), 0]:
    """A freed object is not released."""
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return not_left(freed, rest, v, gone)
        case Cons(Just(u), rest):
            match look(freed(u)):
                case Inl(yes):
                    return trans(cong(lambda xs: refs_to(v, xs), freed_out(freed, u, rest, yes)), not_left(freed, rest, v, gone))
                case Inr(no):
                    match look(v == u):
                        case Inl(same):
                            return absurd(true_is_false(freed(u), trans(sym(cong(lambda x: freed(x), nat_eq_true(v, u, same))), gone), no))
                        case Inr(other):
                            return trans(
                                cong(lambda xs: refs_to(v, xs), stays_in(freed, u, rest, no)),
                                otherwise(other, not_left(freed, rest, v, gone)),
                            )


def none_pays(r: Nat, n: Nat, e: Eq[r, 0]) -> Eq[r <= n, True]:
    return linear(e)


def release_at(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], counts: Fn[Nat, Nat], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]],
    items: List[Maybe[Nat]], budget: Budget(dead, freed, counts, owned, bases, items), once: Once(items), v: Nat,
) -> Eq[refs_to(v, left_of(freed, items)) <= drop(lambda v: every(v), drop(
    freed, counts, kids_of(dead, owned, items)
), kids_of(freed, bases, items))(v), True]:
    match look(freed(v)):
        case Inl(gone):
            return none_pays(
                refs_to(v, left_of(freed, items)),
                drop(lambda v: every(v), drop(freed, counts, kids_of(dead, owned, items)), kids_of(freed, bases, items))(v),
                not_left(freed, items, v, gone),
            )
        case Inr(stays):
            return trans(
                cong(lambda r: r <= drop(lambda v: every(v), drop(
                    freed, counts, kids_of(dead, owned, items)
                ), kids_of(freed, bases, items))(v), held_once(freed, items, v, once, stays)),
                trans(
                    cong(lambda n: one_hold(listed(v, items)) <= n, trans(
                        live_counts(lambda v: every(v), drop(freed, counts, kids_of(dead, owned, items)), kids_of(freed, bases, items), v, Refl()),
                        cong(lambda n: monus(n, refs_to(v, kids_of(freed, bases, items))), live_counts(
                            freed, counts, kids_of(dead, owned, items), v, stays
                        )),
                    )),
                    rest_pays(
                        monus(counts(v), refs_to(v, kids_of(dead, owned, items))), refs_to(v, kids_of(freed, bases, items)),
                        one_hold(listed(v, items)),
                        rest_pays(
                            counts(v), refs_to(v, kids_of(dead, owned, items)),
                            one_hold(listed(v, items)) + refs_to(v, kids_of(freed, bases, items)), budget(v),
                        ),
                    ),
                ),
            )


def pays_release(
    dead: Fn[Nat, Bool], freed: Fn[Nat, Bool], counts: Fn[Nat, Nat], owned: Fn[Nat, List[Nat]], bases: Fn[Nat, List[Nat]],
    items: List[Maybe[Nat]], budget: Budget(dead, freed, counts, owned, bases, items), once: Once(items),
) -> Pays(
    lambda v: every(v), drop(lambda v: every(v), drop(freed, counts, kids_of(dead, owned, items)), kids_of(freed, bases, items)),
    left_of(freed, items),
):
    return lambda v: lambda _: release_at(dead, freed, counts, owned, bases, items, budget, once, v)
