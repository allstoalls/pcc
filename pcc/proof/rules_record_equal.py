"""Record conversion and its action on arbitrary dependent consumers.

Each observation is a core term. It can itself compare by computation
or function eta. A consumer is any term with one binder per field.
Agreement on the fields is necessary and sufficient at equal arity.
"""
from __future__ import annotations
from pcc.proof.arithmetic import suc_add
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Nil, Refl, Tt, Unit, cong, sym, trans
from pcc.proof.rules_consistent import beta_back, give
from pcc.proof.rules_erasure import Ext, across, adjust, erase, ext_application, ext_subst
from pcc.proof.rules_extensional import same, through, turn
from pcc.proof.rules_fits import Equivalent, one_less
from pcc.proof.rules_record import (
    Declaration, Member, Supplied, Terms, Value, bind, fields, observe, rebuild, replace, scope, use, use_typed,
)
from pcc.proof.rules_reduction import alike_turn
from pcc.proof.rules_terms import App, Lam, Num, Sort, Subst, Term, Var, ids, subst
from pcc.proof.rules_typing import Convert, Typed
from pcc.proof.runtime import Nat, Pi, Type, impossible, suc


def Agree(xs: Terms, ys: Terms) -> Type:
    match xs, ys:
        case (Nil(), Nil()):
            return Unit
        case (Cons(x, rest), Cons(y, tail)):
            return And[Ext[x, y], Agree(rest, tail)]
        case (_, _):
            return Empty


type Equal[readers: Terms, v: Value, w: Value] = Agree(fields(readers, v), fields(readers, w))


def reflexive(xs: Terms) -> Agree(xs, xs):
    match xs:
        case Nil():
            return Tt()
        case Cons(x, rest):
            return Both(same(erase(x)), reflexive(rest))


def eta(readers: Terms, v: Value) -> Equal[readers, v, rebuild(readers, v)]:
    return reflexive(fields(readers, v))


def symmetric(xs: Terms, ys: Terms, h: Agree(xs, ys)) -> Agree(ys, xs):
    match xs, ys:
        case (Nil(), Nil()):
            return Tt()
        case (Cons(_, rest), Cons(_, tail)):
            match h:
                case Both(e, more):
                    return Both(turn(e), symmetric(rest, tail, more))
        case (_, _):
            return impossible(h)


def transitive(xs: Terms, ys: Terms, zs: Terms, p: Agree(xs, ys), q: Agree(ys, zs)) -> Agree(xs, zs):
    match xs, ys, zs:
        case (Nil(), Nil(), Nil()):
            return Tt()
        case (Cons(_, l), Cons(y, m), Cons(_, r)):
            match p, q:
                case (Both(e, rest), Both(f, tail)):
                    return Both(through(erase(y), e, f), transitive(l, m, r, rest, tail))
        case (Nil(), Nil(), _):
            return impossible(q)
        case (Cons(_, _), Cons(_, _), _):
            return impossible(q)
        case (_, _, _):
            return impossible(p)


def replace_equal(s: Subst, xs: Terms, ys: Terms, h: Agree(xs, ys)) -> Agree(replace(s, xs), replace(s, ys)):
    match xs, ys:
        case (Nil(), Nil()):
            return Tt()
        case (Cons(x, rest), Cons(y, tail)):
            match h:
                case Both(e, more):
                    return Both(ext_subst(s, x, y, e), replace_equal(s, rest, tail, more))
        case (_, _):
            return impossible(h)


type Coincide[s: Subst, u: Subst] = Pi[Term, lambda t: Ext[subst(s, t), subst(u, t)]]


def one_more(s: Subst, u: Subst, h: Coincide[s, u], x: Term, y: Term, e: Ext[x, y], t: Term) -> Ext[
    subst(lambda i: give(s, x, i), t), subst(lambda i: give(u, y, i), t)
]:
    """Apply both substituted abstractions and contract. The comparison ignores the lambda label."""
    f = subst(s, Lam(Num(), t))
    g = subst(u, Lam(Num(), t))
    return across(
        App(f, x), App(g, y), subst(lambda i: give(s, x, i), t), subst(lambda i: give(u, y, i), t),
        alike_turn(beta_back(Num(), t, s, x)), ext_application(f, g, x, y, h(Lam(Num(), t)), e), alike_turn(beta_back(Num(), t, u, y)),
    )


def bind_equal(s: Subst, u: Subst, h: Coincide[s, u], xs: Terms, ys: Terms, equal: Agree(xs, ys)) -> Coincide[
    lambda i: bind(s, xs, i), lambda i: bind(u, ys, i)
]:
    match xs, ys:
        case (Nil(), Nil()):
            return h
        case (Cons(x, rest), Cons(y, tail)):
            match equal:
                case Both(e, more):
                    return bind_equal(
                        lambda i: give(s, x, i), lambda i: give(u, y, i), lambda t: one_more(s, u, h, x, y, e, t), rest, tail, more,
                    )
        case (_, _):
            return impossible(equal)


def use_equal(readers: Terms, v: Value, w: Value, e: Equal[readers, v, w], t: Term) -> Ext[use(readers, v, t), use(readers, w, t)]:
    return bind_equal(ids, ids, lambda u: same(erase(subst(ids, u))), fields(readers, v), fields(readers, w), e)(t)


def convert(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dw: Member(ctx, a, types, w), e: Equal[readers, v, w],
    b: Term, i: Nat, db: Typed[scope(ctx, types), b, Sort(i)], t: Term, d: Typed[ctx, t, use(readers, v, b)],
) -> Typed[ctx, t, use(readers, w, b)]:
    return Convert(use(readers, v, b), i, d, Equivalent(use_equal(readers, v, w, e, b)),
                   use_typed(ctx, a, types, readers, decl, w, dw, b, Sort(i), db))


def width(xs: Terms) -> Nat:
    match xs:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(width(rest))


def size(ctx: Terms, s: Subst, types: Terms, xs: Terms, d: Supplied(ctx, s, types, xs)) -> Eq[width(xs), width(types)]:
    match types, xs:
        case (Nil(), Nil()):
            return Refl()
        case (Cons(_, more), Cons(x, rest)):
            match d:
                case Both(_, tail):
                    return cong(suc, size(ctx, lambda j: give(s, x, j), more, rest, tail))
        case (_, _):
            return impossible(d)


def older(s: Subst, xs: Terms, i: Nat) -> Eq[bind(s, xs, i + width(xs)), s(i)]:
    match xs:
        case Nil():
            return Refl()
        case Cons(x, rest):
            return trans(
                cong(lambda j: bind(lambda k: give(s, x, k), rest, j), sym(suc_add(i, width(rest)))),
                older(lambda k: give(s, x, k), rest, suc(i)),
            )


type Pointwise[s: Subst, u: Subst] = Pi[Nat, lambda i: Ext[s(i), u(i)]]


def recover(
    s: Subst, u: Subst, xs: Terms, ys: Terms, length: Eq[width(xs), width(ys)],
    e: Pointwise[lambda i: bind(s, xs, i), lambda i: bind(u, ys, i)],
) -> Agree(xs, ys):
    match xs, ys:
        case (Nil(), Nil()):
            return Tt()
        case (Cons(x, rest), Cons(y, tail)):
            shorter = one_less(width(rest), width(tail), length)
            left = older(lambda j: give(s, x, j), rest, 0)
            right = trans(cong(lambda k: bind(lambda j: give(u, y, j), tail, 0 + k), shorter),
                          older(lambda j: give(u, y, j), tail, 0))
            return Both(
                adjust(cong(erase, sym(left)), cong(erase, sym(right)), e(0 + width(rest))),
                recover(lambda j: give(s, x, j), lambda j: give(u, y, j), rest, tail, shorter, e),
            )
        case (_, _):
            return impossible(length)


def necessary(
    ctx: Terms, a: Term, types: Terms, readers: Terms, decl: Declaration[ctx, a, types, readers],
    v: Value, w: Value, dv: Member(ctx, a, types, v), dw: Member(ctx, a, types, w),
    uses: Pi[Term, lambda t: Ext[use(readers, v, t), use(readers, w, t)]],
) -> Equal[readers, v, w]:
    """Selecting each field in turn suffices to recover fieldwise conversion."""
    return recover(
        ids, ids, fields(readers, v), fields(readers, w),
        trans(size(ctx, ids, types, fields(readers, v), observe(ctx, a, types, readers, decl, v, dv)),
              sym(size(ctx, ids, types, fields(readers, w), observe(ctx, a, types, readers, decl, w, dw)))),
        lambda i: uses(Var(i)),
    )
