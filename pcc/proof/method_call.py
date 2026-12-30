"""A method that is found and entered by one call runs as after two.

``receiver.name(args)`` finds the method, evaluates the arguments and calls.
``py_call_method_at_1`` and its neighbours get the arguments before they look
for the method. ``same_arguments``: where each is a constant or a private local
that is bound, the two orders read the same values, whatever the lookup does
with everything else. ``same_steps``: the method is held, run with the same
words and let go of, by one call as by two: where the site does not have the
method, or its function has more to do than to take the words, the one call is
the two (``pcc_call_method_by_words``).

The answer is a word: an object, NULL when the call raised, or 2 when the
lookup did. The compiled code looks at the word without its second bit.
``no_object_fails`` and ``no_number_fails``: that is not 0 for an object, whose
address is a multiple of 16, nor for a tagged number, which is odd.
``both_failures``: it is 0 for the two others.

That no function but its own changes a private local, and that the lookup
leaves a pending exception exactly where it gives no method, are premises.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, band, cong, decided
from pcc.proof.runtime import Bool, Data, Nat, linear, rewrite


class Operand(Data):
    pass


@dataclass(frozen=True)
class Constant(Operand):
    value: Nat


@dataclass(frozen=True)
class Local(Operand):
    place: Nat


class World(Data):
    pass


@dataclass(frozen=True)
class State(World):
    """The private locals of the caller, and all that somebody else can change."""

    locals: list[Nat]
    others: Nat


def at(place: Nat, words: list[Nat]) -> Nat:
    match words:
        case []:
            return 0
        case [first, *rest]:
            match place:
                case 0:
                    return first
                case _:
                    return at(place - 1, rest)


def own(state: World) -> list[Nat]:
    match state:
        case State(locals, _):
            return locals


def value(operand: Operand, state: World) -> Nat:
    match operand:
        case Constant(known):
            return known
        case Local(place):
            return at(place, own(state))


def values(operands: list[Operand], state: World) -> list[Nat]:
    match operands:
        case []:
            return []
        case [first, *rest]:
            return [value(first, state), *values(rest, state)]


def looked_up(state: World, others: Nat) -> World:
    """After a lookup, which may run a ``__getattr__`` or a property."""
    return State(own(state), others)


def same_arguments(operands: list[Operand], state: World, others: Nat) -> Eq[
    values(operands, state), values(operands, looked_up(state, others))
]:
    match operands:
        case []:
            return Refl()
        case [Constant(known), *rest]:
            return cong(lambda after: [known, *after], same_arguments(rest, state, others))
        case [Local(place), *rest]:
            return cong(lambda after: [at(place, own(state)), *after], same_arguments(rest, state, others))


class Step(Data):
    pass


@dataclass(frozen=True)
class Hold(Step):
    method: Nat


@dataclass(frozen=True)
class Enter(Step):
    """The vector body gets the captures of the method, the receiver and the arguments."""

    method: Nat
    words: list[Nat]


@dataclass(frozen=True)
class Bind(Step):
    """The binder of the general call gets them."""

    method: Nat
    words: list[Nat]


@dataclass(frozen=True)
class LetGo(Step):
    method: Nat


def called(plain: Bool, method: Nat, words: list[Nat]) -> Step:
    """py_func_try_vector_call_method_roots, or what follows where it declines."""
    if plain:
        return Enter(method, words)
    return Bind(method, words)


def by_two(plain: Bool, method: Nat, words: list[Nat]) -> list[Step]:
    return [Hold(method), called(plain, method, words), LetGo(method)]


def by_one(knows: Bool, plain: Bool, method: Nat, words: list[Nat]) -> list[Step]:
    if band(knows, plain):
        return [Hold(method), Enter(method, words), LetGo(method)]
    return by_two(plain, method, words)


def same_steps(knows: Bool, plain: Bool, method: Nat, words: list[Nat]) -> Eq[
    by_one(knows, plain, method, words), by_two(plain, method, words)
]:
    return decided(knows,
        lambda known: decided(plain,
            lambda yes: rewrite(known, rewrite(yes, Refl())),
            lambda no: rewrite(known, rewrite(no, Refl()))),
        lambda unknown: rewrite(unknown, Refl()))


def looked_at(fours: Nat, second: Nat, first: Nat) -> Nat:
    """The word ``4 * fours + 2 * second + first`` without its second bit."""
    return 4 * fours + first


def no_object_fails(sixteens: Nat, fours: Nat, address: Eq[fours, 4 * (sixteens + 1)]) -> Eq[1 <= looked_at(fours, 0, 0), True]:
    return linear(address)


def no_number_fails(fours: Nat, second: Nat) -> Eq[1 <= looked_at(fours, second, 1), True]:
    return linear()


def both_failures(second: Nat) -> Eq[looked_at(0, second, 0), 0]:
    return linear()
