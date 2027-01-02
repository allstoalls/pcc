"""An expression over floats may be computed without an object for each result.

``float_tree_lowering.py`` reads the numbers of all places first, does ``+ - *
/`` with machine operations, and begins again in the ordinary way when a place
holds no number or a divisor is zero. ``value`` is what Python gives: each
operator looks at its two operands, and only for a float and a number it is a
machine operation that nothing else can see. ``number`` is the short way.

``the_tree_is_the_value``: where the short way has a number, and ``kind`` says
that the expression is a float, Python has a float with that number there, and
no code of the program ran and no error was raised on the way to it. So also
nothing could change a place that is read later, which is why the numbers may
be read first. ``an_operand_is_a_number``: a single place or a literal number,
as a side of a comparison, has that number as well, in a float or in an int
that is the same as a double.

``real`` is the double of an int. That it is the same number, which
``allowed`` and the test for 2**53 see to, that the machine rounds as Python
does, and that an int and a float compare as their doubles then are premises.
A double is its bits here, and the four operations are any four functions.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import Eq, Refl, cong
from pcc.proof.runtime import Bool, Data, Fn, Nat, Type, impossible, rewrite


class Held(Data):
    """What a place holds."""


@dataclass(frozen=True)
class AFloat(Held):
    bits: Nat


@dataclass(frozen=True)
class AnInt(Held):
    number: Nat


@dataclass(frozen=True)
class Another(Held):
    pass


class Result(Data):
    """What Python has for an expression."""


@dataclass(frozen=True)
class Float(Result):
    bits: Nat


@dataclass(frozen=True)
class Int(Result):
    number: Nat


@dataclass(frozen=True)
class Ran(Result):
    """Code of the program ran, an error was raised, or an int was computed."""


class Tree(Data):
    pass


@dataclass(frozen=True)
class Place(Tree):
    name: Nat


@dataclass(frozen=True)
class Literal(Tree):
    bits: Nat


@dataclass(frozen=True)
class Whole(Tree):
    number: Nat


@dataclass(frozen=True)
class Operation(Tree):
    """``divides`` for ``/``; ``which`` tells the others apart."""
    divides: Bool
    which: Nat
    left: Tree
    right: Tree


class Kind(Data):
    pass


@dataclass(frozen=True)
class Refused(Kind):
    pass


@dataclass(frozen=True)
class OfInts(Kind):
    """A literal int."""


@dataclass(frozen=True)
class OfFloats(Kind):
    pass


@dataclass(frozen=True)
class Either(Kind):
    """A place that may hold a small int."""


class Number(Data):
    """What the short way has."""


@dataclass(frozen=True)
class Missing(Number):
    pass


@dataclass(frozen=True)
class Is(Number):
    bits: Nat


def joined(divides: Bool, left: Kind, right: Kind) -> Kind:
    match left, right:
        case (Refused(), _):
            return Refused()
        case (OfFloats(), Refused()):
            return Refused()
        case (OfFloats(), OfInts()):
            return OfFloats()
        case (OfFloats(), OfFloats()):
            return OfFloats()
        case (OfFloats(), Either()):
            return OfFloats()
        case (OfInts(), OfFloats()):
            return OfFloats()
        case (OfInts(), Either()):
            return OfFloats() if divides else Refused()
        case (OfInts(), OfInts()):
            return Refused()
        case (OfInts(), Refused()):
            return Refused()
        case (Either(), OfFloats()):
            return OfFloats()
        case (Either(), OfInts()):
            return OfFloats() if divides else Refused()
        case (Either(), Either()):
            return OfFloats() if divides else Refused()
        case (Either(), Refused()):
            return Refused()


def kind(tree: Tree, allowed: Fn[Nat, Bool]) -> Kind:
    """As _tree_kind says it once all operands are seen: ``allowed`` tells for
    which places an int does as well."""
    match tree:
        case Place(name):
            return Either() if allowed(name) else OfFloats()
        case Literal(_):
            return OfFloats()
        case Whole(_):
            return OfInts()
        case Operation(divides, _, left, right):
            return joined(divides, kind(left, allowed), kind(right, allowed))


def seen(held: Held) -> Result:
    match held:
        case AFloat(bits):
            return Float(bits)
        case AnInt(number):
            return Int(number)
        case Another():
            return Ran()


def computed(divides: Bool, zero: Bool, bits: Nat) -> Result:
    return (Ran() if zero else Float(bits)) if divides else Float(bits)


def applied(
    divides: Bool, which: Nat, left: Result, right: Result, real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
) -> Result:
    """One operator of Python on two values."""
    match left, right:
        case (Float(a), Float(b)):
            return computed(divides, zero(b), does(divides)(which)(a)(b))
        case (Float(a), Int(b)):
            return computed(divides, zero(real(b)), does(divides)(which)(a)(real(b)))
        case (Int(a), Float(b)):
            return computed(divides, zero(b), does(divides)(which)(real(a))(b))
        case (Int(a), Int(b)):
            return computed(True, zero(real(b)), does(divides)(which)(real(a))(real(b))) if divides else Ran()
        case (Float(_), Ran()):
            return Ran()
        case (Int(_), Ran()):
            return Ran()
        case (Ran(), _):
            return Ran()


def value(
    tree: Tree, place: Fn[Nat, Held], real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
) -> Result:
    match tree:
        case Place(name):
            return seen(place(name))
        case Literal(bits):
            return Float(bits)
        case Whole(number):
            return Int(number)
        case Operation(divides, which, left, right):
            return applied(
                divides, which, value(left, place, real, zero, does), value(right, place, real, zero, does), real, zero, does,
            )


def loaded(held: Held, allowed: Bool, real: Fn[Nat, Nat]) -> Number:
    """What _emit_number has of the object at a place."""
    match held:
        case AFloat(bits):
            return Is(bits)
        case AnInt(number):
            return Is(real(number)) if allowed else Missing()
        case Another():
            return Missing()


def machine(
    divides: Bool, which: Nat, left: Number, right: Number, zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
) -> Number:
    match left, right:
        case (Is(a), Is(b)):
            return (Missing() if zero(b) else Is(does(divides)(which)(a)(b))) if divides else Is(does(divides)(which)(a)(b))
        case (Is(_), Missing()):
            return Missing()
        case (Missing(), _):
            return Missing()


def number(
    tree: Tree, place: Fn[Nat, Held], allowed: Fn[Nat, Bool], real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
) -> Number:
    match tree:
        case Place(name):
            return loaded(place(name), allowed(name), real)
        case Literal(bits):
            return Is(bits)
        case Whole(whole):
            return Is(real(whole))
        case Operation(divides, which, left, right):
            return machine(
                divides, which, number(left, place, allowed, real, zero, does), number(right, place, allowed, real, zero, does),
                zero, does,
            )


def as_double(result: Result, real: Fn[Nat, Nat]) -> Number:
    match result:
        case Float(bits):
            return Is(bits)
        case Int(whole):
            return Is(real(whole))
        case Ran():
            return Missing()


def agrees(sort: Kind, short: Number, whole: Result, real: Fn[Nat, Nat]) -> Type:
    """Python has the number of the short way: in a float where ``sort`` says so."""
    match short:
        case Missing():
            return Eq[True, True]
        case Is(bits):
            match sort:
                case Refused():
                    return Eq[True, True]
                case OfFloats():
                    return Eq[whole, Float(bits)]
                case OfInts():
                    return Eq[as_double(whole, real), Is(bits)]
                case Either():
                    return Eq[as_double(whole, real), Is(bits)]


def bits_of(short: Number) -> Nat:
    match short:
        case Is(bits):
            return bits
        case Missing():
            return 0


def is_float(whole: Result) -> Bool:
    match whole:
        case Float(_):
            return True
        case Int(_):
            return False
        case Ran():
            return False


def finished(divides: Bool, zero: Bool, bits: Nat, real: Fn[Nat, Nat]) -> agrees(
    OfFloats(), (Missing() if zero else Is(bits)) if divides else Is(bits), computed(divides, zero, bits), real,
):
    match divides, zero:
        case (True, True):
            return Refl()
        case (True, False):
            return Refl()
        case (False, _):
            return Refl()


def one_operation(
    divides: Bool, which: Nat, left: Result, right: Result, a: Nat, b: Nat, real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
    at_left: Eq[as_double(left, real), Is(a)], at_right: Eq[as_double(right, real), Is(b)],
    a_float: Eq[True if divides else True if is_float(left) else is_float(right), True],
) -> agrees(
    OfFloats(), machine(divides, which, Is(a), Is(b), zero, does), applied(divides, which, left, right, real, zero, does), real,
):
    match left, right:
        case (Float(x), Float(y)):
            first: Eq[x, a] = cong(bits_of, at_left)
            second: Eq[y, b] = cong(bits_of, at_right)
            return rewrite(first, rewrite(second, finished(divides, zero(b), does(divides)(which)(a)(b), real)))
        case (Float(x), Int(y)):
            first: Eq[x, a] = cong(bits_of, at_left)
            second: Eq[real(y), b] = cong(bits_of, at_right)
            return rewrite(first, rewrite(second, finished(divides, zero(b), does(divides)(which)(a)(b), real)))
        case (Int(x), Float(y)):
            first: Eq[real(x), a] = cong(bits_of, at_left)
            second: Eq[y, b] = cong(bits_of, at_right)
            return rewrite(first, rewrite(second, finished(divides, zero(b), does(divides)(which)(a)(b), real)))
        case (Int(x), Int(y)):
            match divides:
                case True:
                    first: Eq[real(x), a] = cong(bits_of, at_left)
                    second: Eq[real(y), b] = cong(bits_of, at_right)
                    return rewrite(first, rewrite(second, finished(True, zero(b), does(True)(which)(a)(b), real)))
                case False:
                    return impossible(a_float)
        case (Float(_), Ran()):
            return impossible(at_right)
        case (Int(_), Ran()):
            return impossible(at_right)
        case (Ran(), _):
            return impossible(at_left)


def refused(short: Number, whole: Result, real: Fn[Nat, Nat]) -> agrees(Refused(), short, whole, real):
    match short:
        case Missing():
            return Refl()
        case Is(_):
            return Refl()


def float_at_left(divides: Bool, left: Bool, right: Bool, there: Eq[left, True]) -> Eq[True if divides else True if left else right, True]:
    match divides, left:
        case (True, _):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return impossible(there)


def float_at_right(divides: Bool, left: Bool, right: Bool, there: Eq[right, True]) -> Eq[True if divides else True if left else right, True]:
    match divides, left:
        case (True, _):
            return Refl()
        case (False, True):
            return Refl()
        case (False, False):
            return there


def of_division(
    divides: Bool, which: Nat, left: Result, right: Result, a: Nat, b: Nat, real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
    at_left: Eq[as_double(left, real), Is(a)], at_right: Eq[as_double(right, real), Is(b)],
) -> agrees(
    OfFloats() if divides else Refused(), machine(divides, which, Is(a), Is(b), zero, does),
    applied(divides, which, left, right, real, zero, does), real,
):
    """Two numbers that may both be ints: a float only by ``/``."""
    match divides:
        case True:
            return one_operation(True, which, left, right, a, b, real, zero, does, at_left, at_right, Refl())
        case False:
            return refused(machine(False, which, Is(a), Is(b), zero, does), applied(False, which, left, right, real, zero, does), real)


def of_operation(
    divides: Bool, which: Nat, left_kind: Kind, right_kind: Kind, left_number: Number, right_number: Number,
    left: Result, right: Result, real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
    at_left: agrees(left_kind, left_number, left, real), at_right: agrees(right_kind, right_number, right, real),
) -> agrees(
    joined(divides, left_kind, right_kind), machine(divides, which, left_number, right_number, zero, does),
    applied(divides, which, left, right, real, zero, does), real,
):
    match left_number, right_number:
        case (Missing(), _):
            return Refl()
        case (Is(_), Missing()):
            return Refl()
        case (Is(a), Is(b)):
            short: Number = machine(divides, which, Is(a), Is(b), zero, does)
            whole: Result = applied(divides, which, left, right, real, zero, does)
            match left_kind, right_kind:
                case (Refused(), _):
                    return refused(short, whole, real)
                case (OfFloats(), Refused()):
                    return refused(short, whole, real)
                case (OfInts(), Refused()):
                    return refused(short, whole, real)
                case (Either(), Refused()):
                    return refused(short, whole, real)
                case (OfInts(), OfInts()):
                    return refused(short, whole, real)
                case (OfFloats(), OfFloats()):
                    return one_operation(
                        divides, which, left, right, a, b, real, zero, does, cong(lambda w: as_double(w, real), at_left),
                        cong(lambda w: as_double(w, real), at_right),
                        float_at_left(divides, is_float(left), is_float(right), cong(is_float, at_left)),
                    )
                case (OfFloats(), OfInts()):
                    return one_operation(
                        divides, which, left, right, a, b, real, zero, does, cong(lambda w: as_double(w, real), at_left), at_right,
                        float_at_left(divides, is_float(left), is_float(right), cong(is_float, at_left)),
                    )
                case (OfFloats(), Either()):
                    return one_operation(
                        divides, which, left, right, a, b, real, zero, does, cong(lambda w: as_double(w, real), at_left), at_right,
                        float_at_left(divides, is_float(left), is_float(right), cong(is_float, at_left)),
                    )
                case (OfInts(), OfFloats()):
                    return one_operation(
                        divides, which, left, right, a, b, real, zero, does, at_left, cong(lambda w: as_double(w, real), at_right),
                        float_at_right(divides, is_float(left), is_float(right), cong(is_float, at_right)),
                    )
                case (Either(), OfFloats()):
                    return one_operation(
                        divides, which, left, right, a, b, real, zero, does, at_left, cong(lambda w: as_double(w, real), at_right),
                        float_at_right(divides, is_float(left), is_float(right), cong(is_float, at_right)),
                    )
                case (OfInts(), Either()):
                    return of_division(divides, which, left, right, a, b, real, zero, does, at_left, at_right)
                case (Either(), OfInts()):
                    return of_division(divides, which, left, right, a, b, real, zero, does, at_left, at_right)
                case (Either(), Either()):
                    return of_division(divides, which, left, right, a, b, real, zero, does, at_left, at_right)


def at_place(held: Held, allowed: Bool, real: Fn[Nat, Nat]) -> agrees(
    Either() if allowed else OfFloats(), loaded(held, allowed, real), seen(held), real,
):
    match held, allowed:
        case (AFloat(_), True):
            return Refl()
        case (AFloat(_), False):
            return Refl()
        case (AnInt(_), True):
            return Refl()
        case (AnInt(_), False):
            return Refl()
        case (Another(), True):
            return Refl()
        case (Another(), False):
            return Refl()


def they_agree(
    tree: Tree, place: Fn[Nat, Held], allowed: Fn[Nat, Bool], real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]],
) -> agrees(kind(tree, allowed), number(tree, place, allowed, real, zero, does), value(tree, place, real, zero, does), real):
    match tree:
        case Place(name):
            return at_place(place(name), allowed(name), real)
        case Literal(_):
            return Refl()
        case Whole(_):
            return Refl()
        case Operation(divides, which, left, right):
            return of_operation(
                divides, which, kind(left, allowed), kind(right, allowed), number(left, place, allowed, real, zero, does),
                number(right, place, allowed, real, zero, does), value(left, place, real, zero, does),
                value(right, place, real, zero, does), real, zero, does, they_agree(left, place, allowed, real, zero, does),
                they_agree(right, place, allowed, real, zero, does),
            )


def opened(
    sort: Kind, short: Number, whole: Result, real: Fn[Nat, Nat], bits: Nat, a_float: Eq[sort, OfFloats()], has: Eq[short, Is(bits)],
    there: agrees(sort, short, whole, real),
) -> Eq[whole, Float(bits)]:
    match a_float:
        case Refl():
            match has:
                case Refl():
                    return there


def the_tree_is_the_value(
    tree: Tree, place: Fn[Nat, Held], allowed: Fn[Nat, Bool], real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]], bits: Nat,
    a_float: Eq[kind(tree, allowed), OfFloats()], has: Eq[number(tree, place, allowed, real, zero, does), Is(bits)],
) -> Eq[value(tree, place, real, zero, does), Float(bits)]:
    return opened(
        kind(tree, allowed), number(tree, place, allowed, real, zero, does), value(tree, place, real, zero, does), real, bits,
        a_float, has, they_agree(tree, place, allowed, real, zero, does),
    )


def same_double(held: Held, allowed: Bool, real: Fn[Nat, Nat], bits: Nat, has: Eq[loaded(held, allowed, real), Is(bits)]) -> Eq[
    as_double(seen(held), real), Is(bits)
]:
    match held, allowed:
        case (AFloat(_), _):
            return has
        case (AnInt(_), True):
            return has
        case (AnInt(_), False):
            return impossible(has)
        case (Another(), _):
            return impossible(has)


def an_operand_is_a_number(
    name: Nat, place: Fn[Nat, Held], allowed: Fn[Nat, Bool], real: Fn[Nat, Nat], zero: Fn[Nat, Bool],
    does: Fn[Bool, Fn[Nat, Fn[Nat, Fn[Nat, Nat]]]], bits: Nat,
    has: Eq[number(Place(name), place, allowed, real, zero, does), Is(bits)],
) -> Eq[as_double(value(Place(name), place, real, zero, does), real), Is(bits)]:
    return same_double(place(name), allowed(name), real, bits, has)
