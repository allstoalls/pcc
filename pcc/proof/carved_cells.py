"""Placing a slab once is placing it after each cell that is put back.

A new slab has ``cells`` cells. The caller takes the first, and the others are
its free list. ``pcc_allocator_put_small_object`` asks after each cell whether
the slab belongs in another list and in the trim queue; the carve asks once,
when all cells are there. ``same_list`` and ``same_queue``: the answers after
the last cell are the same.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.carved_cells_source import asked, list_after, list_at_once, queued_after, queued_at_once, queues, wanted
from pcc.proof.collector_refinement import look, true_is_false
from pcc.proof.prelude import Eq, Inl, Inr, Refl, absurd, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Nat, linear


def marks(free: Nat, cells: Nat) -> Bool:
    return True if free == monus(cells, 1) else free == cells * 3 // 4


def choice(most: Bool, half: Bool, some: Bool) -> Nat:
    return 3 if most else (2 if half else (1 if some else 0))


def sparse(free: Nat, cells: Nat, below: Eq[free < cells, True], half: Eq[cells <= free * 2, True]) -> Eq[wanted(free, cells), 2]:
    open_: Eq[cells <= free, False] = linear(below)
    inner = subst(lambda b: Eq[choice(False, b, 0 < free), 2], sym(half), Refl())
    return subst(lambda b: Eq[choice(b, cells <= free * 2, 0 < free), 2], sym(open_), inner)


def dense(free: Nat, cells: Nat, below: Eq[free < cells, True], half: Eq[cells <= free * 2, False]) -> Eq[wanted(free, cells) == 2, False]:
    open_: Eq[cells <= free, False] = linear(below)
    match look(0 < free):
        case Inl(some):
            last = subst(lambda b: Eq[choice(False, False, b) == 2, False], sym(some), Refl())
            inner = subst(lambda b: Eq[choice(False, b, 0 < free) == 2, False], sym(half), last)
            return subst(lambda b: Eq[choice(b, cells <= free * 2, 0 < free) == 2, False], sym(open_), inner)
        case Inr(none):
            last = subst(lambda b: Eq[choice(False, False, b) == 2, False], sym(none), Refl())
            inner = subst(lambda b: Eq[choice(False, b, 0 < free) == 2, False], sym(half), last)
            return subst(lambda b: Eq[choice(b, cells <= free * 2, 0 < free) == 2, False], sym(open_), inner)


def before_any(cells: Nat, positive: Eq[0 < cells, True]) -> Eq[wanted(0, cells), 0]:
    open_: Eq[cells <= 0, False] = linear(positive)
    return subst(lambda b: Eq[choice(b, b, False), 0], sym(open_), Refl())


def list_is(cells: Nat, puts: Nat, positive: Eq[0 < cells, True]) -> Eq[list_after(cells, puts), wanted(puts, cells)]:
    match puts:
        case 0:
            return sym(before_any(cells, positive))
        case _:
            return Refl()


def same_list(cells: Nat, puts: Nat, positive: Eq[0 < cells, True]) -> Eq[list_after(cells, puts), list_at_once(cells, puts)]:
    return list_is(cells, puts, positive)


def new_asks(free: Nat, cells: Nat, previous: Nat, here: Eq[wanted(free, cells), 2], other: Eq[previous == 2, False]) -> Eq[queues(free, cells, previous), True]:
    unlike: Eq[previous == wanted(free, cells), False] = subst(lambda n: Eq[previous == n, False], sym(here), other)
    inner = subst(lambda b: Eq[asked(True, b, marks(free, cells)), True], sym(unlike), Refl())
    return subst(lambda n: Eq[asked(n == 2, previous == wanted(free, cells), marks(free, cells)), True], sym(here), inner)


def none_asks(free: Nat, cells: Nat, previous: Nat, away: Eq[wanted(free, cells) == 2, False]) -> Eq[queues(free, cells, previous), False]:
    return subst(lambda b: Eq[asked(b, previous == wanted(free, cells), marks(free, cells)), False], sym(away), Refl())


def either(b: Bool) -> Eq[True if b else True, True]:
    if b:
        return Refl()
    else:
        return Refl()


def queued_when(cells: Nat, queued: Bool, puts: Nat) -> Bool:
    return True if cells <= puts * 2 else queued


def queue_is(cells: Nat, queued: Bool, puts: Nat, below: Eq[puts < cells, True]) -> Eq[queued_after(cells, queued, puts), queued_when(cells, queued, puts)]:
    match puts:
        case 0:
            open_: Eq[cells <= 0 * 2, False] = linear(below)
            return sym(subst(lambda b: Eq[True if b else queued, queued], sym(open_), Refl()))
        case _:
            earlier = queue_is(cells, queued, puts - 1, linear(below))
            now = queues(puts, cells, list_after(cells, puts - 1))
            before = queued_after(cells, queued, puts - 1)
            match look(cells <= puts * 2):
                case Inl(half):
                    end: Eq[queued_when(cells, queued, puts), True] = subst(lambda b: Eq[True if b else queued, True], sym(half), Refl())
                    match look(cells <= (puts - 1) * 2):
                        case Inl(had):
                            old: Eq[before, True] = trans(earlier, subst(lambda b: Eq[True if b else queued, True], sym(had), Refl()))
                            whole: Eq[True if now else before, True] = subst(lambda b: Eq[True if now else b, True], sym(old), either(now))
                            return trans(whole, sym(end))
                        case Inr(fresh):
                            was = subst(lambda n: Eq[n == 2, False], sym(list_is(cells, puts - 1, linear(below))), dense(puts - 1, cells, linear(below), fresh))
                            asks = new_asks(puts, cells, list_after(cells, puts - 1), sparse(puts, cells, below, half), was)
                            whole = subst(lambda b: Eq[True if b else before, True], sym(asks), Refl())
                            return trans(whole, sym(end))
                case Inr(less):
                    quiet = none_asks(puts, cells, list_after(cells, puts - 1), dense(puts, cells, below, less))
                    first: Eq[True if now else before, before] = subst(lambda b: Eq[True if b else before, before], sym(quiet), Refl())
                    fewer: Eq[cells <= (puts - 1) * 2, False] = linear(less)
                    old = trans(earlier, subst(lambda b: Eq[True if b else queued, queued], sym(fewer), Refl()))
                    end = subst(lambda b: Eq[True if b else queued, queued], sym(less), Refl())
                    return trans(first, trans(old, sym(end)))


def same_queue(cells: Nat, queued: Bool, puts: Nat, below: Eq[puts < cells, True]) -> Eq[queued_after(cells, queued, puts), queued_at_once(cells, queued, puts)]:
    stepwise = queue_is(cells, queued, puts, below)
    match look(cells <= puts * 2):
        case Inl(half):
            asks = new_asks(puts, cells, 0, sparse(puts, cells, below, half), Refl())
            once = subst(lambda b: Eq[True if b else queued, True], sym(asks), Refl())
            return trans(stepwise, trans(subst(lambda b: Eq[True if b else queued, True], sym(half), Refl()), sym(once)))
        case Inr(less):
            quiet = none_asks(puts, cells, 0, dense(puts, cells, below, less))
            once = subst(lambda b: Eq[True if b else queued, queued], sym(quiet), Refl())
            return trans(stepwise, trans(subst(lambda b: Eq[True if b else queued, queued], sym(less), Refl()), sym(once)))
