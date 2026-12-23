"""Local names, field projections, mutual recursion and nested families."""

from __future__ import annotations

import importlib.util

import pytest

from tests.proof.support import check, normal_form, rejects


def run(tmp_path, name="sample"):
    """Import the checked module with CPython."""
    spec = importlib.util.spec_from_file_location(f"run_{name}", tmp_path / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# -- local names -------------------------------------------------------------

def test_a_local_name_stands_for_its_value(tmp_path):
    session = check(
        tmp_path,
        """
def twice(n: Nat) -> Nat:
    double = n + n
    result: Nat = double + 1
    return result

def transparent(n: Nat) -> Eq[twice(n), n + n + 1]:
    m = n + n
    e: Eq[m + 1, n + n + 1] = Refl()
    return e

SEVEN: Nat = twice(3)
""",
    )
    assert normal_form(session, "sample", "SEVEN") == "7"
    assert run(tmp_path).SEVEN == 7


def test_a_local_name_can_be_matched(tmp_path):
    check(
        tmp_path,
        """
def swap[A: Type, B: Type](p: And[A, B]) -> And[B, A]:
    q = p
    match q:
        case Both(a, b):
            return Both(b, a)

def nonzero(n: Nat) -> Bool:
    m = n + n
    match m:
        case 0:
            return False
        case _:
            return True

IS: Bool = nonzero(2)
""",
    )
    assert run(tmp_path).IS is True


def test_recursion_through_a_local_name_is_accepted(tmp_path):
    check(
        tmp_path,
        """
def total(n: Nat) -> Nat:
    match n:
        case 0:
            return 0
        case _:
            below = total(n - 1)
            return below + n
""",
    )


@pytest.mark.parametrize(
    ("source", "message"),
    [
        # Python would run the call although nothing uses the name.
        ("def f(n: Nat) -> Nat:\n    unused = f(n)\n    return 0\n", "not structurally decreasing"),
        ("def f(n: Nat) -> Nat:\n    m: Bool = n\n    return 0\n", "is required"),
        ("def f(n: Nat) -> Nat:\n    n = True\n    return n\n", "is required"),
        ("def f[x: Nat](e: Eq[x, x]) -> Nat:\n    x = 3\n    return x\n", "is a type parameter"),
        ("def f(n: Nat) -> Nat:\n    m = n\n", "does not return a value"),
        ("def f(n: Nat) -> Nat:\n    g = lambda x: x\n    return g(n)\n", "needs its type"),
        ("def f[x: Nat](e: Eq[x, x]) -> Nat:\n    y = x\n    return y\n", "has no value"),
    ],
)
def test_local_names_are_checked(tmp_path, source, message):
    rejects(tmp_path, source, message)


def test_a_captured_name_cannot_be_bound_again(tmp_path):
    """The logic keeps the old ``n``; Python's lambda would see the new one."""
    rejects(
        tmp_path,
        """
def late(p: Nat) -> Nat:
    match p:
        case n:
            get: Fn[Nat, Nat] = lambda _: n
            match 5 + p:
                case n:
                    return get(0)
""",
        "a lambda above refers to n",
    )


def test_a_name_captured_by_a_matched_lambda_cannot_be_bound_again(tmp_path):
    rejects(
        tmp_path,
        """
def late(n: Nat) -> Nat:
    match Both[Fn[Nat, Nat], Nat](lambda _: n, 0):
        case Both(get, n):
            return get(0)
""",
        "a lambda above refers to n",
    )


def test_a_local_name_hides_the_module_name_everywhere(tmp_path):
    """Python raises UnboundLocalError where the logic would call ``helper``."""
    rejects(
        tmp_path,
        """
def helper(n: Nat) -> Nat:
    return n

def f(n: Nat) -> Nat:
    m = helper(n)
    helper = m
    return helper
""",
        "helper is bound elsewhere in this function",
    )


# -- projections -------------------------------------------------------------

POINT = """
class Point(Data):
    pass

@dataclass(frozen=True)
class MkPoint(Point):
    x: Nat
    y: Nat
    same: Eq[x, y]

"""


def test_fields_are_read_by_name(tmp_path):
    session = check(
        tmp_path,
        POINT
        + """
def diagonal(n: Nat) -> Point:
    return MkPoint(n, n, Refl())

def agree(p: Point) -> Eq[p.y, p.x]:
    return sym(p.same)

def rebuilt(p: Point) -> Eq[MkPoint(p.x, p.y, p.same), p]:
    match p:
        case MkPoint(_, _, _):
            return Refl()

def first(p: And[Nat, Bool]) -> Nat:
    return p.left

X: Nat = diagonal(4).x
""",
    )
    assert normal_form(session, "sample", "X") == "4"
    assert run(tmp_path).X == 4


def test_a_dependent_field_has_a_projection(tmp_path):
    check(
        tmp_path,
        """
def again[A: Type, B: Fn[A, Type]](e: Exists[A, B]) -> Exists[A, B]:
    return Pair(e.witness, e.proof)
""",
    )


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ("def f(p: Point) -> Nat:\n    return p.z\n", "Point has no field z"),
        ("def f(p: Point) -> Eq[p.x, 0]:\n    return p.same\n", "is required"),
        ("def f(n: Nat) -> Nat:\n    return n.real\n", "Nat has no field real"),
        ("def f(o: Or[Nat, Nat]) -> Nat:\n    return o.left\n", "several constructors"),
        ("def f(g: Fn[Nat, Nat]) -> Nat:\n    return g.x\n", "only a declared family"),
    ],
)
def test_projections_are_checked(tmp_path, body, message):
    rejects(tmp_path, POINT + body, message)


def test_a_field_whose_type_is_hidden_has_no_projection(tmp_path):
    rejects(
        tmp_path,
        """
class Hidden(Data):
    pass

@dataclass(frozen=True)
class Hide[n: Nat](Hidden):
    e: Eq[n, n]

def f(h: Hidden) -> Nat:
    p = h.e
    return 0
""",
        "its type mentions n",
    )


# -- mutual recursion --------------------------------------------------------

EVEN = """
def even(n: Nat) -> Bool:
    match n:
        case 0:
            return True
        case _:
            return odd(n - 1)

def odd(n: Nat) -> Bool:
    match n:
        case 0:
            return False
        case _:
            return even(n - 1)

"""


def test_functions_may_call_each_other(tmp_path):
    session = check(
        tmp_path,
        EVEN
        + """
def plus(n: Nat, m: Nat) -> Eq[suc(n) + m, suc(n + m)]:
    match m:
        case 0:
            return Refl()
        case _:
            return cong(suc, plus(n, m - 1))

def step(n: Nat) -> Eq[even(suc(n) + suc(n)), even(n + n)]:
    return cong(lambda k: even(suc(k)), plus(n, n))

def even_twice(n: Nat) -> Eq[even(n + n), True]:
    match n:
        case 0:
            return Refl()
        case _:
            return trans(step(n - 1), even_twice(n - 1))

TEN: Bool = even(10)
""",
    )
    assert normal_form(session, "sample", "TEN") == "true"
    assert run(tmp_path).TEN is True


def test_mutual_recursion_may_permute_arguments(tmp_path):
    check(
        tmp_path,
        """
def left(a: Nat, b: Nat) -> Nat:
    match a:
        case 0:
            return b
        case _:
            return right(b, a - 1)

def right(b: Nat, a: Nat) -> Nat:
    return left(a, b)
""",
    )


@pytest.mark.parametrize(
    "source",
    [
        "def f(n: Nat) -> Empty:\n    return g(n)\n\ndef g(n: Nat) -> Empty:\n    return f(n)\n",
        # One step down, one step up.
        """
def f(n: Nat) -> Empty:
    match n:
        case 0:
            return g(0)
        case _:
            return g(n - 1)

def g(n: Nat) -> Empty:
    return f(suc(n))
""",
        # Each call shrinks one argument and forgets the other.
        """
def f(a: Nat, b: Nat) -> Nat:
    match a, b:
        case (_, 0):
            return 0
        case (0, _):
            return f(b, b - 1)
        case (_, _):
            return f(a - 1, a)
""",
    ],
)
def test_endless_groups_are_rejected(tmp_path, source):
    rejects(tmp_path, source, "not structurally decreasing")


def test_a_type_cannot_mention_its_own_group(tmp_path):
    rejects(
        tmp_path,
        """
def f(n: Nat) -> Eq[g(n), g(n)]:
    m = g(n)
    return Refl()

def g(n: Nat) -> Nat:
    e = f(n)
    return 0
""",
        "g is not defined",
    )


def test_a_failed_group_leaves_nothing_behind(tmp_path):
    error = rejects(tmp_path, EVEN.replace("return False", "return 0"), "is required")
    assert "Bool" in error.message


# -- nested families ---------------------------------------------------------

TREE = """
class Tree(Data):
    pass

@dataclass(frozen=True)
class Node(Tree):
    children: List[Tree]

def size(t: Tree) -> Nat:
    match t:
        case Node(children):
            return suc(sizes(children))

def sizes(ts: List[Tree]) -> Nat:
    match ts:
        case Nil():
            return 0
        case Cons(t, rest):
            return size(t) + sizes(rest)

"""


def test_a_family_may_nest_in_a_list(tmp_path):
    session = check(
        tmp_path,
        TREE
        + """
LEAF: Tree = Node(Nil())
SIZE: Nat = size(Node(Cons(LEAF, Cons(Node(Cons(LEAF, Nil())), Nil()))))
""",
    )
    assert normal_form(session, "sample", "SIZE") == "4"
    assert run(tmp_path).SIZE == 4


def test_nesting_goes_through_other_parameters_and_functions(tmp_path):
    check(
        tmp_path,
        """
class Rose[A: Type](Data):
    pass

@dataclass(frozen=True)
class MkRose[A: Type](Rose[A]):
    label: A
    kids: And[List[Rose[A]], Fn[Nat, Maybe[Rose[A]]]]

class Forest(Data):
    pass

@dataclass(frozen=True)
class MkForest(Forest):
    trees: Rose[Forest]
""",
    )


@pytest.mark.parametrize(
    "field",
    [
        "Fn[Bad, Empty]",
        "Not[Bad]",
        "Dec[Bad]",
        "List[Not[Bad]]",
        "List[Fn[Bad, Nat]]",
        "And[Nat, Fn[List[Bad], Nat]]",
        "Exists[Nat, lambda n: Not[Bad]]",
        "Exists[Bad, lambda b: Nat]",
    ],
)
def test_negative_nesting_is_rejected(tmp_path, field):
    rejects(
        tmp_path,
        "class Bad(Data):\n    pass\n\n"
        f"@dataclass(frozen=True)\nclass MkBad(Bad):\n    f: {field}\n",
        "positively|negatively",
    )


def test_recursion_on_an_accessibility_proof_is_accepted(tmp_path):
    """Well-founded recursion needs no kernel rule: ``h(y, _)`` is part of ``MkAcc(h)``."""
    check(
        tmp_path,
        """
class Lt[a: Nat, b: Nat](Data):
    pass

@dataclass(frozen=True)
class LtS[a: Nat](Lt[a, suc(a)]):
    pass

class Acc[x: Nat](Data):
    pass

@dataclass(frozen=True)
class MkAcc[x: Nat](Acc[x]):
    below: Pi[Nat, lambda y: Fn[Lt[y, x], Acc[y]]]

def count(x: Nat, a: Acc[x]) -> Nat:
    match a:
        case MkAcc(h):
            match x:
                case 0:
                    return 0
                case _:
                    return suc(count(x - 1, h(x - 1)(LtS())))
""",
    )


def test_a_function_of_a_record_is_read_in_an_impossible_case(tmp_path):
    """The items are tuples, and ``alike`` waits for their fields until something asks."""
    check(
        tmp_path,
        """
        from pcc.proof.prelude import Eq
        from pcc.proof.runtime import Bool, Nat, impossible

        def alike(p: list[tuple[Nat, Nat]], q: list[tuple[Nat, Nat]]) -> Bool:
            match p, q:
                case ([], []):
                    return True
                case ([(k, m), *rest], [(l, n), *more]):
                    return (k == l and m == n) and alike(rest, more)
                case (_, _):
                    return False

        def never(p: list[tuple[Nat, Nat]], x: tuple[Nat, Nat], yes: Eq[alike([x, *p], []), True]) -> Nat:
            return impossible(yes)
        """,
        header=False,
    )


def test_a_merge_of_two_lists_can_be_reasoned_about(tmp_path):
    """Each round shortens one of the two lists, and proofs split on the same test."""
    check(
        tmp_path,
        """
        from pcc.proof.prelude import Eq
        from pcc.proof.runtime import Nat, linear

        def merged(a: list[Nat], b: list[Nat]) -> list[Nat]:
            match a, b:
                case ([], _):
                    return b
                case ([i, *rest], []):
                    return [i, *rest]
                case ([i, *rest], [j, *more]):
                    if i <= j:
                        return [i, *merged(rest, [j, *more])]
                    first = j
                    return [first, *merged([i, *rest], more)]

        def keeps_all(a: list[Nat], b: list[Nat]) -> Eq[len(merged(a, b)), len(a) + len(b)]:
            match a, b:
                case ([], _):
                    return linear()
                case ([_, *_], []):
                    return linear()
                case ([i, *rest], [j, *more]):
                    if i <= j:
                        return linear(keeps_all(rest, [j, *more]))
                    return linear(keeps_all([i, *rest], more))
        """,
        header=False,
    )
