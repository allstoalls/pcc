"""An unowned cycle in the batch is reclaimed.

``heap_safety`` says that a collection never takes what a program can reach.
This is the other half: a set of objects that nothing outside it names is taken
whole. Such a set has no owner and no root, and every reference to a member comes
from a member. A cycle of closures that a program has let go is one, and so is
all that only the cycle keeps.

``garbage_goes`` holds for every order of the marking. It asks that the marking
starts only from objects that the verdict keeps, which is what the runtime's
source does (``collector_reach``).
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_true
from pcc.proof.candidate_revalidation import exact_residue, positive, residual
from pcc.proof.collection import (
    Action, Edge, Exact, First, Later, Member, Passed, Ref, Scan, Seed, Work, Working, act, clash, follow, inside, kept, look, mark,
    marks_after, nothing, outside, push, push_new, reclaimed, regroup, tally, visit,
)
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible


class Garbage[
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], rooted: Fn[Nat, Bool],
](Data):
    """``set`` is a part of the batch that nothing outside it names."""


@dataclass(frozen=True)
class IsGarbage[
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], rooted: Fn[Nat, Bool],
](Garbage[set, batch, edges, owners, counts, rooted]):
    chosen: Pi[Nat, lambda x: Fn[Eq[set(x), True], Eq[batch(x), True]]]
    unowned: Pi[Nat, lambda x: Fn[Eq[set(x), True], Eq[owners(x), 0]]]
    unrooted: Pi[Nat, lambda x: Fn[Eq[set(x), True], Eq[rooted(x), False]]]
    counted: Pi[Nat, lambda x: Fn[Eq[set(x), True], Eq[counts(x) == 0, False]]]
    closed: Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), edges], Eq[set(t), True], Eq[set(s), True]]]]


# -- the marking stays outside -----------------------------------------------

def Closed(set: Fn[Nat, Bool], edges: List[Edge]) -> Type:
    return Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[Member[Ref(s, t), edges], Eq[set(t), True], Eq[set(s), True]]]]


class Apart[set: Fn[Nat, Bool], w: Work](Data):
    pass


@dataclass(frozen=True)
class StaysApart[set: Fn[Nat, Bool], w: Work](Apart[set, w]):
    """Nothing of ``set`` is marked or queued."""
    marks: Pi[Nat, lambda y: Fn[Eq[w.marked(y), True], Eq[set(y), False]]]
    queue: Pi[Nat, lambda y: Fn[Member[y, w.gray], Eq[set(y), False]]]


def queued_apart(set: Fn[Nat, Bool], fresh: Bool, w: Work, x: Nat, no: Eq[set(x), False], apart: Apart[set, w], y: Nat, m: Member[
    y, push(fresh, w, x).gray
]) -> Eq[set(y), False]:
    match apart, fresh:
        case (StaysApart(_, queue), False):
            return queue(y)(m)
        case (StaysApart(_, queue), True):
            match m:
                case First():
                    return no
                case Later(below):
                    return queue(y)(below)


def marked_apart(set: Fn[Nat, Bool], fresh: Bool, w: Work, x: Nat, no: Eq[set(x), False], apart: Apart[set, w], y: Nat, e: Eq[
    push(fresh, w, x).marked(y), True
]) -> Eq[set(y), False]:
    match push_new(fresh, w, x, y, e):
        case Inr(queued):
            return queued_apart(set, fresh, w, x, no, apart, y, queued)
        case Inl(old):
            match apart:
                case StaysApart(marks, _):
                    return marks(y)(old)


def push_apart(set: Fn[Nat, Bool], fresh: Bool, w: Work, x: Nat, no: Eq[set(x), False], apart: Apart[set, w]) -> Apart[set, push(fresh, w, x)]:
    return StaysApart(
        lambda y: lambda e: marked_apart(set, fresh, w, x, no, apart, y, e),
        lambda y: lambda m: queued_apart(set, fresh, w, x, no, apart, y, m),
    )


def not_in(set: Fn[Nat, Bool], u: Nat, s: Nat, t: Nat, out: Eq[set(u), False], same: Eq[s == u, True], back: Fn[Eq[set(t), True], Eq[set(s), True]]) -> Eq[
    set(t), False
]:
    """What an object outside the set names is outside too."""
    match look(set(t)), nat_eq_true(s, u, same):
        case (Inr(no), _):
            return no
        case (Inl(yes), Refl()):
            return absurd(clash(set(s), back(yes), out))


def follow_apart(
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], c: Bool, w: Work, t: Nat, no: Fn[Eq[c, True], Eq[set(t), False]], apart: Apart[set, w],
) -> Apart[set, follow(batch, c, w, t)]:
    match c:
        case False:
            return apart
        case True:
            return push_apart(set, batch(t) and not w.marked(t), w, t, no(Refl()), apart)


def visit_apart(
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], u: Nat, edges: List[Edge], w: Work, out: Eq[set(u), False], closed: Closed(set, edges),
    apart: Apart[set, w],
) -> Apart[set, visit(batch, u, edges, w)]:
    match edges:
        case Nil():
            return apart
        case Cons(Ref(s, t), rest):
            return visit_apart(
                set, batch, u, rest, follow(batch, s == u, w, t), out, lambda a: lambda b: lambda m: closed(a)(b)(Later(m)),
                follow_apart(set, batch, s == u, w, t, lambda same: not_in(set, u, s, t, out, same, closed(s)(t)(First())), apart),
            )


def Honest(set: Fn[Nat, Bool], order: List[Action]) -> Type:
    return Pi[Nat, lambda x: Fn[Member[Seed(x), order], Eq[set(x), False]]]


def act_apart(
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], w: Work, a: Action, closed: Closed(set, edges),
    seed: Pi[Nat, lambda x: Fn[Eq[a, Seed(x)], Eq[set(x), False]]], apart: Apart[set, w],
) -> Apart[set, act(batch, edges, w, a)]:
    match a, w, apart:
        case (Seed(x), _, _):
            return push_apart(set, batch(x) and not w.marked(x), w, x, seed(x)(Refl()), apart)
        case (Scan(), Working(marked, Nil()), StaysApart(marks, _)):
            return apart
        case (Scan(), Working(marked, Cons(u, rest)), StaysApart(marks, queue)):
            return visit_apart(
                set, batch, u, edges, Working(marked, rest), queue(u)(First()), closed, StaysApart(marks, lambda y: lambda m: queue(y)(Later(m)))
            )


def is_front(x: Nat, a: Action, rest: List[Action], e: Eq[a, Seed(x)]) -> Member[Seed(x), Cons(a, rest)]:
    match e:
        case Refl():
            return First()


def mark_apart(
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], w: Work, order: List[Action], closed: Closed(set, edges),
    honest: Honest(set, order), apart: Apart[set, w],
) -> Apart[set, mark(batch, edges, w, order)]:
    match order:
        case Nil():
            return apart
        case Cons(a, rest):
            return mark_apart(
                set, batch, edges, act(batch, edges, w, a), rest, closed, lambda x: lambda m: honest(x)(Later(m)),
                act_apart(set, batch, edges, w, a, closed, lambda x: lambda e: honest(x)(is_front(x, a, rest, e)), apart),
            )


# -- the verdict lets it go --------------------------------------------------

def is_not(e: Eq[True, False]) -> Empty:
    return impossible(e)


def in_none(y: Nat, m: Member[y, Nil()]) -> Empty:
    return impossible(m)


def moved_back(set: Fn[Nat, Bool], t: Nat, x: Nat, same: Eq[t == x, True], yes: Eq[set(x), True]) -> Eq[set(t), True]:
    match nat_eq_true(t, x, same):
        case Refl():
            return yes


def unmarked(set: Fn[Nat, Bool], marked: Fn[Nat, Bool], x: Nat, yes: Eq[set(x), True], marks: Fn[Eq[marked(x), True], Eq[set(x), False]]) -> Eq[
    not marked(x), True
]:
    match look(marked(x)):
        case Inr(no):
            return cong(lambda b: not b, no)
        case Inl(hit):
            return absurd(clash(set(x), yes, marks(hit)))


def far_edge(a: Bool, b: Bool, n: Nat, no: Fn[Eq[b, True], Eq[a, True]], below: Eq[n, 0]) -> Eq[tally(not a and b, n), 0]:
    match a, b:
        case (True, _):
            return below
        case (False, False):
            return below
        case (False, True):
            return absurd(is_not(sym(no(Refl()))))


def none_outside(
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], x: Nat, yes: Eq[set(x), True], closed: Closed(set, edges),
    chosen: Pi[Nat, lambda x: Fn[Eq[set(x), True], Eq[batch(x), True]]],
) -> Eq[outside(batch, edges, x), 0]:
    """No reference to a member comes from outside the batch."""
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            return far_edge(
                batch(s), t == x, outside(batch, rest, x), lambda same: chosen(s)(closed(s)(t)(First())(moved_back(set, t, x, same, yes))),
                none_outside(set, batch, rest, x, yes, lambda a: lambda b: lambda m: closed(a)(b)(Later(m)), chosen),
            )


def nothing_left(a: Nat, b: Nat, e: Eq[a, 0], f: Eq[b, 0]) -> Eq[a + b, 0]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def no_reason(rooted: Bool, more: Bool, chosen: Bool, none: Bool, finalized: Bool, p: Eq[rooted, False], q: Eq[more, False], r: Eq[
    chosen, True
], t: Eq[none, False]) -> Eq[rooted or (more or (not chosen or (none and not finalized))), False]:
    match p, q, r, t:
        case (Refl(), Refl(), Refl(), Refl()):
            return Refl()


def none_kept(
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], exact: Exact(edges, owners, counts, held),
    garbage: Garbage[set, batch, edges, owners, counts, rooted], x: Nat, yes: Eq[set(x), True],
) -> Eq[kept(batch, edges, counts, held, rooted, finalized, x), False]:
    """The verdict has no reason to keep a member: its count is all accounted for by the batch."""
    match garbage:
        case IsGarbage(chosen, unowned, unrooted, counted_some, closed):
            return no_reason(
                rooted(x), positive(residual(counts(x), inside(batch, edges, x), held(x))), batch(x), counts(x) == 0, finalized(x),
                unrooted(x)(yes), trans(
                    cong(lambda n: positive(residual(n, inside(batch, edges, x), held(x))), trans(exact(x), regroup(batch, edges, owners(x), held(x), x))),
                    cong(positive, trans(
                        exact_residue(owners(x) + outside(batch, edges, x), inside(batch, edges, x), held(x)),
                        nothing_left(owners(x), outside(batch, edges, x), unowned(x)(yes), none_outside(set, batch, edges, x, yes, closed, chosen)),
                    )),
                ),
                chosen(x)(yes), counted_some(x)(yes),
            )


def FromKept(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool],
    order: List[Action],
) -> Type:
    """The marking starts only from objects that the verdict keeps."""
    return Pi[Nat, lambda x: Fn[Member[Seed(x), order], Eq[kept(batch, edges, counts, held, rooted, finalized, x), True]]]


def seed_apart(set: Fn[Nat, Bool], x: Nat, kept: Bool, yes: Eq[kept, True], none: Fn[Eq[set(x), True], Eq[kept, False]]) -> Eq[set(x), False]:
    match look(set(x)):
        case Inr(no):
            return no
        case Inl(inner):
            return absurd(clash(kept, yes, none(inner)))


def garbage_goes(
    set: Fn[Nat, Bool], batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action], exact: Exact(edges, owners, counts, held),
    garbage: Garbage[set, batch, edges, owners, counts, rooted],
    seeds: FromKept(batch, edges, counts, held, rooted, finalized, order), x: Nat, yes: Eq[set(x), True],
) -> Eq[reclaimed(batch, marks_after(batch, edges, order).marked, x), True]:
    """Every member of the set is reclaimed."""
    match garbage:
        case IsGarbage(chosen, unowned, unrooted, counted_some, closed):
            match mark_apart(
                set, batch, edges, Working(nothing(), Nil()), order, closed,
                lambda s: lambda m: seed_apart(set, s, kept(batch, edges, counts, held, rooted, finalized, s), seeds(s)(m), lambda inner: none_kept(
                    set, batch, edges, owners, counts, held, rooted, finalized, exact, garbage, s, inner
                )),
                StaysApart(lambda y: lambda e: absurd(is_not(sym(e))), lambda y: lambda m: absurd(in_none(y, m))),
            ):
                case StaysApart(marks, _):
                    return both(chosen(x)(yes), unmarked(set, marks_after(batch, edges, order).marked, x, yes, marks(x)))
