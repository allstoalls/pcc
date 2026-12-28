"""gc.freeze() and gc.unfreeze(): the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_permanent_generation, permanent_generation_source
from pcc.proof.session import CheckError, Session

PROOF = Path(permanent_generation_source.__file__).parent

#: The theorems as they are to be read, so weaker ones fail here.
CLAIM = '''
from pcc.proof.permanent_generation import (
    dying_of, freeze_counts, given_back, is_tracked, nothing_is_left, population, still_asked, still_asked_after, the_others_stay, total,
    tracked_of, unfreeze_counts,
)
from pcc.proof.permanent_generation_source import Flags, frozen, moved, returned, thawed
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat


def no_collection_takes_it(flags: Flags, living: Eq[dying_of(flags), False]) -> Eq[tracked_of(frozen(False, flags)), False]:
    return nothing_is_left(flags, living)


def freeze_does_not_show(apart: Bool, flags: Flags) -> Eq[is_tracked(frozen(apart, flags)), is_tracked(flags)]:
    return still_asked(apart, flags)


def unfreeze_does_not_show(apart: Bool, flags: Flags) -> Eq[is_tracked(thawed(apart, flags)), is_tracked(flags)]:
    return still_asked_after(apart, flags)


def all_come_back(flags: Flags, living: Eq[dying_of(flags), False]) -> Eq[tracked_of(thawed(False, frozen(False, flags))), is_tracked(flags)]:
    return given_back(flags, living)


def others(flags: Flags) -> Eq[frozen(True, flags), flags]:
    return the_others_stay(flags)


def count_after_freeze(apart: Fn[Nat, Bool], flags: Fn[Nat, Flags], objects: list[Nat]) -> Eq[
        population(lambda x: frozen(apart(x), flags(x)), objects) + total(lambda x: moved(apart(x), flags(x)), objects), population(flags, objects)]:
    return freeze_counts(apart, flags, objects)


def count_after_unfreeze(apart: Fn[Nat, Bool], flags: Fn[Nat, Flags], objects: list[Nat]) -> Eq[
        population(lambda x: thawed(apart(x), flags(x)), objects), population(flags, objects) + total(lambda x: returned(apart(x), flags(x)), objects)]:
    return unfreeze_counts(apart, flags, objects)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "permanent_generation_source.py").read_text("utf-8") == extract_permanent_generation.translate(), (
        "run python -m pcc.proof.extract_permanent_generation > pcc/proof/permanent_generation_source.py and repair the proof"
    )


def test_the_theorems_say_that_only_the_generation_changes():
    Session()._check_source("<claim>", "claim", CLAIM)


FROZEN = "each(Marks(True, False, False, False), Marks(False, False, False, True), Marks(True, False, True, False), Marks(False, True, False, False), apart, flags)"


@pytest.mark.parametrize(("old", "new"), [
    # It leaves the tracked flag, gives no other one, or takes an object that dies.
    (FROZEN, FROZEN.replace("Marks(True, False, True, False)", "Marks(False, False, True, False)")),
    (FROZEN, FROZEN.replace("Marks(False, True, False, False), apart", "Marks(False, False, False, False), apart")),
    (FROZEN, FROZEN.replace("Marks(False, False, False, True)", "Marks(False, False, False, False)")),
    # unfreeze() counts what is tracked again already.
    ("settled(apart, flags)) else 0", "flags) else 0"),
    (" and not apart)", ")"),
])
def test_another_walk_is_not_proved(old, new):
    source = (PROOF / "permanent_generation_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<source>", "pcc.proof.permanent_generation_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "permanent_generation.py"), "pcc.proof.permanent_generation",
                              (PROOF / "permanent_generation.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("            pcc_gc_backend0_full_abort()\n", "            pass\n"),
    ("_PERMANENT: i64 = 4096\n", "_PERMANENT: i64 = 2\n"),
    ("                or pcc_capi_is_cext_type_tag(tag) != 0):\n", "                ):\n"),
])
def test_another_runtime_is_not_read(old, new):
    text = extract_permanent_generation.SOURCE.read_text("utf-8")
    old = old.replace("                or pcc", "                        or pcc")
    assert text.count(old) == 1
    with pytest.raises(extract_permanent_generation.Unsupported):
        extract_permanent_generation.translate(text.replace(old, new))
