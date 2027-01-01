"""Host driver for the checked formation and inspection programs.

The host supplies finite universe towers at the heights requested by
the proofs. The checked functions select the next request and compute
the answer and its two bounds. No retry or guessed positivity limit.
"""
from __future__ import annotations

from pcc.proof import rules_raw_formation as raw
from pcc.proof.prelude import Cons, Just, Nil, No, Nothing, Yes
from pcc.proof.rules_extraction import Loaded, Start, register
from pcc.proof.rules_mutual import prepare
from pcc.proof.rules_normal import ground, taller
from pcc.proof.rules_schedule import Ask, Done
from pcc.proof.rules_typed_group import advance, limits, needed
from pcc.proof.rules_typing import Empty_


def tower_at(towers, height):
    """Materialize exactly the requested height with the low predicate erased."""
    while len(towers) <= height:
        towers.append(taller(len(towers) - 1, None, towers[-1]))
    return towers[height]


def solve(plan):
    """Interpret a finite typed inspection tree."""
    towers = [ground()]
    while isinstance(plan, Ask):
        plan = advance(plan, None, tower_at(towers, needed(plan)))
    if not isinstance(plan, Done):
        raise TypeError("expected a typed inspection plan")
    return plan.value


def decide_formation(ctx, valid, group):
    """Decide Typed for a raw group in a valid context, retaining refutations."""
    p = raw.formation(ctx, valid, group)
    towers = [ground()]
    while isinstance(p, raw.Request):
        p = raw.advance(p, None, tower_at(towers, raw.needed(p)))
    if not isinstance(p, raw.Finished):
        raise TypeError("expected a formation decision")
    return p.decision


def inspect_formed(previous, state, group, typed):
    """Return a Stable witness with depth, fuel, value and a sufficiency proof."""
    return solve(limits(previous, state, group, typed))


def inspect_raw(formation_fuel, previous, group):
    """Prepare raw declarations newest first. Only formation takes a search limit.

    Nothing means a missing approved prefix or failed formation. A
    negative structural decision is preserved inside Just(budget).
    """
    return _inspect(previous, group, lambda ctx, v, g: prepare(formation_fuel, ctx, v, g))


def inspect_auto(previous, group):
    """Inspect raw groups without search limits, with the newest previous group first.

    Nothing means an unapproved prefix or a refuted formation. A negative
    positivity decision for the submitted group is returned inside Just.
    """
    def formed(ctx, valid, g):
        match decide_formation(ctx, valid, g):
            case Yes(proof):
                return Just(proof)
            case No(_):
                return Nothing()
        raise TypeError("expected a formation decision")

    return _inspect(previous, group, formed)


def _inspect(previous, group, form):
    pending = []
    cursor = previous
    while isinstance(cursor, Cons):
        pending.append(cursor.head)
        cursor = cursor.tail
    if not isinstance(cursor, Nil):
        raise TypeError("expected a list of earlier groups")
    history = Nil()
    state = Loaded(Nil(), Nil(), Empty_(), Start())
    for earlier in reversed(pending):
        typed = form(state.ctx, state.valid, earlier)
        if isinstance(typed, Nothing):
            return Nothing()
        b = inspect_formed(history, state, earlier, typed.value)
        accepted = register(history, earlier, b.value)
        if isinstance(accepted, Nothing):
            return Nothing()
        history = Cons(earlier, history)
        state = accepted.value
    typed = form(state.ctx, state.valid, group)
    if isinstance(typed, Nothing):
        return Nothing()
    return Just(inspect_formed(previous, state, group, typed.value))
