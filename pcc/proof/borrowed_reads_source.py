"""How the runtime gives an object at its place without a reference, translated from its source.

Written by ``python -m pcc.proof.extract_borrowed_reads``. Do not edit: change
the runtime and write it again. ``alone``: the process has one thread, and no
barrier; the other names are those of lone_field_source.py and
lone_list_source.py, with ``number`` for an index that is a small int and
``fixed`` for a tuple.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


class Answer(Data):
    pass


@dataclass(frozen=True)
class Nothing(Answer):
    """NULL: the ordinary read has to decide."""


@dataclass(frozen=True)
class There(Answer):
    """What the place holds, without a reference."""


@dataclass(frozen=True)
class No(Answer):
    pass


@dataclass(frozen=True)
class Yes(Answer):
    pass


@dataclass(frozen=True)
class Try(Answer):
    """What ``pcc_float_write_over`` says of the object there."""


class Event(Data):
    pass


@dataclass(frozen=True)
class Write(Event):
    """The float has the new number."""


def attribute(knows: Bool, learns: Bool, field: Bool) -> And[Answer, list[Event]]:
    """``pcc_attr_borrow_alone``."""
    return (
        (Both(There(), []) if field else Both(Nothing(), [])) if knows
        else (Both(There(), []) if field else Both(Nothing(), [])) if learns else Both(Nothing(), [])
    )


def field(alone: Bool, address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, unlike: Bool, some_hook: Bool, hooked: Bool) -> And[Answer, list[Event]]:
    """``pcc_field_borrow_alone``."""
    return (
        (
            (
                Both(Nothing(), []) if negative
                else (
                    (
                        Both(Nothing(), []) if outside
                        else (
                            Both(Nothing(), []) if unlike
                            else (Both(Nothing(), []) if hooked else Both(There(), [])) if some_hook else Both(There(), [])
                        )
                    ) if plain
                    else (
                        Both(Nothing(), []) if below
                        else (
                            Both(Nothing(), []) if beyond
                            else (
                                Both(Nothing(), []) if outside
                                else (
                                    Both(Nothing(), []) if unlike
                                    else (Both(Nothing(), []) if hooked else Both(There(), [])) if some_hook else Both(There(), [])
                                )
                            )
                        )
                    )
                )
            ) if address
            else Both(Nothing(), [])
        ) if alone
        else Both(Nothing(), [])
    )


def item(alone: Bool, address: Bool, number: Bool, leaving: Bool, listed: Bool, fixed: Bool, negative: Bool, before: Bool, after: Bool) -> And[Answer, list[Event]]:
    """``pcc_item_borrow_alone``."""
    return (
        (
            (
                (
                    Both(Nothing(), []) if leaving
                    else (
                        (Both(Nothing(), []) if (before if negative else after) else Both(There(), [])) if listed
                        else (Both(Nothing(), []) if (before if negative else after) else Both(There(), [])) if fixed else Both(Nothing(), [])
                    )
                ) if number
                else Both(Nothing(), [])
            ) if address
            else Both(Nothing(), [])
        ) if alone
        else Both(Nothing(), [])
    )


def plain(some_hook: Bool, hooked: Bool, dict: Bool) -> And[Answer, list[Event]]:
    """``_stores_are_plain``."""
    return (Both(No(), []) if hooked else Both(No() if dict else Yes(), [])) if some_hook else Both(No() if dict else Yes(), [])


def write_attribute(there: Bool, stores: Bool) -> And[Answer, list[Event]]:
    """``pcc_attr_float_write_over``."""
    return (Both(Try(), []) if stores else Both(No(), [])) if there else Both(No(), [])


def write_field(there: Bool, stores: Bool) -> And[Answer, list[Event]]:
    """``pcc_field_float_write_over``."""
    return (Both(Try(), []) if stores else Both(No(), [])) if there else Both(No(), [])


def write_item(there: Bool, listed: Bool) -> And[Answer, list[Event]]:
    """``pcc_item_float_write_over``."""
    return (Both(Try(), []) if listed else Both(No(), [])) if there else Both(No(), [])


def write_over(there: Bool, small: Bool, real: Bool, lasting: Bool, one: Bool) -> And[Answer, list[Event]]:
    """``pcc_float_write_over``; ``one`` when the count is that."""
    return (
        (
            Both(No(), []) if small
            else (Both(No(), []) if lasting else Both(Yes(), [Write()]) if one else Both(No(), [])) if real else Both(No(), [])
        ) if there
        else Both(No(), [])
    )
