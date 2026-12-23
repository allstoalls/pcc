"""The path theory: what it proves, what it computes and what it refuses."""

from __future__ import annotations

import sys
import textwrap
from functools import cache

import pytest

from pcc.proof.paths import terms as T
from pcc.proof.paths.kernel import Kernel
from pcc.proof.paths.source import Session, SourceError
from pcc.proof.paths.values import PathError

LIBRARY = "pcc.proof.paths."
HEAD = """
from pcc.proof.paths.basics import (
    Bool, Empty, Nat, No, Or, Suc, Unit, Tt, Yes, Zero, Inl, Inr,
    absurd, add, add_comm, cast, cong, flip, flip_twice, funext, is_contr, is_prop, is_set, path_induction, refl,
    subst, sym, trans,
)
from pcc.proof.paths.quotients import Cls, Flat, Quotient, Same, Shown, Truth, lift, truth_is_prop, use_truth
from pcc.proof.paths.runtime import (
    Data, Fn, Glue, Path, PathOver, Pi, Sigma, Type, comp, fill, glue, transport, unglue,
)
from pcc.proof.paths.univalence import Equiv, flip_equiv, id_equiv, iso_to_equiv, ua, ua_beta, univalence
"""


@pytest.fixture(autouse=True)
def deep_recursion():
    old = sys.getrecursionlimit()
    sys.setrecursionlimit(20000)
    yield
    sys.setrecursionlimit(old)


@cache
def library():
    session = Session()
    for name in ("basics", "univalence", "quotients", "circle"):
        session.load(LIBRARY + name)
    return session


_number = iter(range(10**6))


def check(tmp_path, source):
    """Check ``source`` after the library; returns the session and the module name."""
    name = f"sample{next(_number)}"
    path = tmp_path / f"{name}.py"
    path.write_text(HEAD + textwrap.dedent(source))
    session = library()
    session.check_file(path)
    return session, name


def refused(tmp_path, source, message):
    with pytest.raises(SourceError, match=message):
        check(tmp_path, source)


# -- what it computes -------------------------------------------------------------------

@pytest.mark.parametrize("name, value", [
    ("none", "Pos(0)"), ("twice", "Pos(2)"), ("back_three", "Neg(2)"), ("there_and_back", "Pos(0)"),
])
def test_rounds_of_the_circle_are_counted(name, value):
    library()
    assert library().normal_form(LIBRARY + "circle", name) == value


def test_carrying_along_univalence_applies_the_equivalence(tmp_path):
    session, name = check(tmp_path, """
        once: Bool = cast(ua(flip_equiv()), No())
        twice: Bool = cast(trans(ua(flip_equiv()), ua(flip_equiv())), No())
        back: Bool = cast(sym(ua(flip_equiv())), Yes())
        conjugated: Fn[Bool, Bool] = transport(lambda i: Fn[ua(flip_equiv())(i), Bool], lambda b: b)
        of_no: Bool = conjugated(No())
        pair: Sigma[Bool, Bool] = transport(
            lambda i: Sigma[ua(flip_equiv())(i), ua(flip_equiv())(i)], (No(), Yes())
        )
        left: Bool = pair[0]

        def is_flipped() -> Path[Bool, once, Yes()]:
            return refl(Yes())
    """)
    values = {part: session.normal_form(name, part) for part in ("once", "twice", "back", "of_no", "left")}
    assert values == {"once": "Yes()", "twice": "No()", "back": "No()", "of_no": "Yes()", "left": "Yes()"}


def test_univalence_has_no_assumption():
    kernel = library().kernel
    assert LIBRARY + "univalence.univalence" in kernel.order
    trees = [item for item in kernel.signature.values() if isinstance(item, T.Definition)]
    assert trees and all(item.tree is not None for item in trees)


# -- what can be proved with it ------------------------------------------------------------

def test_two_representations_share_their_theorems(tmp_path):
    """A theorem about one type is carried to an equivalent type."""
    check(tmp_path, """
        class Two(Data):
            pass

        class Left(Two):
            pass

        class Right(Two):
            pass

        def there(b: Bool) -> Two:
            match b:
                case No():
                    return Left()
                case Yes():
                    return Right()

        def back(t: Two) -> Bool:
            match t:
                case Left():
                    return No()
                case Right():
                    return Yes()

        def there_back(t: Two) -> Path[Two, there(back(t)), t]:
            match t:
                case Left():
                    return refl(Left())
                case Right():
                    return refl(Right())

        def back_there(b: Bool) -> Path[Bool, back(there(b)), b]:
            match b:
                case No():
                    return refl(No())
                case Yes():
                    return refl(Yes())

        def same() -> Path[Type, Bool, Two]:
            return ua(iso_to_equiv(there, back, there_back, back_there))

        def turned() -> Sigma[Fn[Two, Two], lambda f: Pi[Two, lambda t: Path[Two, f(f(t)), t]]]:
            return transport(
                lambda i: Sigma[Fn[same()(i), same()(i)], lambda f: Pi[same()(i), lambda t: Path[same()(i), f(f(t)), t]]],
                (lambda b: flip(b), lambda b: flip_twice(b)),
            )

        def it_turns() -> Path[Two, turned()[0](Left()), Right()]:
            return refl(Right())
    """)


def test_a_quotient_of_pairs(tmp_path):
    """Differences of numbers: pairs that stand for the same number are equal."""
    session, name = check(tmp_path, """
        Pair: Type = Sigma[Nat, Nat]

        def alike(p: Pair, q: Pair) -> Type:
            return Path[Nat, add(p[0], q[1]), add(q[0], p[1])]

        Whole: Type = Quotient[Pair, alike]

        def two_ways() -> Path[Whole, Cls((3, 1)), Cls((4, 2))]:
            return lambda i: Same((3, 1), (4, 2), refl(5), i)

        def swap(p: Pair) -> Pair:
            return (p[1], p[0])

        def swap_agrees(p: Pair, q: Pair, r: alike(p, q)) -> Path[Whole, Cls(swap(p)), Cls(swap(q))]:
            return lambda i: Same(swap(p), swap(q), trans(
                add_comm(p[1], q[0]), trans(sym(r), add_comm(p[0], q[1]))
            ), i)

        def negate(x: Whole) -> Whole:
            return lift(lambda a, b, p, q: lambda i: lambda j: Flat(a, b, p, q, i, j),
                        lambda p: Cls(swap(p)), swap_agrees, x)

        minus_two: Whole = negate(Cls((3, 1)))

        def they_agree() -> Path[Whole, minus_two, negate(Cls((4, 2)))]:
            return lambda i: negate(two_ways()(i))
    """)
    assert session.normal_form(name, "minus_two") == "Cls((1, 3))"


def test_functions_that_agree_are_equal(tmp_path):
    check(tmp_path, """
        def two_ways_to_add() -> Path[Fn[Nat, Nat, Nat], lambda m, n: add(m, n), lambda m, n: add(n, m)]:
            return lambda i: lambda m, n: add_comm(m, n)(i)
    """)


# -- what it refuses -------------------------------------------------------------------------

@pytest.mark.parametrize("source, message", [
    ("def f() -> Path[Bool, No(), Yes()]:\n    return refl(No())", "is required"),
    ("def f() -> Path[Bool, No(), Yes()]:\n    return lambda i: No()", "has the end No"),
    ("def f() -> Empty:\n    return f()", "does not go down"),
    ("def f(n: Nat) -> Empty:\n    return f(Suc(n))", "does not go down"),
    ("def f(n: Nat) -> Empty:\n    match n:\n        case Zero():\n            return f(0)\n"
     "        case Suc(k):\n            return f(k)", "does not go down"),
    ("def f(n: Nat) -> Bool:\n    match n:\n        case Zero():\n            return No()", "no case for Suc"),
    ("A: Type = Type", "too large"),
    ("def f(X: Type[1]) -> Type:\n    return X", "too large"),
    ("def f(A: Type, h: is_prop(A)) -> is_prop(Bool):\n    return h", "is required"),
])
def test_wrong_programs(tmp_path, source, message):
    refused(tmp_path, source, message)


def test_a_type_that_takes_itself_as_an_argument(tmp_path):
    refused(tmp_path, """
        class Bad(Data):
            pass

        class Make(Bad):
            run: Fn[Bad, Empty]
    """, "may not")


def test_a_large_type_inside_a_small_one(tmp_path):
    """A type with a universe in it lives in the next one."""
    refused(tmp_path, """
        class Box(Data):
            pass

        class Put(Box):
            held: Type

        def small() -> Type:
            return Box
    """, "too large")


def test_the_circle_does_not_fall_apart(tmp_path):
    """A function out of the circle has to close its loop."""
    refused(tmp_path, """
        from pcc.proof.paths.circle import Base, Circle, Loop

        def bad(x: Circle) -> Type:
            match x:
                case Base():
                    return Bool
                case Loop():
                    return lambda i: Unit
    """, "does not agree with its sides")


def test_a_quotient_shows_only_what_is_common(tmp_path):
    """Everything is related here, so the two values cannot be told apart."""
    refused(tmp_path, """
        def all(x: Bool, y: Bool) -> Type:
            return Unit

        def tell(x: Quotient[Bool, all]) -> Bool:
            match x:
                case Cls(b):
                    return b
                case Same(a, b, r):
                    return lambda i: a
                case Flat(a, b, p, q):
                    return lambda i, j: tell(p(j))
    """, "does not agree with its sides")


def test_truth_keeps_its_reason(tmp_path):
    refused(tmp_path, """
        def reveal(t: Truth[Bool]) -> Bool:
            match t:
                case Shown(b):
                    return b
                case Alike(x, y):
                    return lambda i: reveal(x)
    """, "no new constructor|does not agree")


def test_boxes_have_matching_walls(tmp_path):
    refused(tmp_path, """
        def f(p: Path[Nat, 0, 1]) -> Path[Nat, 0, 1]:
            return lambda i: comp(Nat, p(i), {i == 0: 0, i == 1: 0})
    """, "bottom of the box")
    refused(tmp_path, """
        def f(a: Nat, p: Path[Nat, a, 1], q: Path[Nat, a, 2]) -> Path[Nat, a, a]:
            return lambda i: comp(Nat, a, {i == 0: lambda k: p(k), i == 0: lambda k: q(k)})
    """, "differ where they meet|has the start")


def test_glueing_needs_an_equivalence(tmp_path):
    refused(tmp_path, """
        def f() -> Path[Type, Unit, Bool]:
            return lambda i: Glue[Bool, {i == 0: (Unit, (lambda u: No(), lambda b: (
                (Tt(), refl(b)), lambda z: refl(z)))), i == 1: (Bool, id_equiv(Bool))}]
    """, "is required|has the")


def test_names_stay_in_their_scope(tmp_path):
    refused(tmp_path, "def f(p: Path[Nat, 0, 0]) -> Nat:\n    return p(j)", "direction")
    refused(tmp_path, "def f() -> Path[Nat, 0, 0]:\n    return lambda i: i", "direction")


# -- the kernel alone ---------------------------------------------------------------------------

def nat_kernel():
    kernel = Kernel()
    nat = T.DataType("Nat", ())
    kernel.add_data(T.Data("Nat", (), 0, (
        T.Constructor("Zero", (), (), ()), T.Constructor("Suc", (("k", nat),), (), ()),
    )))
    kernel.add_data(T.Data("Empty", (), 0, ()))
    return kernel, nat


ZERO = T.Con("Zero", (), ())
EMPTY = T.DataType("Empty", ())


def constant(name, kind, body):
    return T.Definition(name, (), kind, T.Leaf(body))


@pytest.mark.parametrize("body", [
    T.Var("x"), T.Const("f"), T.Const("bad", 1), ZERO, T.Lam("x", T.Var("x")),
    T.Comp("i", EMPTY, ZERO, ()),
    T.Comp("i", EMPTY, T.Const("bad"), ()),
    T.App(ZERO, ZERO), T.Part(ZERO, 0), T.At(ZERO, 0),
    T.Let("y", EMPTY, ZERO, T.Var("y")),
    T.Unglue(ZERO, EMPTY, ()),
])
def test_the_kernel_makes_nothing_of_nothing(body):
    kernel, _ = nat_kernel()
    with pytest.raises(PathError):
        kernel.add_definition(constant("bad", EMPTY, body))
    assert "bad" not in kernel.signature


def test_a_face_cannot_move_along_its_box():
    kernel, nat = nat_kernel()
    one = T.Con("Suc", (), (ZERO,))
    with pytest.raises(PathError, match="cannot move"):
        kernel.add_definition(constant("bad", nat, T.Comp("i", nat, ZERO, ((((("i", 1),)), one),))))


def test_a_refused_name_leaves_nothing_behind():
    """The same name may come again with another meaning."""
    kernel, nat = nat_kernel()
    one = T.Con("Suc", (), (ZERO,))
    with pytest.raises(PathError):
        kernel.add_definition(constant("x", EMPTY, one))
    kernel.add_definition(constant("x", nat, ZERO))
    same = T.Path("i", nat, T.Const("x"), one)
    with pytest.raises(PathError):
        kernel.add_definition(constant("lie", same, T.Line("i", one)))
    with pytest.raises(PathError, match="twice"):
        kernel.add_definition(constant("x", nat, one))


def test_data_is_checked_for_its_size_and_its_faces():
    kernel, nat = nat_kernel()
    with pytest.raises(PathError, match="larger"):
        kernel.add_data(T.Data("U", (), 0, (T.Constructor("In", (("t", T.Universe(0)),), (), ()),)))
    with pytest.raises(PathError, match="may not"):
        own = T.DataType("U", ())
        kernel.add_data(T.Data("U", (), 0, (T.Constructor("In", (("f", T.Pi("x", own, nat)),), (), ()),)))
    with pytest.raises(PathError):
        kernel.add_data(T.Data("U", (), 0, (
            T.Constructor("P", (), (), ()), T.Constructor("L", (), ("i",), ((((("i", 0),)), ZERO),)),
        )))
    assert "U" not in kernel.signature


# -- as a program and as Python ----------------------------------------------------------------------

def test_the_command_line(tmp_path, capsys):
    from pcc.proof.paths.__main__ import main

    path = tmp_path / "small.py"
    path.write_text(HEAD + "def four() -> Nat:\n    return add(1, 3)\n")
    assert main(["show", str(path), "four"]) == 0
    assert capsys.readouterr().out.startswith("four = 4\nchecked 1 file: ")
    assert main(["show", str(path), "none"]) == 1
    path.write_text("def f() -> Nat:\n    return 0\n")
    assert main(["check", str(path)]) == 1
    assert "small.py:1: Nat is not defined" in capsys.readouterr().err


def test_functions_on_plain_data_run_in_python():
    from pcc.proof.paths.basics import No, Suc, Yes, Zero, add, flip
    from pcc.proof.paths.circle import Neg, Pos, after, before

    assert add(Suc(Zero()), Suc(Zero())) == Suc(Suc(Zero()))
    assert flip(No()) == Yes() != No()
    assert after(Neg(Zero())) == Pos(Zero())
    assert before(before(Pos(Zero()))) == Neg(Suc(Zero()))
