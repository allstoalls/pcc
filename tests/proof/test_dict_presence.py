"""`key in d` says what the lookup said, and counts nothing: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import dict_presence_source, extract_dict_presence
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(dict_presence_source.__file__).parent
FILE = extract_dict_presence.FILE

#: The theorems as they are to be read, so weaker ones fail here.
CLAIMS = '''
from pcc.proof.dict_presence import given_back, only_reads, owners, rooted, same_answer, steps, told
from pcc.proof.dict_presence_source import found, has
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Nat


def the_same(entry: Bool, absent: Bool, room: Bool, bound: Bool, small: Bool, counted: Bool, other: Bool) -> Eq[
    told(has(entry, absent, room, bound), rooted(entry, bound, other)),
    told(found(entry, absent, room, bound, small, counted), rooted(entry, bound, other)),
]:
    return same_answer(entry, absent, room, bound, small, counted, other)


def no_step(entry: Bool, absent: Bool, room: Bool, bound: Bool) -> Eq[steps(has(entry, absent, room, bound)), []]:
    return only_reads(entry, absent, room, bound)


def as_it_was(absent: Bool, room: Bool, others: Nat) -> Eq[
    owners(steps(found(True, absent, room, True, False, True)), others + 1) - 1, others + 1
]:
    return given_back(absent, room, others)
'''


def with_runtime(folder, old, new):
    text = (Path(RUNTIME) / FILE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (folder / FILE).write_text(text.replace(old, new), "utf-8")
    return extract_dict_presence.translate(str(folder))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "dict_presence_source.py").read_text("utf-8") == extract_dict_presence.translate(), (
        "run python -m pcc.proof.extract_dict_presence > pcc/proof/dict_presence_source.py and repair the proof"
    )


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_an_entry_without_a_value_is_no_answer(tmp_path):
    source = with_runtime(tmp_path, "DICTENTRY_VALUE_OFFSET)) != 0:\n        return -1\n    return 1", "DICTENTRY_VALUE_OFFSET)) != 0:\n        return 0\n    return 1")
    session = Session()
    session._check_source("<source>", "pcc.proof.dict_presence_source", source)
    with pytest.raises(CheckError):
        session._check_source("dict_presence.py", "pcc.proof.dict_presence", (PROOF / "dict_presence.py").read_text("utf-8"))


@pytest.mark.parametrize("old, new", [
    ("has: int = _dict_has_alone(d, key, kind, _dict_fast0_hash(key, kind))", "has: int = _dict_has_alone(d, key, kind, 0)"),
    ("    if kind != 0 and pcc_gc_counts_alone() != 0:\n        has", "    if kind != 0:\n        has"),
])
def test_another_question_is_refused(tmp_path, old, new):
    with pytest.raises(Unsupported):
        with_runtime(tmp_path, old, new)
