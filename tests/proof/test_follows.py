"""``follows(...)`` proves an equation from given ones."""

from __future__ import annotations

import pytest

from tests.proof.support import check, rejects

IMPORT = "from pcc.proof.runtime import follows\n"


def accepted(tmp_path, source):
    return check(tmp_path, IMPORT + source)


def test_chains_symmetry_and_functions(tmp_path):
    accepted(tmp_path, """
def around(a: Nat, b: Nat, c: Nat, d: Nat, e: Eq[a, b], f: Eq[c, b], g: Eq[c, d]) -> Eq[a, d]:
    return follows(e, f, g)

def inside(a: Nat, b: Nat, f: Fn[Nat, Nat, Nat], e: Eq[a, b]) -> Eq[f(a)(suc(b)), f(b)(suc(a))]:
    return follows(e)

def powers(a: Nat, f: Fn[Nat, Nat], three: Eq[f(f(f(a))), a], five: Eq[f(f(f(f(f(a))))), a]) -> Eq[f(a), a]:
    return follows(three, five)

def written_twice(g: Fn[Fn[Nat, Nat], Nat], f: Fn[Nat, Nat], a: Nat, e: Eq[g(lambda x: f(x)), a]) -> Eq[a, g(f)]:
    return follows(e)

def nothing_needed(a: Nat) -> Eq[a + 0, a]:
    return follows()

def generic[A: Type](x: A, y: A, z: A, p: Eq[x, y], q: Eq[z, y]) -> Eq[x, z]:
    return follows(p, q)
""")


def test_computes_with_what_the_equations_say(tmp_path):
    accepted(tmp_path, """
def choose(b: Bool, x: Nat, y: Nat) -> Nat:
    match b:
        case True:
            return x
        case False:
            return y

def chosen(b: Bool, c: Bool, x: Nat, y: Nat, e: Eq[b, c], f: Eq[c, True]) -> Eq[choose(b, x, y), x]:
    return follows(e, f)

def counted(n: Nat, m: Nat, e: Eq[n, 2], f: Eq[m, n]) -> Eq[m * n, 4]:
    return follows(e, f)
""")


def test_applies_lemmas(tmp_path):
    accepted(tmp_path, """
def twice(f: Fn[Nat, Nat], n: Nat) -> Nat:
    return f(f(n))

def zero_left(n: Nat, step: Fn[Nat, Nat]) -> Eq[step(n), step(n)]:
    return Refl()

def back(n: Nat) -> Nat:
    return n + 0

def swap_add(a: Nat, b: Nat) -> Eq[a + b, b + a]:
    return add_comm(a, b)

def used(a: Nat, b: Nat, c: Nat) -> Eq[(a + b) * c, (b + a) * c]:
    return follows(swap_add)

def guarded(n: Nat, e: Eq[n, 3]) -> Eq[n + 1, 4]:
    return follows(e)

def needs(a: Nat, b: Nat, h: Eq[a, 5]) -> Eq[a + b, b + 5]:
    return follows(swap_add, h)

def on_condition(a: Nat, b: Nat, h: Eq[a, 5]) -> Eq[a + b, b + 5]:
    return follows(needs, h)
""".replace("\ndef twice", "\nfrom pcc.proof.arithmetic import add_comm\n\ndef twice", 1))


@pytest.mark.parametrize("claim, facts", [
    ("Eq[a, c]", "e"),
    ("Eq[f(a), a]", "e"),
    ("Eq[a, b]", "g"),  # f(a) = f(b) says nothing about a and b
    ("Eq[f(c), f(a)]", "e, g"),
])
def test_does_not_prove_what_does_not_follow(tmp_path, claim, facts):
    rejects(tmp_path, IMPORT + f"""
def wrong(a: Nat, b: Nat, c: Nat, f: Fn[Nat, Nat], e: Eq[a, b], g: Eq[f(a), f(b)]) -> {claim}:
    return follows({facts})
""", "do not make the two sides equal")


def test_a_lemma_whose_condition_is_not_met(tmp_path):
    rejects(tmp_path, IMPORT + """
def needs(a: Nat, h: Eq[a, 5]) -> Eq[a + 1, 6]:
    return follows(h)

def wrong(a: Nat) -> Eq[a + 1, 6]:
    return follows(needs)
""", "do not make the two sides equal")


def test_dependent_arguments_stay_as_they_are(tmp_path):
    """Replacing an index inside a dependent call would not be well typed."""
    rejects(tmp_path, IMPORT + """
def size[n: Nat](e: Eq[n, n]) -> Nat:
    return n if False else 0

def other(a: Nat, b: Nat, P: Fn[Nat, Type], f: Pi[Nat, lambda n: Fn[P(n), Nat]], e: Eq[a, b],
          x: P(a), y: P(b)) -> Eq[f(a)(x), f(b)(y)]:
    return follows(e)
""".replace("""
def size[n: Nat](e: Eq[n, n]) -> Nat:
    return n if False else 0
""", ""), "do not make the two sides equal")


def test_only_equations(tmp_path):
    rejects(tmp_path, IMPORT + "\ndef f(a: Nat, e: Eq[a, 0]) -> Nat:\n    return follows(e)\n", "not an equation")
    rejects(tmp_path, IMPORT + "\ndef f(a: Nat) -> Eq[a, 0]:\n    return follows(a)\n", "Nat is not an equation")


def test_a_lemma_that_makes_ever_larger_terms_stops(tmp_path):
    rejects(tmp_path, IMPORT + """
def grow(f: Fn[Nat, Nat], h: Pi[Nat, lambda n: Eq[f(n), f(suc(n))]], a: Nat) -> Eq[f(a), a]:
    return follows(h)
""", "do not (make|prove)")


@pytest.mark.parametrize("claim", ["Eq[a, b]", "Eq[f(a), b]"])
def test_a_proof_may_not_rest_on_itself(tmp_path, claim):
    rejects(tmp_path, IMPORT + f"""
def loop(a: Nat, b: Nat, f: Fn[Nat, Nat]) -> {claim}:
    return follows(loop)
""", "not structurally decreasing|do not make the two sides equal")
