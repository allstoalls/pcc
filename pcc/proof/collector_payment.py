"""A sound heap can pay for the slots that ``_collect`` clears, so no count goes below zero."""
from __future__ import annotations

from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import Edge, Exact, Ref, into, tally
from pcc.proof.collector_clear import Pays, joined, kids_alive, kids_dead, kids_of, refs_append, refs_to
from pcc.proof.collector_refinement import look
from pcc.proof.collector_verdict import from_object, graph, join
from pcc.proof.prelude import Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Refl, cong, sym, trans
from pcc.proof.arithmetic import suc_add, zero_add
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, linear


def tally_sum(b: Bool, n: Nat, m: Nat) -> Eq[tally(b, n + m), tally(b, n) + m]:
    match b:
        case True:
            return sym(suc_add(n, m))
        case False:
            return Refl()


def into_join(a: List[Edge], b: List[Edge], v: Nat) -> Eq[into(join(a, b), v), into(a, v) + into(b, v)]:
    match a:
        case Nil():
            return sym(zero_add(into(b, v)))
        case Cons(Ref(_, t), rest):
            return trans(cong(lambda n: tally(t == v, n), into_join(rest, b, v)), tally_sum(t == v, into(rest, v), into(b, v)))


def Fewer(owned: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]]) -> Type:
    """The slots that are cleared are among the slots that the verdict saw."""
    return Pi[Nat, lambda u: Pi[Nat, lambda v: Eq[refs_to(v, owned(u)) <= into(from_object(u, refs(u)), v), True]]]


def add_both(a: Nat, b: Nat, c: Nat, d: Nat, x: Nat, y: Nat, p: Eq[a <= c, True], q: Eq[b <= d, True], e: Eq[x, a + b], f: Eq[
    y, c + d
]) -> Eq[x <= y, True]:
    return linear(p, q, e, f)


def add_one(b: Nat, c: Nat, d: Nat, y: Nat, q: Eq[b <= d, True], f: Eq[y, c + d]) -> Eq[b <= y, True]:
    return linear(q, f)


def kids_fit(
    test: Fn[Nat, Bool], owned: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]], others: List[Edge],
    fewer: Fewer(owned, refs), v: Nat,
) -> Eq[refs_to(v, kids_of(test, owned, items)) <= into(graph(refs, items, others), v), True]:
    match items:
        case Nil():
            return linear()
        case Cons(Nothing(), rest):
            return kids_fit(test, owned, refs, rest, others, fewer, v)
        case Cons(Just(u), rest):
            match look(test(u)):
                case Inl(yes):
                    return trans(
                        cong(lambda ks: refs_to(v, ks) <= into(graph(refs, Cons(Just(u), rest), others), v), kids_dead(
                            test, owned, u, rest, yes
                        )),
                        add_both(
                            refs_to(v, owned(u)), refs_to(v, kids_of(test, owned, rest)), into(from_object(u, refs(u)), v),
                            into(graph(refs, rest, others), v), refs_to(v, joined(owned(u), kids_of(test, owned, rest))),
                            into(join(from_object(u, refs(u)), graph(refs, rest, others)), v), fewer(u)(v),
                            kids_fit(test, owned, refs, rest, others, fewer, v),
                            refs_append(v, owned(u), kids_of(test, owned, rest)),
                            into_join(from_object(u, refs(u)), graph(refs, rest, others), v),
                        ),
                    )
                case Inr(no):
                    return trans(
                        cong(lambda ks: refs_to(v, ks) <= into(graph(refs, Cons(Just(u), rest), others), v), kids_alive(
                            test, owned, u, rest, no
                        )),
                        add_one(
                            refs_to(v, kids_of(test, owned, rest)), into(from_object(u, refs(u)), v),
                            into(graph(refs, rest, others), v),
                            into(join(from_object(u, refs(u)), graph(refs, rest, others)), v),
                            kids_fit(test, owned, refs, rest, others, fewer, v),
                            into_join(from_object(u, refs(u)), graph(refs, rest, others), v),
                        ),
                    )


def in_count(n: Nat, i: Nat, o: Nat, h: Bool, c: Nat, p: Eq[n <= i, True], e: Eq[c, counted(o, i, h)]) -> Eq[n <= c, True]:
    match h:
        case True:
            return linear(p, e)
        case False:
            return linear(p, e)


def heap_pays(
    gone: Fn[Nat, Bool], test: Fn[Nat, Bool], owned: Fn[Nat, List[Nat]], refs: Fn[Nat, List[Nat]], items: List[Maybe[Nat]],
    others: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    exact: Exact(graph(refs, items, others), owners, counts, held), fewer: Fewer(owned, refs),
) -> Pays(gone, counts, kids_of(test, owned, items)):
    """The counts are exact, so each live child can give up what the cleared slots took."""
    return lambda v: lambda _: in_count(
        refs_to(v, kids_of(test, owned, items)), into(graph(refs, items, others), v), owners(v), held(v), counts(v),
        kids_fit(test, owned, refs, items, others, fewer, v), exact(v),
    )
