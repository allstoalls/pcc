"""The characters that ``str.strip`` takes off: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_strip_members, strip_members_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import Unsupported

PROOF = Path(strip_members_source.__file__).parent
SOURCE = Path(extract_strip_members.SOURCE)

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat
from pcc.proof.strip_members import among, same_members
from pcc.proof.strip_members_source import taken


def the_table_holds_the_characters(text: list[Nat], byte: Nat, ascii_: Eq[byte < 128, True]) -> Eq[taken(text, byte), 1 if among(text, byte) else 0]:
    return same_members(text, byte, ascii_)


def among_is_membership(first: Nat, rest: list[Nat], byte: Nat) -> Eq[among([first, *rest], byte), True if byte == first else among(rest, byte)]:
    return Refl()
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "strip_members_source.py").read_text("utf-8") == extract_strip_members.translate(), (
        "run python -m pcc.proof.extract_strip_members > pcc/proof/strip_members_source.py and repair the proof"
    )


def test_the_theorem_says_that_the_table_answers_as_the_text():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    ("put(table, byte) if byte < 128 else table", "put(table, byte) if byte < 127 else table"),
    ("1 if place == byte else table(place)", "1 if place <= byte else table(place)"),
])
def test_another_table_is_not_proved(old, new):
    source = (PROOF / "strip_members_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<strip_members_source>", "pcc.proof.strip_members_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "strip_members.py"), "pcc.proof.strip_members", (PROOF / "strip_members.py").read_text("utf-8"))


@pytest.mark.parametrize(("old", "new"), [
    ("            store_i8(table, byte, 1)\n        else:\n            wide", "            store_i8(table, byte, 2)\n        else:\n            wide"),
    ("    memset(table, 0, 128)\n    wide", "    memset(table, 0, 64)\n    wide"),
    ("        byte = load_i8(data, hi - 1) & 0xFF\n        if byte < 128:", "        byte = load_i8(data, hi - 1) & 0xFF\n        if byte < 192:"),
])
def test_another_runtime_is_not_read(tmp_path, old, new):
    text = SOURCE.read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / SOURCE.name).write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_strip_members.translate(tmp_path / SOURCE.name)
