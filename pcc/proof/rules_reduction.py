"""Reduction of core terms does not depend on the order of its steps.

``Par`` contracts any set of a term's redexes at once. Two reductions of one
term can always be joined, so ``Alike`` (two terms have a common reduct) is an
equivalence. A universe is alike only to itself and never to a function type,
and function types are alike only when their parts are. The type of numbers,
zero and a successor keep their shape under reduction. A recursion over zero
reduces to its first case, and one over a successor to its step applied to the
number before and to the recursion over that number.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Empty, Eq, Exists, Pair, Refl
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Rename, Sort, Subst, Succ, Term, Var, Zero, ext, exts, first, put_in, rename, rename_put_in, shift,
    step_type, subst, subst_put_in,
)
from pcc.proof.runtime import Data, Nat, Pi, impossible, rewrite, suc


class Par[t: Term, u: Term](Data):
    """``t`` becomes ``u`` by contracting any set of its redexes at once."""


@dataclass(frozen=True)
class ParVar[x: Nat](Par[Var(x), Var(x)]):
    pass


@dataclass(frozen=True)
class ParSort[n: Nat](Par[Sort(n), Sort(n)]):
    pass


@dataclass(frozen=True)
class ParProd[a: Term, a1: Term, b: Term, b1: Term](Par[Prod(a, b), Prod(a1, b1)]):
    domain: Par[a, a1]
    codomain: Par[b, b1]


@dataclass(frozen=True)
class ParLam[a: Term, a1: Term, b: Term, b1: Term](Par[Lam(a, b), Lam(a1, b1)]):
    domain: Par[a, a1]
    body: Par[b, b1]


@dataclass(frozen=True)
class ParApp[f: Term, f1: Term, a: Term, a1: Term](Par[App(f, a), App(f1, a1)]):
    fn: Par[f, f1]
    arg: Par[a, a1]


@dataclass(frozen=True)
class ParBeta[d: Term, b: Term, b1: Term, a: Term, a1: Term](Par[App(Lam(d, b), a), put_in(b1, a1)]):
    body: Par[b, b1]
    arg: Par[a, a1]


@dataclass(frozen=True)
class ParNum(Par[Num(), Num()]):
    pass


@dataclass(frozen=True)
class ParZero(Par[Zero(), Zero()]):
    pass


@dataclass(frozen=True)
class ParSucc[t: Term, t1: Term](Par[Succ(t), Succ(t1)]):
    before: Par[t, t1]


@dataclass(frozen=True)
class ParRec[p: Term, p1: Term, z: Term, z1: Term, s: Term, s1: Term, n: Term, n1: Term](Par[Rec(p, z, s, n), Rec(p1, z1, s1, n1)]):
    motive: Par[p, p1]
    zero: Par[z, z1]
    step: Par[s, s1]
    number: Par[n, n1]


@dataclass(frozen=True)
class ParRecZero[p: Term, z: Term, z1: Term, s: Term](Par[Rec(p, z, s, Zero()), z1]):
    zero: Par[z, z1]


@dataclass(frozen=True)
class ParRecSucc[p: Term, p1: Term, z: Term, z1: Term, s: Term, s1: Term, n: Term, n1: Term](
    Par[Rec(p, z, s, Succ(n)), App(App(s1, n1), Rec(p1, z1, s1, n1))]
):
    motive: Par[p, p1]
    zero: Par[z, z1]
    step: Par[s, s1]
    number: Par[n, n1]


class Pars[t: Term, u: Term](Data):
    """Zero or more such steps."""


@dataclass(frozen=True)
class Stay[t: Term](Pars[t, t]):
    pass


@dataclass(frozen=True)
class Go[t: Term, u: Term, v: Term](Pars[t, v]):
    head: Par[t, u]
    tail: Pars[u, v]


# A derivation does not store the terms that it relates. A lemma that computes
# with the reduct gets it from here.


type Known[t: Term] = Exists[Term, lambda k: Eq[t, k]]


def target[u: Term](t: Term, r: Par[t, u]) -> Known[u]:
    match t, r:
        case (Var(x), ParVar()):
            return Pair(Var(x), Refl())
        case (Sort(n), ParSort()):
            return Pair(Sort(n), Refl())
        case (Prod(a, b), ParProd(ra, rb)):
            match target(a, ra), target(b, rb):
                case (Pair(k, Refl()), Pair(j, Refl())):
                    return Pair(Prod(k, j), Refl())
        case (Lam(a, b), ParLam(ra, rb)):
            match target(a, ra), target(b, rb):
                case (Pair(k, Refl()), Pair(j, Refl())):
                    return Pair(Lam(k, j), Refl())
        case (App(f, a), ParApp(rf, ra)):
            match target(f, rf), target(a, ra):
                case (Pair(k, Refl()), Pair(j, Refl())):
                    return Pair(App(k, j), Refl())
        case (App(Lam(_, b), a), ParBeta(rb, ra)):
            match target(b, rb), target(a, ra):
                case (Pair(k, Refl()), Pair(j, Refl())):
                    return Pair(put_in(k, j), Refl())
        case (Num(), ParNum()):
            return Pair(Num(), Refl())
        case (Zero(), ParZero()):
            return Pair(Zero(), Refl())
        case (Succ(n), ParSucc(rn)):
            match target(n, rn):
                case Pair(k, Refl()):
                    return Pair(Succ(k), Refl())
        case (Rec(_, z, _, Zero()), ParRecZero(rz)):
            return target(z, rz)
        case (Rec(p, z, s, Succ(n)), ParRecSucc(rp, rz, rs, rn)):
            match target(p, rp), target(z, rz), target(s, rs), target(n, rn):
                case (Pair(p1, Refl()), Pair(z1, Refl()), Pair(s1, Refl()), Pair(n1, Refl())):
                    return Pair(App(App(s1, n1), Rec(p1, z1, s1, n1)), Refl())
        case (Rec(p, z, s, n), ParRec(rp, rz, rs, rn)):
            match target(p, rp), target(z, rz), target(s, rs), target(n, rn):
                case (Pair(p1, Refl()), Pair(z1, Refl()), Pair(s1, Refl()), Pair(n1, Refl())):
                    return Pair(Rec(p1, z1, s1, n1), Refl())


def targets[u: Term](t: Term, s: Pars[t, u]) -> Known[u]:
    match s:
        case Stay():
            return Pair(t, Refl())
        case Go(r, rest):
            match target(t, r):
                case Pair(k, Refl()):
                    return targets(k, rest)


def par_same(t: Term) -> Par[t, t]:
    match t:
        case Var(_):
            return ParVar()
        case Sort(_):
            return ParSort()
        case Prod(a, b):
            return ParProd(par_same(a), par_same(b))
        case Lam(a, b):
            return ParLam(par_same(a), par_same(b))
        case App(f, a):
            return ParApp(par_same(f), par_same(a))
        case Num():
            return ParNum()
        case Zero():
            return ParZero()
        case Succ(n):
            return ParSucc(par_same(n))
        case Rec(p, z, s, n):
            return ParRec(par_same(p), par_same(z), par_same(s), par_same(n))


# -- renaming and substitution keep reduction --------------------------------


def par_rename[u: Term](rho: Rename, t: Term, r: Par[t, u]) -> Par[rename(rho, t), rename(rho, u)]:
    match t, r:
        case (Var(_), ParVar()):
            return ParVar()
        case (Sort(_), ParSort()):
            return ParSort()
        case (Prod(a, b), ParProd(ra, rb)):
            return ParProd(par_rename(rho, a, ra), par_rename(lambda x: ext(rho, x), b, rb))
        case (Lam(a, b), ParLam(ra, rb)):
            return ParLam(par_rename(rho, a, ra), par_rename(lambda x: ext(rho, x), b, rb))
        case (App(f, a), ParApp(rf, ra)):
            return ParApp(par_rename(rho, f, rf), par_rename(rho, a, ra))
        case (App(Lam(_, b), a), ParBeta(rb, ra)):
            match target(b, rb), target(a, ra):
                case (Pair(b1, Refl()), Pair(a1, Refl())):
                    return rewrite(rename_put_in(rho, b1, a1), ParBeta(par_rename(lambda x: ext(rho, x), b, rb), par_rename(rho, a, ra)))
        case (Num(), ParNum()):
            return ParNum()
        case (Zero(), ParZero()):
            return ParZero()
        case (Succ(n), ParSucc(rn)):
            return ParSucc(par_rename(rho, n, rn))
        case (Rec(_, z, _, Zero()), ParRecZero(rz)):
            return ParRecZero(par_rename(rho, z, rz))
        case (Rec(p, z, s, Succ(n)), ParRecSucc(rp, rz, rs, rn)):
            return ParRecSucc(par_rename(rho, p, rp), par_rename(rho, z, rz), par_rename(rho, s, rs), par_rename(rho, n, rn))
        case (Rec(p, z, s, n), ParRec(rp, rz, rs, rn)):
            return ParRec(par_rename(rho, p, rp), par_rename(rho, z, rz), par_rename(rho, s, rs), par_rename(rho, n, rn))


type ParSubst[s: Subst, t: Subst] = Pi[Nat, lambda x: Par[s(x), t(x)]]


def par_exts(s: Subst, t: Subst, each: ParSubst[s, t], x: Nat) -> Par[exts(s, x), exts(t, x)]:
    match x:
        case 0:
            return ParVar()
        case _:
            return par_rename(suc, s(x - 1), each(x - 1))


def par_subst[u: Term](s: Subst, t: Subst, each: ParSubst[s, t], m: Term, r: Par[m, u]) -> Par[subst(s, m), subst(t, u)]:
    match m, r:
        case (Var(x), ParVar()):
            return each(x)
        case (Sort(_), ParSort()):
            return ParSort()
        case (Prod(a, b), ParProd(ra, rb)):
            return ParProd(par_subst(s, t, each, a, ra), par_subst(
                lambda x: exts(s, x), lambda x: exts(t, x), lambda x: par_exts(s, t, each, x), b, rb
            ))
        case (Lam(a, b), ParLam(ra, rb)):
            return ParLam(par_subst(s, t, each, a, ra), par_subst(
                lambda x: exts(s, x), lambda x: exts(t, x), lambda x: par_exts(s, t, each, x), b, rb
            ))
        case (App(f, a), ParApp(rf, ra)):
            return ParApp(par_subst(s, t, each, f, rf), par_subst(s, t, each, a, ra))
        case (App(Lam(_, b), a), ParBeta(rb, ra)):
            match target(b, rb), target(a, ra):
                case (Pair(b1, Refl()), Pair(a1, Refl())):
                    return rewrite(subst_put_in(t, b1, a1), ParBeta(par_subst(
                        lambda x: exts(s, x), lambda x: exts(t, x), lambda x: par_exts(s, t, each, x), b, rb
                    ), par_subst(s, t, each, a, ra)))
        case (Num(), ParNum()):
            return ParNum()
        case (Zero(), ParZero()):
            return ParZero()
        case (Succ(n), ParSucc(rn)):
            return ParSucc(par_subst(s, t, each, n, rn))
        case (Rec(_, b, _, Zero()), ParRecZero(rb)):
            return ParRecZero(par_subst(s, t, each, b, rb))
        case (Rec(a, b, c, Succ(d)), ParRecSucc(ra, rb, rc, rd)):
            return ParRecSucc(par_subst(s, t, each, a, ra), par_subst(s, t, each, b, rb), par_subst(s, t, each, c, rc), par_subst(s, t, each, d, rd))
        case (Rec(a, b, c, d), ParRec(ra, rb, rc, rd)):
            return ParRec(par_subst(s, t, each, a, ra), par_subst(s, t, each, b, rb), par_subst(s, t, each, c, rc), par_subst(s, t, each, d, rd))


def par_first(a: Term, a1: Term, r: Par[a, a1], x: Nat) -> Par[first(a, x), first(a1, x)]:
    match x:
        case 0:
            return r
        case _:
            return ParVar()


def par_put_in[b1: Term](b: Term, a: Term, a1: Term, rb: Par[b, b1], ra: Par[a, a1]) -> Par[put_in(b, a), put_in(b1, a1)]:
    return par_subst(lambda x: first(a, x), lambda x: first(a1, x), lambda x: par_first(a, a1, ra, x), b, rb)


# -- two reductions of one term can be joined --------------------------------


def develop(t: Term) -> Term:
    """Contract every redex of ``t`` at once."""
    match t:
        case Var(x):
            return Var(x)
        case Sort(n):
            return Sort(n)
        case Prod(a, b):
            return Prod(develop(a), develop(b))
        case Lam(a, b):
            return Lam(develop(a), develop(b))
        case App(Lam(_, b), a):
            return put_in(develop(b), develop(a))
        case App(f, a):
            return App(develop(f), develop(a))
        case Num():
            return Num()
        case Zero():
            return Zero()
        case Succ(n):
            return Succ(develop(n))
        case Rec(_, z, _, Zero()):
            return develop(z)
        case Rec(p, z, s, Succ(n)):
            return App(App(develop(s), develop(n)), Rec(develop(p), develop(z), develop(s), develop(n)))
        case Rec(p, z, s, n):
            return Rec(develop(p), develop(z), develop(s), develop(n))


def triangle[u: Term](t: Term, r: Par[t, u]) -> Par[u, develop(t)]:
    match t, r:
        case (Var(_), ParVar()):
            return ParVar()
        case (Sort(_), ParSort()):
            return ParSort()
        case (Prod(a, b), ParProd(ra, rb)):
            return ParProd(triangle(a, ra), triangle(b, rb))
        case (Lam(a, b), ParLam(ra, rb)):
            return ParLam(triangle(a, ra), triangle(b, rb))
        case (App(Lam(_, b), a), ParApp(ParLam(_, rb), ra)):
            return ParBeta(triangle(b, rb), triangle(a, ra))
        case (App(Lam(_, b), a), ParBeta(rb, ra)):
            match target(b, rb), target(a, ra):
                case (Pair(b1, Refl()), Pair(a1, Refl())):
                    return par_put_in(b1, a1, develop(a), triangle(b, rb), triangle(a, ra))
        case (App(f, a), ParApp(rf, ra)):
            return ParApp(triangle(f, rf), triangle(a, ra))
        case (Num(), ParNum()):
            return ParNum()
        case (Zero(), ParZero()):
            return ParZero()
        case (Succ(n), ParSucc(rn)):
            return ParSucc(triangle(n, rn))
        case (Rec(_, z, _, Zero()), ParRecZero(rz)):
            return triangle(z, rz)
        case (Rec(_, z, _, Zero()), ParRec(_, rz, _, ParZero())):
            return ParRecZero(triangle(z, rz))
        case (Rec(p, z, s, Succ(n)), ParRecSucc(rp, rz, rs, rn)):
            return ParApp(ParApp(triangle(s, rs), triangle(n, rn)), ParRec(triangle(p, rp), triangle(z, rz), triangle(s, rs), triangle(n, rn)))
        case (Rec(p, z, s, Succ(n)), ParRec(rp, rz, rs, ParSucc(rn))):
            return ParRecSucc(triangle(p, rp), triangle(z, rz), triangle(s, rs), triangle(n, rn))
        case (Rec(p, z, s, n), ParRec(rp, rz, rs, rn)):
            return ParRec(triangle(p, rp), triangle(z, rz), triangle(s, rs), triangle(n, rn))


def strip[u: Term, v: Term](t: Term, r: Par[t, u], s: Pars[t, v]) -> Exists[Term, lambda k: And[Pars[u, k], Par[v, k]]]:
    match s:
        case Stay():
            match target(t, r):
                case Pair(k, Refl()):
                    return Pair(k, Both(Stay(), r))
        case Go(head, tail):
            match target(t, head):
                case Pair(mid, Refl()):
                    match strip(mid, triangle(t, head), tail):
                        case Pair(k, Both(down, across)):
                            return Pair(k, Both(Go(triangle(t, r), down), across))


def confluence[u: Term, v: Term](t: Term, r: Pars[t, u], s: Pars[t, v]) -> Exists[Term, lambda k: And[Pars[u, k], Pars[v, k]]]:
    match r:
        case Stay():
            match targets(t, s):
                case Pair(k, Refl()):
                    return Pair(k, Both(s, Stay()))
        case Go(head, tail):
            match target(t, head):
                case Pair(mid, Refl()):
                    match strip(t, head, s):
                        case Pair(_, Both(down, across)):
                            match confluence(mid, tail, down):
                                case Pair(k, Both(left, right)):
                                    return Pair(k, Both(left, Go(across, right)))


# -- terms with a common reduct ----------------------------------------------


def pars_then[t: Term, u: Term, v: Term](r: Pars[t, u], s: Pars[u, v]) -> Pars[t, v]:
    match r:
        case Stay():
            return s
        case Go(head, tail):
            return Go(head, pars_then(tail, s))


class Alike[t: Term, u: Term](Data):
    pass


@dataclass(frozen=True)
class Meet[t: Term, u: Term](Alike[t, u]):
    common: Term
    left: Pars[t, common]
    right: Pars[u, common]


def alike_same(t: Term) -> Alike[t, t]:
    return Meet(t, Stay(), Stay())


def alike_equal(t: Term, u: Term, e: Eq[t, u]) -> Alike[t, u]:
    match e:
        case Refl():
            return alike_same(t)


def alike_turn[t: Term, u: Term](e: Alike[t, u]) -> Alike[u, t]:
    match e:
        case Meet(k, left, right):
            return Meet(k, right, left)


def alike_then[t: Term, v: Term](u: Term, one: Alike[t, u], two: Alike[u, v]) -> Alike[t, v]:
    match one, two:
        case (Meet(_, a, b), Meet(_, c, d)):
            match confluence(u, b, c):
                case Pair(k, Both(left, right)):
                    return Meet(k, pars_then(a, left), pars_then(d, right))


def alike_reduct[u: Term](t: Term, r: Pars[t, u]) -> Alike[t, u]:
    match targets(t, r):
        case Pair(k, Refl()):
            return Meet(k, r, Stay())


def pars_rename[u: Term](rho: Rename, t: Term, r: Pars[t, u]) -> Pars[rename(rho, t), rename(rho, u)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            match target(t, head):
                case Pair(k, Refl()):
                    return Go(par_rename(rho, t, head), pars_rename(rho, k, tail))


def pars_subst[u: Term](s: Subst, t: Term, r: Pars[t, u]) -> Pars[subst(s, t), subst(s, u)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            match target(t, head):
                case Pair(k, Refl()):
                    return Go(par_subst(s, s, lambda x: par_same(s(x)), t, head), pars_subst(s, k, tail))


def alike_rename(rho: Rename, t: Term, u: Term, e: Alike[t, u]) -> Alike[rename(rho, t), rename(rho, u)]:
    match e:
        case Meet(k, left, right):
            return Meet(rename(rho, k), pars_rename(rho, t, left), pars_rename(rho, u, right))


def alike_subst(s: Subst, t: Term, u: Term, e: Alike[t, u]) -> Alike[subst(s, t), subst(s, u)]:
    match e:
        case Meet(k, left, right):
            return Meet(subst(s, k), pars_subst(s, t, left), pars_subst(s, u, right))


# -- the shape of a reduct ---------------------------------------------------


def sort_stays[u: Term](n: Nat, r: Pars[Sort(n), u]) -> Eq[u, Sort(n)]:
    match r:
        case Stay():
            return Refl()
        case Go(ParSort(), tail):
            return sort_stays(n, tail)


class Parts[a: Term, b: Term, u: Term](Data):
    pass


@dataclass(frozen=True)
class Part[a: Term, b: Term, a1: Term, b1: Term](Parts[a, b, Prod(a1, b1)]):
    domain: Pars[a, a1]
    codomain: Pars[b, b1]


def prod_stays[u: Term](a: Term, b: Term, r: Pars[Prod(a, b), u]) -> Parts[a, b, u]:
    match r:
        case Stay():
            return Part(Stay(), Stay())
        case Go(ParProd(ra, rb), tail):
            match target(a, ra), target(b, rb):
                case (Pair(k, Refl()), Pair(j, Refl())):
                    match prod_stays(k, j, tail):
                        case Part(more_a, more_b):
                            return Part(Go(ra, more_a), Go(rb, more_b))


def sort_alike(n: Nat, m: Nat, e: Alike[Sort(n), Sort(m)]) -> Eq[Sort(n), Sort(m)]:
    match e:
        case Meet(_, left, right):
            match sort_stays(n, left):
                case Refl():
                    return sort_stays(m, right)


def no_parts(n: Nat, a: Term, b: Term, parts: Parts[a, b, Sort(n)]) -> Empty:
    return impossible(parts)


def sort_is_no_prod(n: Nat, a: Term, b: Term, e: Alike[Sort(n), Prod(a, b)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match sort_stays(n, left):
                case Refl():
                    return no_parts(n, a, b, prod_stays(a, b, right))


def parts_meet(a: Term, b: Term, c: Term, d: Term, k: Term, one: Parts[a, b, k], two: Parts[c, d, k]) -> And[Alike[a, c], Alike[b, d]]:
    match k, one, two:
        case (Prod(x, y), Part(ax, by), Part(cx, dy)):
            return Both(Meet(x, ax, cx), Meet(y, by, dy))


def prod_alike(a: Term, b: Term, c: Term, d: Term, e: Alike[Prod(a, b), Prod(c, d)]) -> And[Alike[a, c], Alike[b, d]]:
    match e:
        case Meet(k, left, right):
            return parts_meet(a, b, c, d, k, prod_stays(a, b, left), prod_stays(c, d, right))


# -- numbers keep their shape ------------------------------------------------


def num_stays[u: Term](r: Pars[Num(), u]) -> Eq[u, Num()]:
    match r:
        case Stay():
            return Refl()
        case Go(ParNum(), tail):
            return num_stays(tail)


def zero_stays[u: Term](r: Pars[Zero(), u]) -> Eq[u, Zero()]:
    match r:
        case Stay():
            return Refl()
        case Go(ParZero(), tail):
            return zero_stays(tail)


class Nexts[t: Term, u: Term](Data):
    """``u`` is the successor of a reduct of ``t``."""


@dataclass(frozen=True)
class NextOf[t: Term, t1: Term](Nexts[t, Succ(t1)]):
    before: Pars[t, t1]


def succ_stays[u: Term](t: Term, r: Pars[Succ(t), u]) -> Nexts[t, u]:
    match r:
        case Stay():
            return NextOf(Stay())
        case Go(ParSucc(rt), tail):
            match target(t, rt):
                case Pair(k, Refl()):
                    match succ_stays(k, tail):
                        case NextOf(more):
                            return NextOf(Go(rt, more))


def pars_succ[t: Term, u: Term](r: Pars[t, u]) -> Pars[Succ(t), Succ(u)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParSucc(head), pars_succ(tail))


def num_not_sort(n: Nat, e: Eq[Num(), Sort(n)]) -> Empty:
    return impossible(e)


def num_is_no_sort(n: Nat, e: Alike[Num(), Sort(n)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match num_stays(left):
                case Refl():
                    return num_not_sort(n, sort_stays(n, right))


def num_no_parts(a: Term, b: Term, parts: Parts[a, b, Num()]) -> Empty:
    return impossible(parts)


def num_is_no_prod(a: Term, b: Term, e: Alike[Num(), Prod(a, b)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match num_stays(left):
                case Refl():
                    return num_no_parts(a, b, prod_stays(a, b, right))


# -- recursion over a number --------------------------------------------------


def pars_arg[a: Term, a1: Term](f: Term, r: Pars[a, a1]) -> Pars[App(f, a), App(f, a1)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParApp(par_same(f), head), pars_arg(f, tail))


def alike_arg[a: Term, a1: Term](f: Term, e: Alike[a, a1]) -> Alike[App(f, a), App(f, a1)]:
    match e:
        case Meet(k, left, right):
            return Meet(App(f, k), pars_arg(f, left), pars_arg(f, right))


def pars_rec_motive[p: Term, p1: Term](z: Term, s: Term, n: Term, r: Pars[p, p1]) -> Pars[Rec(p, z, s, n), Rec(p1, z, s, n)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParRec(head, par_same(z), par_same(s), par_same(n)), pars_rec_motive(z, s, n, tail))


def pars_rec_zero[z: Term, z1: Term](p: Term, s: Term, n: Term, r: Pars[z, z1]) -> Pars[Rec(p, z, s, n), Rec(p, z1, s, n)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParRec(par_same(p), head, par_same(s), par_same(n)), pars_rec_zero(p, s, n, tail))


def pars_rec_step[s: Term, s1: Term](p: Term, z: Term, n: Term, r: Pars[s, s1]) -> Pars[Rec(p, z, s, n), Rec(p, z, s1, n)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParRec(par_same(p), par_same(z), head, par_same(n)), pars_rec_step(p, z, n, tail))


def pars_rec_number[n: Term, n1: Term](p: Term, z: Term, s: Term, r: Pars[n, n1]) -> Pars[Rec(p, z, s, n), Rec(p, z, s, n1)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParRec(par_same(p), par_same(z), par_same(s), head), pars_rec_number(p, z, s, tail))


def alike_rec[n: Term, n1: Term](p: Term, z: Term, s: Term, e: Alike[n, n1]) -> Alike[Rec(p, z, s, n), Rec(p, z, s, n1)]:
    match e:
        case Meet(k, left, right):
            return Meet(Rec(p, z, s, k), pars_rec_number(p, z, s, left), pars_rec_number(p, z, s, right))


def rec_at_zero(p: Term, z: Term, s: Term, t: Term, e: Alike[t, Zero()]) -> Alike[Rec(p, z, s, t), z]:
    """A recursion over a term that computes to zero computes as its first case."""
    return alike_then(Rec(p, z, s, Zero()), alike_rec(p, z, s, e), alike_reduct(Rec(p, z, s, Zero()), Go(ParRecZero(par_same(z)), Stay())))


def rec_at_succ(p: Term, z: Term, s: Term, t: Term, m: Term, e: Alike[t, Succ(m)]) -> Alike[Rec(p, z, s, t), App(App(s, m), Rec(p, z, s, m))]:
    """A recursion over a term that computes to a successor computes as its step."""
    return alike_then(
        Rec(p, z, s, Succ(m)), alike_rec(p, z, s, e),
        alike_reduct(Rec(p, z, s, Succ(m)), Go(ParRecSucc(par_same(p), par_same(z), par_same(s), par_same(m)), Stay())),
    )


def par_step_type[p1: Term](p: Term, r: Par[p, p1]) -> Par[step_type(p), step_type(p1)]:
    """The type of the step follows the reduction of the motive."""
    return ParProd(ParNum(), ParProd(
        ParApp(par_rename(suc, p, r), ParVar()), ParApp(par_rename(suc, shift(p), par_rename(suc, p, r)), ParSucc(ParVar())),
    ))
