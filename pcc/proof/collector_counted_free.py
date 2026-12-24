"""The release of a counted object, in the runtime's source.

``frees`` says that ``pcc_rt_object_free`` takes the object from the collector
and ends its block, and changes nothing else. ``frees_once`` says that a second
release of the same object is a fault and never an effect on another object.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import nat_eq_refl
from pcc.proof.collector_counted_alloc import poked_other
from pcc.proof.collector_counted_memory import Host, set_flags, tracked_bit, untrack
from pcc.proof.collector_counted_source import pcc_rt_object_free
from pcc.proof.collector_refinement import branch, otherwise, step, stores_count
from pcc.proof.memory import (
    At, Bits, Cell, Count, Done, Fault, Flags, Gone, Mem, Memory, Out, Raw, State, World, Zero, as_flags, bind, cell, cleared, flags_and, flags_not,
    flags_or, flags_zero, free, is_gone, load_i32, put, same_kind, store,
)
from pcc.proof.prelude import Eq, Inl, Inr, Refl, Tt, Unit, cong, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, impossible, nonneg


# -- the release -------------------------------------------------------------

class Head[m: Memory, b: Nat, f: Flags](Data):
    """The first two words of a live object with these flags."""


@dataclass(frozen=True)
class Heads[m: Memory, b: Nat, f: Flags](Head[m, b, f]):
    count: Int
    counted: Eq[m.heap(b)(0), Count(count)]
    flags: Eq[as_flags(m, m.heap(b)(12)), Done(m, f)]
    kind: Eq[same_kind(m.heap(b)(12), State(f)), True]


class Freed[m: Memory, b: Nat, out: Out[Unit]](Data):
    """``out`` is a normal end without block ``b``, and nothing else differs from ``m``."""


@dataclass(frozen=True)
class Frees[m: Memory, b: Nat, out: Out[Unit]](Freed[m, b, out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    gone: Pi[Nat, lambda o: Eq[after.heap(b)(o), Gone()]]
    others: Pi[Nat, lambda c: Pi[Nat, lambda o: Fn[Eq[c == b, False], Eq[after.heap(c)(o), m.heap(c)(o)]]]]
    names: Pi[Nat, lambda x: Eq[after.globals(x), m.globals(x)]]
    next: Eq[after.next, m.next]


def last_part(b: Nat) -> Fn[Memory, Out[Unit]]:
    """The source after the collector has let go of the object."""
    return lambda m: bind(store(m, At(b, 0), 0, Count(nonneg(0))), lambda m: lambda _: bind(
        set_flags(m, At(b, 0), 12, Bits(False, False, True, False, False, False, False)), lambda m: lambda _: bind(
            free(m, At(b, 0)), lambda m: lambda _: Done(m, Tt())
        )
    ))


def marked(m: Memory, b: Nat, f: Flags) -> Memory:
    return put(put(m, At(b, 0), 0, Count(nonneg(0))), At(b, 0), 12, State(flags_or(f, Bits(False, False, True, False, False, False, False))))


def flags_of(out: Out[Flags], other: Flags) -> Flags:
    match out:
        case Done(_, f):
            return f
        case _:
            return other


def same_flags(m: Memory, n: Memory, c: Cell, f: Flags, e: Eq[as_flags(m, c), Done(m, f)]) -> Eq[as_flags(n, c), Done(n, f)]:
    """What a word says does not depend on the rest of memory."""
    match c:
        case State(g):
            return cong(lambda out: Done(n, flags_of(out, f)), e)
        case Zero():
            return cong(lambda out: Done(n, flags_of(out, f)), e)
        case _:
            return impossible(e)


def state_fits(c: Cell, f: Flags, g: Flags, e: Eq[same_kind(c, State(f)), True]) -> Eq[same_kind(c, State(g)), True]:
    match c:
        case State(_):
            return Refl()
        case Raw():
            return Refl()
        case Zero():
            return Refl()
        case _:
            return impossible(e)


def writes_flags(m: Memory, b: Nat, f: Flags, g: Flags, e: Eq[same_kind(m.heap(b)(12), State(f)), True]) -> Eq[
    store(m, At(b, 0), 12, State(g)), Done(put(m, At(b, 0), 12, State(g)), Tt())
]:
    return branch(state_fits(m.heap(b)(12), f, g, e), Refl())


def last_goes(m: Memory, b: Nat, f: Flags, head: Head[m, b, f]) -> Eq[
    last_part(b)(m), Done(Mem(cleared(marked(m, b, f).heap, b), m.globals, m.next), Tt())
]:
    match head:
        case Heads(count, counted, flags, kind):
            return step(stores_count(m, At(b, 0), 0, count, nonneg(0), counted), step(
                step(same_flags(m, put(m, At(b, 0), 0, Count(nonneg(0))), m.heap(b)(12), f, flags), writes_flags(
                    put(m, At(b, 0), 0, Count(nonneg(0))), b, f, flags_or(f, Bits(False, False, True, False, False, False, False)), kind
                )),
                step(otherwise(cong(is_gone, branch(nat_eq_refl(b), Refl())), Refl()), Refl()),
            ))


def goes(
    m: Memory, n: Memory, b: Nat, f: Flags, out: Out[Unit], head: Head[n, b, f], first: Eq[out, last_part(b)(n)],
    others: Pi[Nat, lambda c: Pi[Nat, lambda o: Fn[Eq[c == b, False], Eq[n.heap(c)(o), m.heap(c)(o)]]]],
    names: Pi[Nat, lambda x: Eq[n.globals(x), m.globals(x)]], next: Eq[n.next, m.next],
) -> Freed[m, b, out]:
    return Frees(
        Mem(cleared(marked(n, b, f).heap, b), n.globals, n.next), trans(first, last_goes(n, b, f, head)),
        lambda o: branch(nat_eq_refl(b), Refl()),
        lambda c: lambda o: lambda apart: trans(otherwise(apart, poked_other(
            put(n, At(b, 0), 0, Count(nonneg(0))), b, 12, State(flags_or(f, Bits(False, False, True, False, False, False, False))), c, o, apart
        )), trans(poked_other(n, b, 0, Count(nonneg(0)), c, o, apart), others(c)(o)(apart))),
        names, next,
    )


def untracked(m: Memory, b: Nat, f: Flags) -> Memory:
    return put(m, At(b, 0), 12, State(flags_and(f, flags_not(tracked_bit()))))


def untracks(m: Memory, b: Nat, f: Flags, flags: Eq[as_flags(m, m.heap(b)(12)), Done(m, f)], kind: Eq[
    same_kind(m.heap(b)(12), State(f)), True
]) -> Eq[bind(untrack(m, At(b, 0)), lambda m: lambda _: Done(m, Tt())), Done(untracked(m, b, f), Tt())]:
    return step(step(flags, writes_flags(m, b, f, flags_and(f, flags_not(tracked_bit())), kind)), Refl())


def as_freed(m: Memory, b: Nat, out: Out[Unit], other: Out[Unit], same: Eq[out, other], freed: Freed[m, b, other]) -> Freed[m, b, out]:
    match freed:
        case Frees(after, ended, gone, others, names, next):
            return Frees(after, trans(same, ended), gone, others, names, next)


def lets_go(m: Memory, b: Nat, f: Flags, c: Bool, head: Head[m, b, f], known: Eq[not flags_zero(flags_and(f, tracked_bit())), c]) -> Freed[
    m, b, bind(bind(untrack(m, At(b, 0)), lambda m: lambda _: Done(m, Tt())) if c else Done(m, Tt()), lambda m: lambda _: last_part(b)(m))
]:
    match c, head:
        case (False, _):
            return goes(m, m, b, f, last_part(b)(m), head, Refl(), lambda c: lambda o: lambda _: Refl(), lambda x: Refl(), Refl())
        case (True, Heads(count, counted, flags, kind)):
            return goes(
                m, untracked(m, b, f), b, flags_and(f, flags_not(tracked_bit())),
                bind(bind(untrack(m, At(b, 0)), lambda m: lambda _: Done(m, Tt())), lambda m: lambda _: last_part(b)(m)),
                Heads(count, counted, cong(lambda c: as_flags(untracked(m, b, f), c), branch(nat_eq_refl(b), Refl())), cong(
                    lambda c: same_kind(c, State(flags_and(f, flags_not(tracked_bit())))), branch(nat_eq_refl(b), Refl())
                )),
                step(untracks(m, b, f, flags, kind), Refl()),
                lambda c: lambda o: lambda apart: poked_other(m, b, 12, State(flags_and(f, flags_not(tracked_bit()))), c, o, apart),
                lambda x: Refl(), Refl(),
            )


def frees(w: World, h: Host, m: Memory, b: Nat, f: Flags, head: Head[m, b, f]) -> Freed[m, b, pcc_rt_object_free(w, h, m, At(b, 0))]:
    """The block ends, and that is all that happens."""
    match head:
        case Heads(_, _, flags, _):
            return as_freed(m, b, pcc_rt_object_free(w, h, m, At(b, 0)), bind(
                bind(untrack(m, At(b, 0)), lambda m: lambda _: Done(m, Tt())) if not flags_zero(flags_and(f, tracked_bit())) else Done(m, Tt()),
                lambda m: lambda _: last_part(b)(m),
            ), step(flags, Refl()), lets_go(m, b, f, not flags_zero(flags_and(f, tracked_bit())), head, Refl()))


def frees_once(w: World, h: Host, m: Memory, b: Nat, gone: Eq[m.heap(b)(12), Gone()]) -> Eq[pcc_rt_object_free(w, h, m, At(b, 0)), Fault()]:
    """A second release stops the process in this model, and touches nothing."""
    return cong(lambda c: bind(as_flags(m, c), lambda m: lambda t1: bind(
        bind(untrack(m, At(b, 0)), lambda m: lambda _: Done(m, Tt())) if not flags_zero(flags_and(t1, tracked_bit())) else Done(m, Tt()),
        lambda m: lambda _: last_part(b)(m),
    )), gone)
