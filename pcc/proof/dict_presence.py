"""Whether a dict has a key, without a reference to the value.

``key in d`` was a lookup: it took a reference to the value and gave it back.
``py_dict_contains`` ends where the probe of the table does.

``same_answer``: after the same probe both say the same, and where the probe
cannot tell, both leave the question to the rooted lookup. Where the old way
did so only because another thread's count kept it from the value, that lookup
finds the entry that the probe found. ``only_reads``: the new way does nothing
else. ``given_back``: the old way left the count of the value as it was, and
the value has another owner, the dict, so that nothing was freed either.
``dict_presence_source.py`` has both as the runtime has them.

Both ask ``pcc_gc_counts_alone`` first: nothing changes the table between the
probe and the read of the value (``sole_thread.py``).
"""
from __future__ import annotations

from pcc.proof.dict_presence_source import Answer, Ask, Event, No, Up, Yes, found, has
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, linear


def told(way: And[Answer, list[Event]], rooted: Bool) -> Bool:
    """What the program sees, where the rooted lookup says ``rooted``."""
    match way:
        case Both(answer, events):
            match answer:
                case Yes():
                    return True
                case No():
                    return False
                case Ask():
                    return rooted


def rooted(entry: Bool, bound: Bool, other: Bool) -> Bool:
    """The rooted lookup finds the entry too; the rest is its own to say."""
    return True if entry and bound else other


def same_answer(entry: Bool, absent: Bool, room: Bool, bound: Bool, small: Bool, counted: Bool, other: Bool) -> Eq[
    told(has(entry, absent, room, bound), rooted(entry, bound, other)),
    told(found(entry, absent, room, bound, small, counted), rooted(entry, bound, other)),
]:
    if entry:
        if bound:
            if small:
                return Refl()
            if counted:
                return Refl()
            return Refl()
        return Refl()
    if absent:
        if room:
            return Refl()
        return Refl()
    return Refl()


def steps(way: And[Answer, list[Event]]) -> list[Event]:
    match way:
        case Both(answer, events):
            return events


def only_reads(entry: Bool, absent: Bool, room: Bool, bound: Bool) -> Eq[steps(has(entry, absent, room, bound)), []]:
    if entry:
        if bound:
            return Refl()
        return Refl()
    if absent:
        if room:
            return Refl()
        return Refl()
    return Refl()


def owners(events: list[Event], before: Nat) -> Nat:
    match events:
        case []:
            return before
        case [Up(), *rest]:
            return owners(rest, before) + 1


def given_back(absent: Bool, room: Bool, others: Nat) -> Eq[
    owners(steps(found(True, absent, room, True, False, True)), others + 1) - 1, others + 1
]:
    """The dict and ``others`` own a counted value, and py_decref ends what the lookup took."""
    return linear()
