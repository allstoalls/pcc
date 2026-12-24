"""The marking of a counted object, by the runtime's own visitor.

``marks_counted`` says that the walk of a counted object is the visit that the
theorems about the marking speak of, with their premises met by the layout of
the object. ``collector_counted_walk`` has the same for the subtraction and
``collector_counted_clear`` for the clearing.
"""
from __future__ import annotations

from pcc.proof.arithmetic import zero_add
from pcc.proof.collector_counted_slots import walk
from pcc.proof.collector_counted_walk import (
    Leaves, Sane, after_slots, fill_word, is_word, kids, not_scratch, reads_reported, reported, same_done, same_word,
    walks_all, within, word_at,
)
from pcc.proof.collector_marking import Known, Knows, Marks, mark_child, mark_slots, marks
from pcc.proof.collector_progress import room
from pcc.proof.collector_refinement import Clear, Layout, look
from pcc.proof.collector_worklist import Paint, Painted, Queued, Setting
from pcc.proof.memory import At, Done, Flags, Memory, visit_slots
from pcc.proof.prelude import Empty, Eq, Inl, Inr, List, Refl, Tt, absurd, cong, sym, trans
from pcc.proof.runtime import Fn, Nat, impossible, linear


# -- the marking -------------------------------------------------------------

def gone_is_word(e: Eq[False, True]) -> Empty:
    return impossible(e)


def not_below(b: Nat, limit: Nat, e: Eq[b < limit, False]) -> Eq[limit <= b, True]:
    return linear(e)


def old_block(k: Layout, m: Memory, clear: Clear(k, m), b: Nat, o: Nat, word: Eq[is_word(m.heap(b)(o)), True]) -> Eq[b < k.limit, True]:
    """A block with a written word is not free storage."""
    match look(b < k.limit):
        case Inl(yes):
            return yes
        case Inr(no):
            return absurd(gone_is_word(trans(sym(cong(is_word, clear(b)(o)(not_below(b, k.limit, no)))), word)))


def unpainted(
    s: Setting, g: Fn[Nat, Flags], m: Memory, painted: Painted[s, g, m], b: Nat, o: Nat, old: Eq[b < s.k.limit, True],
    apart: Eq[s.k.is_node(b), False],
) -> Eq[m.heap(b)(o), s.before.heap(b)(o)]:
    match painted:
        case Paint(_, _, _, _, _, low, _):
            return low(b)(o)(old)(not_scratch(s.k, b, o, apart))


def mark_still(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], q: Nat, cap: Nat, known: Known[s], painted: Painted[s, f, m],
    queue: Queued[s, m, q, cap, gray], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True], b: Nat, start: Nat, all: Nat,
    sane: Sane(s.before, b, start, all), apart: Eq[s.k.is_node(b), False], j: Nat, now: Memory, here: Eq[j < all, True],
    reached: Eq[after_slots(marks(fuel, s.w, At(s.desk, 0)), s.before, m, b, start, j), Done(now, Tt())],
) -> Eq[word_at(now, b, start, j), word_at(s.before, b, start, j)]:
    match known:
        case Knows(_, _, _, clear):
            match mark_slots(
                fuel, s, m, f, gray, q, cap, reported(s.before, b, start, 0, j), kids(s.before, b, start, 0, j), known, painted, queue,
                reads_reported(
                    s.k, s.before, b, start, j, lambda i: lambda low: sane(i)(within(i, j, all, low, here)), apart, 0, j, sym(zero_add(j))
                ),
                enough,
                lambda m2: lambda f2: lambda gray2: lambda b2: lambda cap2: lambda slot2: lambda role2: lambda x2: lambda p2: lambda q2:
                lambda s2: lambda h2: lambda e2: mark_child(fuel, s, m2, f2, gray2, b2, cap2, slot2, role2, x2, known, p2, q2, s2, h2, e2),
            ):
                case Marks(after, g, _, _, _, ended, painted2, _, _, _):
                    return same_word(
                        after, now, b, start + j * 8, word_at(s.before, b, start, j), same_done(after, now, trans(sym(ended), reached)),
                        unpainted(
                            s, g, after, painted2, b, start + j * 8,
                            old_block(s.k, s.before, clear, b, start + j * 8, fill_word(word_at(s.before, b, start, j), sane(j)(here))),
                            apart,
                        ),
                    )


def marks_counted(
    fuel: Nat, s: Setting, m: Memory, f: Fn[Nat, Flags], gray: List[Nat], q: Nat, cap: Nat, known: Known[s], painted: Painted[s, f, m],
    queue: Queued[s, m, q, cap, gray], enough: Eq[room(s.k, s.active, f, s.every) < fuel, True], b: Nat, start: Nat, all: Nat,
    sane: Sane(s.before, b, start, all), apart: Eq[s.k.is_node(b), False],
) -> Eq[
    walk(marks(fuel, s.w, At(s.desk, 0)), m, b, start, 0, all),
    visit_slots(marks(fuel, s.w, At(s.desk, 0)), m, reported(s.before, b, start, 0, all)),
]:
    """The second pass: what an object in use names is marked and queued."""
    return walks_all(marks(fuel, s.w, At(s.desk, 0)), s.before, m, b, start, all, Leaves(
        lambda j: lambda here: fill_word(word_at(s.before, b, start, j), sane(j)(here)),
        lambda j: lambda now: lambda here: lambda reached: mark_still(
            fuel, s, m, f, gray, q, cap, known, painted, queue, enough, b, start, all, sane, apart, j, now, here, reached
        ),
    ))
