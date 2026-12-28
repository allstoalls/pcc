"""How the runtime answers isinstance, translated from its source.

Written by ``python -m pcc.proof.extract_class_check``. Do not edit: change the
runtime and write it again. ``exact`` says that the class is the object's own
class, ``inside`` that it is in the MRO there, ``holds_str`` that the object
holds a str, ``simple`` that the class has no metaclass, and ``claims`` that a
class in the MRO lets its objects claim another class.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Nat


class Answer(Data):
    pass


@dataclass(frozen=True)
class Yes(Answer):
    pass


@dataclass(frozen=True)
class No(Answer):
    pass


@dataclass(frozen=True)
class Ask(Answer):
    """_instance_of_class has to look."""


class Tag(Data):
    """The type of a value; ``ObjectTag`` is an object of a class.

    As the class that isinstance asks for, a tag stands for the class of these
    values, and ``ObjectTag`` for one that is none of the runtime's own.
    """


@dataclass(frozen=True)
class NoneTag(Tag):
    pass


@dataclass(frozen=True)
class BoolTag(Tag):
    pass


@dataclass(frozen=True)
class IntTag(Tag):
    pass


@dataclass(frozen=True)
class FloatTag(Tag):
    pass


@dataclass(frozen=True)
class StrTag(Tag):
    pass


@dataclass(frozen=True)
class ListTag(Tag):
    pass


@dataclass(frozen=True)
class DictTag(Tag):
    pass


@dataclass(frozen=True)
class TupleTag(Tag):
    pass


@dataclass(frozen=True)
class SetTag(Tag):
    pass


@dataclass(frozen=True)
class ObjectTag(Tag):
    pass


def is_none(tag: Tag) -> Bool:
    match tag:
        case NoneTag():
            return True
        case _:
            return False


def is_bool(tag: Tag) -> Bool:
    match tag:
        case BoolTag():
            return True
        case _:
            return False


def is_int(tag: Tag) -> Bool:
    match tag:
        case IntTag():
            return True
        case _:
            return False


def is_float(tag: Tag) -> Bool:
    match tag:
        case FloatTag():
            return True
        case _:
            return False


def is_str(tag: Tag) -> Bool:
    match tag:
        case StrTag():
            return True
        case _:
            return False


def is_list(tag: Tag) -> Bool:
    match tag:
        case ListTag():
            return True
        case _:
            return False


def is_dict(tag: Tag) -> Bool:
    match tag:
        case DictTag():
            return True
        case _:
            return False


def is_tuple(tag: Tag) -> Bool:
    match tag:
        case TupleTag():
            return True
        case _:
            return False


def is_set(tag: Tag) -> Bool:
    match tag:
        case SetTag():
            return True
        case _:
            return False


def is_object(tag: Tag) -> Bool:
    match tag:
        case ObjectTag():
            return True
        case _:
            return False


def number(tag: Tag) -> Nat:
    """The tag as a number."""
    match tag:
        case NoneTag():
            return 0
        case BoolTag():
            return 1
        case IntTag():
            return 2
        case FloatTag():
            return 3
        case StrTag():
            return 4
        case ListTag():
            return 5
        case DictTag():
            return 6
        case TupleTag():
            return 7
        case SetTag():
            return 8
        case ObjectTag():
            return 11


def noted(tag: Tag) -> Nat:
    """``_note_class_check``, for the class of the values with this tag, or a class of the program."""
    match tag:
        case NoneTag():
            return 1
        case BoolTag():
            return 2
        case IntTag():
            return 3
        case FloatTag():
            return 4
        case StrTag():
            return 5
        case ListTag():
            return 6
        case DictTag():
            return 7
        case TupleTag():
            return 8
        case SetTag():
            return 62
        case ObjectTag():
            return 63


def value(tag: Tag) -> Bool:
    return not is_object(tag)


def of_object(tag: Tag, answer: Bool) -> Bool:
    """What an object of a class answers; a builtin value says no."""
    return answer if is_object(tag) else False


def same_tag(tag: Tag, of: Tag) -> Bool:
    """The class is one of the values that no question before has named: None."""
    return number(tag) == number(of)


def gathers(marks: list[Bool], hooks: Bool) -> Bool:
    """The loop of ``_isinstance_known``: ``hooks`` after the classes with these marks."""
    match marks:
        case []:
            return hooks
        case [mark, *rest]:
            return gathers(rest, hooks or mark)


def answers(marks: list[Bool]) -> Bool:
    """The loop of ``pcc_class_answers_dunder_class``: whether one of these classes has the mark."""
    match marks:
        case []:
            return False
        case [mark, *rest]:
            return True if mark else answers(rest)


def known(kind: Nat, tag: Tag, simple: Bool, exact: Bool, inside: Bool, claims: Bool) -> Answer:
    """``_isinstance_known``."""
    return (Ask() if (kind == 0) else (Ask() if ((kind == 62) or (not simple)) else ((No() if (kind == 63) else (Yes() if ((number(tag) + 1 == kind) or (is_bool(tag) and (kind == 3))) else No())) if value(tag) else (Ask() if (not is_object(tag)) else ((Ask() if ((kind <= 2) or (kind == 5)) else Yes()) if exact else ((Ask() if ((kind <= 2) or (kind == 5)) else Yes()) if inside else (No() if (not claims) else Ask())))))))


def ladder(of: Tag, tag: Tag, exact: Bool, inside: Bool, holds_str: Bool) -> Bool:
    """``_instance_of_class``."""
    return ((True if is_bool(tag) else False) if is_bool(of) else ((True if (is_bool(tag) or is_int(tag)) else of_object(tag, exact or inside)) if is_int(of) else ((True if is_float(tag) else of_object(tag, exact or inside)) if is_float(of) else ((is_str(tag) or of_object(tag, holds_str)) if is_str(of) else ((True if is_list(tag) else of_object(tag, exact or inside)) if is_list(of) else ((True if is_dict(tag) else of_object(tag, exact or inside)) if is_dict(of) else ((True if is_tuple(tag) else of_object(tag, exact or inside)) if is_tuple(of) else ((True if same_tag(tag, of) else of_object(tag, exact or inside)) if (is_none(of)) else of_object(tag, exact or inside)))))))))
