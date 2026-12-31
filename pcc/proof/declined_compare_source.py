"""How a comparison goes on where a class written in Python takes part, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_declined_compare``. Do not edit:
change the runtime and write it again. An answer is ``Nothing`` where the
comparison asked returns NotImplemented. ``right_first`` says that the class of
the right operand derives from that of the left one, ``same`` that both are one
object, and ``direct`` that no class of the program has a method for it: each
operand is a value of a builtin type or an instance that keeps one.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Just, Maybe, Nothing
from pcc.proof.runtime import Bool, Data, Nat


class Side(Data):
    """What compares for an operand: the first of these that its class has."""


@dataclass(frozen=True)
class Method(Side):
    """A method that the dispatch knows, with its answer, and that of a
    builtin type further down, which is not asked."""

    said: Maybe[Bool]
    base: Maybe[Bool]


@dataclass(frozen=True)
class Builtin(Side):
    """The comparison of a builtin type that the dispatch does not know."""

    held: Maybe[Bool]


@dataclass(frozen=True)
class Plain(Side):
    """That of ``object``, with the answer of the ``__eq__`` of the class."""

    eq: Maybe[Bool]


class Operator(Data):
    pass


@dataclass(frozen=True)
class Equal(Operator):
    pass


@dataclass(frozen=True)
class Differs(Operator):
    pass


@dataclass(frozen=True)
class Order(Operator):
    pass


class Answer(Data):
    pass


@dataclass(frozen=True)
class Truth(Answer):
    value: Bool


@dataclass(frozen=True)
class NotSupported(Answer):
    """TypeError."""


def said_by(side: Side) -> Maybe[Bool]:
    match side:
        case Method(said, _):
            return said
        case Builtin(_):
            return Nothing()
        case Plain(_):
            return Nothing()


def held_by(side: Side) -> Maybe[Bool]:
    """``_payloads_compare`` with the type of this operand."""
    match side:
        case Method(_, base):
            return base
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def at_once(side: Side) -> Maybe[Bool]:
    """``_left_builtin_first``."""
    match side:
        case Method(_, _):
            return Nothing()
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def type_says(side: Side) -> Maybe[Bool]:
    """The comparison of the builtin type, where the class has no other."""
    match side:
        case Method(said, _):
            return said
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def eq_of(side: Side) -> Maybe[Bool]:
    match side:
        case Method(_, _):
            return Nothing()
        case Builtin(_):
            return Nothing()
        case Plain(eq):
            return eq


def selects(side: Side) -> Bool:
    match side:
        case Method(_, _):
            return True
        case Builtin(_):
            return False
        case Plain(_):
            return False


def plain(side: Side) -> Bool:
    match side:
        case Method(_, _):
            return False
        case Builtin(_):
            return False
        case Plain(_):
            return True


def chosen(a: Side, b: Side) -> Nat:
    """``_binary_special_body`` when no method answered."""
    if selects(a):
        return 2 if selects(b) else 3
    return 4 if selects(b) else 0


def first_of(one: Maybe[Bool], other: Maybe[Bool]) -> Maybe[Bool]:
    match one:
        case Just(value):
            return Just(value)
        case Nothing():
            return other


def equals(right_first: Bool, first: Maybe[Bool], second: Maybe[Bool], same: Bool) -> Bool:
    """``py_obj_eq_value``: the methods in their order, then identity."""
    match (first_of(second, first) if right_first else first_of(first, second)):
        case Just(value):
            return value
        case Nothing():
            return same


def by_identity(op: Operator, same: Bool) -> Answer:
    match op:
        case Equal():
            return Truth(same)
        case Differs():
            return Truth(not same)
        case Order():
            return NotSupported()


def inverted(asked: Bool, answer: Maybe[Bool], other: Answer) -> Answer:
    if not asked:
        return other
    match answer:
        case Just(value):
            return Truth(not value)
        case Nothing():
            return other


def after(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, number: Nat) -> Answer:
    """``_compare_after_methods``."""
    if number == 2:
        return by_identity(op, same)
    match (held_by(b) if number == 3 else (held_by(a) if number == 4 else first_of(held_by(a), held_by(b)))):
        case Just(value):
            return Truth(value)
        case Nothing():
            match op:
                case Equal():
                    return by_identity(op, same)
                case Differs():
                    if number == 0 and (plain(a) and plain(b)):
                        return Truth(not equals(right_first, eq_of(a), eq_of(b), same))
                    return inverted(not (number == 3) and plain(a), eq_of(a),
                                    inverted(not (number == 4) and plain(b), eq_of(b), by_identity(op, same)))
                case Order():
                    return by_identity(op, same)


def dispatched(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, asked: Bool) -> Answer:
    """``py_user_richcompare_dispatch``, then what remains."""
    match (first_of(said_by(b), said_by(a)) if right_first else first_of(said_by(a), said_by(b))):
        case Just(value):
            return Truth(value)
        case Nothing():
            return after(a, b, op, right_first, same, 2 if asked else chosen(a, b))


def by_methods(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool) -> Answer:
    """``py_obj_richcompare`` where ``py_class_compare`` does not decide."""
    match (Nothing() if right_first else at_once(a)):
        case Just(value):
            return Truth(value)
        case Nothing():
            match op:
                case Equal():
                    return dispatched(a, b, op, right_first, same, False)
                case Differs():
                    if plain(a) and (selects(b) and not right_first):
                        match eq_of(a):
                            case Just(value):
                                return Truth(not value)
                            case Nothing():
                                return dispatched(a, b, op, right_first, same, True)
                    return dispatched(a, b, op, right_first, same, False)
                case Order():
                    return dispatched(a, b, op, right_first, same, False)


def compared(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool) -> Answer:
    """``py_obj_richcompare``, which begins with ``py_class_compare``."""
    if not direct:
        return by_methods(a, b, op, right_first, same)
    match first_of(type_says(a), type_says(b)):
        case Just(value):
            return Truth(value)
        case Nothing():
            match op:
                case Equal():
                    return Truth(False)
                case Differs():
                    return Truth(True)
                case Order():
                    return by_methods(a, b, op, right_first, same)
