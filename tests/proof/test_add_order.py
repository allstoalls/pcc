"""No case of py_obj_add stands before that of two strs, lists or tuples: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import add_order_source, extract_add_order
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(add_order_source.__file__).parent
SOURCE = extract_add_order.SOURCE


def checked_with(source):
    session = Session()
    session._check_source("<add_order_source>", "pcc.proof.add_order_source", source)
    session._check_source(str(PROOF / "add_order.py"), "pcc.proof.add_order", (PROOF / "add_order.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "add_order_source.py").read_text("utf-8") == extract_add_order.translate(), (
        "run python -m pcc.proof.extract_add_order > pcc/proof/add_order_source.py and repair the proof"
    )


#: The theorems as they are to be read, so weaker ones fail here.
CLAIMS = '''
from pcc.proof.add_order import lists, texts, tuples
from pcc.proof.add_order_source import case_of, list_refused, list_tag, str_tag, text_refused, tuple_refused, tuple_tag
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Nat


def strs(extensions: Nat) -> Eq[case_of(str_tag(), str_tag(), extensions), text_refused()]:
    return texts(extensions)


def of_lists(extensions: Nat) -> Eq[case_of(list_tag(), list_tag(), extensions), list_refused()]:
    return lists(extensions)


def of_tuples(extensions: Nat) -> Eq[case_of(tuple_tag(), tuple_tag(), extensions), tuple_refused()]:
    return tuples(extensions)
'''


def test_the_theorems_say_that_no_other_case_takes_them():
    Session()._check_source("<claims>", "claims", CLAIMS)


BYTES = """    if (at == PY_TYPE_BYTES or at == PY_TYPE_BYTEARRAY) and (bt == PY_TYPE_BYTES or bt == PY_TYPE_BYTEARRAY):
        return py_bytes_concat(a, b)
"""


@pytest.mark.parametrize(("old", "new"), [
    # A case that takes two strs, and one that takes a list and anything.
    (BYTES, BYTES + "    if at == PY_TYPE_STR and bt != PY_TYPE_INT:\n        return py_bytes_concat(a, b)\n"),
    (BYTES, "    if at == PY_TYPE_LIST or at == PY_TYPE_BYTES:\n        return py_bytes_concat(a, b)\n"),
    # Two dicts have no sum.
    ("        if at == PY_TYPE_TUPLE:\n            return py_tuple_concat(a, b)\n",
     "        if at == PY_TYPE_TUPLE:\n            return py_tuple_concat(a, b)\n        if at == PY_TYPE_DICT:\n            return py_list_concat(a, b)\n"),
])
def test_another_order_does_not_check(tmp_path, old, new):
    text = (Path(RUNTIME) / SOURCE).read_text("utf-8")
    where = text.index("def py_obj_add(")
    assert text.count(old, where) >= 1
    (tmp_path / SOURCE).write_text(text[:where] + text[where:].replace(old, new, 1), "utf-8")
    for name in (extract_add_order.CONSTANTS, extract_add_order.EXTENSIONS):
        (tmp_path / name).symlink_to(Path(RUNTIME) / name)
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_add_order.translate(str(tmp_path)))
