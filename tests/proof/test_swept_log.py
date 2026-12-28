"""A thread that looks through its young log: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_swept_log, swept_log_source
from pcc.proof.session import CheckError, Session

PROOF = Path(swept_log_source.__file__).parent

#: The theorems as they are to be read, so weaker ones fail here.
CLAIM = '''
from pcc.proof.generations import member
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat
from pcc.proof.swept_log import entries, not_ahead, only_those, room, still_named
from pcc.proof.swept_log_source import staying, swept


def nothing_is_forgotten(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], count: Nat, x: Nat,
                         named: Eq[member(x, entries(log, 0, count)), True], counts: Eq[wanted(x) if living(x) else not cell(x), True]) -> Eq[
        member(x, entries(swept(living, wanted, cell, log, 0, 0, count), 0, staying(living, wanted, cell, log, 0, 0, count))), True]:
    return still_named(living, wanted, cell, log, count, x, named, counts)


def nothing_is_new(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], count: Nat, x: Nat,
                   named: Eq[member(x, entries(swept(living, wanted, cell, log, 0, 0, count), 0, staying(living, wanted, cell, log, 0, 0, count))), True]) -> Eq[
        member(x, entries(log, 0, count)), True]:
    return only_those(living, wanted, cell, log, count, x, named)


def it_fits(living: Fn[Nat, Bool], wanted: Fn[Nat, Bool], cell: Fn[Nat, Bool], log: Fn[Nat, Nat], place: Nat, kept: Nat, left: Nat,
            behind: Eq[kept <= place, True]) -> Eq[staying(living, wanted, cell, log, place, kept, left) <= place + left, True]:
    return not_ahead(living, wanted, cell, log, place, kept, left, behind)


def one_more_fits(stay: Nat, count: Nat, half: Eq[stay * 2 <= count, True], some: Eq[0 < count, True]) -> Eq[stay + 1 <= count, True]:
    return room(stay, count, half, some)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "swept_log_source.py").read_text("utf-8") == extract_swept_log.translate(), (
        "run python -m pcc.proof.extract_swept_log > pcc/proof/swept_log_source.py and repair the proof"
    )


def test_the_theorems_say_that_the_entries_stay():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    ("return not wanted(address) if living(address) else cell(address)", "return True"),
    ("return not wanted(address) if living(address) else cell(address)", "return not wanted(address) if living(address) else True"),
    ("write(log, kept, log(place)), place + 1, kept + 1, left - 1))\n\n", "write(log, kept, log(place)), place + 1, kept, left - 1))\n\n"),
])
def test_a_sweep_that_forgets_is_not_proved(old, new):
    source = (PROOF / "swept_log_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<swept_log_source>", "pcc.proof.swept_log_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "swept_log.py"), "pcc.proof.swept_log", (PROOF / "swept_log.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("                if (load_i32(obj, 12) & wanted) != wanted:\n", "                if (load_i32(obj, 12) & wanted) == 0:\n"),
    ("            elif ptr_is_null(pcc_allocator_granule_object_slot(obj)) == 0:\n", "            else:\n"),
    ("load_i32(global_addr(\"pcc_counts_alone\"), 0) != 0\n", "1 != 0\n"),
])
def test_another_sweep_is_not_read(old, new):
    text = extract_swept_log.SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    with pytest.raises(extract_swept_log.Unsupported):
        extract_swept_log.translate(text.replace(old, new))
