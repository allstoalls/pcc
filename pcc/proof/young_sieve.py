"""The sieve before a young collection's verdict changes nothing and misses no garbage.

``pcc_gc_young_sieve`` borrows a word of each young object's cell, the one with
the requested size, to count the references that come from outside the young
objects, and gives nodes only to the objects that no such reference reaches.
The exact verdict then decides about those. It is right for any set of nodes
(``collection.py``: nothing is assumed about how the batch was chosen), so
nothing is freed because of the sieve. What is left to say about it:

``sizes_are_back``: at the end every size word of the heap is what it was.
``no_garbage_is_missed``: take a set of young objects such that young objects
hold every reference to them, and no other object refers to them. Each of them
gets a node. So a collection with the sieve finds the garbage that it finds
without it. ``room``: the stack of the rescued objects never has more objects
than the view, so the place that is set aside for it is enough.

All three hold whichever objects the loops look into and wherever they stop, so
the sieve may stop as soon as its count says that no object is left without a
reference from outside.

``young_sieve_source.py`` has the arithmetic and the loops as the runtime has
them. Premises: the world is stopped and nobody else reads or writes a size
word meanwhile, no size is negative, a walk over an object's slots gives each
of its references once, and no object has 2**62 of them.
"""
from __future__ import annotations

from pcc.proof.arithmetic import band_left, band_right, both, nat_eq_refl, nat_eq_true, not_true
from pcc.proof.generations import member
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, rewrite
from pcc.proof.young_sieve_source import (
    Item, Sieve, State, Top, Turn, gathered, items, less, looked, low, outside, passed, popped, put, rescue, rescued, restored, seeds,
    subtracted, takes, turned, unsaved,
)


# -- the size words ----------------------------------------------------------

def Kept(size: Fn[Nat, Int], view: Fn[Nat, Bool], word: Fn[Nat, Int]) -> Type:
    """Outside the view each word is the size that it was, and in the view it is negative."""
    return Pi[Nat, lambda x: Eq[word(x) < 0 if view(x) else word(x) == size(x), True]]


def Sizes(size: Fn[Nat, Int]) -> Type:
    return Pi[Nat, lambda x: Eq[0 <= size(x), True]]


def its_own(size: Fn[Nat, Int], view: Fn[Nat, Bool], word: Fn[Nat, Int], good: Kept(size, view, word), x: Nat, small: Eq[word(x) < 0, True],
            sizes: Eq[0 <= size(x), True]) -> Eq[view(x), True]:
    """A negative word belongs to an object of the view."""
    match known(view(x)):
        case Inl(yes):
            return yes
        case Inr(no):
            same: Eq[word(x) == size(x), True] = subst(lambda b: Eq[word(x) < 0 if b else word(x) == size(x), True], no, good(x))
            return absurd(linear(same, small, sizes))


def written(size: Fn[Nat, Int], view: Fn[Nat, Bool], word: Fn[Nat, Int], good: Kept(size, view, word), child: Nat, value: Int,
            its: Eq[view(child), True], negative: Eq[value < 0, True], x: Nat) -> Eq[
        put(word, child, value)(x) < 0 if view(x) else put(word, child, value)(x) == size(x), True]:
    """A negative word for an object of the view keeps the rule."""
    match known(x == child):
        case Inl(yes):
            here: Eq[view(x), True] = subst(lambda y: Eq[view(y), True], sym(nat_eq_true(x, child, yes)), its)
            return rewrite(here, rewrite(yes, negative))
        case Inr(no):
            return rewrite(no, good(x))


def word_of(state: State) -> Fn[Nat, Int]:
    match state:
        case Sieve(word, _, _):
            return word


def left_of(state: State) -> Int:
    match state:
        case Sieve(_, left, _):
            return left


def stack_of(state: State) -> list[Nat]:
    match state:
        case Sieve(_, _, stack):
            return stack


def less_keeps(size: Fn[Nat, Int], view: Fn[Nat, Bool], flags: Fn[Nat, Bool], state: State, child: Nat,
               good: Kept(size, view, word_of(state)), sizes: Sizes(size), x: Nat) -> Eq[
        word_of(less(flags, state, child))(x) < 0 if view(x) else word_of(less(flags, state, child))(x) == size(x), True]:
    match state:
        case Sieve(word, left, stack):
            match known(flags(child) and word(child) < 0):
                case Inl(yes):
                    negative: Eq[word(child) < 0, True] = band_right(flags(child), word(child) < 0, yes)
                    return rewrite(yes, written(size, view, word, good, child, word(child) - 1,
                                                its_own(size, view, word, good, child, negative, sizes(child)), linear(negative), x))
                case Inr(no):
                    return rewrite(no, good(x))


def rescued_keeps(size: Fn[Nat, Int], view: Fn[Nat, Bool], flags: Fn[Nat, Bool], state: State, child: Nat,
                  good: Kept(size, view, word_of(state)), sizes: Sizes(size), x: Nat) -> Eq[
        word_of(rescued(flags, state, child))(x) < 0 if view(x) else word_of(rescued(flags, state, child))(x) == size(x), True]:
    match state:
        case Sieve(word, left, stack):
            match known(flags(child) and word(child) <= -4611686018427387904):
                case Inl(yes):
                    under: Eq[word(child) <= -4611686018427387904, True] = band_right(flags(child), word(child) <= -4611686018427387904, yes)
                    return rewrite(yes, written(size, view, word, good, child, -4611686009837453312,
                                                its_own(size, view, word, good, child, linear(under), sizes(child)), Refl(), x))
                case Inr(no):
                    return rewrite(no, good(x))


# -- the view ----------------------------------------------------------------

def grown(view: Fn[Nat, Bool], more: list[Nat]) -> Fn[Nat, Bool]:
    return lambda x: view(x) or member(x, more)


def with_one(view: Fn[Nat, Bool], address: Nat) -> Fn[Nat, Bool]:
    return lambda x: view(x) or x == address


def negative_outside(references: Int) -> Eq[outside(references) < 0, True]:
    match known(0 < references and references <= 4294967296):
        case Inl(yes):
            return rewrite(yes, linear(band_right(0 < references, references <= 4294967296, yes)))
        case Inr(no):
            return rewrite(no, Refl())


def joined(size: Fn[Nat, Int], view: Fn[Nat, Bool], word: Fn[Nat, Int], good: Kept(size, view, word), address: Nat, value: Int,
           negative: Eq[value < 0, True], x: Nat) -> Eq[
        put(word, address, value)(x) < 0 if with_one(view, address)(x) else put(word, address, value)(x) == size(x), True]:
    match known(x == address):
        case Inl(yes):
            match known(view(x)):
                case Inl(there):
                    return rewrite(there, rewrite(yes, negative))
                case Inr(new):
                    return rewrite(new, rewrite(yes, negative))
        case Inr(no):
            match known(view(x)):
                case Inl(there):
                    return rewrite(there, rewrite(no, subst(lambda b: Eq[word(x) < 0 if b else word(x) == size(x), True], there, good(x))))
                case Inr(new):
                    return rewrite(new, rewrite(no, subst(lambda b: Eq[word(x) < 0 if b else word(x) == size(x), True], new, good(x))))


def same_view(view: Fn[Nat, Bool], address: Nat, rest: list[Nat], x: Nat) -> Eq[
        grown(with_one(view, address), rest)(x), grown(view, [address, *rest])(x)]:
    match view(x), x == address:
        case (True, _):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return Refl()


def gathered_keeps(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], view: Fn[Nat, Bool], word: Fn[Nat, Int],
                   addresses: list[Nat], good: Kept(size, view, word), x: Nat) -> Eq[
        gathered(flags, references, addresses, word)(x) < 0 if grown(view, items(flags, references, addresses, word))(x)
        else gathered(flags, references, addresses, word)(x) == size(x), True]:
    match addresses:
        case []:
            match known(view(x)):
                case Inl(there):
                    return rewrite(there, subst(lambda b: Eq[word(x) < 0 if b else word(x) == size(x), True], there, good(x)))
                case Inr(new):
                    return rewrite(new, subst(lambda b: Eq[word(x) < 0 if b else word(x) == size(x), True], new, good(x)))
        case [address, *rest]:
            match known(takes(word, flags, address)):
                case Inr(no):
                    return rewrite(no, gathered_keeps(size, flags, references, view, word, rest, good, x))
                case Inl(yes):
                    value: Int = outside(references(address))
                    after: Fn[Nat, Int] = put(word, address, value)
                    later: Eq[
                        gathered(flags, references, rest, after)(x) < 0
                        if grown(with_one(view, address), items(flags, references, rest, after))(x)
                        else gathered(flags, references, rest, after)(x) == size(x), True] = gathered_keeps(
                            size, flags, references, with_one(view, address), after, rest,
                            lambda y: joined(size, view, word, good, address, value, negative_outside(references(address)), y), x)
                    return rewrite(yes, subst(
                        lambda b: Eq[gathered(flags, references, rest, after)(x) < 0 if b else gathered(flags, references, rest, after)(x) == size(x), True],
                        same_view(view, address, items(flags, references, rest, after), x), later))


# -- the sizes come back ----------------------------------------------------

def back_in(size: Fn[Nat, Int], objects: list[Nat], word: Fn[Nat, Int], x: Nat, there: Eq[word(x) == size(x), True]) -> Eq[
        restored(size, objects, word)(x) == size(x), True]:
    """A word that is right stays right."""
    match objects:
        case []:
            return there
        case [address, *rest]:
            match known(x == address):
                case Inl(yes):
                    same: Eq[size(address) == size(x), True] = subst(lambda y: Eq[size(address) == size(y), True], sym(nat_eq_true(x, address, yes)), linear())
                    return back_in(size, rest, put(word, address, size(address)), x, rewrite(yes, same))
                case Inr(no):
                    return back_in(size, rest, put(word, address, size(address)), x, rewrite(no, there))


def back(size: Fn[Nat, Int], objects: list[Nat], word: Fn[Nat, Int], x: Nat,
         good: Eq[word(x) < 0 if member(x, objects) else word(x) == size(x), True]) -> Eq[restored(size, objects, word)(x) == size(x), True]:
    match objects:
        case []:
            return good
        case [address, *rest]:
            match known(x == address):
                case Inl(yes):
                    same: Eq[size(address) == size(x), True] = subst(lambda y: Eq[size(address) == size(y), True], sym(nat_eq_true(x, address, yes)), linear())
                    return back_in(size, rest, put(word, address, size(address)), x, rewrite(yes, same))
                case Inr(no):
                    return back(size, rest, put(word, address, size(address)), x,
                                rewrite(no, subst(lambda b: Eq[word(x) < 0 if b or member(x, rest) else word(x) == size(x), True], no, good)))


def sieved(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat],
           order: list[Turn]) -> State:
    """The sieve up to the point where it puts the sizes back."""
    return rescue(flags, slots, subtracted(
        flags, slots, items(flags, references, addresses, size), Sieve(gathered(flags, references, addresses, size), 0, [])), order)


def nothing_yet(size: Fn[Nat, Int], x: Nat) -> Eq[size(x) < 0 if False else size(x) == size(x), True]:
    return linear()


# -- the count of the objects without a reference from outside --------------

def one(b: Bool) -> Int:
    return 1 if b else 0


def lows(objects: list[Nat], word: Fn[Nat, Int]) -> Int:
    match objects:
        case []:
            return 0
        case [x, *rest]:
            return lows(rest, word) + one(low(word(x)))


def distinct(objects: list[Nat]) -> Bool:
    match objects:
        case []:
            return True
        case [x, *rest]:
            return not member(x, rest) and distinct(rest)


def size_of(objects: list[Nat]) -> Int:
    match objects:
        case []:
            return 0
        case [_, *rest]:
            return size_of(rest) + 1


def other_way(a: Nat, b: Nat, no: Eq[a == b, False]) -> Eq[b == a, False]:
    match known(b == a):
        case Inl(yes):
            bad: Eq[True, False] = trans(sym(nat_eq_refl(a)), subst(lambda x: Eq[a == x, False], nat_eq_true(b, a, yes), no))
            return impossible(bad)
        case Inr(other):
            return other


def lows_elsewhere(objects: list[Nat], word: Fn[Nat, Int], child: Nat, value: Int, out: Eq[member(child, objects), False]) -> Eq[
        lows(objects, put(word, child, value)), lows(objects, word)]:
    match objects:
        case []:
            return Refl()
        case [x, *rest]:
            match known(child == x):
                case Inl(yes):
                    bad: Eq[True, False] = subst(lambda b: Eq[b or member(child, rest), False], yes, out)
                    return impossible(bad)
                case Inr(no):
                    further: Eq[member(child, rest), False] = subst(lambda b: Eq[b or member(child, rest), False], no, out)
                    return rewrite(other_way(child, x, no), rewrite(lows_elsewhere(rest, word, child, value, further), Refl()))


def lows_put(objects: list[Nat], word: Fn[Nat, Int], child: Nat, value: Int, there: Eq[member(child, objects), True],
             apart: Eq[distinct(objects), True]) -> Eq[
        lows(objects, put(word, child, value)) + one(low(word(child))) == lows(objects, word) + one(low(value)), True]:
    match objects:
        case []:
            return impossible(there)
        case [x, *rest]:
            alone: Eq[not member(x, rest), True] = band_left(not member(x, rest), distinct(rest), apart)
            others: Eq[distinct(rest), True] = band_right(not member(x, rest), distinct(rest), apart)
            match known(child == x):
                case Inl(yes):
                    same: Eq[child, x] = nat_eq_true(child, x, yes)
                    gone: Eq[member(child, rest), False] = subst(lambda y: Eq[member(y, rest), False], sym(same), not_true(member(x, rest), alone))
                    first: Eq[one(low(word(x))), one(low(word(child)))] = subst(lambda y: Eq[one(low(word(y))), one(low(word(child)))], same, Refl())
                    return rewrite(subst(lambda y: Eq[y == child, True], same, nat_eq_refl(child)), rewrite(
                        lows_elsewhere(rest, word, child, value, gone), rewrite(first, linear())))
                case Inr(no):
                    below: Eq[member(child, rest), True] = subst(lambda b: Eq[b or member(child, rest), True], no, there)
                    return rewrite(other_way(child, x, no), linear(lows_put(rest, word, child, value, below, others)))


def seen_before(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int], x: Nat, its: Eq[word(x) < 0, True]) -> Eq[
        member(x, items(flags, references, addresses, word)), False]:
    """What is in the view already joins no second time."""
    match addresses:
        case []:
            return Refl()
        case [address, *rest]:
            match known(takes(word, flags, address)):
                case Inr(no):
                    return rewrite(no, seen_before(flags, references, rest, word, x, its))
                case Inl(yes):
                    after: Fn[Nat, Int] = put(word, address, outside(references(address)))
                    match known(x == address):
                        case Inl(same):
                            new: Eq[word(address) < 0, False] = not_true(word(address) < 0, band_right(flags(address), not (word(address) < 0), yes))
                            bad: Eq[True, False] = trans(sym(its), subst(lambda y: Eq[word(y) < 0, False], sym(nat_eq_true(x, address, same)), new))
                            return impossible(bad)
                        case Inr(other):
                            return rewrite(yes, rewrite(other, seen_before(flags, references, rest, after, x, rewrite(other, its))))


def each_once(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int]) -> Eq[
        distinct(items(flags, references, addresses, word)), True]:
    match addresses:
        case []:
            return Refl()
        case [address, *rest]:
            match known(takes(word, flags, address)):
                case Inr(no):
                    return rewrite(no, each_once(flags, references, rest, word))
                case Inl(yes):
                    after: Fn[Nat, Int] = put(word, address, outside(references(address)))
                    negative: Eq[after(address) < 0, True] = rewrite(nat_eq_refl(address), negative_outside(references(address)))
                    return rewrite(yes, rewrite(seen_before(flags, references, rest, after, address, negative), each_once(flags, references, rest, after)))


def low_true(value: Int, e: Eq[value <= -4611686018427387904, True]) -> Eq[one(low(value)), 1]:
    return rewrite(e, Refl())


def low_false(value: Int, e: Eq[-4611686018427387904 < value, True]) -> Eq[one(low(value)), 0]:
    match known(value <= -4611686018427387904):
        case Inl(yes):
            return absurd(linear(yes, e))
        case Inr(no):
            return rewrite(no, Refl())


def same_side(value: Int, more: Eq[value == -4611686018427387903, False]) -> Eq[one(low(value)), one(low(value - 1))]:
    match known(value <= -4611686018427387904):
        case Inl(yes):
            return trans(low_true(value, yes), sym(low_true(value - 1, linear(yes))))
        case Inr(no):
            match known(-4611686018427387903 < value):
                case Inl(above):
                    return trans(low_false(value, linear(no)), sym(low_false(value - 1, linear(above))))
                case Inr(least):
                    exactly: Eq[value == -4611686018427387903, True] = linear(no, least)
                    bad: Eq[True, False] = trans(sym(exactly), more)
                    return impossible(bad)


def Counted(view: list[Nat], state: State) -> Type:
    return Eq[left_of(state) == lows(view, word_of(state)), True]


def less_counts(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], state: State, child: Nat, sizes: Sizes(size),
                apart: Eq[distinct(view), True], good: Kept(size, lambda x: member(x, view), word_of(state)), count: Counted(view, state)) -> Counted(
        view, less(flags, state, child)):
    match state:
        case Sieve(word, left, stack):
            match known(flags(child) and word(child) < 0):
                case Inr(no):
                    return rewrite(no, count)
                case Inl(yes):
                    there: Eq[member(child, view), True] = its_own(
                        size, lambda x: member(x, view), word, good, child, band_right(flags(child), word(child) < 0, yes), sizes(child))
                    moved: Eq[lows(view, put(word, child, word(child) - 1)) + one(low(word(child))) == lows(view, word) + one(low(word(child) - 1)), True] = (
                        lows_put(view, word, child, word(child) - 1, there, apart))
                    match known(word(child) == -4611686018427387903):
                        case Inl(last):
                            before: Eq[one(low(word(child))), 0] = low_false(word(child), linear(last))
                            after: Eq[one(low(word(child) - 1)), 1] = low_true(word(child) - 1, linear(last))
                            return rewrite(yes, rewrite(last, linear(count, moved, before, after)))
                        case Inr(more):
                            return rewrite(yes, rewrite(more, linear(count, moved, same_side(word(child), more))))


def rescued_counts(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], state: State, child: Nat, sizes: Sizes(size),
                   apart: Eq[distinct(view), True], good: Kept(size, lambda x: member(x, view), word_of(state)), count: Counted(view, state)) -> Counted(
        view, rescued(flags, state, child)):
    match state:
        case Sieve(word, left, stack):
            match known(flags(child) and word(child) <= -4611686018427387904):
                case Inr(no):
                    return rewrite(no, count)
                case Inl(yes):
                    under: Eq[word(child) <= -4611686018427387904, True] = band_right(flags(child), word(child) <= -4611686018427387904, yes)
                    there: Eq[member(child, view), True] = its_own(
                        size, lambda x: member(x, view), word, good, child, linear(under), sizes(child))
                    moved: Eq[lows(view, put(word, child, -4611686009837453312)) + one(low(word(child))) == lows(view, word) + 0, True] = (
                        lows_put(view, word, child, -4611686009837453312, there, apart))
                    return rewrite(yes, linear(count, moved, low_true(word(child), under)))


# -- the stack has room ------------------------------------------------------

def some(objects: list[Nat], word: Fn[Nat, Int]) -> Eq[0 <= lows(objects, word), True]:
    match objects:
        case []:
            return Refl()
        case [x, *rest]:
            match known(low(word(x))):
                case Inl(yes):
                    return rewrite(yes, linear(some(rest, word)))
                case Inr(no):
                    return rewrite(no, linear(some(rest, word)))


def at_most(objects: list[Nat], word: Fn[Nat, Int]) -> Eq[lows(objects, word) <= size_of(objects), True]:
    match objects:
        case []:
            return Refl()
        case [x, *rest]:
            match known(low(word(x))):
                case Inl(yes):
                    return rewrite(yes, linear(at_most(rest, word)))
                case Inr(no):
                    return rewrite(no, linear(at_most(rest, word)))


def Fits(view: list[Nat], state: State) -> Type:
    return Eq[size_of(stack_of(state)) + left_of(state) <= size_of(view), True]


def Right(size: Fn[Nat, Int], view: list[Nat], state: State) -> Type:
    return And[Kept(size, lambda x: member(x, view), word_of(state)), And[Counted(view, state), Fits(view, state)]]


def rescued_fits(view: list[Nat], flags: Fn[Nat, Bool], state: State, child: Nat, fits: Fits(view, state)) -> Fits(view, rescued(flags, state, child)):
    match state:
        case Sieve(word, left, stack):
            match known(flags(child) and word(child) <= -4611686018427387904):
                case Inl(yes):
                    return rewrite(yes, linear(fits))
                case Inr(no):
                    return rewrite(no, fits)


def rescued_right(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], state: State, child: Nat, sizes: Sizes(size),
                  apart: Eq[distinct(view), True], right: Right(size, view, state)) -> Right(size, view, rescued(flags, state, child)):
    match right:
        case Both(good, Both(count, fits)):
            keeps: Kept(size, lambda x: member(x, view), word_of(rescued(flags, state, child))) = lambda x: rescued_keeps(
                size, lambda y: member(y, view), flags, state, child, good, sizes, x)
            return Both(keeps, Both(rescued_counts(size, view, flags, state, child, sizes, apart, good, count), rescued_fits(view, flags, state, child, fits)))


def looked_right(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], state: State, children: list[Nat], sizes: Sizes(size),
                 apart: Eq[distinct(view), True], right: Right(size, view, state)) -> Right(size, view, looked(flags, state, children)):
    match children:
        case []:
            return right
        case [child, *rest]:
            return looked_right(size, view, flags, rescued(flags, state, child), rest, sizes, apart,
                                rescued_right(size, view, flags, state, child, sizes, apart, right))


def popped_right(size: Fn[Nat, Int], view: list[Nat], state: State, right: Right(size, view, state)) -> Right(size, view, popped(state)):
    match state:
        case Sieve(word, left, [_, *rest]):
            match right:
                case Both(good, Both(count, fits)):
                    return Both(good, Both(count, linear(fits)))
        case Sieve(_, _, []):
            return right


def turned_right(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, turn: Turn, sizes: Sizes(size),
                 apart: Eq[distinct(view), True], right: Right(size, view, state)) -> Right(size, view, turned(flags, slots, state, turn)):
    match state, turn:
        case (Sieve(word, left, stack), Item(address)):
            match known(seeds(word(address))):
                case Inl(yes):
                    return rewrite(yes, looked_right(size, view, flags, state, slots(address), sizes, apart, right))
                case Inr(no):
                    return rewrite(no, right)
        case (Sieve(word, left, [address, *rest]), Top()):
            return looked_right(size, view, flags, Sieve(word, left, rest), slots(address), sizes, apart, popped_right(size, view, state, right))
        case (Sieve(_, _, []), Top()):
            return right


def rescue_right(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, order: list[Turn], sizes: Sizes(size),
                 apart: Eq[distinct(view), True], right: Right(size, view, state)) -> Right(size, view, rescue(flags, slots, state, order)):
    match order:
        case []:
            return right
        case [turn, *rest]:
            return rescue_right(size, view, flags, slots, turned(flags, slots, state, turn), rest, sizes, apart,
                                turned_right(size, view, flags, slots, state, turn, sizes, apart, right))


# -- what subtracting leaves -------------------------------------------------

def Before(size: Fn[Nat, Int], view: list[Nat], state: State) -> Type:
    return And[Kept(size, lambda x: member(x, view), word_of(state)), And[Counted(view, state), Eq[stack_of(state), []]]]


def less_stack(flags: Fn[Nat, Bool], state: State, child: Nat, empty: Eq[stack_of(state), []]) -> Eq[stack_of(less(flags, state, child)), []]:
    match state:
        case Sieve(word, left, stack):
            match known(flags(child) and word(child) < 0):
                case Inl(yes):
                    return rewrite(yes, empty)
                case Inr(no):
                    return rewrite(no, empty)


def passed_before(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], state: State, children: list[Nat], sizes: Sizes(size),
                  apart: Eq[distinct(view), True], before: Before(size, view, state)) -> Before(size, view, passed(flags, state, children)):
    match children:
        case []:
            return before
        case [child, *rest]:
            match before:
                case Both(good, Both(count, empty)):
                    keeps: Kept(size, lambda x: member(x, view), word_of(less(flags, state, child))) = lambda x: less_keeps(
                        size, lambda y: member(y, view), flags, state, child, good, sizes, x)
                    return passed_before(size, view, flags, less(flags, state, child), rest, sizes, apart, Both(keeps, Both(
                        less_counts(size, view, flags, state, child, sizes, apart, good, count), less_stack(flags, state, child, empty))))


def subtracted_before(size: Fn[Nat, Int], view: list[Nat], flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], objects: list[Nat], state: State,
                      sizes: Sizes(size), apart: Eq[distinct(view), True], before: Before(size, view, state)) -> Before(
        size, view, subtracted(flags, slots, objects, state)):
    match objects:
        case []:
            return before
        case [address, *rest]:
            return subtracted_before(size, view, flags, slots, rest, passed(flags, state, slots(address)), sizes, apart,
                                     passed_before(size, view, flags, state, slots(address), sizes, apart, before))


def before_right(size: Fn[Nat, Int], view: list[Nat], state: State, before: Before(size, view, state)) -> Right(size, view, state):
    match before:
        case Both(good, Both(count, empty)):
            nothing: Eq[size_of(stack_of(state)), 0] = subst(lambda s: Eq[size_of(s), 0], sym(empty), Refl())
            return Both(good, Both(count, linear(count, nothing, at_most(view, word_of(state)))))


def above(references: Int) -> Eq[-4611686018427387904 < outside(references), True]:
    match known(0 < references and references <= 4294967296):
        case Inl(yes):
            return rewrite(yes, linear(band_left(0 < references, references <= 4294967296, yes)))
        case Inr(no):
            return rewrite(no, Refl())


def settled(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int], x: Nat, its: Eq[word(x) < 0, True]) -> Eq[
        gathered(flags, references, addresses, word)(x), word(x)]:
    """The word of an object of the view stays while others join."""
    match addresses:
        case []:
            return Refl()
        case [address, *rest]:
            match known(takes(word, flags, address)):
                case Inr(no):
                    return rewrite(no, settled(flags, references, rest, word, x, its))
                case Inl(yes):
                    after: Fn[Nat, Int] = put(word, address, outside(references(address)))
                    match known(x == address):
                        case Inl(same):
                            new: Eq[word(address) < 0, False] = not_true(word(address) < 0, band_right(flags(address), not (word(address) < 0), yes))
                            bad: Eq[True, False] = trans(sym(its), subst(lambda y: Eq[word(y) < 0, False], sym(nat_eq_true(x, address, same)), new))
                            return impossible(bad)
                        case Inr(other):
                            later: Eq[gathered(flags, references, rest, after)(x), after(x)] = settled(flags, references, rest, after, x, rewrite(other, its))
                            return rewrite(yes, trans(later, rewrite(other, Refl())))


def no_lows(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int]) -> Eq[
        lows(items(flags, references, addresses, word), gathered(flags, references, addresses, word)), 0]:
    """At first each object has a reference from outside, as far as anybody knows."""
    match addresses:
        case []:
            return Refl()
        case [address, *rest]:
            match known(takes(word, flags, address)):
                case Inr(no):
                    return rewrite(no, no_lows(flags, references, rest, word))
                case Inl(yes):
                    after: Fn[Nat, Int] = put(word, address, outside(references(address)))
                    here: Eq[after(address), outside(references(address))] = rewrite(nat_eq_refl(address), Refl())
                    stays: Eq[gathered(flags, references, rest, after)(address), outside(references(address))] = trans(
                        settled(flags, references, rest, after, address, rewrite(nat_eq_refl(address), negative_outside(references(address)))), here)
                    return rewrite(yes, linear(no_lows(flags, references, rest, after), low_false(
                        gathered(flags, references, rest, after)(address), rewrite(stays, above(references(address))))))


def beginning(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], sizes: Sizes(size)) -> Before(
        size, items(flags, references, addresses, size), Sieve(gathered(flags, references, addresses, size), 0, [])):
    keeps: Kept(size, lambda x: member(x, items(flags, references, addresses, size)), gathered(flags, references, addresses, size)) = (
        lambda x: gathered_keeps(size, flags, references, lambda _: False, size, addresses, lambda z: nothing_yet(size, z), x))
    return Both(keeps, Both(linear(no_lows(flags, references, addresses, size)), Refl()))


def subtracted_right(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat],
                     sizes: Sizes(size)) -> Right(size, items(flags, references, addresses, size), subtracted(
        flags, slots, items(flags, references, addresses, size), Sieve(gathered(flags, references, addresses, size), 0, []))):
    view: list[Nat] = items(flags, references, addresses, size)
    start: State = Sieve(gathered(flags, references, addresses, size), 0, [])
    return before_right(size, view, subtracted(flags, slots, view, start), subtracted_before(
        size, view, flags, slots, view, start, sizes, each_once(flags, references, addresses, size), beginning(size, flags, references, addresses, sizes)))


def sieved_right(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat],
                 order: list[Turn], sizes: Sizes(size)) -> Right(
        size, items(flags, references, addresses, size), sieved(size, flags, references, slots, addresses, order)):
    view: list[Nat] = items(flags, references, addresses, size)
    return rescue_right(size, view, flags, slots, subtracted(flags, slots, view, Sieve(gathered(flags, references, addresses, size), 0, [])), order,
                        sizes, each_once(flags, references, addresses, size), subtracted_right(size, flags, references, slots, addresses, sizes))


def sizes_are_back(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat],
                   order: list[Turn], sizes: Sizes(size), x: Nat) -> Eq[
        restored(size, items(flags, references, addresses, size), word_of(sieved(size, flags, references, slots, addresses, order)))(x) == size(x), True]:
    """Every word is the size that it was, whatever was looked into."""
    match sieved_right(size, flags, references, slots, addresses, order, sizes):
        case Both(good, _):
            return back(size, items(flags, references, addresses, size), word_of(sieved(size, flags, references, slots, addresses, order)), x, good(x))


def right_fits(size: Fn[Nat, Int], view: list[Nat], state: State, right: Right(size, view, state)) -> Eq[size_of(stack_of(state)) <= size_of(view), True]:
    match right:
        case Both(_, Both(count, fits)):
            return linear(count, fits, some(view, word_of(state)))


def room(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat], order: list[Turn],
         taken: Bool, children: list[Nat], sizes: Sizes(size)) -> Eq[
        size_of(stack_of(looked(flags, popped(sieved(size, flags, references, slots, addresses, order)) if taken
                                else sieved(size, flags, references, slots, addresses, order), children))) <= size_of(
            items(flags, references, addresses, size)), True]:
    """The stack never has more objects than the view, in the middle of a turn either."""
    view: list[Nat] = items(flags, references, addresses, size)
    state: State = sieved(size, flags, references, slots, addresses, order)
    right: Right(size, view, state) = sieved_right(size, flags, references, slots, addresses, order, sizes)
    apart: Eq[distinct(view), True] = each_once(flags, references, addresses, size)
    match taken:
        case True:
            return right_fits(size, view, looked(flags, popped(state), children), looked_right(
                size, view, flags, popped(state), children, sizes, apart, popped_right(size, view, state, right)))
        case False:
            return right_fits(size, view, looked(flags, state, children), looked_right(size, view, flags, state, children, sizes, apart, right))


# -- no garbage is missed ----------------------------------------------------

def times(x: Nat, children: list[Nat]) -> Int:
    match children:
        case []:
            return 0
        case [child, *rest]:
            return times(x, rest) + one(x == child)


def inner(x: Nat, slots: Fn[Nat, list[Nat]], objects: list[Nat]) -> Int:
    """How many references to ``x`` these objects hold."""
    match objects:
        case []:
            return 0
        case [address, *rest]:
            return inner(x, slots, rest) + times(x, slots(address))


def never_less(x: Nat, children: list[Nat]) -> Eq[0 <= times(x, children), True]:
    match children:
        case []:
            return Refl()
        case [child, *rest]:
            match x == child:
                case True:
                    return linear(never_less(x, rest))
                case False:
                    return linear(never_less(x, rest))


def not_negative(b: Bool) -> Eq[0 <= one(b), True]:
    match b:
        case True:
            return Refl()
        case False:
            return Refl()


def less_word(flags: Fn[Nat, Bool], state: State, child: Nat, x: Nat, young: Eq[flags(x), True], its: Eq[word_of(state)(x) < 0, True]) -> Eq[
        word_of(less(flags, state, child))(x) + one(x == child) == word_of(state)(x), True]:
    match state:
        case Sieve(word, left, stack):
            match known(x == child):
                case Inl(yes):
                    same: Eq[x, child] = nat_eq_true(x, child, yes)
                    both_hold: Eq[flags(child) and word(child) < 0, True] = both(
                        subst(lambda y: Eq[flags(y), True], same, young), subst(lambda y: Eq[word(y) < 0, True], same, its))
                    equal: Eq[word(x), word(child)] = subst(lambda y: Eq[word(x), word(y)], same, Refl())
                    return rewrite(both_hold, rewrite(yes, rewrite(equal, linear())))
                case Inr(no):
                    match known(flags(child) and word(child) < 0):
                        case Inl(hit):
                            return rewrite(hit, rewrite(no, linear()))
                        case Inr(miss):
                            return rewrite(miss, rewrite(no, linear()))


def passed_word(flags: Fn[Nat, Bool], state: State, children: list[Nat], x: Nat, young: Eq[flags(x), True], its: Eq[word_of(state)(x) < 0, True]) -> Eq[
        word_of(passed(flags, state, children))(x) + times(x, children) == word_of(state)(x), True]:
    match children:
        case []:
            return linear()
        case [child, *rest]:
            first: Eq[word_of(less(flags, state, child))(x) + one(x == child) == word_of(state)(x), True] = less_word(flags, state, child, x, young, its)
            return linear(first, passed_word(flags, less(flags, state, child), rest, x, young, linear(first, its, not_negative(x == child))))


def subtracted_word(flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], objects: list[Nat], state: State, x: Nat, young: Eq[flags(x), True],
                    its: Eq[word_of(state)(x) < 0, True]) -> Eq[
        word_of(subtracted(flags, slots, objects, state))(x) + inner(x, slots, objects) == word_of(state)(x), True]:
    match objects:
        case []:
            return linear()
        case [address, *rest]:
            first: Eq[word_of(passed(flags, state, slots(address)))(x) + times(x, slots(address)) == word_of(state)(x), True] = passed_word(
                flags, state, slots(address), x, young, its)
            return linear(first, subtracted_word(flags, slots, rest, passed(flags, state, slots(address)), x, young,
                                                 linear(first, its, never_less(x, slots(address)))))


def clear(garbage: Fn[Nat, Bool], objects: list[Nat]) -> Bool:
    """Whether none of these objects is garbage."""
    match objects:
        case []:
            return True
        case [x, *rest]:
            return not garbage(x) and clear(garbage, rest)


def Closed(garbage: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]]) -> Type:
    """An object that is no garbage refers to none."""
    return Pi[Nat, lambda x: Eq[garbage(x) or clear(garbage, slots(x)), True]]


def Lost(garbage: Fn[Nat, Bool], state: State) -> Type:
    """No garbage is rescued so far, or waits on the stack."""
    return And[Pi[Nat, lambda x: Eq[low(word_of(state)(x)) if garbage(x) else True, True]], Eq[clear(garbage, stack_of(state)), True]]


def rescued_low(garbage: Fn[Nat, Bool], word: Fn[Nat, Int], child: Nat, alive: Eq[garbage(child), False],
                lost: Pi[Nat, lambda x: Eq[low(word(x)) if garbage(x) else True, True]], x: Nat) -> Eq[
        low(put(word, child, -4611686009837453312)(x)) if garbage(x) else True, True]:
    match known(garbage(x)):
        case Inr(no):
            return rewrite(no, Refl())
        case Inl(yes):
            match known(x == child):
                case Inl(same):
                    bad: Eq[True, False] = trans(sym(yes), subst(lambda y: Eq[garbage(y), False], sym(nat_eq_true(x, child, same)), alive))
                    return impossible(bad)
                case Inr(other):
                    return rewrite(yes, rewrite(other, subst(lambda b: Eq[low(word(x)) if b else True, True], yes, lost(x))))


def rescued_lost(garbage: Fn[Nat, Bool], flags: Fn[Nat, Bool], state: State, child: Nat, alive: Eq[garbage(child), False],
                 lost: Lost(garbage, state)) -> Lost(garbage, rescued(flags, state, child)):
    match state, lost:
        case (Sieve(word, left, stack), Both(lows_stay, on_stack)):
            match known(flags(child) and word(child) <= -4611686018427387904):
                case Inr(no):
                    return rewrite(no, lost)
                case Inl(yes):
                    each: Pi[Nat, lambda x: Eq[low(put(word, child, -4611686009837453312)(x)) if garbage(x) else True, True]] = (
                        lambda x: rescued_low(garbage, word, child, alive, lows_stay, x))
                    top: Eq[clear(garbage, [child, *stack]), True] = rewrite(alive, on_stack)
                    return rewrite(yes, Both(each, top))


def looked_lost(garbage: Fn[Nat, Bool], flags: Fn[Nat, Bool], state: State, children: list[Nat], alive: Eq[clear(garbage, children), True],
                lost: Lost(garbage, state)) -> Lost(garbage, looked(flags, state, children)):
    match children:
        case []:
            return lost
        case [child, *rest]:
            here: Eq[garbage(child), False] = not_true(garbage(child), band_left(not garbage(child), clear(garbage, rest), alive))
            return looked_lost(garbage, flags, rescued(flags, state, child), rest, band_right(not garbage(child), clear(garbage, rest), alive),
                               rescued_lost(garbage, flags, state, child, here, lost))


def seeds_live(garbage: Fn[Nat, Bool], word: Fn[Nat, Int], address: Nat, seed: Eq[seeds(word(address)), True],
               lost: Eq[low(word(address)) if garbage(address) else True, True]) -> Eq[garbage(address), False]:
    match known(garbage(address)):
        case Inr(no):
            return no
        case Inl(yes):
            under: Eq[word(address) <= -4611686018427387904, True] = subst(lambda b: Eq[low(word(address)) if b else True, True], yes, lost)
            return absurd(linear(under, band_left(-4611686018427387904 < word(address), word(address) <= -4611686014132420608, seed)))


def slots_live(garbage: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], address: Nat, closed: Closed(garbage, slots), alive: Eq[garbage(address), False]) -> Eq[
        clear(garbage, slots(address)), True]:
    return subst(lambda b: Eq[b or clear(garbage, slots(address)), True], alive, closed(address))


def turned_lost(garbage: Fn[Nat, Bool], flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, turn: Turn, closed: Closed(garbage, slots),
                lost: Lost(garbage, state)) -> Lost(garbage, turned(flags, slots, state, turn)):
    match state, turn, lost:
        case (Sieve(word, left, stack), Item(address), Both(lows_stay, on_stack)):
            match known(seeds(word(address))):
                case Inr(no):
                    return rewrite(no, lost)
                case Inl(yes):
                    alive: Eq[garbage(address), False] = seeds_live(garbage, word, address, yes, lows_stay(address))
                    return rewrite(yes, looked_lost(garbage, flags, state, slots(address), slots_live(garbage, slots, address, closed, alive), lost))
        case (Sieve(word, left, [address, *rest]), Top(), Both(lows_stay, on_stack)):
            alive: Eq[garbage(address), False] = not_true(garbage(address), band_left(not garbage(address), clear(garbage, rest), on_stack))
            others: Eq[clear(garbage, rest), True] = band_right(not garbage(address), clear(garbage, rest), on_stack)
            return looked_lost(garbage, flags, Sieve(word, left, rest), slots(address), slots_live(garbage, slots, address, closed, alive),
                               Both(lows_stay, others))
        case (Sieve(_, _, []), Top(), _):
            return lost


def rescue_lost(garbage: Fn[Nat, Bool], flags: Fn[Nat, Bool], slots: Fn[Nat, list[Nat]], state: State, order: list[Turn], closed: Closed(garbage, slots),
                lost: Lost(garbage, state)) -> Lost(garbage, rescue(flags, slots, state, order)):
    match order:
        case []:
            return lost
        case [turn, *rest]:
            return rescue_lost(garbage, flags, slots, turned(flags, slots, state, turn), rest, closed,
                               turned_lost(garbage, flags, slots, state, turn, closed, lost))


def not_below(value: Int, new: Eq[0 <= value, True]) -> Eq[not (value < 0), True]:
    match known(value < 0):
        case Inl(yes):
            return absurd(linear(yes, new))
        case Inr(no):
            return rewrite(no, Refl())


def gathers(flags: Fn[Nat, Bool], references: Fn[Nat, Int], addresses: list[Nat], word: Fn[Nat, Int], x: Nat, named: Eq[member(x, addresses), True],
            young: Eq[flags(x), True], new: Eq[0 <= word(x), True]) -> Eq[
        gathered(flags, references, addresses, word)(x), outside(references(x))]:
    """An object that the log names is in the view, with all its references."""
    match addresses:
        case []:
            return impossible(named)
        case [address, *rest]:
            after: Fn[Nat, Int] = put(word, address, outside(references(address)))
            match known(x == address):
                case Inl(yes):
                    same: Eq[x, address] = nat_eq_true(x, address, yes)
                    joins: Eq[takes(word, flags, address), True] = subst(lambda y: Eq[takes(word, flags, y), True], same, both(
                        young, not_below(word(x), new)))
                    here: Eq[after(x), outside(references(x))] = rewrite(yes, subst(
                        lambda y: Eq[outside(references(y)), outside(references(x))], same, Refl()))
                    stays: Eq[gathered(flags, references, rest, after)(x), after(x)] = settled(
                        flags, references, rest, after, x, rewrite(here, negative_outside(references(x))))
                    return rewrite(joins, trans(stays, here))
                case Inr(no):
                    later: Eq[member(x, rest), True] = subst(lambda b: Eq[b or member(x, rest), True], no, named)
                    match known(takes(word, flags, address)):
                        case Inl(joined_too):
                            return rewrite(joined_too, gathers(flags, references, rest, after, x, later, young, rewrite(no, new)))
                        case Inr(left_out):
                            return rewrite(left_out, gathers(flags, references, rest, word, x, later, young, new))


def lows_has(objects: list[Nat], word: Fn[Nat, Int], x: Nat, there: Eq[member(x, objects), True], under: Eq[low(word(x)), True]) -> Eq[
        1 <= lows(objects, word), True]:
    match objects:
        case []:
            return impossible(there)
        case [y, *rest]:
            match known(x == y):
                case Inl(yes):
                    first: Eq[one(low(word(y))), 1] = subst(lambda z: Eq[one(low(word(z))), 1], nat_eq_true(x, y, yes), low_true(word(x), under))
                    return linear(first, some(rest, word))
                case Inr(no):
                    return linear(lows_has(rest, word, x, subst(lambda b: Eq[b or member(x, rest), True], no, there), under), not_negative(low(word(y))))


def picked(objects: list[Nat], word: Fn[Nat, Int], x: Nat, there: Eq[member(x, objects), True], under: Eq[low(word(x)), True]) -> Eq[
        member(x, [address for address in objects if low(word(address))]), True]:
    match objects:
        case []:
            return impossible(there)
        case [y, *rest]:
            match known(x == y):
                case Inl(yes):
                    also: Eq[low(word(y)), True] = subst(lambda z: Eq[low(word(z)), True], nat_eq_true(x, y, yes), under)
                    return rewrite(also, rewrite(yes, Refl()))
                case Inr(no):
                    later: Eq[member(x, [address for address in rest if low(word(address))]), True] = picked(
                        rest, word, x, subst(lambda b: Eq[b or member(x, rest), True], no, there), under)
                    match known(low(word(y))):
                        case Inl(taken):
                            return rewrite(taken, rewrite(no, later))
                        case Inr(left_out):
                            return rewrite(left_out, later)


def unreachable(flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat], view: list[Nat], x: Nat) -> Bool:
    """The log names the object, it lives and is young, and objects of the view hold every reference to it."""
    return (member(x, addresses) and flags(x)) and ((0 < references(x) and references(x) <= 4294967296) and references(x) <= inner(x, slots, view))


def nothing_outside(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat], sizes: Sizes(size),
                    x: Nat, lost: Eq[unreachable(flags, references, slots, addresses, items(flags, references, addresses, size), x), True]) -> Eq[
        low(word_of(subtracted(flags, slots, items(flags, references, addresses, size), Sieve(gathered(flags, references, addresses, size), 0, [])))(x)), True]:
    view: list[Nat] = items(flags, references, addresses, size)
    named: Bool = member(x, addresses) and flags(x)
    counted: Bool = 0 < references(x) and references(x) <= 4294967296
    first: Eq[named, True] = band_left(named, counted and references(x) <= inner(x, slots, view), lost)
    second: Eq[counted and references(x) <= inner(x, slots, view), True] = band_right(named, counted and references(x) <= inner(x, slots, view), lost)
    few: Eq[counted, True] = band_left(counted, references(x) <= inner(x, slots, view), second)
    young: Eq[flags(x), True] = band_right(member(x, addresses), flags(x), first)
    start: Eq[gathered(flags, references, addresses, size)(x), outside(references(x))] = gathers(
        flags, references, addresses, size, x, band_left(member(x, addresses), flags(x), first), young, sizes(x))
    exactly: Eq[outside(references(x)), -4611686018427387904 + references(x)] = rewrite(few, Refl())
    left: Eq[word_of(subtracted(flags, slots, view, Sieve(gathered(flags, references, addresses, size), 0, [])))(x) + inner(x, slots, view)
             == gathered(flags, references, addresses, size)(x), True] = subtracted_word(
        flags, slots, view, Sieve(gathered(flags, references, addresses, size), 0, []), x, young, rewrite(start, negative_outside(references(x))))
    return linear(left, start, exactly, band_right(counted, references(x) <= inner(x, slots, view), second))


def garbage_low(garbage: Fn[Nat, Bool], size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat],
                sizes: Sizes(size), its: Pi[Nat, lambda x: Eq[unreachable(flags, references, slots, addresses, items(flags, references, addresses, size), x)
                                                              if garbage(x) else True, True]], x: Nat) -> Eq[
        low(word_of(subtracted(flags, slots, items(flags, references, addresses, size), Sieve(gathered(flags, references, addresses, size), 0, [])))(x))
        if garbage(x) else True, True]:
    match known(garbage(x)):
        case Inr(no):
            return rewrite(no, Refl())
        case Inl(yes):
            return rewrite(yes, nothing_outside(size, flags, references, slots, addresses, sizes, x, subst(
                lambda b: Eq[unreachable(flags, references, slots, addresses, items(flags, references, addresses, size), x) if b else True, True], yes, its(x))))


def given_a_node(size: Fn[Nat, Int], view: list[Nat], state: State, x: Nat, sizes: Sizes(size), right: Right(size, view, state),
                 under: Eq[low(word_of(state)(x)), True]) -> Eq[member(x, unsaved(view, state)), True]:
    match state, right:
        case (Sieve(word, left, stack), Both(good, Both(count, _))):
            there: Eq[member(x, view), True] = its_own(size, lambda y: member(y, view), word, good, x, linear(under), sizes(x))
            match known(left == 0):
                case Inl(none):
                    return absurd(linear(none, count, lows_has(view, word, x, there, under)))
                case Inr(more):
                    return rewrite(more, picked(view, word, x, there, under))


def starts_empty(size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]], addresses: list[Nat],
                 sizes: Sizes(size)) -> Eq[
        stack_of(subtracted(flags, slots, items(flags, references, addresses, size), Sieve(gathered(flags, references, addresses, size), 0, []))), []]:
    view: list[Nat] = items(flags, references, addresses, size)
    match subtracted_before(size, view, flags, slots, view, Sieve(gathered(flags, references, addresses, size), 0, []), sizes,
                            each_once(flags, references, addresses, size), beginning(size, flags, references, addresses, sizes)):
        case Both(_, Both(_, empty)):
            return empty


def no_garbage_is_missed(garbage: Fn[Nat, Bool], size: Fn[Nat, Int], flags: Fn[Nat, Bool], references: Fn[Nat, Int], slots: Fn[Nat, list[Nat]],
                         addresses: list[Nat], order: list[Turn], sizes: Sizes(size), closed: Closed(garbage, slots),
                         its: Pi[Nat, lambda x: Eq[unreachable(flags, references, slots, addresses, items(flags, references, addresses, size), x)
                                                   if garbage(x) else True, True]], x: Nat, dead: Eq[garbage(x), True]) -> Eq[
        member(x, unsaved(items(flags, references, addresses, size), sieved(size, flags, references, slots, addresses, order))), True]:
    """Every object of a set that only itself refers to gets a node, whatever was looked into and wherever that stopped."""
    view: list[Nat] = items(flags, references, addresses, size)
    start: State = subtracted(flags, slots, view, Sieve(gathered(flags, references, addresses, size), 0, []))
    right: Right(size, view, start) = subtracted_right(size, flags, references, slots, addresses, sizes)
    empty: Eq[clear(garbage, stack_of(start)), True] = subst(lambda s: Eq[clear(garbage, s), True], sym(starts_empty(
        size, flags, references, slots, addresses, sizes)), Refl())
    first: Lost(garbage, start) = Both(lambda y: garbage_low(garbage, size, flags, references, slots, addresses, sizes, its, y), empty)
    match rescue_lost(garbage, flags, slots, start, order, closed, first):
        case Both(lows_stay, _):
            state: State = sieved(size, flags, references, slots, addresses, order)
            under: Eq[low(word_of(state)(x)), True] = subst(lambda b: Eq[low(word_of(state)(x)) if b else True, True], dead, lows_stay(x))
            return given_a_node(size, view, state, x, sizes, sieved_right(size, flags, references, slots, addresses, order, sizes), under)
