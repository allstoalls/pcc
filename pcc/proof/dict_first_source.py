"""How a dict looks for a key, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_dict_first``. Do not edit: change the
runtime and write it again. ``room``, ``indices`` and ``entries`` say that the
dict has its tables, ``ix`` is what the index has at the first place, ``used``
and ``hashed`` that this is an entry and has the hash of the key. The entry's
key is the ``same`` object, is ``filled`` (not NULL), ``tagged`` or a ``text``;
``long``, ``empty`` and ``bytes`` compare the two texts: equal length, length 0,
equal bytes. For a key of another type the dict's own comparison finds the two
``alike``, or is ``unsure``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data, Int, negsuc, nonneg


class Kind(Data):
    """What is looked for: ``kind`` 1, 2, 3 and 4."""


@dataclass(frozen=True)
class Number(Kind):
    """A tagged integer."""


@dataclass(frozen=True)
class Text(Kind):
    """A str."""


@dataclass(frozen=True)
class Name(Kind):
    """The bytes of a str that need not exist as an object."""


@dataclass(frozen=True)
class Other(Kind):
    """An object of another type, whose hash the caller has."""


class Found(Data):
    pass


@dataclass(frozen=True)
class Entry(Found):
    """The entry ``ix`` has the key."""


@dataclass(frozen=True)
class Missing(Found):
    pass


@dataclass(frozen=True)
class Ask(Found):
    """Only code of the program can compare the two keys."""


@dataclass(frozen=True)
class Later(Found):
    """What the next round answers."""


class Where(Data):
    """Where the key could be put, as ``insert_slot`` has it."""


@dataclass(frozen=True)
class Nowhere(Where):
    pass


@dataclass(frozen=True)
class First(Where):
    """At the first place."""


@dataclass(frozen=True)
class Tombstone(Where):
    pass


def number(kind: Kind) -> Bool:
    match kind:
        case Number():
            return True
        case _:
            return False


def name(kind: Kind) -> Bool:
    match kind:
        case Name():
            return True
        case _:
            return False


def string(kind: Kind) -> Bool:
    match kind:
        case Text():
            return True
        case _:
            return False


def other(kind: Kind) -> Bool:
    match kind:
        case Other():
            return True
        case _:
            return False


def placed(ix: Int) -> Bool:
    match ix:
        case nonneg(_):
            return True
        case negsuc(_):
            return False


def free(ix: Int) -> Bool:
    """-1."""
    match ix:
        case nonneg(_):
            return False
        case negsuc(_):
            return ~ix == 0


def removed(ix: Int) -> Bool:
    """-2."""
    match ix:
        case nonneg(_):
            return False
        case negsuc(_):
            return ~ix == 1


def equal_texts(same: Bool, filled: Bool, long: Bool, empty: Bool, bytes: Bool) -> Bool:
    """``py_str_eq``."""
    return (True if same else (False if (not filled) else (False if False else (False if (not long) else (True if empty else bytes)))))


def key_is_there(kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool) -> Bool:
    """``_dict_key_is_there``."""
    return (((True if filled else False) if same else (False if (not string(kind)) else (False if ((not filled) or tagged) else (False if (not text) else (False if (not long) else (True if (empty or bytes) else False)))))) if (not name(kind)) else (False if ((not filled) or tagged) else (False if (not text) else (False if (not long) else (True if (empty or bytes) else False)))))


def rounds(room: Bool, indices: Bool, entries: Bool, ix: Int, used: Bool, hashed: Bool, kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool, alike: Bool, unsure: Bool) -> And[Found, Where]:
    """``_dict_probe_rounds``: its first round, or that it goes on to the next."""
    return (Both(Missing(), Nowhere()) if ((not room) or (not indices) or (not entries)) else (Both(Missing(), First()) if free(ix) else (Both(Later(), Nowhere()) if removed(ix) else (((Both(Entry(), Nowhere()) if ((not name(kind)) and same) else ((Both(Entry(), Nowhere()) if alike else (Both(Ask(), Nowhere()) if unsure else Both(Later(), Nowhere()))) if other(kind) else ((Both(Ask(), Nowhere()) if (not tagged) else Both(Later(), Nowhere())) if number(kind) else (((((Both(Entry(), Nowhere()) if (empty or bytes) else Both(Later(), Nowhere())) if long else Both(Later(), Nowhere())) if name(kind) else (Both(Entry(), Nowhere()) if equal_texts(same, filled, long, empty, bytes) else Both(Later(), Nowhere()))) if text else Both(Ask(), Nowhere())) if (not tagged) else Both(Later(), Nowhere()))))) if (filled and hashed) else Both(Later(), Nowhere())) if (placed(ix) and used) else Both(Later(), Nowhere())))))


def probe(room: Bool, indices: Bool, entries: Bool, ix: Int, used: Bool, hashed: Bool, kind: Kind, same: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool, alike: Bool, unsure: Bool) -> And[Found, Where]:
    """``_dict_probe_fast0``."""
    return (((((Both(Entry(), Nowhere()) if key_is_there(kind, same, filled, tagged, text, long, empty, bytes) else rounds(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure)) if hashed else rounds(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure)) if (placed(ix) and used) else rounds(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure)) if (indices and entries) else rounds(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure)) if room else rounds(room, indices, entries, ix, used, hashed, kind, same, filled, tagged, text, long, empty, bytes, alike, unsure))


def short_texts_are_two_words() -> Bool:
    """``pcc_memcmp`` answers 0 for 4 to 7 bytes when the first four and the last four are equal."""
    return True
