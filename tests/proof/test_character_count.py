"""A word and four words of ASCII have as many characters as the runtime counts for them: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import character_count_source, extract_character_count
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(character_count_source.__file__).parent
SOURCE = extract_character_count.SOURCE


def checked_with(source):
    session = Session()
    session._check_source("<character_count_source>", "pcc.proof.character_count_source", source)
    session._check_source(str(PROOF / "character_count.py"), "pcc.proof.character_count", (PROOF / "character_count.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "character_count_source.py").read_text("utf-8") == extract_character_count.translate(), (
        "run python -m pcc.proof.extract_character_count > pcc/proof/character_count_source.py and repair the proof"
    )


BYTES = "abcdefgh"
INSIDE = ", ".join(f"{b}1: Eq[{b} <= 255, True]" for b in BYTES)
QUIET = ", ".join(f"{b}2: Eq[{b} // 128 % 2 == 1, False]" for b in BYTES)
FLAGS = "flags(" + ", ".join(f"flag({b})" for b in BYTES) + ")"
#: The theorems as they are to be read, so weaker ones fail here.
CLAIMS = f'''
from pcc.proof.character_count import ascii_count, flags, four_times, one, word_count
from pcc.proof.character_count_source import flag, four_words, starts
from pcc.proof.finite import each_holds
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat, linear


def begun(byte: Nat) -> Nat:
    return 0 if byte // 64 == 2 else 1


def the_same(byte: Nat, inside: Eq[byte <= 255, True]) -> Eq[one(byte), begun(byte)]:
    return linear(each_holds(lambda b: one(b) == begun(b), 255, byte, inside, Refl()))


def of_a_word({", ".join(f"{b}: Nat" for b in BYTES)}, {INSIDE}) -> Eq[starts({FLAGS}), {" + ".join(f"begun({b})" for b in BYTES)}]:
    return linear(
        word_count({", ".join(BYTES)}, {", ".join(b + "1" for b in BYTES)}), {", ".join(f"the_same({b}, {b}1)" for b in BYTES)},
    )


def of_ascii({", ".join(f"{b}: Nat" for b in BYTES)}, {INSIDE}, {QUIET}) -> Eq[starts({FLAGS}), 8]:
    return ascii_count({", ".join(BYTES)}, {", ".join(b + "1" for b in BYTES)}, {", ".join(b + "2" for b in BYTES)})


def of_four() -> Eq[four_words(), 32]:
    return four_times()
'''


def test_the_theorems_say_how_many_characters_begin():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new"), [
    # Bytes from 192 begin a character as well.
    ("(word >> 7) & ((word >> 6) ^ -1) & 72340172838076673", "(word >> 7) & ((word >> 5) ^ -1) & 72340172838076673"),
    # Another byte of the product, another number of bytes.
    ("return 8 - (total >> 56)", "return 8 - (total >> 48)"),
    ("return 8 - (total >> 56)", "return 7 - (total >> 56)"),
    # The test looks at another bit, or in three of the words.
    ("(first | second | third | fourth) & -9187201950435737472) == 0", "(first | second | third | fourth) & 4629771061636907072) == 0"),
    ("(first | second | third | fourth) & -9187201950435737472) == 0", "(first | second | third) & -9187201950435737472) == 0"),
    ("            count = count + 32\n", "            count = count + 24\n"),
    # The bytes after the last word.
    ("if (load_i8(data, at) & 0xC0) != 0x80:\n            count", "if (load_i8(data, at) & 0xC0) != 0xC0:\n            count"),
])
def test_another_count_does_not_check(tmp_path, old, new):
    text = (Path(RUNTIME) / SOURCE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (tmp_path / SOURCE).write_text(text.replace(old, new), "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_character_count.translate(str(tmp_path)))
