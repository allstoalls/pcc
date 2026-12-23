"""The array that ``_collect`` fills holds exactly the objects that the model reclaims."""
from __future__ import annotations

from pcc.proof.arithmetic import both, not_of_false, nat_eq_true
from pcc.proof.candidate_revalidation import positive, residual
from pcc.proof.collection import Edge, inside, kept, look, reclaimed, seed_when_pending
from pcc.proof.collector_batch import Subset, Turn, Whole, turned
from pcc.proof.collector_progress import lit, seen
from pcc.proof.collector_recheck import finalizer_ran
from pcc.proof.collector_refinement import branch, no_flags, otherwise
from pcc.proof.collector_safety import Marked, Marks
from pcc.proof.collector_select import picked, unmarked
from pcc.proof.collector_verdict import listed, or_other
from pcc.proof.memory import Bits, Flags, flags_zero
from pcc.proof.prelude import Cons, Eq, Inl, Inr, Just, List, Maybe, Nil, Nothing, Or, Refl, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type


def among(v: Nat, us: List[Nat]) -> Bool:
    match us:
        case Nil():
            return False
        case Cons(u, rest):
            return v == u or among(v, rest)


def keeps(test: Fn[Flags, Bool], g: Fn[Nat, Flags], total: Fn[Nat, Nat], v: Nat) -> Bool:
    return test(g(v)) and 0 < total(v)


def same_kept(test: Fn[Flags, Bool], g: Fn[Nat, Flags], total: Fn[Nat, Nat], u: Nat, v: Nat, same: Eq[v == u, True]) -> Eq[
    keeps(test, g, total, v), keeps(test, g, total, u)
]:
    return cong(lambda x: keeps(test, g, total, x), nat_eq_true(v, u, same))


def joined_in(a: Bool, l: Bool, kv: Bool, r: Bool, p: Eq[r, l and kv], q: Fn[Eq[a, True], Eq[kv, True]]) -> Eq[
    a or r, (a or l) and kv
]:
    match a:
        case True:
            return sym(q(Refl()))
        case False:
            return p


def and_false(l: Bool) -> Eq[l and False, False]:
    match l:
        case True:
            return Refl()
        case False:
            return Refl()


def left_out(a: Bool, l: Bool, kv: Bool, r: Bool, p: Eq[r, l and kv], q: Fn[Eq[a, True], Eq[kv, False]]) -> Eq[
    r, (a or l) and kv
]:
    match a:
        case True:
            return trans(p, trans(cong(lambda b: l and b, q(Refl())), trans(and_false(l), sym(q(Refl())))))
        case False:
            return p


def picked_are(test: Fn[Flags, Bool], g: Fn[Nat, Flags], total: Fn[Nat, Nat], items: List[Maybe[Nat]], v: Nat) -> Eq[
    among(v, picked(test, g, total, items)), listed(v, items) and keeps(test, g, total, v)
]:
    match items:
        case Nil():
            return Refl()
        case Cons(Nothing(), rest):
            return picked_are(test, g, total, rest, v)
        case Cons(Just(u), rest):
            match look(keeps(test, g, total, u)):
                case Inl(yes):
                    return trans(
                        cong(lambda us: among(v, us), branch(yes, Refl())),
                        joined_in(
                            v == u, listed(v, rest), keeps(test, g, total, v), among(v, picked(test, g, total, rest)),
                            picked_are(test, g, total, rest, v),
                            lambda same: trans(same_kept(test, g, total, u, v, same), yes),
                        ),
                    )
                case Inr(no):
                    return trans(
                        cong(lambda us: among(v, us), otherwise(no, Refl())),
                        left_out(
                            v == u, listed(v, rest), keeps(test, g, total, v), among(v, picked(test, g, total, rest)),
                            picked_are(test, g, total, rest, v),
                            lambda same: trans(same_kept(test, g, total, u, v, same), no),
                        ),
                    )


# -- the test is the missing mark --------------------------------------------

def tests(t: Turn) -> Fn[Flags, Bool]:
    """What the source asks about the state word: the whole word for a full collection, the mark for a subset."""
    match t:
        case Whole():
            return lambda f: flags_zero(f)
        case _:
            return lambda f: unmarked(f)


def not_twice(b: Bool) -> Eq[b, not not b]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def tests_mark(t: Turn, old: Flags, now: Flags, calm: Eq[turned(Whole(), old), no_flags()], how: Or[
    Eq[now, turned(t, old)], Eq[now, lit(turned(t, old))]
]) -> Eq[tests(t)(now), not seen(now)]:
    """A node starts a collection without the marks of an earlier one, so only the new mark can be set."""
    match t:
        case Whole():
            match how:
                case Inl(e):
                    return trans(cong(lambda f: flags_zero(f), trans(e, calm)), sym(
                        cong(lambda f: not seen(f), trans(e, calm))
                    ))
                case Inr(e):
                    return trans(cong(lambda f: flags_zero(f), trans(e, cong(lambda f: lit(f), calm))), sym(
                        cong(lambda f: not seen(f), trans(e, cong(lambda f: lit(f), calm)))
                    ))
        case _:
            return not_twice(unmarked(now))


def third(f: Flags) -> Bool:
    match f:
        case Bits(_, _, _, b3, _, _, _):
            return b3


def ran_not(old: Flags, calm: Eq[turned(Whole(), old), no_flags()]) -> Eq[finalizer_ran(old), False]:
    match old:
        case Bits(b0, b1, b2, b3, b4, b5, b6):
            match b3:
                case False:
                    return Refl()
                case True:
                    return cong(lambda f: third(f), calm)


def zero_or(n: Nat, no: Eq[0 < n, False]) -> Eq[n == 0, True]:
    match n:
        case 0:
            return Refl()
        case _:
            return sym(no)


def absorbs(batch: Bool, mark: Bool, some: Bool, more: Fn[Eq[some, False], Eq[batch, True], Eq[mark, True]]) -> Eq[
    batch and (not mark and some), batch and not mark
]:
    match batch, mark, some:
        case (False, _, _):
            return Refl()
        case (True, True, _):
            return Refl()
        case (True, False, True):
            return Refl()
        case (True, False, False):
            return more(Refl())(Refl())


def under(l: Bool, a: Bool, b: Bool, e: Fn[Eq[l, True], Eq[a, b]]) -> Eq[l and a, l and b]:
    match l:
        case True:
            return e(Refl())
        case False:
            return Refl()


def selected_are_reclaimed(
    t: Turn, flags: Fn[Nat, Flags], g: Fn[Nat, Flags], total: Fn[Nat, Nat], items: List[Maybe[Nat]], edges: List[Edge],
    held: Fn[Nat, Bool], rooted: Fn[Nat, Bool],
    calm: Pi[Nat, lambda v: Fn[Eq[listed(v, items), True], Eq[turned(Whole(), flags(v)), no_flags()]]],
    words: Pi[Nat, lambda v: Fn[
        Eq[listed(v, items), True], Or[Eq[g(v), turned(t, flags(v))], Eq[g(v), lit(turned(t, flags(v)))]]
    ]],
    done: Marked[
        lambda v: listed(v, items), edges, total, held, rooted, lambda v: finalizer_ran(flags(v)), lambda v: seen(g(v)),
    ],
    v: Nat,
) -> Eq[among(v, picked(tests(t), g, total, items)), reclaimed(lambda u: listed(u, items), lambda u: seen(g(u)), v)]:
    """A count of zero needs no test of its own: such an object was marked for the thread that frees it."""
    match done:
        case Marks(seeds, _):
            return trans(picked_are(tests(t), g, total, items, v), trans(
                under(listed(v, items), keeps(tests(t), g, total, v), not seen(g(v)) and 0 < total(v), lambda here: cong(
                    lambda b: b and 0 < total(v), tests_mark(t, flags(v), g(v), calm(v)(here), words(v)(here))
                )),
                absorbs(listed(v, items), seen(g(v)), 0 < total(v), lambda none: lambda here: seeds(v)(here)(
                    seed_when_pending(
                        rooted(v), positive(residual(total(v), inside(lambda u: listed(u, items), edges, v), held(v))),
                        listed(v, items), total(v) == 0 and not finalizer_ran(flags(v)),
                        both(zero_or(total(v), none), not_of_false(finalizer_ran(flags(v)), ran_not(flags(v), calm(v)(here)))),
                    )
                )),
            ))
