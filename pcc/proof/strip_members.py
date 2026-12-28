"""The table of ``str.strip`` has exactly the ASCII characters of its argument.

``same_members``: a side takes one byte for a character that the text has and
none for another, whatever the text holds.
"""
from __future__ import annotations

from pcc.proof.collector_refinement import differ, look
from pcc.proof.prelude import Eq, Inl, Inr, Refl, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear
from pcc.proof.strip_members_source import members, nothing, put, taken


def among(text: list[Nat], byte: Nat) -> Bool:
    match text:
        case []:
            return False
        case [first, *rest]:
            return True if byte == first else among(rest, byte)


def once(a: Bool, b: Bool, rest: Nat) -> Eq[1 if b else (1 if a else rest), 1 if (True if a else b) else rest]:
    if a:
        if b:
            return Refl()
        return Refl()
    return Refl()


def has(table: Fn[Nat, Nat], text: list[Nat], byte: Nat, ascii_: Eq[byte < 128, True]) -> Eq[
    members(table, text)(byte), 1 if among(text, byte) else table(byte)
]:
    match text:
        case []:
            return Refl()
        case [first, *rest]:
            after = put(table, first) if first < 128 else table
            later = has(after, rest, byte, ascii_)
            match look(first < 128):
                case Inl(here):
                    stored: Eq[after(byte), 1 if byte == first else table(byte)] = subst(
                        lambda b: Eq[(put(table, first) if b else table)(byte), 1 if byte == first else table(byte)], sym(here), Refl())
                    whole = subst(lambda n: Eq[members(after, rest)(byte), 1 if among(rest, byte) else n], stored, later)
                    return trans(whole, once(byte == first, among(rest, byte), table(byte)))
                case Inr(wide):
                    kept: Eq[after(byte), table(byte)] = subst(lambda b: Eq[(put(table, first) if b else table)(byte), table(byte)], sym(wide), Refl())
                    whole = subst(lambda n: Eq[members(after, rest)(byte), 1 if among(rest, byte) else n], kept, later)
                    other: Eq[byte == first, False] = differ(byte, first, lambda e: linear(ascii_, wide, e))
                    return trans(whole, subst(lambda b: Eq[1 if among(rest, byte) else table(byte), 1 if (True if b else among(rest, byte)) else table(byte)],
                                              sym(other), Refl()))


def same_members(text: list[Nat], byte: Nat, ascii_: Eq[byte < 128, True]) -> Eq[taken(text, byte), 1 if among(text, byte) else 0]:
    return has(nothing, text, byte, ascii_)
