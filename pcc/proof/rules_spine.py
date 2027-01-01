"""Read a normalized application, retaining its reduction and argument order.

A search limit can prevent a reading. No unfinished reduct can become
a reported head. The rightmost application contributes the last argument.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both, Cons, Empty, Eq, Just, Maybe, Nil, Nothing, Pair, Refl, Tt, Unit, monus
from pcc.proof.rules_erasure import Ext
from pcc.proof.rules_normal import (
    Halts, NeApp, NeRec, NeVar, Neutral, NfLam, NfNeutral, NfNum, NfProd, NfSort, NfSucc, NfZero,
    Normal, normal_pars, pars_normal,
)
from pcc.proof.rules_record import Terms, item
from pcc.proof.rules_record_decide import positive, proof, yes
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import Free, free, occurrence, unmentioned
from pcc.proof.rules_reduction import Go, Pars, Stay, develop, par_same, triangle
from pcc.proof.rules_short_normal import ext_decided
from pcc.proof.rules_strict import Member, Strict, View
from pcc.proof.rules_terms import App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type, impossible


def stuck(t: Term, found: Maybe[Normal[t]]) -> Maybe[Neutral[t]]:
    match found:
        case Just(NfNeutral(ne)):
            return Just(ne)
        case _:
            return Nothing()


def product(a: Term, b: Term, left: Maybe[Normal[a]], right: Maybe[Normal[b]]) -> Maybe[Normal[Prod(a, b)]]:
    match left, right:
        case (Just(x), Just(y)):
            return Just(NfProd(x, y))
        case _:
            return Nothing()


def abstraction(a: Term, b: Term, left: Maybe[Normal[a]], right: Maybe[Normal[b]]) -> Maybe[Normal[Lam(a, b)]]:
    match left, right:
        case (Just(x), Just(y)):
            return Just(NfLam(x, y))
        case _:
            return Nothing()


def application(f: Term, a: Term, fn: Maybe[Normal[f]], arg: Maybe[Normal[a]]) -> Maybe[Normal[App(f, a)]]:
    match stuck(f, fn), arg:
        case (Just(x), Just(y)):
            return Just(NfNeutral(NeApp(x, y)))
        case _:
            return Nothing()


def successor(n: Term, before: Maybe[Normal[n]]) -> Maybe[Normal[Succ(n)]]:
    match before:
        case Just(h):
            return Just(NfSucc(h))
        case Nothing():
            return Nothing()


def recursion(
    p: Term, z: Term, s: Term, n: Term, a: Maybe[Normal[p]], b: Maybe[Normal[z]], c: Maybe[Normal[s]], d: Maybe[Normal[n]],
) -> Maybe[Normal[Rec(p, z, s, n)]]:
    match a, b, c, stuck(n, d):
        case (Just(hp), Just(hz), Just(hs), Just(hn)):
            return Just(NfNeutral(NeRec(hp, hz, hs, hn)))
        case _:
            return Nothing()


def normal(t: Term) -> Maybe[Normal[t]]:
    match t:
        case Var(_):
            return Just(NfNeutral(NeVar()))
        case Sort(_):
            return Just(NfSort())
        case Prod(a, b):
            return product(a, b, normal(a), normal(b))
        case Lam(a, b):
            return abstraction(a, b, normal(a), normal(b))
        case App(f, a):
            return application(f, a, normal(f), normal(a))
        case Num():
            return Just(NfNum())
        case Zero():
            return Just(NfZero())
        case Succ(n):
            return successor(n, normal(n))
        case Rec(p, z, s, n):
            return recursion(p, z, s, n, normal(p), normal(z), normal(s), normal(n))


def progress(t: Term, result: Maybe[Halts[develop(t)]]) -> Maybe[Halts[t]]:
    match result:
        case Nothing():
            return Nothing()
        case Just(Pair(k, Both(path, done))):
            return Just(Pair(k, Both(Go(triangle(t, par_same(t)), path), done)))


def stop(t: Term, seen: Maybe[Normal[t]], more: Fn[Unit, Maybe[Halts[t]]]) -> Maybe[Halts[t]]:
    match seen:
        case Just(h):
            return Just(Pair(t, Both(Stay(), h)))
        case Nothing():
            return more(Tt())


def run(fuel: Nat, t: Term) -> Maybe[Halts[t]]:
    match fuel:
        case 0:
            return stop(t, normal(t), lambda u: Nothing())
        case _:
            return stop(t, normal(t), lambda u: progress(t, run(fuel - 1, develop(t))))


def unique(t: Term, k: Term, b: Term, r: Pars[t, k], n: Normal[k], s: Pars[t, b], m: Normal[b]) -> Eq[b, k]:
    return normal_pars(k, n, pars_normal(t, k, b, m, s, r))


def Bare(t: Term) -> Type:
    match t:
        case App(_, _):
            return Empty
        case _:
            return Unit


def NormalArgs(xs: Terms) -> Type:
    match xs:
        case Nil():
            return Unit
        case Cons(x, more):
            return And[Normal[x], NormalArgs(more)]


class Spine[t: Term](Data):
    """The head is not an application. Reapplying the arguments recovers t."""


@dataclass(frozen=True)
class Opened[t: Term](Spine[t]):
    root: Term
    args: Terms
    bare: Bare(root)
    head: Normal[root]
    normals: NormalArgs(args)
    rebuild: Eq[apply(root, args), t]


def collect(t: Term, xs: Terms, nf: Normal[t], done: NormalArgs(xs)) -> Spine[apply(t, xs)]:
    match t:
        case App(f, a):
            match nf:
                case NfNeutral(NeApp(fn, arg)):
                    return collect(f, Cons(a, xs), NfNeutral(fn), Both(arg, done))
        case _:
            return Opened(t, xs, Tt(), nf, done, Refl())


def split(t: Term, nf: Normal[t]) -> Spine[t]:
    return collect(t, Nil(), nf, Tt())


def Same(a: Maybe[Term], slot: Nat) -> Type:
    match a:
        case Nothing():
            return Empty
        case Just(t):
            return Ext[t, Var(slot)]


def matches(xs: Terms, nf: NormalArgs(xs), i: Nat, slot: Nat) -> Bool:
    match xs:
        case Nil():
            return False
        case Cons(t, rest):
            match nf, i:
                case (Both(h, _), 0):
                    return yes(ext_decided(t, Var(slot), h, NfNeutral(NeVar())))
                case (Both(_, tail), _):
                    return matches(rest, tail, i - 1, slot)


def conversion(xs: Terms, nf: NormalArgs(xs), i: Nat, slot: Nat, ok: Eq[matches(xs, nf, i, slot), True]) -> Same(item(xs, i), slot):
    match xs:
        case Nil():
            return impossible(ok)
        case Cons(t, rest):
            match nf, i:
                case (Both(h, _), 0):
                    return proof(ext_decided(t, Var(slot), h, NfNeutral(NeVar())), ok)
                case (Both(_, tail), _):
                    return conversion(rest, tail, i - 1, slot, ok)


def matched(xs: Terms, nf: NormalArgs(xs), i: Nat, slot: Nat, h: Same(item(xs, i), slot)) -> Eq[matches(xs, nf, i, slot), True]:
    match xs:
        case Nil():
            return impossible(h)
        case Cons(t, rest):
            match nf, i:
                case (Both(k, _), 0):
                    return positive(ext_decided(t, Var(slot), k, NfNeutral(NeVar())), h)
                case (Both(_, tail), _):
                    return matched(rest, tail, i - 1, slot, h)


def parameter(p: Nat, j: Nat, i: Nat) -> Nat:
    """Parameter i in declaration order under j newer binders."""
    return j + monus(p, i + 1)


def member(p: Nat, k: Nat, j: Nat, target: Nat, xs: Terms, nf: NormalArgs(xs)) -> View:
    return Member(p, k, width(xs), lambda i: matches(xs, nf, i, parameter(p, j, i)),
                  lambda i: occurrence(target, item(xs, p + i)))


type Uniform[p: Nat, j: Nat, xs: Terms] = Pi[Nat, lambda i: Fn[
    Eq[i < p, True], Same(item(xs, i), parameter(p, j, i))
]]
type Clean[p: Nat, k: Nat, target: Nat, xs: Terms] = Pi[Nat, lambda i: Fn[
    Eq[i < k, True], Free(target, item(xs, p + i))
]]
type Reference[p: Nat, k: Nat, j: Nat, target: Nat, xs: Terms] = And[
    And[Eq[p + k, width(xs)], Clean[p, k, target, xs]], Uniform[p, j, xs]
]


def reference(
    p: Nat, k: Nat, j: Nat, target: Nat, xs: Terms, nf: NormalArgs(xs), ok: Strict(member(p, k, j, target, xs, nf)),
) -> Reference[p, k, j, target, xs]:
    match ok:
        case Both(Both(size, clean), params):
            return Both(Both(size, lambda i: lambda lt: free(target, item(xs, p + i), clean(i)(lt))),
                        lambda i: lambda lt: conversion(xs, nf, i, parameter(p, j, i), params(i)(lt)))


def allowed(
    p: Nat, k: Nat, j: Nat, target: Nat, xs: Terms, nf: NormalArgs(xs), h: Reference[p, k, j, target, xs],
) -> Strict(member(p, k, j, target, xs, nf)):
    match h:
        case Both(Both(size, clean), params):
            return Both(Both(size, lambda i: lambda lt: unmentioned(target, item(xs, p + i), clean(i)(lt))),
                        lambda i: lambda lt: matched(xs, nf, i, parameter(p, j, i), params(i)(lt)))
