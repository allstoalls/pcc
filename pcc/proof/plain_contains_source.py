"""How the runtime compares a str or a small int, and how it looks for one in a tuple.

Written by ``python -m pcc.proof.extract_plain_contains``. Do not edit: change
the runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data, Fn, Nat


class Item(Data):
    """An item of a tuple. ``Rest`` is one that only py_obj_eq can compare: ``equal`` is what it says."""


@dataclass(frozen=True)
class Text(Item):
    place: Nat
    text: Nat


@dataclass(frozen=True)
class Small(Item):
    number: Nat


@dataclass(frozen=True)
class Nothing(Item):
    pass


@dataclass(frozen=True)
class Rest(Item):
    gap: Bool
    equal: Bool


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
    pass


def value(a: Item, b: Item) -> Bool:
    """``py_obj_eq_value``."""
    match a:
        case Text(_, a_text):
            match b:
                case Text(_, b_text):
                    return (a_text == b_text)
                case Small(_):
                    return False
                case Nothing():
                    return False
                case Rest(_, b_equal):
                    return b_equal
        case Small(a_number):
            match b:
                case Text(_, _):
                    return False
                case Small(b_number):
                    return (True if (a_number == b_number) else False)
                case Nothing():
                    return False
                case Rest(_, b_equal):
                    return b_equal
        case Nothing():
            match b:
                case Text(_, _):
                    return False
                case Small(_):
                    return False
                case Nothing():
                    return True
                case Rest(_, b_equal):
                    return b_equal
        case Rest(_, a_equal):
            match b:
                case Text(_, _):
                    return a_equal
                case Small(_):
                    return a_equal
                case Nothing():
                    return a_equal
                case Rest(_, _):
                    return a_equal


def asked(a: Item, b: Item) -> Bool:
    """``_eq_value_asked``."""
    match a:
        case Text(a_place, a_text):
            match b:
                case Text(b_place, b_text):
                    return (True if (a_place == b_place and a_text == b_text) else (True if (a_text == b_text) else False))
                case Small(_):
                    return False
                case Nothing():
                    return False
                case Rest(_, b_equal):
                    return b_equal
        case Small(a_number):
            match b:
                case Text(_, _):
                    return False
                case Small(b_number):
                    return (True if (a_number == b_number) else False)
                case Nothing():
                    return False
                case Rest(_, b_equal):
                    return b_equal
        case Nothing():
            match b:
                case Text(_, _):
                    return False
                case Small(_):
                    return False
                case Nothing():
                    return True
                case Rest(_, b_equal):
                    return b_equal
        case Rest(_, a_equal):
            match b:
                case Text(_, _):
                    return a_equal
                case Small(_):
                    return a_equal
                case Nothing():
                    return a_equal
                case Rest(_, _):
                    return a_equal


def equal(a: Item, b: Item) -> Bool:
    """``py_obj_eq`` where ``b`` is a str or a small int."""
    match a:
        case Text(a_place, a_text):
            match b:
                case Text(b_place, b_text):
                    return (True if (a_place == b_place and a_text == b_text) else (a_text == b_text))
                case Small(_):
                    return False
                case _:
                    return False
        case Small(a_number):
            match b:
                case Text(_, _):
                    return False
                case Small(b_number):
                    return (True if (a_number == b_number) else False)
                case _:
                    return False
        case Nothing():
            match b:
                case Text(_, _):
                    return False
                case Small(_):
                    return False
                case _:
                    return False
        case Rest(_, a_equal):
            return a_equal


def scan(items: list[Item], item: Item) -> Bool:
    """The scan that ``py_obj_contains`` makes with ``py_obj_eq``."""
    match items:
        case []:
            return False
        case [other, *rest]:
            return True if equal(other, item) else scan(rest, item)


def plain(items: list[Item], item: Item, size: Fn[Nat, Nat]) -> Answer:
    """``_tuple_has_plain``. ``size`` is the length of a text."""
    match items:
        case []:
            return No()
        case [other, *rest]:
            match other:
                case Text(other_place, other_text):
                    match item:
                        case Text(item_place, item_text):
                            return (Yes() if (other_place == item_place and other_text == item_text) else (Yes() if ((size(other_text) == size(item_text)) and (other_text == item_text)) else plain(rest, item, size)))
                        case Small(_):
                            return plain(rest, item, size)
                        case _:
                            return Ask()
                case Small(other_number):
                    match item:
                        case Text(_, _):
                            return plain(rest, item, size)
                        case Small(item_number):
                            return (Yes() if (other_number == item_number) else plain(rest, item, size))
                        case _:
                            return Ask()
                case Nothing():
                    match item:
                        case Text(_, _):
                            return plain(rest, item, size)
                        case Small(_):
                            return plain(rest, item, size)
                        case _:
                            return Ask()
                case Rest(_, _):
                    match item:
                        case Text(_, _):
                            return Ask()
                        case Small(_):
                            return Ask()
                        case _:
                            return Ask()
