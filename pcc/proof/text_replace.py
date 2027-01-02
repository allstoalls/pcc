"""``str.replace`` writes what a walk over the text, one byte after the other, gives.

``as_byte_by_byte``: ``walk`` is what ``str.replace`` means. At a place where
``old`` stands it gives ``new`` and goes on behind it, and gives the byte of
any other place. The runtime copies the bytes between two places at once and
gives the same text. ``second_pass``: it counts the places first, and writing
as many pieces as it counted writes all. ``its_size``: the pieces fill the
size that it asks memory for and no more. ``one_round_less``: without a limit
it stops by itself, as a limit of as many matches as there are bytes is none.

``found_first``: the search goes from one first letter of ``old`` to the next
and compares the rest there, which finds the first place of the whole.
``never_turned_away``: the search asks first whether its bounds are good, and
they are in every call that ``str.replace`` makes, as ``left_behind`` says that
the bytes behind a place are never fewer than none.

``text_replace_source.py`` has the loops as the runtime runs them. That memchr
finds the first byte, that memcmp compares bytes and that memmove copies them
are premises.
"""
from __future__ import annotations

from pcc.proof.arithmetic import monus_at_most, monus_back, suc_mul
from pcc.proof.lists import append, length, length_append
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, cong, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, linear, nonneg, rewrite, suc
from pcc.proof.text_replace_source import copy, count, first, pieces, seek, turned_away


def walk(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, fuel: Nat, left: Nat, at: Nat, size: Nat) -> list[Nat]:
    """``fuel`` steps from ``at`` with ``left`` matches to take: what ``str.replace`` means."""
    match fuel:
        case 0:
            return []
        case _:
            match size:
                case 0:
                    return []
                case _:
                    match left:
                        case 0:
                            return [text(at), *walk(text, new, hit, w, fuel - 1, 0, at + 1, size - 1)]
                        case _:
                            if suc(w) <= size and hit(at):
                                return append(new, walk(text, new, hit, w, fuel - 1, left - 1, at + suc(w), monus(size, suc(w))))
                            return [text(at), *walk(text, new, hit, w, fuel - 1, left, at + 1, size - 1)]


def missed(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat,
           none: Eq[first(hit, at, monus(size, w)) < monus(size, w), False]) -> Eq[pieces(text, new, hit, w, left, at, size), copy(text, at, size)]:
    match left:
        case 0:
            return Refl()
        case _:
            return rewrite(none, Refl())


def nowhere(hit: Fn[Nat, Bool], at: Nat, places: Nat, none: Eq[places, 0]) -> Eq[first(hit, at, places) < places, False]:
    return subst(lambda p: Eq[first(hit, at, p) < p, False], sym(none), Refl())


def one_more(size: Nat, w: Nat, fits: Eq[suc(w) <= suc(size), True]) -> Eq[monus(suc(size), w), suc(monus(size, w))]:
    match w:
        case 0:
            return Refl()
        case _:
            match size:
                case 0:
                    return absurd(linear(fits))
                case _:
                    return one_more(size - 1, w - 1, linear(fits))


def too_short(size: Nat, w: Nat, short: Eq[suc(w) <= size, False]) -> Eq[monus(size, w), 0]:
    match size:
        case 0:
            match w:
                case 0:
                    return Refl()
                case _:
                    return Refl()
        case _:
            match w:
                case 0:
                    return absurd(linear(short))
                case _:
                    return too_short(size - 1, w - 1, linear(short))


def same_end(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, size: Nat, front: list[Nat],
             a: Nat, b: Nat, c: Nat, d: Nat, place: Eq[a, b], gone: Eq[c, d]) -> Eq[
        append(front, append(new, pieces(text, new, hit, w, left, a, monus(size, c)))),
        append(front, append(new, pieces(text, new, hit, w, left, b, monus(size, d))))]:
    match place, gone:
        case Refl(), Refl():
            return Refl()


def next_byte(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat,
              no: Eq[hit(at), False], fits: Eq[suc(w) <= suc(size), True]) -> Eq[
        pieces(text, new, hit, w, left, at, suc(size)), [text(at), *pieces(text, new, hit, w, left, at + 1, size)]]:
    """Without a match at ``at``, its byte comes first and the rest is as from the next place."""
    match left:
        case 0:
            return Refl()
        case _:
            wide: Eq[monus(suc(size), w), suc(monus(size, w))] = one_more(size, w, fits)
            later: Eq[first(hit, at, monus(suc(size), w)), suc(first(hit, at + 1, monus(size, w)))] = rewrite(wide, rewrite(no, Refl()))
            match known(first(hit, at + 1, monus(size, w)) < monus(size, w)):
                case Inl(yes):
                    here: Eq[first(hit, at, monus(suc(size), w)) < monus(suc(size), w), True] = linear(wide, later, yes)
                    return rewrite(here, rewrite(yes, rewrite(later, cong(lambda rest: [text(at), *rest], same_end(
                        text, new, hit, w, left - 1, size, copy(text, at + 1, first(hit, at + 1, monus(size, w))),
                        at + suc(first(hit, at + 1, monus(size, w))) + suc(w), at + 1 + first(hit, at + 1, monus(size, w)) + suc(w),
                        suc(first(hit, at + 1, monus(size, w))) + w, first(hit, at + 1, monus(size, w)) + suc(w), linear(), linear())))))
                case Inr(none):
                    gone: Eq[first(hit, at, monus(suc(size), w)) < monus(suc(size), w), False] = linear(wide, later, none)
                    return rewrite(gone, rewrite(none, Refl()))


def at_once(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat,
            yes: Eq[hit(at), True], fits: Eq[suc(w) <= suc(size), True]) -> Eq[
        pieces(text, new, hit, w, suc(left), at, suc(size)), append(new, pieces(text, new, hit, w, left, at + suc(w), monus(suc(size), suc(w))))]:
    wide: Eq[monus(suc(size), w), suc(monus(size, w))] = one_more(size, w, fits)
    here: Eq[first(hit, at, monus(suc(size), w)), 0] = rewrite(wide, rewrite(yes, Refl()))
    there: Eq[first(hit, at, monus(suc(size), w)) < monus(suc(size), w), True] = linear(wide, here)
    return rewrite(there, rewrite(here, same_end(text, new, hit, w, left, suc(size), [], at + 0 + suc(w), at + suc(w), 0 + suc(w), suc(w), linear(), linear())))


def nothing(w: Nat) -> Eq[monus(0, w), 0]:
    match w:
        case 0:
            return Refl()
        case _:
            return Refl()


def as_byte_by_byte(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, fuel: Nat, left: Nat, at: Nat, size: Nat,
                    enough: Eq[size <= fuel, True]) -> Eq[walk(text, new, hit, w, fuel, left, at, size), pieces(text, new, hit, w, left, at, size)]:
    """The pieces between the places of ``old`` are what one byte after the other gives."""
    match fuel:
        case 0:
            match size:
                case 0:
                    return sym(missed(text, new, hit, w, left, at, 0, nowhere(hit, at, monus(0, w), nothing(w))))
                case _:
                    return absurd(linear(enough))
        case _:
            match size:
                case 0:
                    return sym(missed(text, new, hit, w, left, at, 0, nowhere(hit, at, monus(0, w), nothing(w))))
                case _:
                    match left:
                        case 0:
                            return cong(lambda rest: [text(at), *rest], as_byte_by_byte(text, new, hit, w, fuel - 1, 0, at + 1, size - 1, linear(enough)))
                        case _:
                            match known(suc(w) <= size):
                                case Inr(short):
                                    none = too_short(size, w, short)
                                    fewer = too_short(size - 1, w, linear(short))
                                    rest = trans(as_byte_by_byte(text, new, hit, w, fuel - 1, left, at + 1, size - 1, linear(enough)),
                                                 missed(text, new, hit, w, left, at + 1, size - 1, nowhere(hit, at + 1, monus(size - 1, w), fewer)))
                                    return rewrite(short, trans(cong(lambda more: [text(at), *more], rest),
                                                                sym(missed(text, new, hit, w, left, at, size, nowhere(hit, at, monus(size, w), none)))))
                                case Inl(fits):
                                    match known(hit(at)):
                                        case Inl(yes):
                                            return rewrite(fits, rewrite(yes, trans(
                                                cong(lambda rest: append(new, rest), as_byte_by_byte(
                                                    text, new, hit, w, fuel - 1, left - 1, at + suc(w), monus(size, suc(w)), linear(enough, monus_at_most(size - 1, w)))),
                                                sym(at_once(text, new, hit, w, left - 1, at, size - 1, yes, fits)))))
                                        case Inr(no):
                                            return rewrite(fits, rewrite(no, trans(
                                                cong(lambda more: [text(at), *more], as_byte_by_byte(text, new, hit, w, fuel - 1, left, at + 1, size - 1, linear(enough))),
                                                sym(next_byte(text, new, hit, w, left, at, size - 1, no, fits)))))


def room(size: Nat, w: Nat, k: Nat, yes: Eq[k < monus(size, w), True]) -> Eq[k + suc(w) <= size, True]:
    match size:
        case 0:
            return absurd(linear(yes, nothing(w)))
        case _:
            match w:
                case 0:
                    return linear(yes)
                case _:
                    return linear(room(size - 1, w - 1, k, yes))


def never_turned_away(size: Nat, w: Nat) -> Eq[turned_away(0, nonneg(size), nonneg(suc(w)), 1), False]:
    return Refl()


def left_behind(size: Nat, w: Nat, k: Nat, yes: Eq[k < monus(size, w), True]) -> Eq[
        nonneg(size) - nonneg(k + suc(w)), nonneg(monus(size, k + suc(w)))]:
    """What ``s_len - read`` is behind a place of ``old``: the number of the model, which is not negative."""
    return linear(monus_back(size, k + suc(w), room(size, w, k, yes)))


def second_pass(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> Eq[
        pieces(text, new, hit, w, count(hit, w, left, at, size), at, size), pieces(text, new, hit, w, left, at, size)]:
    """Writing as many pieces as were counted writes all of them."""
    match left:
        case 0:
            return Refl()
        case _:
            k = first(hit, at, monus(size, w))
            match known(first(hit, at, monus(size, w)) < monus(size, w)):
                case Inr(none):
                    return rewrite(none, Refl())
                case Inl(yes):
                    return rewrite(yes, rewrite(yes, cong(lambda rest: append(copy(text, at, first(hit, at, monus(size, w))), append(new, rest)), second_pass(
                        text, new, hit, w, left - 1, at + k + suc(w), monus(size, k + suc(w))))))


def one_round_less(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat, enough: Eq[size <= left, True]) -> Eq[
        pieces(text, new, hit, w, suc(left), at, size), pieces(text, new, hit, w, left, at, size)]:
    """No text has more places of ``old`` than bytes, so a limit from there on is none."""
    k = first(hit, at, monus(size, w))
    match known(first(hit, at, monus(size, w)) < monus(size, w)):
        case Inr(none):
            return rewrite(none, sym(missed(text, new, hit, w, left, at, size, none)))
        case Inl(yes):
            match left:
                case 0:
                    return absurd(linear(yes, enough, monus_at_most(size, w)))
                case _:
                    shorter: Eq[monus(size, k + suc(w)) <= left - 1, True] = linear(yes, enough, monus_at_most(size, w), monus_back(size, k + suc(w), room(size, w, k, yes)))
                    return rewrite(yes, cong(lambda rest: append(copy(text, at, first(hit, at, monus(size, w))), append(new, rest)), one_round_less(
                        text, new, hit, w, left - 1, at + k + suc(w), monus(size, k + suc(w)), shorter)))


def copied(text: Fn[Nat, Nat], at: Nat, size: Nat) -> Eq[length(copy(text, at, size)), size]:
    match size:
        case 0:
            return Refl()
        case _:
            return cong(lambda n: suc(n), copied(text, at + 1, size - 1))


def its_size(text: Fn[Nat, Nat], new: list[Nat], hit: Fn[Nat, Bool], w: Nat, left: Nat, at: Nat, size: Nat) -> Eq[
        length(pieces(text, new, hit, w, left, at, size)) + count(hit, w, left, at, size) * suc(w), size + count(hit, w, left, at, size) * length(new)]:
    """The new text has the size that is asked for: what is written ends where its memory does."""
    match left:
        case 0:
            return linear(copied(text, at, size))
        case _:
            match known(first(hit, at, monus(size, w)) < monus(size, w)):
                case Inr(none):
                    return rewrite(none, linear(copied(text, at, size)))
                case Inl(yes):
                    k = first(hit, at, monus(size, w))
                    there = pieces(text, new, hit, w, left - 1, at + k + suc(w), monus(size, k + suc(w)))
                    more = count(hit, w, left - 1, at + k + suc(w), monus(size, k + suc(w)))
                    return rewrite(yes, linear(
                        length_append(copy(text, at, k), append(new, there)), length_append(new, there), copied(text, at, k),
                        its_size(text, new, hit, w, left - 1, at + k + suc(w), monus(size, k + suc(w))),
                        monus_back(size, k + suc(w), room(size, w, k, yes)), suc_mul(more, suc(w)), suc_mul(more, length(new))))


def both_there(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool]) -> Fn[Nat, Bool]:
    return lambda at: letter(at) and rest(at)


def no_letter(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool], at: Nat, places: Nat, none: Eq[first(letter, at, places) < places, False]) -> Eq[
        first(both_there(letter, rest), at, places), places]:
    match places:
        case 0:
            return Refl()
        case _:
            match known(letter(at)):
                case Inl(yes):
                    return absurd(linear(none, subst(lambda b: Eq[first(letter, at, places), 0 if b else suc(first(letter, at + 1, places - 1))], yes, Refl())))
                case Inr(no):
                    here: Eq[first(letter, at, places), suc(first(letter, at + 1, places - 1))] = rewrite(no, Refl())
                    return rewrite(no, cong(lambda n: suc(n), no_letter(letter, rest, at + 1, places - 1, linear(here, none))))


def whole(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool], at: Nat, places: Nat, there: Eq[first(letter, at, places) < places, True],
          yes: Eq[rest(at + first(letter, at, places)), True]) -> Eq[first(both_there(letter, rest), at, places), first(letter, at, places)]:
    match places:
        case 0:
            return absurd(linear(there))
        case _:
            match known(letter(at)):
                case Inl(here):
                    zero: Eq[first(letter, at, places), 0] = rewrite(here, Refl())
                    same: Eq[rest(at), True] = subst(lambda k: Eq[rest(at + k), True], zero, yes)
                    return rewrite(here, rewrite(same, Refl()))
                case Inr(no):
                    more: Eq[first(letter, at, places), suc(first(letter, at + 1, places - 1))] = rewrite(no, Refl())
                    place: Eq[at + first(letter, at, places), at + 1 + first(letter, at + 1, places - 1)] = linear(more)
                    return rewrite(no, cong(lambda n: suc(n), whole(
                        letter, rest, at + 1, places - 1, linear(more, there), subst(lambda n: Eq[rest(n), True], place, yes))))


def not_whole(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool], at: Nat, places: Nat, there: Eq[first(letter, at, places) < places, True],
              no: Eq[rest(at + first(letter, at, places)), False]) -> Eq[
        first(both_there(letter, rest), at, places),
        suc(first(letter, at, places)) + first(both_there(letter, rest), suc(at + first(letter, at, places)), monus(places, suc(first(letter, at, places))))]:
    match places:
        case 0:
            return absurd(linear(there))
        case _:
            match known(letter(at)):
                case Inl(here):
                    zero: Eq[first(letter, at, places), 0] = rewrite(here, Refl())
                    other: Eq[rest(at), False] = subst(lambda k: Eq[rest(at + k), False], zero, no)
                    return rewrite(here, rewrite(other, linear()))
                case Inr(gone):
                    more: Eq[first(letter, at, places), suc(first(letter, at + 1, places - 1))] = rewrite(gone, Refl())
                    place: Eq[at + first(letter, at, places), at + 1 + first(letter, at + 1, places - 1)] = linear(more)
                    later = not_whole(letter, rest, at + 1, places - 1, linear(more, there), subst(lambda n: Eq[rest(n), False], place, no))
                    k = first(letter, at + 1, places - 1)
                    start: Eq[suc(at + 1 + k), suc(at + suc(k))] = linear()
                    moved = cong(lambda p: first(both_there(letter, rest), p, monus(places - 1, suc(k))), start)
                    return rewrite(gone, linear(later, moved))


def found_first(letter: Fn[Nat, Bool], rest: Fn[Nat, Bool], rounds: Nat, at: Nat, places: Nat, enough: Eq[places <= rounds, True]) -> Eq[
        seek(letter, rest, rounds, at, places), first(both_there(letter, rest), at, places)]:
    """Asking only where the first byte stands finds the first place of the whole."""
    match rounds:
        case 0:
            match places:
                case 0:
                    return Refl()
                case _:
                    return absurd(linear(enough))
        case _:
            match known(first(letter, at, places) < places):
                case Inr(none):
                    return rewrite(none, sym(no_letter(letter, rest, at, places, none)))
                case Inl(there):
                    match known(rest(at + first(letter, at, places))):
                        case Inl(yes):
                            return rewrite(there, rewrite(yes, sym(whole(letter, rest, at, places, there, yes))))
                        case Inr(no):
                            return rewrite(there, rewrite(no, trans(
                                cong(lambda n: suc(first(letter, at, places)) + n, found_first(
                                    letter, rest, rounds - 1, suc(at + first(letter, at, places)), monus(places, suc(first(letter, at, places))), linear(enough, there, monus_back(places, suc(first(letter, at, places)), linear(there))))),
                                sym(not_whole(letter, rest, at, places, there, no)))))
