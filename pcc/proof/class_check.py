"""isinstance answers from what it knows of the class as it does after all its questions.

``_isinstance_known`` answers for a class without a metaclass and a value of a
builtin type, or an object of a class. ``same_answer``: when it says yes or no,
``_instance_of_class``, which asks for each of the runtime's own classes in
turn, says the same. Where it says neither, that function is asked.

``_isinstance_known`` says no to an object only if no class in the MRO has the
mark of one whose objects may claim another class. ``same_claim``: it has
gathered what ``pcc_class_answers_dunder_class`` finds, which is the last
question of the whole look.

There are ten sorts of classes and ten of objects, and for each pair both
answers are computed. ``class_check_source.py`` has the two functions as the
runtime has them.
"""
from __future__ import annotations

from pcc.proof.class_check_source import (
    Answer, Ask, BoolTag, DictTag, FloatTag, IntTag, ListTag, No, NoneTag, ObjectTag, SetTag, StrTag, Tag, TupleTag, Yes, answers, gathers, known,
    ladder, noted,
)
from pcc.proof.prelude import Eq, Refl, Tt, Unit
from pcc.proof.runtime import Bool, Pi, Type


def right(said: Answer, whole: Bool) -> Type:
    """What the quick look said is what the whole look answers."""
    match said:
        case Yes():
            return Eq[whole, True]
        case No():
            return Eq[whole, False]
        case Ask():
            return Unit


def in_mro(exact: Bool, inside: Bool, claims: Bool) -> right(
    Yes() if exact else (Yes() if inside else (No() if not claims else Ask())), exact or inside
):
    if exact:
        return Refl()
    if inside:
        return Refl()
    if claims:
        return Tt()
    return Refl()


def not_in_mro(exact: Bool, inside: Bool, claims: Bool, whole: Bool, none: Pi[Eq[exact or inside, False], lambda _: Eq[whole, False]]) -> right(
    Ask() if exact else (Ask() if inside else (No() if not claims else Ask())), whole
):
    """The same where the whole look has another question for a class of the MRO."""
    if exact:
        return Tt()
    if inside:
        return Tt()
    if claims:
        return Tt()
    return none(Refl())


def of_object_class(
    of: Tag, exact: Bool, inside: Bool, claims: Bool, holds_str: Bool, derives: Pi[Eq[exact or inside, False], lambda _: Eq[holds_str, False]],
) -> right(known(noted(of), ObjectTag(), True, exact, inside, claims), ladder(of, ObjectTag(), exact, inside, holds_str)):
    """An object of a class of the program, asked about any class but a set's."""
    match of:
        case NoneTag():
            return not_in_mro(exact, inside, claims, exact or inside, lambda e: e)
        case BoolTag():
            return not_in_mro(exact, inside, claims, False, lambda _: Refl())
        case StrTag():
            return not_in_mro(exact, inside, claims, holds_str, derives)
        case SetTag():
            return Tt()
        case ObjectTag():
            return in_mro(exact, inside, claims)
        case _:
            return in_mro(exact, inside, claims)


def of_value_class(
    of: Tag, tag: Tag, exact: Bool, inside: Bool, claims: Bool, holds_str: Bool, derives: Pi[Eq[exact or inside, False], lambda _: Eq[holds_str, False]],
) -> right(known(noted(of), tag, True, exact, inside, claims), ladder(of, tag, exact, inside, holds_str)):
    match tag:
        case ObjectTag():
            return of_object_class(of, exact, inside, claims, holds_str, derives)
        case _:
            match of:
                case SetTag():
                    return Tt()
                case _:
                    return Refl()


def same_answer(
    of: Tag, tag: Tag, simple: Bool, exact: Bool, inside: Bool, claims: Bool, holds_str: Bool,
    derives: Pi[Eq[exact or inside, False], lambda _: Eq[holds_str, False]],
) -> right(known(noted(of), tag, simple, exact, inside, claims), ladder(of, tag, exact, inside, holds_str)):
    """``derives``: an object holds a str only if its class derives from str."""
    if simple:
        return of_value_class(of, tag, exact, inside, claims, holds_str, derives)
    match of:
        case ObjectTag():
            return Tt()
        case _:
            return Tt()


def marked_stays(marks: list[Bool]) -> Eq[gathers(marks, True), True]:
    match marks:
        case []:
            return Refl()
        case [_, *rest]:
            return marked_stays(rest)


def same_claim(marks: list[Bool]) -> Eq[gathers(marks, False), answers(marks)]:
    match marks:
        case []:
            return Refl()
        case [mark, *rest]:
            if mark:
                return marked_stays(rest)
            return same_claim(rest)
