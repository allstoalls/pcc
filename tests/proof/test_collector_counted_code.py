"""The code with which compiled programs count their objects: what is proved, and that wrong code has no proof."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import re

import pytest

from pcc.ir import objects
from pcc.proof import extract_compiled
from pcc.proof.session import CheckError, Session

PROOF = Path(extract_compiled.__file__).parent
CODE = PROOF / "collector_counted_code.py"


def test_the_translation_is_that_of_the_generator():
    assert CODE.read_text("utf-8") == extract_compiled.translate(), (
        "run python -m pcc.proof.extract_compiled > pcc/proof/collector_counted_code.py and repair the proofs"
    )


# -- the claims --------------------------------------------------------------

# The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.collector_counted_code import end_object, fixed, obtain, release, retain
from pcc.proof.collector_counted_compiled import Filled
from pcc.proof.collector_counted_ends import Ending, ItEnded, it_ends
from pcc.proof.collector_counted_heap import Ends, Line, many
from pcc.proof.collector_counted_memory import Address, Host, Number, Word, word_plain
from pcc.proof.collector_counted_operations import Operates, Operation, releases, releases_constant, retains, retains_constant
from pcc.proof.collector_counted_programs import Doing
from pcc.proof.collector_counted_reuse import Taken, reuses
from pcc.proof.collector_counted_shown import Showing
from pcc.proof.collector_counted_slot_loop import Chain
from pcc.proof.heap_safety import Heap, Reach
from pcc.proof.memory import At, Done, Memory, Out, World
from pcc.proof.prelude import Cons, Eq, Exists, List, Nil, Tt, Unit, Pair
from pcc.proof.runtime import Bool, Fn, Nat, Pi, Type, nonneg


def Does(a: Heap, empty: Nat, pools: Nat, out: Fn[Nat, Out[Unit]]) -> Type:
    """The code ends, has done what a counted program may do, and memory shows the heap after it."""
    return Exists[Heap, lambda then: Exists[Doing[a, then], lambda _: Exists[Memory, lambda after: Exists[Nat, lambda steps: Exists[
        Pi[Nat, lambda spare: Eq[out(spare + steps), Done(after, Tt())]], lambda _: Exists[Fn[Nat, Bool], lambda open: Exists[
            Fn[Nat, Nat], lambda home: Showing[then, after, open, home, empty, pools, Nil()]
        ]]
    ]]]]]


def does(a: Heap, m: Memory, open: Fn[Nat, Bool], empty: Nat, pools: Nat, out: Fn[Nat, Out[Unit]], it: Operation[a, m, open, empty, pools, out]) -> Does(
    a, empty, pools, out
):
    match it:
        case Operates(then, after, steps, opened, home, did, runs, shown):
            return Pair(then, Pair(did, Pair(after, Pair(steps, Pair(runs, Pair(opened, Pair(home, shown)))))))


def one_count_more(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, reach: Reach[a, v],
    filled: Eq[open(v), False], shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Does(a, empty, pools, lambda _: retain(w, h, m, empty, pools, Address(At(v, 0)))):
    return does(a, m, open, empty, pools, lambda _: retain(w, h, m, empty, pools, Address(At(v, 0))), retains(
        w, h, a, m, open, home, empty, pools, v, reach, filled, shown
    ))


def one_count_less(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, owner: Eq[1 <= a.owners(v), True],
    filled: Eq[open(v), False], shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Does(a, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, Address(At(v, 0)))):
    return does(a, m, open, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, Address(At(v, 0))), releases(
        w, h, a, m, open, home, empty, pools, v, owner, filled, shown
    ))


def constants_have_no_count(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, x: Word, constant: Eq[word_plain(x), False],
    shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Does(a, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, x)):
    return does(a, m, open, empty, pools, lambda fuel: release(fuel, w, h, m, empty, pools, x), releases_constant(
        w, h, a, m, open, home, empty, pools, x, constant, shown
    ))


def the_end_of_all_that_dies(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, v: Nat, waiting: List[Nat], head: Word,
    line: Line[a, Cons(v, waiting)], ready: Eq[open(v), False], filled: Filled(open, waiting), chain: Chain[m, head, waiting],
    shown: Showing[a, m, open, home, empty, pools, waiting], fuel: Nat, enough: Eq[many(a.edges) + many(waiting) < fuel, True],
) -> Exists[Heap, lambda then: Exists[Ends[a, v, waiting, then], lambda _: Exists[Memory, lambda after: Exists[Nat, lambda steps: Pi[
    Nat, lambda spare: Eq[end_object(spare + steps, w, h, m, empty, pools, Address(At(v, 0)), head), Done(after, Tt())]
]]]]]:
    match it_ends(fuel, w, h, a, m, open, home, empty, pools, v, waiting, head, line, ready, filled, chain, shown, enough):
        case ItEnded(then, after, steps, _, _, ends, runs, _):
            return Pair(then, Pair(ends, Pair(after, Pair(steps, runs))))


def an_object_from_a_pool(
    w: World, h: Host, a: Heap, m: Memory, open: Fn[Nat, Bool], home: Fn[Nat, Nat], empty: Nat, pools: Nat, k: Nat, d: Nat, small: Eq[k <= 16, True],
    shown: Showing[a, m, open, home, empty, pools, Nil()],
) -> Taken[
    a, m, open, empty, pools, k, d, lambda fuel: fixed(fuel, w, h, m, empty, pools, k, Address(At(d, 0))),
    lambda fuel: obtain(fuel, w, h, m, empty, pools, Address(At(d, 0)), Number(nonneg(0))),
]:
    return reuses(w, h, a, m, open, home, empty, pools, k, d, small, shown)
'''


def test_the_claims_hold():
    Session()._check_source("<claims>", "claims", CLAIMS)


# -- wrong code --------------------------------------------------------------

#: The function that changes, the module with its theorem, the text of the generator and the wrong text.
MUTANTS = {
    "the list of the waiting objects is lost": ("end_slot", "slot_loop", "self.write(b, child, COUNT, dead)", "self.write(b, child, COUNT, word(0))"),
    "a slot gives up no count": (
        "end_slot", "slot_loop", "self.write(b, child, COUNT, b.sub(count, word(1)))", "self.write(b, child, COUNT, b.sub(count, word(0)))",
    ),
    "every second slot is left out": (
        "end_slot", "slot_loop", "at.add_incoming(b.add(at, word(8)), following)", "at.add_incoming(b.add(at, word(16)), following)",
    ),
    "the slots of the elements are left out": ("end_object", "ends", "total.add_incoming(every, elements)", "total.add_incoming(slots, elements)"),
    "the next object keeps the link as its count": ("end_object", "ends", "            self.write(b, dead, COUNT, word(1))\n", ""),
    "a kept object shows its slots": (
        "discard", "discard", "                self.write(b, value, DESCRIPTOR, self.describe(b, 0, 0, 0))\n                fits", "                fits",
    ),
    "a pool never gets full": ("discard", "discard", "b.store(b.sub(left, word(1)), room)", "b.store(left, room)"),
    "an object too large for the table is kept": ("discard", "discard", "word(8 * (FIRST + POOLED)))\n", "word(8 * (FIRST + POOLED + 1)))\n"),
    "a kept object does not link the others": ("discard", "discard", "            self.write(b, value, ELEMENTS, b.load(head))\n", ""),
    "a last count is only taken off": (
        "release", "operations", 'b.icmp_unsigned("!=", count, word(1)))\n            b.store', 'b.icmp_unsigned("!=", count, word(0)))\n            b.store',
    ),
    "two counts for one": ("retain", "operations", "b.store(b.add(b.load(count), word(1)), count)", "b.store(b.add(b.load(count), word(2)), count)"),
    "a pool gives an object out twice": (
        "fixed", "reuse", "b.position_at_end(kept)\n            b.store(self.read(b, found, ELEMENTS), head)",
        "b.position_at_end(kept)\n            b.store(found, head)",
    ),
    "a pool gets smaller with each use": ("fixed", "reuse", "            b.store(b.add(b.load(room), word(1)), room)\n", ""),
    "an object from a pool shows no slots": ("fixed", "reuse", "            self.write(b, found, DESCRIPTOR, descriptor)\n", ""),
}


def generator(tmp_path, old="", new=""):
    text = Path(objects.__file__).read_text("utf-8")
    assert old == new or text.count(old) == 1, text.count(old)
    path = tmp_path / "objects.py"
    path.write_text(text.replace(old, new) if old else text, "utf-8")
    spec = importlib.util.spec_from_file_location("pcc.ir.edited_objects", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.CountedObjects


def definitions(text):
    head, *rest = re.split(r"(?m)^(?=def )", text)
    return head, {re.match(r"def (\w+)", item)[1]: item for item in rest}


def checked_with(kind, changed, part):
    """Check the theorems of ``part`` about other code for the function ``changed``."""
    head, before = definitions(CODE.read_text("utf-8"))
    _, after = definitions(extract_compiled.translate(kind))
    others = {name for name in before if before[name] != after[name]}
    assert others <= {changed}, others
    rest = [name for name in before if name != changed]
    session = Session()
    session._check_source("<code>", "edited_code", f"{head}from pcc.proof.collector_counted_code import {', '.join(rest)}\n\n\n{after[changed]}")
    text = (PROOF / f"collector_counted_{part}.py").read_text("utf-8")
    ours = f"from edited_code import {changed}\nfrom pcc.proof.collector_counted_code import "
    found = re.search(r"from pcc\.proof\.collector_counted_code import ([^\n]*)\n", text)
    names = [name for name in found[1].split(", ") if name != changed]
    assert len(names) < len(found[1].split(", ")), f"{part} is not about {changed}"
    text = text.replace(found[0], ours + ", ".join(names) + "\n" if names else f"from edited_code import {changed}\n")
    session._check_source("<theorem>", "edited", text)


@pytest.mark.parametrize("name", MUTANTS)
def test_wrong_code_has_no_proof(name, tmp_path):
    changed, part, old, new = MUTANTS[name]
    with pytest.raises(CheckError, match="<theorem>"):
        checked_with(generator(tmp_path, old, new), changed, part)


@pytest.mark.parametrize("changed, part", sorted({(changed, part) for changed, part, _, _ in MUTANTS.values()}))
def test_the_unchanged_code_passes_the_same_way(changed, part, tmp_path):
    checked_with(generator(tmp_path), changed, part)
