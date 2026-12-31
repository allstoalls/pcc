"""A comparison with a method written in Python goes on as CPython's ``do_richcompare`` does.

Language Reference 3.3.1: ``a < b`` asks the comparison of the class of one
operand and then the reflected one of the other, that of ``b`` first where its
class derives from the one of ``a``. Where both return NotImplemented, ``==``
and ``!=`` go by identity and an ordering raises TypeError. A class without a
method of its own has the comparison of its builtin base, or that of
``object``: identity for ``==``, and for ``!=`` what ``__eq__`` says, inverted.

The runtime does not ask one class after the other. It has one dispatch for the
methods and looks at what remains afterwards. ``as_cpython``: the answer is the
same for each two classes, each operator and either order, and ``alike``
compares the two for all of them by computation.

Where neither class has a method of its own, the runtime compares the builtin
values that the operands keep, before it asks anything (``direct``). The left
type is then asked first in either order.

``declined_compare_source.py`` has the function as the runtime has it.
``possible`` has the premises: a class that derives from one with a method has
one, a builtin type declines a value that is of none, two builtin types that
both compare two values agree, and one object has one class. Of two values that
are compared directly, one that has the comparison of ``object`` has no
``__eq__`` of a class, and a builtin type compares one value with itself. The
classes are looked at once, before any method runs.
"""
from __future__ import annotations

from pcc.proof.declined_compare_source import (
    Answer, Builtin, Differs, Equal, Method, NotSupported, Operator, Order, Plain, Side, Truth, compared, eq_of, held_by, plain, selects, type_says,
)
from pcc.proof.prelude import Eq, Just, Maybe, Nothing, Refl, absurd, subst
from pcc.proof.runtime import Bool, Fn, linear, rewrite


def identity(op: Operator, same: Bool) -> Answer:
    """Nobody answered."""
    match op:
        case Equal():
            return Truth(same)
        case Differs():
            return Truth(not same)
        case Order():
            return NotSupported()


def said(answer: Maybe[Bool], otherwise: Answer) -> Answer:
    match answer:
        case Just(value):
            return Truth(value)
        case Nothing():
            return otherwise


def object_ne(eq: Maybe[Bool], same: Bool, otherwise: Answer) -> Answer:
    """``object.__ne__`` inverts ``__eq__``, and that of ``object`` is identity."""
    match eq:
        case Just(value):
            return Truth(not value)
        case Nothing():
            return Truth(False) if same else otherwise


def asks(side: Side, op: Operator, same: Bool, otherwise: Answer) -> Answer:
    """The ``tp_richcompare`` of one class, or ``otherwise`` for NotImplemented."""
    match side:
        case Method(answer, _):
            return said(answer, otherwise)
        case Builtin(held):
            return said(held, otherwise)
        case Plain(eq):
            match op:
                case Equal():
                    return Truth(True) if same else otherwise
                case Differs():
                    return object_ne(eq, same, otherwise)
                case Order():
                    return otherwise


def cpython(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool) -> Answer:
    """``do_richcompare`` of ``Objects/object.c``."""
    if right_first:
        return asks(b, op, same, asks(a, op, same, identity(op, same)))
    return asks(a, op, same, asks(b, op, same, identity(op, same)))


def alike_bool(a: Bool, b: Bool) -> Bool:
    return b if a else not b


def alike_maybe(a: Maybe[Bool], b: Maybe[Bool]) -> Bool:
    match a:
        case Just(x):
            match b:
                case Just(y):
                    return alike_bool(x, y)
                case Nothing():
                    return False
        case Nothing():
            match b:
                case Just(_):
                    return False
                case Nothing():
                    return True


def alike(a: Answer, b: Answer) -> Bool:
    match a:
        case Truth(x):
            match b:
                case Truth(y):
                    return alike_bool(x, y)
                case NotSupported():
                    return False
        case NotSupported():
            match b:
                case Truth(_):
                    return False
                case NotSupported():
                    return True


def is_there(answer: Maybe[Bool]) -> Bool:
    match answer:
        case Just(_):
            return True
        case Nothing():
            return False


def one_class(a: Side, b: Side) -> Bool:
    if selects(a):
        return selects(b)
    if plain(a):
        return plain(b) and alike_maybe(eq_of(a), eq_of(b))
    return not selects(b) and not plain(b)


def ordering(op: Operator) -> Bool:
    match op:
        case Equal():
            return False
        case Differs():
            return False
        case Order():
            return True


def values(a: Side, b: Side, op: Operator, same: Bool) -> Bool:
    """Two operands that no class of the program compares."""
    if is_there(eq_of(a)) or is_there(eq_of(b)):
        return False
    if is_there(type_says(a)) and (is_there(type_says(b)) and not alike_maybe(type_says(a), type_says(b))):
        return False
    return not same or (ordering(op) or is_there(type_says(a)))


def possible(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool) -> Bool:
    if direct and not values(a, b, op, same):
        return False
    if right_first and (selects(a) and not selects(b)):
        return False
    if plain(a) and is_there(held_by(b)):
        return False
    if plain(b) and is_there(held_by(a)):
        return False
    if is_there(held_by(a)) and (is_there(held_by(b)) and not alike_maybe(held_by(a), held_by(b))):
        return False
    return one_class(a, b) if same else True


def right(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool) -> Bool:
    return alike(compared(a, b, op, right_first, same, direct), cpython(a, b, op, right_first, same)) if possible(a, b, op, right_first, same, direct) else True


def every_bool(p: Fn[Bool, Bool]) -> Bool:
    return p(True) and p(False)


def every_maybe(p: Fn[Maybe[Bool], Bool]) -> Bool:
    return p(Nothing()) and every_bool(lambda x: p(Just(x)))


def every_side(p: Fn[Side, Bool]) -> Bool:
    return every_maybe(lambda x: every_maybe(lambda y: p(Method(x, y)))) and (every_maybe(lambda x: p(Builtin(x))) and every_maybe(lambda x: p(Plain(x))))


def every_operator(p: Fn[Operator, Bool]) -> Bool:
    return p(Equal()) and (p(Differs()) and p(Order()))


def first_holds(a: Bool, b: Bool, both: Eq[a and b, True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return absurd(linear(both))


def second_holds(a: Bool, b: Bool, both: Eq[a and b, True]) -> Eq[b, True]:
    match a:
        case True:
            return both
        case False:
            return absurd(linear(both))


def for_bool(p: Fn[Bool, Bool], every: Eq[every_bool(p), True], x: Bool) -> Eq[p(x), True]:
    match x:
        case True:
            return first_holds(p(True), p(False), every)
        case False:
            return second_holds(p(True), p(False), every)


def for_maybe(p: Fn[Maybe[Bool], Bool], every: Eq[every_maybe(p), True], x: Maybe[Bool]) -> Eq[p(x), True]:
    match x:
        case Nothing():
            return first_holds(p(Nothing()), every_bool(lambda y: p(Just(y))), every)
        case Just(value):
            return for_bool(lambda y: p(Just(y)), second_holds(p(Nothing()), every_bool(lambda y: p(Just(y))), every), value)


def for_side(p: Fn[Side, Bool], every: Eq[every_side(p), True], x: Side) -> Eq[p(x), True]:
    methods: Bool = every_maybe(lambda y: every_maybe(lambda z: p(Method(y, z))))
    builtins: Bool = every_maybe(lambda y: p(Builtin(y)))
    plains: Bool = every_maybe(lambda y: p(Plain(y)))
    match x:
        case Method(answer, base):
            one: Eq[every_maybe(lambda z: p(Method(answer, z))), True] = for_maybe(
                lambda y: every_maybe(lambda z: p(Method(y, z))), first_holds(methods, builtins and plains, every), answer)
            return for_maybe(lambda z: p(Method(answer, z)), one, base)
        case Builtin(held):
            return for_maybe(lambda y: p(Builtin(y)), first_holds(builtins, plains, second_holds(methods, builtins and plains, every)), held)
        case Plain(eq):
            return for_maybe(lambda y: p(Plain(y)), second_holds(builtins, plains, second_holds(methods, builtins and plains, every)), eq)


def for_operator(p: Fn[Operator, Bool], every: Eq[every_operator(p), True], x: Operator) -> Eq[p(x), True]:
    rest: Eq[p(Differs()) and p(Order()), True] = second_holds(p(Equal()), p(Differs()) and p(Order()), every)
    match x:
        case Equal():
            return first_holds(p(Equal()), p(Differs()) and p(Order()), every)
        case Differs():
            return first_holds(p(Differs()), p(Order()), rest)
        case Order():
            return second_holds(p(Differs()), p(Order()), rest)


def always(a: Side) -> Bool:
    return every_side(lambda b: every_operator(lambda op: every_bool(lambda right_first: every_bool(lambda same: every_bool(
        lambda direct: right(a, b, op, right_first, same, direct))))))


def computed() -> Eq[every_side(always), True]:
    """Fifteen operands on either side, three operators, both orders, one object or two, direct or not: 5400 comparisons."""
    return Refl()


def right_always(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool) -> Eq[right(a, b, op, right_first, same, direct), True]:
    one: Eq[always(a), True] = for_side(always, computed(), a)
    two: Eq[every_operator(lambda o: every_bool(lambda r: every_bool(lambda s: every_bool(lambda d: right(a, b, o, r, s, d))))), True] = for_side(
        lambda y: every_operator(lambda o: every_bool(lambda r: every_bool(lambda s: every_bool(lambda d: right(a, y, o, r, s, d))))), one, b)
    three: Eq[every_bool(lambda r: every_bool(lambda s: every_bool(lambda d: right(a, b, op, r, s, d)))), True] = for_operator(
        lambda o: every_bool(lambda r: every_bool(lambda s: every_bool(lambda d: right(a, b, o, r, s, d)))), two, op)
    four: Eq[every_bool(lambda s: every_bool(lambda d: right(a, b, op, right_first, s, d))), True] = for_bool(
        lambda r: every_bool(lambda s: every_bool(lambda d: right(a, b, op, r, s, d))), three, right_first)
    five: Eq[every_bool(lambda d: right(a, b, op, right_first, same, d)), True] = for_bool(
        lambda s: every_bool(lambda d: right(a, b, op, right_first, s, d)), four, same)
    return for_bool(lambda d: right(a, b, op, right_first, same, d), five, direct)


def equal_bool(a: Bool, b: Bool, e: Eq[alike_bool(a, b), True]) -> Eq[a, b]:
    if a:
        if b:
            return Refl()
        return absurd(linear(e))
    if b:
        return absurd(linear(e))
    return Refl()


def equal(a: Answer, b: Answer, e: Eq[alike(a, b), True]) -> Eq[a, b]:
    match a:
        case Truth(x):
            match b:
                case Truth(y):
                    return rewrite(equal_bool(x, y, e), Refl())
                case NotSupported():
                    return absurd(linear(e))
        case NotSupported():
            match b:
                case Truth(_):
                    return absurd(linear(e))
                case NotSupported():
                    return Refl()


def as_cpython(a: Side, b: Side, op: Operator, right_first: Bool, same: Bool, direct: Bool,
               may_be: Eq[possible(a, b, op, right_first, same, direct), True]) -> Eq[
        compared(a, b, op, right_first, same, direct), cpython(a, b, op, right_first, same)]:
    both: Eq[alike(compared(a, b, op, right_first, same, direct), cpython(a, b, op, right_first, same)), True] = subst(
        lambda known: Eq[alike(compared(a, b, op, right_first, same, direct), cpython(a, b, op, right_first, same)) if known else True, True],
        may_be, right_always(a, b, op, right_first, same, direct))
    return equal(compared(a, b, op, right_first, same, direct), cpython(a, b, op, right_first, same), both)
