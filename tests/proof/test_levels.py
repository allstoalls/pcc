"""Universe levels as parameters of declarations."""

from __future__ import annotations

import importlib.util
import itertools
import random

import pytest

from pcc.proof.kernel import Context, Kernel, KernelError
from pcc.proof.session import Session
from pcc.proof.terms import (
    App, Const, Leaf, Level, Pi, Sort, Split, Var, level_add, level_at_most, level_instance,
    level_max, level_parameter, make_level, own_levels,
)
from tests.proof.support import check, normal_form, rejects

IMPORT = "from pcc.proof.runtime import Level\nfrom pcc.proof.prelude import cong2, subst\n\n"
U = level_parameter(0)
V = level_parameter(1)


# -- the algebra of levels ----------------------------------------------------------

def random_level(choose):
    parts = [(choose.randint(0, 2), choose.randint(0, 3)) for _ in range(choose.randint(0, 3))]
    return make_level(choose.randint(0, 5), parts)


def test_levels_agree_with_their_values():
    """Equality and order of spellings are equality and order for all parameters."""
    choose = random.Random(1)
    # Offsets and constants stay below 6, so 12 is as good as any larger choice.
    points = list(itertools.product((0, 1, 2, 3, 6, 12), repeat=3))
    equal = ordered = 0
    for _ in range(1500):
        a, b = random_level(choose), random_level(choose)
        if choose.random() < 0.3:
            b = level_max(a, b)
        va = [level_instance(a, point) for point in points]
        vb = [level_instance(b, point) for point in points]
        assert (a == b) == (va == vb)
        assert level_at_most(a, b) == all(x <= y for x, y in zip(va, vb))
        assert [level_instance(level_max(a, b), p) for p in points] == list(map(max, va, vb))
        assert [level_instance(level_add(a, 2), p) for p in points] == [x + 2 for x in va]
        equal += a == b
        ordered += level_at_most(a, b)
    assert equal > 20 and ordered > 200


# -- declarations -----------------------------------------------------------------------

def test_one_library_serves_every_universe(tmp_path):
    session = check(
        tmp_path,
        IMPORT + """
types: List[Type] = Cons(Nat, Cons(Bool, Nil()))
numbers: List[Nat] = Cons(1, Nil())
nested: List[List[Type]] = Cons(types, Nil())
both: And[Type, Nat] = Both(Nat, 3)
some: Exists[Type, lambda A: A] = Pair(Nat, 5)
kinds: List[Type1] = Cons(Type, Nil())

def same_types(A: Type, B: Type, e: Eq[A, B]) -> Eq[B, A]:
    return sym(e)

def coerce(A: Type, B: Type, e: Eq[A, B], x: A) -> B:
    return subst(lambda X: X, e, x)

def lists_of_equal_types(A: Type, B: Type, e: Eq[A, B]) -> Eq[List[A], List[B]]:
    return cong(lambda X: List[X], e)

moved: Nat = coerce(Nat, Nat, Refl(), 7)
""",
    )
    assert normal_form(session, "sample", "moved") == "7"
    assert normal_form(session, "sample", "types") == "Cons(Type, Nat, Cons(Type, Bool, Nil(Type)))"


def test_a_universe_holds_the_members_of_smaller_ones(tmp_path):
    session = check(
        tmp_path,
        IMPORT + """
def up[u: Level](A: Type[u]) -> Type[u + 1]:
    return A

def up_family(F: Fn[Nat, Type]) -> Fn[Nat, Type1]:
    return F

def at_smaller(F: Fn[Type1, Nat]) -> Fn[Type, Nat]:
    return lambda A: F(A)

def first_of[u: Level, A: Type[u], B: Type[u]](x: A, y: B) -> A:
    return x

mixed: List[Type1] = Cons(Nat, Cons(Type, Nil()))
three: Nat = first_of(3, Nat)
again: Type = first_of(Nat, 3)

def lifted(n: Nat, A: Type) -> Type1:
    match n:
        case 0:
            return A
        case _:
            return Type
""",
    )
    assert normal_form(session, "sample", "three") == "3"
    assert normal_form(session, "sample", "again") == "Nat"


def test_the_kernel_only_grows_a_universe():
    """Neither a parameter, nor a family's argument, nor a smaller universe."""
    def declare(source, target):
        Kernel().add_function("f", Pi("F", source, target), 1, Leaf(Var(0)))

    nat = Pi("A", Sort(0), Sort(0))
    declare(Sort(0), Sort(4))
    declare(Pi("x", nat, Sort(0)), Pi("x", nat, Sort(1)))
    for source, target in [
        (Sort(1), Sort(0)),
        (Pi("x", nat, Sort(1)), Pi("x", nat, Sort(0))),
        (Pi("x", Sort(1), Sort(0)), Pi("x", Sort(0), Sort(0))),
        (Pi("x", Sort(0), Sort(0)), Pi("x", Sort(1), Sort(0))),
        (Pi("f", nat, Sort(0)), Pi("f", Pi("A", Sort(0), Sort(1)), Sort(0))),
        (Sort(0), nat),
    ]:
        with pytest.raises(KernelError, match="required"):
            declare(source, target)


def test_declarations_take_their_own_levels(tmp_path):
    source = IMPORT + """
class Box[u: Level, A: Type[u]](Data):
    pass

@dataclass(frozen=True)
class Boxed[u: Level, A: Type[u]](Box[A]):
    inside: A

class Family[u: Level, v: Level, A: Type[u]](Data):
    pass

@dataclass(frozen=True)
class Member[u: Level, v: Level, A: Type[u]](Family[A]):
    index: A
    holds: Fn[A, Type[v]]

type Endo[u: Level, A: Type[u]] = Fn[A, A]

def identity[u: Level, A: Type[u]](x: A) -> A:
    return x

def compose[u: Level, v: Level, w: Level, A: Type[u], B: Type[v], C: Type[w]](
    g: Fn[B, C], f: Fn[A, B], x: A
) -> C:
    return g(f(x))

def lift[u: Level](A: Type[u]) -> Type[max(u, 1)]:
    return And[A, Type]

def length[u: Level, A: Type[u]](xs: List[A]) -> Nat:
    match xs:
        case Nil():
            return 0
        case Cons(_, rest):
            return suc(length(rest))

def even[u: Level, A: Type[u]](xs: List[A]) -> Bool:
    match xs:
        case Nil():
            return True
        case Cons(_, rest):
            return odd(rest)

def odd[v: Level, A: Type[v]](xs: List[A]) -> Bool:
    match xs:
        case Nil():
            return False
        case Cons(_, rest):
            return even(rest)

def unbox(b: Box[Type]) -> Type:
    return b.inside

small: Nat = identity(3)
large: Type = identity(Nat)
larger: Type1 = identity(Type)
size: Nat = length(Cons(Nat, Cons(Bool, Nil())))
parity: Bool = even(Cons(Nat, Cons(Bool, Nil())))
opened: Type = Boxed(Bool).inside
step: Endo[Nat] = lambda n: n + 1
composed: Nat = compose(lambda X: 1, lambda n: Nat, 5)
"""
    session = check(tmp_path, source)
    assert normal_form(session, "sample", "size") == "2"
    assert normal_form(session, "sample", "parity") == "true"
    assert normal_form(session, "sample", "opened") == "Bool"
    spec = importlib.util.spec_from_file_location("levels_sample", tmp_path / "sample.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert (module.small, module.size, module.parity) == (3, 2, True)


def test_the_inferred_universe_of_a_family(tmp_path):
    session = check(
        tmp_path,
        IMPORT + """
class Two[u: Level, v: Level, A: Type[u], B: Type[v + 1]](Data):
    pass

@dataclass(frozen=True)
class MkTwo[u: Level, v: Level, A: Type[u], B: Type[v + 1]](Two[A, B]):
    a: A
    b: B
    c: Type
""",
    )
    kind = session.kernel.sig.datas["sample.Two"].type
    assert kind.codomain.codomain == Sort(make_level(1, [(0, 0), (1, 1)]))


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("def f[u: Level, A: Type[u]](x: A) -> Type:\n    return A\n", r"Type\[u\]"),
        ("def f[u: Level, A: Type[u]](x: A) -> Type[u]:\n    return List[Type[u]]\n", r"needs Type\[u \+ 1\] to be no larger than Type\[u\]"),
        ("def f[u: Level, v: Level](A: Type[u]) -> Type[v]:\n    return A\n", r"has type Type\[u\] but Type\[v\]"),
        ("def f[u: Level](A: Type[u]) -> Type[u]:\n    return And[A, Type]\n", "to be no larger than"),
        ("def f[u: Level](A: Type[u + 1]) -> Type[u]:\n    return A\n", "required"),
        ("def f(F: Fn[Nat, Type1]) -> Fn[Nat, Type]:\n    return F\n", "required"),
        ("def f(F: Fn[Type1, Nat]) -> Fn[Type, Nat]:\n    return F\n", "required"),
        ("def f(l: List[Type]) -> List[Type1]:\n    return l\n", "required"),
        ("def f[A: Type, u: Level](x: A) -> A:\n    return x\n", "must come first"),
        ("def f[u: Level](A: Type[u]) -> Nat:\n    return u\n", "u is a universe level"),
        ("def f(A: Type[n]) -> Nat:\n    return 0\n", "a universe level is"),
        ("def f[u: Level](A: Type[u * 2]) -> Nat:\n    return 0\n", "a universe level is"),
        ("def f(u: Level) -> Nat:\n    return 0\n", "only declares a level parameter"),
        (
            "class B[u: Level, A: Type[u]](Data):\n    pass\n\n@dataclass(frozen=True)\n"
            "class C[A: Type](B[A]):\n    x: A\n",
            "must declare the 1 level parameters",
        ),
        (
            "def f[u: Level, A: Type[u]](x: A, n: Nat) -> Nat:\n    match n:\n        case 0:\n"
            "            return 0\n        case _:\n            return f(A, n - 1)\n",
            "required",
        ),
        ("bad: List[Type] = Cons(Type, Nil())\n", "required"),
        ("bad: Type = List[Type]\n", "needs Type1 to be no larger than Type"),
        ("bad: Eq[Type, Nat] = Refl()\n", "required"),
    ],
)
def test_universe_mistakes_are_rejected(tmp_path, source, message):
    rejects(tmp_path, IMPORT + source, message)


CARRIER = """
class Carrier[s: Level](Data):
    pass

@dataclass(frozen=True)
class Holds[s: Level](Carrier):
    Sen: Type[s]
    point: Sen

"""


@pytest.mark.parametrize(
    ("source", "level", "name"),
    [
        ("def f[u: Level](x: Nat) -> Nat:\n    return x\n", "u", "f"),
        ("def f[u: Level, v: Level, A: Type[u]](x: A) -> A:\n    return x\n", "v", "f"),
        ("type Numbers[u: Level] = List[Nat]\n", "u", "Numbers"),
        # The carrier is a field, so no argument says which universe it is in.
        (CARRIER + "def point_of[s: Level](T: Carrier) -> T.Sen:\n    return T.point\n", "s", "point_of"),
        (
            "def g[u: Level, A: Type](x: A) -> A:\n    return x\n\n"
            "def f[u: Level, A: Type[u]](x: A) -> A:\n    return x\n",
            "u",
            "g",
        ),
    ],
)
def test_a_level_that_nothing_fixes_is_refused(tmp_path, source, level, name):
    """Such a level would be 0, and the statement one about the lowest universe only."""
    error = rejects(tmp_path, IMPORT + source, f"the level {level} is declared, but nothing in the statement of {name}")
    assert "is taken to be 0" in str(error)


def test_a_record_with_its_carrier_as_a_field_is_in_the_lowest_universe(tmp_path):
    """What the refusal is for: without the level the function is accepted, and says what it can say."""
    source = IMPORT + CARRIER + "def point_of(T: Carrier) -> T.Sen:\n    return T.point\n\n"
    session = check(tmp_path, source + "numbers: Carrier = Holds(Nat, 3)\n")
    assert session.kernel.sig.type_of("sample.point_of").domain == Const("sample.Carrier", (0,))
    rejects(tmp_path, source + "types: Carrier = Holds(Type, Nat)\n", "has type Type1 but Type is required", name="higher")


def test_explicit_family_levels_for_a_carrier_field(tmp_path):
    source = IMPORT + CARRIER + """
type At[s: Level] = Carrier[s]

def point_of[s: Level](T: Carrier[s]) -> T.Sen:
    return T.point

def keep[s: Level](T: At[s]) -> Carrier[s]:
    return T

numbers: At[0] = Holds[0](Nat, 3)
types: Carrier[1] = Holds[1](Type, Nat)
small: Nat = point_of(keep(numbers))
large: Type = point_of(keep(types))
"""
    session = check(tmp_path, source)
    assert session.kernel.sig.type_of("sample.point_of", (U,)).domain == Const("sample.Carrier", (U,))
    assert session.kernel.sig.type_of("sample.types") == Const("sample.Carrier", (1,))
    assert normal_form(session, "sample", "small") == "3"
    assert normal_form(session, "sample", "large") == "Nat"
    spec = importlib.util.spec_from_file_location("carrier_example", tmp_path / "sample.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.small == 3 and module.large is int


def test_levels_precede_ordinary_parameters_and_indices(tmp_path):
    source = IMPORT + """
class Boxed[u: Level, A: Type[u], n: Nat](Data):
    pass

@dataclass(frozen=True)
class Box[u: Level, A: Type[u]](Boxed[u, A, 0]):
    value: A

type AtZero[u: Level, A: Type[u]] = Boxed[u, A, 0]

def higher[u: Level, v: Level](x: Boxed[max(u + 1, v), Nat, 0]) -> Boxed[max(v, u + 1), Nat, 0]:
    return x

explicit: AtZero[1, Nat] = Box[1, Nat](3)
inferred: Boxed[Nat, 0] = Box[Nat](4)
"""
    session = check(tmp_path, source)
    assert session.kernel.sig.type_of("sample.explicit").fn == Const("sample.AtZero", (1,))
    assert session.kernel.sig.type_of("sample.inferred").fn.fn == Const("sample.Boxed", (0,))
    assert session.kernel.sig.type_of("sample.higher", (U, V)).domain.fn.fn == Const("sample.Boxed", (level_max(level_add(U, 1), V),))


@pytest.mark.parametrize(
    ("source", "message"),
    [
        ("bad: Carrier[0] = Holds[1](Nat, 3)\n", "required|universe"),
        ("bad: Carrier[0] = Holds[0](Type, Nat)\n", "required|universe"),
        ("bad: Carrier[Nat] = Holds(Nat, 0)\n", "a universe level"),
        ("bad: Carrier[0, 1] = Holds(Nat, 0)\n", "takes 0 arguments"),
        ("def f(s: Nat, t: Carrier[s]) -> Nat:\n    return s\n", "a universe level"),
        ("def f[s: Level](x: Carrier[0]) -> Carrier[0]:\n    return x\n", "nothing in the statement"),
        (
            "class Chain[u: Level](Data):\n    pass\n\n@dataclass(frozen=True)\n"
            "class Link[u: Level](Chain[u + 1]):\n    x: Nat\n",
            "own levels",
        ),
    ],
)
def test_explicit_family_levels_are_checked(tmp_path, source, message):
    rejects(tmp_path, IMPORT + CARRIER + source, message)


def test_the_russell_family_has_no_universe(tmp_path):
    """A family over all types of a universe never fits in that universe."""
    rejects(
        tmp_path,
        IMPORT + """
class Tree[u: Level](Data):
    pass

@dataclass(frozen=True)
class Node[u: Level](Tree):
    label: Type[u]
    below: Fn[label, Tree]

def as_label[u: Level](t: Type[u]) -> Type[u]:
    return Tree
""",
        "needs Type1 to be no larger than",
    )


# -- the kernel on its own ------------------------------------------------------------------

def polymorphic_identity(kernel, name="id"):
    kernel.add_function(
        name, Pi("A", Sort(U), Pi("x", Var(0), Var(1))), 2, Leaf(Var(0)), 1
    )


def test_the_kernel_checks_the_level_arguments():
    kernel = Kernel()
    polymorphic_identity(kernel)
    at = lambda *levels: App(Const("id", levels), Sort(0))  # noqa: E731
    kernel.add_function("ok", Pi("x", Sort(0), Sort(0)), 0, Leaf(at(1)))
    for levels, message in [
        ((), "takes 1 levels but 0"),
        ((1, 1), "takes 1 levels but 2"),
        ((0,), "required"),
        ((-1,), "negative universe level"),
        ((U,), "malformed universe level"),
        ((True,), "malformed universe level"),
        ((float("inf"),), "malformed universe level"),
        ([1], "malformed level arguments"),
    ]:
        term = App(Const("id", levels), Sort(0))
        with pytest.raises(KernelError, match=message):
            kernel.add_function("bad", Pi("x", Sort(0), Sort(0)), 0, Leaf(term))
        assert kernel.idle


@pytest.mark.parametrize(
    "level",
    [
        Level(0, ((1, 0),)),  # no such parameter
        Level(0, ((-1, 0),)),  # an unknown of the elaborator
        Level(0, ((0, -1),)),  # u - 1
        Level(-3, ((0, 0),)),
        Level(0, ((0, float("inf")),)),
        Level(float("inf"), ((0, 0),)),
        Level(0, ((0, True),)),
        Level(0, [(0, 0)]),
        Level(0, ([0, 0],)),
        Level(0, ((0, 0, 0),)),
    ],
)
def test_the_kernel_rejects_malformed_levels(level):
    kernel = Kernel()
    with pytest.raises(KernelError, match="universe level"):
        kernel.add_function("T", Sort(U), 0, Leaf(Sort(level)), 1)


def test_the_kernel_respells_levels():
    """Two spellings of one level are one level, so none is told apart by hand."""
    kernel = Kernel()
    odd = Level(0, ((0, 0), (0, 1)))  # max(u, u + 1)
    kernel.add_function("T", Sort(level_add(U, 2)), 0, Leaf(Sort(odd)), 1)
    assert kernel.sig.functions["T"].tree == Leaf(Sort(level_add(U, 1)))


def test_a_universe_is_never_its_own_member():
    for level in (0, 3, U, level_add(U, 2), level_max(U, V)):
        with pytest.raises(KernelError, match="required"):
            Kernel().add_function("T", Sort(level), 0, Leaf(Sort(level)), 2)


def test_a_level_argument_must_fit_for_every_choice():
    """``v`` is no bound for ``u``: some choice makes it too small."""
    def declare(level):
        Kernel().add_data(
            "Hold", 0, Sort(level), [("hold", Pi("A", Sort(U), Const("Hold", own_levels(2))))], 2
        )

    declare(level_add(U, 1))
    declare(level_max(V, level_add(U, 1)))
    for level in (U, V, level_max(U, V), level_add(V, 1), 5):
        with pytest.raises(KernelError, match="large type"):
            declare(level)


def test_a_declaration_refers_to_itself_at_its_own_levels():
    kernel = Kernel()
    higher = Const("Self", (level_add(U, 1),))
    with pytest.raises(KernelError, match="must keep its own levels"):
        kernel.add_data("Self", 0, Sort(U), [("mk", Pi("x", higher, Const("Self", (U,))))], 1)
    assert kernel.sig.kind("Self") is None
    kernel.add_data("N", 0, Sort(0), [("z", Const("N")), ("s", Pi("n", Const("N"), Const("N")))])
    call = App(Const("f", (level_add(U, 1),)), Var(0))
    with pytest.raises(KernelError, match="must keep its own levels"):
        kernel.add_function(
            "f", Pi("n", Const("N"), Const("N")), 1,
            Split(0, (("z", Leaf(Const("z"))), ("s", Leaf(call)))), 1,
        )
    assert kernel.idle and kernel.sig.kind("f") is None


def test_a_rejected_declaration_leaves_no_copy_behind():
    """A name that is declared again has only its new meaning."""
    kernel = Kernel()
    with pytest.raises(KernelError):
        kernel.add_function("T", Sort(U), 0, Leaf(Sort(level_add(U, 1))), 1)
    kernel.add_function("T", Sort(level_add(U, 1)), 0, Leaf(Sort(U)), 1)
    kernel.add_function("use", Sort(4), 0, Leaf(Const("T", (3,))))
    with pytest.raises(KernelError, match="required"):
        kernel.add_function("bad", Sort(3), 0, Leaf(Const("T", (3,))))


def test_the_same_name_at_two_levels_is_two_things():
    kernel = Kernel()
    kernel.add_data(
        "Box", 1, Pi("A", Sort(U), Sort(U)),
        [("box", Pi("A", Sort(U), Pi("x", Var(0), App(Const("Box", (U,)), Var(1)))))], 1,
    )
    kernel.add_function("T", Sort(level_add(U, 1)), 0, Leaf(Sort(U)), 1)
    machine = kernel.machine(Context())
    one, two = (machine.evaluate(Const("Box", (level,)), ()) for level in (0, 1))
    assert not machine.conv(one, two, 0)
    low, high = (machine.evaluate(Const("T", (level,)), ()) for level in (0, 1))
    assert not machine.conv(low, high, 0)


def test_checking_once_covers_each_instance():
    """Writing a level in place of the parameter gives a declaration that checks too."""
    from pcc.proof.terms import map_levels, map_tree_levels

    session = Session()
    session.load("pcc.proof.prelude")
    sig = session.kernel.sig
    count = 0
    for name, info in list(sig.functions.items()):
        if not info.nlevels:
            continue
        for index, levels in enumerate(itertools.product((0, 1, 3), repeat=info.nlevels)):
            change = lambda level: level_instance(level, levels)  # noqa: E731
            session.kernel.add_function(
                f"{name}@{index}", map_levels(info.type, change), info.arity,
                map_tree_levels(info.tree, change),
            )
            count += 1
    assert count > 60
