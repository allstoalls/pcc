"""The allocation of a counted object, in the runtime's source.

``allocates`` says what a successful ``pcc_rt_object_alloc`` leaves: one new
block with the count 1, the header, the descriptor and the number of elements,
and every other word cleared. No other block and no global changes. The gate,
where a collection may run, comes before the block exists, so a collector never
sees an object that is half made. ``is_object`` says that the collector's
visitor can read the new object, and ``holds_nothing`` that none of its slots
names an object yet. ``refuses`` and ``turns_back`` are the two ways to end with
null after the gate, and neither leaves storage behind.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import monus_back, nat_eq_refl, zero_add
from pcc.proof.collector_counted_memory import Host, gate, track, tracked_bit, zero, zeroed
from pcc.proof.collector_counted_slots import AnObject, Counted, Shape, Slots, total
from pcc.proof.collector_counted_source import pcc_rt_object_alloc, prepare
from pcc.proof.collector_counted_walk import holds, in_front, one_further, reported, word_at
from pcc.proof.collector_hold import both_false
from pcc.proof.collector_refinement import branch, differ, missed, otherwise, reads_count, step
from pcc.proof.memory import (
    At, Cell, Count, Done, Global, Gone, Link, Mem, Memory, Null, Out, Ptr, State, World, Zero, as_flags, bind, carved, cell, cleared, free,
    is_gone, is_null, load_i64, malloc, put, same_kind, store,
)
from pcc.proof.prelude import Empty, Eq, Nil, Refl, Tt, Unit, cong, monus, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, linear, nonneg, suc


class Form(Data):
    pass


@dataclass(frozen=True)
class Layout(Form):
    """The block of the descriptor and its words.

    ``prefix`` bytes come before the elements and an element has ``stride``. The
    slots begin at ``start``: ``fixed`` of them, and ``each`` in every element.
    """
    descriptor: Nat
    prefix: Nat
    stride: Nat
    start: Nat
    fixed: Nat
    each: Nat


def size_of(f: Form, elements: Nat) -> Nat:
    return f.prefix + f.stride * elements


class Described[m: Memory, f: Form](Data):
    pass


@dataclass(frozen=True)
class Describes[m: Memory, f: Form](Described[m, f]):
    version: Eq[m.heap(f.descriptor)(0), Count(nonneg(2))]
    prefix: Eq[m.heap(f.descriptor)(8), Count(nonneg(f.prefix))]
    stride: Eq[m.heap(f.descriptor)(16), Count(nonneg(f.stride))]
    first: Eq[m.heap(f.descriptor)(24), Count(nonneg(f.start))]
    fixed: Eq[m.heap(f.descriptor)(32), Count(nonneg(f.fixed))]
    each: Eq[m.heap(f.descriptor)(40), Count(nonneg(f.each))]


class Fits[f: Form, elements: Nat](Data):
    """The limits that the source sets."""


@dataclass(frozen=True)
class InBounds[f: Form, elements: Nat](Fits[f, elements]):
    header: Eq[f.prefix < 32, False]
    wide: Eq[16384 < f.stride, False]
    many: Eq[281474976710656 < elements, False]


# -- the new object ----------------------------------------------------------

def blank(n: Memory, size: Nat) -> Memory:
    return Mem(zeroed(carved(n.heap, n.next, size), n.next, size), n.globals, suc(n.next))


def headed(n: Memory, f: Form, elements: Nat) -> Memory:
    """The new block with its four words, before the collector knows it."""
    return put(put(put(put(
        blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), At(n.next, 0), 24, Count(nonneg(elements))),
        At(n.next, 0), 0, Count(nonneg(1))), At(n.next, 0), 8, Count(nonneg(35)),
    )


def watched(f: Form, elements: Nat) -> Bool:
    """Whether the collector must know the object: it has slots, or it may be kept for one that has."""
    return (nonneg(f.stride) == nonneg(0) and nonneg(f.prefix) <= nonneg(160)) or not (
        nonneg(f.fixed) + nonneg(f.each) * nonneg(elements) == nonneg(0)
    )


def made(n: Memory, f: Form, elements: Nat) -> Memory:
    return put(headed(n, f, elements), At(n.next, 0), 12, State(tracked_bit())) if watched(f, elements) else headed(n, f, elements)


def answer(h: Host, p: Ptr) -> Int:
    """What the allocator says about the block: below zero when no index of managed addresses had room."""
    return h.register(p) if h.publish(p) == nonneg(0) else h.publish(p)


class Ready[m: Memory](Data):
    """The first object of the process has ended the collector thread already."""


@dataclass(frozen=True)
class IsReady[m: Memory](Ready[m]):
    ready: Int
    pending: Int
    word: Eq[m.globals(16), Count(ready)]
    some: Eq[ready == nonneg(0), False]
    waits: Eq[m.globals(17), Count(pending)]


def blank_word(n: Memory, size: Nat, o: Nat, e: Eq[o + 8 <= size, True]) -> Eq[blank(n, size).heap(n.next)(o), Zero()]:
    return branch(nat_eq_refl(n.next), branch(e, Refl()))


def writes_zero(m: Memory, b: Nat, o: Nat, new: Cell, e: Eq[cell(m, At(b, 0), o), Zero()]) -> Eq[
    store(m, At(b, 0), o, new), Done(put(m, At(b, 0), o, new), Tt())
]:
    return branch(cong(lambda c: same_kind(c, new), e), Refl())


def in_header(size: Nat, o: Nat, e: Eq[32 <= size, True], low: Eq[o + 8 <= 32, True]) -> Eq[o + 8 <= size, True]:
    return linear(e, low)


def heads[A: Type](n: Memory, f: Form, elements: Nat, wide: Eq[32 <= size_of(f, elements), True], then: Fn[Memory, Out[A]], end: Out[A], rest: Eq[
    then(headed(n, f, elements)), end
]) -> Eq[
    bind(store(blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), lambda m: lambda _: bind(
        store(m, At(n.next, 0), 24, Count(nonneg(elements))), lambda m: lambda _: bind(
            store(m, At(n.next, 0), 0, Count(nonneg(1))), lambda m: lambda _: bind(
                store(m, At(n.next, 0), 8, Count(nonneg(35))), lambda m: lambda _: then(m)
            )
        )
    )), end,
]:
    return step(
        writes_zero(blank(n, size_of(f, elements)), n.next, 16, Link(At(f.descriptor, 0)), blank_word(
            n, size_of(f, elements), 16, in_header(size_of(f, elements), 16, wide, Refl())
        )), step(
            writes_zero(
                put(blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), n.next, 24, Count(nonneg(elements)),
                blank_word(n, size_of(f, elements), 24, in_header(size_of(f, elements), 24, wide, Refl())),
            ), step(
                writes_zero(
                    put(put(blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), At(n.next, 0), 24, Count(nonneg(elements))),
                    n.next, 0, Count(nonneg(1)), blank_word(n, size_of(f, elements), 0, in_header(size_of(f, elements), 0, wide, Refl())),
                ), step(
                    writes_zero(
                        put(put(put(
                            blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), At(n.next, 0), 24, Count(nonneg(elements))),
                            At(n.next, 0), 0, Count(nonneg(1)),
                        ), n.next, 8, Count(nonneg(35)), blank_word(n, size_of(f, elements), 8, in_header(size_of(f, elements), 8, wide, Refl())),
                    ), rest,
                ),
            ),
        ),
    )


def poked_other(m: Memory, a: Nat, p: Nat, new: Cell, b: Nat, o: Nat, apart: Eq[b == a, False]) -> Eq[
    put(m, At(a, 0), p, new).heap(b)(o), m.heap(b)(o)
]:
    return missed(o == 0 + p, b == a, new, m.heap(b)(o), m.heap(b)(o), apart, Refl())


def headed_other(n: Memory, f: Form, elements: Nat, b: Nat, o: Nat, apart: Eq[b == n.next, False]) -> Eq[
    headed(n, f, elements).heap(b)(o), n.heap(b)(o)
]:
    """The words of another block."""
    return trans(
        poked_other(put(put(put(
            blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), At(n.next, 0), 24, Count(nonneg(elements))),
            At(n.next, 0), 0, Count(nonneg(1)),
        ), n.next, 8, Count(nonneg(35)), b, o, apart), trans(
            poked_other(put(put(
                blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), At(n.next, 0), 24, Count(nonneg(elements)),
            ), n.next, 0, Count(nonneg(1)), b, o, apart), trans(
                poked_other(
                    put(blank(n, size_of(f, elements)), At(n.next, 0), 16, Link(At(f.descriptor, 0))), n.next, 24, Count(nonneg(elements)),
                    b, o, apart,
                ), trans(
                    poked_other(blank(n, size_of(f, elements)), n.next, 16, Link(At(f.descriptor, 0)), b, o, apart),
                    otherwise(apart, otherwise(apart, Refl())),
                ),
            ),
        ),
    )


def finish(h: Host, f: Form, elements: Nat, made: Ptr) -> Fn[Memory, Out[Ptr]]:
    """The source from the first question to the allocator on."""
    return lambda m: bind(Done(m, h.publish(made)), lambda m: lambda published: bind(
        bind(Done(m, h.register(made)), lambda m: lambda published: Done(m, published)) if published == nonneg(0) else Done(m, published),
        lambda m: lambda published: (
            bind(free(m, made), lambda m: lambda _: Done(m, Null())) if published < nonneg(0) else bind(
                Done(m, True) if nonneg(f.stride) == nonneg(0) and nonneg(f.prefix) <= nonneg(160) else bind(
                    load_i64(m, At(f.descriptor, 0), 32), lambda m: lambda t9: bind(
                        load_i64(m, At(f.descriptor, 0), 40), lambda m: lambda t10: Done(m, not (t9 + t10 * nonneg(elements) == nonneg(0)))
                    )
                ),
                lambda m: lambda t11: bind(
                    bind(track(m, made), lambda m: lambda _: Done(m, Tt())) if t11 else Done(m, Tt()), lambda m: lambda _: Done(m, made)
                ),
            )
        ),
    ))


def answers(h: Host, m: Memory, p: Ptr, c: Bool, none: Eq[h.publish(p) == nonneg(0), c]) -> Eq[
    bind(Done(m, h.register(p)), lambda m: lambda published: Done(m, published)) if h.publish(p) == nonneg(0) else Done(m, h.publish(p)),
    Done(m, answer(h, p)),
]:
    match c:
        case True:
            return branch(none, cong(lambda x: Done(m, x), sym(branch(none, Refl()))))
        case False:
            return otherwise(none, cong(lambda x: Done(m, x), sym(otherwise(none, Refl()))))


def yes_or(a: Bool, b: Bool, e: Eq[a, True]) -> Eq[a or b, True]:
    match e:
        case Refl():
            return Refl()


def no_or(a: Bool, b: Bool, e: Eq[a, False]) -> Eq[a or b, b]:
    match e:
        case Refl():
            return Refl()


def asks(
    n: Memory, f: Form, elements: Nat, c: Bool, short: Eq[nonneg(f.stride) == nonneg(0) and nonneg(f.prefix) <= nonneg(160), c],
    m: Memory, fixed: Eq[m.heap(f.descriptor)(32), Count(nonneg(f.fixed))], each: Eq[m.heap(f.descriptor)(40), Count(nonneg(f.each))],
) -> Eq[
    Done(m, True) if nonneg(f.stride) == nonneg(0) and nonneg(f.prefix) <= nonneg(160) else bind(
        load_i64(m, At(f.descriptor, 0), 32), lambda m: lambda t9: bind(
            load_i64(m, At(f.descriptor, 0), 40), lambda m: lambda t10: Done(m, not (t9 + t10 * nonneg(elements) == nonneg(0)))
        )
    ),
    Done(m, watched(f, elements)),
]:
    match c:
        case True:
            return branch(short, cong(lambda x: Done(m, x), sym(yes_or(
                nonneg(f.stride) == nonneg(0) and nonneg(f.prefix) <= nonneg(160), not (nonneg(f.fixed) + nonneg(f.each) * nonneg(elements) == nonneg(0)), short
            ))))
        case False:
            return otherwise(short, step(reads_count(m, At(f.descriptor, 0), 32, nonneg(f.fixed), fixed), step(
                reads_count(m, At(f.descriptor, 0), 40, nonneg(f.each), each), cong(lambda x: Done(m, x), sym(no_or(
                    nonneg(f.stride) == nonneg(0) and nonneg(f.prefix) <= nonneg(160),
                    not (nonneg(f.fixed) + nonneg(f.each) * nonneg(elements) == nonneg(0)), short,
                ))),
            )))


def track_new(m: Memory, b: Nat, fresh: Eq[m.heap(b)(12), Zero()]) -> Eq[
    track(m, At(b, 0)), Done(put(m, At(b, 0), 12, State(tracked_bit())), Tt())
]:
    return step(cong(lambda c: as_flags(m, c), fresh), writes_zero(m, b, 12, State(tracked_bit()), fresh))


def tracks(m: Memory, b: Nat, c: Bool, fresh: Eq[m.heap(b)(12), Zero()]) -> Eq[
    bind(bind(track(m, At(b, 0)), lambda m: lambda _: Done(m, Tt())) if c else Done(m, Tt()), lambda m: lambda _: Done(m, At(b, 0))),
    Done(put(m, At(b, 0), 12, State(tracked_bit())) if c else m, At(b, 0)),
]:
    match c:
        case False:
            return Refl()
        case True:
            return step(step(track_new(m, b, fresh), Refl()), Refl())


def not_below_itself(d: Nat, n: Nat, low: Eq[d < n, True], same: Eq[d, n]) -> Empty:
    return linear(low, same)


def below_new(d: Nat, n: Nat, low: Eq[d < n, True]) -> Eq[d == n, False]:
    return differ(d, n, lambda same: not_below_itself(d, n, low, same))


def finishes(
    h: Host, n: Memory, f: Form, elements: Nat, there: Described[n, f], known: Eq[f.descriptor < n.next, True],
    accepted: Eq[answer(h, At(n.next, 0)) < nonneg(0), False], wide: Eq[32 <= size_of(f, elements), True],
) -> Eq[finish(h, f, elements, At(n.next, 0))(headed(n, f, elements)), Done(made(n, f, elements), At(n.next, 0))]:
    match there:
        case Describes(_, _, _, _, fixed, each):
            return step(
                answers(h, headed(n, f, elements), At(n.next, 0), h.publish(At(n.next, 0)) == nonneg(0), Refl()), otherwise(accepted, step(
                    asks(
                        n, f, elements, nonneg(f.stride) == nonneg(0) and nonneg(f.prefix) <= nonneg(160), Refl(), headed(n, f, elements),
                        trans(headed_other(n, f, elements, f.descriptor, 32, below_new(f.descriptor, n.next, known)), fixed),
                        trans(headed_other(n, f, elements, f.descriptor, 40, below_new(f.descriptor, n.next, known)), each),
                    ),
                    trans(tracks(
                        headed(n, f, elements), n.next, watched(f, elements),
                        blank_word(n, size_of(f, elements), 12, in_header(size_of(f, elements), 12, wide, Refl())),
                    ), Refl()),
                ))
            )


def one_gate(c: Bool, h: Host, m: Memory) -> Eq[
    bind(gate(h, m), lambda m: lambda _: Done(m, Tt())) if c else bind(gate(h, m), lambda m: lambda _: Done(m, Tt())), Done(h.gate(m), Tt())
]:
    """Whether or not a collection is due, the thread comes to a gate."""
    match c:
        case True:
            return Refl()
        case False:
            return Refl()


def has_room(w: World, n: Memory, size: Nat, room: Eq[w.room(n.next), True]) -> Eq[
    malloc(w, n, nonneg(size)), Done(Mem(carved(n.heap, n.next, size), n.globals, suc(n.next)), At(n.next, 0))
]:
    return branch(room, Refl())


def at_least_eight(size: Nat, e: Eq[32 <= size, True]) -> Eq[monus(size, 8) + 8 <= size, True]:
    return linear(monus_back(size, 8, linear(e)))


def clears(n: Memory, size: Nat, e: Eq[32 <= size, True]) -> Eq[
    zero(Mem(carved(n.heap, n.next, size), n.globals, suc(n.next)), At(n.next, 0), nonneg(size)), Done(blank(n, size), Tt())
]:
    return otherwise(cong(is_gone, branch(nat_eq_refl(n.next), branch(at_least_eight(size, e), Refl()))), Refl())


def wide_enough(f: Form, elements: Nat, p: Eq[f.prefix < 32, False]) -> Eq[32 <= size_of(f, elements), True]:
    return linear(p)


def in_bounds(f: Form, elements: Nat, p: Eq[f.prefix < 32, False], s: Eq[16384 < f.stride, False], e: Eq[281474976710656 < elements, False]) -> Eq[
    nonneg(f.prefix) < nonneg(32) or (nonneg(f.stride) < nonneg(0) or (nonneg(16384) < nonneg(f.stride) or nonneg(281474976710656) < nonneg(elements))), False
]:
    return both_false(
        f.prefix < 32, nonneg(f.stride) < nonneg(0) or (16384 < f.stride or 281474976710656 < elements), p,
        both_false(nonneg(f.stride) < nonneg(0), 16384 < f.stride or 281474976710656 < elements, Refl(), both_false(
            16384 < f.stride, 281474976710656 < elements, s, e
        )),
    )


def after_gate(w: World, h: Host, f: Form, elements: Nat) -> Fn[Memory, Out[Ptr]]:
    """The source from the gate on."""
    return lambda m: bind(malloc(w, m, nonneg(size_of(f, elements))), lambda m: lambda made: (
        Done(m, Null()) if is_null(made) else bind(zero(m, made, nonneg(size_of(f, elements))), lambda m: lambda _: bind(
            store(m, made, 16, Link(At(f.descriptor, 0))), lambda m: lambda _: bind(
                store(m, made, 24, Count(nonneg(elements))), lambda m: lambda _: bind(
                    store(m, made, 0, Count(nonneg(1))), lambda m: lambda _: bind(
                        store(m, made, 8, Count(nonneg(35))), lambda m: lambda _: finish(h, f, elements, made)(m)
                    )
                )
            )
        ))
    ))


def builds(
    w: World, h: Host, n: Memory, f: Form, elements: Nat, there: Described[n, f], room: Eq[w.room(n.next), True],
    known: Eq[f.descriptor < n.next, True], accepted: Eq[answer(h, At(n.next, 0)) < nonneg(0), False],
    wide: Eq[32 <= size_of(f, elements), True],
) -> Eq[after_gate(w, h, f, elements)(n), Done(made(n, f, elements), At(n.next, 0))]:
    return step(has_room(w, n, size_of(f, elements), room), step(clears(n, size_of(f, elements), wide), heads(
        n, f, elements, wide, finish(h, f, elements, At(n.next, 0)), Done(made(n, f, elements), At(n.next, 0)),
        finishes(h, n, f, elements, there, known, accepted, wide),
    )))


def right_version(m: Memory, f: Form, elements: Nat, version: Eq[m.heap(f.descriptor)(0), Count(nonneg(2))]) -> Eq[
    bind(
        Done(m, True) if nonneg(elements) < nonneg(0) else bind(load_i64(m, At(f.descriptor, 0), 0), lambda m: lambda t1: Done(m, not (t1 == nonneg(2)))),
        lambda m: lambda t2: Done(m, t2),
    ),
    Done(m, False),
]:
    return step(step(reads_count(m, At(f.descriptor, 0), 0, nonneg(2), version), Refl()), Refl())


def not_first(fuel: Nat, w: World, h: Host, m: Memory, r: Int, some: Eq[r == nonneg(0), False]) -> Eq[
    bind(prepare(fuel, w, h, m), lambda m: lambda _: Done(m, Tt())) if r == nonneg(0) else Done(m, Tt()), Done(m, Tt())
]:
    return otherwise(some, Refl())


def comes_to_gate(
    fuel: Nat, w: World, h: Host, m: Memory, f: Form, elements: Nat, here: Described[m, f], fits: Fits[f, elements], ready: Ready[m],
) -> Eq[pcc_rt_object_alloc(fuel, w, h, m, At(f.descriptor, 0), nonneg(elements)), after_gate(w, h, f, elements)(h.gate(m))]:
    """Until the gate nothing is changed and nothing exists that a collector could miss."""
    match here, fits, ready:
        case (Describes(version, prefix, stride, _, _, _), InBounds(p, s, e), IsReady(r, wait, word, some, waits)):
            return step(
                right_version(m, f, elements, version),
                step(reads_count(m, At(f.descriptor, 0), 8, nonneg(f.prefix), prefix),
                step(reads_count(m, At(f.descriptor, 0), 16, nonneg(f.stride), stride),
                otherwise(in_bounds(f, elements, p, s, e), step(
                    reads_count(m, Global(16), 0, r, word), step(not_first(fuel, w, h, m, r, some), step(
                        reads_count(m, Global(17), 0, wait, waits), step(one_gate(not (wait == nonneg(0)), h, m), Refl())
                    ))
                )))),
            )


def allocates(
    fuel: Nat, w: World, h: Host, m: Memory, f: Form, elements: Nat, here: Described[m, f], there: Described[h.gate(m), f],
    fits: Fits[f, elements], ready: Ready[m], room: Eq[w.room(h.gate(m).next), True], known: Eq[f.descriptor < h.gate(m).next, True],
    accepted: Eq[answer(h, At(h.gate(m).next, 0)) < nonneg(0), False],
) -> Eq[
    pcc_rt_object_alloc(fuel, w, h, m, At(f.descriptor, 0), nonneg(elements)),
    Done(made(h.gate(m), f, elements), At(h.gate(m).next, 0)),
]:
    """A new object."""
    match fits:
        case InBounds(p, _, _):
            return trans(
                comes_to_gate(fuel, w, h, m, f, elements, here, fits, ready),
                builds(w, h, h.gate(m), f, elements, there, room, known, accepted, wide_enough(f, elements, p)),
            )


# -- the allocations that fail -----------------------------------------------

def refuses(
    fuel: Nat, w: World, h: Host, m: Memory, f: Form, elements: Nat, here: Described[m, f], fits: Fits[f, elements], ready: Ready[m],
    full: Eq[w.room(h.gate(m).next), False],
) -> Eq[pcc_rt_object_alloc(fuel, w, h, m, At(f.descriptor, 0), nonneg(elements)), Done(h.gate(m), Null())]:
    """The system has no storage: null, and memory is as the gate left it."""
    return trans(comes_to_gate(fuel, w, h, m, f, elements, here, fits, ready), step(otherwise(full, Refl()), Refl()))


def given_back(n: Memory, f: Form, elements: Nat) -> Memory:
    return Mem(cleared(headed(n, f, elements).heap, n.next), n.globals, suc(n.next))


def ends_new(n: Memory, f: Form, elements: Nat) -> Eq[free(headed(n, f, elements), At(n.next, 0)), Done(given_back(n, f, elements), Tt())]:
    return otherwise(cong(is_gone, branch(nat_eq_refl(n.next), Refl())), Refl())


def turns_back(
    fuel: Nat, w: World, h: Host, m: Memory, f: Form, elements: Nat, here: Described[m, f], fits: Fits[f, elements], ready: Ready[m],
    room: Eq[w.room(h.gate(m).next), True], refused: Eq[answer(h, At(h.gate(m).next, 0)) < nonneg(0), True],
) -> Eq[pcc_rt_object_alloc(fuel, w, h, m, At(f.descriptor, 0), nonneg(elements)), Done(given_back(h.gate(m), f, elements), Null())]:
    """No index has room for the address: null, and the new block is freed."""
    match fits:
        case InBounds(p, _, _):
            return trans(comes_to_gate(fuel, w, h, m, f, elements, here, fits, ready), step(
                has_room(w, h.gate(m), size_of(f, elements), room), step(
                    clears(h.gate(m), size_of(f, elements), wide_enough(f, elements, p)), heads(
                        h.gate(m), f, elements, wide_enough(f, elements, p), finish(h, f, elements, At(h.gate(m).next, 0)),
                        Done(given_back(h.gate(m), f, elements), Null()), step(
                            answers(
                                h, headed(h.gate(m), f, elements), At(h.gate(m).next, 0), h.publish(At(h.gate(m).next, 0)) == nonneg(0), Refl()
                            ),
                            branch(refused, step(ends_new(h.gate(m), f, elements), Refl())),
                        ),
                    ),
                ),
            ))


def given_back_same(n: Memory, f: Form, elements: Nat, b: Nat, o: Nat, apart: Eq[b == n.next, False]) -> Eq[
    given_back(n, f, elements).heap(b)(o), n.heap(b)(o)
]:
    return otherwise(apart, headed_other(n, f, elements, b, o, apart))


def given_back_gone(n: Memory, f: Form, elements: Nat, o: Nat) -> Eq[given_back(n, f, elements).heap(n.next)(o), Gone()]:
    return branch(nat_eq_refl(n.next), Refl())


# -- what the new object looks like ------------------------------------------

def shape(f: Form, elements: Nat) -> Shape:
    return Slots(f.descriptor, f.start, f.fixed, f.each, elements)


def made_word(
    n: Memory, f: Form, elements: Nat, c: Bool, b: Nat, o: Nat, end: Cell, plain: Eq[headed(n, f, elements).heap(b)(o), end],
    tracked: Eq[put(headed(n, f, elements), At(n.next, 0), 12, State(tracked_bit())).heap(b)(o), end],
) -> Eq[(put(headed(n, f, elements), At(n.next, 0), 12, State(tracked_bit())) if c else headed(n, f, elements)).heap(b)(o), end]:
    match c:
        case True:
            return tracked
        case False:
            return plain


def made_other(n: Memory, f: Form, elements: Nat, b: Nat, o: Nat, apart: Eq[b == n.next, False]) -> Eq[
    made(n, f, elements).heap(b)(o), n.heap(b)(o)
]:
    """No other block changes."""
    return made_word(n, f, elements, watched(f, elements), b, o, n.heap(b)(o), headed_other(n, f, elements, b, o, apart), trans(
        poked_other(headed(n, f, elements), n.next, 12, State(tracked_bit()), b, o, apart), headed_other(n, f, elements, b, o, apart)
    ))


def own_word(n: Memory, f: Form, elements: Nat, o: Nat, c: Cell, not_flags: Eq[o == 12, False], word: Eq[headed(n, f, elements).heap(n.next)(o), c]) -> Eq[
    made(n, f, elements).heap(n.next)(o), c
]:
    return made_word(n, f, elements, watched(f, elements), n.next, o, c, word, otherwise(not_flags, word))


def has_count(n: Memory, f: Form, elements: Nat) -> Eq[made(n, f, elements).heap(n.next)(0), Count(nonneg(1))]:
    """The new object has one owner, the code that asked for it."""
    return own_word(n, f, elements, 0, Count(nonneg(1)), Refl(), branch(nat_eq_refl(n.next), Refl()))


def is_object(n: Memory, f: Form, elements: Nat, there: Described[n, f], known: Eq[f.descriptor < n.next, True]) -> Counted[
    made(n, f, elements), n.next, shape(f, elements)
]:
    """The collector's visitor can read the new object."""
    match there:
        case Describes(version, _, _, first, fixed, each):
            return AnObject(
                own_word(n, f, elements, 8, Count(nonneg(35)), Refl(), branch(nat_eq_refl(n.next), Refl())),
                own_word(n, f, elements, 16, Link(At(f.descriptor, 0)), Refl(), branch(nat_eq_refl(n.next), Refl())),
                own_word(n, f, elements, 24, Count(nonneg(elements)), Refl(), branch(nat_eq_refl(n.next), Refl())),
                trans(made_other(n, f, elements, f.descriptor, 0, below_new(f.descriptor, n.next, known)), version),
                trans(made_other(n, f, elements, f.descriptor, 24, below_new(f.descriptor, n.next, known)), first),
                trans(made_other(n, f, elements, f.descriptor, 32, below_new(f.descriptor, n.next, known)), fixed),
                trans(made_other(n, f, elements, f.descriptor, 40, below_new(f.descriptor, n.next, known)), each),
            )


def beyond(o: Nat, p: Nat, far: Eq[32 <= o, True], low: Eq[p < 32, True], same: Eq[o, p]) -> Empty:
    return linear(far, low, same)


def past(o: Nat, p: Nat, far: Eq[32 <= o, True], low: Eq[p < 32, True]) -> Eq[o == p, False]:
    return differ(o, p, lambda same: beyond(o, p, far, low, same))


def body_word(n: Memory, f: Form, elements: Nat, o: Nat, far: Eq[32 <= o, True], inside: Eq[o + 8 <= size_of(f, elements), True]) -> Eq[
    made(n, f, elements).heap(n.next)(o), Zero()
]:
    """A word after the header is cleared."""
    return own_word(n, f, elements, o, Zero(), past(o, 12, far, Refl()), otherwise(past(o, 8, far, Refl()), otherwise(
        past(o, 0, far, Refl()), otherwise(past(o, 24, far, Refl()), otherwise(past(o, 16, far, Refl()), blank_word(n, size_of(f, elements), o, inside)))
    )))


def nothing_reported(m: Memory, b: Nat, start: Nat, all: Nat, i: Nat, n: Nat, size: Eq[all, i + n], none: Pi[Nat, lambda j: Fn[
    Eq[j < all, True], Eq[holds(word_at(m, b, start, j)), False]
]]) -> Eq[reported(m, b, start, i, n), Nil()]:
    match n:
        case 0:
            return Refl()
        case _:
            return otherwise(
                none(i)(in_front(i, n - 1, all, size)), nothing_reported(m, b, start, all, suc(i), n - 1, one_further(i, n - 1, all, size), none)
            )


def far_enough(start: Nat, j: Nat, e: Eq[32 <= start, True]) -> Eq[32 <= start + j * 8, True]:
    return linear(e)


def slot_inside(start: Nat, j: Nat, all: Nat, size: Nat, here: Eq[j < all, True], e: Eq[start + all * 8 <= size, True]) -> Eq[
    (start + j * 8) + 8 <= size, True
]:
    return linear(here, e)


def holds_nothing(
    n: Memory, f: Form, elements: Nat, first: Eq[32 <= f.start, True],
    inside: Eq[f.start + total(shape(f, elements)) * 8 <= size_of(f, elements), True],
) -> Eq[reported(made(n, f, elements), n.next, f.start, 0, total(shape(f, elements))), Nil()]:
    """A collection that comes before the language fills the object finds no reference in it."""
    return nothing_reported(
        made(n, f, elements), n.next, f.start, total(shape(f, elements)), 0, total(shape(f, elements)), sym(zero_add(total(shape(f, elements)))),
        lambda j: lambda here: cong(holds, body_word(
            n, f, elements, f.start + j * 8, far_enough(f.start, j, first),
            slot_inside(f.start, j, total(shape(f, elements)), size_of(f, elements), here, inside),
        )),
    )
