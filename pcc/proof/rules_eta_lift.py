"""Recover computational heads from comparison paths at well-typed terms.

Short deletes annotations and contracts eta, without beta or number
computation. A comparison step after Short can be factored as ordinary
parallel computations followed by Short again. Typing matters at a number
scrutinee, where an eta wrapper would hide zero or successor.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Exists, List, Pair, Refl, absurd, cong, sym
from pcc.proof.rules_erasure import Ext, erase, num_path, product_path, sort_path
from pcc.proof.rules_extensional import (
    EApp, EBase, EBeta, EEta, ELam, ENum, EProd, ERec, ESort, ESucc, EUnfold, EVar, EZero, Next, Path, Step, Stop,
    fresh_body, rename_step,
)
from pcc.proof.rules_fits import below_sort, prod_fits_no_num
from pcc.proof.rules_reduction import (
    Go, ParApp, ParBeta, ParLam, ParProd, ParRecSucc, ParRecZero, Pars, Stay, par_same, pars_arg, pars_rec_motive, pars_rec_number,
    pars_rec_step, pars_rec_zero, pars_succ, pars_then, prod_stays, no_parts,
)
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Rename, Sort, Subst, Succ, Term, Var, Zero, ext, exts, first, put_in, rename, rename_shift, shift,
    step_type, subst, subst_shift,
)
from pcc.proof.rules_typing import (
    Convert, LamPart, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, Typed, Valid, lam_parts, succ_part, typed_pars,
)
from pcc.proof.runtime import Data, Nat, Pi, suc


class Short[t: Term, u: Term](Data):
    """Erase lambda annotations and shorten any selection of eta redexes."""


@dataclass(frozen=True)
class SVar[x: Nat](Short[Var(x), Var(x)]):
    pass


@dataclass(frozen=True)
class SSort[i: Nat](Short[Sort(i), Sort(i)]):
    pass


@dataclass(frozen=True)
class SProd[a: Term, b: Term, c: Term, d: Term](Short[Prod(a, b), Prod(c, d)]):
    domain: Short[a, c]
    body: Short[b, d]


@dataclass(frozen=True)
class SLam[a: Term, b: Term, d: Term](Short[Lam(a, b), Lam(Num(), d)]):
    body: Short[b, d]


@dataclass(frozen=True)
class SEta[a: Term, b: Term, f: Term](Short[Lam(a, b), f]):
    body: Short[b, App(shift(f), Var(0))]


@dataclass(frozen=True)
class SApp[f: Term, m: Term, g: Term, n: Term](Short[App(f, m), App(g, n)]):
    fn: Short[f, g]
    arg: Short[m, n]


@dataclass(frozen=True)
class SNum(Short[Num(), Num()]):
    pass


@dataclass(frozen=True)
class SZero(Short[Zero(), Zero()]):
    pass


@dataclass(frozen=True)
class SSucc[m: Term, n: Term](Short[Succ(m), Succ(n)]):
    before: Short[m, n]


@dataclass(frozen=True)
class SRec[p: Term, z: Term, s: Term, k: Term, q: Term, y: Term, r: Term, j: Term](
    Short[Rec(p, z, s, k), Rec(q, y, r, j)]
):
    motive: Short[p, q]
    zero: Short[z, y]
    step: Short[s, r]
    number: Short[k, j]


def erased(t: Term) -> Short[t, erase(t)]:
    match t:
        case Var(_):
            return SVar()
        case Sort(_):
            return SSort()
        case Prod(a, b):
            return SProd(erased(a), erased(b))
        case Lam(_, b):
            return SLam(erased(b))
        case App(f, m):
            return SApp(erased(f), erased(m))
        case Num():
            return SNum()
        case Zero():
            return SZero()
        case Succ(k):
            return SSucc(erased(k))
        case Rec(p, z, s, k):
            return SRec(erased(p), erased(z), erased(s), erased(k))


def adjust[t: Term, u: Term, v: Term](e: Eq[u, v], h: Short[t, u]) -> Short[t, v]:
    match e:
        case Refl():
            return h


def short_rename(r: Rename, t: Term, u: Term, h: Short[t, u]) -> Short[rename(r, t), rename(r, u)]:
    match t, h, u:
        case (Var(_), SVar(), _):
            return SVar()
        case (Sort(_), SSort(), _):
            return SSort()
        case (Prod(a, b), SProd(x, y), Prod(c, d)):
            return SProd(short_rename(r, a, c, x), short_rename(lambda i: ext(r, i), b, d, y))
        case (Lam(_, b), SLam(y), Lam(_, d)):
            return SLam(short_rename(lambda i: ext(r, i), b, d, y))
        case (Lam(_, b), SEta(y), _):
            return SEta(adjust(cong(lambda f: App(f, Var(0)), rename_shift(r, u)), short_rename(
                lambda i: ext(r, i), b, App(shift(u), Var(0)), y
            )))
        case (App(f, m), SApp(x, y), App(g, n)):
            return SApp(short_rename(r, f, g, x), short_rename(r, m, n, y))
        case (Num(), SNum(), _):
            return SNum()
        case (Zero(), SZero(), _):
            return SZero()
        case (Succ(k), SSucc(x), Succ(j)):
            return SSucc(short_rename(r, k, j, x))
        case (Rec(a, b, c, d), SRec(w, x, y, z), Rec(i, j, k, l)):
            return SRec(short_rename(r, a, i, w), short_rename(r, b, j, x), short_rename(r, c, k, y), short_rename(r, d, l, z))


type Images[s: Subst, r: Subst] = Pi[Nat, lambda i: Short[s(i), r(i)]]


def under(s: Subst, r: Subst, each: Images[s, r], i: Nat) -> Short[exts(s, i), exts(r, i)]:
    match i:
        case 0:
            return SVar()
        case _:
            return short_rename(suc, s(i - 1), r(i - 1), each(i - 1))


def short_subst(s: Subst, r: Subst, each: Images[s, r], t: Term, u: Term, h: Short[t, u]) -> Short[subst(s, t), subst(r, u)]:
    match t, h, u:
        case (Var(i), SVar(), _):
            return each(i)
        case (Sort(_), SSort(), _):
            return SSort()
        case (Prod(a, b), SProd(x, y), Prod(c, d)):
            return SProd(short_subst(s, r, each, a, c, x), short_subst(
                lambda i: exts(s, i), lambda i: exts(r, i), lambda i: under(s, r, each, i), b, d, y
            ))
        case (Lam(_, b), SLam(y), Lam(_, d)):
            return SLam(short_subst(lambda i: exts(s, i), lambda i: exts(r, i), lambda i: under(s, r, each, i), b, d, y))
        case (Lam(_, b), SEta(y), _):
            return SEta(adjust(cong(lambda f: App(f, Var(0)), subst_shift(r, u)), short_subst(
                lambda i: exts(s, i), lambda i: exts(r, i), lambda i: under(s, r, each, i), b, App(shift(u), Var(0)), y
            )))
        case (App(f, m), SApp(x, y), App(g, n)):
            return SApp(short_subst(s, r, each, f, g, x), short_subst(s, r, each, m, n, y))
        case (Num(), SNum(), _):
            return SNum()
        case (Zero(), SZero(), _):
            return SZero()
        case (Succ(k), SSucc(x), Succ(j)):
            return SSucc(short_subst(s, r, each, k, j, x))
        case (Rec(a, b, c, d), SRec(w, x, y, z), Rec(i, j, k, l)):
            return SRec(
                short_subst(s, r, each, a, i, w), short_subst(s, r, each, b, j, x),
                short_subst(s, r, each, c, k, y), short_subst(s, r, each, d, l, z),
            )


def plug_at(a0: Term, b0: Term, h: Short[a0, b0], i: Nat) -> Short[first(a0, i), first(b0, i)]:
    match i:
        case 0:
            return h
        case _:
            return SVar()


def short_plug(t: Term, u: Term, a: Term, b: Term, x: Short[t, u], y: Short[a, b]) -> Short[put_in(t, a), put_in(u, b)]:
    return short_subst(lambda i: first(a, i), lambda i: first(b, i), lambda i: plug_at(a, b, y, i), t, u, x)


# -- assembling the residual computations ------------------------------------


type Lift[t: Term, v: Term] = Exists[Term, lambda k: And[Pars[t, k], Short[k, v]]]


def in_domain[a: Term, c: Term](b: Term, r: Pars[a, c]) -> Pars[Prod(a, b), Prod(c, b)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParProd(head, par_same(b)), in_domain(b, tail))


def in_result[b: Term, d: Term](a: Term, r: Pars[b, d]) -> Pars[Prod(a, b), Prod(a, d)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParProd(par_same(a), head), in_result(a, tail))


def in_body[b: Term, d: Term](a: Term, r: Pars[b, d]) -> Pars[Lam(a, b), Lam(a, d)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParLam(par_same(a), head), in_body(a, tail))


def in_fn[f: Term, g: Term](m: Term, r: Pars[f, g]) -> Pars[App(f, m), App(g, m)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParApp(head, par_same(m)), in_fn(m, tail))


def lift_prod[a: Term, c: Term, d: Term](b: Term, x: Lift[a, c], y: Lift[b, d]) -> Lift[Prod(a, b), Prod(c, d)]:
    match x, y:
        case (Pair(l, Both(p, r)), Pair(k, Both(q, s))):
            return Pair(Prod(l, k), Both(pars_then(in_domain(b, p), in_result(l, q)), SProd(r, s)))


def lift_lam[b: Term, d: Term](a: Term, x: Lift[b, d]) -> Lift[Lam(a, b), Lam(Num(), d)]:
    match x:
        case Pair(k, Both(p, r)):
            return Pair(Lam(a, k), Both(in_body(a, p), SLam(r)))


def lift_eta[b: Term](a: Term, v: Term, x: Lift[b, App(shift(v), Var(0))]) -> Lift[Lam(a, b), v]:
    match x:
        case Pair(k, Both(p, r)):
            return Pair(Lam(a, k), Both(in_body(a, p), SEta(r)))


def lift_app[f: Term, g: Term, j: Term](m: Term, x: Lift[f, g], y: Lift[m, j]) -> Lift[App(f, m), App(g, j)]:
    match x, y:
        case (Pair(l, Both(p, r)), Pair(k, Both(q, s))):
            return Pair(App(l, k), Both(pars_then(in_fn(m, p), pars_arg(l, q)), SApp(r, s)))


def lift_beta[b: Term](a: Term, m: Term, c: Term, j: Term, x: Lift[b, c], y: Lift[m, j]) -> Lift[App(Lam(a, b), m), put_in(c, j)]:
    match x, y:
        case (Pair(l, Both(p, r)), Pair(k, Both(q, s))):
            return Pair(put_in(l, k), Both(
                pars_then(in_fn(m, in_body(a, p)), pars_then(pars_arg(Lam(a, l), q), Go(ParBeta(par_same(l), par_same(k)), Stay()))),
                short_plug(l, c, k, j, r, s),
            ))


def lift_succ[k: Term, j: Term](x: Lift[k, j]) -> Lift[Succ(k), Succ(j)]:
    match x:
        case Pair(l, Both(p, r)):
            return Pair(Succ(l), Both(pars_succ(p), SSucc(r)))


def rec_path[p: Term, j: Term](
    z: Term, s: Term, k: Term, q: Term, y: Term, r: Term, a: Pars[p, q], b: Pars[z, y], c: Pars[s, r], d: Pars[k, j],
) -> Pars[Rec(p, z, s, k), Rec(q, y, r, j)]:
    return pars_then(pars_rec_motive(z, s, k, a), pars_then(
        pars_rec_zero(q, s, k, b), pars_then(pars_rec_step(q, y, k, c), pars_rec_number(q, y, r, d))
    ))


def lift_rec[p: Term, q: Term, y: Term, r: Term, j: Term](
    z: Term, s: Term, k: Term, a: Lift[p, q], b: Lift[z, y], c: Lift[s, r], d: Lift[k, j],
) -> Lift[Rec(p, z, s, k), Rec(q, y, r, j)]:
    match a, b, c, d:
        case (Pair(i, Both(a1, a2)), Pair(l, Both(b1, b2)), Pair(m, Both(c1, c2)), Pair(o, Both(d1, d2))):
            return Pair(Rec(i, l, m, o), Both(rec_path(z, s, k, i, l, m, a1, b1, c1, d1), SRec(a2, b2, c2, d2)))


def lift_base[p: Term, s: Term, v: Term](z: Term, b: Lift[z, v]) -> Lift[Rec(p, z, s, Zero()), v]:
    match b:
        case Pair(k, Both(p1, r)):
            return Pair(k, Both(Go(ParRecZero(par_same(z)), p1), r))


def lift_unfold[p: Term, q: Term, y: Term, r: Term, j: Term](
    z: Term, s: Term, k: Term, a: Lift[p, q], b: Lift[z, y], c: Lift[s, r], d: Lift[k, j],
) -> Lift[Rec(p, z, s, Succ(k)), App(App(r, j), Rec(q, y, r, j))]:
    match a, b, c, d:
        case (Pair(i, Both(a1, a2)), Pair(l, Both(b1, b2)), Pair(m, Both(c1, c2)), Pair(o, Both(d1, d2))):
            return Pair(App(App(m, o), Rec(i, l, m, o)), Both(
                pars_then(rec_path(z, s, Succ(k), i, l, m, a1, b1, c1, pars_succ(d1)), Go(
                    ParRecSucc(par_same(i), par_same(l), par_same(m), par_same(o)), Stay()
                )), SApp(SApp(c2, d2), SRec(a2, b2, c2, d2)),
            ))


def not_number(ctx0: List[Term], a: Term, b: Term, d: Typed[ctx0, Lam(a, b), Num()]) -> Empty:
    match lam_parts(ctx0, a, b, Num(), d):
        case LamPart(c, _, _, _, _, _, fits):
            return prod_fits_no_num(a, c, fits)


def not_type(ctx: List[Term], a: Term, b: Term, i: Nat, d: Typed[ctx, Lam(a, b), Sort(i)]) -> Empty:
    match lam_parts(ctx, a, b, Sort(i), d):
        case LamPart(c, _, _, _, _, _, fits):
            match below_sort(Prod(a, c), i, fits):
                case Pair(j, Both(run, _)):
                    return no_parts(j, a, c, prod_stays(a, c, run))


def lift_step(
    ctx: List[Term], t: Term, a: Term, d: Typed[ctx, t, a], u: Term, v: Term, h: Short[t, u], e: Step[u, v],
) -> Lift[t, v]:
    match t, d, h, e, u, v:
        case (_, Convert(c, _, d1, _, _), _, _, _, _):
            return lift_step(ctx, t, c, d1, u, v, h, e)
        case (Var(_), OfVar(_), SVar(), EVar(), _, _):
            return Pair(t, Both(Stay(), SVar()))
        case (Sort(_), OfSort(), SSort(), ESort(), _, _):
            return Pair(t, Both(Stay(), SSort()))
        case (Prod(x, b), OfProd(i, j, dx, db, _), SProd(l, r), EProd(p, q), Prod(x1, b1), Prod(x2, b2)):
            return lift_prod(b, lift_step(ctx, x, Sort(i), dx, x1, x2, l, p), lift_step(Cons(x, ctx), b, Sort(j), db, b1, b2, r, q))
        case (Lam(x, b), OfLam(c, _, _, _, _, db, _), SLam(r), ELam(ENum(), q), Lam(_, b1), Lam(_, b2)):
            return lift_lam(x, lift_step(Cons(x, ctx), b, c, db, b1, b2, r, q))
        case (Lam(x, b), OfLam(c, _, _, _, _, db, _), SLam(r), EEta(_, _, q), Lam(_, b1), _):
            return lift_eta(x, v, lift_step(Cons(x, ctx), b, c, db, b1, App(shift(v), Var(0)), r, EApp(q, EVar())))
        case (Lam(x, b), OfLam(c, _, _, _, _, db, _), SEta(r), _, _, _):
            return lift_eta(x, v, lift_step(
                Cons(x, ctx), b, c, db, App(shift(u), Var(0)), App(shift(v), Var(0)), r, EApp(rename_step(suc, u, v, e), EVar())
            ))
        case (App(f, m), OfApp(x, b, df, dm, _), SApp(l, r), EApp(p, q), App(g, j), App(k, n)):
            return lift_app(m, lift_step(ctx, f, Prod(x, b), df, g, k, l, p), lift_step(ctx, m, x, dm, j, n, r, q))
        case (App(f, m), OfApp(x, b, df, dm, _), SApp(l, r), EBeta(k, n, p, q, Refl()), App(Lam(_, w), j), _):
            match l, f:
                case (SLam(body), Lam(y, z)):
                    match lam_parts(ctx, y, z, Prod(x, b), df):
                        case LamPart(c, _, _, _, _, dz, _):
                            return lift_beta(y, m, k, n, lift_step(Cons(y, ctx), z, c, dz, w, k, body, p), lift_step(ctx, m, x, dm, j, n, r, q))
                case (SEta(body), Lam(y, z)):
                    match lam_parts(ctx, y, z, Prod(x, b), df):
                        case LamPart(c, _, _, _, _, dz, _):
                            return lift_beta(y, m, k, n, lift_step(
                                Cons(y, ctx), z, c, dz, App(shift(Lam(Num(), w)), Var(0)), k, body,
                                EBeta(rename(lambda i: ext(suc, i), k), Var(0), rename_step(lambda i: ext(suc, i), w, k, p),
                                      EVar(), sym(fresh_body(k))),
                            ), lift_step(ctx, m, x, dm, j, n, r, q))
        case (Num(), OfNum(), SNum(), ENum(), _, _):
            return Pair(t, Both(Stay(), SNum()))
        case (Zero(), OfZero(), SZero(), EZero(), _, _):
            return Pair(t, Both(Stay(), SZero()))
        case (Succ(k), OfSucc(dk), SSucc(l), ESucc(p), Succ(j), Succ(i)):
            return lift_succ(lift_step(ctx, k, Num(), dk, j, i, l, p))
        case (Rec(p, z, s, k), OfRec(i, _, dp, dz, ds, dk, Refl(), _), SRec(w, x, y, l), ERec(m, o, r, v1),
              Rec(p1, z1, s1, k1), Rec(p2, z2, s2, k2)):
            return lift_rec(
                z, s, k, lift_step(ctx, p, Prod(Num(), Sort(i)), dp, p1, p2, w, m), lift_step(ctx, z, App(p, Zero()), dz, z1, z2, x, o),
                lift_step(ctx, s, step_type(p), ds, s1, s2, y, r), lift_step(ctx, k, Num(), dk, k1, k2, l, v1),
            )
        case (Rec(p, z, s, k), OfRec(_, _, _, dz, _, dk, Refl(), _), SRec(_, x, _, l), EBase(o), Rec(_, z1, _, _), _):
            match l, k:
                case (SZero(), Zero()):
                    return lift_base(z, lift_step(ctx, z, App(p, Zero()), dz, z1, v, x, o))
                case (SEta(_), Lam(y, b)):
                    return absurd(not_number(ctx, y, b, dk))
        case (Rec(p, z, s, k), OfRec(i, _, dp, dz, ds, dk, Refl(), _), SRec(w, x, y, l), EUnfold(p2, z2, s2, k2, m, o, r, v1, Refl()),
              Rec(p1, z1, s1, Succ(k1)), _):
            match l, k:
                case (SSucc(before), Succ(j)):
                    return lift_unfold(
                        z, s, j, lift_step(ctx, p, Prod(Num(), Sort(i)), dp, p1, p2, w, m), lift_step(ctx, z, App(p, Zero()), dz, z1, z2, x, o),
                        lift_step(ctx, s, step_type(p), ds, s1, s2, y, r), lift_step(ctx, j, Num(), succ_part(ctx, j, Num(), dk), k1, k2, before, v1),
                    )
                case (SEta(_), Lam(g, b)):
                    return absurd(not_number(ctx, g, b, dk))


def lift_path(
    ctx: List[Term], valid: Valid[ctx], t: Term, a: Term, d: Typed[ctx, t, a], u: Term, v: Term, h: Short[t, u], p: Path[u, v],
) -> Lift[t, v]:
    match p:
        case Stop():
            return Pair(t, Both(Stay(), h))
        case Next(j, head, tail):
            match lift_step(ctx, t, a, d, u, j, h, head):
                case Pair(l, Both(r, x)):
                    match lift_path(ctx, valid, l, a, typed_pars(ctx, t, a, valid, d, r), j, v, x, tail):
                        case Pair(k, Both(s, y)):
                            return Pair(k, Both(pars_then(r, s), y))


# -- a well-typed type cannot be a lambda ------------------------------------


def reaches_sort(ctx: List[Term], valid: Valid[ctx], a: Term, i: Nat, d: Typed[ctx, a, Sort(i)], j: Nat, e: Ext[a, Sort(j)]) -> Pars[a, Sort(j)]:
    match e:
        case Pair(k, Both(x, y)):
            match sort_path(j, k, y):
                case Refl():
                    match lift_path(ctx, valid, a, Sort(i), d, erase(a), k, erased(a), x):
                        case Pair(l, Both(r, h)):
                            match h, l:
                                case (SSort(), _):
                                    return r
                                case (SEta(_), Lam(c, b)):
                                    return absurd(not_type(ctx, c, b, i, typed_pars(ctx, a, Sort(i), valid, d, r)))


def reaches_num(ctx: List[Term], valid: Valid[ctx], a: Term, i: Nat, d: Typed[ctx, a, Sort(i)], e: Ext[a, Num()]) -> Pars[a, Num()]:
    match e:
        case Pair(k, Both(x, y)):
            match num_path(k, y):
                case Refl():
                    match lift_path(ctx, valid, a, Sort(i), d, erase(a), k, erased(a), x):
                        case Pair(l, Both(r, h)):
                            match h, l:
                                case (SNum(), _):
                                    return r
                                case (SEta(_), Lam(c, b)):
                                    return absurd(not_type(ctx, c, b, i, typed_pars(ctx, a, Sort(i), valid, d, r)))


type ReachesProduct[a: Term] = Exists[Term, lambda c: Exists[Term, lambda d: Pars[a, Prod(c, d)]]]


def reaches_product(
    ctx: List[Term], valid: Valid[ctx], a: Term, i: Nat, d: Typed[ctx, a, Sort(i)], b: Term, c: Term, e: Ext[a, Prod(b, c)],
) -> ReachesProduct[a]:
    match e:
        case Pair(k, Both(x, y)):
            match k, product_path(erase(b), erase(c), k, y):
                case (Prod(_, _), _):
                    match lift_path(ctx, valid, a, Sort(i), d, erase(a), k, erased(a), x):
                        case Pair(l, Both(r, h)):
                            match h, l:
                                case (SProd(_, _), Prod(p, q)):
                                    return Pair(p, Pair(q, r))
                                case (SEta(_), Lam(p, q)):
                                    return absurd(not_type(ctx, p, q, i, typed_pars(ctx, a, Sort(i), valid, d, r)))
                case (_, bad):
                    return absurd(bad)
