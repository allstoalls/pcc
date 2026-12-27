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
from pcc.proof.runtime import Bool, Type


def right(said: Answer, whole: Bool) -> Type:
    """What the quick look said is what the whole look answers."""
    match said:
        case Yes():
            return Eq[whole, True]
        case No():
            return Eq[whole, False]
        case Ask():
            return Unit


def of_own_class(tag: Tag, exact: Bool, inside: Bool, claims: Bool, holds_str: Bool) -> right(
    known(63, tag, True, exact, inside, claims), ladder(ObjectTag(), tag, exact, inside, holds_str)
):
    """A class of the program, without a metaclass."""
    match tag:
        case ObjectTag():
            if exact:
                return Refl()
            if inside:
                return Refl()
            if claims:
                return Tt()
            return Refl()
        case _:
            return Refl()


def of_value_class(of: Tag, tag: Tag, exact: Bool, inside: Bool, claims: Bool, holds_str: Bool) -> right(
    known(noted(of), tag, True, exact, inside, claims), ladder(of, tag, exact, inside, holds_str)
):
    match of:
        case ObjectTag():
            return of_own_class(tag, exact, inside, claims, holds_str)
        case SetTag():
            return Tt()
        case _:
            match tag:
                case ObjectTag():
                    return Tt()
                case _:
                    return Refl()


def same_answer(of: Tag, tag: Tag, simple: Bool, exact: Bool, inside: Bool, claims: Bool, holds_str: Bool) -> right(
    known(noted(of), tag, simple, exact, inside, claims), ladder(of, tag, exact, inside, holds_str)
):
    if simple:
        return of_value_class(of, tag, exact, inside, claims, holds_str)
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
