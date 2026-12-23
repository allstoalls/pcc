"""Checked facts about addition, multiplication and order on natural numbers."""

from __future__ import annotations

from pcc.proof.prelude import Eq, Refl, band, bor, decided, monus, sym, trans
from pcc.proof.runtime import Bool, Fn, Nat, impossible, suc


# -- equations -------------------------------------------------------------------

def cong_suc[a: Nat, b: Nat](e: Eq[a, b]) -> Eq[suc(a), suc(b)]:
    match e:
        case Refl():
            return Refl()


def zero_add(n: Nat) -> Eq[0 + n, n]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong_suc(zero_add(n - 1))


def suc_add(m: Nat, n: Nat) -> Eq[suc(m) + n, suc(m + n)]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong_suc(suc_add(m, n - 1))


def add_comm(m: Nat, n: Nat) -> Eq[m + n, n + m]:
    match n:
        case 0:
            return sym(zero_add(m))
        case _:
            return trans(cong_suc(add_comm(m, n - 1)), sym(suc_add(n - 1, m)))


def add_assoc(a: Nat, b: Nat, c: Nat) -> Eq[(a + b) + c, a + (b + c)]:
    match c:
        case 0:
            return Refl()
        case _:
            return cong_suc(add_assoc(a, b, c - 1))


def add_cong_right(a: Nat, b: Nat, c: Nat, e: Eq[b, c]) -> Eq[a + b, a + c]:
    match e:
        case Refl():
            return Refl()


def both[x: Bool, y: Bool](p: Eq[x, True], q: Eq[y, True]) -> Eq[band(x, y), True]:
    match p:
        case Refl():
            return q


# -- order -----------------------------------------------------------------------

def le_refl(n: Nat) -> Eq[n <= n, True]:
    match n:
        case 0:
            return Refl()
        case _:
            return le_refl(n - 1)


def le_trans(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True], q: Eq[b <= c, True]) -> Eq[a <= c, True]:
    match a:
        case 0:
            return Refl()
        case _:
            match b:
                case 0:
                    return impossible(p)
                case _:
                    match c:
                        case 0:
                            return impossible(q)
                        case _:
                            return le_trans(a - 1, b - 1, c - 1, p, q)


def le_rewrite_right(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True], e: Eq[b, c]) -> Eq[a <= c, True]:
    match e:
        case Refl():
            return p


def le_rewrite_left(a: Nat, b: Nat, c: Nat, p: Eq[a <= c, True], e: Eq[a, b]) -> Eq[b <= c, True]:
    match e:
        case Refl():
            return p


def le_step(a: Nat, b: Nat, p: Eq[a <= b, True]) -> Eq[a <= suc(b), True]:
    match a:
        case 0:
            return Refl()
        case _:
            match b:
                case 0:
                    return impossible(p)
                case _:
                    return le_step(a - 1, b - 1, p)


def le_flip(a: Nat, b: Nat, p: Eq[a <= b, False]) -> Eq[b <= a, True]:
    match a:
        case 0:
            return impossible(p)
        case _:
            match b:
                case 0:
                    return Refl()
                case _:
                    return le_flip(a - 1, b - 1, p)


def le_add(a: Nat, b: Nat) -> Eq[a <= a + b, True]:
    match b:
        case 0:
            return le_refl(a)
        case _:
            return le_step(a, a + (b - 1), le_add(a, b - 1))


def le_add_left(a: Nat, b: Nat) -> Eq[b <= a + b, True]:
    match b:
        case 0:
            return Refl()
        case _:
            return le_add_left(a, b - 1)


def add_mono_left(a: Nat, b: Nat, c: Nat, p: Eq[a <= b, True]) -> Eq[a + c <= b + c, True]:
    match c:
        case 0:
            return p
        case _:
            return add_mono_left(a, b, c - 1, p)


def add_mono_right(a: Nat, c: Nat, d: Nat, q: Eq[c <= d, True]) -> Eq[a + c <= a + d, True]:
    match c:
        case 0:
            return le_add(a, d)
        case _:
            match d:
                case 0:
                    return impossible(q)
                case _:
                    return add_mono_right(a, c - 1, d - 1, q)


def add_mono(
    a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a <= b, True], q: Eq[c <= d, True]
) -> Eq[a + c <= b + d, True]:
    return le_trans(a + c, b + c, b + d, add_mono_left(a, b, c, p), add_mono_right(b, c, d, q))


def mul_mono(
    a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a <= b, True], q: Eq[c <= d, True]
) -> Eq[a * c <= b * d, True]:
    match c:
        case 0:
            return Refl()
        case _:
            match d:
                case 0:
                    return impossible(q)
                case _:
                    return add_mono(a * (c - 1), b * (d - 1), a, b, mul_mono(a, b, c - 1, d - 1, p, q), p)


def mul_mono_right(a: Nat, c: Nat, d: Nat, q: Eq[c <= d, True]) -> Eq[a * c <= a * d, True]:
    match c:
        case 0:
            return Refl()
        case _:
            match d:
                case 0:
                    return impossible(q)
                case _:
                    return add_mono(a * (c - 1), a * (d - 1), a, a, mul_mono_right(a, c - 1, d - 1, q), le_refl(a))


def lt_suc_le(i: Nat, n: Nat, p: Eq[i < n, True]) -> Eq[suc(i) <= n, True]:
    match n:
        case 0:
            return impossible(p)
        case _:
            match i:
                case 0:
                    return Refl()
                case _:
                    return lt_suc_le(i - 1, n - 1, p)


def not_lt(n: Nat, i: Nat, p: Eq[n <= i, True]) -> Eq[not (i < n), True]:
    match n:
        case 0:
            return Refl()
        case _:
            match i:
                case 0:
                    return impossible(p)
                case _:
                    return not_lt(n - 1, i - 1, p)


def lt_from_le(i: Nat, n: Nat, p: Eq[suc(i) <= n, True]) -> Eq[i < n, True]:
    match n:
        case 0:
            return impossible(p)
        case _:
            match i:
                case 0:
                    return Refl()
                case _:
                    return lt_from_le(i - 1, n - 1, p)


def lt_false_le(i: Nat, n: Nat, p: Eq[i < n, False]) -> Eq[n <= i, True]:
    match n:
        case 0:
            return Refl()
        case _:
            match i:
                case 0:
                    return impossible(p)
                case _:
                    return lt_false_le(i - 1, n - 1, p)


def le_false_lt(a: Nat, b: Nat, p: Eq[a <= b, False]) -> Eq[suc(b) <= a, True]:
    match a:
        case 0:
            return impossible(p)
        case _:
            match b:
                case 0:
                    return Refl()
                case _:
                    return le_false_lt(a - 1, b - 1, p)


def le_false(a: Nat, b: Nat, p: Eq[suc(b) <= a, True]) -> Eq[a <= b, False]:
    match a:
        case 0:
            return impossible(p)
        case _:
            match b:
                case 0:
                    return Refl()
                case _:
                    return le_false(a - 1, b - 1, p)


def lt_false(i: Nat, n: Nat, p: Eq[n <= i, True]) -> Eq[i < n, False]:
    match n:
        case 0:
            return Refl()
        case _:
            match i:
                case 0:
                    return impossible(p)
                case _:
                    return lt_false(i - 1, n - 1, p)


def le_antisym(a: Nat, b: Nat, p: Eq[a <= b, True], q: Eq[b <= a, True]) -> Eq[a, b]:
    match a:
        case 0:
            match b:
                case 0:
                    return Refl()
                case _:
                    return impossible(q)
        case _:
            match b:
                case 0:
                    return impossible(p)
                case _:
                    return cong_suc(le_antisym(a - 1, b - 1, p, q))


def le_of_eq(a: Nat, b: Nat, e: Eq[a, b]) -> Eq[a <= b, True]:
    match e:
        case Refl():
            return le_refl(a)


def nat_eq_true(a: Nat, b: Nat, p: Eq[a == b, True]) -> Eq[a, b]:
    match a:
        case 0:
            match b:
                case 0:
                    return Refl()
                case _:
                    return impossible(p)
        case _:
            match b:
                case 0:
                    return impossible(p)
                case _:
                    return cong_suc(nat_eq_true(a - 1, b - 1, p))


def nat_eq_refl(a: Nat) -> Eq[a == a, True]:
    match a:
        case 0:
            return Refl()
        case _:
            return nat_eq_refl(a - 1)


def nat_eq_of_eq(a: Nat, b: Nat, e: Eq[a, b]) -> Eq[a == b, True]:
    match e:
        case Refl():
            return nat_eq_refl(a)


def add_cong(a: Nat, b: Nat, c: Nat, d: Nat, p: Eq[a, b], q: Eq[c, d]) -> Eq[a + c, b + d]:
    match p, q:
        case (Refl(), Refl()):
            return Refl()


def add_swap(a: Nat, b: Nat, c: Nat, d: Nat) -> Eq[(a + b) + (c + d), (a + c) + (b + d)]:
    match d:
        case 0:
            return trans(
                add_assoc(a, b, c),
                trans(add_cong_right(a, b + c, c + b, add_comm(b, c)), sym(add_assoc(a, c, b))),
            )
        case _:
            return cong_suc(add_swap(a, b, c, d - 1))


def zero_mul(n: Nat) -> Eq[0 * n, 0]:
    match n:
        case 0:
            return Refl()
        case _:
            return zero_mul(n - 1)


def one_mul(n: Nat) -> Eq[1 * n, n]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong_suc(one_mul(n - 1))


def mul_add(k: Nat, a: Nat, b: Nat) -> Eq[k * (a + b), k * a + k * b]:
    match b:
        case 0:
            return Refl()
        case _:
            return trans(
                add_cong(k * (a + (b - 1)), k * a + k * (b - 1), k, k, mul_add(k, a, b - 1), Refl()),
                add_assoc(k * a, k * (b - 1), k),
            )


def add_mul(a: Nat, b: Nat, x: Nat) -> Eq[(a + b) * x, a * x + b * x]:
    match x:
        case 0:
            return Refl()
        case _:
            return trans(
                add_cong(
                    (a + b) * (x - 1), a * (x - 1) + b * (x - 1), a + b, a + b,
                    add_mul(a, b, x - 1), Refl(),
                ),
                add_swap(a * (x - 1), b * (x - 1), a, b),
            )


def mul_assoc(k: Nat, c: Nat, x: Nat) -> Eq[(k * c) * x, k * (c * x)]:
    match x:
        case 0:
            return Refl()
        case _:
            return trans(
                add_cong(
                    (k * c) * (x - 1), k * (c * (x - 1)), k * c, k * c, mul_assoc(k, c, x - 1), Refl()
                ),
                sym(mul_add(k, c * (x - 1), c)),
            )


def suc_mul(a: Nat, b: Nat) -> Eq[suc(a) * b, a * b + b]:
    return trans(add_mul(a, 1, b), add_cong_right(a * b, 1 * b, b, one_mul(b)))


def mul_comm(a: Nat, b: Nat) -> Eq[a * b, b * a]:
    match b:
        case 0:
            return sym(zero_mul(a))
        case _:
            return trans(
                add_cong(a * (b - 1), (b - 1) * a, a, a, mul_comm(a, b - 1), Refl()),
                sym(suc_mul(b - 1, a)),
            )


def suc_le_self(n: Nat, p: Eq[suc(n) <= n, True]) -> Eq[True, False]:
    match n:
        case 0:
            return impossible(p)
        case _:
            return suc_le_self(n - 1, p)


def band_left(a: Bool, b: Bool, p: Eq[band(a, b), True]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(p)


def band_right(a: Bool, b: Bool, p: Eq[band(a, b), True]) -> Eq[b, True]:
    match a:
        case True:
            return p
        case False:
            return impossible(p)


def not_true(a: Bool, p: Eq[not a, True]) -> Eq[a, False]:
    match a:
        case True:
            return impossible(p)
        case False:
            return Refl()


def not_false(a: Bool, p: Eq[not a, False]) -> Eq[a, True]:
    match a:
        case True:
            return Refl()
        case False:
            return impossible(p)


def not_of_true(a: Bool, p: Eq[a, True]) -> Eq[not a, False]:
    match p:
        case Refl():
            return Refl()


def not_of_false(a: Bool, p: Eq[a, False]) -> Eq[not a, True]:
    match p:
        case Refl():
            return Refl()


def bor_left(a: Bool, b: Bool, p: Eq[bor(a, b), False]) -> Eq[a, False]:
    match a:
        case True:
            return p
        case False:
            return Refl()


def bor_right(a: Bool, b: Bool, p: Eq[bor(a, b), False]) -> Eq[b, False]:
    match a:
        case True:
            return impossible(p)
        case False:
            return p


def above_zero(n: Nat, p: Eq[n == 0, False]) -> Eq[1 <= n, True]:
    match n:
        case 0:
            return impossible(p)
        case _:
            return Refl()


def above_zero_left(n: Nat, p: Eq[0 == n, False]) -> Eq[1 <= n, True]:
    match n:
        case 0:
            return impossible(p)
        case _:
            return Refl()


def monus_enough(a: Nat, b: Nat) -> Eq[a <= monus(a, b) + b, True]:
    match a, b:
        case (_, 0):
            return le_refl(a)
        case (0, _):
            return Refl()
        case (_, _):
            return monus_enough(a - 1, b - 1)


def monus_at_most(a: Nat, b: Nat) -> Eq[monus(a, b) <= a, True]:
    match a, b:
        case (_, 0):
            return le_refl(a)
        case (0, _):
            return Refl()
        case (_, _):
            return le_step(monus(a - 1, b - 1), a - 1, monus_at_most(a - 1, b - 1))


def monus_back(a: Nat, b: Nat, p: Eq[b <= a, True]) -> Eq[a, monus(a, b) + b]:
    match a, b:
        case (_, 0):
            return Refl()
        case (0, _):
            return impossible(p)
        case (_, _):
            return cong_suc(monus_back(a - 1, b - 1, p))


def band_told(a: Bool, b: Fn[Eq[a, True], Bool], no: Fn[Eq[a, False], Bool], p: Eq[band(a, decided(a, b, no)), True]) -> Eq[
    b(band_left(a, decided(a, b, no), p)), True
]:
    """The right side of ``a and b``, which may use that ``a`` holds."""
    match a:
        case True:
            return p
        case False:
            return impossible(p)


def bor_told(a: Bool, yes: Fn[Eq[a, True], Bool], b: Fn[Eq[a, False], Bool], p: Eq[bor(a, decided(a, yes, b)), False]) -> Eq[
    b(bor_left(a, decided(a, yes, b), p)), False
]:
    match a:
        case True:
            return impossible(p)
        case False:
            return p
