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


def solve(plan, *, live=None):
    """Interpret a finite typed inspection tree."""
    towers = [ground()]
    while isinstance(plan, Ask):
        tower = tower_at(towers, needed(plan))
        if live is None:
            plan = advance(plan, None, tower)
        else:
            from pcc.proof.live_inspection import typed_step

            plan = typed_step(live, plan, tower)
    if not isinstance(plan, Done):
        raise TypeError("expected a typed inspection plan")
    return plan.value


def decide_formation(ctx, valid, group, *, live=None):
    """Decide Typed for a raw group in a valid context, retaining refutations."""
    p = raw.formation(ctx, valid, group)
    towers = [ground()]
    while isinstance(p, raw.Request):
        tower = tower_at(towers, raw.needed(p))
        if live is None:
            p = raw.advance(p, None, tower)
        else:
            from pcc.proof.live_inspection import raw_step

            p = raw_step(live, p, tower)
    if not isinstance(p, raw.Finished):
        raise TypeError("expected a formation decision")
    return p.decision


def inspect_formed(previous, state, group, typed, *, live=None):
    """Return a Stable witness with depth, fuel, value and a sufficiency proof."""
    return solve(limits(previous, state, group, typed), live=live)


def inspect_raw(formation_fuel, previous, group):
    """Prepare raw declarations newest first. Only formation takes a search limit.

    Nothing means a missing approved prefix or failed formation. A
    negative structural decision is preserved inside Just(budget).
    """
    return _inspect(previous, group, lambda ctx, v, g: prepare(formation_fuel, ctx, v, g))


def inspect_auto(previous, group, *, live=None):
    """Inspect raw groups without search limits, with the newest previous group first.

    Nothing means an unapproved prefix or a refuted formation. A negative
    positivity decision for the submitted group is returned inside Just.
    Pass a kernel as live to check and consume its readbacks. Signature
    slots are open variables during formation, including pending families.
    An incorrect observation raises live_inspection.Disagreement.
    """
    def formed(ctx, valid, g):
        match decide_formation(ctx, valid, g, live=live):
            case Yes(proof):
                return Just(proof)
            case No(_):
                return Nothing()
        raise TypeError("expected a formation decision")

    return _inspect(previous, group, formed, live=live)


def _inspect(previous, group, form, *, live=None):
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
        b = inspect_formed(history, state, earlier, typed.value, live=live)
        accepted = register(history, earlier, b.value)
        if isinstance(accepted, Nothing):
            return Nothing()
        history = Cons(earlier, history)
        state = accepted.value
    typed = form(state.ctx, state.valid, group)
    if isinstance(typed, Nothing):
        return Nothing()
    return Just(inspect_formed(previous, state, group, typed.value, live=live))
