"""A dict's value read from a noted entry is the one that a lookup finds: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import dict_place_source, extract_dict_place
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(dict_place_source.__file__).parent
DICTS, MODULES = extract_dict_place.FILES


def runtime_with(folder, name, old, new):
    text = (Path(RUNTIME) / name).read_text("utf-8")
    assert text.count(old) == 1, text.count(old)
    for other in extract_dict_place.FILES:
        if other != name:
            (folder / other).symlink_to(Path(RUNTIME) / other)
    (folder / name).write_text(text.replace(old, new), "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<dict_place_source>", "pcc.proof.dict_place_source", source)
    session._check_source(str(PROOF / "dict_place.py"), "pcc.proof.dict_place", (PROOF / "dict_place.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "dict_place_source.py").read_text("utf-8") == extract_dict_place.translate(), (
        "run python -m pcc.proof.extract_dict_place > pcc/proof/dict_place_source.py and repair the proof"
    )


#: The theorem as it is to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.dict_place import Different, looked_up, noted_as_found
from pcc.proof.dict_place_source import Entry, at_place
from pcc.proof.prelude import Eq
from pcc.proof.runtime import Fn, Nat


def the_same(entries: list[Entry], text: Fn[Nat, Nat], key: Nat, place: Nat, good: Different(entries, text), got: Eq[
    at_place(entries, key, place) == 0, False
]) -> Eq[at_place(entries, key, place), looked_up(entries, text, text(key))]:
    return noted_as_found(entries, text, key, place, good, got)
'''


def test_the_theorem_says_that_a_lookup_finds_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


def test_the_theorem_rejects_an_unchecked_value():
    projected = extract_dict_place.translate()
    unchecked = projected.replace("entry.value if entry.key == key else 0", "entry.value")
    assert projected != unchecked
    with pytest.raises(CheckError):
        checked_with(unchecked)


KEY = "    if ptr_eq(load_ptr(entry, DICTENTRY_KEY_OFFSET), key) == 0:\n        return null()\n"
VALUE = "    value = load_ptr(entry, DICTENTRY_VALUE_OFFSET)\n"
RETAIN = ("    if ptr_is_null(value) != 0 or (is_tagged_int(value) == 0 and pcc_gc_retain_alone(value) == 0):\n"
          "        return null()\n")
RETURN = "    return value\n"


@pytest.mark.parametrize(("name", "old", "new"), [
    # The entry has another key since the table was rebuilt.
    (DICTS, KEY + VALUE + RETAIN, VALUE + RETAIN),
    (DICTS, KEY + VALUE + RETAIN, VALUE + KEY + RETAIN),
    (DICTS, KEY + VALUE + RETAIN, VALUE + RETAIN + KEY),
    (DICTS, KEY + VALUE + RETAIN + RETURN, VALUE + RETAIN + RETURN + KEY),
    (DICTS, "    DICTENTRY_KEY_OFFSET,\n", "    DICTENTRY_HASH_OFFSET as DICTENTRY_KEY_OFFSET,\n"),
    (DICTS, 'extern("pcc_gc_retain_alone",', 'extern("py_decref",'),
    # A place past the last entry.
    (DICTS, "    if place < 0 or place >= load_i64(d, PYDICTOBJECT_ENTRIES_USED_OFFSET):", "    if place < 0:"),
    # A second thread can change the table.
    (MODULES, "    if pcc_gc_counts_alone() != 0:\n        place: int", "    if True:\n        place: int"),
    (MODULES, "        if pcc_gc_counts_alone() != 0 and not ptr_is_null(value):\n            place", "        if not ptr_is_null(value):\n            place"),
    (MODULES, "_SITE_PLACE = 2", "_SITE_PLACE = 1"),
    (MODULES, "_SITE_ATTRS = 0", "_SITE_ATTRS = False"),
    (MODULES, "_SITE_KEY = 1", "_SITE_KEY = 1\n_SITE_KEY = 2"),
    (MODULES, "_SITE_PLACE = 2", "_SITE_PLACE = 2\ndef reset():\n    global _SITE_PLACE\n    _SITE_PLACE = 0"),
    (MODULES, "store_ptr(site, _SITE_KEY", "store_ptr(site, _SITE_PLACE"),
    (MODULES, "load_ptr(site, _SITE_KEY * C_POINTER_SIZE), place - 1", "load_ptr(site, _SITE_PLACE * C_POINTER_SIZE), place - 1"),
    (MODULES, 'extern("pcc_gc_counts_alone",', 'extern("py_err_occurred",'),
    (MODULES, "def py_module_attr_get_site_indexed(site, module_name, attr_name):",
     "def py_module_attr_get_site_indexed(site, attr_name, module_name):"),
])
def test_another_way_does_not_check(tmp_path, name, old, new):
    folder = runtime_with(tmp_path, name, old, new)
    with pytest.raises(Unsupported):
        extract_dict_place.translate(folder)
