"""Implicit arguments that are families: ``P`` in ``P(n)``."""

from __future__ import annotations

import pytest

from tests.proof.support import check, normal_form, rejects

IMPORT = '''
def nat_ind[P: Fn[Nat, Type]](z: P(0), s: Pi[Nat, lambda n: Fn[P(n), P(suc(n))]], n: Nat) -> P(n):
    match n:
        case 0:
            return z
        case _:
            return s(n - 1)(nat_ind(z, s, n - 1))

def move[A: Type, P: Fn[A, Type], x: A, y: A](e: Eq[x, y], p: P(x)) -> P(y):
    match e:
        case Refl():
            return p

def at[A: Type, P: Fn[A, Type]](h: Pi[A, lambda x: P(x)], a: A) -> P(a):
    return h(a)

def pair_of[A: Type, P: Fn[A, Type]](a: A, p: P(a)) -> Exists[A, P]:
    return Pair(a, p)

def both_at[A: Type, B: Type, R: Fn[A, B, Type]](h: Pi[A, lambda x: Pi[B, lambda y: R(x)(y)]], a: A, b: B) -> R(a)(b):
    return h(a)(b)
'''


def test_a_family_with_its_first_arguments_is_a_function(tmp_path):
    source = """
class Le[a: Nat, b: Nat](Data):
    pass

@dataclass(frozen=True)
class Same[a: Nat](Le[a, a]):
    pass

def every(P: Fn[Nat, Type]) -> Type:
    return Pi[Nat, lambda n: P(n)]

def itself(h: every(Le[3])) -> Le[3, 5]:
    return h(5)
"""
    check(tmp_path, source)
    rejects(tmp_path, source + "\ndef f(h: Le[3]) -> Nat:\n    return 0\n", "Le.*type|required")


def test_a_lambda_where_any_type_would_do(tmp_path):
    session = check(tmp_path, """
def same[A: Type](x: A) -> A:
    return x

four: Nat = same(lambda x: x + 1)(3)
seven: Nat = same(lambda x: lambda y: x + y)(3)(4)
""")
    assert normal_form(session, "sample", "four") == "4"
    assert normal_form(session, "sample", "seven") == "7"
    rejects(tmp_path, """
def same[A: Type](x: A) -> A:
    return x

def f(n: Nat) -> Nat:
    return same(lambda x: x)(True)
""", "required")


def test_families_are_found(tmp_path):
    session = check(tmp_path, IMPORT + """
def left_zero(n: Nat) -> Eq[0 + n, n]:
    return nat_ind(Refl(), lambda k: lambda p: cong(suc, p), n)

def doubled(a: Nat, b: Nat, e: Eq[a, b], p: Eq[a * 2, 4]) -> Eq[b * 2, 4]:
    return move(e, p)

def somewhere(h: Eq[1 + 0, 1]) -> Exists[Nat, lambda n: Eq[n, 1]]:
    return pair_of(1, h)

def not_only_variables(h: Pi[Nat, lambda x: Eq[x, x + 0]], a: Nat) -> Eq[a * 2, a * 2 + 0]:
    return at(h, a * 2)

def two(h: Pi[Nat, lambda x: Pi[Nat, lambda y: Eq[x + y, y + x]]], a: Nat) -> Eq[a + 3, 3 + a]:
    return both_at(h, a, 3)

def total(n: Nat) -> Nat:
    return nat_ind(0, lambda k: lambda m: m + k, n)

ten: Nat = total(5)
""")
    assert normal_form(session, "sample", "ten") == "10"


@pytest.mark.parametrize("source", [
    # The family found from ``h`` does not give this result.
    "def f(h: Pi[Nat, lambda x: Eq[x, x]], a: Nat) -> Eq[a, 0]:\n    return at(h, a)\n",
    "def f(a: Nat, b: Nat, e: Eq[a, b], p: Eq[a, 4]) -> Eq[b, 5]:\n    return move(e, p)\n",
    "def f(n: Nat) -> Eq[n, 0]:\n    return nat_ind(Refl(), lambda k: lambda p: p, n)\n",
    "def f(n: Nat) -> Eq[n, 0]:\n    return nat_ind(Refl(), lambda k: lambda p: Refl(), n)\n",
])
def test_a_family_does_not_make_a_wrong_proof(tmp_path, source):
    rejects(tmp_path, IMPORT + source, "required|cannot decide")


def test_an_argument_found_under_a_lambda_keeps_its_variable(tmp_path):
    """It used to name whatever stood at the same depth where the type was used."""
    check(tmp_path, """
def same[A: Type](x: A) -> A:
    return x

def shown(n: Nat) -> Type:
    return Exists[Fn[Nat, Nat], lambda f: And[Eq[f, lambda k: same(k)], Exists[Nat, lambda m: Eq[f(m), n]]]]

def there(n: Nat) -> shown(n):
    return Pair(lambda k: k, Both(Refl(), Pair(n, Refl())))

class In[p: Nat, l: List[Nat]](Data):
    pass

@dataclass(frozen=True)
class Later[p: Nat, q: Nat, rest: List[Nat]](In[p, Cons(q, rest)]):
    where: In[p, rest]

class Over[l: List[Nat], up: Pi[Nat, lambda p: Fn[In[p, l], Nat]]](Data):
    pass

def stated(q: Nat, rest: List[Nat], up: Pi[Nat, lambda p: Fn[In[p, Cons(q, rest)], Nat]]) -> Type:
    return Exists[Over[rest, lambda p: lambda i: up(p)(Later(i))], lambda one: Exists[
        Over[rest, lambda p: lambda i: up(p)(Later(i))], lambda two: Eq[one, two]
    ]]
""")


def test_an_absurd_case_under_lambdas_whose_types_were_found(tmp_path):
    check(tmp_path, """
class Reach[A: Type, Less: Fn[A, A, Type], x: A](Data):
    pass

@dataclass(frozen=True)
class Under[A: Type, Less: Fn[A, A, Type], x: A](Reach[A, Less, x]):
    each: Pi[A, lambda y: Fn[Less(y)(x), Reach[A, Less, y]]]

def nothing_less(x: Nat) -> Reach[Nat, lambda y: lambda z: Empty, x]:
    return Under(lambda y: lambda less: Under(lambda z: lambda more: absurd(more)))
""")


def test_levels_found_inside_the_type_of_a_bound_variable(tmp_path):
    """The kernel used to be asked about a variable whose type had an open level."""
    check(tmp_path, """
from pcc.proof.runtime import Level

class Box[u: Level, I: Type[u]](Data):
    pass

@dataclass(frozen=True)
class IsBox[u: Level, I: Type[u]](Box[I]):
    S: Type[u]
    P: Fn[S, Type[u]]

def first[u: Level, A: Type[u], B: Fn[A, Type[u]]](x: Exists[A, B]) -> A:
    match x:
        case Pair(a, _):
            return a

def both[u: Level, I: Type[u]](b: Box[I], c: Box[I]) -> Box[I]:
    return IsBox(Exists[b.S, lambda _: c.S], lambda s: b.P(first(s)))
""")


def test_a_waiting_comparison_gets_its_least_level(tmp_path):
    check(tmp_path, """
from pcc.proof.runtime import Level

def picked[u: Level](low: Fn[Nat, Type[u]], i: Nat, d: Dec[Eq[i, 0]]) -> Type[u + 1]:
    match d:
        case Yes(_):
            return Type[u]
        case No(_):
            return low(i)

def apart(i: Nat, e: Eq[suc(i), 0]) -> Empty:
    return impossible(e)

def tested(i: Nat) -> Dec[Eq[i, 0]]:
    match i:
        case 0:
            return Yes(Refl())
        case _:
            return No(lambda e: apart(i - 1, e))

def raised[u: Level](low: Fn[Nat, Type[u]], i: Nat) -> Type[u + 1]:
    return picked(low, i, tested(i))

def same[u: Level](low: Fn[Nat, Type[u]], i: Nat, h: raised(low, i)) -> raised(low, i):
    return h

def twice[u: Level](low: Fn[Nat, Type[u]]) -> Pi[Nat, lambda i: Fn[raised(low, i), raised(low, i)]]:
    return lambda i: lambda h: same(low, i, h)
""")
