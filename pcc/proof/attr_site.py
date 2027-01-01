"""A place of a program that names an attribute answers from its own record as from the table.

The table of attribute records finds the record of a class and a name by its
name. A place of a compiled program always asks for the same name, so it can
keep the head of the record that answered there last. ``site_answers``: after
any calls at that place and any changes of classes, if the place has a record
for the class of the object, that record is one that a lookup of its name in
that class gave, and no class has changed since. What ``attr_load.py`` says of
a record that was found holds for it.

``field_answers``, ``method_answers``, ``bound_answers``, ``entry_answers`` and ``store_answers``:
the entries of the runtime that a program calls there read or store a field, take
or bind a method or compare its code themselves. ``own_answers``: they also take a name of
the instance's own dict from the entry that had it the last time, if it still
does. ``dict_place.py``: a lookup in the dict then finds the same value. They then do what the lookup from the
record does. ``wrapped_answers`` and ``property_answers``: they call the function
of a classmethod, a staticmethod or a property themselves, with what the
descriptor would hand it. ``attr_site_source.py`` has them, translated, and what the
translator checks of the rest: ``as_modelled``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, nat_eq_true
from pcc.proof.attr_load import decided
from pcc.proof.attr_load_source import Absent, ClassValue, Field, Has, Kind, Lacks, Method, ModuleAbsent, OtherKind, Own, from_record
from pcc.proof.attr_site_source import (
    AnotherValue, ByLookup, Callee, OfClass, OfGetter, OfNobody, Unbound, WithClass, WithInstance, Wrapper,
    a_call_has_its_own_bytes, asks_own, bound_at, descriptor_calls, entry_at, field_at, kept, method_at, nobody_else_writes,
    own_at, property_at, receiver_after_hit, store_at, the_head_has_what_a_lookup_reads, wrapped_at,
)
from pcc.proof.lone_field_source import Event, entry_alone
from pcc.proof.lone_store_source import Event as Stored, set_named_alone
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Data, Fn, Nat, Type


class Found(Data):
    """What the table has for a class and the name of the place."""


@dataclass(frozen=True)
class Nothing(Found):
    pass


@dataclass(frozen=True)
class Record(Found):
    record: Nat


class Site(Data):
    pass


@dataclass(frozen=True)
class Zeroes(Site):
    pass


@dataclass(frozen=True)
class Kept(Site):
    cls: Nat
    epoch: Nat
    record: Nat


class Move(Data):
    pass


@dataclass(frozen=True)
class Call(Move):
    """A call at the place with an object of this class, for which the table has ``found``."""

    cls: Nat
    found: Found


@dataclass(frozen=True)
class Change(Move):
    """A class changes: the epoch is another."""

    epoch: Nat


class State(Data):
    pass


@dataclass(frozen=True)
class At(State):
    epoch: Nat
    site: Site


def answer(s: State, cls: Nat, found: Found) -> Found:
    """The record that ``_attr_res_at`` gives."""
    match s:
        case At(_, Zeroes()):
            return found
        case At(epoch, Kept(other, then, record)):
            return Record(record) if kept(other == cls, then == epoch) else found


def filled(epoch: Nat, site: Site, cls: Nat, found: Found) -> Site:
    match found:
        case Nothing():
            return site
        case Record(record):
            return Kept(cls, epoch, record)


def after(s: State, m: Move) -> State:
    match m:
        case Change(epoch):
            match s:
                case At(_, site):
                    return At(epoch, site)
        case Call(cls, found):
            match s:
                case At(epoch, Zeroes()):
                    return At(epoch, filled(epoch, Zeroes(), cls, found))
                case At(epoch, Kept(other, then, record)):
                    return At(epoch, Kept(other, then, record) if kept(other == cls, then == epoch) else filled(
                        epoch, Kept(other, then, record), cls, found
                    ))


def run(s: State, moves: list[Move]) -> State:
    match moves:
        case []:
            return s
        case [m, *rest]:
            return run(after(s, m), rest)


def epoch_of(s: State) -> Nat:
    match s:
        case At(epoch, _):
            return epoch


# -- what is true of a record ----------------------------------------------------

def of_found(said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], cls: Nat, epoch: Nat, found: Found) -> Bool:
    """``said(cls)(epoch)(record)``: a lookup of the name in ``cls`` gave this record while the epoch was ``epoch``."""
    match found:
        case Nothing():
            return True
        case Record(record):
            return said(cls)(epoch)(record)


def of_site(said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], s: State) -> Bool:
    match s:
        case At(_, Zeroes()):
            return True
        case At(_, Kept(cls, then, record)):
            return said(cls)(then)(record)


def of_table(said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], s: State, moves: list[Move]) -> Bool:
    """The table gives each call a record of its class and of that time."""
    match moves:
        case []:
            return True
        case [Change(epoch), *rest]:
            return of_table(said, after(s, Change(epoch)), rest)
        case [Call(cls, found), *rest]:
            return of_found(said, cls, epoch_of(s), found) and of_table(said, after(s, Call(cls, found)), rest)


def one_call(
    said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], s: State, cls: Nat, found: Found, yes: Eq[of_site(said, s), True],
    true: Eq[of_found(said, cls, epoch_of(s), found), True],
) -> Eq[of_site(said, after(s, Call(cls, found))), True]:
    match s:
        case At(epoch, Zeroes()):
            match found:
                case Nothing():
                    return Refl()
                case Record(_):
                    return true
        case At(epoch, Kept(other, then, record)):
            if kept(other == cls, then == epoch):
                return yes
            match found:
                case Nothing():
                    return yes
                case Record(_):
                    return true


def one_change(said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], s: State, epoch: Nat, yes: Eq[of_site(said, s), True]) -> Eq[
    of_site(said, after(s, Change(epoch))), True
]:
    match s:
        case At(_, Zeroes()):
            return Refl()
        case At(_, Kept(_, _, _)):
            return yes


def always(
    said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], s: State, moves: list[Move], yes: Eq[of_site(said, s), True], true: Eq[of_table(said, s, moves), True],
) -> Eq[of_site(said, run(s, moves)), True]:
    match moves:
        case []:
            return yes
        case [Change(epoch), *rest]:
            return always(said, after(s, Change(epoch)), rest, one_change(said, s, epoch, yes), true)
        case [Call(cls, found), *rest]:
            here = of_found(said, cls, epoch_of(s), found)
            later = of_table(said, after(s, Call(cls, found)), rest)
            return always(
                said, after(s, Call(cls, found)), rest, one_call(said, s, cls, found, yes, band_left(here, later, true)), band_right(here, later, true),
            )


def both_same(a: Bool, b: Bool, yes: Eq[kept(a, b), True]) -> And[Eq[a, True], Eq[b, True]]:
    match a, b:
        case (True, True):
            return Both(Refl(), Refl())
        case (False, _):
            return not_both(False, yes, Refl())
        case (True, False):
            return not_both(False, yes, Refl())


def of_the_kept(
    said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], epoch: Nat, other: Nat, then: Nat, record: Nat, cls: Nat, found: Found,
    yes: Eq[said(other)(then)(record), True], true: Eq[of_found(said, cls, epoch, found), True],
    hit: Bool, same: Eq[kept(other == cls, then == epoch), hit],
) -> Eq[of_found(said, cls, epoch, Record(record) if hit else found), True]:
    match hit:
        case True:
            match both_same(other == cls, then == epoch, same):
                case Both(p, q):
                    match nat_eq_true(other, cls, p), nat_eq_true(then, epoch, q):
                        case (Refl(), Refl()):
                            return yes
        case False:
            return true


def of_the_place(
    said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], s: State, cls: Nat, found: Found, yes: Eq[of_site(said, s), True],
    true: Eq[of_found(said, cls, epoch_of(s), found), True],
) -> Eq[of_found(said, cls, epoch_of(s), answer(s, cls, found)), True]:
    match s:
        case At(epoch, Zeroes()):
            return true
        case At(epoch, Kept(other, then, record)):
            return of_the_kept(said, epoch, other, then, record, cls, found, yes, true, kept(other == cls, then == epoch), Refl())


def site_answers(
    said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], epoch: Nat, moves: list[Move], true: Eq[of_table(said, At(epoch, Zeroes()), moves), True],
    cls: Nat, found: Found, now: Eq[of_found(said, cls, epoch_of(run(At(epoch, Zeroes()), moves)), found), True],
) -> Eq[of_found(said, cls, epoch_of(run(At(epoch, Zeroes()), moves)), answer(run(At(epoch, Zeroes()), moves), cls, found)), True]:
    """The record that a call at the place gets is one of its class and of now, if those of the table are."""
    return of_the_place(said, run(At(epoch, Zeroes()), moves), cls, found, always(said, At(epoch, Zeroes()), moves, Refl(), true), now)


# -- the entries that a program calls --------------------------------------------

def field_answers(known: Bool, kind: Kind, bound: Bool, counted: Bool, own: Own, yes: Eq[decided(field_at(known, kind, bound, counted)), True]) -> Eq[
    field_at(known, kind, bound, counted), from_record(True, True, True, kind, bound, counted, own, False, False, False)
]:
    """If the entry for a value answers by itself, the lookup from the record gives the same."""
    match known, kind:
        case (True, Field()):
            match bound, counted:
                case (True, True):
                    return Refl()
                case (False, _):
                    return not_both(False, yes, Refl())
                case (True, False):
                    return not_both(False, yes, Refl())
        case (True, _):
            return not_both(False, yes, Refl())
        case (False, _):
            return not_both(False, yes, Refl())


def method_answers(known: Bool, kind: Kind, bound: Bool, bare: Bool, counted: Bool, yes: Eq[decided(method_at(known, kind, bare, counted)), True]) -> Eq[
    method_at(known, kind, bare, counted), from_record(True, True, True, kind, bound, counted, Lacks(), True, False, False)
]:
    """The same for a method. ``bare``: the instance has no dict of its own, or a lookup in it finds no such name."""
    match known, kind:
        case (True, Method()):
            match bare, counted:
                case (True, True):
                    return Refl()
                case (False, _):
                    return not_both(False, yes, Refl())
                case (True, False):
                    return not_both(False, yes, Refl())
        case (True, _):
            return not_both(False, yes, Refl())
        case (False, _):
            return not_both(False, yes, Refl())


def bound_answers(known: Bool, kind: Kind, bound: Bool, bare: Bool, made: Bool, yes: Eq[decided(bound_at(known, kind, bare, made)), True]) -> Eq[
    bound_at(known, kind, bare, made), from_record(True, True, True, kind, bound, made, Lacks(), False, False, False)
]:
    """The same for a method that is read and not called: a new one of the same function and the same instance."""
    match known, kind:
        case (True, Method()):
            match bare, made:
                case (True, True):
                    return Refl()
                case (False, _):
                    return not_both(False, yes, Refl())
                case (True, False):
                    return not_both(False, yes, Refl())
        case (True, _):
            return not_both(False, yes, Refl())
        case (False, _):
            return not_both(False, yes, Refl())


def receiver_follows_callable(previous: Bool, class_method: Bool) -> Eq[receiver_after_hit(previous, class_method, False), class_method]:
    """A cached instance callable clears the slot even after a bound call."""
    match class_method:
        case True:
            return Refl()
        case False:
            return Refl()


def wrapped_has_no_receiver(previous: Bool, class_method: Bool) -> Eq[receiver_after_hit(previous, class_method, True), False]:
    """The instance is no argument of a classmethod or a staticmethod."""
    return Refl()


def calls(callee: Callee) -> Bool:
    match callee:
        case ByLookup():
            return False
        case _:
            return True


def wrapped_answers(
    known: Bool, kind: Kind, bare: Bool, wrapper: Wrapper, function: Bool, yes: Eq[calls(wrapped_at(known, kind, bare, wrapper, function)), True],
) -> And[Eq[wrapped_at(known, kind, bare, wrapper, function), descriptor_calls(wrapper, True)], And[Eq[known, True], Eq[bare, True]]]:
    """A method in a wrapper: the record of now has it, the instance has nothing of that name, and the function gets
    the class or nothing, as from the descriptor."""
    match known, bare, kind:
        case (True, True, ClassValue(_)):
            match wrapper, function:
                case (OfClass(), True):
                    return Both(Refl(), Both(Refl(), Refl()))
                case (OfNobody(), True):
                    return Both(Refl(), Both(Refl(), Refl()))
                case (OfClass(), False):
                    return not_both(False, yes, Refl())
                case (OfNobody(), False):
                    return not_both(False, yes, Refl())
                case (OfGetter(), _):
                    return not_both(False, yes, Refl())
                case (AnotherValue(), _):
                    return not_both(False, yes, Refl())
        case (True, True, _):
            return not_both(False, yes, Refl())
        case (True, False, _):
            return not_both(False, yes, Refl())
        case (False, _, _):
            return not_both(False, yes, Refl())


def property_answers(
    known: Bool, described: Bool, wrapper: Wrapper, function: Bool, takes: Bool,
    yes: Eq[calls(property_at(known, described, wrapper, function, takes)), True],
) -> And[Eq[property_at(known, described, wrapper, function, takes), descriptor_calls(wrapper, True)], And[Eq[known, True], Eq[described, True]]]:
    """A property: the record of now says that the class has a data descriptor there, which comes before the
    instance's own, and its function gets the instance."""
    match known, described, wrapper, function, takes:
        case (True, True, OfGetter(), True, True):
            return Both(Refl(), Both(Refl(), Refl()))
        case (True, True, OfGetter(), False, _):
            return not_both(False, yes, Refl())
        case (True, True, OfGetter(), True, False):
            return not_both(False, yes, Refl())
        case (True, True, OfClass(), _, _):
            return not_both(False, yes, Refl())
        case (True, True, OfNobody(), _, _):
            return not_both(False, yes, Refl())
        case (True, True, AnotherValue(), _, _):
            return not_both(False, yes, Refl())
        case (True, False, _, _, _):
            return not_both(False, yes, Refl())
        case (False, _, _, _, _):
            return not_both(False, yes, Refl())


def own_of_kind(
    kind: Kind, bound: Bool, counted: Bool, called: Bool, missing: Bool, asks: Eq[asks_own(kind), True],
) -> Eq[own_at(True, True, True), from_record(True, True, True, kind, bound, counted, Has(), called, missing, False)]:
    match kind:
        case Field():
            return not_both(False, asks, Refl())
        case Method():
            return Refl()
        case Absent():
            return Refl()
        case ModuleAbsent():
            return Refl()
        case ClassValue(_):
            return Refl()
        case OtherKind():
            return not_both(False, asks, Refl())


def own_answers(
    known: Bool, kind: Kind, noted: Bool, there: Bool, bound: Bool, counted: Bool, called: Bool, missing: Bool,
    asks: Eq[asks_own(kind) if noted else True, True], yes: Eq[decided(own_at(known, noted, there)), True],
) -> Eq[own_at(known, noted, there), from_record(True, True, True, kind, bound, counted, Has(), called, missing, False)]:
    """A name of the instance's own dict, for an attribute that is read and for one that is called."""
    match known, noted, there:
        case (True, True, True):
            return own_of_kind(kind, bound, counted, called, missing, asks)
        case (False, _, _):
            return not_both(False, yes, Refl())
        case (True, False, _):
            return not_both(False, yes, Refl())
        case (True, True, False):
            return not_both(False, yes, Refl())


def yes_of[A: Type](said: And[Bool, A]) -> Bool:
    match said:
        case Both(yes, _):
            return yes


def entry_of_instance(
    same_class: Bool, same_epoch: Bool, method: Bool, same_code: Bool, free: Bool, bare: Bool, has: Bool, lacks: Bool,
    yes: Eq[yes_of(entry_at(True, True, False, False, same_class, same_epoch, method, same_code, free, bare)), True],
) -> Eq[
    entry_at(True, True, False, False, same_class, same_epoch, method, same_code, free, bare),
    entry_alone(True, True, False, False, True, same_code, free, False, has, lacks),
]:
    match same_class, same_epoch, method, same_code, free, bare:
        case (True, True, True, True, True, True):
            return Refl()
        case (False, _, _, _, _, _):
            return not_both(False, yes, Refl())
        case (True, False, _, _, _, _):
            return not_both(False, yes, Refl())
        case (True, True, False, _, _, _):
            return not_both(False, yes, Refl())
        case (True, True, True, False, _, _):
            return not_both(False, yes, Refl())
        case (True, True, True, True, False, _):
            return not_both(False, yes, Refl())
        case (True, True, True, True, True, False):
            return not_both(False, yes, Refl())


def entry_answers(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, same_class: Bool, same_epoch: Bool, method: Bool, same_code: Bool, free: Bool,
    bare: Bool, has: Bool, lacks: Bool,
    yes: Eq[yes_of(entry_at(address, plain, below, beyond, same_class, same_epoch, method, same_code, free, bare)), True],
) -> Eq[
    entry_at(address, plain, below, beyond, same_class, same_epoch, method, same_code, free, bare),
    entry_alone(address, plain, below, beyond, True, same_code, free, False, has, lacks),
]:
    """The question for the code of a method: a record of a method was found and the instance has no dict."""
    match address, plain, below, beyond:
        case (True, True, _, _):
            return entry_of_instance(same_class, same_epoch, method, same_code, free, bare, has, lacks, yes)
        case (True, False, False, False):
            return entry_of_instance(same_class, same_epoch, method, same_code, free, bare, has, lacks, yes)
        case (False, _, _, _):
            return not_both(False, yes, Refl())
        case (True, False, True, _):
            return not_both(False, yes, Refl())
        case (True, False, False, True):
            return not_both(False, yes, Refl())


def store_of_instance(
    same_class: Bool, same_epoch: Bool, field: Bool, bare: Bool,
    yes: Eq[yes_of(store_at(True, True, False, False, same_class, same_epoch, field, bare)), True],
) -> Eq[store_at(True, True, False, False, same_class, same_epoch, field, bare), set_named_alone(True, True, True, False, True, True, True, False)]:
    match same_class, same_epoch, field, bare:
        case (True, True, True, True):
            return Refl()
        case (False, _, _, _):
            return not_both(False, yes, Refl())
        case (True, False, _, _):
            return not_both(False, yes, Refl())
        case (True, True, False, _):
            return not_both(False, yes, Refl())
        case (True, True, True, False):
            return not_both(False, yes, Refl())


def store_answers(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, same_class: Bool, same_epoch: Bool, field: Bool, bare: Bool,
    yes: Eq[yes_of(store_at(address, plain, below, beyond, same_class, same_epoch, field, bare)), True],
) -> Eq[
    store_at(address, plain, below, beyond, same_class, same_epoch, field, bare),
    set_named_alone(address, plain, False if below else True, beyond, True, True, True, False),
]:
    """A store: the record of a field with the mark of a store was found, and no dict has the fields."""
    match address, plain, below, beyond:
        case (True, True, _, _):
            return store_of_instance(same_class, same_epoch, field, bare, yes)
        case (True, False, False, False):
            return store_of_instance(same_class, same_epoch, field, bare, yes)
        case (False, _, _, _):
            return not_both(False, yes, Refl())
        case (True, False, True, _):
            return not_both(False, yes, Refl())
        case (True, False, False, True):
            return not_both(False, yes, Refl())


def as_modelled() -> And[Eq[a_call_has_its_own_bytes(), True], And[Eq[the_head_has_what_a_lookup_reads(), True], Eq[nobody_else_writes(), True]]]:
    """A place has one name and one use, its bytes are its own, and they are written as ``after`` says."""
    return Both(Refl(), Both(Refl(), Refl()))
