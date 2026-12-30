"""An already selected binary method can use its caller's operand roots.

Dispatch has chosen an ordered list of attempts, including any reflected
operation. Each attempt contains the selected method, its operands in call
order and whether the binder would prepend the receiver. A call observes
both occurrences even when they are aliases. Only a decline reaches another
candidate. Error and return identities belong to the observation.

This models private packing after descriptor selection. The borrowed vector
ABI keeps the sources alive and returns a new owner or an error. Publication
and cleanup are shared with the original path.
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, nat_eq_true
from pcc.proof.lists import append, same, same_true
from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Data, Fn, Nat, rewrite


class Attempt(Data):
    pass


@dataclass(frozen=True)
class Selected(Attempt):
    method: Nat
    receiver: Nat
    other: Nat
    binds: Bool
    extra: list[Nat]


class Answer(Data):
    pass


@dataclass(frozen=True)
class Declined(Answer):
    pass


@dataclass(frozen=True)
class Returned(Answer):
    value: Nat


@dataclass(frozen=True)
class Failed(Answer):
    error: Nat


def packed(binds: Bool, receiver: Nat, other: Nat, extra: list[Nat]) -> list[Nat]:
    args = [other, *extra]
    if binds:
        return append([receiver], args)
    return args


def words(order: list[Nat], receiver: Nat, other: Nat) -> list[Nat]:
    match order:
        case []:
            return []
        case [i, *tail]:
            item = receiver if i == 0 else other
            return [item, *words(tail, receiver, other)]


def inputs(order: list[Nat], binds: Bool, receiver: Nat, other: Nat, extra: list[Nat]) -> list[Nat]:
    match binds, extra:
        case (True, []):
            return words(order, receiver, other)
        case (_, _):
            return packed(binds, receiver, other, extra)


def accepts(order: list[Nat]) -> Bool:
    return same(order, [0, 1])


def original(attempts: list[Attempt]) -> list[tuple[Nat, list[Nat]]]:
    match attempts:
        case []:
            return []
        case [Selected(fn, receiver, other, binds, extra), *rest]:
            return [(fn, packed(binds, receiver, other, extra)), *original(rest)]


def using_slots(order: list[Nat], attempts: list[Attempt]) -> list[tuple[Nat, list[Nat]]]:
    match attempts:
        case []:
            return []
        case [Selected(fn, receiver, other, binds, extra), *rest]:
            return [(fn, inputs(order, binds, receiver, other, extra)), *using_slots(order, rest)]


def trace(attempts: list[tuple[Nat, list[Nat]]],
          call: Fn[Nat, list[Nat], Answer]) -> list[tuple[Nat, Answer]]:
    match attempts:
        case []:
            return []
        case [(fn, args), *rest]:
            answer = call(fn)(args)
            match answer:
                case Declined():
                    return [(fn, answer), *trace(rest, call)]
                case _:
                    return [(fn, answer)]


def same_inputs(order: list[Nat], binds: Bool, receiver: Nat, other: Nat, extra: list[Nat],
                ok: Eq[accepts(order), True]) -> Eq[
    inputs(order, binds, receiver, other, extra), packed(binds, receiver, other, extra)
]:
    match binds, extra:
        case (True, []):
            return rewrite(same_true(order, [0, 1], ok), Refl())
        case (True, [_, *_]):
            return Refl()
        case (False, _):
            return Refl()


def same_order(order: list[Nat], attempts: list[Attempt],
               ok: Eq[accepts(order), True]) -> Eq[using_slots(order, attempts), original(attempts)]:
    match attempts:
        case []:
            return Refl()
        case [Selected(fn, receiver, other, binds, extra), *rest]:
            agreed = same_inputs(order, binds, receiver, other, extra, ok)
            return rewrite(agreed, rewrite(same_order(order, rest, ok), Refl()))


def same_attempts(order: list[Nat], attempts: list[Attempt], call: Fn[Nat, list[Nat], Answer],
                  ok: Eq[accepts(order), True]) -> Eq[
    trace(using_slots(order, attempts), call), trace(original(attempts), call)
]:
    return cong(lambda plan: trace(plan, call), same_order(order, attempts, ok))


# A list concatenation or set union with an exact right operand. The guard
# runs after both operands. A miss (0) leaves the entire protocol, including
# reflected dispatch, to the original operator. A hit (1) has selected the
# immutable inherited method and its already initialized payload. In both
# cases invoke may observe operand identity, mutate state or raise.
def accepts_container(op: Nat, chosen: Nat, order: list[Nat]) -> Bool:
    return chosen == op and accepts(order)


def bound_container(op: Nat, selected: Bool, receiver: Nat, other: Nat,
                    storage: Fn[Nat, Nat], invoke: Fn[Nat, list[Nat], Answer]) -> Answer:
    if selected:
        match packed(True, receiver, other, []):
            case [owner, argument]:
                return invoke(1)([op, storage(owner), argument])
            case _:
                return Declined()
    return invoke(0)([op, receiver, other])


def guarded_container(chosen: Nat, selected: Bool, operands: list[Nat],
                      storage: Fn[Nat, Nat], invoke: Fn[Nat, list[Nat], Answer]) -> Answer:
    match operands:
        case [left, right]:
            if selected:
                return invoke(1)([chosen, storage(left), right])
            return invoke(0)([chosen, left, right])
        case _:
            return Declined()


def same_container(op: Nat, chosen: Nat, order: list[Nat], selected: Bool, left: Nat, right: Nat,
                   storage: Fn[Nat, Nat], invoke: Fn[Nat, list[Nat], Answer],
                   ok: Eq[accepts_container(op, chosen, order), True]) -> Eq[
    guarded_container(chosen, selected, words(order, left, right), storage, invoke),
    bound_container(op, selected, left, right, storage, invoke)
]:
    operator = nat_eq_true(chosen, op, band_left(chosen == op, accepts(order), ok))
    positions = same_true(order, [0, 1], band_right(chosen == op, accepts(order), ok))
    match selected:
        case True:
            return rewrite(operator, rewrite(positions, Refl()))
        case False:
            return rewrite(operator, rewrite(positions, Refl()))
