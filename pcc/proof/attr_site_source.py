"""How a place of a compiled program keeps the record of an attribute, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_attr_site``. Do not edit: change the
runtime and write it again. ``known``: the process has one thread, the object is
an instance and the place has the record of its class and of this epoch, which
is what ``address`` to ``same_epoch`` say for the other two entries; ``bare``: the
instance has no dict. The questions of an entry are those of ``lone_field_source.py``.
"""
from __future__ import annotations

from pcc.proof.attr_load_source import Answer, Field, FieldValue, Function, Kind, Method, Undecided
from pcc.proof.lone_field_source import Event
from pcc.proof.lone_store_source import Event as Stored, Put
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool


def kept(same_class: Bool, same_epoch: Bool) -> Bool:
    """``_attr_res_at`` and ``_site_knows``: whether the bytes of the place answer."""
    return same_class and same_epoch


def field_at(known: Bool, kind: Kind, bound: Bool, counted: Bool) -> Answer:
    """``py_obj_getattr_at``, up to where the record decides."""
    if known:
        match kind:
            case Field():
                return FieldValue() if bound and counted else Undecided()
            case _:
                return Undecided()
    return Undecided()


def method_at(known: Bool, kind: Kind, bare: Bool, counted: Bool) -> Answer:
    """``py_obj_load_method_at``, up to where the record decides."""
    if known:
        match kind:
            case Method():
                return Function() if bare and counted else Undecided()
            case _:
                return Undecided()
    return Undecided()


def a_call_has_its_own_bytes() -> Bool:
    """The compiler gives each call other bytes, and only one with a constant name."""
    return True


def the_head_has_what_a_lookup_reads() -> Bool:
    return True


def nobody_else_writes() -> Bool:
    """The bytes of a place are written only with the head of a record that the table has for this class and name."""
    return True


def entry_at(address: Bool, plain: Bool, below: Bool, beyond: Bool, same_class: Bool, same_epoch: Bool, method: Bool, same_code: Bool, free: Bool, bare: Bool) -> And[Bool, list[Event]]:
    """``py_obj_method_has_native_entry_at``, up to where the record decides."""
    return (
        (
            (
                (
                    (
                        (((Both(True, []) if bare else Both(False, [])) if free else Both(False, [])) if same_code else Both(False, [])) if method
                        else Both(False, [])
                    ) if same_epoch
                    else Both(False, [])
                ) if same_class
                else Both(False, [])
            ) if plain
            else (
                Both(False, []) if below
                else (
                    Both(False, []) if beyond
                    else (
                        (
                            (
                                (
                                    ((Both(True, []) if bare else Both(False, [])) if free else Both(False, [])) if same_code
                                    else Both(False, [])
                                ) if method
                                else Both(False, [])
                            ) if same_epoch
                            else Both(False, [])
                        ) if same_class
                        else Both(False, [])
                    )
                )
            )
        ) if address
        else Both(False, [])
    )


def store_at(address: Bool, plain: Bool, below: Bool, beyond: Bool, same_class: Bool, same_epoch: Bool, bare: Bool) -> And[Bool, list[Stored]]:
    """``py_obj_setattr_at``, up to where the record decides."""
    return (
        (
            (((Both(True, [Put()]) if bare else Both(False, [])) if same_epoch else Both(False, [])) if same_class else Both(False, [])) if plain
            else (
                Both(False, []) if below
                else (
                    Both(False, []) if beyond
                    else (
                        ((Both(True, [Put()]) if bare else Both(False, [])) if same_epoch else Both(False, [])) if same_class
                        else Both(False, [])
                    )
                )
            )
        ) if address
        else Both(False, [])
    )
