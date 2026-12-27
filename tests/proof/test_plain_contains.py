"""A str or a small int is found in a tuple as the whole scan finds it: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_plain_contains, plain_contains_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(plain_contains_source.__file__).parent
SOURCE = extract_plain_contains.SOURCE


def runtime_with(folder, old, new):
    text = (Path(RUNTIME) / SOURCE).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    (folder / extract_plain_contains.CONSTANTS).symlink_to(Path(RUNTIME) / extract_plain_contains.CONSTANTS)
    (folder / SOURCE).write_text(text.replace(old, new), "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<plain_contains_source>", "pcc.proof.plain_contains_source", source)
    session._check_source(str(PROOF / "plain_contains.py"), "pcc.proof.plain_contains", (PROOF / "plain_contains.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "plain_contains_source.py").read_text("utf-8") == extract_plain_contains.translate(), (
        "run python -m pcc.proof.extract_plain_contains > pcc/proof/plain_contains_source.py and repair the proof"
    )


#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.plain_contains import equal_as_asked, right, same_as_scan
from pcc.proof.plain_contains_source import Item, asked, plain, scan, value
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Fn, Nat


def equal(a: Item, b: Item) -> Eq[value(a, b), asked(a, b)]:
    return equal_as_asked(a, b)


def the_same(items: list[Item], item: Item, size: Fn[Nat, Nat]) -> right(plain(items, item, size), scan(items, item)):
    return same_as_scan(items, item, size)
'''


def test_the_theorem_says_that_the_scan_answers_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("old", "new"), [
    # A float or a bool can equal the int, and an object of the program anything.
    ("            elif tag != PY_TYPE_NONE:\n                return -1\n", ""),
    # Two texts of one length are not one text.
    ("PYSTROBJECT_BYTE_LEN_OFFSET)\n                        and py_str_eq(other, item) != 0):", "PYSTROBJECT_BYTE_LEN_OFFSET)):"),
    # A str that is no small int is looked for like one.
    ("    if small == 0 and load_i32(item, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:\n        return -1\n", ""),
    # The same object is the item.
    ("        if ptr_eq(other, item) != 0:\n            return 1\n        if is_tagged_int(other)",
     "        if ptr_eq(other, item) != 0:\n            return 0\n        if is_tagged_int(other)"),
    # Two small ints of one parity, a str and an object of a class that inherits str.
    ("            return 1 if ptr_eq(a, b) != 0 else 0\n", "            return 1\n"),
    (" and load_i32(b, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STR:\n                return py_str_eq(a, b)\n",
     ":\n                return py_str_eq(a, b)\n"),
    # Another equality of two strs.
    ("            if py_str_eq(a, b) != 0:\n                return 1\n            return 0\n", "            return 0\n"),
])
def test_another_way_does_not_check(tmp_path, old, new):
    folder = runtime_with(tmp_path, old, new)
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_plain_contains.translate(folder))
