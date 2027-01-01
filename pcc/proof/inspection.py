"""Host driver for the checked, typed inspection program.

The host supplies finite universe towers at the heights requested by
the proofs. The checked functions select the next request and compute
the answer and its two bounds. No retry or guessed positivity limit.
"""
from __future__ import annotations

from pcc.proof.prelude import Cons, Just, Nil, Nothing
from pcc.proof.rules_extraction import register, replay
from pcc.proof.rules_mutual import prepare
from pcc.proof.rules_normal import ground, taller
from pcc.proof.rules_schedule import Ask, Done
from pcc.proof.rules_typed_group import advance, limits, needed


def solve(plan):
    """Interpret a finite request tree. The low predicate is erased on the host."""
    towers = [ground()]
    while isinstance(plan, Ask):
        height = needed(plan)
        while len(towers) <= height:
            towers.append(taller(len(towers) - 1, None, towers[-1]))
        plan = advance(plan, None, towers[height])
    if not isinstance(plan, Done):
        raise TypeError("expected a typed inspection plan")
    return plan.value


def inspect_formed(previous, state, group, typed):
    """Return a Stable witness with depth, fuel, value and a sufficiency proof."""
    return solve(limits(previous, state, group, typed))


def inspect_raw(formation_fuel, previous, group):
    """Prepare raw declarations newest first. Only formation takes a search limit.

    Nothing means a missing approved prefix or failed formation. A
    negative structural decision is preserved inside Just(budget).
    """
    pending = []
    cursor = previous
    while isinstance(cursor, Cons):
        pending.append(cursor.head)
        cursor = cursor.tail
    if not isinstance(cursor, Nil):
        raise TypeError("expected a list of earlier groups")
    history = Nil()
    state = replay(0, 0, history).value
    for earlier in reversed(pending):
        typed = prepare(formation_fuel, state.ctx, state.valid, earlier)
        if isinstance(typed, Nothing):
            return Nothing()
        b = inspect_formed(history, state, earlier, typed.value)
        accepted = register(history, earlier, b.value)
        if isinstance(accepted, Nothing):
            return Nothing()
        history = Cons(earlier, history)
        state = accepted.value
    typed = prepare(formation_fuel, state.ctx, state.valid, group)
    if isinstance(typed, Nothing):
        return Nothing()
    return Just(inspect_formed(previous, state, group, typed.value))
