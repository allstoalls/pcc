"""A lookup of an attribute from the record of its class answers as the whole lookup.

``_attr_load_alone`` answers ``inst.name`` from the record that an earlier
lookup left for the class and the name. ``same_answer``: when it answers, the
lookup that it stands for gives the same. That lookup asks for a builtin
member, an exception member and ``__getattribute__`` first, and then does what
the record says. ``asked`` in the record says that those three gave nothing.
Their answers depend on the class and the name only and hold until the epoch
changes, which retires the record.

``attr_load_source.py`` has the new lookup, translated, and what the
translator checks of the old one and of the record: ``as_modelled``.

A record is found by its name. ``finds_the_name``: the loop that compares
eight bytes at a time, and then the rest with the terminator, says yes for the
same name and for no other.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_right, nat_eq_of_eq, nat_eq_true
from pcc.proof.attr_load_source import (
    Absent, Answer, Field, FieldValue, Function, Has, Kind, Lacks, Method, OtherKind, Own, OwnValue, SomethingElse, Undecided, Unsure,
    asked_is_noted_last, from_record, full_lookup_as_modelled, new_records_are_not_asked, of_kind, old_records_are_not_found,
)
from pcc.proof.collector_refinement import look
from pcc.proof.lists import append, length, same
from pcc.proof.orders import not_both
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, sym
from pcc.proof.runtime import Bool, Nat, Pi, linear


# -- the whole lookup ----------------------------------------------------------

def of_own_whole(own: Own, last: Answer) -> Answer:
    match own:
        case Has():
            return OwnValue()
        case Lacks():
            return last
        case Unsure():
            return SomethingElse()


def whole_record(kind: Kind, bound: Bool, own: Own, called: Bool) -> Answer:
    match kind:
        case Field():
            return FieldValue() if bound else SomethingElse()
        case Method():
            return of_own_whole(own, Function() if called else SomethingElse())
        case Absent():
            return of_own_whole(own, SomethingElse())
        case OtherKind():
            return SomethingElse()


def whole(member: Bool, exception: Bool, hook: Bool, kind: Kind, bound: Bool, own: Own, called: Bool) -> Answer:
    """py_instance_getattr, and py_instance_getattr_for_call where ``called``."""
    return SomethingElse() if member else SomethingElse() if exception else SomethingElse() if hook else whole_record(kind, bound, own, called)


def decided(answer: Answer) -> Bool:
    match answer:
        case Undecided():
            return False
        case _:
            return True


def of_kind_same(kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, yes: Eq[
    decided(of_kind(kind, bound, counted, own, called)), True
]) -> Eq[of_kind(kind, bound, counted, own, called), whole_record(kind, bound, own, called)]:
    match kind, bound, counted, own, called:
        case (Field(), True, True, _, _):
            return Refl()
        case (Field(), True, False, _, _):
            return not_both(False, yes, Refl())
        case (Field(), False, _, _, _):
            return not_both(False, yes, Refl())
        case (Method(), _, _, Has(), True):
            return Refl()
        case (Method(), _, True, Lacks(), True):
            return Refl()
        case (Method(), _, False, Lacks(), True):
            return not_both(False, yes, Refl())
        case (Method(), _, _, Unsure(), True):
            return not_both(False, yes, Refl())
        case (Method(), _, _, _, False):
            return not_both(False, yes, Refl())
        case (Absent(), _, _, Has(), _):
            return Refl()
        case (Absent(), _, _, Lacks(), _):
            return not_both(False, yes, Refl())
        case (Absent(), _, _, Unsure(), _):
            return not_both(False, yes, Refl())
        case (OtherKind(), _, _, _, _):
            return not_both(False, yes, Refl())


def same_answer(
    ready: Bool, found: Bool, asked: Bool, member: Bool, exception: Bool, hook: Bool,
    kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool,
    nothing: Pi[Eq[asked, True], lambda _: And[Eq[member, False], And[Eq[exception, False], Eq[hook, False]]]],
    yes: Eq[decided(from_record(ready, found, asked, kind, bound, counted, own, called)), True],
) -> Eq[from_record(ready, found, asked, kind, bound, counted, own, called), whole(member, exception, hook, kind, bound, own, called)]:
    """If the record's lookup answers, the whole lookup gives the same answer."""
    match ready, found, asked:
        case (True, True, True):
            match nothing(Refl()):
                case Both(Refl(), Both(Refl(), Refl())):
                    return of_kind_same(kind, bound, counted, own, called, yes)
        case (False, _, _):
            return not_both(False, yes, Refl())
        case (_, False, _):
            return not_both(False, yes, Refl())
        case (_, _, False):
            return not_both(False, yes, Refl())


def as_modelled() -> And[
    And[Eq[asked_is_noted_last(), True], Eq[new_records_are_not_asked(), True]],
    And[Eq[old_records_are_not_found(), True], Eq[full_lookup_as_modelled(), True]],
]:
    """The runtime does what ``whole`` and ``nothing`` say."""
    return Both(Both(Refl(), Refl()), Both(Refl(), Refl()))


# -- the name ------------------------------------------------------------------

def begins(text: list[Nat], memory: list[Nat]) -> Bool:
    """The memory begins with this text: what a comparison of so many bytes says."""
    match text, memory:
        case ([], _):
            return True
        case ([_, *_], []):
            return False
        case ([x, *rest], [y, *more]):
            return x == y and begins(rest, more)


def in_two_parts(a: list[Nat], b: list[Nat], x: list[Nat], y: list[Nat], alike: Eq[length(a), length(x)]) -> Eq[
    begins(append(a, b), append(x, y)), begins(a, x) and begins(b, y)
]:
    """Eight bytes and then the others are all the bytes: one round of the loop."""
    match a, x:
        case ([], []):
            return Refl()
        case ([], [_, *_]):
            return absurd(linear(alike))
        case ([_, *_], []):
            return absurd(linear(alike))
        case ([p, *rest], [q, *more]):
            if p == q:
                return in_two_parts(rest, b, more, y, linear(alike))
            return Refl()


def ended(text: list[Nat]) -> list[Nat]:
    return append(text, [0])


def no_zero(text: list[Nat]) -> Bool:
    match text:
        case []:
            return True
        case [x, *rest]:
            return (not (x == 0)) and no_zero(rest)


def stops(zero: Bool, rest: Bool, e: Eq[zero, True]) -> Eq[(not zero) and rest, False]:
    match e:
        case Refl():
            return Refl()


def zero_first(x: Nat, rest: Bool, fine: Eq[(not (x == 0)) and rest, True]) -> Eq[x == 0, False]:
    match look(x == 0):
        case Inl(e):
            return not_both((not (x == 0)) and rest, fine, stops(x == 0, rest, e))
        case Inr(e):
            return e


def tail_fine(x: Nat, rest: Bool, fine: Eq[(not (x == 0)) and rest, True]) -> Eq[rest, True]:
    return band_right(not (x == 0), rest, fine)


def first_differs(alike: Bool, rest: Bool, e: Eq[alike, False]) -> Eq[alike and rest, False]:
    match e:
        case Refl():
            return Refl()


def flipped(y: Nat, e: Eq[y == 0, False]) -> Eq[0 == y, False]:
    match look(0 == y):
        case Inl(yes):
            return not_both(y == 0, nat_eq_of_eq(y, 0, sym(nat_eq_true(0, y, yes))), e)
        case Inr(no):
            return no


def finds_the_name(record: list[Nat], name: list[Nat], beyond: list[Nat], a: Eq[no_zero(record), True], b: Eq[no_zero(name), True]) -> Eq[
    begins(ended(record), append(ended(name), beyond)), same(record, name)
]:
    """The bytes of the record's name and its terminator are at ``name`` exactly
    when the two names are the same, whatever stands behind the terminator."""
    match record, name:
        case ([], []):
            return Refl()
        case ([], [y, *more]):
            return first_differs(0 == y, True, flipped(y, zero_first(y, no_zero(more), b)))
        case ([x, *rest], []):
            return first_differs(x == 0, begins(ended(rest), beyond), zero_first(x, no_zero(rest), a))
        case ([x, *rest], [y, *more]):
            if x == y:
                return finds_the_name(rest, more, beyond, tail_fine(x, no_zero(rest), a), tail_fine(y, no_zero(more), b))
            return Refl()
