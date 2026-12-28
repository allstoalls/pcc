"""The object that texts of no or one byte share: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from pcc.proof import extract_shared_text, shared_text_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(shared_text_source.__file__).parent
FILES = ("freestanding_ascii_chars.py", "py_str.py", "py_str_accessors.py", "py_str_slice.py")

#: The theorem as it is to be read, so a weaker one fails here.
CLAIM = '''
from pcc.proof.lists import append
from pcc.proof.prelude import Eq, Refl
from pcc.proof.runtime import Nat
from pcc.proof.shared_text import nothing_before, nothing_behind, the_text_itself
from pcc.proof.shared_text_source import holds, picked


def it_holds_the_text(text: list[Nat], given: Eq[picked(text) < 129, True]) -> Eq[holds(picked(text)), text]:
    return the_text_itself(text, given)


def one_for_a_character(byte: Nat) -> Eq[picked([byte]), byte if byte < 128 else 129]:
    return Refl()


def the_other_side(text: list[Nat]) -> Eq[append([], text), text]:
    return nothing_before(text)


def the_first_side(text: list[Nat]) -> Eq[append(text, []), text]:
    return nothing_behind(text)
'''


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "shared_text_source.py").read_text("utf-8") == extract_shared_text.translate(), (
        "run python -m pcc.proof.extract_shared_text > pcc/proof/shared_text_source.py and repair the proof"
    )


def test_the_theorems_say_that_the_object_holds_the_text():
    Session()._check_source("<claim>", "claim", CLAIM)


@pytest.mark.parametrize(("old", "new"), [
    ("[place] if place < 128 else []", "[place] if place < 127 else []"),
    ("return byte if byte < 128 else 129", "return byte if byte < 129 else 129"),
])
def test_another_choice_is_not_proved(old, new):
    source = (PROOF / "shared_text_source.py").read_text("utf-8")
    assert source.count(old) == 1
    session = Session()
    session._check_source("<shared_text_source>", "pcc.proof.shared_text_source", source.replace(old, new))
    with pytest.raises(CheckError):
        session._check_source(str(PROOF / "shared_text.py"), "pcc.proof.shared_text", (PROOF / "shared_text.py").read_text("utf-8"))


@pytest.mark.parametrize(("name", "old", "new"), [
    ("freestanding_ascii_chars.py", "    1, 4294967300, 1, 1, -1, 97,  # U+0061\n", "    1, 4294967300, 1, 1, -1, 98,  # U+0061\n"),
    ("freestanding_ascii_chars.py", "    1, 4294967300, 0, 0, -1, 0,  # no character\n", "    1, 4294967300, 1, 1, -1, 0,  # no character\n"),
    ("freestanding_ascii_chars.py", "    if c < 0 or c >= 128:\n", "    if c < 0 or c > 128:\n"),
    ("py_str.py", "(byte_len == 1 and ptr_is_null(utf8) == 0)", "byte_len == 1"),
    ("py_str_accessors.py", "    if lb == 0:\n        return py_str_unchanged(a)\n", "    if lb == 0:\n        return a\n"),
])
def test_another_runtime_is_not_read(tmp_path, name, old, new):
    for file in FILES:
        shutil.copy(Path(RUNTIME) / file, tmp_path / file)
    text = (tmp_path / name).read_text("utf-8")
    assert text.count(old) == 1
    (tmp_path / name).write_text(text.replace(old, new), "utf-8")
    with pytest.raises(Unsupported):
        extract_shared_text.translate(tmp_path)
