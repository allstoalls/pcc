"""The size-change check that the kernel runs, and the proof that it is right."""

from __future__ import annotations

import random
from pathlib import Path

import pytest

from pcc.proof import terminate
from pcc.proof.kernel import Kernel, KernelError
from pcc.proof.session import CheckError, Session

#: The theorem as it is to be read, with its definitions written out again.
CLAIMS = '''
from dataclasses import dataclass
from pcc.proof.prelude import Eq, List
from pcc.proof.runtime import Data, Fn, Nat, Pi, Type
from pcc.proof.terminate import Acc, Below, Goes, GoesBy, Path, State, Terminates, In, Led, LedBy, at, no_endless_run, row_at


def Says[V: Type](Less: Fn[V, V, Type], r: Nat, new: V, old: V) -> Type:
    match r:
        case 0:
            return Eq[0, 0]
        case 1:
            return Eq[new, old]
        case _:
            return Less(new)(old)


class Ends[A: Type, Less: Fn[A, A, Type], x: A](Data):
    pass


@dataclass(frozen=True)
class NoneLeft[A: Type, Less: Fn[A, A, Type], x: A](Ends[A, Less, x]):
    each: Pi[A, lambda y: Fn[Less(y)(x), Ends[A, Less, y]]]


class Step[V: Type, Less: Fn[V, V, Type], calls: List[Path], new: State[V], old: State[V]](Data):
    """One of ``calls`` is made in ``old`` and starts ``new``."""


@dataclass(frozen=True)
class Makes[V: Type, Less: Fn[V, V, Type], calls: List[Path], new: State[V], old: State[V]](Step[V, Less, calls, new, old]):
    call: Path
    listed: In[call, calls]
    caller: Eq[old.function, call.caller]
    callee: Eq[new.function, call.callee]
    says: Pi[Nat, lambda i: Pi[Nat, lambda j: Says(Less, at(row_at(call.rows, i), j), new.args(j), old.args(i))]]


def arc[V: Type](Less: Fn[V, V, Type], r: Nat, new: V, old: V, s: Says(Less, r, new, old)) -> Arc(Less, r, new, old):
    match r:
        case 0:
            return Tt()
        case 1:
            return s
        case _:
            return s


def led[V: Type, Less: Fn[V, V, Type], calls: List[Path]](new: State[V], old: State[V], step: Step[V, Less, calls, new, old]) -> Led[V, Less, calls, new, old]:
    match step:
        case Makes(call, listed, caller, callee, says):
            return LedBy(call, listed, GoesBy(caller, callee, lambda i: lambda j: arc(
                Less, at(row_at(call.rows, i), j), new.args(j), old.args(i), says(i)(j)
            )))


def ends[V: Type](Less: Fn[V, V, Type], calls: List[Path], x: State[V], a: Acc[State[V], Led[V, Less, calls], x]) -> Ends[State[V], Step[V, Less, calls], x]:
    match a:
        case Below(each):
            return NoneLeft(lambda y: lambda step: ends(Less, calls, y, each(y)(led(y, x, step))))


def founded[V: Type](Less: Fn[V, V, Type], v: V, a: Ends[V, Less, v]) -> Acc[V, Less, v]:
    match a:
        case NoneLeft(each):
            return Below(lambda w: lambda less: founded(Less, w, each(w)(less)))


def every_run_ends[V: Type](
    Less: Fn[V, V, Type], then: Pi[V, lambda u: Pi[V, lambda v: Pi[V, lambda w: Fn[Less(u)(v), Less(v)(w), Less(u)(w)]]]],
    no_endless_descent: Pi[V, lambda v: Ends[V, Less, v]], calls: List[Path], passed: Terminates[calls], x: State[V],
) -> Ends[State[V], Step[V, Less, calls], x]:
    return ends(Less, calls, x, no_endless_run(Less, then, lambda v: founded(Less, v, no_endless_descent(v)), calls, passed, x))
'''.replace("import Eq, List\n", "import Eq, List, Tt\n").replace("import Acc, ", "import Acc, Arc, ")


def test_the_claim_holds():
    Session()._check_source("<claims>", "claims", CLAIMS)


#: name -> (old text, new text): wrong checks, whose proof must then fail.
MUTANTS = {
    "an unknown step counts": ("        case (0, _):\n            return 0\n", "        case (0, _):\n            return s\n"),
    "the better of two is made up": ("def best(r: Nat, s: Nat) -> Nat:\n    match r, s:\n        case (0, _):\n            return s", "def best(r: Nat, s: Nat) -> Nat:\n    match r, s:\n        case (0, _):\n            return suc(s)"),
    "an equal argument is smaller": ("        case 1:\n            return Nothing()\n        case _:\n            return Just(IsStrict())", "        case _:\n            return Just(IsStrict())"),
    "a path need not be listed": ("                case Nothing():\n                    return Nothing()\n\n\ndef strict_entry", "                case Nothing():\n                    return Just(lambda _: First())\n\n\ndef strict_entry"),
    "a path into itself may stay equal": ("        case No(apart):\n            return Just(Leaves(apart))\n        case Yes(_):", "        case No(apart):\n            return Just(Leaves(apart))\n        case Yes(same):\n            return Just(Leaves(same))\n        case Yes(_):"),
}


@pytest.mark.parametrize("name", MUTANTS)
def test_a_wrong_check_is_refused(name):
    old, new = MUTANTS[name]
    text = Path(terminate.__file__).read_text("utf-8")
    assert text.count(old) == 1
    session = Session()
    session.load("pcc.proof.runtime")
    with pytest.raises(CheckError):
        session._check_source("<mutant>", "mutant", text.replace(old, new))


def compose(first, second):
    width = len(second[0])
    return tuple(
        tuple(
            max((max(row[k], second[k][j]) for k in range(len(second)) if row[k] and second[k][j]), default=0)
            for j in range(width)
        )
        for row in first
    )


def passes(calls):
    """The usual form of the principle: each path that repeats itself shrinks an argument."""
    paths, waiting = set(calls), list(calls)
    while waiting:
        path = waiting.pop()
        for other in list(paths):
            for one, two in ((path, other), (other, path)):
                if one[1] == two[0]:
                    longer = (one[0], two[1], compose(one[2], two[2]))
                    if longer not in paths:
                        paths.add(longer)
                        waiting.append(longer)
    return all(
        any(rows[i][i] == 2 for i in range(len(rows)))
        for caller, callee, rows in paths
        if caller == callee and compose(rows, rows) == rows
    )


@pytest.mark.parametrize("seed", range(4))
def test_it_decides_as_the_usual_form_does(seed):
    chance = random.Random(seed)
    kernel, found = Kernel(), {True: 0, False: 0}
    for _ in range(150):
        width = {name: chance.randint(1, 3) for name in "fg"}
        calls = []
        for _ in range(chance.randint(1, 3)):
            caller, callee = chance.choice("fg"), chance.choice("fg")
            rows = tuple(
                tuple(chance.choice((0, 0, 1, 1, 2)) for _ in range(width[callee])) for _ in range(width[caller])
            )
            calls.append((caller, callee, rows))
        try:
            kernel._check_termination(calls)
            answer = True
        except KernelError as error:
            assert "not structurally decreasing" in str(error)
            answer = False
        assert answer == passes(calls), calls
        found[answer] += 1
    assert min(found.values()) > 20
