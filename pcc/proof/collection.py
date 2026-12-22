"""The cycle collector's verdict never leaves a reference to freed storage.

A stopped view is a list of strong references between objects, a reference
count for each object, the objects the collector holds, and the borrowed
roots. The collector takes any batch of objects, subtracts the references
that come from inside the batch, marks what still has a count or a root, and
marks what those objects reach inside the batch. It reclaims the rest.

``only_reclaimed_refer`` is the safety theorem: every object that refers to a
reclaimed object is reclaimed with it. It holds for every heap, every batch
and every order of the marking work. The order is a list of actions, so one
theorem covers a pass that drains its worklist after each seed, a pass that
seeds everything first, and a pass cut into slices.

Nothing is assumed about how the batch was chosen. A discovery pass that ran
beside mutators may hand over a stale or wrong batch. The batch that is
reclaimed must be the batch whose references were subtracted: an object
outside it counts as an owner, even when that object is garbage itself.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import (
    add_assoc, add_cong_right, band_left, band_right, both, cong_suc, le_add, le_add_left, le_trans,
    nat_eq_of_eq, nat_eq_refl, nat_eq_true, not_of_false, not_true, suc_add,
)
from pcc.proof.candidate_revalidation import counted, exact_residue, positive, residual, retain
from pcc.proof.prelude import (
    Cons, Empty, Eq, Inl, Inr, List, Nil, Or, Refl, absurd, subst, sym, trans,
)
from pcc.proof.runtime import Bool, Data, Fn, Implicit, Nat, Pi, Type, impossible, rewrite, suc


# -- the stopped view --------------------------------------------------------

class Edge(Data):
    """One strong reference. Equal references may occur more than once."""


@dataclass(frozen=True)
class Ref(Edge):
    source: Nat
    target: Nat


class Member[A: Implicit[Type], x: A, items: List[A]](Data):
    """``x`` occurs in ``items``."""


@dataclass(frozen=True)
class First[A: Type, x: A, rest: List[A]](Member[x, Cons(x, rest)]):
    pass


@dataclass(frozen=True)
class Later[A: Type, x: A, other: A, rest: List[A]](Member[x, Cons(other, rest)]):
    below: Member[x, rest]


def tally(hit: Bool, n: Nat) -> Nat:
    return suc(n) if hit else n


def into(edges: List[Edge], v: Nat) -> Nat:
    """How many references name ``v``."""
    match edges:
        case Nil():
            return 0
        case Cons(Ref(_, t), rest):
            return tally(t == v, into(rest, v))


def inside(batch: Fn[Nat, Bool], edges: List[Edge], v: Nat) -> Nat:
    """How many of them come from objects of the batch."""
    match edges:
        case Nil():
            return 0
        case Cons(Ref(s, t), rest):
            return tally(batch(s) and t == v, inside(batch, rest, v))


def outside(batch: Fn[Nat, Bool], edges: List[Edge], v: Nat) -> Nat:
    match edges:
        case Nil():
            return 0
        case Cons(Ref(s, t), rest):
            return tally(not batch(s) and t == v, outside(batch, rest, v))


def split_into(batch: Fn[Nat, Bool], edges: List[Edge], v: Nat) -> Eq[
    into(edges, v), outside(batch, edges, v) + inside(batch, edges, v)
]:
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            match batch(s), t == v:
                case (True, True):
                    return cong_suc(split_into(batch, rest, v))
                case (False, True):
                    return trans(
                        cong_suc(split_into(batch, rest, v)),
                        sym(suc_add(outside(batch, rest, v), inside(batch, rest, v))),
                    )
                case (True, False):
                    return split_into(batch, rest, v)
                case (False, False):
                    return split_into(batch, rest, v)


def tally_hit(hit: Bool, n: Nat, e: Eq[hit, True]) -> Eq[1 <= tally(hit, n), True]:
    match e:
        case Refl():
            return Refl()


def tally_more(hit: Bool, n: Nat, e: Eq[1 <= n, True]) -> Eq[1 <= tally(hit, n), True]:
    match hit:
        case True:
            return Refl()
        case False:
            return e


def outside_counts(
    batch: Fn[Nat, Bool], edges: List[Edge], s: Nat, v: Nat,
    edge: Member[Ref(s, v), edges], out: Eq[batch(s), False],
) -> Eq[1 <= outside(batch, edges, v), True]:
    match edges, edge:
        case (Cons(_, rest), First()):
            return tally_hit(
                not batch(s) and v == v, outside(batch, rest, v),
                both(not_of_false(batch(s), out), nat_eq_refl(v)),
            )
        case (Cons(Ref(a, b), rest), Later(below)):
            return tally_more(
                not batch(a) and b == v, outside(batch, rest, v),
                outside_counts(batch, rest, s, v, below, out),
            )


# -- marking -----------------------------------------------------------------

class Work(Data):
    """The marked objects, and those of them whose references are unread."""


@dataclass(frozen=True)
class Working(Work):
    marked: Fn[Nat, Bool]
    gray: List[Nat]


class Action(Data):
    """One unit of the marking pass."""


@dataclass(frozen=True)
class Seed(Action):
    target: Nat


@dataclass(frozen=True)
class Scan(Action):
    pass


def insert(marks: Fn[Nat, Bool], x: Nat) -> Fn[Nat, Bool]:
    return lambda y: y == x or marks(y)


def push(fresh: Bool, w: Work, x: Nat) -> Work:
    return Working(insert(w.marked, x), Cons(x, w.gray)) if fresh else w


def shade(batch: Fn[Nat, Bool], w: Work, x: Nat) -> Work:
    """Mark ``x`` and queue it, when it is an unmarked object of the batch."""
    return push(batch(x) and not w.marked(x), w, x)


def follow(batch: Fn[Nat, Bool], wanted: Bool, w: Work, t: Nat) -> Work:
    return shade(batch, w, t) if wanted else w


def visit(batch: Fn[Nat, Bool], u: Nat, edges: List[Edge], w: Work) -> Work:
    """Shade every object that ``u`` refers to."""
    match edges:
        case Nil():
            return w
        case Cons(Ref(s, t), rest):
            return visit(batch, u, rest, follow(batch, s == u, w, t))


def scan(batch: Fn[Nat, Bool], edges: List[Edge], marked: Fn[Nat, Bool], gray: List[Nat]) -> Work:
    match gray:
        case Nil():
            return Working(marked, Nil())
        case Cons(u, rest):
            return visit(batch, u, edges, Working(marked, rest))


def act(batch: Fn[Nat, Bool], edges: List[Edge], w: Work, action: Action) -> Work:
    match action:
        case Seed(x):
            return shade(batch, w, x)
        case Scan():
            return scan(batch, edges, w.marked, w.gray)


def mark(batch: Fn[Nat, Bool], edges: List[Edge], w: Work, order: List[Action]) -> Work:
    match order:
        case Nil():
            return w
        case Cons(action, rest):
            return mark(batch, edges, act(batch, edges, w, action), rest)


def nothing() -> Fn[Nat, Bool]:
    return lambda _: False


def marks_after(batch: Fn[Nat, Bool], edges: List[Edge], order: List[Action]) -> Work:
    return mark(batch, edges, Working(nothing(), Nil()), order)


# -- what one unit of marking preserves --------------------------------------

def look(b: Bool) -> Or[Eq[b, True], Eq[b, False]]:
    match b:
        case True:
            return Inl(Refl())
        case False:
            return Inr(Refl())


def or_left(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def or_right(a: Bool, b: Bool, e: Eq[b, True]) -> Eq[a or b, True]:
    match a:
        case True:
            return Refl()
        case False:
            return e


def or_cases(a: Bool, b: Bool, e: Eq[a or b, True]) -> Or[Eq[a, True], Eq[b, True]]:
    match a:
        case True:
            return Inl(Refl())
        case False:
            return Inr(e)


def clash(b: Bool, yes: Eq[b, True], no: Eq[b, False]) -> Empty:
    match b:
        case True:
            return impossible(no)
        case False:
            return impossible(yes)


def push_keeps(fresh: Bool, w: Work, x: Nat, y: Nat, e: Eq[w.marked(y), True]) -> Eq[
    push(fresh, w, x).marked(y), True
]:
    match fresh:
        case True:
            return or_right(y == x, w.marked(y), e)
        case False:
            return e


def push_queues(fresh: Bool, w: Work, x: Nat, y: Nat, m: Member[y, w.gray]) -> Member[
    y, push(fresh, w, x).gray
]:
    match fresh:
        case True:
            return Later(m)
        case False:
            return m


def push_marks(fresh: Bool, w: Work, x: Nat, e: Eq[fresh, True]) -> Eq[push(fresh, w, x).marked(x), True]:
    match e:
        case Refl():
            return or_left(x == x, w.marked(x), nat_eq_refl(x))


def is_first(y: Nat, x: Nat, rest: List[Nat], e: Eq[y, x]) -> Member[y, Cons(x, rest)]:
    match e:
        case Refl():
            return First()


def push_new(fresh: Bool, w: Work, x: Nat, y: Nat, e: Eq[push(fresh, w, x).marked(y), True]) -> Or[
    Eq[w.marked(y), True], Member[y, push(fresh, w, x).gray]
]:
    match fresh:
        case True:
            match or_cases(y == x, w.marked(y), e):
                case Inl(same):
                    return Inr(is_first(y, x, w.gray, nat_eq_true(y, x, same)))
                case Inr(old):
                    return Inl(old)
        case False:
            return Inl(e)


def shade_marks(batch: Fn[Nat, Bool], w: Work, x: Nat, chosen: Eq[batch(x), True]) -> Eq[
    shade(batch, w, x).marked(x), True
]:
    match look(w.marked(x)):
        case Inl(already):
            return push_keeps(batch(x) and not w.marked(x), w, x, x, already)
        case Inr(unmarked):
            return push_marks(
                batch(x) and not w.marked(x), w, x, both(chosen, not_of_false(w.marked(x), unmarked))
            )


def follow_keeps(batch: Fn[Nat, Bool], wanted: Bool, w: Work, t: Nat, y: Nat, e: Eq[w.marked(y), True]) -> Eq[
    follow(batch, wanted, w, t).marked(y), True
]:
    match wanted:
        case True:
            return push_keeps(batch(t) and not w.marked(t), w, t, y, e)
        case False:
            return e


def follow_queues(batch: Fn[Nat, Bool], wanted: Bool, w: Work, t: Nat, y: Nat, m: Member[y, w.gray]) -> Member[
    y, follow(batch, wanted, w, t).gray
]:
    match wanted:
        case True:
            return push_queues(batch(t) and not w.marked(t), w, t, y, m)
        case False:
            return m


def follow_new(
    batch: Fn[Nat, Bool], wanted: Bool, w: Work, t: Nat, y: Nat,
    e: Eq[follow(batch, wanted, w, t).marked(y), True],
) -> Or[Eq[w.marked(y), True], Member[y, follow(batch, wanted, w, t).gray]]:
    match wanted:
        case True:
            return push_new(batch(t) and not w.marked(t), w, t, y, e)
        case False:
            return Inl(e)


def visit_keeps(
    batch: Fn[Nat, Bool], u: Nat, edges: List[Edge], w: Work, y: Nat, e: Eq[w.marked(y), True],
) -> Eq[visit(batch, u, edges, w).marked(y), True]:
    match edges:
        case Nil():
            return e
        case Cons(Ref(s, t), rest):
            return visit_keeps(
                batch, u, rest, follow(batch, s == u, w, t), y, follow_keeps(batch, s == u, w, t, y, e)
            )


def visit_queues(
    batch: Fn[Nat, Bool], u: Nat, edges: List[Edge], w: Work, y: Nat, m: Member[y, w.gray],
) -> Member[y, visit(batch, u, edges, w).gray]:
    match edges:
        case Nil():
            return m
        case Cons(Ref(s, t), rest):
            return visit_queues(
                batch, u, rest, follow(batch, s == u, w, t), y, follow_queues(batch, s == u, w, t, y, m)
            )


def visit_new(
    batch: Fn[Nat, Bool], u: Nat, edges: List[Edge], w: Work, y: Nat,
    e: Eq[visit(batch, u, edges, w).marked(y), True],
) -> Or[Eq[w.marked(y), True], Member[y, visit(batch, u, edges, w).gray]]:
    match edges:
        case Nil():
            return Inl(e)
        case Cons(Ref(s, t), rest):
            match visit_new(batch, u, rest, follow(batch, s == u, w, t), y, e):
                case Inr(queued):
                    return Inr(queued)
                case Inl(before):
                    match follow_new(batch, s == u, w, t, y, before):
                        case Inl(old):
                            return Inl(old)
                        case Inr(queued):
                            return Inr(visit_queues(batch, u, rest, follow(batch, s == u, w, t), y, queued))


def visit_reads(
    batch: Fn[Nat, Bool], u: Nat, edges: List[Edge], w: Work, t: Nat,
    edge: Member[Ref(u, t), edges], chosen: Eq[batch(t), True],
) -> Eq[visit(batch, u, edges, w).marked(t), True]:
    """No reference of the scanned object is missed."""
    match edges, edge:
        case (Cons(_, rest), First()):
            return visit_keeps(
                batch, u, rest, follow(batch, u == u, w, t), t,
                rewrite(nat_eq_refl(u), shade_marks(batch, w, t, chosen)),
            )
        case (Cons(Ref(a, b), rest), Later(below)):
            return visit_reads(batch, u, rest, follow(batch, a == u, w, b), t, below, chosen)


# -- the invariant of marking ------------------------------------------------

def Settled(batch: Fn[Nat, Bool], edges: List[Edge], marked: Fn[Nat, Bool], x: Nat) -> Type:
    """Everything of the batch that ``x`` refers to is marked."""
    return Pi[Nat, lambda t: Fn[Member[Ref(x, t), edges], Eq[batch(t), True], Eq[marked(t), True]]]


def Tricolor(batch: Fn[Nat, Bool], edges: List[Edge], w: Work) -> Type:
    """A marked object is queued or settled."""
    return Pi[Nat, lambda x: Fn[
        Eq[w.marked(x), True], Or[Member[x, w.gray], Settled(batch, edges, w.marked, x)]
    ]]


def seeded(
    batch: Fn[Nat, Bool], edges: List[Edge], w: Work, x: Nat, good: Tricolor(batch, edges, w),
    y: Nat, e: Eq[shade(batch, w, x).marked(y), True],
) -> Or[Member[y, shade(batch, w, x).gray], Settled(batch, edges, shade(batch, w, x).marked, y)]:
    match push_new(batch(x) and not w.marked(x), w, x, y, e):
        case Inr(queued):
            return Inl(queued)
        case Inl(old):
            match good(y)(old):
                case Inl(queued):
                    return Inl(push_queues(batch(x) and not w.marked(x), w, x, y, queued))
                case Inr(settled):
                    return Inr(lambda t: lambda edge: lambda chosen: push_keeps(
                        batch(x) and not w.marked(x), w, x, t, settled(t)(edge)(chosen)
                    ))


def seed_step(batch: Fn[Nat, Bool], edges: List[Edge], w: Work, x: Nat, good: Tricolor(batch, edges, w)) -> Tricolor(
    batch, edges, shade(batch, w, x)
):
    return lambda y: lambda e: seeded(batch, edges, w, x, good, y, e)


def scanned(
    batch: Fn[Nat, Bool], edges: List[Edge], marked: Fn[Nat, Bool], u: Nat, rest: List[Nat],
    good: Tricolor(batch, edges, Working(marked, Cons(u, rest))),
    y: Nat, e: Eq[visit(batch, u, edges, Working(marked, rest)).marked(y), True],
) -> Or[
    Member[y, visit(batch, u, edges, Working(marked, rest)).gray],
    Settled(batch, edges, visit(batch, u, edges, Working(marked, rest)).marked, y),
]:
    match visit_new(batch, u, edges, Working(marked, rest), y, e):
        case Inr(queued):
            return Inl(queued)
        case Inl(old):
            match good(y)(old):
                case Inl(First()):
                    return Inr(lambda t: lambda edge: lambda chosen: visit_reads(
                        batch, u, edges, Working(marked, rest), t, edge, chosen
                    ))
                case Inl(Later(queued)):
                    return Inl(visit_queues(batch, u, edges, Working(marked, rest), y, queued))
                case Inr(settled):
                    return Inr(lambda t: lambda edge: lambda chosen: visit_keeps(
                        batch, u, edges, Working(marked, rest), t, settled(t)(edge)(chosen)
                    ))


def act_step(
    batch: Fn[Nat, Bool], edges: List[Edge], w: Work, action: Action, good: Tricolor(batch, edges, w),
) -> Tricolor(batch, edges, act(batch, edges, w, action)):
    match action:
        case Seed(x):
            return seed_step(batch, edges, w, x, good)
        case Scan():
            match w:
                case Working(marked, Nil()):
                    return good
                case Working(marked, Cons(u, rest)):
                    return lambda y: lambda e: scanned(batch, edges, marked, u, rest, good, y, e)


def mark_steps(
    batch: Fn[Nat, Bool], edges: List[Edge], w: Work, order: List[Action], good: Tricolor(batch, edges, w),
) -> Tricolor(batch, edges, mark(batch, edges, w, order)):
    match order:
        case Nil():
            return good
        case Cons(action, rest):
            return mark_steps(
                batch, edges, act(batch, edges, w, action), rest, act_step(batch, edges, w, action, good)
            )


def none_marked(x: Nat, e: Eq[False, True]) -> Empty:
    return impossible(e)


def tricolor(batch: Fn[Nat, Bool], edges: List[Edge], order: List[Action]) -> Tricolor(
    batch, edges, marks_after(batch, edges, order)
):
    """Whatever the order of the work, a marked object is queued or settled."""
    return mark_steps(
        batch, edges, Working(nothing(), Nil()), order, lambda x: lambda e: absurd(none_marked(x, e))
    )


def not_queued(y: Nat, gray: List[Nat], empty: Eq[gray, Nil()], m: Member[y, gray]) -> Empty:
    match empty:
        case Refl():
            return impossible(m)


def drained(
    batch: Fn[Nat, Bool], edges: List[Edge], order: List[Action],
    empty: Eq[marks_after(batch, edges, order).gray, Nil()],
    x: Nat, e: Eq[marks_after(batch, edges, order).marked(x), True],
) -> Settled(batch, edges, marks_after(batch, edges, order).marked, x):
    match tricolor(batch, edges, order)(x)(e):
        case Inl(queued):
            return absurd(not_queued(x, marks_after(batch, edges, order).gray, empty, queued))
        case Inr(settled):
            return settled


# -- the verdict -------------------------------------------------------------

def kept(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], x: Nat,
) -> Bool:
    """Whether the count check or a root makes ``x`` a seed."""
    return retain(batch(x), counts(x), inside(batch, edges, x), held(x), rooted(x), finalized(x))


class Passed[
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
](Data):
    """The marking pass is over: its queue is empty and no seed was skipped."""


@dataclass(frozen=True)
class Pass[
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
](Passed[batch, edges, counts, held, rooted, finalized, order]):
    empty: Eq[marks_after(batch, edges, order).gray, Nil()]
    seeded: Pi[Nat, lambda x: Fn[
        Eq[batch(x), True], Eq[kept(batch, edges, counts, held, rooted, finalized, x), True],
        Eq[marks_after(batch, edges, order).marked(x), True],
    ]]


def reclaimed(batch: Fn[Nat, Bool], marked: Fn[Nat, Bool], x: Nat) -> Bool:
    return batch(x) and not marked(x)


def Exact(edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat], held: Fn[Nat, Bool]) -> Type:
    """A count is the owners outside the graph, the references in it and the hold."""
    return Pi[Nat, lambda x: Eq[counts(x), counted(owners(x), into(edges, x), held(x))]]


def positive_of(n: Nat, more: Nat, e: Eq[n, suc(more)]) -> Eq[positive(n), True]:
    match e:
        case Refl():
            return Refl()


def below_one(n: Nat, none: Eq[1 <= n, False]) -> Eq[n, 0]:
    match n:
        case 0:
            return Refl()
        case _:
            return impossible(none)


def positive_external(
    external: Nat, internal: Nat, held: Bool, more: Eq[1 <= external, True],
) -> Eq[positive(residual(counted(external, internal, held), internal, held)), True]:
    match external:
        case 0:
            return impossible(more)
        case _:
            return positive_of(
                residual(counted(external, internal, held), internal, held), external - 1,
                exact_residue(external, internal, held),
            )


def hold_same(a: Nat, b: Nat, held: Bool, e: Eq[a, b]) -> Eq[
    suc(a) if held else a, suc(b) if held else b
]:
    match e:
        case Refl():
            return Refl()


def regroup(
    batch: Fn[Nat, Bool], edges: List[Edge], owners: Nat, held: Bool, x: Nat,
) -> Eq[
    counted(owners, into(edges, x), held),
    counted(owners + outside(batch, edges, x), inside(batch, edges, x), held),
]:
    """Seen from the batch, the references from outside it are owners."""
    return hold_same(
        owners + into(edges, x), owners + outside(batch, edges, x) + inside(batch, edges, x), held,
        trans(
            add_cong_right(
                owners, into(edges, x), outside(batch, edges, x) + inside(batch, edges, x),
                split_into(batch, edges, x),
            ),
            sym(add_assoc(owners, outside(batch, edges, x), inside(batch, edges, x))),
        ),
    )


def kept_when_owned(
    batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
    held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool],
    exact: Exact(edges, owners, counts, held), x: Nat,
    more: Eq[1 <= owners(x) + outside(batch, edges, x), True],
) -> Eq[kept(batch, edges, counts, held, rooted, finalized, x), True]:
    return or_right(
        rooted(x),
        positive(residual(counts(x), inside(batch, edges, x), held(x)))
        or (not batch(x) or (counts(x) == 0 and not finalized(x))),
        or_left(
            positive(residual(counts(x), inside(batch, edges, x), held(x))),
            not batch(x) or (counts(x) == 0 and not finalized(x)),
            subst(
                lambda n: Eq[positive(residual(n, inside(batch, edges, x), held(x))), True],
                sym(trans(exact(x), regroup(batch, edges, owners(x), held(x), x))),
                positive_external(
                    owners(x) + outside(batch, edges, x), inside(batch, edges, x), held(x), more
                ),
            ),
        ),
    )


def never_kept(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
    passed: Passed[batch, edges, counts, held, rooted, finalized, order], x: Nat,
    gone: Eq[reclaimed(batch, marks_after(batch, edges, order).marked, x), True],
    seed: Eq[kept(batch, edges, counts, held, rooted, finalized, x), True],
) -> Empty:
    """The pass marked every seed, so nothing it reclaims was one."""
    match passed:
        case Pass(_, seeded):
            return clash(
                marks_after(batch, edges, order).marked(x),
                seeded(x)(band_left(
                    batch(x), not marks_after(batch, edges, order).marked(x), gone
                ))(seed),
                not_true(
                    marks_after(batch, edges, order).marked(x),
                    band_right(batch(x), not marks_after(batch, edges, order).marked(x), gone),
                ),
            )


def only_reclaimed_refer(
    batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
    held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
    exact: Exact(edges, owners, counts, held),
    passed: Passed[batch, edges, counts, held, rooted, finalized, order],
    s: Nat, v: Nat, edge: Member[Ref(s, v), edges],
    gone: Eq[reclaimed(batch, marks_after(batch, edges, order).marked, v), True],
) -> Eq[reclaimed(batch, marks_after(batch, edges, order).marked, s), True]:
    """No surviving object refers to a reclaimed one."""
    match look(batch(s)):
        case Inr(out):
            return absurd(never_kept(
                batch, edges, counts, held, rooted, finalized, order, passed, v, gone,
                kept_when_owned(
                    batch, edges, owners, counts, held, rooted, finalized, exact, v,
                    le_trans(
                        1, outside(batch, edges, v), owners(v) + outside(batch, edges, v),
                        outside_counts(batch, edges, s, v, edge, out),
                        le_add_left(owners(v), outside(batch, edges, v)),
                    ),
                ),
            ))
        case Inl(chosen):
            match look(marks_after(batch, edges, order).marked(s)):
                case Inr(unmarked):
                    return both(chosen, not_of_false(marks_after(batch, edges, order).marked(s), unmarked))
                case Inl(reached):
                    match passed:
                        case Pass(empty, _):
                            return absurd(clash(
                                marks_after(batch, edges, order).marked(v),
                                drained(batch, edges, order, empty, s, reached)(v)(edge)(band_left(
                                    batch(v), not marks_after(batch, edges, order).marked(v), gone
                                )),
                                not_true(
                                    marks_after(batch, edges, order).marked(v),
                                    band_right(
                                        batch(v), not marks_after(batch, edges, order).marked(v), gone
                                    ),
                                ),
                            ))


def reclaimed_is_unowned(
    batch: Fn[Nat, Bool], edges: List[Edge], owners: Fn[Nat, Nat], counts: Fn[Nat, Nat],
    held: Fn[Nat, Bool], rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
    exact: Exact(edges, owners, counts, held),
    passed: Passed[batch, edges, counts, held, rooted, finalized, order], v: Nat,
    gone: Eq[reclaimed(batch, marks_after(batch, edges, order).marked, v), True],
) -> Eq[owners(v), 0]:
    """No stack, global or handle owns a reclaimed object."""
    match look(1 <= owners(v)):
        case Inr(none):
            return below_one(owners(v), none)
        case Inl(owned):
            return absurd(never_kept(
                batch, edges, counts, held, rooted, finalized, order, passed, v, gone,
                kept_when_owned(
                    batch, edges, owners, counts, held, rooted, finalized, exact, v,
                    le_trans(
                        1, owners(v), owners(v) + outside(batch, edges, v), owned,
                        le_add(owners(v), outside(batch, edges, v)),
                    ),
                ),
            ))


def reclaimed_is_no_root(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
    passed: Passed[batch, edges, counts, held, rooted, finalized, order], v: Nat,
    gone: Eq[reclaimed(batch, marks_after(batch, edges, order).marked, v), True],
) -> Eq[rooted(v), False]:
    """Nor does a borrowed root name it, which adds nothing to its count."""
    match look(rooted(v)):
        case Inr(none):
            return none
        case Inl(root):
            return absurd(never_kept(
                batch, edges, counts, held, rooted, finalized, order, passed, v, gone,
                or_left(
                    rooted(v),
                    positive(residual(counts(v), inside(batch, edges, v), held(v)))
                    or (not batch(v) or (counts(v) == 0 and not finalized(v))),
                    root,
                ),
            ))


def seed_when_pending(rooted: Bool, positive: Bool, chosen: Bool, pending: Bool, e: Eq[pending, True]) -> Eq[
    rooted or (positive or (not chosen or pending)), True
]:
    return or_right(
        rooted, positive or (not chosen or pending),
        or_right(positive, not chosen or pending, or_right(not chosen, pending, e)),
    )


def pending_release_is_kept(
    batch: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool],
    rooted: Fn[Nat, Bool], finalized: Fn[Nat, Bool], order: List[Action],
    passed: Passed[batch, edges, counts, held, rooted, finalized, order], v: Nat,
    zero: Eq[counts(v), 0], other: Eq[finalized(v), False],
) -> Eq[reclaimed(batch, marks_after(batch, edges, order).marked, v), False]:
    """A zero count belongs to a thread that is about to free the object."""
    match look(reclaimed(batch, marks_after(batch, edges, order).marked, v)):
        case Inr(stays):
            return stays
        case Inl(gone):
            return absurd(never_kept(
                batch, edges, counts, held, rooted, finalized, order, passed, v, gone,
                seed_when_pending(
                    rooted(v), positive(residual(counts(v), inside(batch, edges, v), held(v))),
                    batch(v), counts(v) == 0 and not finalized(v),
                    both(nat_eq_of_eq(counts(v), 0, zero), not_of_false(finalized(v), other)),
                ),
            ))
