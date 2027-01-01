"""Decide the exact result condition on a normalizing constructor result.

Equality of normal forms fixes both the bare head and the entire list
of arguments, even for a different candidate reduction or telescope.
"""
from __future__ import annotations

from pcc.proof.prelude import (
    And, Both, Empty, Cons, Dec, Eq, Nil, No, Tt, Pair, Refl, Yes, cong, decided, subst, sym, trans,
)
from pcc.proof.rules_mutual import Constructor, Header, Result, Returns, owner
from pcc.proof.rules_normal import Halts
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_declaration import apply
from pcc.proof.rules_record_equal import width
from pcc.proof.rules_record_occurrence import append
from pcc.proof.rules_spine import (
    Bare, NormalArgs, Opened, Uniform, conversion, matched, matches, parameter, split, unique,
)
from pcc.proof.rules_strict import all_true, each, every
from pcc.proof.rules_syntax import same_term
from pcc.proof.rules_terms import App, Term
from pcc.proof.runtime import Bool, Fn, Nat, Pi, impossible
from pcc.proof.terminate import same_number


def unpack(t: Term, xs: Terms) -> And[Term, Terms]:
    match t:
        case App(f, arg):
            return unpack(f, Cons(arg, xs))
        case _:
            return Both(t, xs)


def peeling(t: Term, xs: Terms, tail: Terms) -> Eq[
    unpack(apply(t, xs), tail), unpack(t, append(xs, tail))
]:
    match xs:
        case Nil():
            return Refl()
        case Cons(a, rest):
            return peeling(App(t, a), rest, tail)


def empty_tail(xs: Terms) -> Eq[append(xs, Nil()), xs]:
    match xs:
        case Nil():
            return Refl()
        case Cons(a, rest):
            return cong(lambda ys: Cons(a, ys), empty_tail(rest))


def recover(t: Term, xs: Terms, bare: Bare(t)) -> Eq[unpack(apply(t, xs), Nil()), Both(t, xs)]:
    match t:
        case App(_, _):
            return impossible(bare)
        case _:
            return trans(peeling(t, xs, Nil()), cong(lambda ys: Both(t, ys), empty_tail(xs)))


def parts(p: Nat, c: Constructor, h: Header, r: Result[p, c, h], root: Term, xs: Terms, bare: Bare(root),
          k: Halts[c.result], eq: Eq[apply(root, xs), k.witness]) -> Eq[Both(owner(p, c), r.args), Both(root, xs)]:
    match r, k:
        case (Returns(t, args, path, normal, e, _, _, _), Pair(y, Both(run, nf))):
            same = unique(c.result, y, t, run, nf, path, normal)
            spine = trans(e, trans(same, sym(eq)))
            return trans(sym(recover(owner(p, c), args, Tt())), trans(
                cong(lambda z: unpack(z, Nil()), spine), recover(root, xs, bare)
            ))


def contradiction(e: Eq[False, True]) -> Empty:
    return impossible(e)


def uniform(p: Nat, j: Nat, xs: Terms, nf: NormalArgs(xs)) -> Dec[Uniform[p, j, xs]]:
    check: Fn[Nat, Bool] = lambda i: matches(xs, nf, i, parameter(p, j, i))
    return decided(
        every(p, check),
        lambda ok: Yes(lambda i: lambda lt: conversion(xs, nf, i, parameter(p, j, i), each(p, check, ok)(i)(lt))),
        lambda no: No(lambda u: contradiction(trans(sym(no), all_true(p, check, lambda i: lambda lt:
            matched(xs, nf, i, parameter(p, j, i), u(i)(lt)))))),
    )


def function(pair: And[Term, Terms]) -> Term:
    return pair.left


def arguments(pair: And[Term, Terms]) -> Terms:
    return pair.right


def classify(p: Nat, c: Constructor, h: Header, k: Halts[c.result]) -> Dec[Result[p, c, h]]:
    match k:
        case Pair(y, Both(run, nf)):
            match split(y, nf):
                case Opened(root, xs, bare, _, normal, eq):
                    same: Pi[Result[p, c, h], lambda r: Eq[Both(owner(p, c), r.args), Both(root, xs)]] = lambda r: parts(
                        p, c, h, r, root, xs, bare, k, eq
                    )
                    match same_term(owner(p, c), root):
                        case No(no_head):
                            return No(lambda r: no_head(cong(function, same(r))))
                        case Yes(head):
                            match same_number(p + width(h.indices), width(xs)):
                                case No(no_size):
                                    return No(lambda r: no_size(trans(r.arity, cong(lambda z: width(arguments(z)), same(r)))))
                                case Yes(size):
                                    j = width(c.fields)
                                    match uniform(p, j, xs, normal):
                                        case No(no_params):
                                            return No(lambda r: no_params(subst(
                                                lambda ys: Uniform[p, j, ys], cong(arguments, same(r)), r.parameters
                                            )))
                                        case Yes(params):
                                            return Yes(Returns(
                                                y, xs, run, nf, trans(cong(lambda f: apply(f, xs), head), eq), normal, size, params
                                            ))
