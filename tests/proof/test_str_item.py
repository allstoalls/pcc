"""A character of a text with as many characters as bytes is the byte of its number: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_str_item, str_item_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(str_item_source.__file__).parent
SOURCE = extract_str_item.SOURCE


def checked_with(source):
    session = Session()
    session._check_source("<str_item_source>", "pcc.proof.str_item_source", source)
    session._check_source(str(PROOF / "str_item.py"), "pcc.proof.str_item", (PROOF / "str_item.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "str_item_source.py").read_text("utf-8") == extract_str_item.translate(), (
        "run python -m pcc.proof.extract_str_item > pcc/proof/str_item_source.py and repair the proof"
    )


#: The theorems as they are to be read, so weaker ones fail here.
CLAIMS = '''
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Int, Nat, nonneg
from pcc.proof.str_item import characters, each_is_one_byte, one_byte, same_place, single, some_bytes, total
from pcc.proof.str_item_source import byte_offset, normalise_index, width


def place(i: Int, size: Int, skipped: Int, there: Eq[normalise_index(i, size) < 0, False]) -> Eq[
        byte_offset(normalise_index(i, size), size, size, skipped), normalise_index(i, size)]:
    return same_place(i, size, skipped, there)


def wide(i: Int, size: Int, byte: Int, more: Int, there: Eq[normalise_index(i, size) < 0, False], ascii: Eq[byte < 128, True]) -> Eq[
        width(normalise_index(i, size), size, byte, more), nonneg(1)]:
    return one_byte(i, size, byte, more, there, ascii)


def ascii(widths: list[Nat], full: Eq[some_bytes(widths), True], alike: Eq[total(widths), characters(widths)]) -> Eq[single(widths), True]:
    return each_is_one_byte(widths, full, alike)
'''


def test_the_theorems_say_that_the_character_is_the_byte():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new"), [
    # The place after the last character is none.
    ("    if i < 0 or i >= cp_len:\n        return -1\n    return i\n", "    if i < 0 or i > cp_len:\n        return -1\n    return i\n"),
    # An index from the end counts from the end.
    ("    if i < 0:\n        i = i + cp_len\n    if i < 0 or i >= cp_len:\n        return -1\n", "    if i < 0 or i >= cp_len:\n        i = i + cp_len\n"),
    # The quick way asks whether the two counts are the same.
    ("        if load_i64(s, PYSTROBJECT_CP_LEN_OFFSET) == size:\n", "        if load_i64(s, PYSTROBJECT_CP_LEN_OFFSET) != size:\n"),
    # Another byte is another character.
    ("load_i8(s, PYSTROBJECT_DATA_OFFSET + place)", "load_i8(s, PYSTROBJECT_DATA_OFFSET + idx)"),
    # The first character begins at the first byte.
    ("    if cp_idx <= 0:\n        return 0\n    byte_len", "    if cp_idx <= 0:\n        return 1\n    byte_len"),
])
def test_another_way_does_not_check(tmp_path, old, new):
    text = (Path(RUNTIME) / SOURCE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (tmp_path / SOURCE).write_text(text.replace(old, new), "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_str_item.translate(str(tmp_path)))
