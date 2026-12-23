"""The library: what its programs compute in Python, and proofs that use it."""

import math
import random

import pytest

from pcc.proof import division, lists, numbers, ring, sorting, strings
from pcc.proof.prelude import Refl

from .support import check, normal_form


def test_programs_compute_in_python():
    chance = random.Random(1)
    for _ in range(300):
        a, b = chance.randrange(200), chance.randrange(1, 40)
        assert numbers.gcd(a, b) == math.gcd(a, b)
        assert (division.div(a, b), division.mod(a, b)) == divmod(a, b)
        assert numbers.power(b, a % 6) == b ** (a % 6)
        xs = [chance.randrange(9) for _ in range(a % 12)]
        ys = [chance.randrange(9) for _ in range(b % 7)]
        i, j = a % 5, b % 9
        assert sorting.merge_sort(xs) == sorted(xs)
        assert sorting.count(3, xs) == xs.count(3)
        assert lists.append(xs, ys) == xs + ys
        assert lists.dropped(xs, i) == xs[i:] and lists.taken(xs, j) == xs[:j]
        assert lists.numbered(xs, i) == list(enumerate(xs, i)) and lists.zipped(xs, ys) == list(zip(xs, ys))
        assert lists.total(xs) == sum(xs) and lists.same(xs, ys) == (xs == ys)
        assert lists.between(i, j) == list(range(i, i + j))
        assert lists.reversed_onto(xs, ys) == xs[::-1] + ys
        s, t = "".join(chr(97 + x) for x in xs), "é" * i
        assert strings.joined(s, t) == s + t and strings.size(t) == len(t)
        assert strings.part(s, i, j) == s[i:j] and strings.letters(s) == list(s)


def test_theorems_run_in_python():
    """A proof is a program too, and Python computes it where a function calls it."""
    assert division.division(17, 5, Refl()) == Refl()
    assert numbers.gcd_divides(12, 18).left == numbers.Multiple(2, Refl())
    assert numbers.gcd_divides(12, 18).right == numbers.Multiple(3, Refl())
    assert sorting.merge_sort_sorted([3, 1, 2]) == Refl()
    assert sorting.merge_sort_count(1, [3, 1, 2]) == Refl()
    product = ring.Times(ring.At(0), ring.At(1))
    assert ring.ring_equal(product, ring.Times(ring.At(1), ring.At(0)), [3, 4], Refl()) == Refl()


USES = {
    "gcd": """
from pcc.proof.numbers import Divides, divides_greatest, gcd, gcd_divides
from pcc.proof.prelude import And, Eq, Refl
from pcc.proof.runtime import Nat

def common(d: Nat, a: Nat, b: Nat, p: Divides[d, a], q: Divides[d, b]) -> Divides[d, gcd(a, b)]:
    return divides_greatest(d, a, b, p, q)

r: Nat = gcd(84, 36)
""",
    "sort": """
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat, linear
from pcc.proof.sorting import count, merge_sort, merge_sort_count, merge_sort_sorted, sorted_up

def twice_sorted(xs: list[Nat]) -> Eq[sorted_up(merge_sort(merge_sort(xs))), True]:
    return merge_sort_sorted(merge_sort(xs))

def kept(x: Nat, xs: list[Nat]) -> Eq[count(x, merge_sort(merge_sort(xs))), count(x, xs)]:
    return linear(merge_sort_count(x, merge_sort(xs)), merge_sort_count(x, xs))

r: list[Nat] = merge_sort([5, 2, 9, 1, 5])
""",
    "induction": """
from pcc.proof.induction import by_size
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Fn, Nat, Pi, linear

def halvings(n: Nat) -> Nat:
    return by_size(
        lambda n: lambda smaller: smaller(n // 2)(linear()) + 1 if n > 0 else 0, n
    )

r: Nat = halvings(20)
""",
    "quotient": """
from pcc.proof.numbers import division_unique
from pcc.proof.prelude import And, Eq
from pcc.proof.runtime import Nat, linear

def seven(n: Nat) -> And[Eq[(7 * n + 3) // 7, n], Eq[(7 * n + 3) % 7, 3]]:
    return division_unique(7 * n + 3, 7, n, 3, linear(), linear(), linear())

r: Nat = (7 * 5 + 3) // 7
""",
}
EXPECTED = {"gcd": "12", "sort": "[1, 2, 5, 5, 9]", "induction": "5", "quotient": "5"}


@pytest.mark.parametrize("name", USES)
def test_proofs_use_it(tmp_path, name):
    session = check(tmp_path, USES[name], header=False)
    assert normal_form(session, "sample", "r") == EXPECTED[name]
