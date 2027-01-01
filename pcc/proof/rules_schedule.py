"""Finite typed normalization requests and stable execution budgets.

An inspection is a strictly positive tree. Answers may select different
subtrees. Each question carries a typing derivation and hence a finite
universe height at which the existing normalization theorem answers it.
The bounded evaluator uses the executable reduction search instead.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import (
    Eq, Just, Maybe, Nothing, Refl, cong, sym, trans,
)
from pcc.proof.rules_consistent import height
from pcc.proof.rules_fits import Small, larger, one_less, small_left, small_right
from pcc.proof.rules_normal import Halts, Tower, first_part, halts_so_high, valid_height
from pcc.proof.rules_record import Terms
from pcc.proof.rules_record_decide import left_low, right_low
from pcc.proof.rules_run_total import Stops, sufficient
from pcc.proof.rules_spine import run
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Typed, Valid
from pcc.proof.runtime import Data, Fn, Level, Nat, Pi, Type, impossible, suc


class Plan[A: Type](Data):
    pass


@dataclass(frozen=True)
class Done[A: Type](Plan[A]):
    value: A


@dataclass(frozen=True)
class Ask[A: Type](Plan[A]):
    ctx: Terms
    term: Term
    type_: Term
    valid: Valid[ctx]
    typed: Typed[ctx, term, type_]
    more: Fn[Halts[term], Plan[A]]


def bind[A: Type, B: Type](p: Plan[A], k: Fn[A, Plan[B]]) -> Plan[B]:
    match p:
        case Done(x):
            return k(x)
        case Ask(ctx, t, a, v, d, rest):
            return Ask(ctx, t, a, v, d, lambda h: bind(rest(h), k))


def request_height(ctx: Terms, t: Term, a: Term, v: Valid[ctx], d: Typed[ctx, t, a]) -> Nat:
    return larger(valid_height(v), height(a, d))


def answer[u: Level](
    n: Nat, low: Fn[Nat, Term, Type[u]], tower: Tower[n, low], ctx: Terms, t: Term, a: Term, v: Valid[ctx], d: Typed[ctx, t, a],
    ok: Small[request_height(ctx, t, a, v, d), n],
) -> Halts[t]:
    return first_part(halts_so_high(n, low, tower, ctx, t, a, v, d, ok))


def resume[A: Type, B: Type](input_: Maybe[A], k: Fn[A, Maybe[B]]) -> Maybe[B]:
    match input_:
        case Nothing():
            return Nothing()
        case Just(h):
            return k(h)


def execute[A: Type](depth: Nat, fuel: Nat, p: Plan[A]) -> Maybe[A]:
    match p:
        case Done(x):
            return Just(x)
        case Ask(ctx, t, a, v, d, rest):
            match depth:
                case 0:
                    return Nothing()
                case _:
                    return resume(run(fuel, t), lambda h: execute(depth - 1, fuel, rest(h)))


class Budget[A: Type, p: Plan[A]](Data):
    pass


@dataclass(frozen=True)
class Stable[A: Type, p: Plan[A]](Budget[A, p]):
    depth: Nat
    fuel: Nat
    value: A
    enough: Pi[Nat, lambda n: Pi[Nat, lambda m: Fn[
        Small[depth, n], Small[fuel, m], Eq[execute(n, m, p), Just(value)]
    ]]]


def advance[A: Type](
    ctx: Terms, t: Term, a: Term, v: Valid[ctx], d: Typed[ctx, t, a], rest: Fn[Halts[t], Plan[A]],
    k: Nat, first: Stops[k, t], tail: Budget[A, rest(first.witness)], depth: Nat, fuel: Nat,
    deep: Small[suc(tail.depth), depth], ok: Small[larger(k, tail.fuel), fuel],
) -> Eq[execute(depth, fuel, Ask(ctx, t, a, v, d, rest)), Just(tail.value)]:
    match depth:
        case 0:
            return impossible(deep)
        case _:
            ready = first.proof(fuel)(left_low(k, tail.fuel, fuel, ok))
            return trans(
                cong(lambda x: resume(x, lambda h: execute(depth - 1, fuel, rest(h))), ready),
                tail.enough(depth - 1)(fuel)(one_less(larger(tail.depth, depth - 1), depth - 1, deep))(
                    right_low(k, tail.fuel, fuel, ok)),
            )


def extend[A: Type](
    ctx: Terms, t: Term, a: Term, v: Valid[ctx], d: Typed[ctx, t, a], rest: Fn[Halts[t], Plan[A]],
    k: Nat, first: Stops[k, t], tail: Budget[A, rest(first.witness)],
) -> Budget[A, Ask(ctx, t, a, v, d, rest)]:
    return Stable(suc(tail.depth), larger(k, tail.fuel), tail.value,
                  lambda depth: lambda fuel: lambda deep: lambda ok: advance(
                      ctx, t, a, v, d, rest, k, first, tail, depth, fuel, deep, ok))


def bounds[A: Type](p: Plan[A]) -> Plan[Budget[A, p]]:
    """Compute the maximum reduction cost on the path the bounded reader follows."""
    match p:
        case Done(x):
            return Done(Stable(0, 0, x, lambda n: lambda m: lambda i: lambda j: Refl()))
        case Ask(ctx, t, a, v, d, rest):
            return Ask(ctx, t, a, v, d, lambda h: bind(
                bounds(rest(sufficient(t, h).proof.witness)), lambda tail: Done(extend(
                    ctx, t, a, v, d, rest, sufficient(t, h).witness, sufficient(t, h).proof, tail
                )),
            ))


def inject[A: Type, x: A, y: A](e: Eq[Just(x), Just(y)]) -> Eq[x, y]:
    match e:
        case Refl():
            return Refl()


def agreement[A: Type](p: Plan[A], left: Budget[A, p], right: Budget[A, p]) -> Eq[left.value, right.value]:
    n = larger(left.depth, right.depth)
    m = larger(left.fuel, right.fuel)
    x = left.enough(n)(m)(small_left(left.depth, right.depth))(small_left(left.fuel, right.fuel))
    y = right.enough(n)(m)(small_right(left.depth, right.depth))(small_right(left.fuel, right.fuel))
    return inject(trans(sym(x), y))
