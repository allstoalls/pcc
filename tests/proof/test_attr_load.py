"""The lookup of an attribute from the record of its class: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import attr_load_source, extract_attr_load
from pcc.proof.session import CheckError, Session

SOURCE = Path(extract_attr_load.RUNTIME) / extract_attr_load.SOURCE
PROOF = Path(attr_load_source.__file__).parent


def linked(folder, *names):
    for name in names:
        (folder / name).symlink_to(SOURCE.parent / name)


def runtime_with(folder, function, old, new, name=SOURCE.name):
    text = (SOURCE.parent / name).read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    linked(folder, *{SOURCE.name, extract_attr_load.READER, extract_attr_load.CONSTANTS} - {name})
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "attr_load_source.py").read_text("utf-8") == extract_attr_load.translate(), (
        "run python -m pcc.proof.extract_attr_load > pcc/proof/attr_load_source.py and repair the proof"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.attr_load import begins, class_whole, decided, finds_the_name, no_zero, same_answer, same_class_answer, same_value_answer, value_whole, whole
from pcc.proof.attr_load_source import (
    Absent, Bound, ClassValue, Default, Field, FieldValue, Function, Has, Kind, Lacks, Method, ModuleAbsent, NoDict, Own, OwnValue, SomethingElse, ValueOfClass,
    from_class_record, from_record, from_value_record,
)
from pcc.proof.lists import append, same
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, Pi


def answers(
    ready: Bool, found: Bool, asked: Bool, member: Bool, exception: Bool, hook: Bool,
    kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, missing: Bool, default: Bool, behind: Bool, special: Bool,
    nothing: Pi[Eq[asked, True], lambda _: And[Eq[member, False], And[Eq[exception, False], Eq[hook, False]]]],
    clear: Pi[Eq[missing, True], lambda _: Eq[behind, False]], quiet: Pi[Eq[missing, True], lambda _: Eq[special, False]],
    yes: Eq[decided(from_record(ready, found, asked, kind, bound, counted, own, called, missing, default)), True],
) -> Eq[
    from_record(ready, found, asked, kind, bound, counted, own, called, missing, default),
    whole(member, exception, hook, kind, bound, own, called, behind, special, default),
]:
    return same_answer(
        ready, found, asked, member, exception, hook, kind, bound, counted, own, called, missing, default, behind, special, nothing, clear, quiet, yes
    )


def class_answers(
    ready: Bool, found: Bool, absent: Bool, asked: Bool, missing: Bool, counted: Bool, default: Bool, typed: Bool, unbound: Bool, special: Bool,
    nothing: Pi[Eq[asked, True], lambda _: And[Eq[typed, False], Eq[unbound, False]]],
    quiet: Pi[Eq[missing, True], lambda _: And[And[Eq[typed, False], Eq[unbound, False]], Eq[special, False]]],
    yes: Eq[decided(from_class_record(ready, found, absent, asked, missing, counted, default)), True],
) -> Eq[from_class_record(ready, found, absent, asked, missing, counted, default), class_whole(typed, unbound, absent, special, default)]:
    return same_class_answer(ready, found, absent, asked, missing, counted, default, typed, unbound, special, nothing, quiet, yes)


def value_answers(
    ready: Bool, missing: Bool, default: Bool, member: Bool, special: Bool,
    quiet: Pi[Eq[missing, True], lambda _: And[Eq[member, False], Eq[special, False]]],
    yes: Eq[decided(from_value_record(ready, missing, default)), True],
) -> Eq[from_value_record(ready, missing, default), value_whole(member, special, default)]:
    return same_value_answer(ready, missing, default, member, special, quiet, yes)


def value_order() -> And[
    And[Eq[value_whole(True, False, True), SomethingElse()], Eq[value_whole(False, False, True), Default()]],
    Eq[from_value_record(True, True, True), Default()],
]:
    return Both(Both(Refl(), Refl()), Refl())


def names(record: list[Nat], name: list[Nat], beyond: list[Nat], a: Eq[no_zero(record), True], b: Eq[no_zero(name), True]) -> Eq[
    begins(append(record, [0]), append(append(name, [0]), beyond)), same(record, name)
]:
    return finds_the_name(record, name, beyond, a, b)


def python_order(kind: Kind, own: Own, absent: Bool) -> And[
    And[
        Eq[whole(False, False, False, Field(), True, own, False, False, False, False), FieldValue()],
        Eq[whole(True, False, False, kind, True, own, False, False, False, True), SomethingElse()],
    ],
    And[
        And[
            Eq[whole(False, False, False, Method(), True, Has(), True, False, False, False), OwnValue()],
            And[
                Eq[whole(False, False, False, Method(), True, Lacks(), True, False, False, False), Function()],
                Eq[whole(False, False, False, Method(), True, Lacks(), False, False, False, False), Bound()],
            ],
        ],
        And[
            Eq[whole(False, False, False, Absent(), True, Lacks(), False, False, False, True), Default()],
            Eq[class_whole(True, False, absent, False, True), SomethingElse()],
        ],
    ],
]:
    return Both(Both(Refl(), Refl()), Both(Both(Refl(), Both(Refl(), Refl())), Both(Refl(), Refl())))


def empty_field() -> And[
    And[
        Eq[whole(False, False, False, Field(), False, NoDict(), False, True, False, True), SomethingElse()],
        Eq[whole(False, False, False, Field(), False, Has(), False, True, False, True), OwnValue()],
    ],
    And[
        Eq[whole(False, False, False, Field(), False, NoDict(), False, False, False, True), Default()],
        And[
            Eq[from_record(True, True, True, Field(), False, False, NoDict(), False, True, True), Default()],
            Eq[from_record(True, True, True, Field(), False, False, Lacks(), False, True, True), Default()],
        ],
    ],
]:
    return Both(Both(Refl(), Refl()), Both(Refl(), Both(Refl(), Refl())))


def it_answers() -> And[
    And[
        Eq[from_record(True, True, True, Field(), True, True, Lacks(), False, False, False), FieldValue()],
        And[
            Eq[from_record(True, True, True, Method(), False, True, Lacks(), True, False, False), Function()],
            Eq[from_record(True, True, True, Method(), False, True, Lacks(), False, False, False), Bound()],
        ],
    ],
    And[
        And[
            Eq[from_record(True, True, True, ModuleAbsent(), False, True, Has(), False, False, False), OwnValue()],
            Eq[from_record(True, True, True, ClassValue(True), False, True, Lacks(), False, False, False), ValueOfClass()],
        ],
        And[
            Eq[from_record(True, True, True, Absent(), False, True, Lacks(), False, True, True), Default()],
            And[
                Eq[from_class_record(True, True, False, True, False, True, False), ValueOfClass()],
                Eq[from_class_record(True, True, True, False, True, False, True), Default()],
            ],
        ],
    ],
]:
    return Both(Both(Refl(), Both(Refl(), Refl())), Both(Both(Refl(), Refl()), Both(Refl(), Both(Refl(), Refl()))))
'''


def test_the_theorems_say_that_both_lookups_agree():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize("function, old, new", [
    ("_attr_res_slot", "slot * _ATTR_RES_ENTRY_SIZE", "slot * 64"),
    ("_attr_load_at", "name, site, 1)", "name, site, 0)"),
    ("_attr_load_at", " or (load_i32(entry, 36) & 4) == 0 or ptr_is_null(fallback) != 0\n                or", " or ptr_is_null(fallback) != 0\n                or"),
    ("_attr_load_at", "\n                or _nothing_own(inst, name, entry) == 0):", "):"),
    ("_nothing_own", "return pcc_dict_lacks_name(own, name, load_i32(site, 32), load_i64(site, 24))", "return 1"),
    ("_attr_load_at", "        if found != 0:\n            return null()\n", ""),
    # A value of the program's own class can have a __get__.
    ("_attr_load_at", "load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) <= PY_TYPE_SET and ", ""),
    # The function itself where the program reads a method, and one of another object.
    ("_attr_load_at", "bound = pcc_bind_function(value, inst, name)", "bound = value"),
    ("_attr_load_at", "pcc_bind_function(value, inst, name)", "pcc_bind_function(value, cls, name)"),
    ("_attr_load_at", "            py_clear_exception()\n", "            return null()\n"),
    ("_value_miss_alone", "name, null(), 4)", "name, null(), 0)"),
    # A set and a frozenset, whose names differ, have one tag.
    ("_value_key", "tag <= PY_TYPE_STR", "tag <= PY_TYPE_SET"),
    ("_class_read_alone", "(asked & 1) == 0 or ", ""),
    ("_class_read_alone", "(asked & 4) == 0 or ", ""),
    ("_attr_load_at", "pcc_gc_counts_alone() == 0 or ", ""),
    ("_attr_res_find_any", "    if load_i32(entry, 8) != _class_attr_cache_epoch():\n        return null()\n", ""),
    ("_attr_res_find_any", "if length - offset < 8:", "if length - offset < 9:"),
])
def test_another_lookup_is_refused(tmp_path, function, old, new):
    with pytest.raises(extract_attr_load.Unsupported, match=function):
        extract_attr_load.translate(runtime_with(tmp_path, function, old, new))


@pytest.mark.parametrize("function, old, new, fact", [
    ("_attr_res_store", "    store_i32(entry, 36, 0)\n", "", "new_records_are_not_asked"),
    ("_attr_res_store", "1099511628211", "1", "new_records_are_not_asked"),
    ("_attr_res_store", "    store_i32(entry, 12, kind)",
     "    store_i32(entry, 12, kind)\n    cell = entry\n    store_i32(cell, 36, 1)", "new_records_are_not_asked"),
    ("_attr_res_store", "    store_i32(entry, 12, kind)",
     "    pcc_thread_safepoint()\n    store_i32(entry, 12, kind)", "new_records_are_not_asked"),
    ("_instance_getattr_uncached", "    probe_epoch: int",
     "    cell = _attr_res_find_any(cls, name)\n    store_i32(cell, 36, 1)\n    probe_epoch: int", "asked_is_noted_last"),
    ("py_instance_getattr", "    if not _ptr_is_instance(inst):",
     "    return null()\n    if not _ptr_is_instance(inst):", "asked_is_noted_last"),
    ("py_instance_getattr", "    if _instance_exc_member(cls, name) != 0:\n        return py_exc_state_attr(inst, name)\n", "", "asked_is_noted_last"),
    ("_instance_getattr_uncached", "    probe_epoch: int", "    entry = _attr_res_find_any(cls, name)\n    store_i32(entry, 36, 1)\n    probe_epoch: int", "asked_is_noted_last"),
    # A lookup that ran code which changed the class would speak for the class as it is now.
    ("_instance_getattr_uncached", "_attr_res_note_asked(cls, name, probe_epoch)", "_attr_res_note_asked(cls, name, _class_attr_cache_epoch())", "asked_is_noted_last"),
    ("_attr_res_note_asked", " and load_i32(entry, 8) == epoch", "", "asked_is_noted_last"),
    ("pcc_class_attr_res_note_store", "| 2)", "| 3)", "asked_is_noted_last"),
    ("pcc_class_attr_res_note_missing", "store_i32(missed, 36, 4)", "store_i32(missed, 36, 5)", "asked_is_noted_last"),
    ("_no_getattribute_store", "    table = global_load_ptr(", "    key = _value_key(cls)\n    table = global_load_ptr(", "value_misses_as_modelled"),
    ("_nothing_behind_field", "ptr_is_null(_class_lookup_in_mro(cls, name)) == 0", "0 != 0", "asked_is_noted_last"),
    ("_nothing_behind_field", "(load_i8(name, 0) == 95 and load_i8(name, 1) == 95)", "0 != 0", "asked_is_noted_last"),
    ("_instance_getattr_default_body", "        first_ref = py_weakref_first(inst)\n", "        first_ref = py_other_member(inst)\n", "asked_is_noted_last"),
    ("_instance_getattr_default_body", "            return _instance_dict_attr(inst, cls, name)\n", "            return null()\n", "full_lookup_as_modelled"),
])
def test_a_runtime_that_breaks_the_rules_is_not_modelled(tmp_path, function, old, new, fact):
    refuted(runtime_with(tmp_path, function, old, new), fact)


@pytest.mark.parametrize("name, function, old, new", [
    # The instances' record of the same name says something else.
    (SOURCE.name, "py_class_getattr", "ptr_add(cls, _CLASS_OBJECT_KEY), name, _ATTR_RES_CLASS_READ", "cls, name, _ATTR_RES_CLASS_READ"),
    # A bound classmethod is made for each read, and nothing holds it.
    (SOURCE.name, "_class_getattr_found", "            py_decref(value)\n            return bound\n",
     "            py_decref(value)\n            store_i64(held, 0, 1)\n            return bound\n"),
    # So is what object gives for __new__.
    (SOURCE.name, "_class_getattr_found", "    kept: int = 0\n", "    kept: int = 1\n"),
    # The epoch of a class that changed meanwhile.
    (SOURCE.name, "py_class_getattr", "ptr_to_int(found), epoch)", "ptr_to_int(found), _class_attr_cache_epoch())"),
    # The type of a builtin object has the name after all.
    (extract_attr_load.READER, "_getattr_missing", "    if py_err_occurred() == 0:\n        special",
     "    pcc_class_attr_res_note_missing(o, name)\n    if py_err_occurred() == 0:\n        special"),
    (extract_attr_load.READER, "_py_obj_getattr_impl", "        result = py_class_getattr(o, name)\n        if ptr_is_null(result) == 0:\n            pcc_class",
     "        pcc_class_attr_res_note_class_read(o, name)\n        result = py_class_getattr(o, name)\n        if ptr_is_null(result) == 0:\n            pcc_class"),
])
def test_a_class_read_that_says_too_much_is_not_modelled(tmp_path, name, function, old, new):
    refuted(runtime_with(tmp_path, function, old, new, name), "class_reads_as_modelled")


def refuted(folder, fact):
    text = extract_attr_load.translate(folder)
    body = text.split(f"def {fact}() -> Bool:")[1].split("def ")[0]
    assert body.rstrip().endswith("return False")
    with pytest.raises(CheckError):
        check_lookup(text)


def check_lookup(source):
    session = Session()
    session.check_source("observed", source)
    proof = (PROOF / "attr_load.py").read_text("utf-8")
    session.check_source("lookup", proof.replace("from pcc.proof.attr_load_source import", "from observed import"))


def test_the_unmodified_lookup_passes_the_same_check():
    check_lookup(extract_attr_load.translate())


def test_a_shorter_record_cannot_hold_the_checked_flag(tmp_path):
    text = SOURCE.read_text("utf-8")
    (tmp_path / SOURCE.name).write_text(text.replace("_ATTR_RES_ENTRY_SIZE = 80", "_ATTR_RES_ENTRY_SIZE = 64"))
    linked(tmp_path, extract_attr_load.READER, extract_attr_load.CONSTANTS)
    with pytest.raises(extract_attr_load.Unsupported, match="record layout"):
        extract_attr_load.translate(tmp_path)


def test_a_wrong_model_has_no_proof():
    text = (PROOF / "attr_load.py").read_text("utf-8")
    for right, wrong in (
        ("return FieldValue() if bound else of_own_whole(own, SomethingElse() if behind else of_miss(special, default))", "return SomethingElse()"),
        ("SomethingElse() if behind else of_miss(special, default)", "of_miss(True, default)"),
    ):
        assert text.count(right) >= 1
        with pytest.raises(CheckError):
            Session()._check_source("<wrong>", "wrong", text.replace(right, wrong, 1))
