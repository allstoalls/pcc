"""The set of the ASCII characters of a string answers ``c in text`` as a search does.

``text[i] in _NAME_CHARS`` asks a string that never changes for one character
after the other. The runtime keeps a byte for each ASCII character of such a
string. ``as_searched``: the byte of a character is set exactly when the
character is in the string, for every string and every ASCII character. What
stood in the place before does not matter: it is cleared first.

``char_set_source.py`` has the two loops of ``_fill_char_set`` as the runtime
has them. A string of 257 bytes or more is searched as before. Premises: the
string stays and keeps its text, which the runtime asks of its flags, and only
one thread is there, so nobody reads a set that is half filled.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.char_set_source import cleared, filled, marked
from pcc.proof.generations import member
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, subst, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear, rewrite


def one_more(bits: Fn[Nat, Bool], byte: Nat, c: Nat, ascii: Eq[c < 128, True]) -> Eq[marked(bits, byte)(c), c == byte or bits(c)]:
    """A byte sets its own place and no other."""
    match known(byte < 128):
        case Inl(low):
            match known(c == byte):
                case Inl(yes):
                    return rewrite(low, rewrite(yes, Refl()))
                case Inr(no):
                    return rewrite(low, rewrite(no, Refl()))
        case Inr(high):
            match known(c == byte):
                case Inl(yes):
                    return absurd(linear(ascii, high, nat_eq_true(c, byte, yes)))
                case Inr(no):
                    return rewrite(high, rewrite(no, Refl()))


def exchanged(a: Bool, b: Bool, c: Bool) -> Eq[b or (a or c), (a or b) or c]:
    match a:
        case True:
            match b:
                case True:
                    return Refl()
                case False:
                    return Refl()
        case False:
            return Refl()


def grown(text: list[Nat], bits: Fn[Nat, Bool], c: Nat, ascii: Eq[c < 128, True]) -> Eq[filled(text, bits)(c), member(c, text) or bits(c)]:
    match text:
        case []:
            return Refl()
        case [byte, *rest]:
            later: Eq[filled(rest, marked(bits, byte))(c), member(c, rest) or marked(bits, byte)(c)] = grown(rest, marked(bits, byte), c, ascii)
            here: Eq[member(c, rest) or marked(bits, byte)(c), member(c, rest) or (c == byte or bits(c))] = subst(
                lambda b: Eq[member(c, rest) or marked(bits, byte)(c), member(c, rest) or b], one_more(bits, byte, c, ascii), Refl())
            return trans(later, trans(here, exchanged(c == byte, member(c, rest), bits(c))))


def nothing_more(b: Bool) -> Eq[b or False, b]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def as_searched(text: list[Nat], c: Nat, ascii: Eq[c < 128, True]) -> Eq[filled(text, cleared)(c), member(c, text)]:
    """What the set answers is what a search through the string finds."""
    return trans(grown(text, cleared, c, ascii), nothing_more(member(c, text)))
