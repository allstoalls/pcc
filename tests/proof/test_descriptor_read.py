"""Reading a property or a field of a namedtuple at a place that knows it: the theorems, and the runtime against them."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import descriptor_read_source, extract_descriptor_read
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(descriptor_read_source.__file__).parent
FILES = (extract_descriptor_read.CLASSES, extract_descriptor_read.READER, extract_descriptor_read.TUPLES)

CLAIMS = '''
from pcc.proof.descriptor_read import answered, as_modelled, left_to_get, no_error_lost, only_stores, same_item, same_read
from pcc.proof.descriptor_read_source import Again, Get, Whole, at_place, getters_as_modelled, item_alone, item_read, ordinary
from pcc.proof.prelude import And, Both, Eq
from pcc.proof.runtime import Bool


def a_property(gave: Bool, hooked: Bool) -> Eq[at_place(False, False, True, gave, hooked), ordinary(True, gave, hooked)]:
    return same_read(gave, hooked)


def a_getter_without_its_item(answers: Bool, gave: Bool, hooked: Bool) -> Eq[
    at_place(True, False, answers, gave, hooked), at_place(False, False, answers, gave, hooked)
]:
    return left_to_get(answers, gave, hooked)


def without_get(hooked: Bool) -> And[
    Eq[at_place(False, False, False, False, hooked), Both(True, [Get(), Again()])], Eq[ordinary(False, False, hooked), Both(True, [Get(), Whole()])],
]:
    return only_stores(hooked)


def an_item(holds: Bool, small: Bool, negative: Bool, past: Bool, plain: Bool, counted: Bool,
            yes: Eq[answered(holds, small, negative, past, plain, counted), True]) -> Eq[
    item_alone(holds, small, negative, past, plain, counted), item_read(past)
]:
    return same_item(holds, small, negative, past, plain, counted, yes)


def an_error(holds: Bool, small: Bool, negative: Bool, plain: Bool, counted: Bool) -> Eq[item_alone(holds, small, negative, True, plain, counted), Both(False, [])]:
    return no_error_lost(holds, small, negative, plain, counted)


def the_library() -> Eq[getters_as_modelled(), True]:
    return as_modelled()
'''


def checked_with(source):
    session = Session()
    session._check_source("<descriptor_read_source>", "pcc.proof.descriptor_read_source", source)
    session._check_source(str(PROOF / "descriptor_read.py"), "pcc.proof.descriptor_read", (PROOF / "descriptor_read.py").read_text("utf-8"))


def test_the_theorems():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "descriptor_read_source.py").read_text("utf-8") == extract_descriptor_read.translate(), (
        "run python -m pcc.proof.extract_descriptor_read > pcc/proof/descriptor_read_source.py and repair the proof"
    )


@pytest.mark.parametrize("name, old, new", [
    # The class's __getattr__ is not asked.
    ("py_class.py", "    result = _descriptor_read_failed(o, cls, name, null(), null())\n", "    result = null()\n"),
    # The AttributeError has no name and no object.
    ("py_class.py", "    if ptr_is_null(result) != 0:\n        pcc_attribute_error_context(o, name)\n    return result\n", "    return result\n"),
    # An error of __get__ is lost in a second lookup.
    ("py_class.py", "    if py_err_occurred() == 0:\n        # It only answers for stores: the lookup goes on without it.\n", "    if py_err_occurred() != 0:\n"),
    # A number past the end reads what follows the tuple.
    ("py_class.py", "    if index < 0 or index >= load_i64(items, PYTUPLEOBJECT_LEN_OFFSET):\n        return null()\n    item =", "    if index < 0:\n        return null()\n    item ="),
    # The item has no new owner.
    ("py_class.py", "    return item if is_tagged_int(item) != 0 or pcc_gc_retain_alone(item) != 0 else null()\n", "    return item\n"),
    # Any instance is taken for the getter of a field.
    ("py_class.py", "    return ptr_eq(load_ptr(descriptor, PYINSTANCEOBJECT_CLS_OFFSET), global_load_ptr(\"pcc_tuple_getter_class\"))\n", "    return 1\n"),
])
def test_another_way_does_not_check(tmp_path, name, old, new):
    for other in FILES:
        text = (Path(RUNTIME) / other).read_text("utf-8")
        if other == name:
            assert text.count(old) == 1
            text = text.replace(old, new)
        (tmp_path / other).write_text(text, "utf-8")
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_descriptor_read.translate(str(tmp_path)))


def test_another_getter_does_not_check(tmp_path):
    library = Path(extract_descriptor_read.LIBRARY) / extract_descriptor_read.GETTER
    text = library.read_text("utf-8")
    assert text.count("return _tuple_field(instance, self._index)") == 1
    (tmp_path / extract_descriptor_read.GETTER).write_text(text.replace("_tuple_field(instance, self._index)", "instance[self._index]"), "utf-8")
    with pytest.raises(CheckError):
        checked_with(extract_descriptor_read.translate(library=str(tmp_path)))
