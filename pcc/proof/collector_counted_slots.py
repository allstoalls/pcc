"""The slot walker reports exactly the slots of a counted object that name an object.

``visits_slots`` is about the entry that the collector calls,
``pcc_gc_visit_object_slots``: for any object with a descriptor of version 2
and any visitor it calls the visitor once for each slot whose word names an
object, in order, and never for a constant or an empty slot. ``visits_part``
is the same for the entry that stops after a number of slots and says where to
go on.

A slot is read when the walk comes to it. ``walks_all`` in
``pcc.proof.collector_counted_walk`` therefore says when that makes no
difference: what the walk does is what ``pcc.proof.memory.visit_slots`` does
with the slots that named an object when it began, if each visitor call leaves
the slots ahead alone.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import le_refl, nat_eq_refl, nat_eq_true, suc_add, zero_add
from pcc.proof.collector_counted_memory import Address, Host, Number, Word, load_word, times, word_plain, word_zero
from pcc.proof.collector_counted_source import (
    pcc_gc_described_visit_slots_slice, pcc_gc_visit_object_slots, pcc_gc_visit_object_slots_slice, visit_counted_slots,
    visit_counted_slots_loop1,
)
from pcc.proof.collector_refinement import and_left_false, branch, look, missed, otherwise, reads_count, reads_ptr, step, true_is_false
from pcc.proof.memory import (
    At, Cell, Count, Done, Fault, Gone, Link, Mem, Memory, Out, Ptr, Raw, State, Unfinished, World, Zero, as_count, bind, carve, carved, cell, free, is_gone,
    load_number, put, same_kind, store,
)
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, Tt, Unit, absurd, cong, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, suc


# -- running one thing after another -----------------------------------------

def bind_bind[A: Type, B: Type, C: Type](first: Out[A], f: Fn[Memory, A, Out[B]], g: Fn[Memory, B, Out[C]]) -> Eq[
    bind(bind(first, f), g), bind(first, lambda m: lambda x: bind(f(m)(x), g))
]:
    match first:
        case Done(_, _):
            return Refl()
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def bind_same[A: Type, B: Type](
    first: Out[A], f: Fn[Memory, A, Out[B]], g: Fn[Memory, A, Out[B]], same: Pi[Memory, lambda m: Pi[A, lambda x: Eq[f(m)(x), g(m)(x)]]],
) -> Eq[bind(first, f), bind(first, g)]:
    match first:
        case Done(m, x):
            return same(m)(x)
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


# -- the walk ----------------------------------------------------------------

def names(v: Word) -> Bool:
    """The source's test that a slot holds a reference."""
    return not word_zero(v) and word_plain(v)


def slot_at(b: Nat, start: Nat, i: Nat) -> Ptr:
    return At(b, start + i * 8)


def look_at(visitor: Fn[Memory, Ptr, Int, Out[Unit]], m: Memory, p: Ptr, v: Word) -> Out[Unit]:
    return visitor(m)(p)(nonneg(1)) if names(v) else Done(m, Tt())


def walk(visitor: Fn[Memory, Ptr, Int, Out[Unit]], m: Memory, b: Nat, start: Nat, i: Nat, n: Nat) -> Out[Unit]:
    """``n`` slots from number ``i`` on, each read when its turn comes."""
    match n:
        case 0:
            return Done(m, Tt())
        case _:
            return bind(load_word(m, slot_at(b, start, i), 0), lambda m: lambda v: bind(
                look_at(visitor, m, slot_at(b, start, i), v), lambda m: lambda _: walk(visitor, m, b, start, suc(i), n - 1)
            ))


def ends(last: Nat, seen: Nat) -> Fn[Memory, Unit, Out[And[Int, Int]]]:
    return lambda m: lambda _: Done(m, Both(nonneg(last), nonneg(seen)))


def one_turn[B: Type](c: Bool, call: Out[Unit], m: Memory, f: Fn[Memory, Out[B]], g: Fn[Memory, Out[B]], same: Pi[Memory, lambda m: Eq[f(m), g(m)]]) -> Eq[
    bind(bind(call, lambda m: lambda _: Done(m, Tt())) if c else Done(m, Tt()), lambda m: lambda _: f(m)),
    bind(call if c else Done(m, Tt()), lambda m: lambda _: g(m)),
]:
    match c, call:
        case (False, _):
            return same(m)
        case (True, Done(after, _)):
            return same(after)
        case (True, Fault()):
            return Refl()
        case (True, Unfinished()):
            return Refl()


def here_and_more(i: Nat, n: Nat, last: Nat, total: Nat, at: Eq[last, i + suc(n)], room: Eq[last <= total, True]) -> Eq[i < total, True]:
    return linear(at, room)


def both_are(a: Bool, b: Bool, p: Eq[a, True], q: Eq[b, True]) -> Eq[a and b, True]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def next_at(i: Nat, n: Nat, last: Nat, at: Eq[last, i + suc(n)]) -> Eq[last, suc(i) + n]:
    return trans(at, sym(suc_add(i, n)))


def loop_walks(
    spare: Nat, w: World, h: Host, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, b: Nat, start: Nat, i: Nat, e: Nat,
    n: Nat, total: Nat, limit: Nat, last: Nat, seen: Nat, at: Eq[last, i + n], counted: Eq[seen, e + n],
    room: Eq[last <= total, True], enough: Eq[seen <= limit, True], over: Eq[last < total and seen < limit, False],
) -> Eq[
    visit_counted_slots_loop1(
        spare + suc(n), w, h, m, nonneg(i), nonneg(limit), visitor, context, At(b, start), nonneg(total), nonneg(e)
    ),
    bind(walk(visitor, m, b, start, i, n), ends(last, seen)),
]:
    """The source's loop is the walk, and it ends where the slots or the limit end."""
    match n:
        case 0:
            match at, counted:
                case (Refl(), Refl()):
                    return otherwise(over, Refl())
        case _:
            return branch(
                both_are(i < total, e < limit, here_and_more(i, n - 1, last, total, at, room), here_and_more(e, n - 1, seen, limit, counted, enough)),
                trans(
                    bind_same(
                        load_word(m, slot_at(b, start, i), 0),
                        lambda m: lambda v: bind(
                            bind(visitor(m)(slot_at(b, start, i))(nonneg(1)), lambda m: lambda _: Done(m, Tt())) if names(v) else Done(m, Tt()),
                            lambda m: lambda _: visit_counted_slots_loop1(
                                spare + n, w, h, m, nonneg(suc(i)), nonneg(limit), visitor, context, At(b, start), nonneg(total), nonneg(suc(e))
                            ),
                        ),
                        lambda m: lambda v: bind(
                            look_at(visitor, m, slot_at(b, start, i), v),
                            lambda m: lambda _: bind(walk(visitor, m, b, start, suc(i), n - 1), ends(last, seen)),
                        ),
                        lambda m: lambda v: one_turn(
                            names(v), visitor(m)(slot_at(b, start, i))(nonneg(1)), m,
                            lambda m: visit_counted_slots_loop1(
                                spare + n, w, h, m, nonneg(suc(i)), nonneg(limit), visitor, context, At(b, start), nonneg(total), nonneg(suc(e))
                            ),
                            lambda m: bind(walk(visitor, m, b, start, suc(i), n - 1), ends(last, seen)),
                            lambda m: loop_walks(
                                spare, w, h, m, visitor, context, b, start, suc(i), suc(e), n - 1, total, limit, last, seen,
                                next_at(i, n - 1, last, at), next_at(e, n - 1, seen, counted), room, enough, over,
                            ),
                        ),
                    ),
                    trans(
                        bind_same(
                            load_word(m, slot_at(b, start, i), 0),
                            lambda m: lambda v: bind(
                                look_at(visitor, m, slot_at(b, start, i), v),
                                lambda m: lambda _: bind(walk(visitor, m, b, start, suc(i), n - 1), ends(last, seen)),
                            ),
                            lambda m: lambda v: bind(
                                bind(look_at(visitor, m, slot_at(b, start, i), v), lambda m: lambda _: walk(visitor, m, b, start, suc(i), n - 1)),
                                ends(last, seen),
                            ),
                            lambda m: lambda v: sym(bind_bind(
                                look_at(visitor, m, slot_at(b, start, i), v), lambda m: lambda _: walk(visitor, m, b, start, suc(i), n - 1),
                                ends(last, seen),
                            )),
                        ),
                        sym(bind_bind(
                            load_word(m, slot_at(b, start, i), 0),
                            lambda m: lambda v: bind(
                                look_at(visitor, m, slot_at(b, start, i), v), lambda m: lambda _: walk(visitor, m, b, start, suc(i), n - 1)
                            ),
                            ends(last, seen),
                        )),
                    ),
                ),
            )


# -- the entries -------------------------------------------------------------

class Shape(Data):
    pass


@dataclass(frozen=True)
class Slots(Shape):
    """The block of the descriptor, where the slots begin, and how many there are."""
    descriptor: Nat
    start: Nat
    fixed: Nat
    each: Nat
    elements: Nat


def total(s: Shape) -> Nat:
    return s.fixed + s.each * s.elements


class Counted[m: Memory, b: Nat, s: Shape](Data):
    """Block ``b`` is an object that compiled code counts itself."""


@dataclass(frozen=True)
class AnObject[m: Memory, b: Nat, s: Shape](Counted[m, b, s]):
    tag: Eq[m.heap(b)(8), Count(nonneg(35))]
    kind: Eq[m.heap(b)(16), Link(At(s.descriptor, 0))]
    elements: Pi[Memory, lambda n: Eq[times(n, nonneg(s.each), m.heap(b)(24)), Done(n, nonneg(s.each * s.elements))]]
    version: Eq[m.heap(s.descriptor)(0), Count(nonneg(2))]
    first: Eq[m.heap(s.descriptor)(24), Count(nonneg(s.start))]
    fixed: Eq[m.heap(s.descriptor)(32), Count(nonneg(s.fixed))]
    each: Eq[m.heap(s.descriptor)(40), Count(nonneg(s.each))]


def has_elements(c: Cell, each: Nat, elements: Nat, e: Eq[c, Count(nonneg(elements))]) -> Pi[Memory, lambda n: Eq[
    times(n, nonneg(each), c), Done(n, nonneg(each * elements))
]]:
    """The word holds the number of elements."""
    match e:
        case Refl():
            return lambda n: Refl()


def links_another(c: Cell, p: Ptr, e: Eq[c, Link(p)]) -> Pi[Memory, lambda n: Eq[times(n, nonneg(0), c), Done(n, nonneg(0 * 0))]]:
    """Or it links a dead object that the code keeps to the next one. Such an object has no slots."""
    match e:
        case Refl():
            return lambda n: Refl()


def takes_number(c: Cell) -> Bool:
    return same_kind(c, Count(nonneg(0)))


def any_number(c: Cell, v: Int, e: Eq[takes_number(c), True]) -> Eq[same_kind(c, Count(v)), True]:
    match c:
        case Count(_):
            return Refl()
        case Raw():
            return Refl()
        case Zero():
            return Refl()
        case Gone():
            return impossible(e)
        case State(_):
            return impossible(e)
        case Link(_):
            return impossible(e)


def noted(m: Memory, q: Nat) -> Memory:
    """The two words of ``state_out`` before the walk."""
    return put(put(m, At(q, 0), 0, Count(nonneg(0) - nonneg(1))), At(q, 0), 8, Count(nonneg(0)))


def noted_other(m: Memory, q: Nat, b: Nat, o: Nat, apart: Eq[b == q, False]) -> Eq[noted(m, q).heap(b)(o), m.heap(b)(o)]:
    return missed(
        o == 8, b == q, Count(nonneg(0)), put(m, At(q, 0), 0, Count(nonneg(0) - nonneg(1))).heap(b)(o), m.heap(b)(o), apart,
        missed(o == 0, b == q, Count(nonneg(0) - nonneg(1)), m.heap(b)(o), m.heap(b)(o), apart, Refl()),
    )


def noted_first(m: Memory, q: Nat) -> Eq[takes_number(noted(m, q).heap(q)(0)), True]:
    return cong(takes_number, branch(nat_eq_refl(q), Refl()))


def noted_second(m: Memory, q: Nat) -> Eq[takes_number(noted(m, q).heap(q)(8)), True]:
    return cong(takes_number, branch(nat_eq_refl(q), Refl()))


def writes(m: Memory, q: Nat, v: Int, o: Nat, e: Eq[takes_number(cell(m, At(q, 0), o)), True]) -> Eq[
    store(m, At(q, 0), o, Count(v)), Done(put(m, At(q, 0), o, Count(v)), Tt())
]:
    return branch(any_number(cell(m, At(q, 0), o), v, e), Refl())


def half_noted(m: Memory, q: Nat) -> Memory:
    return put(m, At(q, 0), 0, Count(nonneg(0) - nonneg(1)))


def never_below(c: Nat) -> Eq[c < 0, False]:
    return linear()


def neither(a: Bool, b: Bool, p: Eq[a, False], q: Eq[b, False]) -> Eq[a or b, False]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def reads_number(m: Memory, p: Ptr, o: Nat, n: Int, e: Eq[cell(m, p, o), Count(n)]) -> Eq[load_number(m, p, o), Done(m, n)]:
    return cong(lambda c: as_count(m, c), e)


def told(q: Nat, last: Nat, seen: Nat, all: Nat) -> Fn[Memory, Unit, Out[Int]]:
    """What the source leaves in ``state_out``: the next slot if there is one, and how many it looked at."""
    return lambda m: lambda _: bind(
        bind(store(m, At(q, 0), 0, Count(nonneg(last))), lambda m: lambda _: Done(m, Tt())) if last < all else Done(m, Tt()),
        lambda m: lambda _: bind(store(m, At(q, 0), 8, Count(nonneg(seen))), lambda m: lambda _: Done(m, nonneg(1))),
    )


def told_pair(q: Nat, all: Nat) -> Fn[Memory, And[Int, Int], Out[Int]]:
    return lambda m: lambda t: bind(
        bind(store(m, At(q, 0), 0, Count(t.left)), lambda m: lambda _: Done(m, Tt())) if t.left < nonneg(all) else Done(m, Tt()),
        lambda m: lambda _: bind(store(m, At(q, 0), 8, Count(t.right)), lambda m: lambda _: Done(m, nonneg(1))),
    )


def same_end[A: Type](first: Out[A]) -> Eq[bind(first, lambda m: lambda x: Done(m, x)), first]:
    match first:
        case Done(_, _):
            return Refl()
        case Fault():
            return Refl()
        case Unfinished():
            return Refl()


def counted_walks(
    spare: Nat, w: World, h: Host, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, b: Nat, s: Shape, q: Nat, c: Nat,
    n: Nat, limit: Nat, last: Nat, seen: Nat, object: Counted[m, b, s], at: Eq[last, c + n], counted: Eq[seen, 0 + n],
    room: Eq[last <= total(s), True], enough: Eq[seen <= limit, True], over: Eq[last < total(s) and seen < limit, False],
) -> Eq[
    visit_counted_slots(
        spare + suc(n), w, h, m, At(b, 0), At(s.descriptor, 0), nonneg(c), nonneg(limit), visitor, context, At(q, 0)
    ),
    bind(walk(visitor, m, b, 0 + s.start, c, n), told(q, last, seen, total(s))),
]:
    match object:
        case AnObject(_, _, elements, _, first, fixed, each):
            return step(reads_count(m, At(s.descriptor, 0), 24, nonneg(s.start), first), step(
                reads_count(m, At(s.descriptor, 0), 32, nonneg(s.fixed), fixed), step(
                    reads_count(m, At(s.descriptor, 0), 40, nonneg(s.each), each), step(
                        elements(m), trans(
                            cong(lambda out: bind(out, told_pair(q, total(s))), loop_walks(
                                spare, w, h, m, visitor, context, b, 0 + s.start, c, 0, n, total(s), limit, last, seen, at, counted, room, enough, over
                            )),
                            bind_bind(walk(visitor, m, b, 0 + s.start, c, n), ends(last, seen), told_pair(q, total(s))),
                        )
                    )
                )
            ))


def moved(m: Memory, after: Memory, b: Nat, s: Shape, object: Counted[m, b, s], same: Pi[Nat, lambda o: Eq[after.heap(b)(o), m.heap(b)(o)]],
          words: Pi[Nat, lambda o: Eq[after.heap(s.descriptor)(o), m.heap(s.descriptor)(o)]]) -> Counted[after, b, s]:
    """An object is still one when neither it nor its descriptor changed."""
    match object:
        case AnObject(tag, kind, elements, version, first, fixed, each):
            return AnObject(
                trans(same(8), tag), trans(same(16), kind),
                lambda n: trans(cong(lambda c: times(n, nonneg(s.each), c), same(24)), elements(n)), trans(words(0), version), trans(words(24), first),
                trans(words(32), fixed), trans(words(40), each),
            )


def noted_object(m: Memory, q: Nat, b: Nat, s: Shape, object: Counted[m, b, s], apart: Eq[b == q, False], clear: Eq[s.descriptor == q, False]) -> Counted[
    noted(m, q), b, s
]:
    return moved(m, noted(m, q), b, s, object, lambda o: noted_other(m, q, b, o, apart), lambda o: noted_other(m, q, s.descriptor, o, clear))


def described_walks(
    spare: Nat, w: World, h: Host, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, b: Nat, s: Shape, q: Nat, c: Nat,
    n: Nat, limit: Nat, last: Nat, seen: Nat, object: Counted[m, b, s], apart: Eq[b == q, False], clear: Eq[s.descriptor == q, False],
    one: Eq[takes_number(m.heap(q)(0)), True], two: Eq[takes_number(m.heap(q)(8)), True], some: Eq[limit <= 0, False],
    at: Eq[last, c + n], counted: Eq[seen, 0 + n],
    room: Eq[last <= total(s), True], enough: Eq[seen <= limit, True], over: Eq[last < total(s) and seen < limit, False],
) -> Eq[
    pcc_gc_described_visit_slots_slice(
        spare + suc(n), w, h, m, At(b, 0), nonneg(c), nonneg(limit), visitor, context, At(q, 0)
    ),
    bind(walk(visitor, noted(m, q), b, 0 + s.start, c, n), told(q, last, seen, total(s))),
]:
    match noted_object(m, q, b, s, object, apart, clear):
        case AnObject(tag, kind, elements, version, first, fixed, each):
            return step(writes(m, q, nonneg(0) - nonneg(1), 0, one), step(writes(half_noted(m, q), q, nonneg(0), 8, two), otherwise(
                neither(c < 0, limit <= 0, never_below(c), some), step(
                    reads_ptr(noted(m, q), At(b, 0), 16, At(s.descriptor, 0), kind), step(
                        reads_count(noted(m, q), At(s.descriptor, 0), 0, nonneg(2), version), trans(same_end(visit_counted_slots(
                            spare + suc(n), w, h, noted(m, q), At(b, 0), At(s.descriptor, 0), nonneg(c), nonneg(limit), visitor, context, At(q, 0)
                        )), counted_walks(
                            spare, w, h, noted(m, q), visitor, context, b, s, q, c, n, limit, last, seen,
                            noted_object(m, q, b, s, object, apart, clear), at, counted, room, enough, over,
                        ))
                    )
                )
            )))


def twice_noted(m: Memory, q: Nat) -> Memory:
    """The runtime notes them once for every kind of object and once for this one."""
    return noted(noted(m, q), q)


def visits_part(
    spare: Nat, w: World, h: Host, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, b: Nat, s: Shape, q: Nat, c: Nat,
    n: Nat, limit: Nat, last: Nat, seen: Nat, object: Counted[m, b, s], apart: Eq[b == q, False], clear: Eq[s.descriptor == q, False],
    one: Eq[takes_number(m.heap(q)(0)), True], two: Eq[takes_number(m.heap(q)(8)), True], some: Eq[limit <= 0, False],
    at: Eq[last, c + n], counted: Eq[seen, 0 + n],
    room: Eq[last <= total(s), True], enough: Eq[seen <= limit, True], over: Eq[last < total(s) and seen < limit, False],
) -> Eq[
    pcc_gc_visit_object_slots_slice(
        spare + suc(n), w, h, m, At(b, 0), nonneg(c), nonneg(limit), visitor, context, At(q, 0)
    ),
    bind(walk(visitor, twice_noted(m, q), b, 0 + s.start, c, n), told(q, last, seen, total(s))),
]:
    """The bounded entry walks ``n`` slots from ``c`` on and says where to go on."""
    match noted_object(m, q, b, s, object, apart, clear):
        case AnObject(tag, _, _, _, _, _, _):
            return step(writes(m, q, nonneg(0) - nonneg(1), 0, one), step(writes(half_noted(m, q), q, nonneg(0), 8, two), otherwise(
                neither(c < 0, limit <= 0, never_below(c), some), step(
                    reads_number(noted(m, q), At(b, 0), 8, nonneg(35), tag), trans(same_end(pcc_gc_described_visit_slots_slice(
                        spare + suc(n), w, h, noted(m, q), At(b, 0), nonneg(c), nonneg(limit), visitor, context, At(q, 0)
                    )), described_walks(
                        spare, w, h, noted(m, q), visitor, context, b, s, q, c, n, limit, last, seen, noted_object(m, q, b, s, object, apart, clear),
                        apart, clear, noted_first(m, q), noted_second(m, q), some, at, counted, room, enough, over,
                    ))
                )
            )))


# -- the whole object --------------------------------------------------------

def desk(m: Memory) -> Memory:
    """The memory with the local array of ``pcc_gc_visit_object_slots``."""
    return Mem(carved(m.heap, m.next, 16), m.globals, suc(m.next))


def begun(m: Memory) -> Memory:
    """The memory in which the walk over a whole object begins."""
    return twice_noted(desk(m), m.next)


def not_itself(b: Nat, n: Nat, same: Eq[b, n]) -> Eq[b < n, False]:
    return linear(same)


def below_next(b: Nat, n: Nat, low: Eq[b < n, True]) -> Eq[b == n, False]:
    match look(b == n):
        case Inr(no):
            return no
        case Inl(yes):
            return absurd(true_is_false(b < n, low, not_itself(b, n, nat_eq_true(b, n, yes))))


def desk_other(m: Memory, b: Nat, o: Nat, low: Eq[b < m.next, True]) -> Eq[desk(m).heap(b)(o), m.heap(b)(o)]:
    return otherwise(below_next(b, m.next, low), Refl())


def begun_other(m: Memory, b: Nat, o: Nat, low: Eq[b < m.next, True]) -> Eq[begun(m).heap(b)(o), m.heap(b)(o)]:
    """The walk begins with every block of the program as it was."""
    return trans(
        noted_other(noted(desk(m), m.next), m.next, b, o, below_next(b, m.next, low)),
        trans(noted_other(desk(m), m.next, b, o, below_next(b, m.next, low)), desk_other(m, b, o, low)),
    )


def desk_object(m: Memory, b: Nat, s: Shape, object: Counted[m, b, s], low: Eq[b < m.next, True], known: Eq[s.descriptor < m.next, True]) -> Counted[
    desk(m), b, s
]:
    return moved(m, desk(m), b, s, object, lambda o: desk_other(m, b, o, low), lambda o: desk_other(m, s.descriptor, o, known))


def desk_raw(m: Memory, o: Nat, fits: Eq[o + 8 <= 16, True]) -> Eq[takes_number(desk(m).heap(m.next)(o)), True]:
    return cong(takes_number, branch(nat_eq_refl(m.next), branch(fits, Refl())))


def handled(q: Nat) -> Fn[Memory, Int, Out[Int]]:
    """The end of ``pcc_gc_visit_object_slots`` once the walker has answered: its local array goes."""
    return lambda m: lambda x: bind(
        Done(m, x) if not (x == nonneg(0)) else Fault(), lambda m: lambda x: bind(free(m, At(q, 0)), lambda m: lambda _: Done(m, x))
    )


def leaves(q: Nat, all: Nat) -> Fn[Memory, Unit, Out[Int]]:
    return lambda m: lambda _: bind(told(q, all, all, all)(m)(Tt()), handled(q))


def visits_slots(
    spare: Nat, w: World, h: Host, m: Memory, visitor: Fn[Memory, Ptr, Int, Out[Unit]], context: Ptr, b: Nat, s: Shape,
    object: Counted[m, b, s], low: Eq[b < m.next, True], known: Eq[s.descriptor < m.next, True],
    room: Eq[total(s) <= 9223372036854775807, True],
) -> Eq[
    pcc_gc_visit_object_slots(spare + suc(total(s)), w, h, m, At(b, 0), visitor, context),
    bind(walk(visitor, begun(m), b, 0 + s.start, 0, total(s)), leaves(m.next, total(s))),
]:
    """The collector's visitor walks over all slots of the object."""
    return trans(
        bind_bind(
            pcc_gc_visit_object_slots_slice(
                spare + suc(total(s)), w, h, desk(m), At(b, 0), nonneg(0), nonneg(9223372036854775807), visitor, context, At(m.next, 0)
            ),
            lambda m: lambda x: Done(m, x) if not (x == nonneg(0)) else Fault(),
            lambda n: lambda x: bind(free(n, At(m.next, 0)), lambda m: lambda _: Done(m, x)),
        ),
        trans(
            cong(lambda out: bind(out, handled(m.next)), visits_part(
                spare, w, h, desk(m), visitor, context, b, s, m.next, 0, total(s), 9223372036854775807, total(s), total(s),
                desk_object(m, b, s, object, low, known), below_next(b, m.next, low), below_next(s.descriptor, m.next, known),
                desk_raw(m, 0, Refl()), desk_raw(m, 8, Refl()), Refl(), sym(zero_add(total(s))), sym(zero_add(total(s))),
                le_refl(total(s)), room, and_left_false(total(s) < total(s), total(s) < 9223372036854775807, not_itself(total(s), total(s), Refl())),
            )),
            bind_bind(
                walk(visitor, begun(m), b, 0 + s.start, 0, total(s)), told(m.next, total(s), total(s), total(s)), handled(m.next)
            ),
        ),
    )
