"""Families whose constructors use each other."""

from __future__ import annotations

import importlib.util

import pytest

from pcc.proof.certificate import certificate_lines
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.recheck import Rejected, recheck
from pcc.proof.terms import App, Const, Pi, Sort, Var
from tests.proof.support import check, normal_form, rejects

EVEN_ODD = """
class Even[n: Nat](Data): pass

class Odd[n: Nat](Data): pass

@dataclass(frozen=True)
class ZeroEven(Even[0]): pass

@dataclass(frozen=True)
class NextEven[n: Nat](Even[suc(n)]):
    before: Odd[n]

@dataclass(frozen=True)
class NextOdd[n: Nat](Odd[suc(n)]):
    before: Even[n]
"""

TREES = """
class Tree[A: Type](Data): pass

class Forest[A: Type](Data): pass

@dataclass(frozen=True)
class Node[A: Type](Tree[A]):
    label: A
    below: Forest[A]

@dataclass(frozen=True)
class NoTree[A: Type](Forest[A]): pass

@dataclass(frozen=True)
class OneMore[A: Type](Forest[A]):
    first: Tree[A]
    rest: Forest[A]

def tree_size[A: Type](t: Tree[A]) -> Nat:
    match t:
        case Node(_, below):
            return suc(forest_size(below))

def forest_size[A: Type](f: Forest[A]) -> Nat:
    match f:
        case NoTree():
            return 0
        case OneMore(first, rest):
            return tree_size(first) + forest_size(rest)
"""


def exported(session):
    """What the second checker reads from the certificate."""
    return recheck(certificate_lines(session.kernel)).checker


def test_two_relations_and_functions_between_them(tmp_path):
    session = check(
        tmp_path,
        EVEN_ODD
        + """
def not_both(n: Nat, p: Even[n], q: Odd[n]) -> Empty:
    match n, p, q:
        case (_, NextEven(o), NextOdd(e)):
            return not_both(n - 1, e, o)

def one_of(n: Nat) -> Or[Even[n], Odd[n]]:
    match n:
        case 0:
            return Inl(ZeroEven())
        case _:
            match one_of(n - 1):
                case Inl(p):
                    return Inr(NextOdd(p))
                case Inr(p):
                    return Inl(NextEven(p))
""",
    )
    checker = exported(session)
    assert {"sample.Even", "sample.Odd"} <= set(checker.families)


def test_trees_and_forests_share_a_parameter(tmp_path):
    session = check(
        tmp_path,
        TREES
        + """
def sample() -> Tree[Nat]:
    return Node(7, OneMore(Node(1, NoTree()), OneMore(Node(2, NoTree()), NoTree())))

SIZE: Nat = tree_size(sample())
""",
    )
    assert session.kernel.sig.datas["sample.Forest"].nparams == 1
    assert session.kernel.sig.datas["sample.Tree"].positive == (True,)
    assert str(normal_form(session, "sample", "SIZE")) in ("3", "NatLit(value=3)")
    assert exported(session).families["sample.Tree"].positive == [True]


def test_a_group_can_be_nested_in_another_family(tmp_path):
    check(
        tmp_path,
        """
class Expr(Data): pass

class Stmt(Data): pass

@dataclass(frozen=True)
class Number(Expr):
    value: Nat

@dataclass(frozen=True)
class Block(Expr):
    body: List[Stmt]
    result: Expr

@dataclass(frozen=True)
class Assign(Stmt):
    name: Nat
    value: Expr

def expr_size(e: Expr) -> Nat:
    match e:
        case Number(_):
            return 1
        case Block(body, result):
            return body_size(body) + expr_size(result)

def body_size(body: List[Stmt]) -> Nat:
    match body:
        case Nil():
            return 0
        case Cons(Assign(_, value), rest):
            return suc(expr_size(value) + body_size(rest))
""",
    )


def test_an_empty_class_before_another_family_stays_alone(tmp_path):
    session = check(
        tmp_path,
        """
class Never(Data): pass

class Always(Data): pass

@dataclass(frozen=True)
class Yes1(Always): pass

def anything(n: Never) -> Nat:
    match n:
        case _:
            return impossible(n)
""",
    )
    assert ("sample.Never",) in session.kernel.accepted


def test_python_runs_the_same_classes(tmp_path):
    check(tmp_path, TREES)
    spec = importlib.util.spec_from_file_location("sample_trees", next(tmp_path.rglob("sample.py")))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    tree = module.Node(7, module.OneMore(module.Node(1, module.NoTree()), module.NoTree()))
    assert module.tree_size(tree) == 2


# -- what must be refused ----------------------------------------------------

def test_rejects_a_member_to_the_left_of_an_arrow_in_its_sibling(tmp_path):
    rejects(
        tmp_path,
        """
class Good(Data): pass

class Bad(Data): pass

@dataclass(frozen=True)
class MakeGood(Good):
    bad: Bad

@dataclass(frozen=True)
class MakeBad(Bad):
    run: Fn[Good, Empty]
""",
        "occurs negatively",
    )


def test_rejects_a_sibling_under_a_parameter_that_is_not_positive(tmp_path):
    rejects(
        tmp_path,
        """
class Sink[A: Type](Data): pass

@dataclass(frozen=True)
class MakeSink[A: Type](Sink[A]):
    run: Fn[A, Empty]

class One(Data): pass

class Two(Data): pass

@dataclass(frozen=True)
class MakeOne(One):
    two: Two

@dataclass(frozen=True)
class MakeTwo(Two):
    sink: Sink[One]
""",
        "does not occur strictly positively",
    )


def test_a_parameter_is_positive_only_when_the_whole_group_uses_it_so(tmp_path):
    session = check(
        tmp_path,
        """
class Left[A: Type](Data): pass

class Right[A: Type](Data): pass

@dataclass(frozen=True)
class MakeLeft[A: Type](Left[A]):
    right: Right[A]

@dataclass(frozen=True)
class MakeRight[A: Type](Right[A]):
    run: Fn[A, Empty]

@dataclass(frozen=True)
class Back[A: Type](Right[A]):
    left: Left[A]
""",
    )
    assert session.kernel.sig.datas["sample.Left"].positive == (False,)
    assert exported(session).families["sample.Left"].positive == [False]


def test_rejects_a_loop_through_two_families(tmp_path):
    rejects(
        tmp_path,
        TREES
        + """
def grow(t: Tree[Nat]) -> Empty:
    match t:
        case Node(label, below):
            return again(label, below)

def again(label: Nat, f: Forest[Nat]) -> Empty:
    return grow(Node(label, f))
""",
        "not structurally decreasing",
    )


def test_rejects_a_type_that_mentions_its_group(tmp_path):
    rejects(
        tmp_path,
        """
class Name(Data): pass

class Use[n: Name](Data): pass

@dataclass(frozen=True)
class First(Name): pass

@dataclass(frozen=True)
class MakeUse[n: Name](Use[n]): pass
""",
        "Name is not defined",
    )


NAT = Const("Nat")


def kernel_with_nat():
    kernel = Kernel()
    kernel.add_data("Nat", 0, Sort(0), [("zero", NAT), ("suc", Pi("n", NAT, NAT))])
    return kernel


@pytest.mark.parametrize("families, nparams, message", [
    # A member's type may not mention a member.
    ([("A", Sort(0), []), ("B", Pi("a", Const("A"), Sort(0)), [])], 0, "unknown constant A"),
    # The parameters are the same types.
    ([("A", Pi("p", NAT, Sort(0)), []), ("B", Pi("p", Sort(0), Sort(1)), [])], 1, "parameter 0 differs"),
    # A sibling keeps the parameter.
    (
        [
            ("A", Pi("p", NAT, Sort(0)), [("a", Pi("p", NAT, Pi("x", App(Const("B"), Const("zero")), App(Const("A"), Var(1)))))]),
            ("B", Pi("p", NAT, Sort(0)), [("b", Pi("p", NAT, Pi("x", App(Const("A"), Var(0)), App(Const("B"), Var(1)))))]),
        ],
        1, "changes a parameter",
    ),
    # A family in a small universe holds no member of a large one.
    ([("A", Sort(1), []), ("B", Sort(0), [("b", Pi("a", Const("A"), Const("B")))])], 0, "large type"),
    # One name twice, over the whole group.
    ([("A", Sort(0), [("c", Const("A"))]), ("B", Sort(0), [("c", Const("B"))])], 0, "duplicate name c"),
    # A constructor builds its own family.
    ([("A", Sort(0), [("a", Const("B"))]), ("B", Sort(0), [])], 0, "must build a value of A"),
    ([], 0, "needs a family"),
])
def test_the_kernel_refuses(families, nparams, message):
    kernel = kernel_with_nat()
    before = (set(kernel.sig.datas), set(kernel.sig.constructors), list(kernel.accepted))
    with pytest.raises(KernelError, match=message):
        kernel.add_families(families, nparams)
    assert before == (set(kernel.sig.datas), set(kernel.sig.constructors), list(kernel.accepted))


def test_a_certificate_line_cut_short_is_refused(tmp_path):
    lines = certificate_lines(check(tmp_path, EVEN_ODD).kernel)
    index = next(i for i, line in enumerate(lines) if line.startswith("families "))
    recheck(lines)
    words = lines[index].split(" ")
    for cut in (1, 2, 3, 5):
        with pytest.raises(Rejected):
            recheck(lines[:index] + [" ".join(words[:-cut])] + lines[index + 1 :])
