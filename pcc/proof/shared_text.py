"""An object that texts share holds the text that was asked for.

A str is immutable, so the runtime gives one immortal object for all texts of
one ASCII character and one for all without characters, as CPython does.
``the_text_itself``: if it gives such an object, that holds the bytes that the
new str would have had. ``nothing_before`` and ``nothing_behind``: a
concatenation with an empty side has the text of the other side, whose object
it gives back.

``shared_text_source.py`` has the choice and what the objects hold.
"""
from __future__ import annotations

from pcc.proof.lists import append, append_nil
from pcc.proof.prelude import Eq, Refl, absurd
from pcc.proof.runtime import Bool, Nat, linear, rewrite
from pcc.proof.shared_text_source import holds, picked


def one_byte(byte: Nat, ascii_: Bool, answer: Eq[byte < 128, ascii_], given: Eq[(byte if ascii_ else 129) < 129, True]) -> Eq[
        holds(byte if ascii_ else 129), [byte]]:
    match ascii_:
        case True:
            return rewrite(answer, Refl())
        case False:
            return absurd(linear(given))


def the_text_itself(text: list[Nat], given: Eq[picked(text) < 129, True]) -> Eq[holds(picked(text)), text]:
    match text:
        case []:
            return Refl()
        case [byte, *rest]:
            match rest:
                case []:
                    return one_byte(byte, byte < 128, Refl(), given)
                case _:
                    return absurd(linear(given))


def nothing_before(text: list[Nat]) -> Eq[append([], text), text]:
    return Refl()


def nothing_behind(text: list[Nat]) -> Eq[append(text, []), text]:
    return append_nil(text)
