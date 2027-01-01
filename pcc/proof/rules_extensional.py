"""Parallel computation for comparing terms up to function eta.

The comparison works on a copy with a fixed lambda annotation (Num).
Only lambdas with that annotation contract. Real product domains, sorts
and data survive intact. This keeps the critical pair of beta and eta
joinable without changing the computational relation of rules_reduction.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Empty, Eq, Exists, Pair, Refl, Tt, Unit, cong, cong2, sym, trans
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Rename, Sort, Subst, Succ, Term, Var, Zero, ext, exts, first, ids, put_in, rename,
    rename_put_in, rename_shift, rename_subst, same_app, same_lam, same_prod, same_rec, shift, shift_put_in, subst,
    subst_cong, subst_ids, subst_put_in, subst_rename, subst_shift,
)
from pcc.proof.runtime import Data, Nat, Pi, Type, impossible, suc


class Step[t: Term, u: Term](Data):
    """One parallel step, with both ends explicit to the lemmas below."""


@dataclass(frozen=True)
class EVar[x: Nat](Step[Var(x), Var(x)]):
    pass


@dataclass(frozen=True)
class ESort[i: Nat](Step[Sort(i), Sort(i)]):
    pass


@dataclass(frozen=True)
class EProd[a: Term, b: Term, c: Term, d: Term](Step[Prod(a, b), Prod(c, d)]):
    domain: Step[a, c]
    result: Step[b, d]


@dataclass(frozen=True)
class ELam[a: Term, b: Term, c: Term, d: Term](Step[Lam(a, b), Lam(c, d)]):
    domain: Step[a, c]
    body: Step[b, d]


@dataclass(frozen=True)
class EApp[f: Term, m: Term, g: Term, n: Term](Step[App(f, m), App(g, n)]):
    fn: Step[f, g]
    arg: Step[m, n]


@dataclass(frozen=True)
class EBeta[b: Term, m: Term, u: Term](Step[App(Lam(Num(), b), m), u]):
    body: Term
    arg: Term
    left: Step[b, body]
    right: Step[m, arg]
    is_: Eq[u, put_in(body, arg)]


@dataclass(frozen=True)
class EEta[h: Term, g: Term](Step[Lam(Num(), App(h, Var(0))), g]):
    before: Term
    fresh: Eq[h, shift(before)]
    step: Step[h, shift(g)]


@dataclass(frozen=True)
class ENum(Step[Num(), Num()]):
    pass


@dataclass(frozen=True)
class EZero(Step[Zero(), Zero()]):
    pass


@dataclass(frozen=True)
class ESucc[k: Term, j: Term](Step[Succ(k), Succ(j)]):
    step: Step[k, j]


@dataclass(frozen=True)
class ERec[p: Term, z: Term, s: Term, k: Term, q: Term, y: Term, r: Term, j: Term](
    Step[Rec(p, z, s, k), Rec(q, y, r, j)]
):
    motive: Step[p, q]
    zero: Step[z, y]
    step: Step[s, r]
    number: Step[k, j]


@dataclass(frozen=True)
class EBase[p: Term, z: Term, s: Term, y: Term](Step[Rec(p, z, s, Zero()), y]):
    zero: Step[z, y]


@dataclass(frozen=True)
class EUnfold[p: Term, z: Term, s: Term, k: Term, u: Term](Step[Rec(p, z, s, Succ(k)), u]):
    q: Term
    y: Term
    r: Term
    j: Term
    motive: Step[p, q]
    zero: Step[z, y]
    step: Step[s, r]
    number: Step[k, j]
    is_: Eq[u, App(App(r, j), Rec(q, y, r, j))]


def still(t: Term) -> Step[t, t]:
    match t:
        case Var(_):
            return EVar()
        case Sort(_):
            return ESort()
        case Prod(a, b):
            return EProd(still(a), still(b))
        case Lam(a, b):
            return ELam(still(a), still(b))
        case App(f, a):
            return EApp(still(f), still(a))
        case Num():
            return ENum()
        case Zero():
            return EZero()
        case Succ(k):
            return ESucc(still(k))
        case Rec(p, z, s, k):
            return ERec(still(p), still(z), still(s), still(k))


def change[t: Term, u: Term, v: Term](e: Eq[u, v], r: Step[t, u]) -> Step[t, v]:
    match e:
        case Refl():
            return r


def rename_step(r: Rename, t: Term, u: Term, e: Step[t, u]) -> Step[rename(r, t), rename(r, u)]:
    match t, u, e:
        case (Var(_), _, EVar()):
            return EVar()
        case (Sort(_), _, ESort()):
            return ESort()
        case (Prod(a, b), Prod(c, d), EProd(x, y)):
            return EProd(rename_step(r, a, c, x), rename_step(lambda j: ext(r, j), b, d, y))
        case (Lam(a, b), Lam(c, d), ELam(x, y)):
            return ELam(rename_step(r, a, c, x), rename_step(lambda j: ext(r, j), b, d, y))
        case (App(f, m), App(g, n), EApp(x, y)):
            return EApp(rename_step(r, f, g, x), rename_step(r, m, n, y))
        case (App(Lam(_, b), m), _, EBeta(c, n, x, y, eq)):
            return EBeta(
                rename(lambda j: ext(r, j), c), rename(r, n), rename_step(lambda j: ext(r, j), b, c, x), rename_step(r, m, n, y),
                trans(cong(lambda v: rename(r, v), eq), rename_put_in(r, c, n)),
            )
        case (Lam(_, App(h, _)), _, EEta(f, eq, x)):
            return EEta(
                rename(r, f), trans(cong(lambda v: rename(lambda j: ext(r, j), v), eq), rename_shift(r, f)),
                change(rename_shift(r, u), rename_step(lambda j: ext(r, j), h, shift(u), x)),
            )
        case (Num(), _, ENum()):
            return ENum()
        case (Zero(), _, EZero()):
            return EZero()
        case (Succ(k), Succ(j), ESucc(x)):
            return ESucc(rename_step(r, k, j, x))
        case (Rec(p, z, s, k), Rec(q, y, v, j), ERec(a, b, c, d)):
            return ERec(rename_step(r, p, q, a), rename_step(r, z, y, b), rename_step(r, s, v, c), rename_step(r, k, j, d))
        case (Rec(_, z, _, _), _, EBase(x)):
            return EBase(rename_step(r, z, u, x))
        case (Rec(p, z, s, Succ(k)), _, EUnfold(q, y, v, j, a, b, c, d, eq)):
            return EUnfold(
                rename(r, q), rename(r, y), rename(r, v), rename(r, j), rename_step(r, p, q, a), rename_step(r, z, y, b),
                rename_step(r, s, v, c), rename_step(r, k, j, d), cong(lambda w: rename(r, w), eq),
            )


type Moves[s: Subst, r: Subst] = Pi[Nat, lambda x: Step[s(x), r(x)]]


def under(s: Subst, r: Subst, each: Moves[s, r], x: Nat) -> Step[exts(s, x), exts(r, x)]:
    match x:
        case 0:
            return EVar()
        case _:
            return rename_step(suc, s(x - 1), r(x - 1), each(x - 1))


def substitute(s1: Subst, s2: Subst, each: Moves[s1, s2], t: Term, u: Term, e: Step[t, u]) -> Step[subst(s1, t), subst(s2, u)]:
    match t, u, e:
        case (Var(index), _, EVar()):
            return each(index)
        case (Sort(_), _, ESort()):
            return ESort()
        case (Prod(a, b), Prod(c, d), EProd(x, y)):
            return EProd(substitute(s1, s2, each, a, c, x), substitute(
                lambda j: exts(s1, j), lambda j: exts(s2, j), lambda j: under(s1, s2, each, j), b, d, y))
        case (Lam(a, b), Lam(c, d), ELam(x, y)):
            return ELam(substitute(s1, s2, each, a, c, x), substitute(
                lambda j: exts(s1, j), lambda j: exts(s2, j), lambda j: under(s1, s2, each, j), b, d, y))
        case (App(f, m), App(g, n), EApp(x, y)):
            return EApp(substitute(s1, s2, each, f, g, x), substitute(s1, s2, each, m, n, y))
        case (App(Lam(_, b), m), _, EBeta(c, n, x, y, eq)):
            return EBeta(
                subst(lambda j: exts(s2, j), c), subst(s2, n),
                substitute(lambda j: exts(s1, j), lambda j: exts(s2, j), lambda j: under(s1, s2, each, j), b, c, x),
                substitute(s1, s2, each, m, n, y),
                trans(cong(lambda v: subst(s2, v), eq), subst_put_in(s2, c, n)),
            )
        case (Lam(_, App(h, _)), _, EEta(f, eq, x)):
            return EEta(
                subst(s1, f), trans(cong(lambda v: subst(lambda j: exts(s1, j), v), eq), subst_shift(s1, f)),
                change(subst_shift(s2, u), substitute(
                    lambda j: exts(s1, j), lambda j: exts(s2, j), lambda j: under(s1, s2, each, j), h, shift(u), x
                )),
            )
        case (Num(), _, ENum()):
            return ENum()
        case (Zero(), _, EZero()):
            return EZero()
        case (Succ(k), Succ(j), ESucc(x)):
            return ESucc(substitute(s1, s2, each, k, j, x))
        case (Rec(p, z, s, k), Rec(q, y, v, j), ERec(a, b, c, d)):
            return ERec(substitute(s1, s2, each, p, q, a), substitute(s1, s2, each, z, y, b),
                        substitute(s1, s2, each, s, v, c), substitute(s1, s2, each, k, j, d))
        case (Rec(_, z, _, _), _, EBase(x)):
            return EBase(substitute(s1, s2, each, z, u, x))
        case (Rec(p, z, s, Succ(k)), _, EUnfold(q, y, v, j, a, b, c, d, eq)):
            return EUnfold(
                subst(s2, q), subst(s2, y), subst(s2, v), subst(s2, j), substitute(s1, s2, each, p, q, a), substitute(s1, s2, each, z, y, b),
                substitute(s1, s2, each, s, v, c), substitute(s1, s2, each, k, j, d), cong(lambda w: subst(s2, w), eq),
            )


def plug_var(a: Term, b: Term, r: Step[a, b], x: Nat) -> Step[first(a, x), first(b, x)]:
    match x:
        case 0:
            return r
        case _:
            return EVar()


def plug(t: Term, u: Term, a: Term, b: Term, r: Step[t, u], s: Step[a, b]) -> Step[put_in(t, a), put_in(u, b)]:
    return substitute(lambda x: first(a, x), lambda x: first(b, x), lambda x: plug_var(a, b, s, x), t, u, r)


# -- a step cannot introduce a free variable ---------------------------------


def left(t: Term) -> Term:
    match t:
        case Prod(a, _):
            return a
        case Lam(a, _):
            return a
        case App(a, _):
            return a
        case Succ(a):
            return a
        case Rec(a, _, _, _):
            return a
        case _:
            return t


def right(t: Term) -> Term:
    match t:
        case Prod(_, b):
            return b
        case Lam(_, b):
            return b
        case App(_, b):
            return b
        case Rec(_, b, _, _):
            return b
        case _:
            return t


def step_part(t: Term) -> Term:
    match t:
        case Rec(_, _, s, _):
            return s
        case _:
            return t


def number_part(t: Term) -> Term:
    match t:
        case Rec(_, _, _, k):
            return k
        case _:
            return t


def cancel_shift(t: Term, u: Term, e: Eq[shift(t), shift(u)]) -> Eq[t, u]:
    return trans(sym(shift_put_in(t, Var(0))), trans(cong(lambda f: put_in(f, Var(0)), e), shift_put_in(u, Var(0))))


def support(s: Subst, r: Subst, t: Term, u: Term, e: Step[t, u], same: Eq[subst(s, t), subst(r, t)]) -> Eq[subst(s, u), subst(r, u)]:
    match t, e, u:
        case (Var(_), EVar(), _):
            return same
        case (Sort(_), ESort(), _):
            return Refl()
        case (Prod(a, b), EProd(x, y), Prod(c, d)):
            return same_prod(support(s, r, a, c, x, cong(left, same)), support(
                lambda i: exts(s, i), lambda i: exts(r, i), b, d, y, cong(right, same)
            ))
        case (Lam(a, b), ELam(x, y), Lam(c, d)):
            return same_lam(support(s, r, a, c, x, cong(left, same)), support(
                lambda i: exts(s, i), lambda i: exts(r, i), b, d, y, cong(right, same)
            ))
        case (App(f, m), EApp(x, y), App(g, n)):
            return same_app(support(s, r, f, g, x, cong(left, same)), support(s, r, m, n, y, cong(right, same)))
        case (App(Lam(_, b), m), EBeta(c, n, x, y, Refl()), _):
            return trans(subst_put_in(s, c, n), trans(cong2(
                lambda a: lambda w: put_in(a, w),
                support(lambda i: exts(s, i), lambda i: exts(r, i), b, c, x, cong(right, cong(left, same))),
                support(s, r, m, n, y, cong(right, same)),
            ), sym(subst_put_in(r, c, n))))
        case (Lam(_, App(h, _)), EEta(_, _, x), _):
            return cancel_shift(subst(s, u), subst(r, u), trans(sym(subst_shift(s, u)), trans(
                support(lambda i: exts(s, i), lambda i: exts(r, i), h, shift(u), x, cong(left, cong(right, same))), subst_shift(r, u)
            )))
        case (Num(), ENum(), _):
            return Refl()
        case (Zero(), EZero(), _):
            return Refl()
        case (Succ(k), ESucc(x), Succ(j)):
            return cong(Succ, support(s, r, k, j, x, cong(left, same)))
        case (Rec(p, z, w, k), ERec(a, b, c, d), Rec(q, y, v, j)):
            return same_rec(
                support(s, r, p, q, a, cong(left, same)), support(s, r, z, y, b, cong(right, same)),
                support(s, r, w, v, c, cong(step_part, same)), support(s, r, k, j, d, cong(number_part, same)),
            )
        case (Rec(_, z, _, _), EBase(x), _):
            return support(s, r, z, u, x, cong(right, same))
        case (Rec(p, z, w, Succ(k)), EUnfold(q, y, v, j, a, b, c, d, Refl()), _):
            step = support(s, r, w, v, c, cong(step_part, same))
            number = support(s, r, k, j, d, cong(left, cong(number_part, same)))
            return same_app(same_app(step, number), same_rec(
                support(s, r, p, q, a, cong(left, same)), support(s, r, z, y, b, cong(right, same)), step, number,
            ))


def drop(t: Term) -> Term:
    return put_in(t, Var(0))


def fresh(f: Term, t: Term, u: Term, original: Eq[t, shift(f)], r: Step[t, u]) -> Eq[u, shift(drop(u))]:
    match original:
        case Refl():
            return trans(sym(subst_ids(u)), trans(support(ids, lambda i: shift(first(Var(0), i)), shift(f), u, r, trans(
                subst_ids(shift(f)), trans(sym(cong(shift, shift_put_in(f, Var(0)))), rename_subst(suc, lambda i: first(Var(0), i), shift(f)))
            )), sym(rename_subst(suc, lambda i: first(Var(0), i), u))))


# -- the two overlaps of beta and eta ----------------------------------------


type Join[u: Term, v: Term] = Exists[Term, lambda k: And[Step[u, k], Step[v, k]]]
type Diamond[t: Term] = Pi[Term, lambda u: Pi[Term, lambda v: Pi[Step[t, u], lambda r: Pi[Step[t, v], lambda s: Join[u, v]]]]]


def reverse[u: Term, v: Term](p: Join[u, v]) -> Join[v, u]:
    match p:
        case Pair(k, Both(one, two)):
            return Pair(k, Both(two, one))


def change_source[t: Term, u: Term, v: Term](e: Eq[t, u], r: Step[t, v]) -> Step[u, v]:
    match e:
        case Refl():
            return r


def fresh_var(x: Nat) -> Eq[first(Var(0), ext(suc, x)), ids(x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def fresh_body(b: Term) -> Eq[drop(rename(lambda x: ext(suc, x), b)), b]:
    return trans(subst_rename(lambda x: first(Var(0), x), lambda x: ext(suc, x), b), trans(
        subst_cong(lambda x: first(Var(0), ext(suc, x)), ids, fresh_var, b), subst_ids(b)
    ))


def drop_lambda(b: Term, e: Eq[Lam(Num(), b), shift(drop(Lam(Num(), b)))]) -> Eq[drop(Lam(Num(), b)), Lam(Num(), drop(b))]:
    """Instantiating the body of a weakened function with its own variable."""
    return same_lam(Refl(), sym(trans(cong(drop, cong(right, e)), fresh_body(right(drop(Lam(Num(), b)))))))


def lower(f: Term, u: Term, r: Step[shift(f), u]) -> Step[f, drop(u)]:
    return change_source(shift_put_in(f, Var(0)), plug(shift(f), u, Var(0), Var(0), r, EVar()))


def eta_app(
    h: Term, f: Term, g: Term, j: Term, orig: Eq[h, shift(f)], a: Step[h, j], join: Join[j, shift(g)],
) -> Join[Lam(Num(), App(j, Var(0))), g]:
    match join:
        case Pair(k, Both(x, y)):
            return Pair(drop(k), Both(EEta(drop(j), fresh(f, h, j, orig, a), change(fresh(g, shift(g), k, Refl(), y), x)), lower(g, k, y)))


def eta_beta(
    b: Term, f: Term, g: Term, d: Term, orig: Eq[Lam(Num(), b), shift(f)], a: Step[b, d], join: Join[Lam(Num(), d), shift(g)],
) -> Join[Lam(Num(), drop(d)), g]:
    match join:
        case Pair(k, Both(x, y)):
            return Pair(drop(k), Both(change_source(
                drop_lambda(d, fresh(f, Lam(Num(), b), Lam(Num(), d), orig, ELam(ENum(), a))),
                plug(Lam(Num(), d), k, Var(0), Var(0), x, EVar()),
            ), lower(g, k, y)))


def Inside(t: Term) -> Type:
    """The extra subterm needed when a step contracts the outer constructor."""
    match t:
        case App(f, _):
            return Diamond[f]
        case Lam(_, b):
            return Diamond[b]
        case Succ(k):
            return Diamond[k]
        case _:
            return Unit


def under_eta(
    h: Term, f: Term, g: Term, b: Term, orig: Eq[h, shift(f)], r: Step[h, shift(g)], s: Step[App(h, Var(0)), b], ih: Diamond[h],
) -> Join[Lam(Num(), b), g]:
    match s, b:
        case (EApp(a, EVar()), App(j, _)):
            return eta_app(h, f, g, j, orig, a, ih(j)(shift(g))(a)(r))
        case (EBeta(d, _, a, EVar(), Refl()), _):
            match h:
                case Lam(_, c):
                    return eta_beta(c, f, g, d, orig, a, ih(Lam(Num(), d))(shift(g))(ELam(ENum(), a))(r))


def join_lam(a: Term, b: Term, dom: Diamond[a], body: Diamond[b], inside: Inside(b), u: Term, v: Term, r: Step[Lam(a, b), u],
             s: Step[Lam(a, b), v]) -> Join[u, v]:
    match r, s, u, v:
        case (ELam(x, y), ELam(p, q), Lam(a1, b1), Lam(a2, b2)):
            match dom(a1)(a2)(x)(p), body(b1)(b2)(y)(q):
                case (Pair(c, Both(i, j)), Pair(d, Both(k, l))):
                    return Pair(Lam(c, d), Both(ELam(i, k), ELam(j, l)))
        case (ELam(ENum(), y), EEta(f, eq, p), Lam(_, b1), _):
            match b:
                case App(h, _):
                    return under_eta(h, f, v, b1, eq, p, y, inside)
        case (EEta(f, eq, p), ELam(ENum(), y), _, Lam(_, b1)):
            match b:
                case App(h, _):
                    return reverse(under_eta(h, f, u, b1, eq, p, y, inside))
        case (EEta(_, _, p), EEta(_, _, q), _, _):
            match inside(shift(u))(shift(v))(p)(q):
                case Pair(k, Both(x, y)):
                    return Pair(drop(k), Both(lower(u, k, x), lower(v, k, y)))


def under_beta(
    b: Term, m: Term, f: Term, n: Term, c: Term, j: Term, body: Diamond[b], arg: Diamond[m],
    x: Step[Lam(Num(), b), f], y: Step[m, n], p: Step[b, c], q: Step[m, j],
) -> Join[App(f, n), put_in(c, j)]:
    match x, f:
        case (ELam(ENum(), z), Lam(_, d)):
            match body(d)(c)(z)(p), arg(n)(j)(y)(q):
                case (Pair(k, Both(l, r)), Pair(a, Both(i, h))):
                    return Pair(put_in(k, a), Both(EBeta(k, a, l, i, Refl()), plug(c, k, j, a, r, h)))
        case (EEta(_, _, z), _):
            match body(App(shift(f), Var(0)))(c)(EApp(z, EVar()))(p), arg(n)(j)(y)(q):
                case (Pair(k, Both(l, r)), Pair(a, Both(i, h))):
                    return Pair(put_in(k, a), Both(
                        change_source(same_app(shift_put_in(f, n), Refl()), plug(App(shift(f), Var(0)), k, n, a, l, i)),
                        plug(c, k, j, a, r, h),
                    ))


def join_app(
    f: Term, m: Term, fn: Diamond[f], arg: Diamond[m], inside: Inside(f), u: Term, v: Term, r: Step[App(f, m), u], s: Step[App(f, m), v],
) -> Join[u, v]:
    match r, s, u, v:
        case (EApp(x, y), EApp(p, q), App(f1, m1), App(f2, m2)):
            match fn(f1)(f2)(x)(p), arg(m1)(m2)(y)(q):
                case (Pair(g, Both(i, j)), Pair(n, Both(k, l))):
                    return Pair(App(g, n), Both(EApp(i, k), EApp(j, l)))
        case (EApp(x, y), EBeta(c, j, p, q, Refl()), App(g, n), _):
            match f:
                case Lam(_, b):
                    return under_beta(b, m, g, n, c, j, inside, arg, x, y, p, q)
        case (EBeta(c, j, p, q, Refl()), EApp(x, y), _, App(g, n)):
            match f:
                case Lam(_, b):
                    return reverse(under_beta(b, m, g, n, c, j, inside, arg, x, y, p, q))
        case (EBeta(c, j, x, y, Refl()), EBeta(d, l, p, q, Refl()), _, _):
            match inside(c)(d)(x)(p), arg(j)(l)(y)(q):
                case (Pair(k, Both(i, h)), Pair(a, Both(one, two))):
                    return Pair(put_in(k, a), Both(plug(c, k, j, a, i, one), plug(d, k, l, a, h, two)))


def unfold(p: Term, z: Term, s: Term, k: Term) -> Term:
    return App(App(s, k), Rec(p, z, s, k))


def unfold_step[p: Term, z: Term, s: Term, k: Term, q: Term, y: Term, r: Term, j: Term](
    a: Step[p, q], b: Step[z, y], c: Step[s, r], d: Step[k, j],
) -> Step[unfold(p, z, s, k), unfold(q, y, r, j)]:
    return EApp(EApp(c, d), ERec(a, b, c, d))


def under_unfold[p: Term, z: Term, s: Term, k: Term](
    p1: Term, z1: Term, s1: Term, k1: Term, a: Join[p, p1], b: Join[z, z1], c: Join[s, s1], d: Join[k, k1],
) -> Join[unfold(p, z, s, k), Rec(p1, z1, s1, Succ(k1))]:
    match a, b, c, d:
        case (Pair(q, Both(a1, a2)), Pair(y, Both(b1, b2)), Pair(r, Both(c1, c2)), Pair(j, Both(d1, d2))):
            return Pair(unfold(q, y, r, j), Both(unfold_step(a1, b1, c1, d1), EUnfold(q, y, r, j, a2, b2, c2, d2, Refl())))


def join_rec(
    p: Term, z: Term, s: Term, k: Term, a: Diamond[p], b: Diamond[z], c: Diamond[s], d: Diamond[k], inside: Inside(k),
    u: Term, v: Term, one: Step[Rec(p, z, s, k), u], two: Step[Rec(p, z, s, k), v],
) -> Join[u, v]:
    match one, two, u, v:
        case (ERec(x, y, w, h), ERec(x1, y1, w1, h1), Rec(l, m, r, i), Rec(l1, m1, r1, i1)):
            match a(l)(l1)(x)(x1), b(m)(m1)(y)(y1), c(r)(r1)(w)(w1), d(i)(i1)(h)(h1):
                case (Pair(q, Both(a1, a2)), Pair(o, Both(b1, b2)), Pair(t, Both(c1, c2)), Pair(j, Both(d1, d2))):
                    return Pair(Rec(q, o, t, j), Both(ERec(a1, b1, c1, d1), ERec(a2, b2, c2, d2)))
        case (EBase(x), EBase(y), _, _):
            return b(u)(v)(x)(y)
        case (EBase(x), ERec(_, y, _, EZero()), _, Rec(_, m, _, _)):
            match b(u)(m)(x)(y):
                case Pair(t, Both(i, j)):
                    return Pair(t, Both(i, EBase(j)))
        case (ERec(_, y, _, EZero()), EBase(x), Rec(_, m, _, _), _):
            match b(m)(v)(y)(x):
                case Pair(t, Both(i, j)):
                    return Pair(t, Both(EBase(i), j))
        case (EUnfold(l, m, r, i, x, y, w, h, Refl()), ERec(x1, y1, w1, ESucc(h1)), _, Rec(l1, m1, r1, Succ(i1))):
            return under_unfold(l1, m1, r1, i1, a(l)(l1)(x)(x1), b(m)(m1)(y)(y1), c(r)(r1)(w)(w1), inside(i)(i1)(h)(h1))
        case (ERec(x1, y1, w1, ESucc(h1)), EUnfold(l, m, r, i, x, y, w, h, Refl()), Rec(l1, m1, r1, Succ(i1)), _):
            return reverse(under_unfold(l1, m1, r1, i1, a(l)(l1)(x)(x1), b(m)(m1)(y)(y1), c(r)(r1)(w)(w1), inside(i)(i1)(h)(h1)))
        case (EUnfold(l, m, r, i, x, y, w, h, Refl()), EUnfold(l1, m1, r1, i1, x1, y1, w1, h1, Refl()), _, _):
            match a(l)(l1)(x)(x1), b(m)(m1)(y)(y1), c(r)(r1)(w)(w1), inside(i)(i1)(h)(h1):
                case (Pair(q, Both(a1, a2)), Pair(o, Both(b1, b2)), Pair(t, Both(c1, c2)), Pair(j, Both(d1, d2))):
                    return Pair(unfold(q, o, t, j), Both(unfold_step(a1, b1, c1, d1), unfold_step(a2, b2, c2, d2)))


def join_prod(
    a: Term, b: Term, dom: Diamond[a], body: Diamond[b], u: Term, v: Term, r: Step[Prod(a, b), u], s: Step[Prod(a, b), v],
) -> Join[u, v]:
    match r, s, u, v:
        case (EProd(x, y), EProd(p, q), Prod(a1, b1), Prod(a2, b2)):
            match dom(a1)(a2)(x)(p), body(b1)(b2)(y)(q):
                case (Pair(c, Both(i, j)), Pair(d, Both(k, l))):
                    return Pair(Prod(c, d), Both(EProd(i, k), EProd(j, l)))


def join_succ(k: Term, ih: Diamond[k], u: Term, v: Term, r: Step[Succ(k), u], s: Step[Succ(k), v]) -> Join[u, v]:
    match r, s, u, v:
        case (ESucc(x), ESucc(y), Succ(a), Succ(b)):
            match ih(a)(b)(x)(y):
                case Pair(j, Both(i, h)):
                    return Pair(Succ(j), Both(ESucc(i), ESucc(h)))


def Leaf(t: Term) -> Type:
    match t:
        case Var(_):
            return Unit
        case Sort(_):
            return Unit
        case Num():
            return Unit
        case Zero():
            return Unit
        case _:
            return Empty


def join_leaf(t: Term, leaf: Leaf(t), u: Term, v: Term, r: Step[t, u], s: Step[t, v]) -> Join[u, v]:
    match t, r, s:
        case (Var(_), EVar(), EVar()):
            return Pair(t, Both(r, s))
        case (Sort(_), ESort(), ESort()):
            return Pair(t, Both(r, s))
        case (Num(), ENum(), ENum()):
            return Pair(t, Both(r, s))
        case (Zero(), EZero(), EZero()):
            return Pair(t, Both(r, s))
        case _:
            return impossible(leaf)


def diamonds(t: Term) -> And[Diamond[t], Inside(t)]:
    match t:
        case Prod(a, b):
            match diamonds(a), diamonds(b):
                case (Both(x, _), Both(y, _)):
                    return Both(lambda u: lambda v: lambda r: lambda s: join_prod(a, b, x, y, u, v, r, s), Tt())
        case Lam(a, b):
            match diamonds(a), diamonds(b):
                case (Both(x, _), Both(y, z)):
                    return Both(lambda u: lambda v: lambda r: lambda s: join_lam(a, b, x, y, z, u, v, r, s), y)
        case App(f, m):
            match diamonds(f), diamonds(m):
                case (Both(x, z), Both(y, _)):
                    return Both(lambda u: lambda v: lambda r: lambda s: join_app(f, m, x, y, z, u, v, r, s), x)
        case Succ(k):
            match diamonds(k):
                case Both(x, _):
                    return Both(lambda u: lambda v: lambda r: lambda s: join_succ(k, x, u, v, r, s), x)
        case Rec(p, z, s, k):
            match diamonds(p), diamonds(z), diamonds(s), diamonds(k):
                case (Both(a, _), Both(b, _), Both(c, _), Both(d, h)):
                    return Both(lambda u: lambda v: lambda x: lambda y: join_rec(p, z, s, k, a, b, c, d, h, u, v, x, y), Tt())
        case _:
            return Both(lambda u: lambda v: lambda r: lambda s: join_leaf(t, Tt(), u, v, r, s), Tt())


def diamond(t: Term, u: Term, v: Term, r: Step[t, u], s: Step[t, v]) -> Join[u, v]:
    match diamonds(t):
        case Both(join, _):
            return join(u)(v)(r)(s)


# -- paths and common reducts ------------------------------------------------


class Path[t: Term, u: Term](Data):
    pass


@dataclass(frozen=True)
class Stop[t: Term](Path[t, t]):
    pass


@dataclass(frozen=True)
class Next[t: Term, u: Term](Path[t, u]):
    middle: Term
    head: Step[t, middle]
    tail: Path[middle, u]


def then[t: Term, u: Term, v: Term](r: Path[t, u], s: Path[u, v]) -> Path[t, v]:
    match r:
        case Stop():
            return s
        case Next(k, head, tail):
            return Next(k, head, then(tail, s))


def strip(t: Term, u: Term, v: Term, r: Step[t, u], s: Path[t, v]) -> Exists[Term, lambda k: And[Path[u, k], Step[v, k]]]:
    match s:
        case Stop():
            return Pair(u, Both(Stop(), r))
        case Next(j, x, y):
            match diamond(t, u, j, r, x):
                case Pair(l, Both(p, q)):
                    match strip(j, l, v, q, y):
                        case Pair(k, Both(a, b)):
                            return Pair(k, Both(Next(l, p, a), b))


type Related[t: Term, u: Term] = Exists[Term, lambda k: And[Path[t, k], Path[u, k]]]


def confluence(t: Term, u: Term, v: Term, r: Path[t, u], s: Path[t, v]) -> Related[u, v]:
    match r:
        case Stop():
            return Pair(v, Both(s, Stop()))
        case Next(j, x, y):
            match strip(t, j, v, x, s):
                case Pair(l, Both(p, q)):
                    match confluence(j, u, l, y, p):
                        case Pair(k, Both(a, b)):
                            return Pair(k, Both(a, Next(l, q, b)))


def same(t: Term) -> Related[t, t]:
    return Pair(t, Both(Stop(), Stop()))


def turn[t: Term, u: Term](e: Related[t, u]) -> Related[u, t]:
    match e:
        case Pair(k, Both(x, y)):
            return Pair(k, Both(y, x))


def through[t: Term, v: Term](u: Term, one: Related[t, u], two: Related[u, v]) -> Related[t, v]:
    match one, two:
        case (Pair(k, Both(a, b)), Pair(j, Both(c, d))):
            match confluence(u, k, j, b, c):
                case Pair(l, Both(p, q)):
                    return Pair(l, Both(then(a, p), then(d, q)))


def along[t: Term](u: Term, r: Step[t, u]) -> Related[t, u]:
    return Pair(u, Both(Next(u, r, Stop()), Stop()))


def equal(t: Term, u: Term, e: Eq[t, u]) -> Related[t, u]:
    match e:
        case Refl():
            return same(t)
