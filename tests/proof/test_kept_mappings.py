"""Mappings that the allocator keeps: the source against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_kept_mappings, kept_mappings_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(kept_mappings_source.__file__).parent
SOURCE = Path(extract_kept_mappings.SOURCE)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "kept_mappings_source.py").read_text("utf-8") == extract_kept_mappings.translate(), (
        "run python -m pcc.proof.extract_kept_mappings > pcc/proof/kept_mappings_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.kept_mappings import freed_is_kept_once, once, room, taken_is_nobodys, taken_leaves_the_others
from pcc.proof.kept_mappings_source import bytes_with, lists_with, lists_without, state_with, state_without
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat, Pi
from pcc.proof.sorting import count


def a_freed_mapping_is_in_one_place(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], user: Nat, full: Bool,
    before: Pi[Nat, lambda q: Pi[Nat, lambda i: Eq[count(q, lists(i)), once(kept(q), home(q), i)]]], free: Eq[kept(user), False],
) -> Pi[Nat, lambda q: Pi[Nat, lambda i: Eq[count(q, lists_with(lists, home(user), user, full)(i)), once(state_with(kept, user, full)(q), home(q), i)]]]:
    return freed_is_kept_once(lists, kept, home, user, full, before, free)


def a_mapping_handed_out_is_in_no_list(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], here: Nat, user: Nat, rest: list[Nat], i: Nat,
    before: Pi[Nat, lambda q: Pi[Nat, lambda i: Eq[count(q, lists(i)), once(kept(q), home(q), i)]]], first: Eq[lists(here), [user, *rest]],
) -> Eq[count(user, lists_without(lists, here)(i)), 0]:
    return taken_is_nobodys(lists, kept, home, here, user, rest, i, before, first)


def the_others_stay_where_they_are(
    lists: Fn[Nat, list[Nat]], kept: Fn[Nat, Bool], home: Fn[Nat, Nat], here: Nat, user: Nat, rest: list[Nat],
    before: Pi[Nat, lambda q: Pi[Nat, lambda i: Eq[count(q, lists(i)), once(kept(q), home(q), i)]]], first: Eq[lists(here), [user, *rest]],
) -> Pi[Nat, lambda q: Pi[Nat, lambda i: Eq[count(q, lists_without(lists, here)(i)), once(state_without(kept, user)(q), home(q), i)]]]:
    return taken_leaves_the_others(lists, kept, home, here, user, rest, before, first)


def never_more_than_eight_mebibytes(held: Nat, size: Nat, most: Eq[size <= 8388608, True]) -> Eq[bytes_with(held, size) <= 8388608, True]:
    return room(held, size, most)
'''


def test_the_theorems_say_that_a_mapping_has_one_owner():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new"), [
    # The list keeps the mapping that is handed out.
    ("following(lists(i)) if i == here else lists(i)", "lists(i)"),
    # The state word is not written when a mapping is handed out, or kept.
    ("False if q == user else kept(q)", "kept(q)"),
    ("True if q == user else (False if full else kept(q))", "False if full else kept(q)"),
    # What there is no room for is not counted out.
    ("(0 if is_full(held, size) else held) + size", "held + size"),
])
def test_a_wrong_allocator_is_not_proved(old, new):
    source = (PROOF / "kept_mappings_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<kept_mappings_source>", "pcc.proof.kept_mappings_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "kept_mappings.py"), "pcc.proof.kept_mappings", (PROOF / "kept_mappings.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("        store_i64(user, GRANULE_STATE_OFFSET, MAPPING_USED_AGAIN)\n", ""),
    ("    if load_i64(user, GRANULE_STATE_OFFSET) == MAPPING_KEPT:\n", "    if load_i64(user, GRANULE_STATE_OFFSET) == MAPPING_USED_AGAIN:\n"),
    ("        store_ptr(head, 0, null())\n        while ptr_is_null(user) == 0:\n", "        while ptr_is_null(user) == 0:\n"),
    ("MAPPING_KEPT = 5783538902897647431", "MAPPING_KEPT = 5783538902897647430"),
])
def test_another_allocator_is_not_read(tmp_path, old, new):
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / "allocator.py").write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_kept_mappings.translate(tmp_path / "allocator.py")
