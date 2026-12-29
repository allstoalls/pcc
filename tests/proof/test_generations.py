"""Which generation the automatic collections look at: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from pcc.proof import extract_generations, generations_source
from pcc.proof.generations import selected
from pcc.proof.generations_source import due
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(generations_source.__file__).parent
FILES = (extract_generations.OBJECTS, extract_generations.TRACKING, extract_generations.FULL, extract_generations.SIEVE)

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.generations import after_young, as_cpython, counted_from_there, looked_at_again, member, never_less, one_node, only_what_lives, selected, soon
from pcc.proof.generations_source import Step, Young, based, due, noted, pended, rejoined, running
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Bool, Fn, Int, Nat


def cpython_picks_it(young: Int, middle: Int, pending: Int, quarter: Int, first: Int, second: Int) -> Eq[
        due(young, middle, pending, quarter, first, second), selected(young, middle, pending, quarter, first, second)]:
    return as_cpython(young, middle, pending, quarter, first, second)


def it_is_a_count(base: Int, tracked: Int) -> Eq[0 <= pended(base, tracked), True]:
    return never_less(base, tracked)


def a_drop_does_not_delay(base: Int, dropped: Int, later: Int, less: Eq[dropped < base, True], more: Eq[dropped <= later, True]) -> Eq[
        pended(based(base, dropped), later), later - dropped]:
    return counted_from_there(base, dropped, later, less, more)


def the_rule(count1: Int, count2: Int, pending: Int, quarter: Int, first: Int, second: Int) -> Eq[
        selected(count1, count2, pending, quarter, first, second), 2 if second < count2 and not (pending < quarter) else (1 if first < count1 else 0)]:
    return Refl()


def a_young_one_alone(young: Int, middle: Int, pending: Int, quarter: Int, first: Int, second: Int,
                      alone: Eq[due(young, middle, pending, quarter, first, second), 0]) -> Eq[first < young, False]:
    return soon(young, middle, pending, quarter, first, second, alone)


def what_was_kept_joins(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], x: Nat, kept: list[Nat], middle: list[Nat],
                        later: list[list[Nat]], there: Eq[member(x, kept), True], lives: Eq[(cell(x) or large(x)) and tracked(x), True]) -> Eq[
        member(x, rejoined(cell, large, tracked, after_young(later, noted(False, middle, Young(kept))))), True]:
    return looked_at_again(cell, large, tracked, x, kept, middle, later, there, lives)


def nothing_dead_joins(cell: Fn[Nat, Bool], large: Fn[Nat, Bool], tracked: Fn[Nat, Bool], x: Nat, middle: list[Nat],
                       joins: Eq[member(x, rejoined(cell, large, tracked, middle)), True]) -> Eq[(cell(x) or large(x)) and tracked(x), True]:
    return only_what_lives(cell, large, tracked, x, middle, joins)


def a_full_one_meets_none(full: Bool, middle: list[Nat], step: Step, before: Eq[middle if full else [], []]) -> Eq[
        noted(full, middle, step) if running(full, step) else [], []]:
    return one_node(full, middle, step, before)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "generations_source.py").read_text("utf-8") == extract_generations.translate(), (
        "run python -m pcc.proof.extract_generations > pcc/proof/generations_source.py and repair the proof"
    )


def test_the_theorems_say_that_the_generations_are_those_of_cpython():
    Session()._check_source("<claim>", "claim", CLAIM)


def test_the_rule_on_numbers():
    for young in range(9, 13):
        for middle in range(9, 13):
            for pending in (0, 24, 25, 26, 300):
                assert due(young, middle, pending, 25, 10, 10) == selected(young, middle, pending, 25, 10, 10)
    assert [due(11, 11, 25, 25, 10, 10), due(11, 11, 24, 25, 10, 10), due(10, 11, 24, 25, 10, 10)] == [2, 1, 0]


@pytest.mark.parametrize(("old", "new"), [
    ("threshold2 < middle_runs", "threshold2 <= middle_runs"),
    ("return tracked if tracked < base else base", "return base"),
    ("return middle if full else append(kept, middle)", "return append(kept, middle)"),
    ("(cell(address) or large(address)) and tracked(address)", "tracked(address)"),
    ("        case Begin():\n            return []", "        case Begin():\n            return middle"),
])
def test_other_generations_are_not_proved(old, new):
    source = (PROOF / "generations_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<generations_source>", "pcc.proof.generations_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "generations.py"), "pcc.proof.generations", (PROOF / "generations.py").read_text("utf-8"))


@pytest.mark.parametrize(("name", "old", "new"), [
    (extract_generations.OBJECTS, "    if young_runs > atomic_load_i32(global_addr(\"py_gc_threshold1\"), 0, \"acquire\"):\n", "    if young_runs > 10:\n"),
    (extract_generations.OBJECTS, "    if tracked < base:\n", "    if tracked < 0:\n"),
    (extract_generations.TRACKING, "                if middle != 0:\n                    _middle_note(obj)\n", "                _middle_note(obj)\n"),
    (extract_generations.FULL, "    pcc_gc_middle_drop()\n", ""),
    (extract_generations.SIEVE, "        pcc_gc_middle_note(obj)\n", "        pass\n"),
])
def test_another_runtime_is_not_read(tmp_path, name, old, new):
    for file in FILES:
        shutil.copy(Path(RUNTIME) / file, tmp_path / file)
    text = (tmp_path / name).read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / name).write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_generations.translate(tmp_path)
