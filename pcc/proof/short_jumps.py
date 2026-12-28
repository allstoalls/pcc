"""A jump that was made short reaches its target when all jumps are decided.

The assembler judges a jump while others are still long. ``in_order``: taking
bytes out of jumps keeps the order of all places, so nothing lands on anything
else. ``still_ahead`` and ``still_behind``: once a target is near enough for
one signed byte it stays so, whichever jumps get short later, and the byte
that is written then, the difference of the two moved places, is in range.

A place is the start or end of an instruction, never inside a jump
(``outside``), and jumps do not overlap (``apart``).
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, both, monus_back, nat_eq_true
from pcc.proof.collector_refinement import look
from pcc.proof.prelude import Both, Eq, Inl, Inr, Refl, absurd, monus, subst, sym
from pcc.proof.runtime import Bool, Nat, impossible, linear
from pcc.proof.short_jumps_source import Done, Jump, Jumps, given, moved, near_ahead, near_behind, saving


def apart(jumps: Jumps, since: Nat) -> Bool:
    """The jumps start from ``since`` on, one after the other, and each is at least as long as a short one."""
    match jumps:
        case Done():
            return True
        case Jump(start, end, _, rest):
            return since <= start and (start + 2 <= end and apart(rest, end))


def outside(jumps: Jumps, position: Nat) -> Bool:
    """The position is not inside a jump."""
    match jumps:
        case Done():
            return True
        case Jump(start, end, _, rest):
            return (True if end <= position else position <= start) and outside(rest, position)


def further(jumps: Jumps, later: Jumps) -> Bool:
    """``later`` has the same jumps, and those that are short are short there too."""
    match jumps:
        case Done():
            match later:
                case Done():
                    return True
                case Jump(_, _, _, _):
                    return False
        case Jump(start, end, short, rest):
            match later:
                case Done():
                    return False
                case Jump(start2, end2, short2, rest2):
                    return start == start2 and (end == end2 and ((short2 if short else True) and further(rest, rest2)))


def counted(before: Bool, short: Bool, n: Nat, p: Eq[before, True]) -> Eq[n if before and short else 0, n if short else 0]:
    match sym(p):
        case Refl():
            return Refl()


def skipped(before: Bool, short: Bool, n: Nat, p: Eq[before, False]) -> Eq[n if before and short else 0, 0]:
    match sym(p):
        case Refl():
            return Refl()


def at_most(short: Bool, n: Nat) -> Eq[(n if short else 0) <= n, True]:
    if short:
        return linear()
    return linear()


def as_much(short: Bool, short2: Bool, n: Nat, p: Eq[short2 if short else True, True]) -> Eq[(n if short else 0) <= (n if short2 else 0), True]:
    if short:
        match sym(p):
            case Refl():
                return linear()
    return linear()


def nothing_before(jumps: Jumps, since: Nat, position: Nat, order: Eq[apart(jumps, since), True], behind: Eq[position <= since, True]) -> Eq[
    given(jumps, position), 0
]:
    match jumps:
        case Done():
            return Refl()
        case Jump(start, end, short, rest):
            first = band_left(since <= start, start + 2 <= end and apart(rest, end), order)
            tail = band_right(since <= start, start + 2 <= end and apart(rest, end), order)
            size = band_left(start + 2 <= end, apart(rest, end), tail)
            later = nothing_before(rest, end, position, band_right(start + 2 <= end, apart(rest, end), tail), linear(behind, first, size))
            match look(start < position):
                case Inl(before):
                    return absurd(linear(before, behind, first))
                case Inr(after):
                    return linear(skipped(start < position, short, saving(start, end), after), later)


def room(jumps: Jumps, since: Nat, position: Nat, order: Eq[apart(jumps, since), True], ahead: Eq[since <= position, True],
         place: Eq[outside(jumps, position), True]) -> Eq[given(jumps, position) + since <= position, True]:
    """The jumps between two places do not give up more bytes than there are."""
    match jumps:
        case Done():
            return linear(ahead)
        case Jump(start, end, short, rest):
            first = band_left(since <= start, start + 2 <= end and apart(rest, end), order)
            tail = band_right(since <= start, start + 2 <= end and apart(rest, end), order)
            size = band_left(start + 2 <= end, apart(rest, end), tail)
            others = band_right(start + 2 <= end, apart(rest, end), tail)
            here = band_left(True if end <= position else position <= start, outside(rest, position), place)
            there = band_right(True if end <= position else position <= start, outside(rest, position), place)
            match look(end <= position):
                case Inl(whole):
                    later = room(rest, end, position, others, whole, there)
                    span = monus_back(end, start, linear(size))
                    less = monus_back(monus(end, start), 2, linear(size, span))
                    own = counted(start < position, short, saving(start, end), linear(whole, size))
                    return linear(own, at_most(short, saving(start, end)), later, span, less, first)
                case Inr(split):
                    front = subst(lambda b: Eq[True if b else position <= start, True], split, here)
                    zero = nothing_before(rest, end, position, others, linear(split))
                    return linear(skipped(start < position, short, saving(start, end), linear(front)), zero, ahead)


def between(jumps: Jumps, since: Nat, low: Nat, high: Nat, order: Eq[apart(jumps, since), True], ahead: Eq[low <= high, True],
            first: Eq[outside(jumps, low), True], second: Eq[outside(jumps, high), True]) -> Eq[given(jumps, high) + low <= given(jumps, low) + high, True]:
    """The jumps from one place to a later one give up at most the bytes between them."""
    match jumps:
        case Done():
            return linear(ahead)
        case Jump(start, end, short, rest):
            tail = band_right(since <= start, start + 2 <= end and apart(rest, end), order)
            size = band_left(start + 2 <= end, apart(rest, end), tail)
            others = band_right(start + 2 <= end, apart(rest, end), tail)
            match look(start < low):
                case Inl(before):
                    later = between(rest, end, low, high, others, ahead, band_right(True if end <= low else low <= start, outside(rest, low), first),
                                    band_right(True if end <= high else high <= start, outside(rest, high), second))
                    return linear(
                        later, counted(start < low, short, saving(start, end), before),
                        counted(start < high, short, saving(start, end), linear(before, ahead)),
                    )
                case Inr(after):
                    from_low: Eq[low <= start, True] = linear(after)
                    return linear(room(Jump(start, end, short, rest), low, high, both(from_low, tail), ahead, second))


def rises(jumps: Jumps, low: Nat, high: Nat, ahead: Eq[low <= high, True]) -> Eq[given(jumps, low) <= given(jumps, high), True]:
    match jumps:
        case Done():
            return Refl()
        case Jump(start, end, short, rest):
            later = rises(rest, low, high, ahead)
            match look(start < low):
                case Inl(before):
                    return linear(
                        later, counted(start < low, short, saving(start, end), before),
                        counted(start < high, short, saving(start, end), linear(before, ahead)),
                    )
                case Inr(after):
                    return linear(later, skipped(start < low, short, saving(start, end), after))


def more_between(jumps: Jumps, later: Jumps, low: Nat, high: Nat, ahead: Eq[low <= high, True], more: Eq[further(jumps, later), True]) -> Eq[
    given(jumps, high) + given(later, low) <= given(later, high) + given(jumps, low), True
]:
    """More short jumps give up at least as much between two places."""
    match jumps:
        case Done():
            match later:
                case Done():
                    return Refl()
                case Jump(_, _, _, _):
                    return impossible(more)
        case Jump(start, end, short, rest):
            match later:
                case Done():
                    return impossible(more)
                case Jump(start2, end2, short2, rest2):
                    same_start = nat_eq_true(start, start2, band_left(
                        start == start2, end == end2 and ((short2 if short else True) and further(rest, rest2)), more))
                    then = band_right(start == start2, end == end2 and ((short2 if short else True) and further(rest, rest2)), more)
                    same_end = nat_eq_true(end, end2, band_left(end == end2, (short2 if short else True) and further(rest, rest2), then))
                    match same_start, same_end:
                        case Refl(), Refl():
                            flags = band_right(end == end, (short2 if short else True) and further(rest, rest2), then)
                            others = more_between(rest, rest2, low, high, ahead, band_right(short2 if short else True, further(rest, rest2), flags))
                            own = as_much(short, short2, saving(start, end), band_left(short2 if short else True, further(rest, rest2), flags))
                            match look(start < low):
                                case Inl(before):
                                    after: Eq[start < high, True] = linear(before, ahead)
                                    return linear(
                                        others, counted(start < low, short, saving(start, end), before), counted(start < high, short, saving(start, end), after),
                                        counted(start < low, short2, saving(start, end), before), counted(start < high, short2, saving(start, end), after),
                                    )
                                case Inr(after):
                                    none = skipped(start < low, short, saving(start, end), after)
                                    none2 = skipped(start < low, short2, saving(start, end), after)
                                    match look(start < high):
                                        case Inl(inside):
                                            return linear(
                                                others, own, none, none2, counted(start < high, short, saving(start, end), inside),
                                                counted(start < high, short2, saving(start, end), inside),
                                            )
                                        case Inr(past):
                                            return linear(
                                                others, none, none2, skipped(start < high, short, saving(start, end), past),
                                                skipped(start < high, short2, saving(start, end), past),
                                            )


def in_order(jumps: Jumps, since: Nat, low: Nat, high: Nat, order: Eq[apart(jumps, since), True], ahead: Eq[low <= high, True],
             first: Eq[outside(jumps, low), True], second: Eq[outside(jumps, high), True], start: Eq[since <= low, True]) -> Eq[
    moved(jumps, low) <= moved(jumps, high), True
]:
    """Two places keep their order."""
    return linear(
        between(jumps, since, low, high, order, ahead, first, second),
        monus_back(low, given(jumps, low), linear(room(jumps, since, low, order, start, first))),
        monus_back(high, given(jumps, high), linear(room(jumps, since, high, order, linear(start, ahead), second))),
    )


def nearer(jumps: Jumps, later: Jumps, low: Nat, high: Nat, limit: Nat, since: Nat, order: Eq[apart(later, since), True], ahead: Eq[low <= high, True],
           first: Eq[outside(later, low), True], second: Eq[outside(later, high), True], start: Eq[since <= low, True],
           more: Eq[further(jumps, later), True],
           near: Eq[monus(monus(high, low), monus(given(jumps, high), given(jumps, low))) <= limit, True]) -> Eq[
    monus(moved(later, high), moved(later, low)) <= limit, True
]:
    """A distance that was small enough is small enough after more jumps got short."""
    ends = monus_back(high, low, ahead)
    cut = monus_back(given(jumps, high), given(jumps, low), rises(jumps, low, high, ahead))
    now = monus_back(moved(later, high), moved(later, low), in_order(later, since, low, high, order, ahead, first, second, start))
    here = monus_back(low, given(later, low), linear(room(later, since, low, order, start, first)))
    there = monus_back(high, given(later, high), linear(room(later, since, high, order, linear(start, ahead), second)))
    changed = more_between(jumps, later, low, high, ahead, more)
    room_there = between(later, since, low, high, order, ahead, first, second)
    before = monus_back(monus(high, low), monus(given(jumps, high), given(jumps, low)), linear(ends, cut, changed, room_there))
    return linear(near, ends, cut, now, here, there, changed, before)


def still_ahead(jumps: Jumps, later: Jumps, end: Nat, target: Nat, since: Nat, order: Eq[apart(later, since), True], ahead: Eq[end <= target, True],
                first: Eq[outside(later, end), True], second: Eq[outside(later, target), True], start: Eq[since <= end, True],
                more: Eq[further(jumps, later), True], near: Eq[near_ahead(jumps, end, target), True]) -> Eq[
    monus(moved(later, target), moved(later, end)) <= 127, True
]:
    """The byte of a jump forward, when all jumps are decided."""
    return nearer(jumps, later, end, target, 127, since, order, ahead, first, second, start, more, near)


def still_behind(jumps: Jumps, later: Jumps, end: Nat, target: Nat, since: Nat, order: Eq[apart(later, since), True], ahead: Eq[target <= end, True],
                 first: Eq[outside(later, target), True], second: Eq[outside(later, end), True], start: Eq[since <= target, True],
                 more: Eq[further(jumps, later), True], near: Eq[near_behind(jumps, end, target), True]) -> Eq[
    monus(moved(later, end), moved(later, target)) <= 128, True
]:
    """The same for a jump back."""
    return nearer(jumps, later, target, end, 128, since, order, ahead, first, second, start, more, near)
