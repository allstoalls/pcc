"""A count that is made and given up again need not be made at all.

The functional layer retains what it reads out of an object and releases it
after the operation. When the code between the two only reads, or retains more,
``CountedObjects.take_back`` leaves both out.

``same_counts``: the heap has the same counts and owners with the two as
without them, for every object and whatever stands in between, and the same
objects, references, holds and roots (``same_rest``). ``stays_alive``: the
release that is left out would not have ended the object, so its end is not
missing either. ``no_trace`` says the same of the code that compiled programs
run for the two: it ends, with every word of memory as it was. For a constant
of the language neither does anything (``constants_too``).

``taken_back_source.py`` says what may stand in between. That nothing else ends
the object there is the premise of the counted heap: another thread does not
release an object of this one without an owner of its own.
"""
from __future__ import annotations

from pcc.proof.arithmetic import nat_eq_refl, nat_eq_true
from pcc.proof.collection import tally
from pcc.proof.collector_counted_code import release, retain
from pcc.proof.collector_counted_discard import stores_word
from pcc.proof.collector_counted_memory import Address, Host, Number, Word, word_plain
from pcc.proof.collector_counted_words import is_number, minus, plus
from pcc.proof.collector_counted_slot_loop import loads, put_elsewhere, put_here
from pcc.proof.collector_refinement import branch, step
from pcc.proof.heap_safety import Acquire, Heap, Release, lower, perform
from pcc.proof.loops import known
from pcc.proof.memory import At, Count, Done, Memory, Out, World, bind, put
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, Tt, Unit, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Nat, Pi, linear, nonneg, rewrite, suc
from pcc.proof.taken_back_source import Between, Reads, RetainsToo, does


def through(h: Heap, steps: list[Between]) -> Heap:
    match steps:
        case []:
            return h
        case [step, *rest]:
            return through(does(h, step), rest)


def one_off(hit: Bool, n: Nat) -> Eq[lower(hit, tally(hit, n)), n]:
    match hit:
        case True:
            return Refl()
        case False:
            return Refl()


def either_order(a: Bool, b: Bool, n: Nat, m: Nat, same: Eq[n, tally(a, m)]) -> Eq[tally(b, n), tally(a, tally(b, m))]:
    match a, b:
        case (True, True):
            return cong(lambda k: suc(k), same)
        case (True, False):
            return same
        case (False, True):
            return cong(lambda k: suc(k), same)
        case (False, False):
            return same


def one_ahead(with_it: Heap, h: Heap, v: Nat, steps: list[Between], x: Nat,
              counts: Eq[with_it.counts(x), tally(v == x, h.counts(x))], owners: Eq[with_it.owners(x), tally(v == x, h.owners(x))]) -> And[
        Eq[through(with_it, steps).counts(x), tally(v == x, through(h, steps).counts(x))],
        Eq[through(with_it, steps).owners(x), tally(v == x, through(h, steps).owners(x))]]:
    """The heap with the retained object is one count ahead at every step."""
    match steps:
        case []:
            return Both(counts, owners)
        case [Reads(), *rest]:
            return one_ahead(with_it, h, v, rest, x, counts, owners)
        case [RetainsToo(u), *rest]:
            return one_ahead(perform(with_it, Acquire(u)), perform(h, Acquire(u)), v, rest, x,
                             either_order(v == x, u == x, with_it.counts(x), h.counts(x), counts),
                             either_order(v == x, u == x, with_it.owners(x), h.owners(x), owners))


def with_both(h: Heap, v: Nat, steps: list[Between]) -> Heap:
    """Retain ``v``, do the steps and release it."""
    return perform(through(perform(h, Acquire(v)), steps), Release(v))


def same_counts(h: Heap, v: Nat, steps: list[Between], x: Nat) -> And[
        Eq[with_both(h, v, steps).counts(x), through(h, steps).counts(x)],
        Eq[with_both(h, v, steps).owners(x), through(h, steps).owners(x)]]:
    match one_ahead(perform(h, Acquire(v)), h, v, steps, x, Refl(), Refl()):
        case Both(counts, owners):
            return Both(trans(cong(lambda n: lower(v == x, n), counts), one_off(v == x, through(h, steps).counts(x))),
                        trans(cong(lambda n: lower(v == x, n), owners), one_off(v == x, through(h, steps).owners(x))))


def rest_of(with_it: Heap, h: Heap, v: Nat, steps: list[Between], live: Eq[with_it.live, h.live], edges: Eq[with_it.edges, h.edges]) -> And[
        Eq[perform(through(with_it, steps), Release(v)).live, through(h, steps).live],
        Eq[perform(through(with_it, steps), Release(v)).edges, through(h, steps).edges]]:
    match steps:
        case []:
            return Both(live, edges)
        case [Reads(), *rest]:
            return rest_of(with_it, h, v, rest, live, edges)
        case [RetainsToo(u), *rest]:
            return rest_of(perform(with_it, Acquire(u)), perform(h, Acquire(u)), v, rest, live, edges)


def same_rest(h: Heap, v: Nat, steps: list[Between]) -> And[
        Eq[with_both(h, v, steps).live, through(h, steps).live], Eq[with_both(h, v, steps).edges, through(h, steps).edges]]:
    """No object ends or moves, and none of them has another reference in it."""
    return rest_of(perform(h, Acquire(v)), h, v, steps, Refl(), Refl())


def tally_keeps(hit: Bool, n: Nat, some: Eq[1 <= n, True]) -> Eq[1 <= tally(hit, n), True]:
    match hit:
        case True:
            return Refl()
        case False:
            return some


def still_counted(h: Heap, steps: list[Between], x: Nat, some: Eq[1 <= h.counts(x), True]) -> Eq[1 <= through(h, steps).counts(x), True]:
    match steps:
        case []:
            return some
        case [Reads(), *rest]:
            return still_counted(h, rest, x, some)
        case [RetainsToo(u), *rest]:
            return still_counted(perform(h, Acquire(u)), rest, x, tally_keeps(u == x, h.counts(x), some))


def own_hit(v: Nat, n: Nat) -> Eq[tally(v == v, n), suc(n)]:
    return rewrite(nat_eq_refl(v), Refl())


def more_than_one(n: Nat, before: Nat, one: Eq[n, suc(before)], some: Eq[1 <= before, True]) -> Eq[n == 1, False]:
    match known(n == 1):
        case Inl(last):
            return absurd(linear(nat_eq_true(n, 1, last), one, some))
        case Inr(no):
            return no


def stays_alive(h: Heap, v: Nat, steps: list[Between], alive: Eq[1 <= h.counts(v), True]) -> Eq[
        through(perform(h, Acquire(v)), steps).counts(v) == 1, False]:
    """The count that the release finds is not the last one, so the release ends nothing."""
    match one_ahead(perform(h, Acquire(v)), h, v, steps, v, Refl(), Refl()):
        case Both(counts, _):
            return more_than_one(through(perform(h, Acquire(v)), steps).counts(v), through(h, steps).counts(v),
                                 trans(counts, own_hit(v, through(h, steps).counts(v))), still_counted(h, steps, v, alive))


# -- the code ----------------------------------------------------------------

def both_calls(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, x: Word) -> Out[Unit]:
    return bind(retain(w, h, m, empty, pools, x), lambda k: lambda _: release(fuel, w, h, k, empty, pools, x))


def constants_too(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, x: Word, constant: Eq[word_plain(x), False]) -> Eq[
        both_calls(fuel, w, h, m, empty, pools, x), Done(m, Tt())]:
    return rewrite(constant, Refl())


def counted_up(m: Memory, v: Nat, n: Nat) -> Memory:
    return put(m, At(v, 0), 0, Count(nonneg(suc(n))))


def counted_down(m: Memory, v: Nat, n: Nat) -> Memory:
    return put(counted_up(m, v, n), At(v, 0), 0, Count(nonneg(suc(n)) - nonneg(1)))


def word_as_before(m: Memory, v: Nat, n: Nat, there: Eq[m.heap(v)(0), Count(nonneg(n))], b: Nat, o: Nat) -> Eq[
        counted_down(m, v, n).heap(b)(o), m.heap(b)(o)]:
    match o:
        case 0:
            match known(b == v):
                case Inr(apart):
                    return trans(put_elsewhere(counted_up(m, v, n), v, Count(nonneg(suc(n)) - nonneg(1)), b, apart),
                                 put_elsewhere(m, v, Count(nonneg(suc(n))), b, apart))
                case Inl(yes):
                    match nat_eq_true(b, v, yes):
                        case Refl():
                            one: Eq[nonneg(suc(n)) - nonneg(1), nonneg(n)] = linear()
                            return trans(put_here(counted_up(m, v, n), v, Count(nonneg(suc(n)) - nonneg(1))),
                                         trans(cong(lambda i: Count(i), one), sym(there)))
        case _:
            return Refl()


def no_trace(fuel: Nat, w: World, h: Host, m: Memory, empty: Nat, pools: Nat, v: Nat, n: Nat,
             there: Eq[m.heap(v)(0), Count(nonneg(n))], alive: Eq[1 <= n, True]) -> And[
        Eq[both_calls(fuel, w, h, m, empty, pools, Address(At(v, 0))), Done(counted_down(m, v, n), Tt())],
        Pi[Nat, lambda b: Pi[Nat, lambda o: Eq[counted_down(m, v, n).heap(b)(o), m.heap(b)(o)]]]]:
    """The two calls end, and leave every word of memory as it was."""
    k = counted_up(m, v, n)
    one_more: Eq[plus(m, Number(nonneg(n)), Number(nonneg(1))), Done(m, Number(nonneg(suc(n))))] = Refl()
    last: Eq[is_number(k, Number(nonneg(suc(n))), 1), Done(k, suc(n) == 1)] = Refl()
    one_less: Eq[minus(k, Number(nonneg(suc(n))), Number(nonneg(1))), Done(k, Number(nonneg(suc(n)) - nonneg(1)))] = Refl()
    here = put_here(m, v, Count(nonneg(suc(n))))
    up: Eq[retain(w, h, m, empty, pools, Address(At(v, 0))), Done(k, Tt())] = step(
        loads(m, v, 0, Count(nonneg(n)), Number(nonneg(n)), there, Refl()),
        step(one_more, step(stores_word(m, v, 0, 0, Number(nonneg(suc(n))), Count(nonneg(n)), there, Refl()), Refl())))
    down: Eq[release(fuel, w, h, k, empty, pools, Address(At(v, 0))), Done(counted_down(m, v, n), Tt())] = step(
        loads(k, v, 0, Count(nonneg(suc(n))), Number(nonneg(suc(n))), here, Refl()),
        step(last, branch(cong(lambda last: not last, more_than_one(suc(n), n, Refl(), alive)), step(one_less, step(
            stores_word(k, v, 0, 0, Number(nonneg(suc(n)) - nonneg(1)), Count(nonneg(suc(n))), here, Refl()), Refl())))))
    return Both(step(up, down), lambda b: lambda o: word_as_before(m, v, n, there, b, o))
