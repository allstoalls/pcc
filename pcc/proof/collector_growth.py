"""Moving the marking pass's full queue to a larger block."""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collector_progress import size
from pcc.proof.collector_refinement import apart_from, branch, differ, look, missed, otherwise
from pcc.proof.collector_worklist import (
    Below, Place, Placed, Queue, Queued, Setting, below_more, clash, flip, no, stacked_same, usable, usable_present, usable_same,
    whole,
)
from pcc.proof.memory import (
    At, Cell, Count, Done, Fault, Gone, Link, Mem, Memory, Out, Raw, cleared, carved, copied, copy_words, free, is_gone,
    present, put, same_ptr,
)
from pcc.proof.prelude import Empty, Eq, Inl, Inr, List, Refl, Tt, Unit, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, linear, nonneg, suc


def drop(h: Fn[Nat, Nat, Cell], b: Nat, keep: Bool) -> Fn[Nat, Nat, Cell]:
    return h if keep else cleared(h, b)


def moved(m: Memory, b: Nat, cap: Nat, keep: Bool) -> Memory:
    """A new block with the old one's words. The old one ends unless it is the inline array."""
    return Mem(drop(copied(carved(m.heap, m.next, cap * 16), m.next, b, cap), b, keep), m.globals, suc(m.next))


def widened(m: Memory, c: Nat, b: Nat, cap: Nat, keep: Bool) -> Memory:
    return put(put(moved(m, b, cap, keep), At(c, 0), 0, Link(At(m.next, 0))), At(c, 0), 16, Count(nonneg(cap * 2)))


# -- the rows of the moved memory --------------------------------------------

def drop_other(h: Fn[Nat, Nat, Cell], b: Nat, keep: Bool, x: Nat, o: Nat, apart: Eq[x == b, False]) -> Eq[
    drop(h, b, keep)(x)(o), h(x)(o)
]:
    match keep:
        case True:
            return Refl()
        case False:
            return otherwise(apart, Refl())


def moved_other(
    m: Memory, b: Nat, cap: Nat, keep: Bool, x: Nat, o: Nat, new: Eq[x == m.next, False], apart: Eq[x == b, False],
) -> Eq[moved(m, b, cap, keep).heap(x)(o), m.heap(x)(o)]:
    return trans(
        drop_other(copied(carved(m.heap, m.next, cap * 16), m.next, b, cap), b, keep, x, o, apart),
        otherwise(new, otherwise(new, Refl())),
    )


def moved_kept(m: Memory, b: Nat, cap: Nat, x: Nat, o: Nat, new: Eq[x == m.next, False]) -> Eq[
    moved(m, b, cap, True).heap(x)(o), m.heap(x)(o)
]:
    return otherwise(new, otherwise(new, Refl()))


def moved_word(
    m: Memory, b: Nat, cap: Nat, keep: Bool, o: Nat, new: Eq[b == m.next, False], less: Eq[o < cap * 8, True],
) -> Eq[moved(m, b, cap, keep).heap(m.next)(o), m.heap(b)(o)]:
    return trans(
        drop_other(copied(carved(m.heap, m.next, cap * 16), m.next, b, cap), b, keep, m.next, o, flip(b, m.next, new)),
        branch(nat_eq_refl(m.next), branch(less, otherwise(new, Refl()))),
    )


def moved_rest(
    m: Memory, b: Nat, cap: Nat, keep: Bool, o: Nat, new: Eq[b == m.next, False], more: Eq[o < cap * 8, False],
    fits: Eq[o + 8 <= cap * 16, True],
) -> Eq[moved(m, b, cap, keep).heap(m.next)(o), Raw()]:
    return trans(
        drop_other(copied(carved(m.heap, m.next, cap * 16), m.next, b, cap), b, keep, m.next, o, flip(b, m.next, new)),
        branch(nat_eq_refl(m.next), otherwise(more, branch(nat_eq_refl(m.next), branch(fits, Refl())))),
    )


def widened_row(
    m: Memory, c: Nat, b: Nat, cap: Nat, keep: Bool, x: Nat, o: Nat, cell: Cell, apart: Eq[x == c, False],
    rest: Eq[moved(m, b, cap, keep).heap(x)(o), cell],
) -> Eq[widened(m, c, b, cap, keep).heap(x)(o), cell]:
    return missed(
        o == 16, x == c, Count(nonneg(cap * 2)),
        put(moved(m, b, cap, keep), At(c, 0), 0, Link(At(m.next, 0))).heap(x)(o), cell, apart,
        missed(o == 0, x == c, Link(At(m.next, 0)), moved(m, b, cap, keep).heap(x)(o), cell, apart, rest),
    )


# -- arithmetic --------------------------------------------------------------

def below_next(x: Nat, next: Nat, less: Eq[x < next, True], e: Eq[x, next]) -> Empty:
    return linear(less, e)


def old_is_not_next(x: Nat, next: Nat, less: Eq[x < next, True]) -> Eq[x == next, False]:
    return differ(x, next, lambda e: below_next(x, next, less, e))


def index_less(i: Nat, cap: Nat, e: Eq[i < cap, True]) -> Eq[i * 8 < cap * 8, True]:
    return linear(e)


def index_rest(i: Nat, cap: Nat, e: Eq[i < cap, False]) -> Eq[i * 8 < cap * 8, False]:
    return linear(e)


def index_fits(i: Nat, cap: Nat, e: Eq[i < cap * 2, True]) -> Eq[i * 8 + 8 <= cap * 16, True]:
    return linear(e)


def twice_fits(n: Nat, cap: Nat, e: Eq[n <= cap, True]) -> Eq[n <= cap * 2, True]:
    return linear(e)


def later_old(x: Nat, next: Nat, e: Eq[x < next, True]) -> Eq[x < suc(next), True]:
    return linear(e)


def next_is_old(next: Nat) -> Eq[next < suc(next), True]:
    return linear()


# -- the queue in its new block ----------------------------------------------

def widened_space(
    m: Memory, c: Nat, b: Nat, cap: Nat, keep: Bool, i: Nat, e: Eq[i < cap * 2, True],
    space: Pi[Nat, lambda j: Fn[Eq[j < cap, True], Eq[usable(m.heap(b)(j * 8)), True]]],
    fresh: Eq[m.next == c, False], new: Eq[b == m.next, False],
) -> Eq[usable(widened(m, c, b, cap, keep).heap(m.next)(i * 8)), True]:
    match look(i < cap):
        case Inl(less):
            return usable_same(
                widened(m, c, b, cap, keep).heap(m.next)(i * 8), m.heap(b)(i * 8),
                widened_row(
                    m, c, b, cap, keep, m.next, i * 8, m.heap(b)(i * 8), fresh,
                    moved_word(m, b, cap, keep, i * 8, new, index_less(i, cap, less)),
                ),
                space(i)(less),
            )
        case Inr(rest):
            return usable_same(
                widened(m, c, b, cap, keep).heap(m.next)(i * 8), Raw(),
                widened_row(
                    m, c, b, cap, keep, m.next, i * 8, Raw(), fresh,
                    moved_rest(m, b, cap, keep, i * 8, new, index_rest(i, cap, rest), index_fits(i, cap, e)),
                ),
                Refl(),
            )


def inline_kept(
    m: Memory, n: Nat, b: Nat, cap: Nat, keep: Bool, same: Eq[b == n, keep], old: Eq[n == m.next, False],
) -> Eq[moved(m, b, cap, keep).heap(n)(0), m.heap(n)(0)]:
    match keep:
        case True:
            return moved_kept(m, b, cap, n, 0, old)
        case False:
            return moved_other(m, b, cap, False, n, 0, old, flip(b, n, same))


def moved_clear(
    s: Setting, m: Memory, b: Nat, cap: Nat, keep: Bool, same: Eq[b == s.inline, keep], x: Nat, o: Nat,
    clear: Fn[Eq[x == b, False], Eq[m.heap(x)(o), Gone()]], r: Eq[x == s.inline, False], q: Eq[x == m.next, False],
) -> Eq[moved(m, b, cap, keep).heap(x)(o), Gone()]:
    match look(x == b):
        case Inr(apart):
            return trans(moved_other(m, b, cap, keep, x, o, q, apart), clear(apart))
        case Inl(here):
            match keep:
                case False:
                    return branch(here, Refl())
                case True:
                    return absurd(clash(
                        x, s.inline, r, sym(trans(nat_eq_true(x, b, here), nat_eq_true(b, s.inline, same)))
                    ))


def new_next(limit: Nat, b: Nat, next: Nat, p: Eq[limit <= b, True], q: Eq[b < next, True]) -> Eq[limit <= next, True]:
    return linear(p, q)


def queue_grow(
    s: Setting, m: Memory, b: Nat, cap: Nat, gray: List[Nat], queue: Queued[s, m, b, cap, gray], keep: Bool,
    same: Eq[b == s.inline, keep],
) -> Queued[s, widened(m, s.desk, b, cap, keep), m.next, cap * 2, gray]:
    match queue:
        case Queue(items, count, capacity, first, stack, space, base, fits, some, placed, clear):
            match placed:
                case Place(new_c, new_n, new_b, old_c, old_n, old_b, apart_n, apart_b):
                    return Queue(
                        branch(nat_eq_refl(s.desk), Refl()),
                        trans(moved_other(m, b, cap, keep, s.desk, 8, old_is_not_next(s.desk, m.next, old_c), apart_b), count),
                        branch(nat_eq_refl(s.desk), Refl()),
                        trans(moved_other(m, b, cap, keep, s.desk, 24, old_is_not_next(s.desk, m.next, old_c), apart_b), first),
                        stacked_same(
                            s.k, m.heap(b), widened(m, s.desk, b, cap, keep).heap(m.next), gray, cap, fits,
                            lambda j: lambda less: widened_row(
                                m, s.desk, b, cap, keep, m.next, j * 8, m.heap(b)(j * 8),
                                flip(s.desk, m.next, old_is_not_next(s.desk, m.next, old_c)),
                                moved_word(m, b, cap, keep, j * 8, old_is_not_next(b, m.next, old_b), index_less(j, cap, less)),
                            ),
                            stack,
                        ),
                        lambda i: lambda e: widened_space(
                            m, s.desk, b, cap, keep, i, e, space, flip(s.desk, m.next, old_is_not_next(s.desk, m.next, old_c)),
                            old_is_not_next(b, m.next, old_b),
                        ),
                        usable_same(
                            widened(m, s.desk, b, cap, keep).heap(s.inline)(0), m.heap(s.inline)(0),
                            widened_row(
                                m, s.desk, b, cap, keep, s.inline, 0, m.heap(s.inline)(0), flip(s.desk, s.inline, apart_n),
                                inline_kept(m, s.inline, b, cap, keep, same, old_is_not_next(s.inline, m.next, old_n)),
                            ),
                            base,
                        ),
                        twice_fits(size(gray), cap, fits), twice_fits(1, cap, some),
                        Place(
                            new_c, new_n, new_next(s.k.limit, b, m.next, new_b, old_b), later_old(s.desk, m.next, old_c),
                            later_old(s.inline, m.next, old_n), next_is_old(m.next), apart_n,
                            old_is_not_next(s.desk, m.next, old_c),
                        ),
                        lambda x: lambda o: lambda new: lambda p: lambda r: lambda q: widened_row(
                            m, s.desk, b, cap, keep, x, o, Gone(), p,
                            moved_clear(s, m, b, cap, keep, same, x, o, clear(x)(o)(new)(p)(r), r, q),
                        ),
                    )


def widened_below(
    s: Setting, m: Memory, b: Nat, cap: Nat, keep: Bool, placed: Placed[s.k.limit, m.next, s.desk, s.inline, b],
) -> Below(s.k.limit, m, widened(m, s.desk, b, cap, keep)):
    match placed:
        case Place(new_c, _, new_b, _, _, old_b, _, _):
            return lambda y: lambda o: lambda old: widened_row(
                m, s.desk, b, cap, keep, y, o, m.heap(y)(o), flip(s.desk, y, apart_from(s.desk, y, s.k.limit, new_c, old)),
                moved_other(
                    m, b, cap, keep, y, o,
                    flip(m.next, y, apart_from(m.next, y, s.k.limit, new_next(s.k.limit, b, m.next, new_b, old_b), old)),
                    flip(b, y, apart_from(b, y, s.k.limit, new_b, old)),
                ),
            )


# -- the operations that move it ---------------------------------------------

def both_there(a: Bool, b: Bool, p: Eq[a, False], q: Eq[b, True]) -> Eq[not a and b, True]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def all_present(row: Fn[Nat, Cell], n: Nat, each: Pi[Nat, lambda i: Fn[Eq[i < n, True], Eq[is_gone(row(i * 8)), False]]]) -> Eq[
    present(row, n), True
]:
    match n:
        case 0:
            return Refl()
        case _:
            return both_there(
                is_gone(row((n - 1) * 8)), present(row, n - 1), each(n - 1)(next_is_old(n - 1)),
                all_present(row, n - 1, lambda i: lambda e: each(i)(later_old(i, n - 1, e))),
            )


def two_there(a: Bool, b: Bool, p: Eq[a, True], q: Eq[b, True]) -> Eq[a and b, True]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def half_fits(i: Nat, cap: Nat, e: Eq[i < cap, True]) -> Eq[i * 8 + 8 <= cap * 16, True]:
    return linear(e)


def new_word(m: Memory, cap: Nat, i: Nat, e: Eq[i < cap, True]) -> Eq[
    carved(m.heap, m.next, cap * 16)(m.next)(i * 8), Raw()
]:
    return branch(nat_eq_refl(m.next), branch(half_fits(i, cap, e), Refl()))


def new_present(m: Memory, cap: Nat, i: Nat, e: Eq[i < cap, True]) -> Eq[
    is_gone(carved(m.heap, m.next, cap * 16)(m.next)(i * 8)), False
]:
    return trans(
        cong(lambda c: is_gone(c), new_word(m, cap, i, e)), Refl()
    )


def old_present(
    m: Memory, b: Nat, cap: Nat, new: Eq[b == m.next, False], i: Nat, e: Eq[usable(m.heap(b)(i * 8)), True],
) -> Eq[is_gone(carved(m.heap, m.next, cap * 16)(b)(i * 8)), False]:
    return trans(
        cong(lambda c: is_gone(c), otherwise(new, Refl())), usable_present(m.heap(b)(i * 8), e)
    )


def carved_memory(m: Memory, cap: Nat) -> Memory:
    return Mem(carved(m.heap, m.next, cap * 16), m.globals, suc(m.next))


def copied_memory(m: Memory, b: Nat, cap: Nat) -> Memory:
    return Mem(copied(carved(m.heap, m.next, cap * 16), m.next, b, cap), m.globals, suc(m.next))


def copies(
    m: Memory, b: Nat, cap: Nat, new: Eq[b == m.next, False],
    space: Pi[Nat, lambda j: Fn[Eq[j < cap, True], Eq[usable(m.heap(b)(j * 8)), True]]],
) -> Eq[
    copy_words(carved_memory(m, cap), At(m.next, 0), At(b, 0), nonneg(cap)), Done(copied_memory(m, b, cap), Tt())
]:
    return branch(two_there(
        present(carved(m.heap, m.next, cap * 16)(m.next), cap), present(carved(m.heap, m.next, cap * 16)(b), cap),
        all_present(carved(m.heap, m.next, cap * 16)(m.next), cap, lambda i: lambda e: new_present(m, cap, i, e)),
        all_present(
            carved(m.heap, m.next, cap * 16)(b), cap, lambda i: lambda e: old_present(m, b, cap, new, i, space(i)(e))
        ),
    ), Refl())


def frees(m: Memory, b: Nat, e: Eq[is_gone(m.heap(b)(0)), False]) -> Eq[
    free(m, At(b, 0)), Done(Mem(cleared(m.heap, b), m.globals, m.next), Tt())
]:
    return otherwise(e, Refl())


def copied_present(
    m: Memory, b: Nat, cap: Nat, new: Eq[b == m.next, False], e: Eq[usable(m.heap(b)(0)), True],
) -> Eq[is_gone(copied_memory(m, b, cap).heap(b)(0)), False]:
    return trans(
        cong(lambda c: is_gone(c), otherwise(new, otherwise(new, Refl()))), usable_present(m.heap(b)(0), e)
    )
