"""The unchanged freshness and in-use facts for logical memory.

These prove that the logical suffix from next is Gone, and that an
existing readable word is in an earlier block. No marking, allocation
success or physical address identity is asserted by these facts.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.memory import Cell, Gone, Memory, is_gone
from pcc.proof.prelude import Empty, Eq, Inl, Inr, absurd, cong
from pcc.proof.runtime import Fn, Nat, Pi, Type, linear


def Fresh(m: Memory) -> Type:
    """No storage from the next block on."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[m.next <= b, True], Eq[m.heap(b)(o), Gone()]]]]


def not_free(n: Nat, b: Nat, e: Eq[b < n, False]) -> Eq[n <= b, True]:
    return linear(e)


def gone_there(c: Cell, some: Eq[is_gone(c), False], e: Eq[c, Gone()]) -> Empty:
    return true_is_false(is_gone(c), cong(lambda c: is_gone(c), e), some)


def in_use(m: Memory, fresh: Fresh(m), b: Nat, o: Nat, some: Eq[is_gone(m.heap(b)(o)), False]) -> Eq[b < m.next, True]:
    match look(b < m.next):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(gone_there(m.heap(b)(o), some, fresh(b)(o)(not_free(m.next, b, no))))
