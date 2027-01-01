"""Readback with neutral levels, signature slots and compact naturals.

The wire syntax has no reduction certificates. Decoding checks the
level discipline independently of the comparison with the normal
form, since subtraction on naturals truncates out-of-scope levels.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.arithmetic import band_left, band_right, both
from pcc.proof.prelude import Eq, Just, Refl, bnot, cong, sym, trans
from pcc.proof.rules_locations import Address, address, clear, compare, equal, mentions, quote, reflexive, roundtrip
from pcc.proof.rules_quick import bands
from pcc.proof.rules_record_occurrence import occurrence
from pcc.proof.rules_terms import (
    App, Lam, Num, Prod, Rec, Sort, Succ, Term, Var, Zero, same_app, same_lam, same_prod, same_rec,
)
from pcc.proof.runtime import Bool, Data, Nat, suc


class Image(Data):
    pass


@dataclass(frozen=True)
class Reference(Image):
    key: Address


@dataclass(frozen=True)
class Universe(Image):
    level: Nat


@dataclass(frozen=True)
class Function(Image):
    domain: Image
    codomain: Image


@dataclass(frozen=True)
class Abstraction(Image):
    domain: Image
    body: Image


@dataclass(frozen=True)
class Application(Image):
    fn: Image
    arg: Image


@dataclass(frozen=True)
class Numbers(Image):
    pass


@dataclass(frozen=True)
class Literal(Image):
    value: Nat


@dataclass(frozen=True)
class Successor(Image):
    before: Image


@dataclass(frozen=True)
class Recursion(Image):
    motive: Image
    zero: Image
    step: Image
    number: Image


def expand(n: Nat) -> Term:
    match n:
        case 0:
            return Zero()
        case _:
            return Succ(expand(n - 1))


def decode(d: Nat, q: Image) -> Term:
    match q:
        case Reference(key):
            return Var(quote(d, key))
        case Universe(i):
            return Sort(i)
        case Function(a, b):
            return Prod(decode(d, a), decode(suc(d), b))
        case Abstraction(a, b):
            return Lam(decode(d, a), decode(suc(d), b))
        case Application(f, x):
            return App(decode(d, f), decode(d, x))
        case Numbers():
            return Num()
        case Literal(n):
            return expand(n)
        case Successor(m):
            return Succ(decode(d, m))
        case Recursion(p, z, s, n):
            return Rec(decode(d, p), decode(d, z), decode(d, s), decode(d, n))


def scoped(d: Nat, q: Image) -> Bool:
    match q:
        case Reference(key):
            return compare(address(d, quote(d, key)), key)
        case Function(a, b):
            return scoped(d, a) and scoped(suc(d), b)
        case Abstraction(a, b):
            return scoped(d, a) and scoped(suc(d), b)
        case Application(f, x):
            return scoped(d, f) and scoped(d, x)
        case Successor(m):
            return scoped(d, m)
        case Recursion(p, z, s, n):
            return scoped(d, p) and (scoped(d, z) and (scoped(d, s) and scoped(d, n)))
        case _:
            return True


def compact(q: Image) -> Image:
    match q:
        case Literal(n):
            return Literal(suc(n))
        case _:
            return Successor(q)


def encode(d: Nat, t: Term) -> Image:
    match t:
        case Var(i):
            return Reference(address(d, i))
        case Sort(i):
            return Universe(i)
        case Prod(a, b):
            return Function(encode(d, a), encode(suc(d), b))
        case Lam(a, b):
            return Abstraction(encode(d, a), encode(suc(d), b))
        case App(f, x):
            return Application(encode(d, f), encode(d, x))
        case Num():
            return Numbers()
        case Zero():
            return Literal(0)
        case Succ(m):
            return compact(encode(d, m))
        case Rec(p, z, s, n):
            return Recursion(encode(d, p), encode(d, z), encode(d, s), encode(d, n))


def successor(d: Nat, q: Image) -> Eq[decode(d, compact(q)), Succ(decode(d, q))]:
    match q:
        case Literal(_):
            return Refl()
        case _:
            return Refl()


def restore(d: Nat, t: Term) -> Eq[decode(d, encode(d, t)), t]:
    match t:
        case Var(i):
            return cong(Var, roundtrip(d, i))
        case Prod(a, b):
            return same_prod(restore(d, a), restore(suc(d), b))
        case Lam(a, b):
            return same_lam(restore(d, a), restore(suc(d), b))
        case App(f, x):
            return same_app(restore(d, f), restore(d, x))
        case Succ(m):
            return trans(successor(d, encode(d, m)), cong(Succ, restore(d, m)))
        case Rec(p, z, s, n):
            return same_rec(restore(d, p), restore(d, z), restore(d, s), restore(d, n))
        case _:
            return Refl()


def compact_scope(d: Nat, q: Image) -> Eq[scoped(d, compact(q)), scoped(d, q)]:
    match q:
        case Literal(_):
            return Refl()
        case _:
            return Refl()


def valid(d: Nat, t: Term) -> Eq[scoped(d, encode(d, t)), True]:
    match t:
        case Var(i):
            return trans(cong(lambda j: compare(address(d, j), address(d, i)), roundtrip(d, i)),
                         reflexive(address(d, i)))
        case Prod(a, b):
            return both(valid(d, a), valid(suc(d), b))
        case Lam(a, b):
            return both(valid(d, a), valid(suc(d), b))
        case App(f, x):
            return both(valid(d, f), valid(d, x))
        case Succ(m):
            return trans(compact_scope(d, encode(d, m)), valid(d, m))
        case Rec(p, z, s, n):
            return both(valid(d, p), both(valid(d, z), both(valid(d, s), valid(d, n))))
        case _:
            return Refl()


def absent(a: Address, q: Image) -> Bool:
    match q:
        case Reference(key):
            return not compare(key, a)
        case Function(x, y):
            return absent(a, x) and absent(a, y)
        case Abstraction(x, y):
            return absent(a, x) and absent(a, y)
        case Application(f, x):
            return absent(a, f) and absent(a, x)
        case Successor(m):
            return absent(a, m)
        case Recursion(p, z, s, n):
            return absent(a, p) and (absent(a, z) and (absent(a, s) and absent(a, n)))
        case _:
            return True


def literal_clear(d: Nat, a: Address, n: Nat) -> Eq[clear(d, a, expand(n)), True]:
    match n:
        case 0:
            return Refl()
        case _:
            return literal_clear(d, a, n - 1)


def scan(d: Nat, a: Address, q: Image, ok: Eq[scoped(d, q), True]) -> Eq[clear(d, a, decode(d, q)), absent(a, q)]:
    match q:
        case Reference(key):
            return cong(lambda k: bnot(compare(k, a)), equal(address(d, quote(d, key)), key, ok))
        case Function(x, y):
            return bands(scan(d, a, x, band_left(scoped(d, x), scoped(suc(d), y), ok)),
                         scan(suc(d), a, y, band_right(scoped(d, x), scoped(suc(d), y), ok)))
        case Abstraction(x, y):
            return bands(scan(d, a, x, band_left(scoped(d, x), scoped(suc(d), y), ok)),
                         scan(suc(d), a, y, band_right(scoped(d, x), scoped(suc(d), y), ok)))
        case Application(f, x):
            return bands(scan(d, a, f, band_left(scoped(d, f), scoped(d, x), ok)),
                         scan(d, a, x, band_right(scoped(d, f), scoped(d, x), ok)))
        case Successor(m):
            return scan(d, a, m, ok)
        case Literal(n):
            return literal_clear(d, a, n)
        case Recursion(p, z, s, n):
            last = scoped(d, s) and scoped(d, n)
            rest = scoped(d, z) and last
            two = band_right(scoped(d, p), rest, ok)
            three = band_right(scoped(d, z), last, two)
            return bands(scan(d, a, p, band_left(scoped(d, p), rest, ok)),
                         bands(scan(d, a, z, band_left(scoped(d, z), last, two)),
                               bands(scan(d, a, s, band_left(scoped(d, s), scoped(d, n), three)),
                                     scan(d, a, n, band_right(scoped(d, s), scoped(d, n), three)))))
        case _:
            return Refl()


def hit(d: Nat, i: Nat, q: Image, ok: Eq[scoped(d, q), True]) -> Eq[
    bnot(absent(address(d, i), q)), occurrence(i, Just(decode(d, q)))
]:
    return trans(cong(bnot, sym(scan(d, address(d, i), q, ok))), mentions(d, i, decode(d, q)))
