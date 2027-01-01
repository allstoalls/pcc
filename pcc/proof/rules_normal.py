"""That every typed term of the kernel's core has a normal form.

A term is normal when it has no redex, and neutral when it also waits for a
variable: a variable applied to arguments, or a recursion over a neutral number.
``Halts[t]`` says that ``t`` reduces to a normal term.

Every type is read as a set of terms that halt, which holds every term that
reduces to a neutral one. A function belongs to a function type when it halts
and sends the members of the domain to members of the result. The domain that is
written in a function is a type, so it halts as a member of its universe; this
is where the terms of ``rules_typing`` differ from terms without such domains.
Each typing rule leads from members to members, and a variable is a member of
every type, so a typed term halts whatever its context is.

The type of numbers is read as the terms that compute to zero, to the successor
of such a term, or to a neutral term. A recursion belongs to its type by
induction on that reading: over zero it is its first case, over a successor its
step, and over a neutral number it is neutral, in the type that its motive gives.

As in ``rules_consistent``, the types of one universe are read by a family in a
larger universe of this language, and the argument is made for each number of
universes. That some reduction ends is proved here; that every one ends is not.
"""
from __future__ import annotations
from dataclasses import dataclass
from pcc.proof.prelude import And, Both, Cons, Dec, Empty, Eq, Exists, List, No, Pair, Refl, Tt, Unit, Yes, absurd, cong, sym, trans
from pcc.proof.rules_consistent import (
    Less, Within, alike_app, beta_back, give, give_body, give_shifted, height, holds_nothing, left_top, less_apart, less_equal,
    less_larger, less_more, member_of, none_less, not_top, right_top, second_part, within_height, within_more,
)
from pcc.proof.rules_erasure import (
    Blocked, Ext, across, apart_num_prod, apart_num_sort, apart_sort_prod, beta, blocked_num, blocked_prod, blocked_sort, erase,
    ext_products, ext_sorts, ext_subst,
)
from pcc.proof.rules_extensional import same, through, turn
from pcc.proof.rules_fits import (
    Equivalent, ext_fits, fits_ext,
    Fits, Follow, Grow, Same, Small, fits_subst, larger, small_left, small_right, small_same, small_then,
)
from pcc.proof.rules_reduction import (
    Alike, Go, Meet, Par, ParApp, ParBeta, ParLam, ParNum, ParProd, ParRec, ParRecSucc, ParRecZero, Pars, ParSort, ParSucc, ParVar, ParZero,
    Part, Parts, Stay, alike_arg, alike_equal, alike_reduct, alike_same, alike_subst, alike_then, alike_turn, confluence, num_is_no_prod,
    num_is_no_sort, num_stays, par_same, pars_rec_motive, pars_rec_number, pars_rec_step, pars_rec_zero, pars_succ, pars_then, prod_alike,
    prod_stays, rec_at_succ, rec_at_zero, sort_is_no_prod, sort_stays,
)
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Rename, Sort, Subst, Succ, Term, Var, Zero, ext, exts, first, ids, put_in, rename, rename_put_in, same_app,
    same_lam, same_prod, same_rec, subst, shift, step_at, step_body, step_done, step_end, step_type, subst_cong, subst_ids, subst_put_in,
    subst_rename, subst_step_type,
)
from pcc.proof.rules_typing import (
    At, Convert, Empty_, Here, More, OfApp, OfLam, OfNum, OfProd, OfRec, OfSort, OfSucc, OfVar, OfZero, There, Typed, Valid,
)
from pcc.proof.runtime import Data, Fn, Level, Nat, Pi, Type, impossible, suc
from pcc.proof.terminate import same_number


# -- terms without a redex ---------------------------------------------------


class Normal[t: Term](Data):
    """``t`` has no redex."""


class Neutral[t: Term](Data):
    """``t`` has no redex and waits for a variable."""


@dataclass(frozen=True)
class NeVar[x: Nat](Neutral[Var(x)]):
    pass


@dataclass(frozen=True)
class NeApp[f: Term, a: Term](Neutral[App(f, a)]):
    fn: Neutral[f]
    arg: Normal[a]


@dataclass(frozen=True)
class NeRec[p: Term, z: Term, s: Term, n: Term](Neutral[Rec(p, z, s, n)]):
    motive: Normal[p]
    zero: Normal[z]
    step: Normal[s]
    number: Neutral[n]


@dataclass(frozen=True)
class NfNeutral[t: Term](Normal[t]):
    neutral: Neutral[t]


@dataclass(frozen=True)
class NfSort[n: Nat](Normal[Sort(n)]):
    pass


@dataclass(frozen=True)
class NfProd[a: Term, b: Term](Normal[Prod(a, b)]):
    domain: Normal[a]
    codomain: Normal[b]


@dataclass(frozen=True)
class NfLam[a: Term, b: Term](Normal[Lam(a, b)]):
    domain: Normal[a]
    body: Normal[b]


@dataclass(frozen=True)
class NfNum(Normal[Num()]):
    pass


@dataclass(frozen=True)
class NfZero(Normal[Zero()]):
    pass


@dataclass(frozen=True)
class NfSucc[t: Term](Normal[Succ(t)]):
    before: Normal[t]


def neutral_par[u: Term](t: Term, h: Neutral[t], r: Par[t, u]) -> Eq[u, t]:
    match t, h, r:
        case (Var(_), NeVar(), ParVar()):
            return Refl()
        case (App(f, a), NeApp(hf, ha), ParApp(rf, ra)):
            return same_app(neutral_par(f, hf, rf), normal_par(a, ha, ra))
        case (App(Lam(_, _), _), NeApp(hf, _), ParBeta(_, _)):
            return impossible(hf)
        case (Rec(p, z, s, n), NeRec(hp, hz, hs, hn), ParRec(rp, rz, rs, rn)):
            return same_rec(normal_par(p, hp, rp), normal_par(z, hz, rz), normal_par(s, hs, rs), neutral_par(n, hn, rn))
        case (Rec(_, _, _, Zero()), NeRec(_, _, _, hn), ParRecZero(_)):
            return impossible(hn)
        case (Rec(_, _, _, Succ(_)), NeRec(_, _, _, hn), ParRecSucc(_, _, _, _)):
            return impossible(hn)


def normal_par[u: Term](t: Term, h: Normal[t], r: Par[t, u]) -> Eq[u, t]:
    """A normal term reduces to itself only."""
    match t, h, r:
        case (_, NfNeutral(ne), _):
            return neutral_par(t, ne, r)
        case (Sort(_), NfSort(), ParSort()):
            return Refl()
        case (Prod(a, b), NfProd(ha, hb), ParProd(ra, rb)):
            return same_prod(normal_par(a, ha, ra), normal_par(b, hb, rb))
        case (Lam(a, b), NfLam(ha, hb), ParLam(ra, rb)):
            return same_lam(normal_par(a, ha, ra), normal_par(b, hb, rb))
        case (Num(), NfNum(), ParNum()):
            return Refl()
        case (Zero(), NfZero(), ParZero()):
            return Refl()
        case (Succ(k), NfSucc(hk), ParSucc(rk)):
            return cong(Succ, normal_par(k, hk, rk))


def normal_pars[u: Term](t: Term, h: Normal[t], r: Pars[t, u]) -> Eq[u, t]:
    match r:
        case Stay():
            return Refl()
        case Go(head, tail):
            match normal_par(t, h, head):
                case Refl():
                    return normal_pars(t, h, tail)


# -- terms that reduce to one ------------------------------------------------


type Halts[t: Term] = Exists[Term, lambda k: And[Pars[t, k], Normal[k]]]

type Stuck[t: Term] = Exists[Term, lambda k: And[Pars[t, k], Neutral[k]]]


def stuck_halts(t: Term, h: Stuck[t]) -> Halts[t]:
    match h:
        case Pair(k, Both(run, neutral)):
            return Pair(k, Both(run, NfNeutral(neutral)))


def pars_normal(t: Term, c: Term, k: Term, h: Normal[k], one: Pars[t, k], two: Pars[t, c]) -> Pars[c, k]:
    """A reduct of a term still reaches the normal form of the term."""
    match confluence(t, one, two):
        case Pair(j, Both(left, right)):
            match normal_pars(k, h, left):
                case Refl():
                    return right


def halts_alike(t: Term, t1: Term, e: Alike[t, t1], h: Halts[t]) -> Halts[t1]:
    match e, h:
        case (Meet(c, left, right), Pair(k, Both(run, normal))):
            return Pair(k, Both(pars_then(right, pars_normal(t, c, k, normal, run, left)), normal))


def stuck_alike(t: Term, t1: Term, e: Alike[t, t1], h: Stuck[t]) -> Stuck[t1]:
    match e, h:
        case (Meet(c, left, right), Pair(k, Both(run, neutral))):
            return Pair(k, Both(pars_then(right, pars_normal(t, c, k, NfNeutral(neutral), run, left)), neutral))


def halts_equal(t: Term, t1: Term, e: Eq[t, t1], h: Halts[t]) -> Halts[t1]:
    match e:
        case Refl():
            return h


# -- a neutral term is no universe and no function type ----------------------


def neutral_is_no_sort(k: Term, n: Nat, h: Neutral[k], e: Alike[k, Sort(n)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match normal_pars(k, NfNeutral(h), left):
                case Refl():
                    match sort_stays(n, right):
                        case Refl():
                            return impossible(h)


def no_neutral_parts(a: Term, b: Term, k: Term, h: Neutral[k], parts: Parts[a, b, k]) -> Empty:
    match k, parts:
        case (Prod(_, _), Part(_, _)):
            return impossible(h)


def neutral_is_no_prod(k: Term, a: Term, b: Term, h: Neutral[k], e: Alike[k, Prod(a, b)]) -> Empty:
    match e:
        case Meet(_, left, right):
            match normal_pars(k, NfNeutral(h), left):
                case Refl():
                    return no_neutral_parts(a, b, k, h, prod_stays(a, b, right))


def neutral_is_no_num(k: Term, h: Neutral[k], e: Alike[k, Num()]) -> Empty:
    match e:
        case Meet(_, left, right):
            match normal_pars(k, NfNeutral(h), left):
                case Refl():
                    match num_stays(right):
                        case Refl():
                            return impossible(h)


# -- a renamed term halts only if the term does -------------------------------


def unpar[u: Term](rho: Rename, c: Term, r: Par[rename(rho, c), u]) -> Exists[Term, lambda c1: And[Par[c, c1], Eq[u, rename(rho, c1)]]]:
    """A step of a renamed term is a renamed step of the term."""
    match c, r:
        case (Var(x), ParVar()):
            return Pair(Var(x), Both(ParVar(), Refl()))
        case (Sort(n), ParSort()):
            return Pair(Sort(n), Both(ParSort(), Refl()))
        case (Prod(a, b), ParProd(ra, rb)):
            match unpar(rho, a, ra), unpar(lambda x: ext(rho, x), b, rb):
                case (Pair(a1, Both(pa, Refl())), Pair(b1, Both(pb, Refl()))):
                    return Pair(Prod(a1, b1), Both(ParProd(pa, pb), Refl()))
        case (Lam(a, b), ParLam(ra, rb)):
            match unpar(rho, a, ra), unpar(lambda x: ext(rho, x), b, rb):
                case (Pair(a1, Both(pa, Refl())), Pair(b1, Both(pb, Refl()))):
                    return Pair(Lam(a1, b1), Both(ParLam(pa, pb), Refl()))
        case (App(Lam(_, b), a), ParBeta(rb, ra)):
            match unpar(lambda x: ext(rho, x), b, rb), unpar(rho, a, ra):
                case (Pair(b1, Both(pb, Refl())), Pair(a1, Both(pa, Refl()))):
                    return Pair(put_in(b1, a1), Both(ParBeta(pb, pa), sym(rename_put_in(rho, b1, a1))))
        case (App(f, a), ParApp(rf, ra)):
            match unpar(rho, f, rf), unpar(rho, a, ra):
                case (Pair(f1, Both(pf, Refl())), Pair(a1, Both(pa, Refl()))):
                    return Pair(App(f1, a1), Both(ParApp(pf, pa), Refl()))
        case (Num(), ParNum()):
            return Pair(Num(), Both(ParNum(), Refl()))
        case (Zero(), ParZero()):
            return Pair(Zero(), Both(ParZero(), Refl()))
        case (Succ(k), ParSucc(rk)):
            match unpar(rho, k, rk):
                case Pair(k1, Both(pk, Refl())):
                    return Pair(Succ(k1), Both(ParSucc(pk), Refl()))
        case (Rec(_, z, _, Zero()), ParRecZero(rz)):
            match unpar(rho, z, rz):
                case Pair(z1, Both(pz, Refl())):
                    return Pair(z1, Both(ParRecZero(pz), Refl()))
        case (Rec(p, z, s, Succ(n)), ParRecSucc(rp, rz, rs, rn)):
            match unpar(rho, p, rp), unpar(rho, z, rz), unpar(rho, s, rs), unpar(rho, n, rn):
                case (Pair(p1, Both(pp, Refl())), Pair(z1, Both(pz, Refl())), Pair(s1, Both(ps, Refl())), Pair(n1, Both(pn, Refl()))):
                    return Pair(App(App(s1, n1), Rec(p1, z1, s1, n1)), Both(ParRecSucc(pp, pz, ps, pn), Refl()))
        case (Rec(p, z, s, n), ParRec(rp, rz, rs, rn)):
            match unpar(rho, p, rp), unpar(rho, z, rz), unpar(rho, s, rs), unpar(rho, n, rn):
                case (Pair(p1, Both(pp, Refl())), Pair(z1, Both(pz, Refl())), Pair(s1, Both(ps, Refl())), Pair(n1, Both(pn, Refl()))):
                    return Pair(Rec(p1, z1, s1, n1), Both(ParRec(pp, pz, ps, pn), Refl()))


def unpars[u: Term](rho: Rename, c: Term, r: Pars[rename(rho, c), u]) -> Exists[Term, lambda c1: And[Pars[c, c1], Eq[u, rename(rho, c1)]]]:
    match r:
        case Stay():
            return Pair(c, Both(Stay(), Refl()))
        case Go(head, tail):
            match unpar(rho, c, head):
                case Pair(c1, Both(step, Refl())):
                    match unpars(rho, c1, tail):
                        case Pair(c2, Both(rest, e)):
                            return Pair(c2, Both(Go(step, rest), e))


def neutral_unrename(rho: Rename, c: Term, h: Neutral[rename(rho, c)]) -> Neutral[c]:
    match c, h:
        case (Var(_), NeVar()):
            return NeVar()
        case (App(f, a), NeApp(hf, ha)):
            return NeApp(neutral_unrename(rho, f, hf), normal_unrename(rho, a, ha))
        case (Rec(p, z, s, n), NeRec(hp, hz, hs, hn)):
            return NeRec(normal_unrename(rho, p, hp), normal_unrename(rho, z, hz), normal_unrename(rho, s, hs), neutral_unrename(rho, n, hn))


def normal_unrename(rho: Rename, c: Term, h: Normal[rename(rho, c)]) -> Normal[c]:
    match c, h:
        case (Var(_), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (App(_, _), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (Sort(_), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (Sort(_), NfSort()):
            return NfSort()
        case (Prod(_, _), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (Prod(a, b), NfProd(ha, hb)):
            return NfProd(normal_unrename(rho, a, ha), normal_unrename(lambda x: ext(rho, x), b, hb))
        case (Lam(_, _), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (Lam(a, b), NfLam(ha, hb)):
            return NfLam(normal_unrename(rho, a, ha), normal_unrename(lambda x: ext(rho, x), b, hb))
        case (Num(), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (Num(), NfNum()):
            return NfNum()
        case (Zero(), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (Zero(), NfZero()):
            return NfZero()
        case (Succ(_), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))
        case (Succ(k), NfSucc(hk)):
            return NfSucc(normal_unrename(rho, k, hk))
        case (Rec(_, _, _, _), NfNeutral(ne)):
            return NfNeutral(neutral_unrename(rho, c, ne))


def halts_unrename(rho: Rename, c: Term, h: Halts[rename(rho, c)]) -> Halts[c]:
    match h:
        case Pair(_, Both(run, normal)):
            match unpars(rho, c, run):
                case Pair(c1, Both(back, Refl())):
                    return Pair(c1, Both(back, normal_unrename(rho, c1, normal)))


def exts_vars(rho: Rename, x: Nat) -> Eq[exts(lambda y: Var(rho(y)), x), Var(ext(rho, x))]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def subst_vars(rho: Rename, t: Term) -> Eq[subst(lambda y: Var(rho(y)), t), rename(rho, t)]:
    """Putting variables in for the variables is renaming."""
    match t:
        case Var(_):
            return Refl()
        case Sort(_):
            return Refl()
        case Prod(a, b):
            return same_prod(subst_vars(rho, a), trans(
                subst_cong(lambda x: exts(lambda y: Var(rho(y)), x), lambda x: Var(ext(rho, x)), lambda x: exts_vars(rho, x), b),
                subst_vars(lambda x: ext(rho, x), b),
            ))
        case Lam(a, b):
            return same_lam(subst_vars(rho, a), trans(
                subst_cong(lambda x: exts(lambda y: Var(rho(y)), x), lambda x: Var(ext(rho, x)), lambda x: exts_vars(rho, x), b),
                subst_vars(lambda x: ext(rho, x), b),
            ))
        case App(f, a):
            return same_app(subst_vars(rho, f), subst_vars(rho, a))
        case Num():
            return Refl()
        case Zero():
            return Refl()
        case Succ(k):
            return cong(Succ, subst_vars(rho, k))
        case Rec(p, z, s, n):
            return same_rec(subst_vars(rho, p), subst_vars(rho, z), subst_vars(rho, s), subst_vars(rho, n))


def drop(z: Nat, x: Nat) -> Nat:
    """Variable zero becomes ``z`` and the others move down."""
    match x:
        case 0:
            return z
        case _:
            return x - 1


def first_var(z: Nat, x: Nat) -> Eq[first(Var(z), x), Var(drop(z, x))]:
    match x:
        case 0:
            return Refl()
        case _:
            return Refl()


def put_in_var(b: Term, z: Nat) -> Eq[put_in(b, Var(z)), rename(lambda x: drop(z, x), b)]:
    return trans(
        subst_cong(lambda x: first(Var(z), x), lambda x: Var(drop(z, x)), lambda x: first_var(z, x), b), subst_vars(lambda x: drop(z, x), b)
    )


def halts_body(b: Term, z: Nat, h: Halts[put_in(b, Var(z))]) -> Halts[b]:
    """A term halts if it does with a variable put in."""
    return halts_unrename(lambda x: drop(z, x), b, halts_equal(put_in(b, Var(z)), rename(lambda x: drop(z, x), b), put_in_var(b, z), h))


# -- the parts of a term that halts ------------------------------------------


def pars_prod_left[a: Term, a1: Term](b: Term, r: Pars[a, a1]) -> Pars[Prod(a, b), Prod(a1, b)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParProd(head, par_same(b)), pars_prod_left(b, tail))


def pars_prod_right[b: Term, b1: Term](a: Term, r: Pars[b, b1]) -> Pars[Prod(a, b), Prod(a, b1)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParProd(par_same(a), head), pars_prod_right(a, tail))


def pars_lam_left[a: Term, a1: Term](b: Term, r: Pars[a, a1]) -> Pars[Lam(a, b), Lam(a1, b)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParLam(head, par_same(b)), pars_lam_left(b, tail))


def pars_lam_right[b: Term, b1: Term](a: Term, r: Pars[b, b1]) -> Pars[Lam(a, b), Lam(a, b1)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParLam(par_same(a), head), pars_lam_right(a, tail))


def pars_app_left[f: Term, f1: Term](a: Term, r: Pars[f, f1]) -> Pars[App(f, a), App(f1, a)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParApp(head, par_same(a)), pars_app_left(a, tail))


def pars_app_right[a: Term, a1: Term](f: Term, r: Pars[a, a1]) -> Pars[App(f, a), App(f, a1)]:
    match r:
        case Stay():
            return Stay()
        case Go(head, tail):
            return Go(ParApp(par_same(f), head), pars_app_right(f, tail))


def halts_prod(a: Term, b: Term, ha: Halts[a], hb: Halts[b]) -> Halts[Prod(a, b)]:
    match ha, hb:
        case (Pair(a1, Both(ra, na)), Pair(b1, Both(rb, nb))):
            return Pair(Prod(a1, b1), Both(pars_then(pars_prod_left(b, ra), pars_prod_right(a1, rb)), NfProd(na, nb)))


def halts_lam(a: Term, b: Term, ha: Halts[a], hb: Halts[b]) -> Halts[Lam(a, b)]:
    match ha, hb:
        case (Pair(a1, Both(ra, na)), Pair(b1, Both(rb, nb))):
            return Pair(Lam(a1, b1), Both(pars_then(pars_lam_left(b, ra), pars_lam_right(a1, rb)), NfLam(na, nb)))


def halts_succ(t: Term, h: Halts[t]) -> Halts[Succ(t)]:
    match h:
        case Pair(k, Both(run, normal)):
            return Pair(Succ(k), Both(pars_succ(run), NfSucc(normal)))


def stuck_app(f: Term, a: Term, hf: Stuck[f], ha: Halts[a]) -> Stuck[App(f, a)]:
    """A term that never becomes a function stays so when it is applied."""
    match hf, ha:
        case (Pair(f1, Both(rf, nf)), Pair(a1, Both(ra, na))):
            return Pair(App(f1, a1), Both(pars_then(pars_app_left(a, rf), pars_app_right(f1, ra)), NeApp(nf, na)))


def stuck_rec(p: Term, z: Term, s: Term, n: Term, hp: Halts[p], hz: Halts[z], hs: Halts[s], hn: Stuck[n]) -> Stuck[Rec(p, z, s, n)]:
    """A recursion over a number that never becomes zero or a successor never computes."""
    match hp, hz, hs, hn:
        case (Pair(p1, Both(rp, np)), Pair(z1, Both(rz, nz)), Pair(s1, Both(rs, ns)), Pair(n1, Both(rn, nn))):
            return Pair(Rec(p1, z1, s1, n1), Both(pars_then(pars_rec_motive(z, s, n, rp), pars_then(pars_rec_zero(p1, s, n, rz), pars_then(
                pars_rec_step(p1, z1, n, rs), pars_rec_number(p1, z1, s1, rn)
            ))), NeRec(np, nz, ns, nn)))


def stuck_var(x: Nat) -> Stuck[Var(x)]:
    return Pair(Var(x), Both(Stay(), NeVar()))


# -- reading a type ----------------------------------------------------------


def stuck_terms(t: Term) -> Type:
    return Stuck[t]


def first_part[u: Level, v: Level, A: Type[u], B: Type[v]](x: And[A, B]) -> A:
    match x:
        case Both(a, _):
            return a


class Counts[t: Term](Data):
    """``t`` computes to zero, to the successor of such a term, or to a neutral term."""


@dataclass(frozen=True)
class CountsZero[t: Term](Counts[t]):
    is_: Alike[t, Zero()]


@dataclass(frozen=True)
class CountsSucc[t: Term](Counts[t]):
    before: Term
    is_: Alike[t, Succ(before)]
    counts: Counts[before]


@dataclass(frozen=True)
class CountsStuck[t: Term](Counts[t]):
    stuck: Stuck[t]


def counts_alike(t: Term, t1: Term, e: Alike[t, t1], h: Counts[t]) -> Counts[t1]:
    match h:
        case CountsZero(is_):
            return CountsZero(alike_then(t, alike_turn(e), is_))
        case CountsSucc(k, is_, counts):
            return CountsSucc(k, alike_then(t, alike_turn(e), is_), counts)
        case CountsStuck(stuck):
            return CountsStuck(stuck_alike(t, t1, e, stuck))


def counts_halts(t: Term, h: Counts[t]) -> Halts[t]:
    match h:
        case CountsZero(is_):
            return halts_alike(Zero(), t, alike_turn(is_), Pair(Zero(), Both(Stay(), NfZero())))
        case CountsSucc(k, is_, counts):
            return halts_alike(Succ(k), t, alike_turn(is_), halts_succ(k, counts_halts(k, counts)))
        case CountsStuck(stuck):
            return stuck_halts(t, stuck)


class Means[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Data):
    """The terms of type ``a`` are those of ``P``; ``low`` says what the first ``n`` universes hold."""


@dataclass(frozen=True)
class MeansNeutral[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Means[n, low, a, P]):
    k: Term
    neutral: Neutral[k]
    is_: Alike[a, k]
    there: Pi[Term, lambda t: Fn[P(t), Stuck[t]]]
    back: Pi[Term, lambda t: Fn[Stuck[t], P(t)]]


@dataclass(frozen=True)
class MeansSort[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Means[n, low, a, P]):
    i: Nat
    less: Less[i, n]
    is_: Alike[a, Sort(i)]
    there: Pi[Term, lambda t: Fn[P(t), low(i)(t)]]
    back: Pi[Term, lambda t: Fn[low(i)(t), P(t)]]


@dataclass(frozen=True)
class MeansProd[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Means[n, low, a, P]):
    d: Term
    b: Term
    D: Fn[Term, Type[u]]
    B: Pi[Term, lambda m: Fn[D(m), Term, Type[u]]]
    is_: Alike[a, Prod(d, b)]
    domain: Means[n, low, d, D]
    result: Pi[Term, lambda m: Pi[D(m), lambda h: Means[n, low, put_in(b, m), B(m)(h)]]]
    there: Pi[Term, lambda t: Fn[P(t), And[Halts[t], Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(t, m))]]]]]
    back: Pi[Term, lambda t: Fn[And[Halts[t], Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(t, m))]]], P(t)]]


@dataclass(frozen=True)
class MeansNum[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]]](Means[n, low, a, P]):
    is_: Alike[a, Num()]
    there: Pi[Term, lambda t: Fn[P(t), Counts[t]]]
    back: Pi[Term, lambda t: Fn[Counts[t], P(t)]]


def means_alike[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, a1: Term, P: Fn[Term, Type[u]], e: Alike[a1, a], r: Means[n, low, a, P]) -> Means[n, low, a1, P]:
    match r:
        case MeansNeutral(k, neutral, is_, there, back):
            return MeansNeutral(k, neutral, alike_then(a, e, is_), there, back)
        case MeansSort(i, less, is_, there, back):
            return MeansSort(i, less, alike_then(a, e, is_), there, back)
        case MeansProd(d, b, D, B, is_, domain, result, there, back):
            return MeansProd(d, b, D, B, alike_then(a, e, is_), domain, result, there, back)
        case MeansNum(is_, there, back):
            return MeansNum(alike_then(a, e, is_), there, back)


# -- a type is read in one way -----------------------------------------------


def blocked(t: Term, h: Neutral[t]) -> Blocked(erase(t)):
    match t, h:
        case (_, NeVar()):
            return Tt()
        case (App(f, _), NeApp(fn, _)):
            return blocked(f, fn)
        case (Rec(_, _, _, k), NeRec(_, _, _, number)):
            return blocked(k, number)


def ext_meaning[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, a1: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Ext[a, a1], r: Means[n, low, a, P],
    s: Means[n, low, a1, Q], t: Term, m: P(t),
) -> Q(t):
    match r, s:
        case (MeansNeutral(_, _, _, there, _), MeansNeutral(_, _, _, _, back)):
            return back(t)(there(t)(m))
        case (MeansNeutral(k, neutral, is1, _, _), MeansSort(i, _, is2, _, _)):
            return absurd(blocked_sort(k, i, blocked(k, neutral), across(a, a1, k, Sort(i), is1, e, is2)))
        case (MeansNeutral(k, neutral, is1, _, _), MeansProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(blocked_prod(k, d, b, blocked(k, neutral), across(a, a1, k, Prod(d, b), is1, e, is2)))
        case (MeansSort(i, _, is1, _, _), MeansNeutral(k, neutral, is2, _, _)):
            return absurd(blocked_sort(k, i, blocked(k, neutral), turn(across(a, a1, Sort(i), k, is1, e, is2))))
        case (MeansSort(i, _, is1, there, _), MeansSort(j, _, is2, _, back)):
            return back(t)(member_of(low, i, j, t, ext_sorts(i, j, across(a, a1, Sort(i), Sort(j), is1, e, is2)), there(t)(m)))
        case (MeansSort(i, _, is1, _, _), MeansProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(apart_sort_prod(i, d, b, across(a, a1, Sort(i), Prod(d, b), is1, e, is2)))
        case (MeansProd(d, b, _, _, is1, _, _, _, _), MeansNeutral(k, neutral, is2, _, _)):
            return absurd(blocked_prod(k, d, b, blocked(k, neutral), turn(across(a, a1, Prod(d, b), k, is1, e, is2))))
        case (MeansProd(d, b, _, _, is1, _, _, _, _), MeansSort(i, _, is2, _, _)):
            return absurd(apart_sort_prod(i, d, b, turn(across(a, a1, Prod(d, b), Sort(i), is1, e, is2))))
        case (MeansProd(d, b, D, B, is1, domain, result, there, _), MeansProd(d1, b1, D1, B1, is2, domain1, result1, _, back)):
            match ext_products(d, b, d1, b1, across(a, a1, Prod(d, b), Prod(d1, b1), is1, e, is2)):
                case Both(same_d, same_b):
                    return back(t)(Both(first_part(there(t)(m)), lambda x: lambda h: ext_meaning(
                        n, low, put_in(b, x), put_in(b1, x), B(x)(ext_meaning(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)),
                        B1(x)(h), ext_subst(lambda y: first(x, y), b, b1, same_b),
                        result(x)(ext_meaning(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)), result1(x)(h), App(t, x),
                        second_part(there(t)(m))(x)(ext_meaning(n, low, d1, d, D1, D, turn(same_d), domain1, domain, x, h)),
                    )))
        case (MeansNeutral(k, neutral, is1, _, _), MeansNum(is2, _, _)):
            return absurd(blocked_num(k, blocked(k, neutral), across(a, a1, k, Num(), is1, e, is2)))
        case (MeansSort(i, _, is1, _, _), MeansNum(is2, _, _)):
            return absurd(apart_num_sort(i, turn(across(a, a1, Sort(i), Num(), is1, e, is2))))
        case (MeansProd(d, b, _, _, is1, _, _, _, _), MeansNum(is2, _, _)):
            return absurd(apart_num_prod(d, b, turn(across(a, a1, Prod(d, b), Num(), is1, e, is2))))
        case (MeansNum(is1, _, _), MeansNeutral(k, neutral, is2, _, _)):
            return absurd(blocked_num(k, blocked(k, neutral), turn(across(a, a1, Num(), k, is1, e, is2))))
        case (MeansNum(is1, _, _), MeansSort(i, _, is2, _, _)):
            return absurd(apart_num_sort(i, across(a, a1, Num(), Sort(i), is1, e, is2)))
        case (MeansNum(is1, _, _), MeansProd(d, b, _, _, is2, _, _, _, _)):
            return absurd(apart_num_prod(d, b, across(a, a1, Num(), Prod(d, b), is1, e, is2)))
        case (MeansNum(_, there, _), MeansNum(_, _, back)):
            return back(t)(there(t)(m))


def same_meaning[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, a1: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Alike[a, a1], r: Means[n, low, a, P],
    s: Means[n, low, a1, Q], t: Term, m: P(t),
) -> Q(t):
    return ext_meaning(n, low, a, a1, P, Q, beta(a, a1, e), r, s, t, m)


# -- what is asked of the smaller universes ----------------------------------


class Tower[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]]](Data):
    """The first ``n`` universes, with what each of them holds."""


@dataclass(frozen=True)
class IsTower[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]]](Tower[n, low]):
    alike: Pi[Nat, lambda i: Pi[Term, lambda a: Pi[Term, lambda a1: Fn[Alike[a, a1], low(i)(a), low(i)(a1)]]]]
    grows: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Small[i, j], Less[j, n], Pi[Term, lambda a: Fn[low(i)(a), low(j)(a)]]]]]
    means: Pi[Nat, lambda i: Fn[Less[i, n], Pi[Term, lambda a: Fn[low(i)(a), Exists[Fn[Term, Type[u]], lambda P: Means[n, low, a, P]]]]]]
    halts: Pi[Nat, lambda i: Fn[Less[i, n], Pi[Term, lambda a: Fn[low(i)(a), Halts[a]]]]]
    stuck: Pi[Nat, lambda i: Fn[Less[i, n], Pi[Term, lambda a: Fn[Stuck[a], low(i)(a)]]]]
    sort: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Less[i, j], Less[j, n], low(j)(Sort(i))]]]
    prod: Pi[Nat, lambda i: Pi[Nat, lambda j: Fn[Less[i, n], Less[j, n], Pi[Term, lambda d: Pi[Term, lambda b: Pi[
        Fn[Term, Type[u]], lambda D: Fn[
            low(i)(d), Means[n, low, d, D], Pi[Term, lambda m: Fn[D(m), low(j)(put_in(b, m))]], low(larger(i, j))(Prod(d, b))
        ]
    ]]]]]]
    num: Fn[Less[0, n], low(0)(Num())]


def stays_in[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], a: Term, P: Fn[Term, Type[u]], r: Means[n, low, a, P], t: Term, t1: Term,
    e: Alike[t, t1], m: P(t),
) -> P(t1):
    """Reduction keeps a term in its type."""
    match r:
        case MeansNeutral(_, _, _, there, back):
            return back(t1)(stuck_alike(t, t1, e, there(t)(m)))
        case MeansSort(i, _, _, there, back):
            return back(t1)(tower.alike(i)(t)(t1)(e)(there(t)(m)))
        case MeansProd(_, b, _, B, _, _, result, there, back):
            return back(t1)(Both(halts_alike(t, t1, e, first_part(there(t)(m))), lambda x: lambda h: stays_in(
                n, low, tower, put_in(b, x), B(x)(h), result(x)(h), App(t, x), App(t1, x), alike_app(x, e), second_part(there(t)(m))(x)(h)
            )))
        case MeansNum(_, there, back):
            return back(t1)(counts_alike(t, t1, e, there(t)(m)))


def member_halts[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], a: Term, P: Fn[Term, Type[u]], r: Means[n, low, a, P], t: Term, m: P(t),
) -> Halts[t]:
    """The members of a type halt."""
    match r:
        case MeansNeutral(_, _, _, there, _):
            return stuck_halts(t, there(t)(m))
        case MeansSort(i, less, _, there, _):
            return tower.halts(i)(less)(t)(there(t)(m))
        case MeansProd(_, _, _, _, _, _, _, there, _):
            return first_part(there(t)(m))
        case MeansNum(_, there, _):
            return counts_halts(t, there(t)(m))


def neutral_in[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], a: Term, P: Fn[Term, Type[u]], r: Means[n, low, a, P], t: Term, h: Stuck[t],
) -> P(t):
    """A term that reduces to a neutral one is a member of every type."""
    match r:
        case MeansNeutral(_, _, _, _, back):
            return back(t)(h)
        case MeansSort(i, less, _, _, back):
            return back(t)(tower.stuck(i)(less)(t)(h))
        case MeansProd(d, b, D, B, _, domain, result, _, back):
            return back(t)(Both(stuck_halts(t, h), lambda m: lambda x: neutral_in(
                n, low, tower, put_in(b, m), B(m)(x), result(m)(x), App(t, m), stuck_app(t, m, h, member_halts(n, low, tower, d, D, domain, m, x))
            )))
        case MeansNum(_, _, back):
            return back(t)(CountsStuck(h))


def means_halts[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], a: Term, P: Fn[Term, Type[u]], r: Means[n, low, a, P]) -> Halts[a]:
    """A type that can be read halts."""
    match r:
        case MeansNeutral(k, neutral, is_, _, _):
            return halts_alike(k, a, alike_turn(is_), Pair(k, Both(Stay(), NfNeutral(neutral))))
        case MeansSort(i, _, is_, _, _):
            return halts_alike(Sort(i), a, alike_turn(is_), Pair(Sort(i), Both(Stay(), NfSort())))
        case MeansProd(d, b, D, B, is_, domain, result, _, _):
            return halts_alike(Prod(d, b), a, alike_turn(is_), halts_prod(d, b, means_halts(n, low, tower, d, D, domain), halts_body(b, 0, means_halts(
                n, low, tower, put_in(b, Var(0)), B(Var(0))(neutral_in(n, low, tower, d, D, domain, Var(0), stuck_var(0))),
                result(Var(0))(neutral_in(n, low, tower, d, D, domain, Var(0), stuck_var(0))),
            ))))
        case MeansNum(is_, _, _):
            return halts_alike(Num(), a, alike_turn(is_), Pair(Num(), Both(Stay(), NfNum())))


class SortMeans[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, P: Fn[Term, Type[u]]](Data):
    pass


@dataclass(frozen=True)
class IsSortMeans[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, P: Fn[Term, Type[u]]](SortMeans[n, low, i, P]):
    less: Less[i, n]
    there: Pi[Term, lambda t: Fn[P(t), low(i)(t)]]
    back: Pi[Term, lambda t: Fn[low(i)(t), P(t)]]


def sort_means_same[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, j: Nat, P: Fn[Term, Type[u]], e: Eq[Sort(i), Sort(j)], less: Less[i, n],
    there: Pi[Term, lambda t: Fn[P(t), low(i)(t)]], back: Pi[Term, lambda t: Fn[low(i)(t), P(t)]],
) -> SortMeans[n, low, j, P]:
    match e:
        case Refl():
            return IsSortMeans(less, there, back)


def sort_means[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], j: Nat, e: Ext[a, Sort(j)], r: Means[n, low, a, P]) -> SortMeans[
    n, low, j, P
]:
    match r:
        case MeansNeutral(k, neutral, is_, _, _):
            return absurd(blocked_sort(k, j, blocked(k, neutral), through(erase(a), turn(beta(a, k, is_)), e)))
        case MeansSort(i, less, is_, there, back):
            return sort_means_same(n, low, i, j, P, ext_sorts(i, j, through(erase(a), turn(beta(a, Sort(i), is_)), e)), less, there, back)
        case MeansProd(d, b, _, _, is_, _, _, _, _):
            return absurd(apart_sort_prod(j, d, b, through(erase(a), turn(e), beta(a, Prod(d, b), is_))))
        case MeansNum(is_, _, _):
            return absurd(apart_num_sort(j, through(erase(a), turn(beta(a, Num(), is_)), e)))


def fits_into[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], a: Term, c: Term, P: Fn[Term, Type[u]], Q: Fn[Term, Type[u]], e: Fits[a, c],
    r: Means[n, low, a, P], s: Means[n, low, c, Q], t: Term, m: P(t),
) -> Q(t):
    """A type that fits another has its members in it."""
    match e, r, s:
        case (Same(alike), _, _):
            return same_meaning(n, low, a, c, P, Q, alike, r, s, t, m)
        case (Equivalent(equal), _, _):
            return ext_meaning(n, low, a, c, P, Q, equal, r, s, t, m)
        case (Grow(i, j, left, right, small), _, _):
            match sort_means(n, low, a, P, i, left, r), sort_means(n, low, c, Q, j, right, s):
                case (IsSortMeans(_, there, _), IsSortMeans(less, _, back)):
                    return back(t)(tower.grows(i)(j)(small)(less)(t)(there(t)(m)))
        case (Follow(p, q, _, _, left, _, _, _), MeansNeutral(k, neutral, is_, _, _), _):
            return absurd(blocked_prod(k, p, q, blocked(k, neutral), through(erase(a), turn(beta(a, k, is_)), left)))
        case (Follow(p, q, _, _, left, _, _, _), MeansSort(i, _, is_, _, _), _):
            return absurd(apart_sort_prod(i, p, q, through(erase(a), turn(beta(a, Sort(i), is_)), left)))
        case (Follow(p, q, _, _, left, _, _, _), MeansNum(is_, _, _), _):
            return absurd(apart_num_prod(p, q, through(erase(a), turn(beta(a, Num(), is_)), left)))
        case (Follow(_, _, p1, q1, _, right, _, _), MeansProd(_, _, _, _, _, _, _, _, _), MeansNeutral(k, neutral, is_, _, _)):
            return absurd(blocked_prod(k, p1, q1, blocked(k, neutral), through(erase(c), turn(beta(c, k, is_)), right)))
        case (Follow(_, _, p1, q1, _, right, _, _), MeansProd(_, _, _, _, _, _, _, _, _), MeansSort(i, _, is_, _, _)):
            return absurd(apart_sort_prod(i, p1, q1, through(erase(c), turn(beta(c, Sort(i), is_)), right)))
        case (Follow(_, _, p1, q1, _, right, _, _), MeansProd(_, _, _, _, _, _, _, _, _), MeansNum(is_, _, _)):
            return absurd(apart_num_prod(p1, q1, through(erase(c), turn(beta(c, Num(), is_)), right)))
        case (
            Follow(p, q, p1, q1, left, right, same_d, more), MeansProd(d, b, D, B, is1, domain, result, there, _),
            MeansProd(d1, b1, D1, B1, is2, domain1, result1, _, back),
        ):
            match (
                ext_products(d, b, p, q, through(erase(a), turn(beta(a, Prod(d, b), is1)), left)),
                ext_products(p1, q1, d1, b1, through(erase(c), turn(right), beta(c, Prod(d1, b1), is2))),
            ):
                case (Both(one_d, one_b), Both(two_d, two_b)):
                    return back(t)(Both(first_part(there(t)(m)), lambda x: lambda h: fits_into(
                        n, low, tower, put_in(b, x), put_in(b1, x), B(x)(ext_meaning(
                            n, low, d1, d, D1, D, turn(through(erase(p), one_d, through(erase(p1), same_d, two_d))), domain1, domain, x, h
                        )), B1(x)(h), fits_subst(lambda y: first(x, y), b, b1, ext_fits(b, q, b1, one_b, fits_ext(q, q1, b1, more, two_b))),
                        result(x)(ext_meaning(
                            n, low, d1, d, D1, D, turn(through(erase(p), one_d, through(erase(p1), same_d, two_d))), domain1, domain, x, h
                        )), result1(x)(h), App(t, x), second_part(there(t)(m))(x)(ext_meaning(
                            n, low, d1, d, D1, D, turn(through(erase(p), one_d, through(erase(p1), same_d, two_d))), domain1, domain, x, h
                        )),
                    )))


# -- the variables given terms -----------------------------------------------


type Belongs[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, t: Term] = Exists[Fn[Term, Type[u]], lambda P: And[Means[n, low, a, P], P(t)]]
type Filled[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], ctx: List[Term], s: Subst] = Pi[Nat, lambda x: Pi[Term, lambda a: Fn[
    At[ctx, x, a], Belongs[n, low, subst(s, a), s(x)]
]]]


def belongs_equal[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, b: Term, t: Term, e: Eq[a, b], m: Belongs[n, low, b, t]) -> Belongs[n, low, a, t]:
    match e:
        case Refl():
            return m


def filled_more[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], ctx: List[Term], s: Subst, filled: Filled[n, low, ctx, s], d: Term, m: Term, D: Fn[Term, Type[u]],
    r: Means[n, low, subst(s, d), D], h: D(m), x: Nat, a: Term, at: At[Cons(d, ctx), x, a],
) -> Belongs[n, low, subst(lambda y: give(s, m, y), a), give(s, m, x)]:
    match x, at:
        case (0, Here(e)):
            return belongs_equal(n, low, subst(lambda y: give(s, m, y), a), subst(s, d), m, give_shifted(s, m, a, d, e), Pair(D, Both(r, h)))
        case (_, There(below, at1, e)):
            return belongs_equal(
                n, low, subst(lambda y: give(s, m, y), a), subst(s, below), s(x - 1), give_shifted(s, m, a, below, e), filled(x - 1)(below)(at1)
            )


# -- each rule keeps terms in their types ------------------------------------


type InUniverse[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, t: Term] = And[Less[i, n], low(i)(t)]


def in_universe[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, t: Term, m: Belongs[n, low, Sort(i), t]) -> InUniverse[n, low, i, t]:
    match m:
        case Pair(P, Both(r, h)):
            match sort_means(n, low, Sort(i), P, i, same(Sort(i)), r):
                case IsSortMeans(less, there, _):
                    return Both(less, there(t)(h))


def universe_belongs[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, t: Term, less: Less[i, n], h: low(i)(t)) -> Belongs[n, low, Sort(i), t]:
    return Pair(lambda x: low(i)(x), Both(MeansSort(i, less, alike_same(Sort(i)), lambda x: lambda y: y, lambda x: lambda y: y), h))


def under_given[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, b: Term, j: Nat, m: Term, h: low(j)(subst(lambda x: give(s, m, x), b)),
) -> low(j)(put_in(subst(lambda x: exts(s, x), b), m)):
    return tower.alike(j)(subst(lambda x: give(s, m, x), b))(put_in(subst(lambda x: exts(s, x), b), m))(
        alike_equal(subst(lambda x: give(s, m, x), b), put_in(subst(lambda x: exts(s, x), b), m), sym(give_body(s, m, b)))
    )(h)


def prod_belongs[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, a: Term, b: Term, c: Term, i: Nat, j: Nat,
    da: InUniverse[n, low, i, subst(s, a)],
    db: Pi[Term, lambda m: Pi[Fn[Term, Type[u]], lambda D: Pi[Means[n, low, subst(s, a), D], lambda r: Pi[D(m), lambda h: InUniverse[
        n, low, j, subst(lambda x: give(s, m, x), b)
    ]]]]],
    less_j: Less[j, n], e: Eq[c, Sort(larger(i, j))],
) -> Belongs[n, low, subst(s, c), subst(s, Prod(a, b))]:
    match da, e:
        case (Both(less_i, h), Refl()):
            match tower.means(i)(less_i)(subst(s, a))(h):
                case Pair(D, r):
                    return universe_belongs(n, low, larger(i, j), subst(s, Prod(a, b)), less_larger(i, j, n, less_i, less_j), tower.prod(i)(j)(less_i)(less_j)(
                        subst(s, a)
                    )(subst(lambda x: exts(s, x), b))(D)(h)(r)(lambda m: lambda x: under_given(
                        n, low, tower, s, b, j, m, second_part(db(m)(D)(r)(x))
                    )))


type Meant[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term] = Exists[Fn[Term, Type[u]], lambda P: Means[n, low, a, P]]


def result_means[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, b: Term, j: Nat, m: Term,
    h: InUniverse[n, low, j, subst(lambda x: give(s, m, x), b)],
) -> Meant[n, low, put_in(subst(lambda x: exts(s, x), b), m)]:
    match h:
        case Both(less, k):
            return tower.means(j)(less)(put_in(subst(lambda x: exts(s, x), b), m))(under_given(n, low, tower, s, b, j, m, k))


def meaning_of[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term](x: Meant[n, low, a]) -> Fn[Term, Type[u]]:
    match x:
        case Pair(P, _):
            return P


def means_it[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], a: Term](x: Meant[n, low, a]) -> Means[n, low, a, meaning_of(x)]:
    match x:
        case Pair(_, r):
            return r


def lam_belongs[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, a: Term, b: Term, result: Term, m: Term, P: Fn[Term, Type[u]],
    r: Means[n, low, put_in(subst(lambda x: exts(s, x), result), m), P],
    body: Belongs[n, low, subst(lambda x: give(s, m, x), result), subst(lambda x: give(s, m, x), b)],
) -> P(App(Lam(subst(s, a), subst(lambda x: exts(s, x), b)), m)):
    match body:
        case Pair(Q, Both(q, h)):
            return stays_in(
                n, low, tower, put_in(subst(lambda x: exts(s, x), result), m), P, r, subst(lambda x: give(s, m, x), b),
                App(Lam(subst(s, a), subst(lambda x: exts(s, x), b)), m), beta_back(subst(s, a), b, s, m), same_meaning(
                    n, low, subst(lambda x: give(s, m, x), result), put_in(subst(lambda x: exts(s, x), result), m), Q, P,
                    alike_equal(
                        subst(lambda x: give(s, m, x), result), put_in(subst(lambda x: exts(s, x), result), m), sym(give_body(s, m, result))
                    ), q, r, subst(lambda x: give(s, m, x), b), h,
                ),
            )


def lam_halts[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, a: Term, b: Term, result: Term, i: Nat, less: Less[i, n],
    h: low(i)(subst(s, a)), body: Belongs[n, low, subst(lambda x: give(s, Var(0), x), result), subst(lambda x: give(s, Var(0), x), b)],
) -> Halts[Lam(subst(s, a), subst(lambda x: exts(s, x), b))]:
    """A function halts: its domain as a member of a universe, its body as a member of the result with a variable put in."""
    match body:
        case Pair(Q, Both(q, k)):
            return halts_lam(subst(s, a), subst(lambda x: exts(s, x), b), tower.halts(i)(less)(subst(s, a))(h), halts_body(
                subst(lambda x: exts(s, x), b), 0, halts_equal(
                    subst(lambda x: give(s, Var(0), x), b), put_in(subst(lambda x: exts(s, x), b), Var(0)), sym(give_body(s, Var(0), b)),
                    member_halts(n, low, tower, subst(lambda x: give(s, Var(0), x), result), Q, q, subst(lambda x: give(s, Var(0), x), b), k),
                )
            ))


def lam_normal[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, a: Term, b: Term, c: Term, result: Term, i: Nat, j: Nat,
    da: InUniverse[n, low, i, subst(s, a)], e: Eq[c, Prod(a, result)],
    db: Pi[Term, lambda m: Pi[Fn[Term, Type[u]], lambda D: Pi[Means[n, low, subst(s, a), D], lambda r: Fn[D(m), InUniverse[
        n, low, j, subst(lambda x: give(s, m, x), result)
    ]]]]],
    body: Pi[Term, lambda m: Pi[Fn[Term, Type[u]], lambda D: Pi[Means[n, low, subst(s, a), D], lambda r: Fn[D(m), Belongs[
        n, low, subst(lambda x: give(s, m, x), result), subst(lambda x: give(s, m, x), b)
    ]]]]],
) -> Belongs[n, low, subst(s, c), subst(s, Lam(a, b))]:
    match da, e:
        case (Both(less, h), Refl()):
            match tower.means(i)(less)(subst(s, a))(h):
                case Pair(D, r):
                    return Pair(
                        lambda t: And[Halts[t], Pi[Term, lambda m: Pi[D(m), lambda x: meaning_of(
                            result_means(n, low, tower, s, result, j, m, db(m)(D)(r)(x))
                        )(App(t, m))]]],
                        Both(MeansProd(
                            subst(s, a), subst(lambda x: exts(s, x), result), D,
                            lambda m: lambda x: meaning_of(result_means(n, low, tower, s, result, j, m, db(m)(D)(r)(x))), alike_same(subst(s, Prod(a, result))),
                            r, lambda m: lambda x: means_it(result_means(n, low, tower, s, result, j, m, db(m)(D)(r)(x))),
                            lambda t: lambda y: y, lambda t: lambda y: y,
                        ), Both(
                            lam_halts(n, low, tower, s, a, b, result, i, less, h, body(Var(0))(D)(r)(
                                neutral_in(n, low, tower, subst(s, a), D, r, Var(0), stuck_var(0))
                            )),
                            lambda m: lambda x: lam_belongs(
                                n, low, tower, s, a, b, result, m, meaning_of(result_means(n, low, tower, s, result, j, m, db(m)(D)(r)(x))),
                                means_it(result_means(n, low, tower, s, result, j, m, db(m)(D)(r)(x))), body(m)(D)(r)(x),
                            ),
                        )),
                    )


class ProdMeans[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], d: Term, b: Term, P: Fn[Term, Type[u]]](Data):
    pass


@dataclass(frozen=True)
class IsProdMeans[u: Level, n: Nat, low: Fn[Nat, Term, Type[u]], d: Term, b: Term, P: Fn[Term, Type[u]]](ProdMeans[n, low, d, b, P]):
    D: Fn[Term, Type[u]]
    B: Pi[Term, lambda m: Fn[D(m), Term, Type[u]]]
    domain: Means[n, low, d, D]
    result: Pi[Term, lambda m: Pi[D(m), lambda h: Means[n, low, put_in(b, m), B(m)(h)]]]
    there: Pi[Term, lambda t: Fn[P(t), And[Halts[t], Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(t, m))]]]]]


def prod_means[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], d: Term, b: Term, e: Alike[a, Prod(d, b)], r: Means[n, low, a, P],
) -> ProdMeans[n, low, d, b, P]:
    match r:
        case MeansNeutral(k, neutral, is_, _, _):
            return absurd(neutral_is_no_prod(k, d, b, neutral, alike_then(a, alike_turn(is_), e)))
        case MeansSort(i, _, is_, _, _):
            return absurd(sort_is_no_prod(i, d, b, alike_then(a, alike_turn(is_), e)))
        case MeansProd(d1, b1, D, B, is_, domain, result, there, _):
            match prod_alike(d1, b1, d, b, alike_then(a, alike_turn(is_), e)):
                case Both(same_d, same_b):
                    return IsProdMeans(
                        D, B, means_alike(n, low, d1, d, D, alike_turn(same_d), domain), lambda m: lambda h: means_alike(
                            n, low, put_in(b1, m), put_in(b, m), B(m)(h), alike_turn(alike_subst(lambda x: first(m, x), b1, b, same_b)), result(m)(h)
                        ), there,
                    )
        case MeansNum(is_, _, _):
            return absurd(num_is_no_prod(d, b, alike_then(a, alike_turn(is_), e)))


def app_normal[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], s: Subst, f: Term, m: Term, c: Term, d: Term, b: Term, e: Eq[c, put_in(b, m)],
    fn: Belongs[n, low, subst(s, Prod(d, b)), subst(s, f)], arg: Belongs[n, low, subst(s, d), subst(s, m)],
) -> Belongs[n, low, subst(s, c), subst(s, App(f, m))]:
    match e, fn, arg:
        case (Refl(), Pair(P, Both(r, h)), Pair(Q, Both(q, k))):
            match prod_means(n, low, subst(s, Prod(d, b)), P, subst(s, d), subst(lambda x: exts(s, x), b), alike_same(subst(s, Prod(d, b))), r):
                case IsProdMeans(D, B, domain, result, there):
                    return belongs_equal(
                        n, low, subst(s, put_in(b, m)), put_in(subst(lambda x: exts(s, x), b), subst(s, m)), App(subst(s, f), subst(s, m)),
                        subst_put_in(s, b, m), Pair(
                            B(subst(s, m))(same_meaning(n, low, subst(s, d), subst(s, d), Q, D, alike_same(subst(s, d)), q, domain, subst(s, m), k)), Both(
                                result(subst(s, m))(same_meaning(
                                    n, low, subst(s, d), subst(s, d), Q, D, alike_same(subst(s, d)), q, domain, subst(s, m), k
                                )), second_part(there(subst(s, f))(h))(subst(s, m))(same_meaning(
                                    n, low, subst(s, d), subst(s, d), Q, D, alike_same(subst(s, d)), q, domain, subst(s, m), k
                                )),
                            )
                        ),
                    )


def convert_normal[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, t: Term, old: Term, c: Term, i: Nat, fits: Fits[old, c],
    typed: Belongs[n, low, subst(s, old), subst(s, t)], sort: InUniverse[n, low, i, subst(s, c)],
) -> Belongs[n, low, subst(s, c), subst(s, t)]:
    match typed, sort:
        case (Pair(P, Both(r, h)), Both(less, k)):
            match tower.means(i)(less)(subst(s, c))(k):
                case Pair(Q, q):
                    return Pair(Q, Both(q, fits_into(n, low, tower, subst(s, old), subst(s, c), P, Q, fits_subst(s, old, c, fits), r, q, subst(s, t), h)))


class NumMeans[u: Level, P: Fn[Term, Type[u]]](Data):
    pass


@dataclass(frozen=True)
class IsNumMeans[u: Level, P: Fn[Term, Type[u]]](NumMeans[P]):
    there: Pi[Term, lambda t: Fn[P(t), Counts[t]]]
    back: Pi[Term, lambda t: Fn[Counts[t], P(t)]]


def num_means[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], e: Alike[a, Num()], r: Means[n, low, a, P]) -> NumMeans[P]:
    match r:
        case MeansNeutral(k, neutral, is_, _, _):
            return absurd(neutral_is_no_num(k, neutral, alike_then(a, alike_turn(is_), e)))
        case MeansSort(i, _, is_, _, _):
            return absurd(num_is_no_sort(i, alike_then(a, alike_turn(e), is_)))
        case MeansProd(d, b, _, _, is_, _, _, _, _):
            return absurd(num_is_no_prod(d, b, alike_then(a, alike_turn(e), is_)))
        case MeansNum(_, there, back):
            return IsNumMeans(there, back)


def num_belongs[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], t: Term, h: Counts[t]) -> Belongs[n, low, Num(), t]:
    return Pair(lambda x: Counts[x], Both(MeansNum(alike_same(Num()), lambda x: lambda y: y, lambda x: lambda y: y), h))


def succ_belongs[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], t: Term, m: Belongs[n, low, Num(), t]) -> Belongs[n, low, Num(), Succ(t)]:
    match m:
        case Pair(P, Both(r, h)):
            match num_means(n, low, Num(), P, alike_same(Num()), r):
                case IsNumMeans(there, _):
                    return num_belongs(n, low, Succ(t), CountsSucc(t, alike_same(Succ(t)), there(t)(h)))


def belongs_halts[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], a: Term, t: Term, m: Belongs[n, low, a, t]) -> Halts[t]:
    match m:
        case Pair(P, Both(r, h)):
            return member_halts(n, low, tower, a, P, r, t, h)


def universe_meant[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, a: Term, h: InUniverse[n, low, i, a]) -> Meant[n, low, a]:
    match h:
        case Both(less, k):
            return tower.means(i)(less)(a)(k)


def motive_meant[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], p: Term, level: Nat, motive: Belongs[n, low, Prod(Num(), Sort(level)), p], m: Term,
    counts: Counts[m],
) -> Meant[n, low, App(p, m)]:
    """What a motive gives for a number can be read as a type."""
    match motive:
        case Pair(P, Both(r, h)):
            match prod_means(n, low, Prod(Num(), Sort(level)), P, Num(), Sort(level), alike_same(Prod(Num(), Sort(level))), r):
                case IsProdMeans(D, B, domain, result, there):
                    match num_means(n, low, Num(), D, alike_same(Num()), domain):
                        case IsNumMeans(_, back):
                            return universe_meant(n, low, tower, level, App(p, m), in_universe(n, low, level, App(p, m), Pair(
                                B(m)(back(m)(counts)), Both(result(m)(back(m)(counts)), second_part(there(p)(h))(m)(back(m)(counts)))
                            )))


def rec_zero_belongs[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], p: Term, z: Term, st: Term, t: Term, is_: Alike[t, Zero()],
    zero: Belongs[n, low, App(p, Zero()), z],
) -> Belongs[n, low, App(p, t), Rec(p, z, st, t)]:
    match zero:
        case Pair(P, Both(r, h)):
            return Pair(P, Both(
                means_alike(n, low, App(p, Zero()), App(p, t), P, alike_arg(p, is_), r),
                stays_in(n, low, tower, App(p, Zero()), P, r, z, Rec(p, z, st, t), alike_turn(rec_at_zero(p, z, st, t, is_)), h),
            ))


def rec_reached[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], p: Term, z: Term, st: Term, t: Term, before: Term, is_: Alike[t, Succ(before)],
    D: Fn[Term, Type[u]], B: Pi[Term, lambda m: Fn[D(m), Term, Type[u]]],
    result: Pi[Term, lambda m: Pi[D(m), lambda h: Means[n, low, put_in(step_end(p, before), m), B(m)(h)]]],
    apply: Pi[Term, lambda m: Pi[D(m), lambda h: B(m)(h)(App(App(st, before), m))]], arg: D(Rec(p, z, st, before)),
) -> Belongs[n, low, App(p, t), Rec(p, z, st, t)]:
    return Pair(B(Rec(p, z, st, before))(arg), Both(
        means_alike(
            n, low, put_in(step_end(p, before), Rec(p, z, st, before)), App(p, t), B(Rec(p, z, st, before))(arg),
            alike_then(App(p, Succ(before)), alike_arg(p, is_), alike_equal(
                App(p, Succ(before)), put_in(step_end(p, before), Rec(p, z, st, before)), sym(step_done(p, before, Rec(p, z, st, before)))
            )), result(Rec(p, z, st, before))(arg),
        ),
        stays_in(
            n, low, tower, put_in(step_end(p, before), Rec(p, z, st, before)), B(Rec(p, z, st, before))(arg), result(Rec(p, z, st, before))(arg),
            App(App(st, before), Rec(p, z, st, before)), Rec(p, z, st, t), alike_turn(rec_at_succ(p, z, st, t, before, is_)),
            apply(Rec(p, z, st, before))(arg),
        ),
    ))


def rec_applied[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], p: Term, z: Term, st: Term, t: Term, before: Term, is_: Alike[t, Succ(before)],
    P: Fn[Term, Type[u]], r: Means[n, low, Prod(App(p, before), step_end(p, before)), P], h: P(App(st, before)),
    rec: Belongs[n, low, App(p, before), Rec(p, z, st, before)],
) -> Belongs[n, low, App(p, t), Rec(p, z, st, t)]:
    match rec:
        case Pair(Q, Both(q, k)):
            match prod_means(
                n, low, Prod(App(p, before), step_end(p, before)), P, App(p, before), step_end(p, before),
                alike_same(Prod(App(p, before), step_end(p, before))), r,
            ):
                case IsProdMeans(D, B, domain, result, there):
                    return rec_reached(
                        n, low, tower, p, z, st, t, before, is_, D, B, result, second_part(there(App(st, before))(h)),
                        same_meaning(n, low, App(p, before), App(p, before), Q, D, alike_same(App(p, before)), q, domain, Rec(p, z, st, before), k),
                    )


def rec_succ_belongs[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], p: Term, z: Term, st: Term, t: Term, before: Term, is_: Alike[t, Succ(before)],
    step: Belongs[n, low, step_type(p), st], counts: Counts[before], rec: Belongs[n, low, App(p, before), Rec(p, z, st, before)],
) -> Belongs[n, low, App(p, t), Rec(p, z, st, t)]:
    """The step takes the recursion over a number to the recursion over its successor."""
    match step:
        case Pair(P, Both(r, h)):
            match prod_means(n, low, step_type(p), P, Num(), step_body(p), alike_same(step_type(p)), r):
                case IsProdMeans(D, B, domain, result, there):
                    match num_means(n, low, Num(), D, alike_same(Num()), domain):
                        case IsNumMeans(_, back):
                            return rec_applied(
                                n, low, tower, p, z, st, t, before, is_, B(before)(back(before)(counts)), means_alike(
                                    n, low, put_in(step_body(p), before), Prod(App(p, before), step_end(p, before)), B(before)(back(before)(counts)),
                                    alike_equal(Prod(App(p, before), step_end(p, before)), put_in(step_body(p), before), sym(step_at(p, before))),
                                    result(before)(back(before)(counts)),
                                ), second_part(there(st)(h))(before)(back(before)(counts)), rec,
                            )


def rec_stuck_belongs[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], p: Term, z: Term, st: Term, t: Term, meant: Meant[n, low, App(p, t)],
    hp: Halts[p], hz: Halts[z], hs: Halts[st], stuck: Stuck[t],
) -> Belongs[n, low, App(p, t), Rec(p, z, st, t)]:
    """Over a number that is stuck the recursion is stuck, and so a member of the type that the motive gives."""
    match meant:
        case Pair(P, r):
            return Pair(P, Both(r, neutral_in(n, low, tower, App(p, t), P, r, Rec(p, z, st, t), stuck_rec(p, z, st, t, hp, hz, hs, stuck))))


def rec_belongs[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], p: Term, z: Term, st: Term, t: Term,
    motive: Pi[Term, lambda m: Fn[Counts[m], Meant[n, low, App(p, m)]]], hp: Halts[p], zero: Belongs[n, low, App(p, Zero()), z],
    step: Belongs[n, low, step_type(p), st], counts: Counts[t],
) -> Belongs[n, low, App(p, t), Rec(p, z, st, t)]:
    """A recursion belongs to what its motive gives for the number, by induction on how the number is read."""
    match counts:
        case CountsZero(is_):
            return rec_zero_belongs(n, low, tower, p, z, st, t, is_, zero)
        case CountsSucc(before, is_, more):
            return rec_succ_belongs(
                n, low, tower, p, z, st, t, before, is_, step, more, rec_belongs(n, low, tower, p, z, st, before, motive, hp, zero, step, more)
            )
        case CountsStuck(stuck):
            return rec_stuck_belongs(
                n, low, tower, p, z, st, t, motive(t)(CountsStuck(stuck)), hp, belongs_halts(n, low, tower, App(p, Zero()), z, zero),
                belongs_halts(n, low, tower, step_type(p), st, step), stuck,
            )


def rec_normal[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], s: Subst, p: Term, z: Term, st: Term, k: Term, c: Term, level: Nat,
    e: Eq[c, App(p, k)], motive: Belongs[n, low, Prod(Num(), Sort(level)), subst(s, p)],
    zero: Belongs[n, low, App(subst(s, p), Zero()), subst(s, z)], step: Belongs[n, low, subst(s, step_type(p)), subst(s, st)],
    number: Belongs[n, low, Num(), subst(s, k)],
) -> Belongs[n, low, subst(s, c), subst(s, Rec(p, z, st, k))]:
    match e, number:
        case (Refl(), Pair(P, Both(r, h))):
            match num_means(n, low, Num(), P, alike_same(Num()), r):
                case IsNumMeans(there, _):
                    return rec_belongs(
                        n, low, tower, subst(s, p), subst(s, z), subst(s, st), subst(s, k),
                        lambda m: lambda counts: motive_meant(n, low, tower, subst(s, p), level, motive, m, counts),
                        belongs_halts(n, low, tower, Prod(Num(), Sort(level)), subst(s, p), motive), zero,
                        belongs_equal(n, low, step_type(subst(s, p)), subst(s, step_type(p)), subst(s, st), sym(subst_step_type(s, p)), step),
                        there(subst(s, k))(h),
                    )


def belongs[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, a: Term, d: Typed[ctx, t, a], ok: Within(n, a, d), s: Subst,
    filled: Filled[n, low, ctx, s],
) -> Belongs[n, low, subst(s, a), subst(s, t)]:
    """A typed term belongs to its type, whatever members of their types its variables stand for."""
    match t, d, ok:
        case (Var(x), OfVar(at), _):
            return filled(x)(a)(at)
        case (Sort(i), OfSort(), _):
            return universe_belongs(n, low, suc(i), Sort(i), ok, tower.sort(i)(suc(i))(small_same(suc(i)))(ok))
        case (Prod(x, b), OfProd(i, j, d1, d2, e), Both(less, Both(ok1, ok2))):
            return prod_belongs(
                n, low, tower, s, x, b, a, i, j, in_universe(n, low, i, subst(s, x), belongs(n, low, tower, ctx, x, Sort(i), d1, ok1, s, filled)),
                lambda m: lambda D: lambda r: lambda h: in_universe(n, low, j, subst(lambda y: give(s, m, y), b), belongs(
                    n, low, tower, Cons(x, ctx), b, Sort(j), d2, ok2, lambda y: give(s, m, y),
                    lambda k: lambda v: lambda at: filled_more(n, low, ctx, s, filled, x, m, D, r, h, k, v, at)
                )), less, e,
            )
        case (Lam(x, b), OfLam(result, i, j, d1, d2, d3, e), Both(ok1, Both(ok2, ok3))):
            return lam_normal(
                n, low, tower, s, x, b, a, result, i, j,
                in_universe(n, low, i, subst(s, x), belongs(n, low, tower, ctx, x, Sort(i), d1, ok1, s, filled)), e,
                lambda m: lambda D: lambda r: lambda h: in_universe(n, low, j, subst(lambda y: give(s, m, y), result), belongs(
                    n, low, tower, Cons(x, ctx), result, Sort(j), d2, ok2, lambda y: give(s, m, y),
                    lambda k: lambda v: lambda at: filled_more(n, low, ctx, s, filled, x, m, D, r, h, k, v, at)
                )), lambda m: lambda D: lambda r: lambda h: belongs(
                    n, low, tower, Cons(x, ctx), b, result, d3, ok3, lambda y: give(s, m, y),
                    lambda k: lambda v: lambda at: filled_more(n, low, ctx, s, filled, x, m, D, r, h, k, v, at)
                ),
            )
        case (App(f, m), OfApp(x, b, d1, d2, e), Both(ok1, ok2)):
            return app_normal(
                n, low, s, f, m, a, x, b, e, belongs(n, low, tower, ctx, f, Prod(x, b), d1, ok1, s, filled),
                belongs(n, low, tower, ctx, m, x, d2, ok2, s, filled)
            )
        case (_, Convert(old, i, d1, fits, d2), Both(ok1, ok2)):
            return convert_normal(
                n, low, tower, s, t, old, a, i, fits, belongs(n, low, tower, ctx, t, old, d1, ok1, s, filled),
                in_universe(n, low, i, subst(s, a), belongs(n, low, tower, ctx, a, Sort(i), d2, ok2, s, filled)),
            )
        case (Num(), OfNum(), _):
            return universe_belongs(n, low, 0, Num(), ok, tower.num(ok))
        case (Zero(), OfZero(), _):
            return num_belongs(n, low, Zero(), CountsZero(alike_same(Zero())))
        case (Succ(k), OfSucc(d1), _):
            return succ_belongs(n, low, subst(s, k), belongs(n, low, tower, ctx, k, Num(), d1, ok, s, filled))
        case (Rec(p, z, st, k), OfRec(level, _, d1, d2, d3, d4, Refl(), e), Both(ok1, Both(ok2, Both(ok3, ok4)))):
            return rec_normal(
                n, low, tower, s, p, z, st, k, a, level, e, belongs(n, low, tower, ctx, p, Prod(Num(), Sort(level)), d1, ok1, s, filled),
                belongs(n, low, tower, ctx, z, App(p, Zero()), d2, ok2, s, filled), belongs(n, low, tower, ctx, st, step_type(p), d3, ok3, s, filled),
                belongs(n, low, tower, ctx, k, Num(), d4, ok4, s, filled),
            )


# -- one universe more -------------------------------------------------------


def grown_at[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term, d: Dec[Eq[i, n]]) -> Type[u + 1]:
    match d:
        case Yes(_):
            return Meant[n, low, a]
        case No(_):
            return low(i)(a)


def grown[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term) -> Type[u + 1]:
    """The next universe holds every type that can be read with those before it."""
    return grown_at(n, low, i, a, same_number(i, n))


def low_into[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term, apart: Fn[Eq[i, n], Empty], h: low(i)(a)) -> grown(n, low, i, a):
    match same_number(i, n):
        case Yes(e):
            return absurd(apart(e))
        case No(_):
            return h


def low_from[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], i: Nat, a: Term, apart: Fn[Eq[i, n], Empty], h: grown(n, low, i, a)) -> low(i)(a):
    match same_number(i, n):
        case Yes(e):
            return absurd(apart(e))
        case No(_):
            return h


def meant[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, a: Term, less: Less[i, suc(n)], h: grown(n, low, i, a)) -> Meant[
    n, low, a
]:
    match same_number(i, n):
        case Yes(_):
            return h
        case No(apart):
            return tower.means(i)(less_apart(i, n, less, apart))(a)(h)


def lifted_meaning[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, P: Fn[Term, Type[u]], r: Means[n, low, a, P]) -> Means[
    suc(n), lambda i: lambda t: grown(n, low, i, t), a, P
]:
    match r:
        case MeansNeutral(k, neutral, is_, there, back):
            return MeansNeutral(k, neutral, is_, there, back)
        case MeansSort(i, less, is_, there, back):
            return MeansSort(
                i, less_more(i, n, less), is_, lambda t: lambda h: low_into(n, low, i, t, lambda e: not_top(i, n, less, e), there(t)(h)),
                lambda t: lambda h: back(t)(low_from(n, low, i, t, lambda e: not_top(i, n, less, e), h)),
            )
        case MeansProd(d, b, D, B, is_, domain, result, there, back):
            return MeansProd(
                d, b, D, B, is_, lifted_meaning(n, low, d, D, domain), lambda m: lambda h: lifted_meaning(n, low, put_in(b, m), B(m)(h), result(m)(h)),
                lambda t: lambda h: Both(first_part(there(t)(h)), second_part(there(t)(h))),
                lambda t: lambda h: back(t)(Both(first_part(h), second_part(h))),
            )
        case MeansNum(is_, there, back):
            return MeansNum(is_, there, back)


def more_alike[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, a: Term, a1: Term, e: Alike[a, a1], h: grown(n, low, i, a),
) -> grown(n, low, i, a1):
    match same_number(i, n):
        case Yes(_):
            match h:
                case Pair(P, r):
                    return Pair(P, means_alike(n, low, a, a1, P, alike_turn(e), r))
        case No(_):
            return tower.alike(i)(a)(a1)(e)(h)


def more_grows[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, j: Nat, small: Small[i, j], less: Less[j, suc(n)], a: Term,
    h: grown(n, low, i, a),
) -> grown(n, low, j, a):
    match same_number(j, n):
        case Yes(_):
            return meant(n, low, tower, i, a, small_then(suc(i), suc(j), suc(n), cong(suc, small), less), h)
        case No(apart):
            return tower.grows(i)(j)(small)(less_apart(j, n, less, apart))(a)(low_from(n, low, i, a, lambda e: not_top(
                i, n, small_then(suc(i), suc(j), n, cong(suc, small), less_apart(j, n, less, apart)), e
            ), h))


def more_means[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, less: Less[i, suc(n)], a: Term, h: grown(n, low, i, a),
) -> Meant[suc(n), lambda k: lambda t: grown(n, low, k, t), a]:
    match meant(n, low, tower, i, a, less, h):
        case Pair(P, r):
            return Pair(P, lifted_meaning(n, low, a, P, r))


def more_halts[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, less: Less[i, suc(n)], a: Term, h: grown(n, low, i, a),
) -> Halts[a]:
    match meant(n, low, tower, i, a, less, h):
        case Pair(P, r):
            return means_halts(n, low, tower, a, P, r)


def stuck_meant[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], a: Term, h: Stuck[a]) -> Meant[n, low, a]:
    """A type that reduces to a neutral term is read as the terms that do."""
    match h:
        case Pair(k, Both(run, neutral)):
            return Pair(lambda t: stuck_terms(t), MeansNeutral(k, neutral, alike_reduct(a, run), lambda t: lambda x: x, lambda t: lambda x: x))


def more_stuck[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, less: Less[i, suc(n)], a: Term, h: Stuck[a],
) -> grown(n, low, i, a):
    match same_number(i, n):
        case Yes(_):
            return stuck_meant(n, low, a, h)
        case No(apart):
            return tower.stuck(i)(less_apart(i, n, less, apart))(a)(h)


def more_sort[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, j: Nat, less: Less[i, j], top: Less[j, suc(n)],
) -> grown(n, low, j, Sort(i)):
    match same_number(j, n):
        case Yes(e):
            return Pair(lambda t: low(i)(t), MeansSort(i, less_equal(i, j, n, less, e), alike_same(Sort(i)), lambda t: lambda h: h, lambda t: lambda h: h))
        case No(apart):
            return tower.sort(i)(j)(less)(less_apart(j, n, top, apart))


def into_meaning[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], d: Term, D: Fn[Term, Type[u + 1]], D0: Fn[Term, Type[u]],
    r: Means[suc(n), lambda k: lambda t: grown(n, low, k, t), d, D], r0: Means[n, low, d, D0], m: Term, h: D0(m),
) -> D(m):
    return same_meaning(
        suc(n), lambda k: lambda t: grown(n, low, k, t), d, d, lambda t: D0(t), D, alike_same(d), lifted_meaning(n, low, d, D0, r0), r, m, h
    )


def more_prod[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], i: Nat, j: Nat, less_i: Less[i, suc(n)], less_j: Less[j, suc(n)], d: Term, b: Term,
    D: Fn[Term, Type[u + 1]], hd: grown(n, low, i, d), r: Means[suc(n), lambda k: lambda t: grown(n, low, k, t), d, D],
    hb: Pi[Term, lambda m: Fn[D(m), grown(n, low, j, put_in(b, m))]],
) -> grown(n, low, larger(i, j), Prod(d, b)):
    match same_number(larger(i, j), n):
        case Yes(_):
            match meant(n, low, tower, i, d, less_i, hd):
                case Pair(D0, r0):
                    return Pair(
                        lambda t: And[Halts[t], Pi[Term, lambda m: Pi[D0(m), lambda h: meaning_of(
                            meant(n, low, tower, j, put_in(b, m), less_j, hb(m)(into_meaning(n, low, d, D, D0, r, r0, m, h)))
                        )(App(t, m))]]], MeansProd(
                            d, b, D0, lambda m: lambda h: meaning_of(
                                meant(n, low, tower, j, put_in(b, m), less_j, hb(m)(into_meaning(n, low, d, D, D0, r, r0, m, h)))
                            ), alike_same(Prod(d, b)), r0, lambda m: lambda h: means_it(
                                meant(n, low, tower, j, put_in(b, m), less_j, hb(m)(into_meaning(n, low, d, D, D0, r, r0, m, h)))
                            ), lambda t: lambda y: y, lambda t: lambda y: y,
                        )
                    )
        case No(apart):
            match tower.means(i)(less_apart(i, n, less_i, lambda e: apart(left_top(i, j, n, less_j, e))))(d)(
                low_from(n, low, i, d, lambda e: apart(left_top(i, j, n, less_j, e)), hd)
            ):
                case Pair(D0, r0):
                    return tower.prod(i)(j)(less_apart(i, n, less_i, lambda e: apart(left_top(i, j, n, less_j, e))))(
                        less_apart(j, n, less_j, lambda e: apart(right_top(i, j, n, less_i, e)))
                    )(d)(b)(D0)(low_from(n, low, i, d, lambda e: apart(left_top(i, j, n, less_j, e)), hd))(r0)(lambda m: lambda h: low_from(
                        n, low, j, put_in(b, m), lambda e: apart(right_top(i, j, n, less_i, e)), hb(m)(into_meaning(n, low, d, D, D0, r, r0, m, h))
                    ))


def more_num[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], less: Less[0, suc(n)]) -> grown(n, low, 0, Num()):
    match same_number(0, n):
        case Yes(_):
            return Pair(lambda t: Counts[t], MeansNum(alike_same(Num()), lambda t: lambda h: h, lambda t: lambda h: h))
        case No(apart):
            return tower.num(less_apart(0, n, less, apart))


def taller[u: Level](n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low]) -> Tower[suc(n), lambda i: lambda a: grown(n, low, i, a)]:
    return IsTower(
        lambda i: lambda a: lambda a1: lambda e: lambda h: more_alike(n, low, tower, i, a, a1, e, h),
        lambda i: lambda j: lambda small: lambda less: lambda a: lambda h: more_grows(n, low, tower, i, j, small, less, a, h),
        lambda i: lambda less: lambda a: lambda h: more_means(n, low, tower, i, less, a, h),
        lambda i: lambda less: lambda a: lambda h: more_halts(n, low, tower, i, less, a, h),
        lambda i: lambda less: lambda a: lambda h: more_stuck(n, low, tower, i, less, a, h),
        lambda i: lambda j: lambda less: lambda top: more_sort(n, low, tower, i, j, less, top),
        lambda i: lambda j: lambda less_i: lambda less_j: lambda d: lambda b: lambda D: lambda hd: lambda r: lambda hb: more_prod(
            n, low, tower, i, j, less_i, less_j, d, b, D, hd, r, hb
        ),
        lambda less: more_num(n, low, tower, less),
    )


def ground() -> Tower[0, lambda i: lambda a: holds_nothing(i, a)]:
    return IsTower(
        lambda i: lambda a: lambda a1: lambda e: lambda h: h, lambda i: lambda j: lambda small: lambda less: lambda a: lambda h: h,
        lambda i: lambda less: absurd(none_less(i, less)), lambda i: lambda less: absurd(none_less(i, less)),
        lambda i: lambda less: absurd(none_less(i, less)), lambda i: lambda j: lambda less: lambda top: absurd(none_less(j, top)),
        lambda i: lambda j: lambda less: absurd(none_less(i, less)),
        lambda less: absurd(none_less(0, less)),
    )


# -- the variables as themselves ---------------------------------------------


def up(k: Nat, x: Nat) -> Term:
    """Variable ``x`` seen from under ``k`` more binders."""
    match k:
        case 0:
            return Var(x)
        case _:
            return up(k - 1, suc(x))


def up_stuck(k: Nat, x: Nat) -> Stuck[up(k, x)]:
    match k:
        case 0:
            return stuck_var(x)
        case _:
            return up_stuck(k - 1, suc(x))


def up_shifted(k: Nat, a: Term, b: Term, e: Eq[a, shift(b)]) -> Eq[subst(lambda y: up(k, y), a), subst(lambda y: up(suc(k), y), b)]:
    match e:
        case Refl():
            return subst_rename(lambda y: up(k, y), suc, b)


def up_ids(t: Term) -> Eq[subst(lambda y: up(0, y), t), t]:
    return trans(subst_cong(lambda y: up(0, y), ids, lambda y: Refl(), t), subst_ids(t))


def ValidWithin[ctx: List[Term]](n: Nat, valid: Valid[ctx]) -> Type:
    """The context speaks of the first ``n`` universes only."""
    match valid:
        case Empty_():
            return Unit
        case More(i, outer, type_):
            return And[Within(n, Sort(i), type_), ValidWithin(n, outer)]


def filled_up[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], valid: Valid[ctx], ok: ValidWithin(n, valid), k: Nat, x: Nat, a: Term,
    at: At[ctx, x, a],
) -> Belongs[n, low, subst(lambda y: up(k, y), a), up(k, x)]:
    """Each variable of a context is a member of its type."""
    match ctx, valid, ok, x, at:
        case (Cons(b, rest), More(i, outer, type_), Both(ok1, ok2), 0, Here(e)):
            match in_universe(n, low, i, subst(lambda y: up(suc(k), y), b), belongs(
                n, low, tower, rest, b, Sort(i), type_, ok1, lambda y: up(suc(k), y),
                lambda y: lambda c: lambda at1: filled_up(n, low, tower, rest, outer, ok2, suc(k), y, c, at1)
            )):
                case Both(less, h):
                    match tower.means(i)(less)(subst(lambda y: up(suc(k), y), b))(h):
                        case Pair(P, r):
                            return belongs_equal(
                                n, low, subst(lambda y: up(k, y), a), subst(lambda y: up(suc(k), y), b), up(k, 0), up_shifted(k, a, b, e),
                                Pair(P, Both(r, neutral_in(n, low, tower, subst(lambda y: up(suc(k), y), b), P, r, up(k, 0), up_stuck(k, 0)))),
                            )
        case (Cons(b, rest), More(i, outer, type_), Both(ok1, ok2), _, There(below, at1, e)):
            return belongs_equal(
                n, low, subst(lambda y: up(k, y), a), subst(lambda y: up(suc(k), y), below), up(k, x), up_shifted(k, a, below, e),
                filled_up(n, low, tower, rest, outer, ok2, suc(k), x - 1, below, at1),
            )


# -- every typed term halts --------------------------------------------------


def typed_halts[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, a: Term, valid: Valid[ctx], fine: ValidWithin(n, valid),
    d: Typed[ctx, t, a], ok: Within(n, a, d),
) -> And[Halts[t], Halts[a]]:
    """A typed term and its type reduce to normal terms."""
    match belongs(
        n, low, tower, ctx, t, a, d, ok, lambda y: up(0, y), lambda x: lambda c: lambda at: filled_up(n, low, tower, ctx, valid, fine, 0, x, c, at)
    ):
        case Pair(P, Both(r, h)):
            return Both(
                halts_equal(subst(lambda y: up(0, y), t), t, up_ids(t), member_halts(
                    n, low, tower, subst(lambda y: up(0, y), a), P, r, subst(lambda y: up(0, y), t), h
                )),
                halts_equal(subst(lambda y: up(0, y), a), a, up_ids(a), means_halts(n, low, tower, subst(lambda y: up(0, y), a), P, r)),
            )


def valid_more[ctx: List[Term]](n: Nat, m: Nat, small: Small[n, m], valid: Valid[ctx], ok: ValidWithin(n, valid)) -> ValidWithin(m, valid):
    match valid, ok:
        case (Empty_(), _):
            return Tt()
        case (More(i, outer, type_), Both(ok1, ok2)):
            return Both(within_more(n, m, small, Sort(i), type_, ok1), valid_more(n, m, small, outer, ok2))


def valid_height[ctx: List[Term]](valid: Valid[ctx]) -> Nat:
    """How many universes the context speaks of."""
    match valid:
        case Empty_():
            return 0
        case More(i, outer, type_):
            return larger(height(Sort(i), type_), valid_height(outer))


def valid_within_height[ctx: List[Term]](valid: Valid[ctx]) -> ValidWithin(valid_height(valid), valid):
    match valid:
        case Empty_():
            return Tt()
        case More(i, outer, type_):
            return Both(
                within_more(
                    height(Sort(i), type_), larger(height(Sort(i), type_), valid_height(outer)), small_left(height(Sort(i), type_), valid_height(outer)),
                    Sort(i), type_, within_height(Sort(i), type_),
                ),
                valid_more(
                    valid_height(outer), larger(height(Sort(i), type_), valid_height(outer)),
                    small_right(height(Sort(i), type_), valid_height(outer)), outer, valid_within_height(outer),
                ),
            )


def halts_so_high[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: List[Term], t: Term, a: Term, valid: Valid[ctx], d: Typed[ctx, t, a],
    small: Small[larger(valid_height(valid), height(a, d)), n],
) -> And[Halts[t], Halts[a]]:
    """A tower gives a normal form to every typed term that is not higher than it."""
    return typed_halts(
        n, low, tower, ctx, t, a, valid, valid_more(valid_height(valid), n, small_then(
            valid_height(valid), larger(valid_height(valid), height(a, d)), n, small_left(valid_height(valid), height(a, d)), small
        ), valid, valid_within_height(valid)), d, within_more(height(a, d), n, small_then(
            height(a, d), larger(valid_height(valid), height(a, d)), n, small_right(valid_height(valid), height(a, d)), small
        ), a, d, within_height(a, d)),
    )
