"""The constructor versus neutral branch of record conversion.

Only a saturated constructor of a declared record reaches this loop.
The callback compares argument i of the constructor (including parameters)
with projection j of the neutral (numbered from zero after the parameters).
"""
from __future__ import annotations
from pcc.proof.arithmetic import (
    band_left, band_right, both, le_antisym, le_refl, le_step, lt_false_le, lt_from_le, lt_suc_le, nat_eq_of_eq, nat_eq_true,
)
from pcc.proof.prelude import And, Both, Dec, Empty, Eq, No, Refl, Yes, decided, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, Pi, impossible, suc


def ready(record: Bool, params: Nat, count: Nat, supplied: Nat) -> Bool:
    return record and (0 < count and params + count == supplied)


type Saturated[record: Bool, params: Nat, count: Nat, supplied: Nat] = And[
    Eq[record, True], And[Eq[0 < count, True], Eq[params + count, supplied]]
]


def requirements(record: Bool, p: Nat, n: Nat, m: Nat, h: Eq[ready(record, p, n, m), True]) -> Saturated[record, p, n, m]:
    other = band_right(record, 0 < n and p + n == m, h)
    return Both(band_left(record, 0 < n and p + n == m, h), Both(
        band_left(0 < n, p + n == m, other), nat_eq_true(p + n, m, band_right(0 < n, p + n == m, other))
    ))


def allowed(record: Bool, p: Nat, n: Nat, m: Nat, h: Saturated[record, p, n, m]) -> Eq[ready(record, p, n, m), True]:
    match h:
        case Both(one, Both(nonempty, full)):
            return both(one, both(nonempty, nat_eq_of_eq(p + n, m, full)))


type Compare = Fn[Nat, Nat, Bool]


def scan(params: Nat, count: Nat, compare: Compare) -> Bool:
    ok = True
    for i in range(count):
        ok = ok and compare(params + i)(i)
    return ok


type Agreement[params: Nat, count: Nat, compare: Compare] = Pi[
    Nat, lambda i: Fn[Eq[i < count, True], Eq[compare(params + i)(i), True]]
]


def next_field(params: Nat, n: Nat, compare: Compare, i: Nat, e: Eq[i, n], last: Eq[compare(params + n)(n), True]) -> Eq[
    compare(params + i)(i), True
]:
    match e:
        case Refl():
            return last


def necessary(params: Nat, count: Nat, compare: Compare, ok: Eq[scan(params, count, compare), True], i: Nat, bound: Eq[i < count, True]) -> Eq[
    compare(params + i)(i), True
]:
    match count:
        case 0:
            return impossible(bound)
        case _:
            before = band_left(scan(params, count - 1, compare), compare(params + (count - 1))(count - 1), ok)
            last = band_right(scan(params, count - 1, compare), compare(params + (count - 1))(count - 1), ok)
            return decided(
                i < count - 1,
                lambda less: necessary(params, count - 1, compare, before, i, less),
                lambda end: next_field(params, count - 1, compare, i, le_antisym(
                    i, count - 1, lt_suc_le(i, count, bound), lt_false_le(i, count - 1, end)
                ), last),
            )


def sufficient(params: Nat, count: Nat, compare: Compare, fields: Agreement[params, count, compare]) -> Eq[scan(params, count, compare), True]:
    match count:
        case 0:
            return Refl()
        case _:
            return both(
                sufficient(params, count - 1, compare, lambda i: lambda lt: fields(i)(lt_from_le(
                    i, count, le_step(suc(i), count - 1, lt_suc_le(i, count - 1, lt))
                ))),
                fields(count - 1)(lt_from_le(count - 1, count, le_refl(count))),
            )


def contradiction(e: Eq[False, True]) -> Empty:
    return impossible(e)


def decide_fields(p: Nat, n: Nat, compare: Compare) -> Dec[Agreement[p, n, compare]]:
    return decided(
        scan(p, n, compare),
        lambda ok: Yes(lambda i: lambda bound: necessary(p, n, compare, ok, i, bound)),
        lambda no: No(lambda all_fields: contradiction(trans(sym(no), sufficient(p, n, compare, all_fields)))),
    )
