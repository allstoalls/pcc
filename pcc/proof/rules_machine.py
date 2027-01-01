"""Checked evaluation of the shared core with a captured environment.

Expose the results of primitive calls as terms with suspended bodies.
The environment lists the most recent slot at zero. A closure opens by
appending an argument. For readback under a binder, shift its environment
and append the new level. Forcing finishes the remaining work using the
normalization theorem for the inferred type.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import (
    Both, Dec, Eq, Exists, No, Pair, Yes, cong, subst as transport, sym, trans,
)
from pcc.proof.rules_consistent import give, give_body
from pcc.proof.rules_decide_total import bound
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_locations import address, closure, enter, quote, roundtrip
from pcc.proof.rules_normal import (
    Halts, Tower, pars_app_left, pars_lam_left, pars_normal, pars_prod_left,
)
from pcc.proof.rules_raw_query import IllTyped, Inferred, Reply, query
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import conversion
from pcc.proof.rules_reduction import (
    Go, ParBeta, ParRecSucc, ParRecZero, Pars, Stay, par_same, pars_arg, pars_rec_motive, pars_rec_number,
    pars_rec_step, pars_rec_zero, pars_succ, pars_then,
)
from pcc.proof.rules_spine import unique
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Sort, Subst, Succ, Term, Var, Zero, exts, ids, put_in, shift, subst, subst_ids,
)
from pcc.proof.rules_typing import Typed, Valid, typed_pars
from pcc.proof.runtime import Data, Fn, Level, Nat, Type, suc


type Value[t: Term] = Exists[Term, lambda u: Pars[t, u]]


def lookup(d: Nat, s: Subst, i: Nat) -> Value[s(i)]:
    j = quote(d, address(d, i))
    return Pair(s(j), transport(lambda t: Pars[s(i), t], sym(cong(s, roundtrip(d, i))), Stay()))


def fresh_body(s: Subst, b: Term) -> Term:
    return closure(lambda i: shift(s(i)), b, Var(0))


def captured(s: Subst, b: Term) -> Eq[fresh_body(s, b), subst(lambda i: exts(s, i), b)]:
    return enter(s, b)


def push(f: Term, a: Term) -> Value[App(f, a)]:
    match f:
        case Lam(_, b):
            return Pair(put_in(b, a), Go(ParBeta(par_same(b), par_same(a)), Stay()))
        case _:
            return Pair(App(f, a), Stay())


def apply(f: Term, a: Term, fn: Value[f], arg: Value[a]) -> Value[App(f, a)]:
    match fn, arg:
        case (Pair(g, rf), Pair(x, ra)):
            match push(g, x):
                case Pair(y, step):
                    return Pair(y, pars_then(pars_app_left(a, rf), pars_then(pars_arg(g, ra), step)))


def unfold(p: Term, z: Term, s: Term, n: Term) -> Value[Rec(p, z, s, n)]:
    match n:
        case Zero():
            return Pair(z, Go(ParRecZero(par_same(z)), Stay()))
        case Succ(m):
            return Pair(App(App(s, m), Rec(p, z, s, m)), Go(ParRecSucc(
                par_same(p), par_same(z), par_same(s), par_same(m)
            ), Stay()))
        case _:
            return Pair(Rec(p, z, s, n), Stay())


def recursion(p: Term, z: Term, s: Term, n: Term, vp: Value[p], vz: Value[z], vs: Value[s], vn: Value[n]) -> Value[
    Rec(p, z, s, n)
]:
    match vp, vz, vs, vn:
        case (Pair(q, rp), Pair(w, rz), Pair(t, rs), Pair(m, rn)):
            match unfold(q, w, t, m):
                case Pair(k, step):
                    return Pair(k, pars_then(pars_rec_motive(z, s, n, rp), pars_then(
                        pars_rec_zero(q, s, n, rz), pars_then(pars_rec_step(q, w, n, rs),
                                                            pars_then(pars_rec_number(q, w, t, rn), step))
                    )))


def evaluate(d: Nat, s: Subst, t: Term) -> Value[subst(s, t)]:
    match t:
        case Var(i):
            return lookup(d, s, i)
        case Sort(i):
            return Pair(Sort(i), Stay())
        case Num():
            return Pair(Num(), Stay())
        case Zero():
            return Pair(Zero(), Stay())
        case Succ(m):
            match evaluate(d, s, m):
                case Pair(n, path):
                    return Pair(Succ(n), pars_succ(path))
        case App(f, a):
            return apply(subst(s, f), subst(s, a), evaluate(d, s, f), evaluate(d, s, a))
        case Lam(a, b):
            match evaluate(d, s, a):
                case Pair(x, path):
                    return Pair(Lam(x, fresh_body(s, b)), transport(
                        lambda k: Pars[subst(s, Lam(a, b)), Lam(x, k)], sym(captured(s, b)),
                        pars_lam_left(subst(lambda i: exts(s, i), b), path),
                    ))
        case Prod(a, b):
            match evaluate(d, s, a):
                case Pair(x, path):
                    return Pair(Prod(x, fresh_body(s, b)), transport(
                        lambda k: Pars[subst(s, Prod(a, b)), Prod(x, k)], sym(captured(s, b)),
                        pars_prod_left(subst(lambda i: exts(s, i), b), path),
                    ))
        case Rec(p, z, step, n):
            return recursion(
                subst(s, p), subst(s, z), subst(s, step), subst(s, n),
                evaluate(d, s, p), evaluate(d, s, z), evaluate(d, s, step), evaluate(d, s, n),
            )


def initial(d: Nat, t: Term) -> Value[t]:
    return transport(lambda u: Value[u], subst_ids(t), evaluate(d, ids, t))


def finish(t: Term, v: Value[t], h: Halts[t]) -> Halts[v.witness]:
    match v, h:
        case (Pair(u, step), Pair(k, Both(path, nf))):
            return Pair(k, Both(pars_normal(t, u, k, nf, path, step), nf))


def force(t: Term, v: Value[t], h: Halts[t]) -> Halts[t]:
    match finish(t, v, h):
        case Pair(k, Both(rest, nf)):
            return Pair(k, Both(pars_then(v.proof, rest), nf))


def deterministic(t: Term, x: Halts[t], y: Halts[t]) -> Eq[x.witness, y.witness]:
    return unique(t, y.witness, x.witness, y.proof.left, y.proof.right, x.proof.left, x.proof.right)


def forced(t: Term, v: Value[t], h: Halts[t]) -> Eq[force(t, v, h).witness, h.witness]:
    return deterministic(t, force(t, v, h), h)


def apply_closure(d: Nat, s: Subst, b: Term, a: Term) -> Value[put_in(fresh_body(s, b), a)]:
    """Run the saved body in the extended environment."""
    e = trans(cong(lambda k: put_in(k, a), captured(s, b)), give_body(s, a, b))
    return transport(lambda k: Value[k], sym(e), evaluate(d, lambda i: give(s, a, i), b))


def open_at(d: Nat, s: Subst, b: Term) -> Value[subst(lambda i: exts(s, i), b)]:
    return transport(lambda k: Value[k], captured(s, b),
                     evaluate(suc(d), lambda i: give(lambda j: shift(s(j)), Var(0), i), b))


class Reading[ctx: Terms, t: Term](Data):
    pass


@dataclass(frozen=True)
class Read[ctx: Terms, t: Term](Reading[ctx, t]):
    type_: Term
    source: Typed[ctx, t, type_]
    halted: Halts[t]
    typed: Typed[ctx, halted.witness, type_]


def read(ctx: Terms, v: Valid[ctx], t: Term, value: Value[t], r: Reply[ctx, t]) -> Dec[Reading[ctx, t]]:
    match r:
        case IllTyped(none):
            return No(lambda x: none(x.type_)(x.source))
        case Inferred(a, dt, _, h, _):
            k = force(t, value, h)
            return Yes(Read(a, dt, k, typed_pars(ctx, t, a, v, dt, k.proof.left)))


def execute[u: Level](
    ctx: Terms, v: Valid[ctx], d: Nat, t: Term, low: Fn[Nat, Term, Type[u]], tower: Tower[bound(v, t), low],
) -> Dec[Reading[ctx, t]]:
    return read(ctx, v, t, initial(d, t), query(ctx, v, t, low, tower))


def convert(ctx: Terms, t: Term, u: Term, x: Reading[ctx, t], y: Reading[ctx, u]) -> Dec[Ext[t, u]]:
    return conversion(t, u, x.halted, y.halted)


def in_env[u: Level](
    ctx: Terms, v: Valid[ctx], d: Nat, s: Subst, t: Term,
    low: Fn[Nat, Term, Type[u]], tower: Tower[bound(v, subst(s, t)), low],
) -> Dec[Reading[ctx, subst(s, t)]]:
    return read(ctx, v, subst(s, t), evaluate(d, s, t), query(ctx, v, subst(s, t), low, tower))


def applied[u: Level](
    ctx: Terms, v: Valid[ctx], d: Nat, s: Subst, b: Term, a: Term, low: Fn[Nat, Term, Type[u]],
    tower: Tower[bound(v, put_in(fresh_body(s, b), a)), low],
) -> Dec[Reading[ctx, put_in(fresh_body(s, b), a)]]:
    t = put_in(fresh_body(s, b), a)
    return read(ctx, v, t, apply_closure(d, s, b, a), query(ctx, v, t, low, tower))


def opened[u: Level](
    ctx: Terms, v: Valid[ctx], d: Nat, s: Subst, b: Term, low: Fn[Nat, Term, Type[u]],
    tower: Tower[bound(v, subst(lambda i: exts(s, i), b)), low],
) -> Dec[Reading[ctx, subst(lambda i: exts(s, i), b)]]:
    t = subst(lambda i: exts(s, i), b)
    return read(ctx, v, t, open_at(d, s, b), query(ctx, v, t, low, tower))
