"""A thread that looks through its young log forgets no object that a collection asks about.

The log names the containers that were tracked since the last collection. A
young collection looks at those that still live, are tracked and are young, and
at nothing else. When the log is full, the only thread writes the entries that
still count over the others, in place.

``as_listed``: what it leaves is the list of the entries that stay, in the
order that they had, and the places behind it. ``still_named``: so an object
that is tracked and young, or that lives outside the cells, is in the log after
it if it was before. ``only_those``: nothing new comes in. ``not_ahead``: an
entry is written at the place that is read, or before it, so none is lost
before it is read, and there are not more of them than before. ``room``: when
at least half of a log that was not empty went, one more entry fits.

``swept_log_source.py`` has the loop as the runtime has it. Only the thread
itself writes its chain, and a collection reads it while that thread stands.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, both, nat_eq_refl, nat_eq_true, zero_add
from pcc.proof.generations import member
from pcc.proof.lists import append, append_assoc, append_nil
from pcc.proof.loops import known
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, impossible, linear, rewrite
from pcc.proof.swept_log_source import dropped, staying, swept, write


def entries(log: Fn[Nat, Nat], place: Nat, count: Nat) -> list[Nat]:
    """``count`` entries from ``place`` on."""
    match count:
        case 0:
            return []
        case _:
            return [log(place), *entries(log, place + 1, count - 1)]


def those(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, count: Nat) -> list[Nat]:
    """The ones among them that stay."""
    match count:
        case 0:
            return []
        case _:
            return (those(living, wanted, cell, log, place + 1, count - 1) if dropped(living, wanted, cell, log(place)) else
                    [log(place), *those(living, wanted, cell, log, place + 1, count - 1)])


def apart(a: Nat, b: Nat, less: Eq[a < b, True]) -> Eq[b == a, False]:
    match known(b == a):
        case Inl(yes):
            return absurd(linear(less, nat_eq_true(b, a, yes)))
        case Inr(no):
            return no


def those_behind(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], kept: Nat, address: Nat, place: Nat, count: Nat,
                 before: Eq[kept < place, True]) -> Eq[
        those(living, wanted, cell, write(log, kept, address), place, count), those(living, wanted, cell, log, place, count)]:
    """What is written at ``kept`` changes nothing that is still to read."""
    match count:
        case 0:
            return Refl()
        case _:
            return rewrite(apart(kept, place, before), rewrite(
                those_behind(living, wanted, cell, log, kept, address, place + 1, count - 1, linear(before)), Refl()))


def other(a: Nat, b: Nat, less: Eq[a < b, True]) -> Eq[a == b, False]:
    match known(a == b):
        case Inl(yes):
            return absurd(linear(less, nat_eq_true(a, b, yes)))
        case Inr(no):
            return no


def written_last(log: Fn[Nat, Nat], start: Nat, count: Nat, address: Nat) -> Eq[
        entries(write(log, start + count, address), start, count + 1), append(entries(log, start, count), [address])]:
    match count:
        case 0:
            return rewrite(nat_eq_refl(start), Refl())
        case _:
            here: Eq[start == start + count, False] = other(start, start + count, linear())
            same: Eq[(start + 1) + (count - 1), start + count] = linear()
            rest: Eq[entries(write(log, start + count, address), start + 1, count), append(entries(log, start + 1, count - 1), [address])] = subst(
                lambda n: Eq[entries(write(log, n, address), start + 1, count), append(entries(log, start + 1, count - 1), [address])],
                same, written_last(log, start + 1, count - 1, address))
            return rewrite(here, rewrite(rest, Refl()))


def as_listed(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, kept: Nat, left: Nat,
              behind: Eq[kept <= place, True]) -> Eq[
        entries(swept(living, wanted, cell, log, place, kept, left), 0, staying(living, wanted, cell, log, place, kept, left)),
        append(entries(log, 0, kept), those(living, wanted, cell, log, place, left))]:
    """After the loop the log is what stayed before, then the entries that stay of those left."""
    match left:
        case 0:
            return sym(append_nil(entries(log, 0, kept)))
        case _:
            match known(dropped(living, wanted, cell, log(place))):
                case Inl(yes):
                    return rewrite(yes, as_listed(living, wanted, cell, log, place + 1, kept, left - 1, linear(behind)))
                case Inr(no):
                    after: Fn[Nat, Nat] = write(log, kept, log(place))
                    first: Eq[
                        entries(swept(living, wanted, cell, after, place + 1, kept + 1, left - 1), 0,
                                staying(living, wanted, cell, after, place + 1, kept + 1, left - 1)),
                        append(entries(after, 0, kept + 1), those(living, wanted, cell, after, place + 1, left - 1))] = as_listed(
                            living, wanted, cell, after, place + 1, kept + 1, left - 1, linear(behind))
                    so_far: Eq[entries(after, 0, kept + 1), append(entries(log, 0, kept), [log(place)])] = subst(
                        lambda n: Eq[entries(write(log, n, log(place)), 0, kept + 1), append(entries(log, 0, kept), [log(place)])],
                        zero_add(kept), written_last(log, 0, kept, log(place)))
                    unread: Eq[those(living, wanted, cell, after, place + 1, left - 1), those(living, wanted, cell, log, place + 1, left - 1)] = (
                        those_behind(living, wanted, cell, log, kept, log(place), place + 1, left - 1, linear(behind)))
                    old: list[Nat] = entries(after, 0, kept + 1)
                    rest: list[Nat] = those(living, wanted, cell, after, place + 1, left - 1)
                    joined: Eq[append(old, rest), append(append(entries(log, 0, kept), [log(place)]),
                                                         those(living, wanted, cell, log, place + 1, left - 1))] = subst(
                        lambda xs: Eq[append(old, rest), append(xs, those(living, wanted, cell, log, place + 1, left - 1))], so_far,
                        subst(lambda ys: Eq[append(old, rest), append(old, ys)], unread, Refl()))
                    return rewrite(no, trans(first, trans(joined, append_assoc(
                        entries(log, 0, kept), [log(place)], those(living, wanted, cell, log, place + 1, left - 1)))))


def not_ahead(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, kept: Nat, left: Nat,
              behind: Eq[kept <= place, True]) -> Eq[staying(living, wanted, cell, log, place, kept, left) <= place + left, True]:
    """The next place to write is never behind the one to read."""
    match left:
        case 0:
            return behind
        case _:
            match known(dropped(living, wanted, cell, log(place))):
                case Inl(yes):
                    return rewrite(yes, linear(not_ahead(living, wanted, cell, log, place + 1, kept, left - 1, linear(behind))))
                case Inr(no):
                    return rewrite(no, linear(not_ahead(
                        living, wanted, cell, write(log, kept, log(place)), place + 1, kept + 1, left - 1, linear(behind))))


def never(b: Bool) -> Eq[b and False, False]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def in_those(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, count: Nat, x: Nat) -> Eq[
        member(x, those(living, wanted, cell, log, place, count)), member(x, entries(log, place, count)) and not dropped(living, wanted, cell, x)]:
    match count:
        case 0:
            return Refl()
        case _:
            later: Eq[member(x, those(living, wanted, cell, log, place + 1, count - 1)),
                      member(x, entries(log, place + 1, count - 1)) and not dropped(living, wanted, cell, x)] = in_those(
                          living, wanted, cell, log, place + 1, count - 1, x)
            match known(x == log(place)):
                case Inl(yes):
                    same: Eq[dropped(living, wanted, cell, log(place)), dropped(living, wanted, cell, x)] = subst(
                        lambda y: Eq[dropped(living, wanted, cell, y), dropped(living, wanted, cell, x)], nat_eq_true(x, log(place), yes), Refl())
                    match known(dropped(living, wanted, cell, x)):
                        case Inl(gone):
                            none: Eq[member(x, entries(log, place + 1, count - 1)) and not dropped(living, wanted, cell, x), False] = rewrite(
                                gone, never(member(x, entries(log, place + 1, count - 1))))
                            return rewrite(same, rewrite(yes, rewrite(gone, trans(later, none))))
                        case Inr(stays):
                            return rewrite(same, rewrite(stays, rewrite(yes, Refl())))
                case Inr(no):
                    match known(dropped(living, wanted, cell, log(place))):
                        case Inl(gone):
                            return rewrite(gone, rewrite(no, later))
                        case Inr(stays):
                            return rewrite(stays, rewrite(no, later))


def after_sweep(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], count: Nat, x: Nat) -> Eq[
        member(x, entries(swept(living, wanted, cell, log, 0, 0, count), 0, staying(living, wanted, cell, log, 0, 0, count))),
        member(x, entries(log, 0, count)) and not dropped(living, wanted, cell, x)]:
    """The log names afterwards what it named before and what is not dropped."""
    return subst(lambda xs: Eq[member(x, xs), member(x, entries(log, 0, count)) and not dropped(living, wanted, cell, x)],
                 sym(as_listed(living, wanted, cell, log, 0, 0, count, Refl())), in_those(living, wanted, cell, log, 0, count, x))


def stays(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], x: Nat, counts: Eq[wanted(x) if living(x) else not cell(x), True]) -> Eq[
        not dropped(living, wanted, cell, x), True]:
    match known(living(x)):
        case Inl(yes):
            its: Eq[wanted(x), True] = subst(lambda b: Eq[wanted(x) if b else not cell(x), True], yes, counts)
            return rewrite(yes, rewrite(its, Refl()))
        case Inr(no):
            none: Eq[not cell(x), True] = subst(lambda b: Eq[wanted(x) if b else not cell(x), True], no, counts)
            return rewrite(no, none)


def still_named(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], count: Nat, x: Nat,
                named: Eq[member(x, entries(log, 0, count)), True], counts: Eq[wanted(x) if living(x) else not cell(x), True]) -> Eq[
        member(x, entries(swept(living, wanted, cell, log, 0, 0, count), 0, staying(living, wanted, cell, log, 0, 0, count))), True]:
    """An object that a young collection would look at is still in the log."""
    return trans(after_sweep(living, wanted, cell, log, count, x), both(named, stays(living, wanted, cell, x, counts)))


def only_those(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], count: Nat, x: Nat,
               named: Eq[member(x, entries(swept(living, wanted, cell, log, 0, 0, count), 0, staying(living, wanted, cell, log, 0, 0, count))), True]) -> Eq[
        member(x, entries(log, 0, count)), True]:
    """Nothing is in the log that was not there."""
    return band_left(member(x, entries(log, 0, count)), not dropped(living, wanted, cell, x),
                     trans(sym(after_sweep(living, wanted, cell, log, count, x)), named))


def room(stay: Nat, count: Nat, half: Eq[stay * 2 <= count, True], some: Eq[0 < count, True]) -> Eq[stay + 1 <= count, True]:
    """``stay`` of ``count`` entries are left when the runtime answers 1."""
    return linear(half, some)
