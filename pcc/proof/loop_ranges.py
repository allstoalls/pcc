"""A loop over integers that is shown to stay in i64 runs the same on machine words.

codegen/typed_int_bounded_proof.py reads a function with one counted loop, and
asks from the constants of its calls which numbers every expression can be.
Where all of them are i64, the function runs on machine words without a check.
``accepted`` is that question, and ``same_result`` the theorem: what it accepts
gives on machine words what it gives on Python's integers, turn by turn, for
every number of turns and all values that the constants allow.

One function computes both (``value``, ``grown``, ``turn``), with a function
``fix`` that says what is kept of each result: the whole number for Python, and
``machine`` (integer_order.py) for the word. The sum that a turn adds may leave
the word on its way, ``total + big - big``; a word that has wrapped twice is
right again (``grown_same``).
"""

from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both, nat_eq_refl, nat_eq_true
from pcc.proof.integer import as_nat, int_eq_true, int_mul_comm, pos
from pcc.proof.integer_order import (
    between, distributes, floor, floors_grow, grows, highest, least, least_left, lowest, machine, most, most_left, most_right, not_negative, nothing_times,
    one_times, rest, rest_below, times_same, word_adds, word_keeps,
)
from pcc.proof.lists import append, length
from pcc.proof.loops import known
from pcc.proof.prelude import And, Both, Eq, Inl, Inr, Refl, absurd, cong, subst, sym, trans
from pcc.proof.runtime import Bool, Data, Fn, Int, Nat, Pi, Type, impossible, linear, nonneg, rewrite, suc


# -- the function -------------------------------------------------------------------------

class Expr(Data):
    """An expression over names. A call of a helper ``def f(a, b): return body`` is
    ``Given(a, first, Given(b, second, Body(body)))``: its arguments get the names of the
    parameters, and the body sees no other name."""


@dataclass(frozen=True)
class Number(Expr):
    number: Int


@dataclass(frozen=True)
class Read(Expr):
    name: Nat


@dataclass(frozen=True)
class Compared(Expr):
    how: Nat
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Sum(Expr):
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Less(Expr):
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Product(Expr):
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Rest(Expr):
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Quotient(Expr):
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Given(Expr):
    name: Nat
    argument: Expr
    call: Expr


@dataclass(frozen=True)
class Body(Expr):
    body: Expr


class Grown(Data):
    """What a turn makes of the total: a sum of the total and of other terms."""


@dataclass(frozen=True)
class Total(Grown):
    pass


@dataclass(frozen=True)
class Term(Grown):
    term: Expr


@dataclass(frozen=True)
class Plus(Grown):
    left: Grown
    right: Grown


class Value(Data):
    """What a name holds."""


@dataclass(frozen=True)
class Whole(Value):
    number: Int


@dataclass(frozen=True)
class Many(Value):
    numbers: list[Int]


class Code(Data):
    """Assignments, one loop, and ``return total``."""


@dataclass(frozen=True)
class Assign(Code):
    name: Nat
    value: Expr
    then: Code


@dataclass(frozen=True)
class While(Code):
    """``while counter < bound:`` with ``counter = counter + 1`` before or after the total's assignment."""
    counter: Nat
    bound: Nat
    total: Nat
    grown: Grown
    first: Bool


@dataclass(frozen=True)
class For(Code):
    """``for item in source:``"""
    source: Nat
    item: Nat
    total: Nat
    grown: Grown


# -- what it computes ------------------------------------------------------------------------

def number(v: Value) -> Int:
    """A list is no number. ``accepted`` refuses an expression that reads one."""
    match v:
        case Whole(n):
            return n
        case Many(_):
            return nonneg(0)


def chosen_value(here: Bool, v: Value, old: Value) -> Value:
    match here:
        case True:
            return v
        case False:
            return old


def put(name: Nat, v: Value, store: Fn[Nat, Value]) -> Fn[Nat, Value]:
    return lambda other: chosen_value(other == name, v, store(other))


def nowhere(name: Nat) -> Value:
    return Many([])


def one(yes: Bool) -> Int:
    match yes:
        case True:
            return nonneg(1)
        case False:
            return nonneg(0)


def rest_by(x: Int, y: Int) -> Int:
    """``x % y``. Python raises for 0, and ``accepted`` takes a divisor above 0 only."""
    match y:
        case nonneg(c):
            return rest(x, c)
        case _:
            return nonneg(0)


def floor_by(x: Int, y: Int) -> Int:
    """``x // y``, for the same divisors."""
    match y:
        case nonneg(c):
            return floor(x, c)
        case _:
            return nonneg(0)


def value(fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], e: Expr, store: Fn[Nat, Value], inner: Fn[Nat, Value]) -> Int:
    match e:
        case Number(n):
            return n
        case Read(name):
            return number(store(name))
        case Compared(how, left, right):
            return one(says(how)(value(fix, says, left, store, nowhere))(value(fix, says, right, store, nowhere)))
        case Sum(left, right):
            return fix(value(fix, says, left, store, nowhere) + value(fix, says, right, store, nowhere))
        case Less(left, right):
            return fix(value(fix, says, left, store, nowhere) + -value(fix, says, right, store, nowhere))
        case Product(left, right):
            return fix(value(fix, says, left, store, nowhere) * value(fix, says, right, store, nowhere))
        case Rest(left, right):
            return fix(rest_by(value(fix, says, left, store, nowhere), value(fix, says, right, store, nowhere)))
        case Quotient(left, right):
            return fix(floor_by(value(fix, says, left, store, nowhere), value(fix, says, right, store, nowhere)))
        case Given(name, argument, call):
            return value(fix, says, call, store, put(name, Whole(value(fix, says, argument, store, nowhere)), inner))
        case Body(body):
            return value(fix, says, body, inner, nowhere)


def grown(fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], g: Grown, store: Fn[Nat, Value], total: Nat) -> Int:
    match g:
        case Total():
            return number(store(total))
        case Term(e):
            return value(fix, says, e, store, nowhere)
        case Plus(left, right):
            return fix(grown(fix, says, left, store, total) + grown(fix, says, right, store, total))


def within(name: Nat, x: Int, total: Nat, t: Int, store: Fn[Nat, Value]) -> Fn[Nat, Value]:
    """What the names hold in a turn: the counter or the item was given its value last."""
    return put(name, Whole(x), put(total, Whole(t), store))


class End(Data):
    """Where a run is after some turns."""


@dataclass(frozen=True)
class Returned(End):
    number: Int


@dataclass(frozen=True)
class Running(End):
    counter: Int
    total: Int


def seen(first: Bool, before: Int, after: Int) -> Int:
    """The counter that the total's assignment reads."""
    match first:
        case True:
            return after
        case False:
            return before


def turned(fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], fuel: Nat, counter: Nat, bound: Nat, total: Nat, g: Grown, first: Bool,
           store: Fn[Nat, Value], c: Int, t: Int, goes: Bool) -> End:
    match goes:
        case False:
            return Returned(t)
        case True:
            return turns(fix, says, fuel, counter, bound, total, g, first, store, fix(c + 1),
                         grown(fix, says, g, within(counter, seen(first, c, fix(c + 1)), total, t, store), total))


def turns(fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], fuel: Nat, counter: Nat, bound: Nat, total: Nat, g: Grown, first: Bool,
          store: Fn[Nat, Value], c: Int, t: Int) -> End:
    """The while loop for at most ``fuel`` turns, where ``counter`` is ``c`` and ``total`` is ``t``."""
    match fuel:
        case 0:
            return Running(c, t)
        case _:
            return turned(fix, says, fuel - 1, counter, bound, total, g, first, store, c, t,
                          c < number(within(counter, c, total, t, store)(bound)))


def each(fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], items: list[Int], item: Nat, total: Nat, g: Grown, store: Fn[Nat, Value], t: Int) -> End:
    match items:
        case []:
            return Returned(t)
        case [x, *more]:
            return each(fix, says, more, item, total, g, store, grown(fix, says, g, within(item, x, total, t, store), total))


def numbers(v: Value) -> list[Int]:
    """A number is no list. ``accepted`` refuses a loop over one."""
    match v:
        case Whole(_):
            return []
        case Many(items):
            return items


def assigned(e: Expr, store: Fn[Nat, Value], n: Int) -> Value:
    """``a = b`` gives ``a`` what ``b`` holds, also a list. Any other expression is a number."""
    match e:
        case Read(name):
            return store(name)
        case _:
            return Whole(n)


def result(fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], fuel: Nat, code: Code, store: Fn[Nat, Value]) -> End:
    match code:
        case Assign(name, e, then):
            return result(fix, says, fuel, then, put(name, assigned(e, store, value(fix, says, e, store, nowhere)), store))
        case While(counter, bound, total, g, first):
            return turns(fix, says, fuel, counter, bound, total, g, first, store, number(store(counter)), number(store(total)))
        case For(source, item, total, g):
            return each(fix, says, numbers(store(source)), item, total, g, store, number(store(total)))


# -- what the compiler asks --------------------------------------------------------------------

class Kept(Data):
    """The numbers that an expression can be, or ``None``."""


@dataclass(frozen=True)
class Unknown(Kept):
    pass


@dataclass(frozen=True)
class From(Kept):
    low: Int
    high: Int


class Listed(Data):
    """The numbers in a list and how many they are, or ``None``."""


@dataclass(frozen=True)
class NoList(Listed):
    pass


@dataclass(frozen=True)
class Items(Listed):
    low: Int
    high: Int
    count: Nat


def kept_if(fine: Bool, low: Int, high: Int) -> Kept:
    match fine:
        case True:
            return From(low, high)
        case False:
            return Unknown()


def checked(half: Nat, low: Int, high: Int) -> Kept:
    return kept_if(low <= high and (-nonneg(half) <= low and high < nonneg(half)), low, high)


def chosen_range(here: Bool, v: Kept, old: Kept) -> Kept:
    match here:
        case True:
            return v
        case False:
            return old


def note(name: Nat, v: Kept, ranges: Fn[Nat, Kept]) -> Fn[Nat, Kept]:
    return lambda other: chosen_range(other == name, v, ranges(other))


def unknown(name: Nat) -> Kept:
    return Unknown()


def for_sum(half: Nat, x: Kept, y: Kept) -> Kept:
    match x, y:
        case From(a, b), From(c, d):
            return checked(half, a + c, b + d)
        case _, _:
            return Unknown()


def for_less(half: Nat, x: Kept, y: Kept) -> Kept:
    match x, y:
        case From(a, b), From(c, d):
            return checked(half, a + -d, b + -c)
        case _, _:
            return Unknown()


def for_product(half: Nat, x: Kept, y: Kept) -> Kept:
    match x, y:
        case From(a, b), From(c, d):
            return checked(half, lowest(a, b, c, d), highest(a, b, c, d))
        case _, _:
            return Unknown()


def for_compared(x: Kept, y: Kept) -> Kept:
    match x, y:
        case From(_, _), From(_, _):
            return From(nonneg(0), nonneg(1))
        case _, _:
            return Unknown()


def kept_when(yes: Bool, x: Kept) -> Kept:
    match yes:
        case True:
            return x
        case False:
            return Unknown()


def for_rest(half: Nat, x: Kept, y: Kept) -> Kept:
    match x, y:
        case From(_, _), From(c, d):
            return kept_when(c == d and nonneg(0) < c, checked(half, nonneg(0), c + -nonneg(1)))
        case _, _:
            return Unknown()


def for_quotient(half: Nat, x: Kept, y: Kept) -> Kept:
    match x, y:
        case From(a, b), From(c, d):
            return kept_when(c == d and nonneg(0) < c, checked(half, floor_by(a, c), floor_by(b, c)))
        case _, _:
            return Unknown()


def given_kept(argument: Kept, call: Kept) -> Kept:
    match argument:
        case Unknown():
            return Unknown()
        case From(_, _):
            return call


def interval(half: Nat, e: Expr, ranges: Fn[Nat, Kept], inner: Fn[Nat, Kept]) -> Kept:
    match e:
        case Number(n):
            return checked(half, n, n)
        case Read(name):
            return ranges(name)
        case Compared(_, left, right):
            return for_compared(interval(half, left, ranges, unknown), interval(half, right, ranges, unknown))
        case Sum(left, right):
            return for_sum(half, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown))
        case Less(left, right):
            return for_less(half, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown))
        case Product(left, right):
            return for_product(half, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown))
        case Rest(left, right):
            return for_rest(half, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown))
        case Quotient(left, right):
            return for_quotient(half, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown))
        case Given(name, argument, call):
            return given_kept(interval(half, argument, ranges, unknown),
                              interval(half, call, ranges, note(name, interval(half, argument, ranges, unknown), inner)))
        case Body(body):
            return interval(half, body, inner, unknown)


def named(k: Kept) -> Bool:
    match k:
        case Unknown():
            return False
        case From(_, _):
            return True


def terms(g: Grown) -> list[Expr]:
    match g:
        case Total():
            return []
        case Term(e):
            return [e]
        case Plus(left, right):
            return append(terms(left), terms(right))


def totals(g: Grown) -> Nat:
    """How often a sum names the total."""
    match g:
        case Total():
            return 1
        case Term(_):
            return 0
        case Plus(left, right):
            return totals(left) + totals(right)


def added(half: Nat, es: list[Expr], ranges: Fn[Nat, Kept], sofar: Kept) -> Kept:
    match es:
        case []:
            return sofar
        case [e, *more]:
            return added(half, more, ranges, for_sum(half, sofar, interval(half, e, ranges, unknown)))


def stays(half: Nat, initial: Kept, delta: Kept, many: Int) -> Bool:
    """Whether the total is an i64 after ``many`` turns that each add a number of ``delta``."""
    match initial, delta:
        case From(a, b), From(c, d):
            return named(checked(half, a + least(c * many, d * many), b + most(c * many, d * many)))
        case _, _:
            return False


def in_turn(name: Nat, k: Kept, total: Nat, ranges: Fn[Nat, Kept]) -> Fn[Nat, Kept]:
    """The intervals while a turn is read: the total has none, since it changes every turn."""
    return note(total, Unknown(), note(name, k, ranges))


def grows_safely(half: Nat, g: Grown, name: Nat, k: Kept, total: Nat, ranges: Fn[Nat, Kept], many: Int) -> Bool:
    return not (total == name) and (totals(g) == 1 and (
        named(k) and stays(half, ranges(total), added(half, terms(g), in_turn(name, k, total, ranges), From(nonneg(0), nonneg(0))), many)))


def counted(half: Nat, first: Bool, start: Int, top: Int) -> Kept:
    """What the total's assignment reads in the counter."""
    match first:
        case True:
            return checked(half, start + 1, most(start + 1, top))
        case False:
            return From(start, most(start, top + -nonneg(1)))


def counts_safely(half: Nat, c: Kept, b: Kept, counter: Nat, total: Nat, g: Grown, first: Bool, ranges: Fn[Nat, Kept]) -> Bool:
    match c, b:
        case From(start, last), From(_, top):
            return start == last and grows_safely(half, g, counter, counted(half, first, start, top), total, ranges, most(nonneg(0), top + -start))
        case _, _:
            return False


def walks_safely(half: Nat, source: Listed, item: Nat, total: Nat, g: Grown, ranges: Fn[Nat, Kept]) -> Bool:
    match source:
        case Items(low, high, count):
            return grows_safely(half, g, item, From(low, high), total, ranges, nonneg(count))
        case NoList():
            return False


def is_list(source: Listed) -> Bool:
    match source:
        case Items(_, _, _):
            return True
        case NoList():
            return False


def accepted(half: Nat, code: Code, ranges: Fn[Nat, Kept], lists: Fn[Nat, Listed]) -> Bool:
    """Whether the function runs on machine words."""
    match code:
        case Assign(name, e, then):
            return not is_list(lists(name)) and (
                named(interval(half, e, ranges, unknown)) and accepted(half, then, note(name, interval(half, e, ranges, unknown), ranges), lists))
        case While(counter, bound, total, g, first):
            return not (bound == total) and (not (bound == counter) and counts_safely(
                half, ranges(counter), ranges(bound), counter, total, g, first, ranges))
        case For(source, item, total, g):
            return walks_safely(half, lists(source), item, total, g, ranges)


# -- what it answers is true --------------------------------------------------------------------

def same(x: Int) -> Int:
    """Python keeps the whole number."""
    return x


class Word[fix: Fn[Int, Int], half: Nat](Data):
    """What the theorems ask of the machine. ``word`` shows it for ``machine``."""


@dataclass(frozen=True)
class AWord[fix: Fn[Int, Int], half: Nat](Word[fix, half]):
    keeps: Pi[Int, lambda x: Fn[Eq[-nonneg(half) <= x, True], Eq[x < nonneg(half), True], Eq[fix(x), x]]]
    adds: Pi[Int, lambda x: Pi[Int, lambda y: Eq[fix(fix(x) + fix(y)), fix(x + y)]]]
    some: Eq[2 <= half, True]


class Told[half: Nat, kept: Kept, raw: Int, exact: Int](Data):
    """Where an interval is known, the word is the number, in the interval, and the interval in the word."""


@dataclass(frozen=True)
class Silent[half: Nat, raw: Int, exact: Int](Told[half, Unknown(), raw, exact]):
    pass


@dataclass(frozen=True)
class Fine[half: Nat, low: Int, high: Int, x: Int](Told[half, From(low, high), x, x]):
    first: Eq[-nonneg(half) <= low, True]
    after: Eq[low <= x, True]
    before: Eq[x <= high, True]
    last: Eq[high < nonneg(half), True]


def Fits(half: Nat, ranges: Fn[Nat, Kept], store: Fn[Nat, Value]) -> Type:
    return Pi[Nat, lambda n: Told[half, ranges(n), number(store(n)), number(store(n))]]


def checked_told(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], low: Int, high: Int, x: Int, after: Eq[low <= x, True], before: Eq[x <= high, True]) -> Told[
    half, checked(half, low, high), fix(x), x,
]:
    fine: Bool = low <= high and (-nonneg(half) <= low and high < nonneg(half))
    match known(fine):
        case Inr(e):
            return rewrite(e, Silent())
        case Inl(e):
            bounds = band_right(low <= high, -nonneg(half) <= low and high < nonneg(half), e)
            first = band_left(-nonneg(half) <= low, high < nonneg(half), bounds)
            last = band_right(-nonneg(half) <= low, high < nonneg(half), bounds)
            return rewrite(e, rewrite(w.keeps(x)(linear(first, after))(linear(last, before)), Fine(first, after, before, last)))


def sum_told(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], k: Kept, m: Kept, a: Int, b: Int, c: Int, d: Int, x: Told[half, k, a, b], y: Told[half, m, c, d]) -> Told[
    half, for_sum(half, k, m), fix(a + c), b + d,
]:
    match k, m:
        case From(x_low, x_high), From(y_low, y_high):
            match x, y:
                case Fine(x_first, x_after, x_before, x_last), Fine(y_first, y_after, y_before, y_last):
                    return checked_told(half, fix, w, x_low + y_low, x_high + y_high, b + d, linear(x_after, y_after), linear(x_before, y_before))
        case Unknown(), _:
            return Silent()
        case From(_, _), Unknown():
            return Silent()


def less_told(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], k: Kept, m: Kept, a: Int, b: Int, c: Int, d: Int, x: Told[half, k, a, b], y: Told[half, m, c, d]) -> Told[
    half, for_less(half, k, m), fix(a + -c), b + -d,
]:
    match k, m:
        case From(x_low, x_high), From(y_low, y_high):
            match x, y:
                case Fine(x_first, x_after, x_before, x_last), Fine(y_first, y_after, y_before, y_last):
                    return checked_told(half, fix, w, x_low + -y_high, x_high + -y_low, b + -d, linear(x_after, y_before), linear(x_before, y_after))
        case Unknown(), _:
            return Silent()
        case From(_, _), Unknown():
            return Silent()


def product_told(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], k: Kept, m: Kept, a: Int, b: Int, c: Int, d: Int, x: Told[half, k, a, b], y: Told[half, m, c, d]) -> Told[
    half, for_product(half, k, m), fix(a * c), b * d,
]:
    match k, m:
        case From(x_low, x_high), From(y_low, y_high):
            match x, y:
                case Fine(x_first, x_after, x_before, x_last), Fine(y_first, y_after, y_before, y_last):
                    both = between(x_low, b, x_high, y_low, d, y_high, Both(x_after, x_before), Both(y_after, y_before))
                    return checked_told(half, fix, w, lowest(x_low, x_high, y_low, y_high), highest(x_low, x_high, y_low, y_high), b * d, both.left, both.right)
        case Unknown(), _:
            return Silent()
        case From(_, _), Unknown():
            return Silent()


def rest_between(x: Int, y: Int, up: Eq[nonneg(0) < y, True]) -> And[Eq[nonneg(0) <= rest_by(x, y), True], Eq[rest_by(x, y) < y, True]]:
    match y:
        case nonneg(c):
            return rest_below(x, c, linear(up))
        case _:
            return impossible(up)


def floors_by(x: Int, z: Int, y: Int, up: Eq[nonneg(0) < y, True], less: Eq[x <= z, True]) -> Eq[floor_by(x, y) <= floor_by(z, y), True]:
    match y:
        case nonneg(c):
            return floors_grow(x, z, c, linear(up), less)
        case _:
            return impossible(up)


def floor_near(x: Int, y: Int, z: Int, e: Eq[y, z]) -> Eq[floor_by(x, y), floor_by(x, z)]:
    return cong(lambda divisor: floor_by(x, divisor), e)


def rest_told(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], k: Kept, m: Kept, a: Int, b: Int, c: Int, d: Int, x: Told[half, k, a, b], y: Told[half, m, c, d]) -> Told[
    half, for_rest(half, k, m), fix(rest_by(a, c)), rest_by(b, d),
]:
    match k, m:
        case From(x_low, x_high), From(y_low, y_high):
            match x, y:
                case Fine(x_first, x_after, x_before, x_last), Fine(y_first, y_after, y_before, y_last):
                    fine: Bool = y_low == y_high and nonneg(0) < y_low
                    match known(fine):
                        case Inr(e):
                            return rewrite(e, Silent())
                        case Inl(e):
                            up = band_right(y_low == y_high, nonneg(0) < y_low, e)
                            point = int_eq_true(y_low, y_high, band_left(y_low == y_high, nonneg(0) < y_low, e))
                            there = rest_between(b, d, linear(up, y_after))
                            return rewrite(e, checked_told(half, fix, w, nonneg(0), y_low + -nonneg(1), rest_by(b, d), there.left, linear(there.right, point, y_before)))
        case Unknown(), _:
            return Silent()
        case From(_, _), Unknown():
            return Silent()


def quotient_told(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], k: Kept, m: Kept, a: Int, b: Int, c: Int, d: Int, x: Told[half, k, a, b], y: Told[half, m, c, d]) -> Told[
    half, for_quotient(half, k, m), fix(floor_by(a, c)), floor_by(b, d),
]:
    match k, m:
        case From(x_low, x_high), From(y_low, y_high):
            match x, y:
                case Fine(x_first, x_after, x_before, x_last), Fine(y_first, y_after, y_before, y_last):
                    fine: Bool = y_low == y_high and nonneg(0) < y_low
                    match known(fine):
                        case Inr(e):
                            return rewrite(e, Silent())
                        case Inl(e):
                            up = band_right(y_low == y_high, nonneg(0) < y_low, e)
                            point = int_eq_true(y_low, y_high, band_left(y_low == y_high, nonneg(0) < y_low, e))
                            here = floor_near(b, d, y_low, linear(point, y_after, y_before))
                            return rewrite(e, checked_told(half, fix, w, floor_by(x_low, y_low), floor_by(x_high, y_low), floor_by(b, d),
                                linear(here, floors_by(x_low, b, y_low, up, x_after)), linear(here, floors_by(b, x_high, y_low, up, x_before))))
        case Unknown(), _:
            return Silent()
        case From(_, _), Unknown():
            return Silent()


def one_told(half: Nat, some: Eq[2 <= half, True], yes: Bool) -> Told[half, From(nonneg(0), nonneg(1)), one(yes), one(yes)]:
    match yes:
        case True:
            return Fine(linear(), Refl(), Refl(), linear(some))
        case False:
            return Fine(linear(), Refl(), Refl(), linear(some))


def compared_told(half: Nat, says: Fn[Nat, Int, Int, Bool], how: Nat, some: Eq[2 <= half, True], k: Kept, m: Kept, a: Int, b: Int, c: Int, d: Int, x: Told[half, k, a, b], y: Told[half, m, c, d]) -> Told[
    half, for_compared(k, m), one(says(how)(a)(c)), one(says(how)(b)(d)),
]:
    match k, m:
        case From(x_low, x_high), From(y_low, y_high):
            match x, y:
                case Fine(x_first, x_after, x_before, x_last), Fine(y_first, y_after, y_before, y_last):
                    return one_told(half, some, says(how)(b)(d))
        case Unknown(), _:
            return Silent()
        case From(_, _), Unknown():
            return Silent()


def put_at(half: Nat, here: Bool, v: Value, old: Value, k: Kept, other: Kept,
           new: Told[half, k, number(v), number(v)], rest: Told[half, other, number(old), number(old)]) -> Told[
    half, chosen_range(here, k, other), number(chosen_value(here, v, old)), number(chosen_value(here, v, old)),
]:
    match here:
        case True:
            return new
        case False:
            return rest


def put_fits(half: Nat, ranges: Fn[Nat, Kept], store: Fn[Nat, Value], name: Nat, v: Value, k: Kept,
             fits: Fits(half, ranges, store), new: Told[half, k, number(v), number(v)]) -> Fits(half, note(name, k, ranges), put(name, v, store)):
    return lambda n: put_at(half, n == name, v, store(n), k, ranges(n), new, fits(n))


def nothing_fits(half: Nat) -> Fits(half, unknown, nowhere):
    return lambda n: Silent()


def number_told(half: Nat, n: Int) -> Told[half, checked(half, n, n), n, n]:
    fine: Bool = n <= n and (-nonneg(half) <= n and n < nonneg(half))
    match known(fine):
        case Inr(e):
            return rewrite(e, Silent())
        case Inl(e):
            bounds = band_right(n <= n, -nonneg(half) <= n and n < nonneg(half), e)
            return rewrite(e, Fine(band_left(-nonneg(half) <= n, n < nonneg(half), bounds), linear(), linear(),
                                   band_right(-nonneg(half) <= n, n < nonneg(half), bounds)))


def given_told(half: Nat, k: Kept, a: Int, b: Int, told: Told[half, k, a, b], answer: Kept, raw: Fn[Int, Int], exact: Fn[Int, Int],
               then: Pi[Int, lambda x: Fn[Told[half, k, x, x], Told[half, answer, raw(x), exact(x)]]]) -> Told[
    half, given_kept(k, answer), raw(a), exact(b),
]:
    match told:
        case Silent():
            return Silent()
        case Fine(first, after, before, last):
            return then(b)(Fine(first, after, before, last))


def sound(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], e: Expr, ranges: Fn[Nat, Kept], inner: Fn[Nat, Kept],
          store: Fn[Nat, Value], local: Fn[Nat, Value], fits: Fits(half, ranges, store), within_call: Fits(half, inner, local)) -> Told[
    half, interval(half, e, ranges, inner), value(fix, says, e, store, local), value(same, says, e, store, local),
]:
    """Where the compiler knows an interval, the machine has the number that Python has."""
    match e:
        case Number(n):
            return number_told(half, n)
        case Read(name):
            return fits(name)
        case Compared(how, left, right):
            return compared_told(
                half, says, how, w.some, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown),
                value(fix, says, left, store, nowhere), value(same, says, left, store, nowhere),
                value(fix, says, right, store, nowhere), value(same, says, right, store, nowhere),
                sound(half, fix, w, says, left, ranges, unknown, store, nowhere, fits, nothing_fits(half)),
                sound(half, fix, w, says, right, ranges, unknown, store, nowhere, fits, nothing_fits(half)))
        case Sum(left, right):
            return sum_told(
                half, fix, w, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown),
                value(fix, says, left, store, nowhere), value(same, says, left, store, nowhere),
                value(fix, says, right, store, nowhere), value(same, says, right, store, nowhere),
                sound(half, fix, w, says, left, ranges, unknown, store, nowhere, fits, nothing_fits(half)),
                sound(half, fix, w, says, right, ranges, unknown, store, nowhere, fits, nothing_fits(half)))
        case Less(left, right):
            return less_told(
                half, fix, w, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown),
                value(fix, says, left, store, nowhere), value(same, says, left, store, nowhere),
                value(fix, says, right, store, nowhere), value(same, says, right, store, nowhere),
                sound(half, fix, w, says, left, ranges, unknown, store, nowhere, fits, nothing_fits(half)),
                sound(half, fix, w, says, right, ranges, unknown, store, nowhere, fits, nothing_fits(half)))
        case Product(left, right):
            return product_told(
                half, fix, w, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown),
                value(fix, says, left, store, nowhere), value(same, says, left, store, nowhere),
                value(fix, says, right, store, nowhere), value(same, says, right, store, nowhere),
                sound(half, fix, w, says, left, ranges, unknown, store, nowhere, fits, nothing_fits(half)),
                sound(half, fix, w, says, right, ranges, unknown, store, nowhere, fits, nothing_fits(half)))
        case Rest(left, right):
            return rest_told(
                half, fix, w, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown),
                value(fix, says, left, store, nowhere), value(same, says, left, store, nowhere),
                value(fix, says, right, store, nowhere), value(same, says, right, store, nowhere),
                sound(half, fix, w, says, left, ranges, unknown, store, nowhere, fits, nothing_fits(half)),
                sound(half, fix, w, says, right, ranges, unknown, store, nowhere, fits, nothing_fits(half)))
        case Quotient(left, right):
            return quotient_told(
                half, fix, w, interval(half, left, ranges, unknown), interval(half, right, ranges, unknown),
                value(fix, says, left, store, nowhere), value(same, says, left, store, nowhere),
                value(fix, says, right, store, nowhere), value(same, says, right, store, nowhere),
                sound(half, fix, w, says, left, ranges, unknown, store, nowhere, fits, nothing_fits(half)),
                sound(half, fix, w, says, right, ranges, unknown, store, nowhere, fits, nothing_fits(half)))
        case Given(name, argument, call):
            k = interval(half, argument, ranges, unknown)
            return given_told(
                half, k, value(fix, says, argument, store, nowhere), value(same, says, argument, store, nowhere),
                sound(half, fix, w, says, argument, ranges, unknown, store, nowhere, fits, nothing_fits(half)),
                interval(half, call, ranges, note(name, k, inner)),
                lambda x: value(fix, says, call, store, put(name, Whole(x), local)),
                lambda x: value(same, says, call, store, put(name, Whole(x), local)),
                lambda x: lambda new: sound(half, fix, w, says, call, ranges, note(name, k, inner), store, put(name, Whole(x), local), fits,
                                            put_fits(half, inner, local, name, Whole(x), k, within_call, new)))
        case Body(body):
            return sound(half, fix, w, says, body, inner, unknown, local, nowhere, within_call, nothing_fits(half))


# -- a turn -------------------------------------------------------------------------------------------

def same_word(half: Nat, some: Eq[2 <= half, True]) -> Word[same, half]:
    return AWord(lambda x: lambda low: lambda high: Refl(), lambda x: lambda y: Refl(), some)


def gathered(says: Fn[Nat, Int, Int, Bool], es: list[Expr], store: Fn[Nat, Value], sofar: Int) -> Int:
    """The sum of the terms on Python's integers, from the left."""
    match es:
        case []:
            return sofar
        case [e, *more]:
            return gathered(says, more, store, sofar + value(same, says, e, store, nowhere))


def added_told(half: Nat, some: Eq[2 <= half, True], says: Fn[Nat, Int, Int, Bool], es: list[Expr], ranges: Fn[Nat, Kept], store: Fn[Nat, Value],
               fits: Fits(half, ranges, store), k: Kept, x: Int, told: Told[half, k, x, x]) -> Told[
    half, added(half, es, ranges, k), gathered(says, es, store, x), gathered(says, es, store, x),
]:
    match es:
        case []:
            return told
        case [e, *more]:
            here = interval(half, e, ranges, unknown)
            n: Int = value(same, says, e, store, nowhere)
            return added_told(half, some, says, more, ranges, store, fits, for_sum(half, k, here), x + n,
                              sum_told(half, same, same_word(half, some), k, here, x, x, n, n, told,
                                       sound(half, same, same_word(half, some), says, e, ranges, unknown, store, nowhere, fits, nothing_fits(half))))


def all_named(half: Nat, es: list[Expr], ranges: Fn[Nat, Kept]) -> Bool:
    match es:
        case []:
            return True
        case [e, *more]:
            return named(interval(half, e, ranges, unknown)) and all_named(half, more, ranges)


def both_named(half: Nat, k: Kept, m: Kept, yes: Eq[named(for_sum(half, k, m)), True]) -> And[Eq[named(k), True], Eq[named(m), True]]:
    match k, m:
        case From(_, _), From(_, _):
            return Both(Refl(), Refl())
        case Unknown(), _:
            return impossible(yes)
        case From(_, _), Unknown():
            return impossible(yes)


def added_named(half: Nat, es: list[Expr], ranges: Fn[Nat, Kept], k: Kept, yes: Eq[named(added(half, es, ranges, k)), True]) -> And[
    Eq[named(k), True], Eq[all_named(half, es, ranges), True],
]:
    match es:
        case []:
            return Both(yes, Refl())
        case [e, *more]:
            here = interval(half, e, ranges, unknown)
            later = added_named(half, more, ranges, for_sum(half, k, here), yes)
            now = both_named(half, k, here, later.left)
            return Both(now.left, both(now.right, later.right))


def kept_word(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], k: Kept, raw: Int, exact: Int, told: Told[half, k, raw, exact], yes: Eq[named(k), True]) -> And[
    Eq[raw, exact], Eq[fix(exact), exact],
]:
    match told:
        case Silent():
            return impossible(yes)
        case Fine(first, after, before, last):
            return Both(Refl(), w.keeps(exact)(linear(first, after))(linear(last, before)))


def named_append(half: Nat, es: list[Expr], more: list[Expr], ranges: Fn[Nat, Kept], yes: Eq[all_named(half, append(es, more), ranges), True]) -> And[
    Eq[all_named(half, es, ranges), True], Eq[all_named(half, more, ranges), True],
]:
    match es:
        case []:
            return Both(Refl(), yes)
        case [e, *others]:
            here: Bool = named(interval(half, e, ranges, unknown))
            later = named_append(half, others, more, ranges, band_right(here, all_named(half, append(others, more), ranges), yes))
            return Both(both(band_left(here, all_named(half, append(others, more), ranges), yes), later.left), later.right)


def grown_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], g: Grown, ranges: Fn[Nat, Kept], store: Fn[Nat, Value], total: Nat,
               fits: Fits(half, ranges, store), yes: Eq[all_named(half, terms(g), ranges), True], t_fits: Eq[fix(number(store(total))), number(store(total))]) -> Eq[
    grown(fix, says, g, store, total), fix(grown(same, says, g, store, total)),
]:
    """The machine keeps of the sum what it keeps of Python's, even where a part of it does not fit."""
    match g:
        case Total():
            return sym(t_fits)
        case Term(e):
            k = interval(half, e, ranges, unknown)
            told = sound(half, fix, w, says, e, ranges, unknown, store, nowhere, fits, nothing_fits(half))
            word = kept_word(half, fix, w, k, value(fix, says, e, store, nowhere), value(same, says, e, store, nowhere), told, band_left(named(k), True, yes))
            return trans(word.left, sym(word.right))
        case Plus(left, right):
            parts = named_append(half, terms(left), terms(right), ranges, yes)
            one_side = grown_same(half, fix, w, says, left, ranges, store, total, fits, parts.left, t_fits)
            other = grown_same(half, fix, w, says, right, ranges, store, total, fits, parts.right, t_fits)
            return rewrite(one_side, rewrite(other, w.adds(grown(same, says, left, store, total))(grown(same, says, right, store, total))))


def repeated(n: Nat, t: Int) -> Int:
    match n:
        case 0:
            return nonneg(0)
        case _:
            return repeated(n - 1, t) + t


def repeated_sum(n: Nat, m: Nat, t: Int) -> Eq[repeated(n + m, t), repeated(n, t) + repeated(m, t)]:
    match m:
        case 0:
            return linear()
        case _:
            return linear(repeated_sum(n, m - 1, t))


def gathered_from(says: Fn[Nat, Int, Int, Bool], es: list[Expr], store: Fn[Nat, Value], x: Int) -> Eq[
    gathered(says, es, store, x), x + gathered(says, es, store, nonneg(0)),
]:
    match es:
        case []:
            return linear()
        case [e, *more]:
            n: Int = value(same, says, e, store, nowhere)
            return linear(gathered_from(says, more, store, x + n), gathered_from(says, more, store, nonneg(0) + n))


def gathered_append(says: Fn[Nat, Int, Int, Bool], es: list[Expr], more: list[Expr], store: Fn[Nat, Value], x: Int) -> Eq[
    gathered(says, append(es, more), store, x), gathered(says, more, store, gathered(says, es, store, x)),
]:
    match es:
        case []:
            return Refl()
        case [e, *others]:
            return gathered_append(says, others, more, store, x + value(same, says, e, store, nowhere))


def grown_sum(says: Fn[Nat, Int, Int, Bool], g: Grown, store: Fn[Nat, Value], total: Nat) -> Eq[
    grown(same, says, g, store, total), repeated(totals(g), number(store(total))) + gathered(says, terms(g), store, nonneg(0)),
]:
    """Flattening a sum does not change it."""
    match g:
        case Total():
            return linear()
        case Term(e):
            return linear()
        case Plus(left, right):
            first: Int = gathered(says, terms(left), store, nonneg(0))
            return linear(
                grown_sum(says, left, store, total), grown_sum(says, right, store, total),
                repeated_sum(totals(left), totals(right), number(store(total))),
                gathered_append(says, terms(left), terms(right), store, nonneg(0)), gathered_from(says, terms(right), store, first))


class Room[half: Nat, low: Int, high: Int, left: Nat, t: Int](Data):
    """The total is an i64 now and after ``left`` more turns that each add a number from ``low`` to ``high``."""


@dataclass(frozen=True)
class Enough[half: Nat, low: Int, high: Int, left: Nat, t: Int](Room[half, low, high, left, t]):
    above: Eq[-nonneg(half) <= t, True]
    below: Eq[t < nonneg(half), True]
    at_last_above: Eq[-nonneg(half) <= t + low * nonneg(left), True]
    at_last_below: Eq[t + high * nonneg(left) < nonneg(half), True]


def one_more(d: Int, n: Nat) -> Eq[d * nonneg(suc(n)), d * nonneg(n) + d]:
    whole: Eq[nonneg(suc(n)), nonneg(n) + nonneg(1)] = Refl()
    return linear(int_mul_comm(d, nonneg(suc(n))), int_mul_comm(d, nonneg(n)), distributes(nonneg(n), nonneg(1), d), one_times(d),
                  times_same(nonneg(suc(n)), nonneg(n) + nonneg(1), d, whole))


def no_lower(d: Int, n: Nat, t: Int, edge: Int, now: Eq[edge <= t, True], last: Eq[edge <= t + (d * nonneg(n) + d), True]) -> Eq[edge <= t + d, True]:
    """Between now and the last turn the total is not below both."""
    match known(nonneg(0) <= d):
        case Inl(up):
            return linear(now, up)
        case Inr(down):
            return linear(last, grows(d, nonneg(0), nonneg(n), linear(down), linear()), nothing_times(nonneg(n)))


def no_higher(d: Int, n: Nat, t: Int, edge: Int, now: Eq[t < edge, True], last: Eq[t + (d * nonneg(n) + d) < edge, True]) -> Eq[t + d < edge, True]:
    match known(nonneg(0) <= d):
        case Inl(up):
            return linear(last, not_negative(d, nonneg(n), up, linear()))
        case Inr(down):
            return linear(now, down)


def after_turn(half: Nat, low: Int, high: Int, n: Nat, t: Int, d: Int, room: Room[half, low, high, suc(n), t],
               above: Eq[low <= d, True], below: Eq[d <= high, True]) -> Room[half, low, high, n, t + d]:
    match room:
        case Enough(now_above, now_below, last_above, last_below):
            lowest_last: Eq[-nonneg(half) <= t + (low * nonneg(n) + low), True] = linear(last_above, one_more(low, n))
            highest_last: Eq[t + (high * nonneg(n) + high) < nonneg(half), True] = linear(last_below, one_more(high, n))
            return Enough(linear(no_lower(low, n, t, -nonneg(half), now_above, lowest_last), above),
                          linear(no_higher(high, n, t, nonneg(half), now_below, highest_last), below),
                          linear(lowest_last, above), linear(highest_last, below))


# -- the names in a turn --------------------------------------------------------------------------------

def no(b: Bool, e: Eq[not b, True]) -> Eq[b, False]:
    match b:
        case True:
            return impossible(e)
        case False:
            return Refl()


def turn_at(half: Nat, is_total: Bool, is_name: Bool, x: Int, t: Int, old: Value, k: Kept, other: Kept,
            new: Told[half, k, x, x], rest: Told[half, other, number(old), number(old)]) -> Told[
    half, chosen_range(is_total, Unknown(), chosen_range(is_name, k, other)),
    number(chosen_value(is_name, Whole(x), chosen_value(is_total, Whole(t), old))),
    number(chosen_value(is_name, Whole(x), chosen_value(is_total, Whole(t), old))),
]:
    match is_total, is_name:
        case True, _:
            return Silent()
        case False, True:
            return new
        case False, False:
            return rest


def turn_fits(half: Nat, ranges: Fn[Nat, Kept], store: Fn[Nat, Value], name: Nat, k: Kept, x: Int, total: Nat, t: Int,
              fits: Fits(half, ranges, store), new: Told[half, k, x, x]) -> Fits(half, in_turn(name, k, total, ranges), within(name, x, total, t, store)):
    return lambda n: turn_at(half, n == total, n == name, x, t, store(n), k, ranges(n), new, fits(n))


def the_total(name: Nat, x: Int, total: Nat, t: Int, store: Fn[Nat, Value], other: Eq[total == name, False]) -> Eq[number(within(name, x, total, t, store)(total)), t]:
    return rewrite(other, rewrite(nat_eq_refl(total), Refl()))


def the_bound(name: Nat, x: Int, total: Nat, t: Int, store: Fn[Nat, Value], bound: Nat, no_total: Eq[bound == total, False], no_name: Eq[bound == name, False]) -> Eq[
    within(name, x, total, t, store)(bound), store(bound),
]:
    return rewrite(no_name, rewrite(no_total, Refl()))


class Turned[half: Nat, low: Int, high: Int, left: Nat, raw: Int, exact: Int](Data):
    """After a turn the machine has the total that Python has, with room for the turns to come."""


@dataclass(frozen=True)
class Same[half: Nat, low: Int, high: Int, left: Nat, t: Int](Turned[half, low, high, left, t, t]):
    room: Room[half, low, high, left, t]


def turned_to(half: Nat, low: Int, high: Int, left: Nat, raw: Int, exact: Int, room: Room[half, low, high, left, exact], e: Eq[raw, exact]) -> Turned[
    half, low, high, left, raw, exact,
]:
    match e:
        case Refl():
            return Same(room)


def turn_done(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], g: Grown, now: Fn[Nat, Value], total: Nat, t: Int, low: Int, high: Int, n: Nat,
              here: Fn[Nat, Kept], inside: Fits(half, here, now), all_known: Eq[all_named(half, terms(g), here), True],
              told: Told[half, From(low, high), gathered(says, terms(g), now, nonneg(0)), gathered(says, terms(g), now, nonneg(0))],
              once: Eq[totals(g) == 1, True], is_t: Eq[number(now(total)), t], room: Room[half, low, high, suc(n), t]) -> Turned[
    half, low, high, n, grown(fix, says, g, now, total), grown(same, says, g, now, total),
]:
    d: Int = gathered(says, terms(g), now, nonneg(0))
    before: Int = number(now(total))
    exact: Int = grown(same, says, g, now, total)
    one_total: Eq[repeated(totals(g), before), before] = rewrite(nat_eq_true(totals(g), 1, once), linear())
    whole: Eq[exact, t + d] = linear(grown_sum(says, g, now, total), one_total, is_t)
    match room, told:
        case Enough(now_above, now_below, _, _), Fine(_, after, until, _):
            next: Room[half, low, high, n, exact] = subst(lambda y: Room[half, low, high, n, y], sym(whole), after_turn(half, low, high, n, t, d, room, after, until))
            t_fits: Eq[fix(before), before] = subst(lambda y: Eq[fix(y), y], sym(is_t), w.keeps(t)(now_above)(now_below))
            match next:
                case Enough(above, below, _, _):
                    return turned_to(half, low, high, n, grown(fix, says, g, now, total), exact, next,
                                     trans(grown_same(half, fix, w, says, g, here, now, total, inside, all_known, t_fits), w.keeps(exact)(above)(below)))


def one_turn(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], g: Grown, ranges: Fn[Nat, Kept], store: Fn[Nat, Value],
             name: Nat, k: Kept, x: Int, total: Nat, t: Int, low: Int, high: Int, n: Nat,
             fits: Fits(half, ranges, store), new: Told[half, k, x, x], other: Eq[total == name, False], once: Eq[totals(g) == 1, True],
             delta: Eq[added(half, terms(g), in_turn(name, k, total, ranges), From(nonneg(0), nonneg(0))), From(low, high)],
             room: Room[half, low, high, suc(n), t]) -> Turned[
    half, low, high, n, grown(fix, says, g, within(name, x, total, t, store), total), grown(same, says, g, within(name, x, total, t, store), total),
]:
    now: Fn[Nat, Value] = within(name, x, total, t, store)
    here: Fn[Nat, Kept] = in_turn(name, k, total, ranges)
    inside: Fits(half, here, now) = turn_fits(half, ranges, store, name, k, x, total, t, fits, new)
    zero: Told[half, From(nonneg(0), nonneg(0)), nonneg(0), nonneg(0)] = Fine(linear(), Refl(), Refl(), linear(w.some))
    told: Told[half, From(low, high), gathered(says, terms(g), now, nonneg(0)), gathered(says, terms(g), now, nonneg(0))] = subst(
        lambda m: Told[half, m, gathered(says, terms(g), now, nonneg(0)), gathered(says, terms(g), now, nonneg(0))], delta,
        added_told(half, w.some, says, terms(g), here, now, inside, From(nonneg(0), nonneg(0)), nonneg(0), zero))
    known_terms = added_named(half, terms(g), here, From(nonneg(0), nonneg(0)), subst(lambda m: Eq[named(m), True], sym(delta), Refl()))
    return turn_done(half, fix, w, says, g, now, total, t, low, high, n, here, inside, known_terms.right, told, once, the_total(name, x, total, t, store, other), room)


# -- the loops ------------------------------------------------------------------------------------------

def most_below(x: Int, y: Int, edge: Int, first: Eq[x < edge, True], second: Eq[y < edge, True]) -> Eq[most(x, y) < edge, True]:
    match known(y <= x):
        case Inl(e):
            return rewrite(e, first)
        case Inr(e):
            return rewrite(e, second)


def counted_told(half: Nat, some: Eq[2 <= half, True], first: Bool, start: Int, top: Int, c: Int, low: Eq[-nonneg(half) <= start, True], high: Eq[top < nonneg(half), True],
                 after: Eq[start <= c, True], goes: Eq[c < top, True]) -> Told[
    half, counted(half, first, start, top), seen(first, c, c + 1), seen(first, c, c + 1),
]:
    match first:
        case True:
            return checked_told(half, same, same_word(half, some), start + 1, most(start + 1, top), c + 1, linear(after),
                                linear(goes, most_right(start + 1, top)))
        case False:
            return Fine(low, after, linear(goes, most_right(start, top + -nonneg(1))),
                        most_below(start, top + -nonneg(1), nonneg(half), linear(after, goes, high), linear(high)))


def go_on(half: Nat, fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], fuel: Nat, counter: Nat, bound: Nat, total: Nat, g: Grown, first: Bool, store: Fn[Nat, Value], c: Int,
          low: Int, high: Int, n: Nat, raw: Int, exact: Int, turn: Turned[half, low, high, n, raw, exact],
          then: Pi[Int, lambda y: Fn[Room[half, low, high, n, y], Eq[
              turns(fix, says, fuel, counter, bound, total, g, first, store, c, y), turns(same, says, fuel, counter, bound, total, g, first, store, c, y)]]]) -> Eq[
    turns(fix, says, fuel, counter, bound, total, g, first, store, c, raw), turns(same, says, fuel, counter, bound, total, g, first, store, c, exact),
]:
    match turn:
        case Same(room):
            return then(exact)(room)


def turned_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], fuel: Nat, counter: Nat, bound: Nat, total: Nat, g: Grown, first: Bool,
                ranges: Fn[Nat, Kept], store: Fn[Nat, Value], c: Int, t: Int, low: Int, high: Int, start: Int, top: Int, left: Nat,
                fits: Fits(half, ranges, store), no_total: Eq[bound == total, False], no_name: Eq[bound == counter, False], other: Eq[total == counter, False],
                once: Eq[totals(g) == 1, True],
                delta: Eq[added(half, terms(g), in_turn(counter, counted(half, first, start, top), total, ranges), From(nonneg(0), nonneg(0))), From(low, high)],
                at_most: Eq[number(store(bound)) <= top, True], top_fits: Eq[top < nonneg(half), True], start_fits: Eq[-nonneg(half) <= start, True],
                after: Eq[start <= c, True], enough: Eq[top <= c + nonneg(left), True], room: Room[half, low, high, left, t],
                goes: Bool, at: Eq[c < number(within(counter, c, total, t, store)(bound)), goes]) -> Eq[
    turned(fix, says, fuel, counter, bound, total, g, first, store, c, t, goes), turned(same, says, fuel, counter, bound, total, g, first, store, c, t, goes),
]:
    match goes:
        case False:
            return Refl()
        case True:
            there: Eq[number(within(counter, c, total, t, store)(bound)), number(store(bound))] = cong(
                lambda v: number(v), the_bound(counter, c, total, t, store, bound, no_total, no_name))
            less: Eq[c < top, True] = linear(at, there, at_most)
            match left:
                case 0:
                    return absurd(linear(less, enough))
                case _:
                    x: Int = seen(first, c, c + 1)
                    k = counted(half, first, start, top)
                    told = counted_told(half, w.some, first, start, top, c, start_fits, top_fits, after, less)
                    turn = one_turn(half, fix, w, says, g, ranges, store, counter, k, x, total, t, low, high, left - 1, fits, told, other, once, delta, room)
                    next = w.keeps(c + 1)(linear(start_fits, after))(linear(less, top_fits))
                    return rewrite(next, go_on(
                        half, fix, says, fuel, counter, bound, total, g, first, store, c + 1, low, high, left - 1,
                        grown(fix, says, g, within(counter, x, total, t, store), total), grown(same, says, g, within(counter, x, total, t, store), total), turn,
                        lambda y: lambda still: turns_same(
                            half, fix, w, says, fuel, counter, bound, total, g, first, ranges, store, c + 1, y, low, high, start, top, left - 1,
                            fits, no_total, no_name, other, once, delta, at_most, top_fits, start_fits, linear(after), linear(enough), still)))


def turns_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], fuel: Nat, counter: Nat, bound: Nat, total: Nat, g: Grown, first: Bool,
               ranges: Fn[Nat, Kept], store: Fn[Nat, Value], c: Int, t: Int, low: Int, high: Int, start: Int, top: Int, left: Nat,
               fits: Fits(half, ranges, store), no_total: Eq[bound == total, False], no_name: Eq[bound == counter, False], other: Eq[total == counter, False],
               once: Eq[totals(g) == 1, True],
               delta: Eq[added(half, terms(g), in_turn(counter, counted(half, first, start, top), total, ranges), From(nonneg(0), nonneg(0))), From(low, high)],
               at_most: Eq[number(store(bound)) <= top, True], top_fits: Eq[top < nonneg(half), True], start_fits: Eq[-nonneg(half) <= start, True],
               after: Eq[start <= c, True], enough: Eq[top <= c + nonneg(left), True], room: Room[half, low, high, left, t]) -> Eq[
    turns(fix, says, fuel, counter, bound, total, g, first, store, c, t), turns(same, says, fuel, counter, bound, total, g, first, store, c, t),
]:
    match fuel:
        case 0:
            return Refl()
        case _:
            return turned_same(half, fix, w, says, fuel - 1, counter, bound, total, g, first, ranges, store, c, t, low, high, start, top, left,
                               fits, no_total, no_name, other, once, delta, at_most, top_fits, start_fits, after, enough, room,
                               c < number(within(counter, c, total, t, store)(bound)), Refl())


def every(low: Int, high: Int, items: list[Int]) -> Bool:
    match items:
        case []:
            return True
        case [x, *more]:
            return (low <= x and x <= high) and every(low, high, more)


def each_on(half: Nat, fix: Fn[Int, Int], says: Fn[Nat, Int, Int, Bool], more: list[Int], item: Nat, total: Nat, g: Grown, store: Fn[Nat, Value],
            low: Int, high: Int, n: Nat, raw: Int, exact: Int, turn: Turned[half, low, high, n, raw, exact],
            then: Pi[Int, lambda y: Fn[Room[half, low, high, n, y], Eq[
                each(fix, says, more, item, total, g, store, y), each(same, says, more, item, total, g, store, y)]]]) -> Eq[
    each(fix, says, more, item, total, g, store, raw), each(same, says, more, item, total, g, store, exact),
]:
    match turn:
        case Same(room):
            return then(exact)(room)


def each_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], items: list[Int], item: Nat, total: Nat, g: Grown,
              ranges: Fn[Nat, Kept], store: Fn[Nat, Value], t: Int, low: Int, high: Int, least_item: Int, most_item: Int,
              fits: Fits(half, ranges, store), other: Eq[total == item, False], once: Eq[totals(g) == 1, True],
              delta: Eq[added(half, terms(g), in_turn(item, From(least_item, most_item), total, ranges), From(nonneg(0), nonneg(0))), From(low, high)],
              first: Eq[-nonneg(half) <= least_item, True], last: Eq[most_item < nonneg(half), True], inside: Eq[every(least_item, most_item, items), True],
              room: Room[half, low, high, length(items), t]) -> Eq[
    each(fix, says, items, item, total, g, store, t), each(same, says, items, item, total, g, store, t),
]:
    match items:
        case []:
            return Refl()
        case [x, *more]:
            here: Bool = least_item <= x and x <= most_item
            x_inside = band_left(here, every(least_item, most_item, more), inside)
            k: Kept = From(least_item, most_item)
            told: Told[half, k, x, x] = Fine(first, band_left(least_item <= x, x <= most_item, x_inside), band_right(least_item <= x, x <= most_item, x_inside), last)
            turn = one_turn(half, fix, w, says, g, ranges, store, item, k, x, total, t, low, high, length(more), fits, told, other, once, delta, room)
            return each_on(
                half, fix, says, more, item, total, g, store, low, high, length(more),
                grown(fix, says, g, within(item, x, total, t, store), total), grown(same, says, g, within(item, x, total, t, store), total), turn,
                lambda y: lambda still: each_same(
                    half, fix, w, says, more, item, total, g, ranges, store, y, low, high, least_item, most_item, fits, other, once, delta, first, last,
                    band_right(here, every(least_item, most_item, more), inside), still))


class Ready[half: Nat, left: Nat, delta: Kept, t: Int](Data):
    """The total before the first of ``left`` turns."""


@dataclass(frozen=True)
class Begin[half: Nat, left: Nat, low: Int, high: Int, t: Int](Ready[half, left, From(low, high), t]):
    room: Room[half, low, high, left, t]


def checked_bounds(half: Nat, low: Int, high: Int, yes: Eq[named(checked(half, low, high)), True]) -> And[Eq[-nonneg(half) <= low, True], Eq[high < nonneg(half), True]]:
    fine: Bool = low <= high and (-nonneg(half) <= low and high < nonneg(half))
    match known(fine):
        case Inl(e):
            bounds = band_right(low <= high, -nonneg(half) <= low and high < nonneg(half), e)
            return Both(band_left(-nonneg(half) <= low, high < nonneg(half), bounds), band_right(-nonneg(half) <= low, high < nonneg(half), bounds))
        case Inr(e):
            nothing: Eq[False, True] = trans(sym(cong(lambda b: named(kept_if(b, low, high)), e)), yes)
            return impossible(nothing)


def ready(half: Nat, initial: Kept, delta: Kept, left: Nat, t: Int, told: Told[half, initial, t, t], yes: Eq[stays(half, initial, delta, nonneg(left)), True]) -> Ready[half, left, delta, t]:
    match initial, delta:
        case From(a, b), From(low, high):
            least_sum: Int = low * nonneg(left)
            most_sum: Int = high * nonneg(left)
            bounds = checked_bounds(half, a + least(least_sum, most_sum), b + most(least_sum, most_sum), yes)
            match told:
                case Fine(first, after, before, last):
                    return Begin(Enough(linear(first, after), linear(before, last),
                                        linear(bounds.left, after, least_left(least_sum, most_sum)), linear(bounds.right, before, most_right(least_sum, most_sum))))
        case Unknown(), _:
            return impossible(yes)
        case From(_, _), Unknown():
            return impossible(yes)


def while_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], fuel: Nat, counter: Nat, bound: Nat, total: Nat, g: Grown, first: Bool,
               ranges: Fn[Nat, Kept], store: Fn[Nat, Value], c: Int, t: Int, start: Int, top: Int, left: Nat, delta: Kept,
               fits: Fits(half, ranges, store), no_total: Eq[bound == total, False], no_name: Eq[bound == counter, False], other: Eq[total == counter, False],
               once: Eq[totals(g) == 1, True],
               at: Eq[added(half, terms(g), in_turn(counter, counted(half, first, start, top), total, ranges), From(nonneg(0), nonneg(0))), delta],
               at_most: Eq[number(store(bound)) <= top, True], top_fits: Eq[top < nonneg(half), True], start_fits: Eq[-nonneg(half) <= start, True],
               after: Eq[start <= c, True], enough: Eq[top <= c + nonneg(left), True], begin: Ready[half, left, delta, t]) -> Eq[
    turns(fix, says, fuel, counter, bound, total, g, first, store, c, t), turns(same, says, fuel, counter, bound, total, g, first, store, c, t),
]:
    match delta:
        case Unknown():
            return impossible(begin)
        case From(low, high):
            match begin:
                case Begin(room):
                    return turns_same(half, fix, w, says, fuel, counter, bound, total, g, first, ranges, store, c, t, low, high, start, top, left,
                                      fits, no_total, no_name, other, once, at, at_most, top_fits, start_fits, after, enough, room)


def for_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], items: list[Int], item: Nat, total: Nat, g: Grown,
             ranges: Fn[Nat, Kept], store: Fn[Nat, Value], t: Int, least_item: Int, most_item: Int, delta: Kept,
             fits: Fits(half, ranges, store), other: Eq[total == item, False], once: Eq[totals(g) == 1, True],
             at: Eq[added(half, terms(g), in_turn(item, From(least_item, most_item), total, ranges), From(nonneg(0), nonneg(0))), delta],
             first: Eq[-nonneg(half) <= least_item, True], last: Eq[most_item < nonneg(half), True], inside: Eq[every(least_item, most_item, items), True],
             begin: Ready[half, length(items), delta, t]) -> Eq[
    each(fix, says, items, item, total, g, store, t), each(same, says, items, item, total, g, store, t),
]:
    match delta:
        case Unknown():
            return impossible(begin)
        case From(low, high):
            match begin:
                case Begin(room):
                    return each_same(half, fix, w, says, items, item, total, g, ranges, store, t, low, high, least_item, most_item,
                                     fits, other, once, at, first, last, inside, room)


class Grows[half: Nat, g: Grown, name: Nat, k: Kept, total: Nat, ranges: Fn[Nat, Kept], many: Int](Data):
    """What ``grows_safely`` answered, part by part."""


@dataclass(frozen=True)
class Safely[half: Nat, g: Grown, name: Nat, k: Kept, total: Nat, ranges: Fn[Nat, Kept], many: Int](Grows[half, g, name, k, total, ranges, many]):
    other: Eq[total == name, False]
    once: Eq[totals(g) == 1, True]
    stay: Eq[stays(half, ranges(total), added(half, terms(g), in_turn(name, k, total, ranges), From(nonneg(0), nonneg(0))), many), True]


def grows_parts(half: Nat, g: Grown, name: Nat, k: Kept, total: Nat, ranges: Fn[Nat, Kept], many: Int, yes: Eq[grows_safely(half, g, name, k, total, ranges, many), True]) -> Grows[
    half, g, name, k, total, ranges, many,
]:
    fourth: Bool = stays(half, ranges(total), added(half, terms(g), in_turn(name, k, total, ranges), From(nonneg(0), nonneg(0))), many)
    third: Bool = named(k) and fourth
    second: Bool = totals(g) == 1 and third
    later = band_right(not (total == name), second, yes)
    last = band_right(totals(g) == 1, third, later)
    return Safely(no(total == name, band_left(not (total == name), second, yes)), band_left(totals(g) == 1, third, later), band_right(named(k), fourth, last))


def count_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], fuel: Nat, counter: Nat, bound: Nat, total: Nat, g: Grown, first: Bool,
               ranges: Fn[Nat, Kept], store: Fn[Nat, Value], fits: Fits(half, ranges, store), no_total: Eq[bound == total, False], no_name: Eq[bound == counter, False],
               c_range: Kept, b_range: Kept, c: Int, b: Int, c_told: Told[half, c_range, c, c], b_told: Told[half, b_range, b, b], is_b: Eq[number(store(bound)), b],
               yes: Eq[counts_safely(half, c_range, b_range, counter, total, g, first, ranges), True]) -> Eq[
    turns(fix, says, fuel, counter, bound, total, g, first, store, c, number(store(total))),
    turns(same, says, fuel, counter, bound, total, g, first, store, c, number(store(total))),
]:
    match c_range, b_range:
        case From(start, last), From(lowest_bound, top):
            match c_told, b_told:
                case Fine(c_first, c_after, c_before, c_last), Fine(b_first, b_after, b_before, b_last):
                    k = counted(half, first, start, top)
                    many: Int = most(nonneg(0), top + -start)
                    safe: Bool = grows_safely(half, g, counter, k, total, ranges, many)
                    point = int_eq_true(start, last, band_left(start == last, safe, yes))
                    left: Nat = pos(many)
                    is_many = as_nat(many, linear(most_left(nonneg(0), top + -start)))
                    delta = added(half, terms(g), in_turn(counter, k, total, ranges), From(nonneg(0), nonneg(0)))
                    match grows_parts(half, g, counter, k, total, ranges, many, band_right(start == last, safe, yes)):
                        case Safely(other, once, stay):
                            begin = ready(half, ranges(total), delta, left, number(store(total)), fits(total),
                                          subst(lambda m: Eq[stays(half, ranges(total), delta, m), True], sym(is_many), stay))
                            return while_same(half, fix, w, says, fuel, counter, bound, total, g, first, ranges, store, c, number(store(total)), start, top, left, delta,
                                              fits, no_total, no_name, other, once, Refl(), linear(is_b, b_before), b_last, c_first, c_after,
                                              linear(is_many, c_after, most_right(nonneg(0), top + -start)), begin)
        case Unknown(), _:
            return impossible(yes)
        case From(_, _), Unknown():
            return impossible(yes)


class Holds[half: Nat, listed: Listed, v: Value](Data):
    """What the compiler knows of a list is true of it."""


@dataclass(frozen=True)
class NoneKnown[half: Nat, v: Value](Holds[half, NoList(), v]):
    pass


@dataclass(frozen=True)
class AllKnown[half: Nat, low: Int, high: Int, items: list[Int]](Holds[half, Items(low, high, length(items)), Many(items)]):
    first: Eq[-nonneg(half) <= low, True]
    last: Eq[high < nonneg(half), True]
    inside: Eq[every(low, high, items), True]


def ListsFit(half: Nat, lists: Fn[Nat, Listed], store: Fn[Nat, Value]) -> Type:
    return Pi[Nat, lambda n: Holds[half, lists(n), store(n)]]


def walked(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], low: Int, high: Int, items: list[Int], item: Nat, total: Nat, g: Grown,
           ranges: Fn[Nat, Kept], store: Fn[Nat, Value], fits: Fits(half, ranges, store),
           first: Eq[-nonneg(half) <= low, True], last: Eq[high < nonneg(half), True], inside: Eq[every(low, high, items), True],
           yes: Eq[grows_safely(half, g, item, From(low, high), total, ranges, nonneg(length(items))), True]) -> Eq[
    each(fix, says, items, item, total, g, store, number(store(total))), each(same, says, items, item, total, g, store, number(store(total))),
]:
    k: Kept = From(low, high)
    delta = added(half, terms(g), in_turn(item, k, total, ranges), From(nonneg(0), nonneg(0)))
    match grows_parts(half, g, item, k, total, ranges, nonneg(length(items)), yes):
        case Safely(other, once, stay):
            begin = ready(half, ranges(total), delta, length(items), number(store(total)), fits(total), stay)
            return for_same(half, fix, w, says, items, item, total, g, ranges, store, number(store(total)), low, high, delta,
                            fits, other, once, Refl(), first, last, inside, begin)


def walk_same(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], listed: Listed, v: Value, holds: Holds[half, listed, v], item: Nat, total: Nat, g: Grown,
              ranges: Fn[Nat, Kept], store: Fn[Nat, Value], fits: Fits(half, ranges, store), yes: Eq[walks_safely(half, listed, item, total, g, ranges), True]) -> Eq[
    each(fix, says, numbers(v), item, total, g, store, number(store(total))), each(same, says, numbers(v), item, total, g, store, number(store(total))),
]:
    match listed, v:
        case NoList(), _:
            return impossible(yes)
        case Items(_, _, _), Whole(_):
            return impossible(holds)
        case Items(low, high, _), Many(items):
            match holds:
                case AllKnown(first, last, inside):
                    return walked(half, fix, w, says, low, high, items, item, total, g, ranges, store, fits, first, last, inside, yes)


# -- the function -----------------------------------------------------------------------------------------

def no_list(half: Nat, listed: Listed, old: Value, v: Value, here: Bool, holds: Holds[half, listed, old], free: Fn[Eq[here, True], Eq[is_list(listed), False]]) -> Holds[
    half, listed, chosen_value(here, v, old),
]:
    match here:
        case False:
            return holds
        case True:
            match listed:
                case NoList():
                    return NoneKnown()
                case Items(_, _, _):
                    a_list: Eq[True, False] = free(Refl())
                    return impossible(a_list)


def put_lists(half: Nat, lists: Fn[Nat, Listed], store: Fn[Nat, Value], name: Nat, v: Value, fit: ListsFit(half, lists, store), free: Eq[is_list(lists(name)), False]) -> ListsFit(
    half, lists, put(name, v, store)):
    """Only a name that holds no list is given a value."""
    return lambda n: no_list(half, lists(n), store(n), v, n == name, fit(n),
                             lambda here: trans(cong(lambda m: is_list(lists(m)), nat_eq_true(n, name, here)), free))


def assigned_number(says: Fn[Nat, Int, Int, Bool], e: Expr, store: Fn[Nat, Value]) -> Eq[
    number(assigned(e, store, value(same, says, e, store, nowhere))), value(same, says, e, store, nowhere),
]:
    match e:
        case Read(_):
            return Refl()
        case _:
            return Refl()


def exactly(half: Nat, k: Kept, raw: Int, exact: Int, told: Told[half, k, raw, exact], yes: Eq[named(k), True]) -> Eq[raw, exact]:
    match told:
        case Silent():
            return impossible(yes)
        case Fine(_, _, _, _):
            return Refl()


def exact_told(half: Nat, k: Kept, raw: Int, exact: Int, told: Told[half, k, raw, exact]) -> Told[half, k, exact, exact]:
    match told:
        case Silent():
            return Silent()
        case Fine(first, after, before, last):
            return Fine(first, after, before, last)


def same_result(half: Nat, fix: Fn[Int, Int], w: Word[fix, half], says: Fn[Nat, Int, Int, Bool], fuel: Nat, code: Code,
                ranges: Fn[Nat, Kept], lists: Fn[Nat, Listed], store: Fn[Nat, Value],
                fits: Fits(half, ranges, store), fit: ListsFit(half, lists, store), yes: Eq[accepted(half, code, ranges, lists), True]) -> Eq[
    result(fix, says, fuel, code, store), result(same, says, fuel, code, store),
]:
    """A function that the compiler accepts returns the same on machine words, and is in the same turn at any time."""
    match code:
        case Assign(name, e, then):
            k = interval(half, e, ranges, unknown)
            rest_of: Bool = accepted(half, then, note(name, k, ranges), lists)
            free = no(is_list(lists(name)), band_left(not is_list(lists(name)), named(k) and rest_of, yes))
            later = band_right(not is_list(lists(name)), named(k) and rest_of, yes)
            told = sound(half, fix, w, says, e, ranges, unknown, store, nowhere, fits, nothing_fits(half))
            n: Int = value(same, says, e, store, nowhere)
            v: Value = assigned(e, store, n)
            known_as: Told[half, k, number(v), number(v)] = subst(
                lambda y: Told[half, k, y, y], sym(assigned_number(says, e, store)), exact_told(half, k, value(fix, says, e, store, nowhere), n, told))
            return rewrite(
                exactly(half, k, value(fix, says, e, store, nowhere), n, told, band_left(named(k), rest_of, later)),
                same_result(half, fix, w, says, fuel, then, note(name, k, ranges), lists, put(name, v, store),
                            put_fits(half, ranges, store, name, v, k, fits, known_as), put_lists(half, lists, store, name, v, fit, free),
                            band_right(named(k), rest_of, later)))
        case While(counter, bound, total, g, first):
            third: Bool = counts_safely(half, ranges(counter), ranges(bound), counter, total, g, first, ranges)
            second: Bool = not (bound == counter) and third
            later = band_right(not (bound == total), second, yes)
            return count_same(half, fix, w, says, fuel, counter, bound, total, g, first, ranges, store, fits,
                              no(bound == total, band_left(not (bound == total), second, yes)), no(bound == counter, band_left(not (bound == counter), third, later)),
                              ranges(counter), ranges(bound), number(store(counter)), number(store(bound)), fits(counter), fits(bound), Refl(),
                              band_right(not (bound == counter), third, later))
        case For(source, item, total, g):
            return walk_same(half, fix, w, says, lists(source), store(source), fit(source), item, total, g, ranges, store, fits, yes)


# -- the machine ---------------------------------------------------------------------------------------------

def word(half: Nat, some: Eq[2 <= half, True]) -> Word[lambda x: machine(half, x), half]:
    """Words of ``half + half`` numbers are what the theorems ask for."""
    return AWord(lambda x: lambda low: lambda high: word_keeps(half, x, linear(some), low, high), lambda x: lambda y: word_adds(half, x, y, linear(some)), some)


HALF: Nat = 9223372036854775808


def same_in_i64(says: Fn[Nat, Int, Int, Bool], fuel: Nat, code: Code, ranges: Fn[Nat, Kept], lists: Fn[Nat, Listed], store: Fn[Nat, Value],
                fits: Fits(HALF, ranges, store), fit: ListsFit(HALF, lists, store), yes: Eq[accepted(HALF, code, ranges, lists), True]) -> Eq[
    result(lambda x: machine(HALF, x), says, fuel, code, store), result(same, says, fuel, code, store),
]:
    return same_result(HALF, lambda x: machine(HALF, x), word(HALF, Refl()), says, fuel, code, ranges, lists, store, fits, fit, yes)
