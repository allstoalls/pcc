"""A dict finds a key at the first two places of its probe order as its whole probe does: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import dict_first_source, extract_dict_first
from pcc.proof.session import CheckError, Session

RUNTIME = Path(extract_dict_first.RUNTIME)
PROOF = Path(dict_first_source.__file__).parent
SOURCE = extract_dict_first.SOURCE


def runtime_with(folder, function, old, new):
    text = (RUNTIME / SOURCE).read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    (folder / SOURCE).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    for name in (extract_dict_first.STRINGS, extract_dict_first.MEMORY):
        (folder / name).symlink_to(RUNTIME / name)
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "dict_first_source.py").read_text("utf-8") == extract_dict_first.translate(), (
        "run python -m pcc.proof.extract_dict_first > pcc/proof/dict_first_source.py and repair the proof"
    )


CLAIMS = '''
from pcc.proof.dict_first import At, in_an_end, same_answer, then
from pcc.proof.dict_first_source import Found, Kind, Later, Nowhere, Where, other_key, probe, rounds
from pcc.proof.prelude import And, Both, Eq, Or, Refl
from pcc.proof.runtime import Bool, Int, Nat


def same(
    room: Bool, indices: Bool, entries: Bool, kind: Kind,
    ix: Int, used: Bool, hashed: Bool, equal: Bool, filled: Bool, tagged: Bool, text: Bool, long: Bool, empty: Bool, bytes: Bool,
    alike: Bool, unsure: Bool,
    ix2: Int, used2: Bool, hashed2: Bool, equal2: Bool, filled2: Bool, tagged2: Bool, text2: Bool, long2: Bool, empty2: Bool, bytes2: Bool,
    alike2: Bool, unsure2: Bool, whole: And[Bool, And[Found, Where]],
    is_whole: Eq[whole, then(
        rounds(room, indices, entries, ix, used, hashed, kind, equal, filled, tagged, text, long, empty, bytes, alike, unsure),
        Both(True, rounds(
            room, indices, entries, ix2, used2, hashed2, kind, equal2, filled2, tagged2, text2, long2, empty2, bytes2, alike2, unsure2,
        )),
    )],
) -> Eq[
    probe(room, indices, entries, ix2, used2, hashed2, kind, equal2, filled2, tagged2, text2, long2, empty2, bytes2, alike2, unsure2,
          True, whole) if other_key(ix, used, hashed)
    else probe(room, indices, entries, ix, used, hashed, kind, equal, filled, tagged, text, long, empty, bytes, alike, unsure,
               False, whole),
    whole,
]:
    match is_whole:
        case Refl():
            return same_answer(
                room, indices, entries, kind,
                At(ix, used, hashed, equal, filled, tagged, text, long, empty, bytes, alike, unsure),
                At(ix2, used2, hashed2, equal2, filled2, tagged2, text2, long2, empty2, bytes2, alike2, unsure2),
            )


def the_next_round(later: And[Bool, And[Found, Where]]) -> Eq[then(Both(Later(), Nowhere()), later), later]:
    return Refl()


def ends(size: Nat, i: Nat, inside: Eq[i < size, True], short: Eq[size < 8, True]) -> Or[
    Eq[i < 4, True], And[Eq[size < i + 5, True], Eq[i < size, True]]
]:
    return in_an_end(size, i, inside, short)
'''


def test_the_theorem_says_that_both_answer_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


def checked_with(source):
    session = Session()
    session._check_source("<dict_first_source>", "pcc.proof.dict_first_source", source)
    session._check_source(str(PROOF / "dict_first.py"), "pcc.proof.dict_first", (PROOF / "dict_first.py").read_text("utf-8"))


def test_the_proof_checks_with_the_translation():
    checked_with(extract_dict_first.translate())


@pytest.mark.parametrize("function, old, new", [
    # An entry that is no longer used, or has another hash, is not the key's.
    ("_dict_probe_fast0", "if ix >= 0 and ix < entries_used:", "if ix >= 0:"),
    ("_dict_probe_fast0", "load_i64(entry, DICTENTRY_HASH_OFFSET) == hash_val", "capacity > 0"),
    # The second place counts only after another key at the first, not after one that was removed.
    ("_dict_probe_fast0", "ix >= 0 and ix < entries_used and load_i64(", "capacity > 0 and load_i64("),
    ("_dict_probe_fast0", "if ix == -1:", "if ix == -1 or ix == -2:"),
    # The place to insert at is unset when the key is there.
    ("_dict_probe_fast0", "store_i64(insert_slot, 0, -1)", "store_i64(insert_slot, 0, j)"),
    # An integer finds a str with its hash only by asking, and so does an object of another type.
    ("_dict_key_is_there", "            return 0\n    if ptr_is_null(entry_key) != 0 or is_tagged_int(entry_key) != 0:",
     "            return 1\n    if ptr_is_null(entry_key) != 0 or is_tagged_int(entry_key) != 0:"),
    # Texts of other length or bytes.
    ("_dict_key_is_there", "    if load_i64(entry_key, PYSTROBJECT_BYTE_LEN_OFFSET) != length:\n        return 0\n", ""),
    ("_dict_key_is_there",
     "return 1 if length == 0 or _memcmp(ptr_add(entry_key, PYSTROBJECT_DATA_OFFSET), text, length) == 0 else 0", "return 1"),
    # An entry of another type has no text to compare.
    ("_dict_key_is_there", "    if load_i32(entry_key, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:\n        return 0\n", ""),
    ("_dict_key_is_there", "return 1 if ptr_is_null(entry_key) == 0 else 0", "return 1"),
])
def test_a_first_look_that_finds_another_key_does_not_check(tmp_path, function, old, new):
    source = extract_dict_first.translate(runtime_with(tmp_path, function, old, new))
    with pytest.raises(CheckError):
        checked_with(source)


def test_an_unknown_condition_is_refused(tmp_path):
    folder = runtime_with(tmp_path, "_dict_key_is_there", "if kind != 2:", "if kind != 1:")
    with pytest.raises(extract_dict_first.Unsupported):
        extract_dict_first.translate(folder)


@pytest.mark.parametrize("old, new", [
    ("j = (j * 5 + _perturb_shift5(hash_val) + 1) & mask", "j = (j * 5 + hash_val + 1) & mask"),
    ("                ix = load_i64(indices, j * 8)\n", ""),
])
def test_another_second_place_is_refused(tmp_path, old, new):
    folder = runtime_with(tmp_path, "_dict_probe_fast0", old, new)
    with pytest.raises(extract_dict_first.Unsupported):
        extract_dict_first.translate(folder)


def test_another_comparison_of_short_texts_does_not_check(tmp_path):
    for name in (SOURCE, extract_dict_first.STRINGS):
        (tmp_path / name).symlink_to(RUNTIME / name)
    text = (RUNTIME / extract_dict_first.MEMORY).read_text("utf-8")
    old = "                and load_i32(lhs, size - 4) == load_i32(rhs, size - 4)):\n"
    assert text.count(old) == 1
    (tmp_path / extract_dict_first.MEMORY).write_text(text.replace(old, "                and load_i32(lhs, 4) == load_i32(rhs, 4)):\n"), "utf-8")
    with pytest.raises(CheckError):
        checked_with(extract_dict_first.translate(str(tmp_path)))
