"""The whole disposal: the four loops of ``_collect`` in a row lead from the judged heap to the model's."""

from __future__ import annotations

import re

import pytest

from pcc.proof import collector_disposal_source as disposal
from pcc.proof.session import CheckError, Session

INSTANCE = '''
from pcc.proof.arithmetic import nat_eq_true
from pcc.proof.candidate_revalidation import counted
from pcc.proof.collection import First, Later, Member, Ref, into, kept
from pcc.proof.collector_clear import CutChild, CutEnd, CutOther, Lists, ListsDead, ListsEnd, Tagged, Tags, cut, frees, plus, refs_to
from pcc.proof.collector_dispose import Deal, Dealt, Readies, Ready, Retired, after, before, disposes_batch, doomed, nothing, run_of
from pcc.proof.collector_ground import Apart, Ground, Keeps, Kept, Parted, Site, touched
from pcc.proof.collector_plan import (
    ClosingClass, ClosingCut, ClosingNil, Duty, Job, Lays, Plan, PlanEnd, PlanFreed,
)
from pcc.proof.collector_progress import seen
from pcc.proof.collector_refinement import Index, Indexed, Layout, Nodes, no_flags
from pcc.proof.collector_safety import Marked, Marks
from pcc.proof.collector_select import unmarked
from pcc.proof.collector_settle import Split
from pcc.proof.collector_verdict import from_object, graph, listed
from pcc.proof.collector_worklist import usable
from pcc.proof.collector_yard import joins
from pcc.proof.heap_safety import Good, Sound
from pcc.proof.memory import (
    At, Cell, Count, Field, Gone, Link, Mem, Memory, Null, Ptr, Raw, Slot, State, Tables, World,
)
from pcc.proof.prelude import Both, Cons, Eq, Just, List, Maybe, Nil, Refl, sym, trans
from pcc.proof.runtime import Bool, Int, Nat, impossible, linear, nonneg


# Object 1 refers to itself and has the class 3, which something else owns too.
# Block 2 is the node, block 4 the batch and block 5 the array for the objects that stay.

def words(b: Nat, o: Nat) -> Cell:
    match b, o:
        case (1, 0):
            return Count(nonneg(2))
        case (1, 8):
            return Count(nonneg(5))
        case (1, 16):
            return Link(At(1, 0))
        case (1, 24):
            return Link(At(3, 0))
        case (2, 0):
            return Link(At(1, 0))
        case (2, 16):
            return State(no_flags())
        case (3, 0):
            return Count(nonneg(2))
        case (3, 8):
            return Count(nonneg(10))
        case (4, 0):
            return Link(At(2, 0))
        case (5, 0):
            return Raw()
        case (_, _):
            return Gone()


def node_of(p: Ptr) -> Ptr:
    match p:
        case At(1, 0):
            return At(2, 0)
        case _:
            return Null()


def slots() -> List[Slot]:
    return Cons(Field(At(1, 16), nonneg(1)), Cons(Field(At(1, 24), nonneg(2)), Nil()))


def world() -> World:
    return Tables(lambda p: node_of(p), lambda _: slots(), lambda _: True, Nil(), True, lambda _: lambda _: False)


def layout() -> Layout:
    return Nodes(lambda v: v == 1, lambda _: 2, lambda b: b == 2, 6, lambda _: State(no_flags()))


def memory() -> Memory:
    return Mem(lambda b: lambda o: words(b, o), lambda _: State(no_flags()), 6)


def thing(v: Nat) -> Bool:
    return v == 1 or v == 3


def kind(v: Nat) -> Int:
    return nonneg(10) if v == 3 else nonneg(5)


def site() -> Ground:
    return Site(world(), layout(), lambda v: thing(v), lambda b: lambda o: b == 1 and o == 16, memory())


def job() -> Job:
    return Duty(
        site(), lambda v: kind(v), 4, 5, 0, plus(lambda b: lambda o: nothing(b, o), 1, 16), lambda v: v == 1, lambda _: Cons(3, Nil())
    )


def items() -> List[Maybe[Nat]]:
    return Cons(Just(1), Nil())


def refs(_: Nat) -> List[Nat]:
    return Cons(1, Cons(3, Nil()))


def owners(v: Nat) -> Nat:
    return 1 if v == 3 else 0


def total(v: Nat) -> Nat:
    return counted(owners(v), into(graph(lambda u: refs(u), items(), Nil()), v), listed(v, items()))


def deal() -> Deal:
    return Dealt(
        job(), no_flags(), lambda _: no_flags(), lambda v: total(v), memory(), lambda v: thing(v), lambda v: owners(v), lambda _: False,
        lambda _: False, lambda u: refs(u), lambda _: Cons(1, Nil()), items(), Nil(), joins(lambda _: False, 1), 0,
    )


def found(v: Nat, e: Eq[v, 1]) -> Eq[node_of(At(v, 0)), At(2, 0)]:
    match e:
        case Refl():
            return Refl()


def missed(v: Nat, e: Eq[v == 1, False]) -> Eq[node_of(At(v, 0)), Null()]:
    match v:
        case 1:
            return impossible(e)
        case _:
            return Refl()


def low(b: Nat, e: Eq[b, 2]) -> Eq[b < 6, True]:
    return linear(e)


def index() -> Indexed[world(), layout()]:
    return Index(
        lambda v: lambda e: found(v, nat_eq_true(v, 1, e)), lambda v: lambda e: missed(v, e), lambda v: lambda e: Refl(),
        lambda u: lambda v: lambda a: lambda b: lambda _: trans(nat_eq_true(u, 1, a), sym(nat_eq_true(v, 1, b))),
        lambda b: lambda e: low(b, nat_eq_true(b, 2, e)),
    )


def tracked_thing(v: Nat, e: Eq[v == 1, True]) -> Eq[thing(v), True]:
    match v:
        case 1:
            return Refl()
        case _:
            return impossible(e)


def no_thing(b: Nat, e: Eq[b == 2, True]) -> Eq[thing(b), False]:
    match b:
        case 2:
            return Refl()
        case _:
            return impossible(e)


def no_node_there(b: Nat, o: Nat, e: Eq[b == 1 and o == 16, True]) -> Eq[b == 2, False]:
    match b:
        case 1:
            return Refl()
        case _:
            return impossible(e)


def no_count(b: Nat, o: Nat, e: Eq[b == 1 and o == 16, True]) -> Eq[thing(b) and o == 0, False]:
    match b, o:
        case (1, 16):
            return Refl()
        case (1, _):
            return impossible(e)
        case (_, _):
            return impossible(e)


def parted() -> Parted[site()]:
    return Apart(
        index(), lambda v: lambda e: tracked_thing(v, e), lambda b: lambda e: no_thing(b, e),
        lambda b: lambda o: lambda e: no_node_there(b, o, e), lambda b: lambda o: lambda e: no_count(b, o, e),
    )


def counts_now(v: Nat, e: Eq[thing(v), True]) -> Eq[words(v, 0), Count(nonneg(total(v)))]:
    match v:
        case 1:
            return Refl()
        case 3:
            return Refl()
        case _:
            return impossible(e)


def not_cleared(b: Nat, o: Nat, e: Eq[(b == 1 and o == 16) and nothing(b, o), True]) -> Eq[words(b, o), Link(Null())]:
    match b == 1 and o == 16:
        case True:
            return impossible(e)
        case False:
            return impossible(e)


def kept_now() -> Kept[cut(site(), lambda b: lambda o: nothing(b, o)), lambda _: no_flags(), lambda v: total(v), memory()]:
    return Keeps(
        lambda v: lambda e: Refl(), lambda v: lambda e: counts_now(v, e), lambda b: lambda o: lambda e: Refl(), lambda x: Refl(), Refl(),
        lambda b: lambda o: lambda e: not_cleared(b, o, e),
    )


def tag_word(v: Nat, e: Eq[thing(v), True]) -> Eq[words(v, 8), Count(kind(v))]:
    match v:
        case 1:
            return Refl()
        case 3:
            return Refl()
        case _:
            return impossible(e)


def tag_free(v: Nat, e: Eq[thing(v), True]) -> Eq[touched(site(), v, 8), False]:
    match v:
        case 1:
            return Refl()
        case 3:
            return Refl()
        case _:
            return impossible(e)


def tags() -> Tagged[site(), lambda v: kind(v)]:
    return Tags(lambda v: lambda e: tag_word(v, e), lambda v: lambda e: tag_free(v, e))


def lists() -> Lists[
    site(), lambda _: Cons(1, Nil()), lambda _: unmarked(no_flags()), lambda b: lambda o: nothing(b, o), items(),
    plus(lambda b: lambda o: nothing(b, o), 1, 16),
]:
    return ListsDead(
        Refl(), plus(lambda b: lambda o: nothing(b, o), 1, 16),
        CutChild(Refl(), Refl(), Refl(), Refl(), Refl(), CutOther(Refl(), CutEnd())), ListsEnd(),
    )


def plan() -> Plan[job(), lambda _: no_flags(), lambda _: False, 0, items(), joins(lambda _: False, 1)]:
    return PlanFreed(
        Lays(Refl(), Refl(), Refl(), Refl(), Refl(), Refl(), Refl(), Refl()), Refl(), Refl(), Refl(),
        ClosingCut(Refl(), Refl(), Refl(), Refl(), ClosingClass(
            Refl(), Refl(), Refl(), Refl(), Refl(), Refl(), Refl(), Refl(), ClosingNil()
        )),
        PlanEnd(),
    )


def dies(v: Nat) -> Eq[frees(layout(), no_flags(), lambda _: no_flags(), lambda u: kind(u), v), v == 1]:
    match v:
        case 1:
            return Refl()
        case _:
            return Refl()


def is_doomed(v: Nat, e: Eq[v == 1, True]) -> Eq[doomed(deal(), v), True]:
    match v:
        case 1:
            return Refl()
        case _:
            return impossible(e)


def batch_room(i: Nat, e: Eq[i < 1, True]) -> Eq[usable(words(4, 0 + i * 8)), True]:
    match i:
        case 0:
            return Refl()
        case _:
            return impossible(e)


def left_room(i: Nat, e: Eq[i < 1, True]) -> Eq[usable(words(5, 0 + i * 8)), True]:
    match i:
        case 0:
            return Refl()
        case _:
            return impossible(e)


def source(s: Nat, v: Nat, e: Member[Ref(s, v), Cons(Ref(1, 1), Cons(Ref(1, 3), Nil()))]) -> Eq[thing(s), True]:
    match e:
        case First():
            return Refl()
        case Later(First()):
            return Refl()
        case Later(Later(more)):
            return impossible(more)


def target(s: Nat, v: Nat, e: Member[Ref(s, v), Cons(Ref(1, 1), Cons(Ref(1, 3), Nil()))]) -> Eq[thing(v), True]:
    match e:
        case First():
            return Refl()
        case Later(First()):
            return Refl()
        case Later(Later(more)):
            return impossible(more)


def owned_lives(v: Nat, e: Eq[1 <= owners(v), True]) -> Eq[thing(v), True]:
    match v:
        case 3:
            return Refl()
        case _:
            return impossible(e)


def held_lives(v: Nat, e: Eq[listed(v, items()), True]) -> Eq[thing(v), True]:
    match v:
        case 1:
            return Refl()
        case _:
            return impossible(e)


def no_root(v: Nat, e: Eq[False, True]) -> Eq[thing(v), True]:
    return impossible(e)


def sound() -> Sound[before(deal())]:
    return Good(
        lambda v: Refl(), lambda s: lambda v: lambda e: source(s, v, e), lambda s: lambda v: lambda e: target(s, v, e),
        lambda v: lambda e: owned_lives(v, e), lambda v: lambda e: no_root(v, e), lambda v: lambda e: held_lives(v, e),
    )


def split_at(v: Nat) -> Eq[
    into(from_object(1, Cons(1, Cons(3, Nil()))), v), refs_to(v, Cons(1, Nil())) + refs_to(v, Cons(3, Nil()))
]:
    match v:
        case 1:
            return Refl()
        case 3:
            return Refl()
        case _:
            return Refl()


def split() -> Split(lambda u: refs(u), lambda _: Cons(1, Nil()), lambda _: Cons(3, Nil())):
    return lambda u: lambda v: split_at(v)


def base_ref(v: Nat, e: Member[v, Cons(3, Nil())]) -> Member[v, Cons(1, Cons(3, Nil()))]:
    return Later(e)


def base_stays(v: Nat, e: Member[v, Cons(3, Nil())]) -> Eq[v == 1, False]:
    match e:
        case First():
            return Refl()
        case Later(more):
            return impossible(more)


def no_seed_here(v: Nat, b: Eq[listed(v, items()), True], e: Eq[kept(
    lambda u: listed(u, items()), graph(lambda u: refs(u), items(), Nil()), lambda u: total(u), lambda u: listed(u, items()), lambda _: False,
    lambda _: False, v,
), True]) -> Eq[seen(no_flags()), True]:
    match v:
        case 1:
            return impossible(e)
        case _:
            return impossible(b)


def ready() -> Ready[deal()]:
    return Readies(
        parted(), index(), kept_now(), tags(), Refl(), lists(), plan(), lambda v: dies(v), lambda v: lambda e: is_doomed(v, e),
        lambda o: Refl(), lambda o: Refl(), Refl(), Refl(), Refl(), lambda i: lambda e: batch_room(i, e), lambda i: lambda e: left_room(i, e),
        sound(), split(), lambda u: lambda v: lambda e: base_ref(v, e), lambda u: lambda v: lambda e: base_stays(v, e), lambda v: Refl(),
        Both(Refl(), Refl()),
        Marks(lambda v: lambda b: lambda e: no_seed_here(v, b, e), lambda u: lambda v: lambda _: lambda _: lambda _: lambda e: e),
    )


def disposed() -> Retired[job(), lambda _: no_flags(), items(), after(deal()), run_of(deal())]:
    return disposes_batch(deal(), ready())


def class_keeps_its_owner() -> Eq[after(deal()).counts(3), 1]:
    return Refl()
'''

RESULT = "def class_keeps_its_owner() -> Eq[after(deal()).counts(3), 1]:"


_CHECKED = []


@pytest.fixture
def session():
    """The theorems are checked once, and each example against them."""
    if not _CHECKED:
        session = Session()
        session.load("pcc.proof.collector_dispose")
        _CHECKED.append(session)
    return _CHECKED[0]


def test_the_premises_hold_for_a_dead_cycle_with_a_live_class(session):
    """Object 1 and its node end, and its class keeps the count of the other owner."""
    session._check_source("example.py", "example", INSTANCE)


@pytest.mark.parametrize("old, new, place", (
    (RESULT, RESULT.replace("1]:", "2]:"), "class_keeps_its_owner"),
    ("case (5, 0):\n            return Raw()", "case (5, 0):\n            return Gone()", "left_room"),
    ("    return 1 if v == 3 else 0", "    return 1 if v == 1 else 0", "counts_now"),
    ("return Count(nonneg(10))", "return Count(nonneg(5))", "tag_word"),
    ("At(1, 24), nonneg(2)", "At(1, 24), nonneg(1)", "lists"),
), ids=(
    "the class keeps the dead object's count", "no array for the objects that stay", "an owned object in the batch",
    "a base that is no class", "an owned slot that is not cleared",
))
def test_a_wrong_state_is_refused(old, new, place, session, request):
    assert INSTANCE.count(old) == 1
    source = INSTANCE.replace(old, new)
    with pytest.raises(CheckError) as raised:
        session._check_source("wrong.py", f"wrong{request.node.callspec.indices}".translate({ord(c): "_" for c in "{}': ,"}), source)
    line = int(re.match(r"wrong\.py:(\d+)", str(raised.value))[1])
    names = re.findall(r"^def (\w+)", "\n".join(source.splitlines()[:line]), re.M)
    assert names[-1] == place, raised.value


def test_the_source_runs_the_loops_in_the_proved_order():
    """``disposes`` is written by hand, so its order and its arguments are compared with the rest of ``_collect``."""
    rest = disposal.__doc__.partition("def _collect(")[2].partition("The loops are translated")[0]
    lines = [line.strip() for line in rest.splitlines()]
    calls = [line for line in lines if re.search(r"\bcollect_(clear|free|drain|release)\(", line)]
    assert calls == [
        "collect_clear(count, unreachable)",
        "collected, survivor_count = collect_free(i, count, unreachable, collected, survivors)",
        "collect_drain(collected, unreachable)",
        "collect_release(survivor_count, survivors)",
    ]
    between = lines[lines.index(calls[0]) + 1:lines.index(calls[1])]
    assert between[:2] == ["i: i64 = 0", "collected: i64 = 0"]
    assert between[2:] == [
        "survivors = malloc((count + 1) * 8)", "if ptr_is_null(survivors) != 0:", "pcc_platform_abort()",
        # The extension survivors, none yet.
        "cext_pending = stack_alloc(8)", "store_ptr(cext_pending, 0, null())",
    ]
