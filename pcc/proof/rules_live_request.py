"""Consume a certified live quotation in either inspection tree.

Both moves are strict descents in the existing accessibility proofs.
Inspection uses the reported normal form itself. Formation keeps the
inferred principal type and replaces the term normalization.
"""
from __future__ import annotations

from pcc.proof.prelude import Dec, Pair, Refl, Yes
from pcc.proof.rules_machine import Read, initial, read
from pcc.proof.rules_machine_certificate import Report, reading, verify
from pcc.proof.rules_machine_quote import Image
from pcc.proof.rules_normal import Halts
from pcc.proof.rules_plan_progress import Next
from pcc.proof.rules_raw_formation import Next as RawNext, Request, Search
from pcc.proof.rules_raw_query import IllTyped, Inferred, Reply
from pcc.proof.rules_record import Terms
from pcc.proof.rules_schedule import Ask, Plan
from pcc.proof.rules_terms import Term
from pcc.proof.rules_typing import Typed, Valid, typed_pars
from pcc.proof.runtime import Fn, Nat, Type


def check_raw(ctx: Terms, v: Valid[ctx], t: Term, r: Reply[ctx, t], d: Nat, q: Image) -> Dec[Report[ctx, t, d, q]]:
    return verify(ctx, t, d, q, read(ctx, v, t, initial(d, t), r))


def check_typed(
    ctx: Terms, v: Valid[ctx], t: Term, a: Term, dt: Typed[ctx, t, a], h: Halts[t], d: Nat, q: Image,
) -> Dec[Report[ctx, t, d, q]]:
    return verify(ctx, t, d, q, Yes(Read(a, dt, h, typed_pars(ctx, t, a, v, dt, h.proof.left))))


def replace(ctx: Terms, t: Term, r: Reply[ctx, t], d: Nat, q: Image, ok: Report[ctx, t, d, q]) -> Reply[ctx, t]:
    match r:
        case IllTyped(none):
            return IllTyped(none)
        case Inferred(a, dt, least, _, ha):
            return Inferred(a, dt, least, reading(ctx, t, d, q, ok).halted, ha)


def step_raw[P: Type](
    ctx: Terms, t: Term, more: Fn[Reply[ctx, t], Search[P]], r: Reply[ctx, t], d: Nat, q: Image, ok: Report[ctx, t, d, q],
) -> Search[P]:
    return more(replace(ctx, t, r, d, q, ok))


def raw_descent[P: Type](
    ctx: Terms, v: Valid[ctx], t: Term, more: Fn[Reply[ctx, t], Search[P]], r: Reply[ctx, t],
    d: Nat, q: Image, ok: Report[ctx, t, d, q],
) -> RawNext(step_raw(ctx, t, more, r, d, q, ok), Request(ctx, v, t, more)):
    return Pair(replace(ctx, t, r, d, q, ok), Refl())


def step[A: Type](
    ctx: Terms, t: Term, more: Fn[Halts[t], Plan[A]], d: Nat, q: Image, ok: Report[ctx, t, d, q],
) -> Plan[A]:
    return more(reading(ctx, t, d, q, ok).halted)


def descent[A: Type](
    ctx: Terms, t: Term, a: Term, v: Valid[ctx], dt: Typed[ctx, t, a], more: Fn[Halts[t], Plan[A]],
    d: Nat, q: Image, ok: Report[ctx, t, d, q],
) -> Next(step(ctx, t, more, d, q, ok), Ask(ctx, t, a, v, dt, more)):
    return Pair(reading(ctx, t, d, q, ok).halted, Refl())
