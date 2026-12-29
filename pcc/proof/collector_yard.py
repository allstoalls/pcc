"""``_collect`` ends the storage of one dead object: what that changes, and what it leaves alone."""
from __future__ import annotations

from pcc.proof.collector_disposal_kind import deferred_kind

from dataclasses import dataclass

from pcc.proof.arithmetic import both, nat_eq_refl, nat_eq_true
from pcc.proof.collection import tally
from pcc.proof.collector_batch import at
from pcc.proof.collector_clear import Pays, can_pay, drop, head_false, pays_next, releases, rest_false, spends_live
from pcc.proof.collector_ground import Ground, first_or, last_or, not_the_slot, pick_number
from pcc.proof.collector_refinement import (
    and_left_false, both_false, branch, differ, look, missed, otherwise, reads_ptr, step, true_is_false,
)
from pcc.proof.collector_worklist import beside
from pcc.proof.memory import (
    At, Cell, Count, Done, Fault, Field, Gone, Link, Mem, Memory, Null, Out, Ptr, Slot, World, bind, cleared, dispose, end_base, end_owned, end_slot, free, is_gone,
    is_null, is_tagged, load_ptr, put, release, visit_slots,
)
from pcc.proof.prelude import Cons, Empty, Eq, Inl, Inr, List, Nil, Refl, Tt, Unit, absurd, cong, monus, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, nonneg


class Yard(Data):
    """The memory after the clearing, the tags of the objects, and the two arrays that the loop writes."""


@dataclass(frozen=True)
class Fence(Yard):
    s: Ground
    kind: Fn[Nat, Int]
    desk: Nat
    bag: Nat


def loose(y: Yard, off: Fn[Nat, Bool], b: Nat, o: Nat) -> Bool:
    """The words that may differ from the start of the loop: ended blocks, counts and the arrays."""
    return off(b) or ((y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag))


class Standing[y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory](Data):
    """The blocks ``off`` have ended. The other objects that are not ``quiet`` have these counts."""


@dataclass(frozen=True)
class Stand[y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory](Standing[y, off, quiet, counts, m]):
    counted: Pi[Nat, lambda v: Fn[Eq[y.s.thing(v), True], Eq[quiet(v), False], Eq[m.heap(v)(0), Count(nonneg(counts(v)))]]]
    same: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[loose(y, off, b, o), False], Eq[m.heap(b)(o), y.s.base.heap(b)(o)]]]]
    ended: Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[off(b), True], Eq[m.heap(b)(o), Gone()]]]]
    names: Pi[Nat, lambda x: Eq[m.globals(x), y.s.base.globals(x)]]
    next: Eq[m.next, y.s.base.next]


def Objects(y: Yard, off: Fn[Nat, Bool]) -> Type:
    """Only objects end."""
    return Pi[Nat, lambda v: Fn[Eq[off(v), True], Eq[y.s.thing(v), True]]]


def NoClass(y: Yard, off: Fn[Nat, Bool]) -> Type:
    """No class ends."""
    return Pi[Nat, lambda v: Fn[Eq[off(v), True], Eq[deferred_kind(y.kind(v)), False]]]


def joins(off: Fn[Nat, Bool], u: Nat) -> Fn[Nat, Bool]:
    return lambda v: off(v) or v == u


def places(y: Yard, off: Fn[Nat, Bool], b: Nat, o: Nat, c: Nat, p: Nat, e: Eq[b, c], f: Eq[o, p]) -> Eq[
    loose(y, off, b, o), loose(y, off, c, p)
]:
    match e, f:
        case (Refl(), Refl()):
            return Refl()


def outside(
    y: Yard, off: Fn[Nat, Bool], b: Nat, o: Nat, b0: Nat, o0: Nat, new: Cell, old: Cell, end: Cell,
    hit: Eq[loose(y, off, b0, o0), True], free: Eq[loose(y, off, b, o), False], rest: Eq[old, end],
) -> Eq[(new if b == b0 else old) if o == o0 else old, end]:
    match look(o == o0), look(b == b0):
        case (Inr(no), _):
            return beside(o == o0, b == b0, new, old, end, no, rest)
        case (_, Inr(no)):
            return missed(o == o0, b == b0, new, old, end, no, rest)
        case (Inl(same_o), Inl(same_b)):
            return missed(o == o0, b == b0, new, old, end, differ(b, b0, lambda e: true_is_false(
                loose(y, off, b, o), trans(places(y, off, b, o, b0, o0, e, nat_eq_true(o, o0, same_o)), hit), free
            )), rest)


def poked(
    y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], next_quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], next_counts: Fn[Nat, Nat],
    m: Memory, b0: Nat, o0: Nat, new: Cell, hit: Eq[loose(y, off, b0, o0), True], alive: Eq[off(b0), False],
    standing: Standing[y, off, quiet, counts, m],
    counted: Pi[Nat, lambda v: Fn[
        Eq[y.s.thing(v), True], Eq[next_quiet(v), False],
        Eq[put(m, At(b0, o0), 0, new).heap(v)(0), Count(nonneg(next_counts(v)))],
    ]],
) -> Standing[y, off, next_quiet, next_counts, put(m, At(b0, o0), 0, new)]:
    """A write to a word that may differ, in a block that has not ended."""
    match standing:
        case Stand(_, same, ended, names, next):
            return Stand(
                counted,
                lambda b: lambda o: lambda e: outside(
                    y, off, b, o, b0, o0, new, m.heap(b)(o), y.s.base.heap(b)(o), hit, e, same(b)(o)(e)
                ),
                lambda b: lambda o: lambda e: not_the_slot(
                    b, o, b0, o0, lambda b: lambda _: off(b), new, m.heap(b)(o), Gone(), e, alive, ended(b)(o)(e)
                ),
                names, next,
            )


def is_loose_count(y: Yard, off: Fn[Nat, Bool], x: Nat, tx: Eq[y.s.thing(x), True]) -> Eq[loose(y, off, x, 0), True]:
    return last_or(off(x), (y.s.thing(x) and 0 == 0) or (x == y.desk or x == y.bag), first_or(
        y.s.thing(x) and 0 == 0, x == y.desk or x == y.bag, both(tx, Refl())
    ))


def lowers(
    y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, x: Nat, n: Nat, tx: Eq[y.s.thing(x), True],
    alive: Eq[off(x), False], standing: Standing[y, off, quiet, counts, m],
) -> Standing[y, off, quiet, at(x, n, counts), put(m, At(x, 0), 0, Count(nonneg(n)))]:
    """A new count for one object."""
    match standing:
        case Stand(counted, same, ended, names, next):
            return poked(
                y, off, quiet, quiet, counts, at(x, n, counts), m, x, 0, Count(nonneg(n)), is_loose_count(y, off, x, tx), alive,
                Stand(counted, same, ended, names, next),
                lambda v: lambda t: lambda q: pick_number(v == x, n, counts(v), m.heap(v)(0), counted(v)(t)(q)),
            )


def silences(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, x: Nat, tx: Eq[y.s.thing(x), True],
    alive: Eq[off(x), False], standing: Standing[y, off, off, counts, m],
) -> Standing[y, off, joins(off, x), counts, put(m, At(x, 0), 0, Count(nonneg(0)))]:
    """The count of an object that ends is set to zero."""
    match standing:
        case Stand(counted, same, ended, names, next):
            return poked(
                y, off, off, joins(off, x), counts, counts, m, x, 0, Count(nonneg(0)), is_loose_count(y, off, x, tx), alive,
                Stand(counted, same, ended, names, next),
                lambda v: lambda t: lambda q: missed(
                    0 == 0, v == x, Count(nonneg(0)), m.heap(v)(0), Count(nonneg(counts(v))), rest_false(off(v), v == x, q),
                    counted(v)(t)(head_false(off(v), v == x, q)),
                ),
            )


def kept_block(same: Bool, old: Cell, no: Eq[same, False]) -> Eq[Gone() if same else old, old]:
    match no:
        case Refl():
            return Refl()


def gone_block(a: Bool, same: Bool, old: Cell, e: Eq[a or same, True], ended: Fn[Eq[a, True], Eq[old, Gone()]]) -> Eq[
    Gone() if same else old, Gone()
]:
    match a, same:
        case (_, True):
            return Refl()
        case (True, False):
            return ended(Refl())
        case (False, False):
            return impossible(e)


def ends_block(
    y: Yard, off: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, x: Nat, standing: Standing[y, off, joins(off, x), counts, m],
) -> Standing[y, joins(off, x), joins(off, x), counts, Mem(cleared(m.heap, x), m.globals, m.next)]:
    match standing:
        case Stand(counted, same, ended, names, next):
            return Stand(
                lambda v: lambda t: lambda q: trans(kept_block(v == x, m.heap(v)(0), rest_false(off(v), v == x, q)), counted(v)(t)(q)),
                lambda b: lambda o: lambda e: trans(
                    kept_block(b == x, m.heap(b)(o), rest_false(off(b), b == x, head_false(
                        off(b) or b == x, (y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), e
                    ))),
                    same(b)(o)(both_false(
                        off(b), (y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), head_false(off(b), b == x, head_false(
                            off(b) or b == x, (y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), e
                        )),
                        rest_false(off(b) or b == x, (y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), e),
                    )),
                ),
                lambda b: lambda o: lambda e: gone_block(off(b), b == x, m.heap(b)(o), e, ended(b)(o)),
                names, next,
            )


# -- the slots at the end ----------------------------------------------------

class Ending[y: Yard, u: Nat, slots: List[Slot], kids: List[Nat]](Data):
    """The slots of ``u`` after the clearing. ``kids`` are the classes that they still name."""


@dataclass(frozen=True)
class EndingNil[y: Yard, u: Nat](Ending[y, u, Nil(), Nil()]):
    pass


@dataclass(frozen=True)
class EndingBorrowed[y: Yard, u: Nat, place: Ptr, role: Int, slots: List[Slot], kids: List[Nat]](
    Ending[y, u, Cons(Field(place, role), slots), kids]
):
    owned: Eq[role == nonneg(1), False]
    base: Eq[role == nonneg(2), False]
    more: Ending[y, u, slots, kids]


@dataclass(frozen=True)
class EndingEmpty[y: Yard, u: Nat, b: Nat, o: Nat, role: Int, slots: List[Slot], kids: List[Nat]](
    Ending[y, u, Cons(Field(At(b, o), role), slots), kids]
):
    """A slot that names no object: an owned one after the clearing, or a missing base."""
    q: Ptr
    strong: Eq[role == nonneg(1) or role == nonneg(2), True]
    mine: Eq[b == u or not y.s.thing(b), True]
    apart: Eq[(y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), False]
    word: Eq[y.s.base.heap(b)(o), Link(q)]
    plain: Eq[is_null(q) or is_tagged(q), True]
    more: Ending[y, u, slots, kids]


@dataclass(frozen=True)
class EndingClass[y: Yard, u: Nat, b: Nat, o: Nat, role: Int, c: Nat, slots: List[Slot], kids: List[Nat]](
    Ending[y, u, Cons(Field(At(b, o), role), slots), Cons(c, kids)]
):
    """The class of an instance, or a base of a class."""
    owned: Eq[role == nonneg(1), False]
    base: Eq[role == nonneg(2), True]
    mine: Eq[b == u or not y.s.thing(b), True]
    apart: Eq[(y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), False]
    word: Eq[y.s.base.heap(b)(o), Link(At(c, 0))]
    thing: Eq[y.s.thing(c), True]
    tag: Eq[deferred_kind(y.kind(c)), True]
    more: Ending[y, u, slots, kids]


def every(v: Nat) -> Bool:
    """Every named class gives up a count."""
    return False


def Aside(y: Yard, m: Memory, after: Memory) -> Type:
    """No block changes that is not an object."""
    return Pi[Nat, lambda b: Pi[Nat, lambda o: Fn[Eq[y.s.thing(b), False], Eq[after.heap(b)(o), m.heap(b)(o)]]]]


class Slotted[y: Yard, off: Fn[Nat, Bool], u: Nat, counts: Fn[Nat, Nat], m: Memory, out: Out[Unit]](Data):
    pass


@dataclass(frozen=True)
class Slots[y: Yard, off: Fn[Nat, Bool], u: Nat, counts: Fn[Nat, Nat], m: Memory, out: Out[Unit]](Slotted[y, off, u, counts, m, out]):
    after: Memory
    ended: Eq[out, Done(after, Tt())]
    standing: Standing[y, off, joins(off, u), counts, after]
    zero: Eq[after.heap(u)(0), Count(nonneg(0))]
    aside: Aside(y, m, after)


def end_all(m: Memory, slots: List[Slot]) -> Out[Unit]:
    return visit_slots(lambda m: lambda slot: lambda role: end_slot(m, slot, role), m, slots)


def no_thing(a: Bool, t: Bool, e: Eq[a or not t, True], no: Eq[a, False]) -> Eq[t, False]:
    match a, t:
        case (True, _):
            return absurd(true_is_false(True, Refl(), no))
        case (False, False):
            return Refl()
        case (False, True):
            return impossible(e)


def second_true(a: Bool, b: Bool, e: Eq[a or b, True], no: Eq[a, False]) -> Eq[b, True]:
    match no:
        case Refl():
            return e


def class_stays(y: Yard, off: Fn[Nat, Bool], c: Nat, classes: NoClass(y, off), tag: Eq[deferred_kind(y.kind(c)), True]) -> Eq[
    off(c), False
]:
    match look(off(c)):
        case Inr(no):
            return no
        case Inl(yes):
            return absurd(true_is_false(deferred_kind(y.kind(c)), tag, classes(c)(yes)))


def loud_class(
    y: Yard, off: Fn[Nat, Bool], u: Nat, c: Nat, classes: NoClass(y, off), plain_u: Eq[deferred_kind(y.kind(u)), False],
    tag: Eq[deferred_kind(y.kind(c)), True],
) -> Eq[joins(off, u)(c), False]:
    return both_false(off(c), c == u, class_stays(y, off, c, classes, tag), differ(c, u, lambda same: true_is_false(
        deferred_kind(y.kind(c)), tag, trans(cong(lambda x: deferred_kind(y.kind(x)), same), plain_u)
    )))


def count_of(
    y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, c: Nat,
    standing: Standing[y, off, quiet, counts, m], thing: Eq[y.s.thing(c), True], loud: Eq[quiet(c), False],
) -> Eq[m.heap(c)(0), Count(nonneg(counts(c)))]:
    match standing:
        case Stand(counted, _, _, _, _):
            return counted(c)(thing)(loud)


def not_off(y: Yard, off: Fn[Nat, Bool], u: Nat, b: Nat, objects: Objects(y, off), alive: Eq[off(u), False], mine: Eq[
    b == u or not y.s.thing(b), True
]) -> Eq[off(b), False]:
    match look(off(b)), look(b == u):
        case (Inr(no), _):
            return no
        case (Inl(yes), Inl(same)):
            return trans(cong(lambda x: off(x), nat_eq_true(b, u, same)), alive)
        case (Inl(yes), Inr(other)):
            return absurd(true_is_false(y.s.thing(b), objects(b)(yes), no_thing(b == u, y.s.thing(b), mine, other)))


def slot_word(
    y: Yard, off: Fn[Nat, Bool], quiet: Fn[Nat, Bool], counts: Fn[Nat, Nat], m: Memory, u: Nat, b: Nat, o: Nat, q: Ptr,
    objects: Objects(y, off), alive: Eq[off(u), False], standing: Standing[y, off, quiet, counts, m],
    mine: Eq[b == u or not y.s.thing(b), True], apart: Eq[(y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), False],
    word: Eq[y.s.base.heap(b)(o), Link(q)],
) -> Eq[load_ptr(m, At(b, o), 0), Done(m, q)]:
    match standing:
        case Stand(_, same, _, _, _):
            return reads_ptr(m, At(b, o), 0, q, trans(same(b)(o)(both_false(
                off(b), (y.s.thing(b) and o == 0) or (b == y.desk or b == y.bag), not_off(y, off, u, b, objects, alive, mine), apart
            )), word))


def nothing_there(m: Memory, q: Ptr, other: Out[Unit], plain: Eq[is_null(q) or is_tagged(q), True]) -> Eq[
    Done(m, Tt()) if is_null(q) or is_tagged(q) else other, Done(m, Tt())
]:
    return branch(plain, Refl())


def owned_empty(
    m: Memory, p: Ptr, q: Ptr, load: Eq[load_ptr(m, p, 0), Done(m, q)], plain: Eq[is_null(q) or is_tagged(q), True],
) -> Eq[end_owned(m, p), Done(m, Tt())]:
    return step(load, nothing_there(m, q, Fault(), plain))


def base_empty(
    m: Memory, p: Ptr, q: Ptr, load: Eq[load_ptr(m, p, 0), Done(m, q)], plain: Eq[is_null(q) or is_tagged(q), True],
) -> Eq[end_base(m, p), Done(m, Tt())]:
    return step(load, nothing_there(m, q, release(m, q), plain))


def base_gives(
    m: Memory, p: Ptr, c: Nat, after: Memory, load: Eq[load_ptr(m, p, 0), Done(m, At(c, 0))],
    gives: Eq[release(m, At(c, 0)), Done(after, Tt())],
) -> Eq[end_base(m, p), Done(after, Tt())]:
    return step(load, gives)


def either_end(
    a: Bool, b: Bool, x: Out[Unit], y: Out[Unit], z: Out[Unit], e: Eq[a or b, True], first: Eq[x, z], second: Eq[y, z],
) -> Eq[x if a else (y if b else z), z]:
    match a, b:
        case (True, _):
            return first
        case (False, True):
            return second
        case (False, False):
            return impossible(e)


def second_end(
    a: Bool, b: Bool, x: Out[Unit], y: Out[Unit], z: Out[Unit], end: Out[Unit], no: Eq[a, False], yes: Eq[b, True], second: Eq[y, end],
) -> Eq[x if a else (y if b else z), end]:
    match no, yes:
        case (Refl(), Refl()):
            return second


def ends_empty(m: Memory, p: Ptr, role: Int, q: Ptr, strong: Eq[role == nonneg(1) or role == nonneg(2), True], load: Eq[
    load_ptr(m, p, 0), Done(m, q)
], plain: Eq[is_null(q) or is_tagged(q), True]) -> Eq[end_slot(m, p, role), Done(m, Tt())]:
    return either_end(
        role == nonneg(1), role == nonneg(2), end_owned(m, p), end_base(m, p), Done(m, Tt()), strong, owned_empty(m, p, q, load, plain),
        base_empty(m, p, q, load, plain),
    )


def ends_class(m: Memory, p: Ptr, role: Int, c: Nat, after: Memory, owned: Eq[role == nonneg(1), False], base: Eq[
    role == nonneg(2), True
], load: Eq[load_ptr(m, p, 0), Done(m, At(c, 0))], gives: Eq[release(m, At(c, 0)), Done(after, Tt())]) -> Eq[
    end_slot(m, p, role), Done(after, Tt())
]:
    return second_end(
        role == nonneg(1), role == nonneg(2), end_owned(m, p), end_base(m, p), Done(m, Tt()), Done(after, Tt()), owned, base,
        base_gives(m, p, c, after, load, gives),
    )


def ends_first(
    y: Yard, off: Fn[Nat, Bool], u: Nat, counts: Fn[Nat, Nat], less: Fn[Nat, Nat], m: Memory, middle: Memory, out: Out[Unit],
    rest: Out[Unit], runs: Eq[out, rest], same: Eq[counts, less], kept: Aside(y, m, middle), more: Slotted[y, off, u, less, middle, rest],
) -> Slotted[y, off, u, counts, m, out]:
    match runs, same, more:
        case (Refl(), Refl(), Slots(after, ended, standing, zero, aside)):
            return Slots(
                after, ended, standing, zero, lambda b: lambda o: lambda e: trans(aside(b)(o)(e), kept(b)(o)(e))
            )


def ends_slots(
    y: Yard, off: Fn[Nat, Bool], u: Nat, counts: Fn[Nat, Nat], m: Memory, slots: List[Slot], kids: List[Nat],
    objects: Objects(y, off), classes: NoClass(y, off), alive: Eq[off(u), False], plain_u: Eq[deferred_kind(y.kind(u)), False],
    standing: Standing[y, off, joins(off, u), counts, m], zero: Eq[m.heap(u)(0), Count(nonneg(0))],
    ending: Ending[y, u, slots, kids], pays: Pays(lambda v: every(v), counts, kids),
) -> Slotted[y, off, u, drop(lambda v: every(v), counts, kids), m, end_all(m, slots)]:
    match slots, ending:
        case (Nil(), EndingNil()):
            return Slots(m, Refl(), standing, zero, lambda b: lambda o: lambda e: Refl())
        case (Cons(Field(place, role), rest), EndingBorrowed(owned, base, more)):
            return ends_first(
                y, off, u, drop(lambda v: every(v), counts, kids), drop(lambda v: every(v), counts, kids), m, m,
                end_all(m, Cons(Field(place, role), rest)), end_all(m, rest), step(otherwise(owned, otherwise(base, Refl())), Refl()),
                Refl(), lambda b: lambda o: lambda e: Refl(),
                ends_slots(y, off, u, counts, m, rest, kids, objects, classes, alive, plain_u, standing, zero, more, pays),
            )
        case (Cons(Field(At(b, o), role), rest), EndingEmpty(q, strong, mine, apart, word, plain, more)):
            return ends_first(
                y, off, u, drop(lambda v: every(v), counts, kids), drop(lambda v: every(v), counts, kids), m, m,
                end_all(m, Cons(Field(At(b, o), role), rest)), end_all(m, rest),
                step(ends_empty(m, At(b, o), role, q, strong, slot_word(
                    y, off, joins(off, u), counts, m, u, b, o, q, objects, alive, standing, mine, apart, word
                ), plain), Refl()),
                Refl(), lambda b: lambda o: lambda e: Refl(),
                ends_slots(y, off, u, counts, m, rest, kids, objects, classes, alive, plain_u, standing, zero, more, pays),
            )
        case (Cons(Field(At(b, o), role), rest), EndingClass(owned, base, mine, apart, word, thing, tag, more)):
            match kids:
                case Cons(c, others):
                    return ends_first(
                        y, off, u, drop(lambda v: every(v), counts, Cons(c, others)),
                        drop(lambda v: every(v), at(c, monus(counts(c), 1), counts), others), m,
                        put(m, At(c, 0), 0, Count(nonneg(monus(counts(c), 1)))),
                        end_all(m, Cons(Field(At(b, o), role), rest)),
                        end_all(put(m, At(c, 0), 0, Count(nonneg(monus(counts(c), 1)))), rest),
                        step(ends_class(
                            m, At(b, o), role, c, put(m, At(c, 0), 0, Count(nonneg(monus(counts(c), 1)))), owned, base,
                            slot_word(y, off, joins(off, u), counts, m, u, b, o, At(c, 0), objects, alive, standing, mine, apart, word),
                            releases(
                                m, c, counts(c), count_of(y, off, joins(off, u), counts, m, c, standing, thing, loud_class(
                                    y, off, u, c, classes, plain_u, tag
                                )),
                                can_pay(lambda v: every(v), counts, c, others, pays, Refl()),
                            ),
                        ), Refl()),
                        Refl(),
                        lambda b: lambda o: lambda e: missed(
                            o == 0, b == c, Count(nonneg(monus(counts(c), 1))), m.heap(b)(o), m.heap(b)(o),
                            differ(b, c, lambda same: true_is_false(
                                y.s.thing(c), thing, trans(sym(cong(lambda x: y.s.thing(x), same)), e)
                            )),
                            Refl(),
                        ),
                        ends_slots(
                            y, off, u, at(c, monus(counts(c), 1), counts), put(m, At(c, 0), 0, Count(nonneg(monus(counts(c), 1)))),
                            rest, others, objects, classes, alive, plain_u,
                            lowers(
                                y, off, joins(off, u), counts, m, c, monus(counts(c), 1), thing,
                                class_stays(y, off, c, classes, tag), standing,
                            ),
                            missed(
                                0 == 0, u == c, Count(nonneg(monus(counts(c), 1))), m.heap(u)(0), Count(nonneg(0)),
                                differ(u, c, lambda same: true_is_false(
                                    deferred_kind(y.kind(c)), tag, trans(sym(cong(lambda x: deferred_kind(y.kind(x)), same)), plain_u)
                                )),
                                zero,
                            ),
                            more, pays_next(lambda v: every(v), counts, c, others, pays),
                        ),
                    )
