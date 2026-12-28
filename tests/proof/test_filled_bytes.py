"""The stores that fill a constant number of bytes: the x86-64 backend against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.backend.self_backend_x86_mir_emit import _filled
from pcc.proof import extract_filled_bytes, filled_bytes_source
from pcc.proof.session import CheckError, Session

PROOF = Path(filled_bytes_source.__file__).parent

#: The theorems as they are to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.filled_bytes import every_byte, no_other
from pcc.proof.filled_bytes_source import stored
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def each_byte_is_stored(count: Nat, byte: Nat, room: Eq[16 <= count, True], before: Eq[byte < count, True]) -> Eq[
        stored(count, 0, count, byte), True]:
    return every_byte(count, byte, room, before)


def none_behind_them(turns: Nat, count: Nat, byte: Nat, room: Eq[16 <= count, True], behind: Eq[count <= byte, True]) -> Eq[
        stored(turns, 0, count, byte), False]:
    return no_other(turns, 0, count, byte, room, behind)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "filled_bytes_source.py").read_text("utf-8") == extract_filled_bytes.translate(), (
        "run python -m pcc.proof.extract_filled_bytes > pcc/proof/filled_bytes_source.py and repair the proof"
    )


def test_the_theorems_say_that_the_bytes_are_filled_and_no_other():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    ("filled + 16 <= count else", "filled + 15 <= count else"),
    ("else monus(count, 16)", "else monus(count, 15)"),
    ("else monus(count, 16)", "else monus(count, 17)"),
])
def test_another_place_is_not_proved(old, new):
    source = (PROOF / "filled_bytes_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<filled_bytes_source>", "pcc.proof.filled_bytes_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "filled_bytes.py"), "pcc.proof.filled_bytes", (PROOF / "filled_bytes.py").read_text("utf-8"))


def test_another_loop_is_not_read():
    text = extract_filled_bytes.SOURCE.read_text("utf-8")
    assert text.count("        filled = place + 16\n") == 1
    with pytest.raises(extract_filled_bytes.Unsupported):
        extract_filled_bytes.translate(text.replace("        filled = place + 16\n", "        filled += 16\n"))


def test_the_model_is_what_the_backend_emits():
    for count in range(16, 100):
        places = [int(line.split("r11 + ")[1].split("]")[0]) for line in _filled(count, 0)[1:]]
        assert {place + byte for place in places for byte in range(16)} == set(range(count))
        assert len(places) == (count + 15) // 16
