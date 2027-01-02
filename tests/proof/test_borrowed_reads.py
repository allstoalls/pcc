"""An object is read at its place without a reference: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from pcc.proof import borrowed_reads_source, extract_borrowed_reads
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(borrowed_reads_source.__file__).parent

#: The theorems as they are to be read, so weaker ones fail here.
CLAIMS = '''
from pcc.proof.borrowed_reads import (
    an_attribute_of_the_class, field_given, held, item_given, it_says_what_it_did, no_field_with_others, no_hook_is_passed,
    no_item_with_others, nothing_else_is_written, only_an_item_of_a_list, the_place_had_the_last, the_same_field, the_same_item,
    tries, writes, yes,
)
from pcc.proof.borrowed_reads_source import attribute, field, item, plain, write_attribute, write_field, write_item, write_over
from pcc.proof.lone_field_source import field_alone
from pcc.proof.lone_list_source import item_alone
from pcc.proof.prelude import And, Both, Eq
from pcc.proof.runtime import Bool, Nat


def fields(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, unlike: Bool, some_hook: Bool,
    hooked: Bool, small: Bool,
) -> Eq[
    held(field(True, address, plain, below, beyond, negative, outside, unlike, some_hook, hooked)),
    field_given(field_alone(address, plain, below, beyond, negative, outside, unlike, some_hook, hooked, small, True, True)),
]:
    return the_same_field(address, plain, below, beyond, negative, outside, unlike, some_hook, hooked, small)


def items(address: Bool, leaving: Bool, negative: Bool, before: Bool, after: Bool, small: Bool, lasting: Bool) -> Eq[
    held(item(True, address, True, leaving, True, False, negative, before, after)),
    item_given(item_alone(address, True, leaving, negative, before, after, True, small, True, False, lasting, False)),
]:
    return the_same_item(address, leaving, negative, before, after, small, lasting)


def last(
    others: Nat, there: Bool, small: Bool, real: Bool, lasting: Bool,
    wrote: Eq[writes(write_over(there, small, real, lasting, others + 1 == 1)), True],
) -> Eq[others, 0]:
    return the_place_had_the_last(others, there, small, real, lasting, wrote)


def hooks(there: Bool, dict: Bool) -> And[
    Eq[tries(write_attribute(there, yes(plain(True, True, dict)))), False],
    And[
        Eq[tries(write_field(there, yes(plain(True, True, dict)))), False],
        And[
            Eq[tries(write_attribute(there, yes(plain(False, False, True)))), False],
            Eq[tries(write_field(there, yes(plain(False, False, True)))), False],
        ],
    ],
]:
    return no_hook_is_passed(there, dict)


def others(
    there: Bool, small: Bool, lasting: Bool, one: Bool, knows: Bool, learns: Bool,
) -> And[
    Eq[writes(write_over(there, small, False, lasting, one)), False],
    And[Eq[held(attribute(knows, learns, False)), False], Eq[tries(write_item(there, False)), False]],
]:
    return Both(
        nothing_else_is_written(there, small, lasting, one),
        Both(an_attribute_of_the_class(knows, learns), only_an_item_of_a_list(there)),
    )
'''


def with_runtime(folder, file, old, new):
    for name in extract_borrowed_reads.FILES:
        shutil.copy(Path(RUNTIME) / name, folder / name)
    text = (folder / file).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (folder / file).write_text(text.replace(old, new), "utf-8")
    return extract_borrowed_reads.translate(str(folder))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "borrowed_reads_source.py").read_text("utf-8") == extract_borrowed_reads.translate(), (
        "run python -m pcc.proof.extract_borrowed_reads > pcc/proof/borrowed_reads_source.py and repair the proof"
    )


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize("file, old, new", [
    # A float that somebody else has too.
    ("py_obj_stubs.py", "    if load_i64(held, 0) != 1:\n", "    if load_i64(held, 0) == 1:\n"),
    # A class with a __setattr__ of its own.
    ("py_class.py", "_class_may_hook_stores(cls) != 0:\n        return 0\n    return ptr_is_null(", "_class_may_hook_stores(cls) == 0:\n        return 0\n    return ptr_is_null("),
    # A second thread.
    ("py_class.py", "    if pcc_gc_counts_alone() == 0 or ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0 or idx < 0:\n        return null()",
     "    if pcc_gc_counts_alone() != 0 or ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0 or idx < 0:\n        return null()"),
    # The item behind the last one.
    ("py_list.py", "    if i < 0 or i >= length:\n        return null()\n    return load_ptr(items, i * C_POINTER_SIZE)",
     "    if i < 0:\n        return null()\n    return load_ptr(items, i * C_POINTER_SIZE)"),
])
def test_another_runtime_has_no_proof(tmp_path, file, old, new):
    try:
        source = with_runtime(tmp_path, file, old, new)
    except Unsupported:
        return
    session = Session()
    session._check_source("<source>", "pcc.proof.borrowed_reads_source", source)
    with pytest.raises(CheckError):
        session._check_source("borrowed_reads.py", "pcc.proof.borrowed_reads", (PROOF / "borrowed_reads.py").read_text("utf-8"))
