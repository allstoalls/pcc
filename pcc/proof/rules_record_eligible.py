"""Qualification of an already type-checked constructor telescope.

The kernel looks for the family in each normalized binder domain.
Those occurrences are indexed from the first parameter. The result
of the constructor is intentionally outside that range.
"""
from __future__ import annotations
from pcc.proof.arithmetic import band_left, band_right, both, nat_eq_of_eq, nat_eq_true
from pcc.proof.prelude import And, Both, Dec, Empty, Eq, No, Refl, Yes, decided, sym, trans
from pcc.proof.rules_record_scan import contradiction, necessary, scan, sufficient
from pcc.proof.runtime import Bool, Fn, Nat, Pi, impossible


def header(families: Nat, indices: Nat, constructors: Nat) -> Bool:
    return families == 1 and (indices == 0 and constructors == 1)


type Single[g: Nat, i: Nat, c: Nat] = And[Eq[g, 1], And[Eq[i, 0], Eq[c, 1]]]


def single(g: Nat, i: Nat, c: Nat, h: Eq[header(g, i, c), True]) -> Single[g, i, c]:
    rest = band_right(g == 1, i == 0 and c == 1, h)
    return Both(nat_eq_true(g, 1, band_left(g == 1, i == 0 and c == 1, h)), Both(
        nat_eq_true(i, 0, band_left(i == 0, c == 1, rest)), nat_eq_true(c, 1, band_right(i == 0, c == 1, rest))
    ))


def singleton(g: Nat, i: Nat, c: Nat, h: Single[g, i, c]) -> Eq[header(g, i, c), True]:
    match h:
        case Both(one, Both(none, only)):
            return both(nat_eq_of_eq(g, 1, one), both(nat_eq_of_eq(i, 0, none), nat_eq_of_eq(c, 1, only)))


type Occurs = Fn[Nat, Bool]


def clear(n: Nat, occurs: Occurs) -> Bool:
    return scan(0, n, lambda pos: lambda j: not occurs(j))


def eligible(g: Nat, i: Nat, c: Nat, params: Nat, fields: Nat, occurs: Occurs) -> Bool:
    return header(g, i, c) and (0 < fields and clear(params + fields, occurs))


type Absent[n: Nat, occurs: Occurs] = Pi[Nat, lambda j: Fn[Eq[j < n, True], Eq[occurs(j), False]]]
type Eligible[g: Nat, i: Nat, c: Nat, p: Nat, n: Nat, occurs: Occurs] = And[
    Single[g, i, c], And[Eq[0 < n, True], Absent[p + n, occurs]]
]


def absent(x: Bool, e: Eq[not x, True]) -> Eq[x, False]:
    match x:
        case False:
            return Refl()
        case True:
            return impossible(e)


def negative(x: Bool, e: Eq[x, False]) -> Eq[not x, True]:
    match e:
        case Refl():
            return Refl()


def sound(g: Nat, i: Nat, c: Nat, p: Nat, n: Nat, occurs: Occurs, h: Eq[eligible(g, i, c, p, n, occurs), True]) -> Eligible[g, i, c, p, n, occurs]:
    rest = band_right(header(g, i, c), 0 < n and clear(p + n, occurs), h)
    all_clear = band_right(0 < n, clear(p + n, occurs), rest)
    return Both(single(g, i, c, band_left(header(g, i, c), 0 < n and clear(p + n, occurs), h)), Both(
        band_left(0 < n, clear(p + n, occurs), rest),
        lambda j: lambda bound: absent(occurs(j), necessary(0, p + n, lambda arg: lambda k: not occurs(k), all_clear, j, bound)),
    ))


def complete(g: Nat, i: Nat, c: Nat, p: Nat, n: Nat, occurs: Occurs, h: Eligible[g, i, c, p, n, occurs]) -> Eq[eligible(g, i, c, p, n, occurs), True]:
    match h:
        case Both(shape, Both(nonempty, free)):
            return both(singleton(g, i, c, shape), both(
                nonempty, sufficient(0, p + n, lambda arg: lambda k: not occurs(k),
                                     lambda j: lambda bound: negative(occurs(j), free(j)(bound))),
            ))


def decide(g: Nat, i: Nat, c: Nat, p: Nat, n: Nat, occurs: Occurs) -> Dec[Eligible[g, i, c, p, n, occurs]]:
    return decided(
        eligible(g, i, c, p, n, occurs),
        lambda ok: Yes(sound(g, i, c, p, n, occurs, ok)),
        lambda no: No(lambda h: contradiction(trans(sym(no), complete(g, i, c, p, n, occurs, h)))),
    )


def recursive_field_is_refused(h: Eligible[1, 0, 1, 0, 1, lambda j: True]) -> Empty:
    match h:
        case Both(_, Both(_, free)):
            return contradiction(sym(free(0)(Refl())))
