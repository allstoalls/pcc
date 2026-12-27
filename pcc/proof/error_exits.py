"""Registers that a block's error edges leave through hold what is read there.

A block of the typed x86-64 route is a run of instructions, some of them
followed by a conditional way out to an error block
(``self_backend_x86_mir.X86MIRExit``). ``before`` is the walk that
``allocate_x86_mir`` makes over such a block from its end: what is live before
an instruction or a way out, given what is live after it. ``Apart`` is what the
colouring establishes from it: an instruction writes no register, neither its
result's nor one that a call may change, that holds another value live after it.

``carried`` runs the block twice, once on the values themselves and once on the
registers they were coloured to, and shows that the two runs agree on every
value live at the point they reached. ``leaves_alike`` and ``carried_out`` read
that at a way out: both runs take it or both pass it, and all that the error
block needs is still in its register.

``self_backend_x86_mir`` keeps its sets as integers and finds the needs of each
block as a fixed point; tests/python/test_x86_mir_error_exits.py compares both
with ``before``.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.lists import mapped
from pcc.proof.prelude import And, Both, Eq, Refl, Unit, cong, cong2
from pcc.proof.runtime import Bool, Data, Fn, Nat, Pi, Type


class Step(Data):
    """One machine record of a block."""


@dataclass(frozen=True)
class Define(Step):
    """``value`` becomes what ``compute`` makes of ``reads``; a register that
    ``changes`` selects holds what ``rest`` says afterwards."""

    value: Nat
    reads: list[Nat]
    compute: Fn[list[Nat], Nat]
    changes: Fn[Nat, Bool]
    rest: Fn[Nat, Nat]


@dataclass(frozen=True)
class Leave(Step):
    """The way out to a block with these needs, if ``condition`` is not 0."""

    needs: Fn[Nat, Bool]
    condition: Nat


def among(reads: list[Nat], v: Nat) -> Bool:
    match reads:
        case []:
            return False
        case [r, *others]:
            return r == v or among(others, v)


def before(steps: list[Step], out: Fn[Nat, Bool], v: Nat) -> Bool:
    match steps:
        case []:
            return out(v)
        case [Define(value, reads, _, _, _), *later]:
            return among(reads, v) or (not value == v and before(later, out, v))
        case [Leave(needs, condition), *later]:
            return condition == v or (needs(v) or before(later, out, v))


def written(value: Nat, x: Nat, values: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    return lambda v: x if value == v else values(v)


def after(values: Fn[Nat, Nat], steps: list[Step]) -> Fn[Nat, Nat]:
    """The values once the steps are run and no way out was taken."""
    match steps:
        case []:
            return values
        case [Define(value, reads, compute, _, _), *later]:
            return after(written(value, compute(mapped(reads, values)), values), later)
        case [Leave(_, _), *later]:
            return after(values, later)


def held(colour: Fn[Nat, Nat], registers: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    return lambda v: registers(colour(v))


def changed(registers: Fn[Nat, Nat], changes: Fn[Nat, Bool], rest: Fn[Nat, Nat]) -> Fn[Nat, Nat]:
    return lambda r: rest(r) if changes(r) else registers(r)


def in_registers(colour: Fn[Nat, Nat], registers: Fn[Nat, Nat], steps: list[Step]) -> Fn[Nat, Nat]:
    """The registers once the coloured steps are run."""
    match steps:
        case []:
            return registers
        case [Define(value, reads, compute, changes, rest), *later]:
            return in_registers(colour, written(
                colour(value), compute(mapped(reads, held(colour, registers))), changed(registers, changes, rest),
            ), later)
        case [Leave(_, _), *later]:
            return in_registers(colour, registers, later)


def Agree(live: Fn[Nat, Bool], colour: Fn[Nat, Nat], values: Fn[Nat, Nat], registers: Fn[Nat, Nat]) -> Type:
    return Pi[Nat, lambda v: Fn[Eq[live(v), True], Eq[values(v), registers(colour(v))]]]


def Spares(live: Fn[Nat, Bool], colour: Fn[Nat, Nat], value: Nat, changes: Fn[Nat, Bool]) -> Type:
    return Pi[Nat, lambda v: Fn[Eq[live(v), True], Eq[value == v, False], And[
        Eq[colour(value) == colour(v), False], Eq[changes(colour(v)), False]
    ]]]


def Apart(steps: list[Step], out: Fn[Nat, Bool], colour: Fn[Nat, Nat]) -> Type:
    match steps:
        case []:
            return Unit
        case [Define(value, _, _, changes, _), *later]:
            return And[Spares(lambda v: before(later, out, v), colour, value, changes), Apart(later, out, colour)]
        case [Leave(_, _), *later]:
            return Apart(later, out, colour)


def or_left(a: Bool, b: Bool, yes: Eq[a, True]) -> Eq[a or b, True]:
    match yes:
        case Refl():
            return Refl()


def or_right(a: Bool, b: Bool, yes: Eq[b, True]) -> Eq[a or b, True]:
    match a:
        case True:
            return Refl()
        case False:
            return yes


def widened(a: Bool, b: Bool, c: Bool, yes: Eq[b or c, True]) -> Eq[(a or b) or c, True]:
    match a:
        case True:
            return Refl()
        case False:
            return yes


def read_alike(
    reads: list[Nat], live: Fn[Nat, Bool], colour: Fn[Nat, Nat], values: Fn[Nat, Nat], registers: Fn[Nat, Nat],
    same: Agree(lambda v: among(reads, v) or live(v), colour, values, registers),
) -> Eq[mapped(reads, values), mapped(reads, held(colour, registers))]:
    match reads:
        case []:
            return Refl()
        case [r, *others]:
            return cong2(
                lambda head: lambda tail: [head, *tail],
                same(r)(or_left(r == r or among(others, r), live(r), or_left(r == r, among(others, r), nat_eq_refl(r)))),
                read_alike(others, live, colour, values, registers, lambda v: lambda yes: same(v)(
                    widened(r == v, among(others, v), live(v), yes))),
            )


def kept(
    same_value: Bool, same_register: Bool, change: Bool, x: Nat, y: Nat, old: Nat, new: Nat, held_now: Nat,
    alike: Eq[x, y], itself: Fn[Eq[same_value, True], Eq[same_register, True]],
    spared: Fn[Eq[same_value, False], And[Eq[same_register, False], Eq[change, False]]],
    before_it: Fn[Eq[same_value, False], Eq[old, held_now]],
) -> Eq[x if same_value else old, y if same_register else (new if change else held_now)]:
    """One value after one instruction: the result in its register, or another
    value in a register that the instruction left alone."""
    match same_value:
        case True:
            match itself(Refl()):
                case Refl():
                    return alike
        case False:
            match spared(Refl()):
                case Both(Refl(), Refl()):
                    return before_it(Refl())


def same_colour(colour: Fn[Nat, Nat], a: Nat, b: Nat, e: Eq[a == b, True]) -> Eq[colour(a) == colour(b), True]:
    match nat_eq_true(a, b, e):
        case Refl():
            return nat_eq_refl(colour(a))


def passes(same_value: Bool, live: Bool, no: Eq[same_value, False], yes: Eq[live, True]) -> Eq[not same_value and live, True]:
    match no:
        case Refl():
            return yes


def carried(
    steps: list[Step], later: list[Step], out: Fn[Nat, Bool], colour: Fn[Nat, Nat],
    values: Fn[Nat, Nat], registers: Fn[Nat, Nat], apart: Apart(steps + later, out, colour),
    same: Agree(lambda v: before(steps + later, out, v), colour, values, registers),
) -> Agree(lambda v: before(later, out, v), colour, after(values, steps), in_registers(colour, registers, steps)):
    """Whatever the rest of the block or a way out of it reads is in its register."""
    match steps:
        case []:
            return same
        case [Define(value, reads, compute, changes, rest), *others]:
            match apart:
                case Both(spares, further):
                    return carried(
                        others, later, out, colour,
                        written(value, compute(mapped(reads, values)), values),
                        written(colour(value), compute(mapped(reads, held(colour, registers))),
                                changed(registers, changes, rest)),
                        further,
                        lambda v: lambda yes: kept(
                            value == v, colour(value) == colour(v), changes(colour(v)),
                            compute(mapped(reads, values)), compute(mapped(reads, held(colour, registers))),
                            values(v), rest(colour(v)), registers(colour(v)),
                            cong(compute, read_alike(
                                reads, lambda u: not value == u and before(others + later, out, u),
                                colour, values, registers, same)),
                            lambda e: same_colour(colour, value, v, e),
                            lambda no: spares(v)(yes)(no),
                            lambda no: same(v)(or_right(
                                among(reads, v), not value == v and before(others + later, out, v),
                                passes(value == v, before(others + later, out, v), no, yes))),
                        ),
                    )
        case [Leave(needs, condition), *others]:
            return carried(
                others, later, out, colour, values, registers, apart,
                lambda v: lambda yes: same(v)(or_right(
                    condition == v, needs(v) or before(others + later, out, v),
                    or_right(needs(v), before(others + later, out, v), yes))),
            )


def leaves_alike(
    steps: list[Step], needs: Fn[Nat, Bool], condition: Nat, later: list[Step], out: Fn[Nat, Bool], colour: Fn[Nat, Nat],
    values: Fn[Nat, Nat], registers: Fn[Nat, Nat], apart: Apart(steps + [Leave(needs, condition), *later], out, colour),
    same: Agree(lambda v: before(steps + [Leave(needs, condition), *later], out, v), colour, values, registers),
) -> Eq[after(values, steps)(condition), in_registers(colour, registers, steps)(colour(condition))]:
    """The branch reads from the register what the condition is."""
    return carried(steps, [Leave(needs, condition), *later], out, colour, values, registers, apart, same)(condition)(
        or_left(condition == condition, needs(condition) or before(later, out, condition), nat_eq_refl(condition)))


def carried_out(
    steps: list[Step], needs: Fn[Nat, Bool], condition: Nat, later: list[Step], out: Fn[Nat, Bool], colour: Fn[Nat, Nat],
    values: Fn[Nat, Nat], registers: Fn[Nat, Nat], apart: Apart(steps + [Leave(needs, condition), *later], out, colour),
    same: Agree(lambda v: before(steps + [Leave(needs, condition), *later], out, v), colour, values, registers),
) -> Agree(needs, colour, after(values, steps), in_registers(colour, registers, steps)):
    """The error block finds every value it needs."""
    return lambda v: lambda yes: carried(
        steps, [Leave(needs, condition), *later], out, colour, values, registers, apart, same,
    )(v)(or_right(condition == v, needs(v) or before(later, out, v), or_left(needs(v), before(later, out, v), yes)))
