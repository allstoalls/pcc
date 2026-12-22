"""``rewrite`` and the rule that type parameters have no run-time value."""

from __future__ import annotations

import importlib.util

from tests.proof.support import check, rejects

RULES = """
from pcc.proof.runtime import rewrite

class Path[a: Nat, b: Nat](Data):
    pass

@dataclass(frozen=True)
class Here[a: Nat](Path[a, a]):
    pass

def zero_add(n: Nat) -> Eq[add(0, n), n]:
    match n:
        case 0:
            return Refl()
        case _:
            return cong(suc, zero_add(n - 1))

"""


def test_rewrite_replaces_every_occurrence(tmp_path):
    session = check(
        tmp_path,
        RULES
        + """
def loop(n: Nat) -> Path[add(0, n), n]:
    return rewrite(zero_add(n), Here())

def both_sides(n: Nat) -> Path[suc(add(0, n)), suc(add(0, n))]:
    return rewrite(zero_add(n), Here[suc(n)]())
""",
    )
    assert session.kernel.idle


def test_rewrite_runs_as_its_second_argument(tmp_path):
    source = RULES + """
def loop(n: Nat) -> Path[add(0, n), n]:
    return rewrite(zero_add(n), Here())
"""
    check(tmp_path, source)
    spec = importlib.util.spec_from_file_location("sample_rewrite", tmp_path / "sample.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.loop(3) == module.Here()


def test_rewrite_goes_from_left_to_right_only(tmp_path):
    rejects(
        tmp_path,
        RULES
        + """
def loop(n: Nat) -> Path[add(0, n), n]:
    return rewrite(sym(zero_add(n)), Here())
""",
        "is required",
    )


def test_rewrite_needs_an_occurrence(tmp_path):
    rejects(
        tmp_path,
        RULES
        + """
def loop(n: Nat, m: Nat) -> Path[m, m]:
    return rewrite(zero_add(n), Here())
""",
        "rewrite finds no",
    )


def test_rewrite_needs_an_equation(tmp_path):
    rejects(
        tmp_path,
        RULES
        + """
def loop(n: Nat) -> Path[add(0, n), n]:
    return rewrite(n, Here())
""",
        "rewrite needs an equation",
    )


def test_rewrite_does_not_prove_the_rewritten_goal(tmp_path):
    rejects(
        tmp_path,
        RULES
        + """
def loop(n: Nat) -> Path[add(0, n), suc(n)]:
    return rewrite(zero_add(n), Here())
""",
        "is required",
    )


def test_rewrite_needs_a_known_goal(tmp_path):
    rejects(
        tmp_path,
        RULES
        + """
def loop(n: Nat) -> Nat:
    match rewrite(zero_add(n), Here()):
        case Here():
            return n
""",
        "is not known here",
    )


# -- type parameters have no value when Python runs ---------------------------

def test_a_type_parameter_cannot_be_returned(tmp_path):
    """The logic would answer ``3`` where Python answers a ``TypeVar``."""
    rejects(
        tmp_path,
        """
def leak[x: Nat](e: Eq[x, x]) -> Nat:
    return x
""",
        "x is a type parameter and has no value",
    )


def test_a_type_parameter_cannot_be_matched(tmp_path):
    rejects(
        tmp_path,
        """
def leak[x: Nat](e: Eq[x, x]) -> Bool:
    match x:
        case 0:
            return True
        case _:
            return False
""",
        "x is a type parameter and has no value",
    )


def test_a_type_parameter_cannot_be_a_witness(tmp_path):
    rejects(
        tmp_path,
        """
def leak[x: Nat](e: Eq[x, x]) -> Exists[Nat, lambda n: Eq[n, x]]:
    return Pair(x, Refl())
""",
        "x is a type parameter and has no value",
    )


def test_types_may_mention_type_parameters(tmp_path):
    check(
        tmp_path,
        """
def widen[x: Nat, A: Type](e: Eq[x, x], a: A) -> Exists[Nat, lambda n: Eq[n, n]]:
    return Pair[Nat, lambda n: Eq[n, n]](0, Refl())

def shadowed[x: Nat](e: Eq[x, x]) -> Fn[Nat, Nat]:
    return lambda x: x
""",
    )
