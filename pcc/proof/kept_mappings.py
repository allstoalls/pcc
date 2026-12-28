"""A mapping that the allocator keeps has no other owner.

``good``: a mapping is once in the list of its size when its state word says
kept, and nowhere else or when it says something else. Freeing a mapping and
taking one keep that so. A mapping that is handed out is then in no list, and
is not handed out again before it is freed: ``taken_is_nobodys``. One that is
freed twice has the word already, and the allocator leaves the lists alone.
``room``: never more than the most bytes are kept.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.kept_mappings_source import bytes_with, is_full, left, lists_with, lists_without, state_with, state_without
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Empty, Eq, Inl, Inr, Refl, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, linear, rewrite
from pcc.proof.sorting import count


def once(kept: Bool, home: Nat, i: Nat) -> Nat:
    return (1 if i == home else 0) if kept else 0


def good(lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat]) -> Type:
    return Pi[Nat, lambda q: Pi[Nat, lambda i: Eq[count(q, lists(i)), once(kept(q), home(q), i)]]]


def count_left(q: Nat, full: Bool, mappings: list[Nat]) -> Eq[count(q, left(full, mappings)), 0 if full else count(q, mappings)]:
    if full:
        return Refl()
    else:
        return Refl()


def none_kept(home: Nat, i: Nat, full: Bool, kept: Bool) -> Eq[0 if full else once(kept, home, i), once(False if full else kept, home, i)]:
    if full:
        return Refl()
    else:
        return Refl()


def rest_of(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], full: Bool, q: Nat, i: Nat, before: good(lists, kept, home),
) -> Eq[count(q, left(full, lists(i))), once(False if full else kept(q), home(q), i)]:
    if full:
        return Refl()
    else:
        return before(q)(i)


def absent(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], user: Nat, full: Bool, i: Nat,
    before: good(lists, kept, home), free: Eq[kept(user), False],
) -> Eq[count(user, left(full, lists(i))), 0]:
    if full:
        return Refl()
    else:
        return trans(before(user)(i), cong(lambda b: once(b, home(user), i), free))


def freed_itself(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], user: Nat, full: Bool, i: Nat,
    before: good(lists, kept, home), free: Eq[kept(user), False],
) -> Eq[count(user, lists_with(lists, home(user), user, full)(i)), once(state_with(kept, user, full)(user), home(user), i)]:
    gone: Eq[count(user, left(full, lists(i))), 0] = absent(lists, kept, home, user, full, i, before, free)
    match known(i == home(user)):
        case Inl(here):
            return rewrite(here, rewrite(nat_eq_refl(user), cong(lambda n: n + 1, gone)))
        case Inr(there):
            return rewrite(there, rewrite(nat_eq_refl(user), gone))


def another(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], user: Nat, full: Bool, q: Nat, i: Nat,
    before: good(lists, kept, home), other: Eq[q == user, False],
) -> Eq[count(q, lists_with(lists, home(user), user, full)(i)), once(state_with(kept, user, full)(q), home(q), i)]:
    same = rest_of(lists, kept, home, full, q, i, before)
    match known(i == home(user)):
        case Inl(here):
            return rewrite(here, rewrite(other, same))
        case Inr(there):
            return rewrite(there, rewrite(other, same))


def freed_at(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], user: Nat, full: Bool, q: Nat, i: Nat,
    before: good(lists, kept, home), free: Eq[kept(user), False],
) -> Eq[count(q, lists_with(lists, home(user), user, full)(i)), once(state_with(kept, user, full)(q), home(q), i)]:
    match known(q == user):
        case Inl(itself):
            return rewrite(nat_eq_true(q, user, itself), freed_itself(lists, kept, home, user, full, i, before, free))
        case Inr(other):
            return another(lists, kept, home, user, full, q, i, before, other)


def freed_is_kept_once(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], user: Nat, full: Bool,
    before: good(lists, kept, home), free: Eq[kept(user), False],
) -> good(lists_with(lists, home(user), user, full), state_with(kept, user, full), home):
    return lambda q: lambda i: freed_at(lists, kept, home, user, full, q, i, before, free)


def first_is_here(user: Nat, rest: list[Nat], home: Nat, here: Nat, state: Bool, e: Eq[count(user, [user, *rest]), once(state, home, here)]) -> And[
    Eq[here == home, True], Eq[count(user, rest), 0]
]:
    more: Eq[count(user, [user, *rest]), count(user, rest) + 1] = rewrite(nat_eq_refl(user), Refl())
    both: Eq[count(user, rest) + 1, once(state, home, here)] = trans(sym(more), e)
    match known(state):
        case Inl(yes):
            match known(here == home):
                case Inl(same):
                    one: Eq[once(state, home, here), 1] = rewrite(yes, rewrite(same, Refl()))
                    return Both(same, linear(both, one))
                case Inr(other):
                    none: Eq[once(state, home, here), 0] = rewrite(yes, rewrite(other, Refl()))
                    never: Empty = linear(both, none)
                    return absurd(never)
        case Inr(no):
            none: Eq[once(state, home, here), 0] = rewrite(no, Refl())
            never: Empty = linear(both, none)
            return absurd(never)


def in_no_other(user: Nat, home: Nat, here: Nat, i: Nat, state: Bool, there: Eq[i == here, False], same: Eq[here == home, True]) -> Eq[once(state, home, i), 0]:
    if state:
        return rewrite(subst(lambda n: Eq[i == n, False], nat_eq_true(here, home, same), there), Refl())
    else:
        return Refl()


def taken_is_nobodys(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], here: Nat, user: Nat, rest: list[Nat], i: Nat,
    before: good(lists, kept, home), first: Eq[lists(here), [user, *rest]],
) -> Eq[count(user, lists_without(lists, here)(i)), 0]:
    match first_is_here(user, rest, home(user), here, kept(user), trans(cong(lambda xs: count(user, xs), sym(first)), before(user)(here))):
        case Both(same, gone):
            match known(i == here):
                case Inl(it):
                    return rewrite(it, rewrite(nat_eq_true(i, here, it), rewrite(first, gone)))
                case Inr(there):
                    return rewrite(there, trans(before(user)(i), in_no_other(user, home(user), here, i, kept(user), there, same)))


def taken_at(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], here: Nat, user: Nat, rest: list[Nat], q: Nat, i: Nat,
    before: good(lists, kept, home), first: Eq[lists(here), [user, *rest]],
) -> Eq[count(q, lists_without(lists, here)(i)), once(state_without(kept, user)(q), home(q), i)]:
    match known(q == user):
        case Inl(itself):
            nobodys = taken_is_nobodys(lists, kept, home, here, user, rest, i, before, first)
            return rewrite(itself, rewrite(nat_eq_true(q, user, itself), nobodys))
        case Inr(other):
            match known(i == here):
                case Inl(it):
                    skipped: Eq[count(q, [user, *rest]), count(q, rest)] = rewrite(other, Refl())
                    whole = trans(sym(skipped), trans(cong(lambda xs: count(q, xs), sym(first)), before(q)(here)))
                    return rewrite(it, rewrite(other, rewrite(nat_eq_true(i, here, it), rewrite(first, whole))))
                case Inr(there):
                    return rewrite(there, rewrite(other, before(q)(i)))


def taken_leaves_the_others(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], here: Nat, user: Nat, rest: list[Nat],
    before: good(lists, kept, home), first: Eq[lists(here), [user, *rest]],
) -> good(lists_without(lists, here), state_without(kept, user), home):
    return lambda q: lambda i: taken_at(lists, kept, home, here, user, rest, q, i, before, first)


def room(held: Nat, size: Nat, most: Eq[size <= 8388608, True]) -> Eq[bytes_with(held, size) <= 8388608, True]:
    match known(is_full(held, size)):
        case Inl(full):
            return rewrite(full, linear(most))
        case Inr(fits):
            return rewrite(fits, linear(fits))
