"""A call that loads its method and keeps the operands in roots binds nothing and loses nothing.

``receiver.name(args)`` finds the method, evaluates the arguments and calls. For
a classmethod Python makes a bound method in between, which owns the class.
``py_load_method_roots`` gives the function in it, and the class a place in the
root of the result, which is empty until the call. What an argument does to the
object, or to the class and its methods, changes neither the function nor the
class that were found.

``same_words``: the function gets the words that it gets from the bound method.
``class_is_kept``: that root owns the class while the arguments are evaluated,
and it or another root of the collector does while the function runs. In the end
the root has the result, or nothing where the call raised, and the class has as
many references as before. Both hold with keywords too, which only their own call
takes (``named``). ``argument_raised``: so it has where the function was
never called. ``others_leave_it``: for any other method the root of the result
stays empty, which is how the call tells them apart.

``method_roots_source.py`` has the two functions of the runtime, translated. That
an argument changes none of the roots of the call, and that who has the root of
the result empties it after an exception, are premises; the compiler has both
from the operands of any call.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.method_call import Found, OfClass, OfInstances, OfNobody, words_by_two
from pcc.proof.method_roots_source import (
    CallHeld, CallHeldNamed, ClearHeld, ClearResult, CloseHeld, DropClass, EmptyResult, Event, FirstIsReceiver, FirstIsResult, HoldFunction, HoldMethod, Load,
    OpenHeld, PutHeld, PutResult, Refuse, TakeClass, Try, TryNamed, call, load,
)
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Data, Nat


class Word(Data):
    """What stands in a root."""


@dataclass(frozen=True)
class Null(Word):
    pass


@dataclass(frozen=True)
class TheClass(Word):
    pass


@dataclass(frozen=True)
class TheResult(Word):
    pass


class State(Data):
    pass


@dataclass(frozen=True)
class Wrong(State):
    """A word was overwritten or used that is not there, or let go of twice."""


@dataclass(frozen=True)
class Roots(State):
    """The root of the result and the other one, whether that is registered, and the references that the call has to the
    class. Each of them is let go of once."""

    result: Word
    held: Word
    registered: Bool
    references: Nat


def made(raised: Bool) -> Word:
    return Null() if raised else TheResult()


def take_class(state: State) -> State:
    match state:
        case Roots(Null(), held, registered, references):
            return Roots(TheClass(), held, registered, references + 1)
        case _:
            return Wrong()


def first_is_result(state: State) -> State:
    match state:
        case Roots(TheClass(), _, _, _):
            return state
        case _:
            return Wrong()


def put_result(state: State) -> State:
    """The function had the class from this root until now."""
    match state:
        case Roots(TheClass(), held, registered, references):
            return Roots(TheResult(), held, registered, references)
        case _:
            return Wrong()


def drop_class(state: State) -> State:
    """Only a class that stands in no root is let go of by its word."""
    match state:
        case Roots(TheResult(), Null(), registered, references):
            match references:
                case 0:
                    return Wrong()
                case _:
                    return Roots(TheResult(), Null(), registered, references - 1)
        case _:
            return Wrong()


def clear_result(state: State) -> State:
    match state:
        case Roots(TheClass(), held, registered, references):
            match references:
                case 0:
                    return Wrong()
                case _:
                    return Roots(Null(), held, registered, references - 1)
        case _:
            return Wrong()


def open_held(state: State) -> State:
    match state:
        case Roots(result, Null(), False, references):
            return Roots(result, Null(), True, references)
        case _:
            return Wrong()


def put_held(state: State) -> State:
    match state:
        case Roots(TheClass(), Null(), True, references):
            return Roots(TheClass(), TheClass(), True, references)
        case _:
            return Wrong()


def empty_result(state: State) -> State:
    """Nothing is let go of, so the other root has to have it."""
    match state:
        case Roots(TheClass(), TheClass(), registered, references):
            return Roots(Null(), TheClass(), registered, references)
        case _:
            return Wrong()


def call_held(raised: Bool, state: State) -> State:
    """The ordinary call wants an empty root for its result and the class in a registered one."""
    match state:
        case Roots(Null(), TheClass(), True, references):
            return Roots(made(raised), TheClass(), True, references)
        case _:
            return Wrong()


def clear_held(state: State) -> State:
    match state:
        case Roots(result, TheClass(), True, references):
            match references:
                case 0:
                    return Wrong()
                case _:
                    return Roots(result, Null(), True, references - 1)
        case _:
            return Wrong()


def close_held(state: State) -> State:
    match state:
        case Roots(result, Null(), True, references):
            return Roots(result, Null(), False, references)
        case _:
            return Wrong()


def step(event: Event, named: Bool, raised: Bool, state: State) -> State:
    """``named``: the call has keywords. ``raised``: the function has no result."""
    match event:
        case TakeClass():
            return take_class(state)
        case FirstIsResult():
            return first_is_result(state)
        case Try():
            return Wrong() if named else first_is_result(state)
        case TryNamed():
            return first_is_result(state) if named else Wrong()
        case PutResult():
            return Wrong() if raised else put_result(state)
        case DropClass():
            return drop_class(state)
        case ClearResult():
            return clear_result(state)
        case OpenHeld():
            return open_held(state)
        case PutHeld():
            return put_held(state)
        case EmptyResult():
            return empty_result(state)
        case CallHeld():
            return Wrong() if named else call_held(raised, state)
        case CallHeldNamed():
            return call_held(raised, state) if named else Wrong()
        case ClearHeld():
            return clear_held(state)
        case CloseHeld():
            return close_held(state)
        case Refuse():
            return Wrong()
        case HoldMethod():
            return state
        case HoldFunction():
            return state
        case Load():
            return state
        case FirstIsReceiver():
            return state


def after(events: list[Event], named: Bool, raised: Bool, state: State) -> State:
    match events:
        case []:
            return state
        case [event, *rest]:
            return after(rest, named, raised, step(event, named, raised, state))


def did(answer: And[Bool, list[Event]]) -> list[Event]:
    match answer:
        case Both(_, events):
            return events


def in_wrapper(found: Found) -> Bool:
    match found:
        case OfInstances():
            return False
        case _:
            return True


def of_class(found: Found) -> Bool:
    match found:
        case OfClass():
            return True
        case _:
            return False


def loads(found: Found, known: Bool, counted: Bool) -> list[Event]:
    """What the load does for what the class has. ``known``: the place has the record of it. Otherwise
    ``py_obj_load_method_at`` finds it, and gives a receiver for a function of the class only (``method_call.loaded``)."""
    return did(load(known and not in_wrapper(found), counted, known and in_wrapper(found), of_class(found), not in_wrapper(found)))


def words(events: list[Event], found: Found, instance: Nat, cls: Nat, given: list[Nat]) -> list[Nat]:
    """What the function gets. A callable that ``py_obj_load_method_at`` made of a classmethod is bound to the class."""
    match events:
        case []:
            return given
        case [event, *rest]:
            match event:
                case FirstIsReceiver():
                    return [instance, *given]
                case FirstIsResult():
                    return [cls, *given]
                case Load():
                    return [cls, *given] if of_class(found) else words(rest, found, instance, cls, given)
                case _:
                    return words(rest, found, instance, cls, given)


def same_words(found: Found, known: Bool, counted: Bool, instance: Nat, cls: Nat, given: list[Nat]) -> Eq[
    words(loads(found, known, counted), found, instance, cls, given), words_by_two(found, instance, cls, given)
]:
    match found, known, counted:
        case (OfInstances(), True, True):
            return Refl()
        case (OfInstances(), True, False):
            return Refl()
        case (OfInstances(), False, _):
            return Refl()
        case (OfClass(), True, _):
            return Refl()
        case (OfClass(), False, _):
            return Refl()
        case (OfNobody(), True, _):
            return Refl()
        case (OfNobody(), False, _):
            return Refl()


def start() -> State:
    return Roots(Null(), Null(), False, 0)


def found_class(counted: Bool) -> list[Event]:
    return loads(OfClass(), True, counted)


def class_is_kept(counted: Bool, named: Bool, pending: Bool, handled: Bool, raised: Bool) -> And[
    Eq[after(found_class(counted), named, raised, start()), Roots(TheClass(), Null(), False, 1)],
    Eq[
        after(append(found_class(counted), did(call(True, named, pending, handled, raised))), named, raised, start()),
        Roots(made(raised), Null(), False, 0),
    ],
]:
    match named, pending, handled, raised:
        case (True, True, _, True):
            return Both(Refl(), Refl())
        case (True, True, _, False):
            return Both(Refl(), Refl())
        case (True, False, True, True):
            return Both(Refl(), Refl())
        case (True, False, True, False):
            return Both(Refl(), Refl())
        case (True, False, False, True):
            return Both(Refl(), Refl())
        case (True, False, False, False):
            return Both(Refl(), Refl())
        case (False, True, _, True):
            return Both(Refl(), Refl())
        case (False, True, _, False):
            return Both(Refl(), Refl())
        case (False, False, True, True):
            return Both(Refl(), Refl())
        case (False, False, True, False):
            return Both(Refl(), Refl())
        case (False, False, False, True):
            return Both(Refl(), Refl())
        case (False, False, False, False):
            return Both(Refl(), Refl())


def argument_raised(counted: Bool, named: Bool) -> Eq[after(append(found_class(counted), [ClearResult()]), named, True, start()), start()]:
    return Refl()


def others_leave_it(known: Bool, counted: Bool, named: Bool, raised: Bool) -> And[
    Eq[after(loads(OfInstances(), known, counted), named, raised, start()), start()],
    Eq[after(loads(OfNobody(), known, counted), named, raised, start()), start()],
]:
    match known, counted:
        case (True, True):
            return Both(Refl(), Refl())
        case (True, False):
            return Both(Refl(), Refl())
        case (False, _):
            return Both(Refl(), Refl())


def not_found_leaves_it(counted: Bool, named: Bool, raised: Bool) -> Eq[after(loads(OfClass(), False, counted), named, raised, start()), start()]:
    """Nor does a classmethod that the place does not know: it comes as a bound method."""
    return Refl()
