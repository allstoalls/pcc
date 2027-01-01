"""How a comparison goes on where a class written in Python takes part, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_declined_compare``. Do not edit:
change the runtime and write it again. An answer is ``Nothing`` where the
comparison asked returns NotImplemented. ``right_first`` says that the class of
the right operand derives from that of the left one, ``same`` that both are one
object, and ``direct`` that ``py_instances_compare_function`` knows what
compares for each operand.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Just, Maybe, Nothing
from pcc.proof.runtime import Bool, Data, Nat


class Base(Data):
    """What the class of a method has for the comparison behind it."""


@dataclass(frozen=True)
class ObjectOnly(Base):
    """What ``object`` has: ``_COMPARES_AS_OBJECT``."""


@dataclass(frozen=True)
class Inherits(Base):
    """Something else, which is not asked, with its answer."""

    held: Maybe[Bool]


class Side(Data):
    """What compares for an operand: the first of these that its class has."""


@dataclass(frozen=True)
class Method(Side):
    """A method of the program, with its answer."""

    said: Maybe[Bool]
    base: Base


@dataclass(frozen=True)
class Kept(Side):
    """The comparison of the builtin base of an instance, which the dispatch
    knows as a method of its class: ``_COMPARES_AS_PART``."""

    held: Maybe[Bool]


@dataclass(frozen=True)
class Builtin(Side):
    """The comparison of a builtin type that the dispatch does not know, which
    is that of a value of this type."""

    held: Maybe[Bool]


@dataclass(frozen=True)
class Plain(Side):
    """That of ``object``, with the answer of the ``__eq__`` of the class if
    it has one."""

    eq: Maybe[Maybe[Bool]]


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
        case Kept(held):
            return held
        case Builtin(_):
            return Nothing()
        case Plain(_):
            return Nothing()


def behind(base: Base) -> Maybe[Bool]:
    match base:
        case ObjectOnly():
            return Nothing()
        case Inherits(held):
            return held


def held_by(side: Side) -> Maybe[Bool]:
    """``_payloads_compare`` with the type of this operand."""
    match side:
        case Method(_, base):
            return behind(base)
        case Kept(held):
            return held
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def at_once(side: Side) -> Maybe[Bool]:
    """``_left_builtin_first``."""
    match side:
        case Method(_, _):
            return Nothing()
        case Kept(_):
            return Nothing()
        case Builtin(held):
            return held
        case Plain(_):
            return Nothing()


def answer_of(eq: Maybe[Maybe[Bool]]) -> Maybe[Bool]:
    match eq:
        case Just(answer):
            return answer
        case Nothing():
            return Nothing()


def eq_of(side: Side) -> Maybe[Bool]:
    match side:
        case Method(_, _):
            return Nothing()
        case Kept(_):
            return Nothing()
        case Builtin(_):
            return Nothing()
        case Plain(eq):
            return answer_of(eq)


def selects(side: Side) -> Bool:
    """Whether the dispatch finds a method."""
    match side:
        case Method(_, _):
            return True
        case Kept(_):
            return True
        case Builtin(_):
            return False
        case Plain(_):
            return False


def plain(side: Side) -> Bool:
    match side:
        case Method(_, _):
            return False
        case Kept(_):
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
    """``py_obj_richcompare`` where ``py_instances_compare_function`` leaves all to it."""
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


class Found(Data):
    """What ``py_instances_compare_function`` leaves."""


@dataclass(frozen=True)
class General(Found):
    """Nothing was called, and the rest of ``py_obj_richcompare`` decides."""


@dataclass(frozen=True)
class Decided(Found):
    value: Bool


@dataclass(frozen=True)
class Left(Found):
    """Nobody decided, with the number in ``handled``."""

    number: Nat


def only_object(base: Base) -> Bool:
    match base:
        case ObjectOnly():
            return True
        case Inherits(_):
            return False


def as_object(side: Side) -> Bool:
    """``_COMPARES_AS_OBJECT``."""
    match side:
        case Method(_, base):
            return only_object(base)
        case Kept(_):
            return False
        case Builtin(_):
            return False
        case Plain(_):
            return True


def by_function(side: Side) -> Bool:
    """``_COMPARES_BY_FUNCTION``."""
    match side:
        case Method(_, _):
            return True
        case Kept(_):
            return False
        case Builtin(_):
            return False
        case Plain(_):
            return False


def function_says(side: Side) -> Maybe[Bool]:
    match side:
        case Method(said, _):
            return said
        case Kept(_):
            return Nothing()
        case Builtin(_):
            return Nothing()
        case Plain(_):
            return Nothing()


def as_value(side: Side) -> Bool:
    """``_COMPARES_AS_VALUE``, a part of ``_COMPARES_AS_PART``."""
    match side:
        case Method(_, _):
            return False
        case Kept(_):
            return True
        case Builtin(_):
            return True
        case Plain(_):
            return False


def as_part(side: Side) -> Bool:
    """``_COMPARES_AS_PART``."""
    match side:
        case Method(_, _):
            return False
        case Kept(_):
            return True
        case Builtin(_):
            return False
        case Plain(_):
            return False


def unequal(op: Operator) -> Bool:
    match op:
        case Equal():
            return False
        case Differs():
            return True
        case Order():
            return False


def turned(b: Side, right_first: Bool) -> Bool:
    """``swapped``."""
    return right_first and (by_function(b) or as_part(b))


def known(a: Side, b: Side, op: Operator, right_first: Bool) -> Bool:
    if as_value(a):
        return not (unequal(op) and as_part(a)) and as_object(b)
    if unequal(op) and (not by_function(a) and (not (as_value(b) and not as_part(b)) and not plain(b))):
        return False
    return not (turned(b, right_first) and as_part(b))


def left_over(a: Side, b: Side, number: Nat) -> Nat:
    """A builtin type does not know an instance that has only what ``object`` has."""
    return 2 if (as_object(a) or as_object(b)) and (as_value(a) or as_value(b)) else number


def by_calls(a: Side, b: Side, right_first: Bool) -> Found:
    """``_compare_by_functions``, where a class has a method."""
    match (first_of(function_says(b), function_says(a)) if turned(b, right_first) else first_of(function_says(a), function_says(b))):
        case Just(value):
            return Decided(value)
        case Nothing():
            return Left((2 if by_function(b) else left_over(a, b, 3)) if by_function(a) else left_over(a, b, 4))


def functions_say(a: Side, b: Side, op: Operator, right_first: Bool) -> Found:
    """``py_instances_compare_function``, but for ``!=`` without a method."""
    if as_value(a) and as_value(b):
        return Left(5)
    if not known(a, b, op, right_first):
        return General()
    return by_calls(a, b, right_first) if by_function(a) or by_function(b) else Left(2)


def for_equal(side: Side) -> Side:
    """What compares for ``==`` where nothing but ``object`` or a builtin type does for ``!=``."""
    match side:
        case Method(_, _):
            return side
        case Kept(_):
            return side
        case Builtin(_):
            return side
        case Plain(eq):
            match eq:
                case Just(answer):
                    return Method(answer, ObjectOnly())
                case Nothing():
                    return side


def object_differs(a: Side, b: Side, right_first: Bool) -> Found:
    """``_object_differs``."""
    match functions_say(for_equal(a), for_equal(b), Equal(), right_first):
        case General():
            return General()
        case Decided(value):
            return Decided(not value)
        case Left(number):
            return Left(number)


def at_first(a: Side, b: Side, op: Operator, right_first: Bool) -> Found:
    """``py_instances_compare_function``."""
    if unequal(op) and (not by_function(a) and (not by_function(b) and (not (as_value(a) and as_value(b)) and known(a, b, op, right_first)))):
        return object_differs(a, b, right_first)
    return functions_say(a, b, op, right_first)


def compared(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool) -> Answer:
    """``py_obj_richcompare``."""
    if not direct:
        return by_methods(a, b, op, right_first, same)
    match at_first(a, b, op, right_first):
        case General():
            return by_methods(a, b, op, right_first, same)
        case Decided(value):
            return Truth(value)
        case Left(number):
            return after(a, b, op, right_first, same, 0 if number == 5 else number)
