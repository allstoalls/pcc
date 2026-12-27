"""Right-to-left search over the valid starts of a nonempty separator.

The predicate says which byte offsets match. The encoding uses zero for a
miss and offset + 1 for a hit. Byte comparison and list ownership are
checked separately against the executable runtime.
"""
from __future__ import annotations

from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, impossible, linear, rewrite


def rightmost(count: Nat, matches: Fn[Nat, Bool]) -> Nat:
    match count:
        case 0:
            return 0
        case _:
            if matches(count - 1):
                return count
            return rightmost(count - 1, matches)


def greatest(count: Nat, matches: Fn[Nat, Bool], index: Nat,
             inside: Eq[index < count, True], hit: Eq[matches(index), True]) -> Eq[
    index < rightmost(count, matches), True
]:
    """Every match lies at or before the chosen start. A miss excludes them all."""
    match count:
        case 0:
            return absurd(linear(inside))
        case _:
            match known(matches(count - 1)):
                case Inl(yes):
                    return rewrite(yes, inside)
                case Inr(no):
                    match known(index < count - 1):
                        case Inl(earlier):
                            return rewrite(no, greatest(count - 1, matches, index, earlier, hit))
                        case Inr(last):
                            same: Eq[index, count - 1] = linear(inside, last)
                            conflict: Eq[True, False] = trans(sym(hit), trans(cong(matches, same), no))
                            return impossible(conflict)


def selected(count: Nat, matches: Fn[Nat, Bool], index: Nat,
             found: Eq[rightmost(count, matches), index + 1]) -> And[
    Eq[index < count, True], Eq[matches(index), True]
]:
    """A returned start is in range and actually matches."""
    match count:
        case 0:
            return absurd(linear(found))
        case _:
            match known(matches(count - 1)):
                case Inl(yes):
                    stop: Eq[rightmost(count, matches), count] = rewrite(yes, Refl())
                    same: Eq[index, count - 1] = linear(stop, found)
                    return Both(linear(same), trans(cong(matches, same), yes))
                case Inr(no):
                    step: Eq[rightmost(count, matches), rightmost(count - 1, matches)] = rewrite(no, Refl())
                    match selected(count - 1, matches, index, trans(sym(step), found)):
                        case Both(earlier, hit):
                            return Both(linear(earlier), hit)


def next_prefix(count: Nat, matches: Fn[Nat, Bool], index: Nat, width: Nat, end: Nat,
                positive: Eq[0 < width, True], starts: Eq[count + width, end + 1],
                found: Eq[rightmost(count, matches), index + 1]) -> And[
    Eq[index + width <= end, True], Eq[index < end, True]
]:
    """The suffix starts in bounds and the next prefix is strictly shorter."""
    match selected(count, matches, index, found):
        case Both(inside, hit):
            return Both(linear(inside, starts), linear(inside, starts, positive))
