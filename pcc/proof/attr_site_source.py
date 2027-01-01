"""How a place of a compiled program keeps the record of an attribute, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_attr_site``. Do not edit: change the
runtime and write it again. ``known``: the process has one thread, the object is
an instance and the place has the record of its class and of this epoch, which
is what ``address`` to ``same_epoch`` say for the other two entries; ``bare``: the
instance has no dict, or, for a method, a lookup in it finds nothing of that name. The questions of an entry are those of ``lone_field_source.py``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.attr_load_source import Answer, Bound, ClassValue, Field, FieldValue, Function, Kind, Method, OtherKind, OwnValue, Undecided
from pcc.proof.lone_field_source import Event
from pcc.proof.lone_store_source import Event as Stored, Put
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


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


def asks_own(kind: Kind) -> Bool:
    """``_attr_load_at``: whether a record of this kind lets the instance's own dict answer. A place notes an entry only there."""
    match kind:
        case Field():
            return False
        case OtherKind():
            return False
        case _:
            return True


def own_at(known: Bool, noted: Bool, there: Bool) -> Answer:
    """``py_obj_getattr_at`` and ``py_obj_load_method_at`` with ``_own_value_at_place``, where neither a field nor a method
    answers. ``there``: the noted entry of the instance's dict has the name, and its value could be counted."""
    return (OwnValue() if there else Undecided()) if known and noted else Undecided()


def receiver_after_hit(previous: Bool, class_method: Bool, wrapped: Bool) -> Bool:
    """Whether out_self is set after each successful return in py_obj_load_method_at. ``wrapped``: by a classmethod or a
    staticmethod, whose callable has its first argument already or takes none."""
    return False if wrapped else (True if class_method else False)


class Wrapper(Data):
    """What the class has for the name."""


@dataclass(frozen=True)
class OfClass(Wrapper):
    """A classmethod."""


@dataclass(frozen=True)
class OfNobody(Wrapper):
    """A staticmethod."""


@dataclass(frozen=True)
class OfGetter(Wrapper):
    """A property."""


@dataclass(frozen=True)
class AnotherValue(Wrapper):
    pass


class Callee(Data):
    """Which function is called, and what comes before the arguments."""


@dataclass(frozen=True)
class WithClass(Callee):
    """The one in the wrapper, with the class of the instance."""


@dataclass(frozen=True)
class Unbound(Callee):
    """The one in the wrapper, with nothing."""


@dataclass(frozen=True)
class WithInstance(Callee):
    """The getter or the setter of the property, with the instance and for a store the value."""


@dataclass(frozen=True)
class ByLookup(Callee):
    """What the lookup from the record says; nothing has happened."""


def wrapped_at(known: Bool, kind: Kind, bare: Bool, wrapper: Wrapper, function: Bool) -> Callee:
    """``pcc_class_wrapped_method_alone``, for a method that is called or only read. ``function``: the wrapper has a
    function of the program."""
    if known and bare:
        match kind:
            case ClassValue(_):
                match wrapper:
                    case OfClass():
                        return WithClass() if function else ByLookup()
                    case OfNobody():
                        return Unbound() if function else ByLookup()
                    case _:
                        return ByLookup()
            case _:
                return ByLookup()
    return ByLookup()


def property_at(known: Bool, described: Bool, wrapper: Wrapper, function: Bool, takes: Bool) -> Callee:
    """``py_obj_getattr_at`` and ``py_obj_setattr_at`` with ``_property_read_at`` and ``_property_store_at``. ``described``:
    the record has a data descriptor; ``takes``: the function was called with these values and no others."""
    if known and described:
        match wrapper:
            case OfGetter():
                return WithInstance() if function and takes else ByLookup()
            case _:
                return ByLookup()
    return ByLookup()


def descriptor_calls(wrapper: Wrapper, there: Bool) -> Callee:
    """``_descriptor_call_get`` and ``_descriptor_call_set``, which the lookup asks for what the class has. ``there``: the
    wrapper has something to call."""
    match wrapper:
        case OfClass():
            return WithClass() if there else ByLookup()
        case OfNobody():
            return Unbound() if there else ByLookup()
        case OfGetter():
            return WithInstance() if there else ByLookup()
        case AnotherValue():
            return ByLookup()


def method_at(known: Bool, kind: Kind, bare: Bool, counted: Bool) -> Answer:
    """``py_obj_load_method_at``, up to where the record decides."""
    if known:
        match kind:
            case Method():
                return Function() if bare and counted else Undecided()
            case _:
                return Undecided()
    return Undecided()


def bound_at(known: Bool, kind: Kind, bare: Bool, made: Bool) -> Answer:
    """``py_obj_getattr_at`` for a method. ``made``: there was memory for it; without, the exception is that of the lookup."""
    if known:
        match kind:
            case Method():
                return Bound() if bare and made else Undecided()
            case _:
                return Undecided()
    return Undecided()


def a_call_has_its_own_bytes() -> Bool:
    """The compiler gives each call other bytes, and only one with a constant name."""
    return True


def the_head_has_what_a_lookup_reads() -> Bool:
    return True


def nobody_else_writes() -> Bool:
    """The bytes of a place are written only with the head of a record that the table has for this class and name, and with
    the entry in which the dict of an instance of that class had the name."""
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


def store_at(address: Bool, plain: Bool, below: Bool, beyond: Bool, same_class: Bool, same_epoch: Bool, field: Bool, bare: Bool) -> And[Bool, list[Stored]]:
    """``py_obj_setattr_at``, up to where the record decides."""
    return (
        (
            (
                (((Both(True, [Put()]) if bare else Both(False, [])) if field else Both(False, [])) if same_epoch else Both(False, [])) if same_class
                else Both(False, [])
            ) if plain
            else (
                Both(False, []) if below
                else (
                    Both(False, []) if beyond
                    else (
                        (
                            ((Both(True, [Put()]) if bare else Both(False, [])) if field else Both(False, [])) if same_epoch
                            else Both(False, [])
                        ) if same_class
                        else Both(False, [])
                    )
                )
            )
        ) if address
        else Both(False, [])
    )
