"""Detect the family slot in the domains of a core constructor.

The most recent variable of the outer signature names the family. In
domain i it has index i. Replace only that variable by a closed term.
Unchanged syntax is equivalent to independence from its interpretation.
Use this on normal forms, before any comparison erases lambda labels.
"""
from __future__ import annotations
from pcc.proof.prelude import (
    And, Both, Cons, Dec, Empty, Eq, Exists, Just, Maybe, Nil, No, Nothing, Pair, Refl, Tt, Yes, absurd, cong, sym, trans,
)
from pcc.proof.rules_consistent import height
from pcc.proof.rules_fits import Small, larger
from pcc.proof.rules_normal import Halts, Normal, Tower, first_part, halts_so_high, normal_pars, pars_normal, valid_height
from pcc.proof.rules_record import Terms, item, scope
from pcc.proof.rules_record_decide import Halting, left_low, right_low
from pcc.proof.rules_record_eligible import Eligible, Single, decide
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_specialize import outer_valid
from pcc.proof.rules_reduction import Pars
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import Num, Sort, Subst, Term, Var, ids, subst, subst_cong, subst_ids, subst_subst
from pcc.proof.rules_typing import More, Valid
from pcc.proof.runtime import Bool, Fn, Level, Nat, Pi, Type, impossible
from pcc.proof.terminate import same_number


def mask(i: Nat, x: Nat) -> Term:
    match same_number(x, i):
        case Yes(_):
            return Num()
        case No(_):
            return Var(x)


type Off[i: Nat, s: Subst, u: Subst] = Pi[Nat, lambda x: Fn[Fn[Eq[x, i], Empty], Eq[s(x), u(x)]]]
type Independent[i: Nat, t: Term] = Pi[Subst, lambda s: Pi[Subst, lambda u: Fn[Off[i, s, u], Eq[subst(s, t), subst(u, t)]]]]


def elsewhere(i: Nat, x: Nat, different: Fn[Eq[x, i], Empty]) -> Eq[mask(i, x), ids(x)]:
    match same_number(x, i):
        case Yes(e):
            return absurd(different(e))
        case No(_):
            return Refl()


def masked(i: Nat, x: Nat, s: Subst, u: Subst, off: Off[i, s, u]) -> Eq[subst(s, mask(i, x)), subst(u, mask(i, x))]:
    match same_number(x, i):
        case Yes(_):
            return Refl()
        case No(away):
            return off(x)(away)


def unchanged(i: Nat, t: Term, h: Independent[i, t]) -> Eq[subst(lambda j: mask(i, j), t), t]:
    return trans(h(lambda j: mask(i, j))(ids)(lambda x: lambda away: elsewhere(i, x, away)), subst_ids(t))


def independent(
    i: Nat, t: Term, e: Eq[subst(lambda j: mask(i, j), t), t], s: Subst, u: Subst, off: Off[i, s, u],
) -> Eq[subst(s, t), subst(u, t)]:
    return trans(
        trans(cong(lambda v: subst(s, v), sym(e)), subst_subst(s, lambda j: mask(i, j), t)),
        trans(
            subst_cong(lambda j: subst(s, mask(i, j)), lambda j: subst(u, mask(i, j)), lambda j: masked(i, j, s, u, off), t),
            trans(sym(subst_subst(u, lambda j: mask(i, j), t)), cong(lambda v: subst(u, v), e)),
        ),
    )


def occurrence(i: Nat, domain: Maybe[Term]) -> Bool:
    match domain:
        case Nothing():
            return True
        case Just(t):
            match same_term(subst(lambda j: mask(i, j), t), t):
                case Yes(_):
                    return False
                case No(_):
                    return True


def Free(i: Nat, domain: Maybe[Term]) -> Type:
    match domain:
        case Nothing():
            return Empty
        case Just(t):
            return Independent[i, t]


def free(i: Nat, domain: Maybe[Term], e: Eq[occurrence(i, domain), False]) -> Free(i, domain):
    match domain:
        case Nothing():
            return impossible(e)
        case Just(t):
            match same_term(subst(lambda j: mask(i, j), t), t):
                case Yes(h):
                    return lambda s: lambda u: lambda off: independent(i, t, h, s, u, off)
                case No(_):
                    return impossible(e)


def unmentioned(i: Nat, domain: Maybe[Term], h: Free(i, domain)) -> Eq[occurrence(i, domain), False]:
    match domain:
        case Nothing():
            return impossible(h)
        case Just(t):
            match same_term(subst(lambda j: mask(i, j), t), t):
                case Yes(_):
                    return Refl()
                case No(apart):
                    return absurd(apart(unchanged(i, t, h)))


def binder_height(ctx: Terms, a: Term, valid: Valid[Cons(a, ctx)]) -> Nat:
    match valid:
        case More(i, h, d):
            return larger(valid_height(h), height(Sort(i), d))


def binder_halts[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, a: Term,
    valid: Valid[Cons(a, ctx)], ok: Small[binder_height(ctx, a, valid), n],
) -> Halts[a]:
    match valid:
        case More(i, h, d):
            return first_part(halts_so_high(n, low, tower, ctx, a, Sort(i), h, d, ok))


def domain_height(ctx: Terms, ts: Terms, valid: Valid[scope(ctx, ts)]) -> Nat:
    match ts:
        case Nil():
            return 0
        case Cons(a, rest):
            return larger(binder_height(ctx, a, outer_valid(Cons(a, ctx), rest, valid)), domain_height(Cons(a, ctx), rest, valid))


def normalize[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, ts: Terms,
    valid: Valid[scope(ctx, ts)], ok: Small[domain_height(ctx, ts, valid), n],
) -> Halting(ts):
    match ts:
        case Nil():
            return Tt()
        case Cons(a, rest):
            before = outer_valid(Cons(a, ctx), rest, valid)
            p = binder_height(ctx, a, before)
            q = domain_height(Cons(a, ctx), rest, valid)
            return Both(
                binder_halts(n, low, tower, ctx, a, before, left_low(p, q, n, ok)),
                normalize(n, low, tower, Cons(a, ctx), rest, valid, right_low(p, q, n, ok)),
            )


def append(ps: Terms, ts: Terms) -> Terms:
    match ps:
        case Nil():
            return ts
        case Cons(a, rest):
            return Cons(a, append(rest, ts))


def combined(ctx: Terms, ps: Terms, ts: Terms, h: Valid[scope(scope(ctx, ps), ts)]) -> Valid[scope(ctx, append(ps, ts))]:
    match ps:
        case Nil():
            return h
        case Cons(a, rest):
            return combined(Cons(a, ctx), rest, ts, h)


def normal_at(ts: Terms, h: Halting(ts), i: Nat) -> Maybe[Term]:
    match ts:
        case Nil():
            return Nothing()
        case Cons(_, rest):
            match h, i:
                case (Both(Pair(k, _), _), 0):
                    return Just(k)
                case (Both(_, tail), _):
                    return normal_at(rest, tail, i - 1)


def hits(ts: Terms, h: Halting(ts), i: Nat) -> Bool:
    return occurrence(i, normal_at(ts, h, i))


def Avoids(i: Nat, a: Maybe[Term]) -> Type:
    match a:
        case Nothing():
            return Empty
        case Just(t):
            return Exists[Term, lambda k: And[Pars[t, k], And[Normal[k], Independent[i, k]]]]


def witness(ts: Terms, h: Halting(ts), i: Nat, slot: Nat, ok: Free(slot, normal_at(ts, h, i))) -> Avoids(slot, item(ts, i)):
    match ts:
        case Nil():
            return impossible(ok)
        case Cons(_, rest):
            match h, i:
                case (Both(Pair(k, Both(run, normal)), _), 0):
                    return Pair(k, Both(run, Both(normal, ok)))
                case (Both(_, tail), _):
                    return witness(rest, tail, i - 1, slot, ok)


def any_run(ts: Terms, h: Halting(ts), i: Nat, slot: Nat, ok: Avoids(slot, item(ts, i))) -> Free(slot, normal_at(ts, h, i)):
    match ts:
        case Nil():
            return impossible(ok)
        case Cons(a, rest):
            match h, i:
                case (Both(Pair(k, Both(run, normal)), _), 0):
                    match ok:
                        case Pair(j, Both(path, Both(fixed, no_self))):
                            match normal_pars(k, normal, pars_normal(a, k, j, fixed, path, run)):
                                case Refl():
                                    return no_self
                case (Both(_, tail), _):
                    return any_run(rest, tail, i - 1, slot, ok)


type Record[g: Nat, indices: Nat, constructors: Nat, ps: Terms, ts: Terms] = And[
    Single[g, indices, constructors], And[
        Eq[0 < width(ts), True],
        Pi[Nat, lambda i: Fn[Eq[i < width(ps) + width(ts), True], Avoids(i, item(append(ps, ts), i))]]
    ]
]


def admit(g: Nat, k: Nat, c: Nat, ps: Terms, ts: Terms, h: Halting(append(ps, ts)), e: Eligible[
    g, k, c, width(ps), width(ts), lambda i: hits(append(ps, ts), h, i)
]) -> Record[g, k, c, ps, ts]:
    match e:
        case Both(shape, Both(nonempty, no_hits)):
            return Both(shape, Both(nonempty, lambda i: lambda lt: witness(
                append(ps, ts), h, i, i, free(i, normal_at(append(ps, ts), h, i), no_hits(i)(lt))
            )))


def qualifies(g: Nat, k: Nat, c: Nat, ps: Terms, ts: Terms, h: Halting(append(ps, ts)), e: Record[g, k, c, ps, ts]) -> Eligible[
    g, k, c, width(ps), width(ts), lambda i: hits(append(ps, ts), h, i)
]:
    match e:
        case Both(shape, Both(nonempty, no_family)):
            return Both(shape, Both(nonempty, lambda i: lambda lt: unmentioned(
                i, normal_at(append(ps, ts), h, i), any_run(append(ps, ts), h, i, i, no_family(i)(lt))
            )))


def classify(g: Nat, k: Nat, c: Nat, ps: Terms, ts: Terms, h: Halting(append(ps, ts))) -> Dec[Record[g, k, c, ps, ts]]:
    match decide(g, k, c, width(ps), width(ts), lambda i: hits(append(ps, ts), h, i)):
        case Yes(e):
            return Yes(admit(g, k, c, ps, ts, h, e))
        case No(apart):
            return No(lambda e: apart(qualifies(g, k, c, ps, ts, h, e)))


def classify_at[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], outer: Terms, kind: Term,
    g: Nat, k: Nat, c: Nat, ps: Terms, ts: Terms, valid: Valid[scope(scope(Cons(kind, outer), ps), ts)],
    ok: Small[domain_height(Cons(kind, outer), append(ps, ts), combined(Cons(kind, outer), ps, ts, valid)), n],
) -> Dec[Record[g, k, c, ps, ts]]:
    """The outer signature binds the family at slot zero. No occurrence flags are supplied."""
    ctx = Cons(kind, outer)
    return classify(g, k, c, ps, ts, normalize(n, low, tower, ctx, append(ps, ts), combined(ctx, ps, ts, valid), ok))
