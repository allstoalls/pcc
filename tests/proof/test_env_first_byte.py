"""Finding an environment variable by its first byte: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import env_first_byte_source, extract_env_first_byte
from pcc.proof.session import Session
from pcc.proof.ways import Unsupported

PROOF = Path(env_first_byte_source.__file__).parent
SOURCE = Path(extract_env_first_byte.SOURCE)

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.env_first_byte import same_lookup
from pcc.proof.env_first_byte_source import asked, matches
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Bool, Fn, Nat


def the_same_entries_are_found(any_byte: Bool, windows: Bool, entry: Fn[Nat, Nat], name: Fn[Nat, Nat], size: Nat, some: Eq[1 <= size, True],
                               case_counts: Eq[(True if windows else False) and (False if any_byte else True), False]) -> Eq[
    asked(any_byte, windows, entry, name, size), matches(windows, entry, name, size)
]:
    return same_lookup(any_byte, windows, entry, name, size, some, case_counts)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "env_first_byte_source.py").read_text("utf-8") == extract_env_first_byte.translate(), (
        "run python -m pcc.proof.extract_env_first_byte > pcc/proof/env_first_byte_source.py and repair the proof"
    )


def test_the_theorem_says_that_no_entry_is_missed():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize("windows", [False, True])
def test_the_model_finds_what_is_there(windows):
    names = [b"PATH", b"path", b"P", b"\xc3\xa9", b"Q"]
    for text in names:
        for name in names:
            entry = bytes(byte ^ 128 for byte in text + b"=x\0")
            asks = bytes(byte ^ 128 for byte in name + b"\0")
            found = env_first_byte_source.asked(windows or name[0] > 127, windows, entry.__getitem__, asks.__getitem__, len(name)) if len(name) <= len(text) else False
            assert found == (text.upper() == name.upper() if windows else text == name)


@pytest.mark.parametrize(("old", "new"), [
    ("(first < 0 or load_i8(entry, 0) == first)", "(load_i8(entry, 0) == first)"),
    ("first: i64 = -1 if load_i8(target_sys_platform(), 0) == 119 else load_i8(name, 0)", "first: i64 = load_i8(name, 0)"),
    ("    if length <= 0:\n        return -1\n    offset: i64 = 0", "    if length < 0:\n        return -1\n    offset: i64 = 0"),
])
def test_another_lookup_is_not_read(tmp_path, old, new):
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / SOURCE.name).write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_env_first_byte.translate(tmp_path / SOURCE.name)
