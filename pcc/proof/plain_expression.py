"""Spans and token order of the single-operation parser (reference 6.7).

The lexical guards supply two complete nonempty ASCII tokens, a separator
containing the operator with surrounding horizontal whitespace, and an
ignored trailing gap. The general parser places nodes by advancing past
each token. The direct construction instead indexes the source prefixes.
Represent the AST constructors and the consumer of their spans by an
arbitrary observer. The trailing gap must affect neither operand.
"""
from __future__ import annotations

from pcc.proof.lists import append, length, length_append
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Fn, Nat, rewrite


def direct(left: list[Nat], gap: list[Nat], right: list[Nat], trailing: list[Nat],
           op: Nat, observe: Fn[list[Nat], Nat, list[Nat], list[Nat], Nat]) -> Nat:
    prefix = append(left, gap)
    end = length(append(prefix, right))
    return observe(left)(op)(right)([0, length(left), length(prefix), end, 0, end])


def same_nodes(left: list[Nat], gap: list[Nat], right: list[Nat], trailing: list[Nat],
               op: Nat, observe: Fn[list[Nat], Nat, list[Nat], list[Nat], Nat]) -> Eq[
    direct(left, gap, right, trailing, op, observe),
    observe(left)(op)(right)([0, length(left), length(left) + length(gap),
                              length(left) + length(gap) + length(right), 0,
                              length(left) + length(gap) + length(right)])
]:
    return rewrite(length_append(append(left, gap), right),
                   rewrite(length_append(left, gap), Refl()))
