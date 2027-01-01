"""A method that is found and entered by one call runs as after two.

``receiver.name(args)`` finds the method, evaluates the arguments and calls.
``py_call_method_at_1`` and its neighbours get the arguments before they look
for the method. ``same_arguments``: where each is a constant or a private local
that is bound, the two orders read the same values, whatever the lookup does
with everything else. ``same_steps``: the method is held, run with the same
words and let go of, by one call as by two: where the site does not have the
method, or its function has more to do than to take the words, the one call is
the two (``pcc_call_method_by_words``). ``same_words``: the function in a
classmethod gets the class first and the one in a staticmethod nothing, as from
the bound method that two calls make. ``same_frame``: a function whose last
formals have plain defaults gets the arguments and then the defaults of the
others, as from the binder.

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

from pcc.proof.prelude import Eq, Refl, band, cong, decided, sym
from pcc.proof.runtime import Bool, Data, Nat, impossible, linear, rewrite


def never(one: list[Nat], other: list[Nat], wrong: Eq[1 <= 0, True]) -> Eq[one, other]:
    return impossible(wrong)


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


class Found(Data):
    """What the class has, where the instance has nothing of the name."""


@dataclass(frozen=True)
class OfInstances(Found):
    """A function."""


@dataclass(frozen=True)
class OfClass(Found):
    """A classmethod."""


@dataclass(frozen=True)
class OfNobody(Found):
    """A staticmethod."""


class Loaded(Data):
    """What ``py_obj_load_method_at`` gives."""


@dataclass(frozen=True)
class WithReceiver(Loaded):
    """A function, and ``out_self``."""

    receiver: Nat


@dataclass(frozen=True)
class BoundTo(Loaded):
    """A bound method, and NULL in ``out_self``."""

    receiver: Nat


@dataclass(frozen=True)
class Alone(Loaded):
    """A function, and NULL in ``out_self``."""


def loaded(found: Found, instance: Nat, cls: Nat) -> Loaded:
    match found:
        case OfInstances():
            return WithReceiver(instance)
        case OfClass():
            return BoundTo(cls)
        case OfNobody():
            return Alone()


def words_by_two(found: Found, instance: Nat, cls: Nat, given: list[Nat]) -> list[Nat]:
    """A call of a bound method puts what it is bound to first."""
    match loaded(found, instance, cls):
        case WithReceiver(receiver):
            return [receiver, *given]
        case BoundTo(receiver):
            return [receiver, *given]
        case Alone():
            return given


def words_by_one(found: Found, instance: Nat, cls: Nat, given: list[Nat]) -> list[Nat]:
    """``_call_method_otherwise`` writes the class over the instance, or takes the frame from the next word on."""
    match found:
        case OfInstances():
            return [instance, *given]
        case OfClass():
            return [cls, *given]
        case OfNobody():
            return given


def same_words(found: Found, instance: Nat, cls: Nat, given: list[Nat]) -> Eq[
    words_by_one(found, instance, cls, given), words_by_two(found, instance, cls, given)
]:
    match found:
        case OfInstances():
            return Refl()
        case OfClass():
            return Refl()
        case OfNobody():
            return Refl()


def count(words: list[Nat]) -> Nat:
    match words:
        case []:
            return 0
        case [_, *rest]:
            return 1 + count(rest)


def bound(given: list[Nat], defaults: list[Nat]) -> list[Nat]:
    """The binder: each formal gets its argument, or its default. ``defaults`` has a word for each formal."""
    match given, defaults:
        case (_, []):
            return []
        case ([], [first, *rest]):
            return [first, *bound([], rest)]
        case ([word, *more], [_, *rest]):
            return [word, *bound(more, rest)]


def after(given: list[Nat], defaults: list[Nat]) -> list[Nat]:
    """Those of the formals without an argument, which ``_vector_plain_defaults`` writes."""
    match given, defaults:
        case ([], _):
            return defaults
        case ([_, *_], []):
            return []
        case ([_, *more], [_, *rest]):
            return after(more, rest)


def joined(given: list[Nat], rest: list[Nat]) -> list[Nat]:
    match given:
        case []:
            return rest
        case [word, *more]:
            return [word, *joined(more, rest)]


def framed(given: list[Nat], defaults: list[Nat]) -> list[Nat]:
    """``_call_with_defaults``."""
    return joined(given, after(given, defaults))


def all_defaults(defaults: list[Nat]) -> Eq[bound([], defaults), defaults]:
    match defaults:
        case []:
            return Refl()
        case [first, *rest]:
            return cong(lambda tail: [first, *tail], all_defaults(rest))


def same_frame(given: list[Nat], defaults: list[Nat], fits: Eq[count(given) <= count(defaults), True]) -> Eq[
    framed(given, defaults), bound(given, defaults)
]:
    match given, defaults:
        case ([], _):
            return sym(all_defaults(defaults))
        case ([word, *more], []):
            return never(framed([word, *more], []), bound([word, *more], []), linear(fits))
        case ([word, *more], [first, *rest]):
            return cong(lambda tail: [word, *tail], same_frame(more, rest, linear(fits)))


def looked_at(fours: Nat, second: Nat, first: Nat) -> Nat:
    """The word ``4 * fours + 2 * second + first`` without its second bit."""
    return 4 * fours + first


def no_object_fails(sixteens: Nat, fours: Nat, address: Eq[fours, 4 * (sixteens + 1)]) -> Eq[1 <= looked_at(fours, 0, 0), True]:
    return linear(address)


def no_number_fails(fours: Nat, second: Nat) -> Eq[1 <= looked_at(fours, second, 1), True]:
    return linear()


def both_failures(second: Nat) -> Eq[looked_at(0, second, 0), 0]:
    return linear()
