"""A case distinction inside a function shows a proof what it waits for."""

from __future__ import annotations

from tests.proof.support import check, normal_form, rejects

PROGRAM = """
from pcc.proof.runtime import rewrite

def smaller(x: Nat, y: Nat) -> Nat:
    if x < y:
        return x
    return y

def count_down(x: Nat, limit: Nat) -> Nat:
    match x:
        case 0:
            return 0
        case _:
            if x == limit:
                return x
            if x < limit:
                return suc(count_down(x - 1, limit))
            return count_down(x - 1, limit)
"""


def test_the_same_condition_splits_the_proof(tmp_path):
    check(tmp_path, PROGRAM + """
def smaller_is_one(x: Nat, y: Nat) -> Or[Eq[smaller(x, y), x], Eq[smaller(x, y), y]]:
    if x < y:
        return Inl(Refl())
    return Inr(Refl())

def smaller_given(x: Nat, y: Nat, e: Eq[x < y, True]) -> Eq[smaller(x, y), x]:
    return rewrite(e, Refl())

def stops(x: Nat, limit: Nat, e: Eq[suc(x) == limit, True]) -> Eq[count_down(suc(x), limit), suc(x)]:
    return rewrite(e, Refl())
""")


def test_cases_inside_cases(tmp_path):
    check(tmp_path, PROGRAM + """
def step(x: Nat, limit: Nat, a: Eq[suc(x) == limit, False], b: Eq[suc(x) < limit, True]) -> Eq[
    count_down(suc(x), limit), suc(count_down(x, limit))
]:
    return rewrite(a, rewrite(b, Refl()))

def never_more(x: Nat, limit: Nat) -> Eq[count_down(x, limit) <= x, True]:
    match x:
        case 0:
            return Refl()
        case _:
            if x == limit:
                return le_refl(x)
            if x < limit:
                return never_more(x - 1, limit)
            return le_step(count_down(x - 1, limit), x - 1, never_more(x - 1, limit))
""".replace("def step", "from pcc.proof.arithmetic import le_refl, le_step\n\ndef step"))


def test_the_program_still_computes(tmp_path):
    session = check(tmp_path, PROGRAM + """
counted: Nat = count_down(7, 5)
least: Nat = smaller(4, 3)
""")
    assert normal_form(session, "sample", "counted") == "5"
    assert normal_form(session, "sample", "least") == "3"


def test_arguments_that_only_shrink_together(tmp_path):
    """The helper loses that a matched argument is unchanged, so the plain form is used."""
    check(tmp_path, """
def both(x: Nat, y: Nat) -> Nat:
    match x, y:
        case (0, _):
            return y
        case (_, 0):
            return both(x - 1, 1)
        case (_, _):
            if x < y:
                return both(x - 1, both(x, y - 1))
            return suc(both(x, y - 1))
""")


def test_a_dependent_result(tmp_path):
    check(tmp_path, """
from pcc.proof.runtime import rewrite

def Shown(b: Bool) -> Type:
    if b:
        return Nat
    return Bool

def value(x: Nat, y: Nat) -> Shown(x < y):
    if x < y:
        return y
    return False

def value_given(x: Nat, y: Nat, e: Eq[x < y, True]) -> Eq[smaller_or(x, y), y]:
    return rewrite(e, Refl())

""".replace("def value_given", """def smaller_or(x: Nat, y: Nat) -> Nat:
    match x < y, y == 3:
        case (True, _):
            return y
        case (False, True):
            return 3
        case (False, False):
            return x

def value_given"""))


def test_a_hole_after_a_case_distinction_lists_every_name(tmp_path):
    rejects(tmp_path, PROGRAM + """
def open_(x: Nat, y: Nat) -> Eq[smaller(x, y), x]:
    if x < y:
        return Refl()
    return ...
""", "1 place is still to be written")


def test_a_case_impossible_in_one_copy_of_a_shared_body(tmp_path):
    """The body of ``case _`` is used for 0 and for a successor."""
    check(tmp_path, """
class Small[n: Nat](Data):
    pass

@dataclass(frozen=True)
class Zero(Small[0]):
    pass

@dataclass(frozen=True)
class One(Small[1]):
    pass

def told(b: Bool, n: Nat, s: Small[n]) -> Nat:
    match b, n:
        case (True, 0):
            return 7
        case (_, _):
            match s:
                case Zero():
                    return 0
                case One():
                    return 1
""")


def test_a_case_impossible_in_every_copy_is_still_refused(tmp_path):
    rejects(tmp_path, """
class Small[n: Nat](Data):
    pass

@dataclass(frozen=True)
class Zero(Small[0]):
    pass

@dataclass(frozen=True)
class One(Small[1]):
    pass

def told(b: Bool, s: Small[0]) -> Nat:
    match b:
        case _:
            match s:
                case Zero():
                    return 0
                case One():
                    return 1
""", "case One is impossible here; remove it")
