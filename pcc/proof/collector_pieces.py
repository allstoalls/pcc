"""Judging the garbage in pieces loses none of it.

The collector's concurrent pass finds candidates. One stop that judged them
all would grow with the garbage, so they are judged piece by piece. Any piece
is safe to judge (``collector_safety``). Here: when no reference joins a piece
to the rest of the candidates, the verdict on the piece frees every object of
it that one verdict on all of them would have freed.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.candidate_revalidation import positive, residual, retain
from pcc.proof.collection import (
    Action, Edge, First, Later, Member, Pass, Passed, Ref, Scan, Seed, Work, Working, act, drained, follow, inside, insert, kept, mark,
    marks_after, nothing, or_cases, push, reclaimed, scan, shade, tally, visit,
)
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.prelude import And, Both, Cons, Eq, Inl, Inr, List, Nil, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible
from pcc.proof.world_sight import both_true, left_of, right_of


def Within(all: Fn[Nat, Bool], piece: Fn[Nat, Bool]) -> Type:
    return Pi[Nat, lambda x: Fn[Eq[piece(x), True], Eq[all(x), True]]]


def Unjoined(all: Fn[Nat, Bool], piece: Fn[Nat, Bool], edges: List[Edge]) -> Type:
    """No reference leads from the piece to another candidate or back."""
    return Pi[Nat, lambda s: Pi[Nat, lambda t: Fn[
        Member[Ref(s, t), edges], Eq[all(s), True], Eq[all(t), True], Eq[piece(s), piece(t)]
    ]]]


def Seeds(batch: Fn[Nat, Bool], keeps: Fn[Nat, Bool], order: List[Action]) -> Type:
    """The marking starts only at objects that the count check or a root keeps."""
    return Pi[Nat, lambda x: Fn[Member[Seed(x), order], Eq[batch(x), True], Eq[keeps(x), True]]]


# -- the counts --------------------------------------------------------------


def outside_too(all: Fn[Nat, Bool], piece: Fn[Nat, Bool], within: Within(all, piece), s: Nat, no: Eq[all(s), False]) -> Eq[piece(s), False]:
    match look(piece(s)):
        case Inl(yes):
            return absurd(true_is_false(all(s), within(s)(yes), no))
        case Inr(out):
            return out


def same_source(
    all: Fn[Nat, Bool], piece: Fn[Nat, Bool], edges: List[Edge], within: Within(all, piece), apart: Unjoined(all, piece, edges), s: Nat, v: Nat,
    edge: Member[Ref(s, v), edges], here: Eq[piece(v), True],
) -> Eq[all(s), piece(s)]:
    match look(all(s)):
        case Inl(yes):
            return trans(yes, sym(trans(apart(s)(v)(edge)(yes)(within(v)(here)), here)))
        case Inr(no):
            return trans(no, sym(outside_too(all, piece, within, s, no)))


def tally_both(a: Bool, b: Bool, hit: Bool, n: Nat, m: Nat, e: Eq[a, b], f: Eq[n, m]) -> Eq[tally(a and hit, n), tally(b and hit, m)]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def tally_none(a: Bool, b: Bool, hit: Bool, n: Nat, m: Nat, no: Eq[hit, False], f: Eq[n, m]) -> Eq[tally(a and hit, n), tally(b and hit, m)]:
    match a, b, no, f:
        case (True, True, Refl(), Refl()):
            return Refl()
        case (True, False, Refl(), Refl()):
            return Refl()
        case (False, True, Refl(), Refl()):
            return Refl()
        case (False, False, Refl(), Refl()):
            return Refl()


def edge_to(edges: List[Edge], s: Nat, t: Nat, v: Nat, same: Eq[t, v]) -> Member[Ref(s, v), Cons(Ref(s, t), edges)]:
    match same:
        case Refl():
            return First()


def below(all: Fn[Nat, Bool], piece: Fn[Nat, Bool], edge: Edge, rest: List[Edge], apart: Unjoined(all, piece, Cons(edge, rest))) -> Unjoined(
    all, piece, rest
):
    return lambda s: lambda t: lambda m: apart(s)(t)(Later(m))


def same_inside(
    all: Fn[Nat, Bool], piece: Fn[Nat, Bool], edges: List[Edge], within: Within(all, piece), apart: Unjoined(all, piece, edges), v: Nat,
    here: Eq[piece(v), True],
) -> Eq[inside(all, edges, v), inside(piece, edges, v)]:
    """A member of the piece has as many references from the piece as from all the candidates."""
    match edges:
        case Nil():
            return Refl()
        case Cons(Ref(s, t), rest):
            match look(t == v):
                case Inl(same):
                    return tally_both(all(s), piece(s), t == v, inside(all, rest, v), inside(piece, rest, v), same_source(
                        all, piece, Cons(Ref(s, t), rest), within, apart, s, v, edge_to(rest, s, t, v, nat_eq_true(t, v, same)), here
                    ), same_inside(all, piece, rest, within, below(all, piece, Ref(s, t), rest, apart), v, here))
                case Inr(no):
                    return tally_none(all(s), piece(s), t == v, inside(all, rest, v), inside(piece, rest, v), no, same_inside(
                        all, piece, rest, within, below(all, piece, Ref(s, t), rest, apart), v, here
                    ))


def retain_same(a: Bool, b: Bool, c: Nat, i: Nat, j: Nat, held: Bool, rooted: Bool, finalized: Bool, e: Eq[a, b], f: Eq[i, j]) -> Eq[
    retain(a, c, i, held, rooted, finalized), retain(b, c, j, held, rooted, finalized)
]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def same_seeds(
    all: Fn[Nat, Bool], piece: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    finalized: Fn[Nat, Bool], within: Within(all, piece), apart: Unjoined(all, piece, edges), v: Nat, here: Eq[piece(v), True],
) -> Eq[kept(all, edges, counts, held, rooted, finalized, v), kept(piece, edges, counts, held, rooted, finalized, v)]:
    return retain_same(
        all(v), piece(v), counts(v), inside(all, edges, v), inside(piece, edges, v), held(v), rooted(v), finalized(v),
        trans(within(v)(here), sym(here)), same_inside(all, piece, edges, within, apart, v, here),
    )


# -- the marks ---------------------------------------------------------------


def Fine(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], y: Nat) -> Type:
    return And[Eq[piece(y), True], Eq[marks(y), True]]


class Held[piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], w: Work](Data):
    """The piece's marks are among those of the whole."""


@dataclass(frozen=True)
class Holds[piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], w: Work](Held[piece, marks, w]):
    marked: Pi[Nat, lambda y: Fn[Eq[w.marked(y), True], Fine(piece, marks, y)]]
    queued: Pi[Nat, lambda y: Fn[Member[y, w.gray], Fine(piece, marks, y)]]


def fine_at(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], x: Nat, y: Nat, same: Eq[y, x], fine: Fine(piece, marks, x)) -> Fine(piece, marks, y):
    match same:
        case Refl():
            return fine


def one_more(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], w: Work, x: Nat, fine: Fine(piece, marks, x), good: Pi[Nat, lambda y: Fn[
    Eq[w.marked(y), True], Fine(piece, marks, y)
]], y: Nat, e: Eq[y == x or w.marked(y), True]) -> Fine(piece, marks, y):
    match or_cases(y == x, w.marked(y), e):
        case Inl(same):
            return fine_at(piece, marks, x, y, nat_eq_true(y, x, same), fine)
        case Inr(old):
            return good(y)(old)


def one_queued(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], gray: List[Nat], x: Nat, fine: Fine(piece, marks, x), good: Pi[Nat, lambda y: Fn[
    Member[y, gray], Fine(piece, marks, y)
]], y: Nat, m: Member[y, Cons(x, gray)]) -> Fine(piece, marks, y):
    match m:
        case First():
            return fine
        case Later(old):
            return good(y)(old)


def push_held(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], fresh: Bool, w: Work, x: Nat, fine: Fn[Eq[fresh, True], Fine(piece, marks, x)], good: Held[
    piece, marks, w
]) -> Held[piece, marks, push(fresh, w, x)]:
    match fresh, good:
        case (True, Holds(marked, queued)):
            return Holds(
                lambda y: lambda e: one_more(piece, marks, w, x, fine(Refl()), marked, y, e),
                lambda y: lambda m: one_queued(piece, marks, w.gray, x, fine(Refl()), queued, y, m),
            )
        case (False, _):
            return good


def shade_held(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], w: Work, x: Nat, fine: Fn[Eq[piece(x), True], Eq[marks(x), True]], good: Held[
    piece, marks, w
]) -> Held[piece, marks, shade(piece, w, x)]:
    return push_held(piece, marks, piece(x) and not w.marked(x), w, x, lambda e: Both(
        left_of(piece(x), not w.marked(x), e), fine(left_of(piece(x), not w.marked(x), e))
    ), good)


def follow_held(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], wanted: Bool, w: Work, t: Nat, fine: Fn[Eq[wanted, True], Eq[piece(t), True], Eq[
    marks(t), True
]], good: Held[piece, marks, w]) -> Held[piece, marks, follow(piece, wanted, w, t)]:
    match wanted:
        case True:
            return shade_held(piece, marks, w, t, fine(Refl()), good)
        case False:
            return good


def Closed(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], u: Nat, edges: List[Edge]) -> Type:
    """The marks of the whole follow every reference of ``u`` in the piece."""
    return Pi[Nat, lambda t: Fn[Member[Ref(u, t), edges], Eq[piece(t), True], Eq[marks(t), True]]]


def edge_from(rest: List[Edge], s: Nat, u: Nat, t: Nat, same: Eq[s, u]) -> Member[Ref(u, t), Cons(Ref(s, t), rest)]:
    match same:
        case Refl():
            return First()


def visit_held(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], u: Nat, edges: List[Edge], w: Work, closed: Closed(piece, marks, u, edges), good: Held[
    piece, marks, w
]) -> Held[piece, marks, visit(piece, u, edges, w)]:
    match edges:
        case Nil():
            return good
        case Cons(Ref(s, t), rest):
            return visit_held(
                piece, marks, u, rest, follow(piece, s == u, w, t), lambda v: lambda m: closed(v)(Later(m)), follow_held(
                    piece, marks, s == u, w, t, lambda same: closed(t)(edge_from(rest, s, u, t, nat_eq_true(s, u, same))), good
                )
            )


def act_held(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], edges: List[Edge], w: Work, action: Action, seed: Pi[Nat, lambda x: Fn[
    Eq[action, Seed(x)], Eq[piece(x), True], Eq[marks(x), True]
]], closed: Pi[Nat, lambda u: Fn[Fine(piece, marks, u), Closed(piece, marks, u, edges)]], good: Held[piece, marks, w]) -> Held[
    piece, marks, act(piece, edges, w, action)
]:
    match action, w, good:
        case (Seed(x), _, _):
            return shade_held(piece, marks, w, x, seed(x)(Refl()), good)
        case (Scan(), Working(_, Nil()), _):
            return good
        case (Scan(), Working(marked, Cons(u, rest)), Holds(fine, queued)):
            return visit_held(
                piece, marks, u, edges, Working(marked, rest), closed(u)(queued(u)(First())), Holds(fine, lambda y: lambda m: queued(y)(Later(m)))
            )


def first_seed(action: Action, rest: List[Action], x: Nat, e: Eq[action, Seed(x)]) -> Member[Seed(x), Cons(action, rest)]:
    match e:
        case Refl():
            return First()


def mark_held(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], edges: List[Edge], w: Work, order: List[Action], seeds: Seeds(piece, marks, order), closed: Pi[
    Nat, lambda u: Fn[Fine(piece, marks, u), Closed(piece, marks, u, edges)]
], good: Held[piece, marks, w]) -> Held[piece, marks, mark(piece, edges, w, order)]:
    match order:
        case Nil():
            return good
        case Cons(action, rest):
            return mark_held(
                piece, marks, edges, act(piece, edges, w, action), rest, lambda x: lambda m: seeds(x)(Later(m)), closed,
                act_held(piece, marks, edges, w, action, lambda x: lambda e: seeds(x)(first_seed(action, rest, x, e)), closed, good),
            )


# -- the theorem -------------------------------------------------------------


def no_member(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], y: Nat, m: Member[y, Nil()]) -> Fine(piece, marks, y):
    return impossible(m)


def nothing_held(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool]) -> Held[piece, marks, Working(nothing(), Nil())]:
    return Holds(lambda y: lambda e: absurd(true_is_false(False, e, Refl())), lambda y: lambda m: no_member(piece, marks, y, m))


def right_side(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], x: Nat, fine: Fine(piece, marks, x)) -> Eq[marks(x), True]:
    match fine:
        case Both(_, yes):
            return yes


def stays_unmarked(piece: Fn[Nat, Bool], marks: Fn[Nat, Bool], w: Work, x: Nat, good: Held[piece, marks, w], no: Eq[marks(x), False]) -> Eq[
    w.marked(x), False
]:
    match look(w.marked(x)), good:
        case (Inr(out), _):
            return out
        case (Inl(yes), Holds(marked, _)):
            return absurd(true_is_false(marks(x), right_side(piece, marks, x, marked(x)(yes)), no))


def was_false(b: Bool, e: Eq[not b, True]) -> Eq[b, False]:
    match b:
        case True:
            return absurd(true_is_false(False, e, Refl()))
        case False:
            return Refl()


def now_free(a: Bool, b: Bool, here: Eq[a, True], no: Eq[b, False]) -> Eq[a and not b, True]:
    match here, no:
        case (Refl(), Refl()):
            return Refl()


def piece_frees_as_much(
    all: Fn[Nat, Bool], piece: Fn[Nat, Bool], edges: List[Edge], counts: Fn[Nat, Nat], held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    finalized: Fn[Nat, Bool], whole: List[Action], part: List[Action], within: Within(all, piece), apart: Unjoined(all, piece, edges),
    passed: Passed[all, edges, counts, held, rooted, finalized, whole],
    seeds: Seeds(piece, lambda x: kept(piece, edges, counts, held, rooted, finalized, x), part), x: Nat, here: Eq[piece(x), True],
    gone: Eq[reclaimed(all, marks_after(all, edges, whole).marked, x), True],
) -> Eq[reclaimed(piece, marks_after(piece, edges, part).marked, x), True]:
    match passed:
        case Pass(empty, seeded):
            return now_free(piece(x), marks_after(piece, edges, part).marked(x), here, stays_unmarked(
                piece, marks_after(all, edges, whole).marked, marks_after(piece, edges, part), x, mark_held(
                    piece, marks_after(all, edges, whole).marked, edges, Working(nothing(), Nil()), part,
                    lambda y: lambda m: lambda inp: seeded(y)(within(y)(inp))(trans(
                        same_seeds(all, piece, edges, counts, held, rooted, finalized, within, apart, y, inp), seeds(y)(m)(inp)
                    )),
                    lambda u: lambda fine: lambda t: lambda edge: lambda inp: drained(
                        all, edges, whole, empty, u, right_side(piece, marks_after(all, edges, whole).marked, u, fine)
                    )(t)(edge)(within(t)(inp)),
                    nothing_held(piece, marks_after(all, edges, whole).marked),
                ), was_false(marks_after(all, edges, whole).marked(x), right_of(all(x), not marks_after(all, edges, whole).marked(x), gone)),
            ))
