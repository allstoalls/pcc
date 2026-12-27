"""The lookup of an attribute from the record of its class: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import attr_load_source, extract_attr_load
from pcc.proof.session import CheckError, Session

SOURCE = Path(extract_attr_load.RUNTIME) / extract_attr_load.SOURCE
PROOF = Path(attr_load_source.__file__).parent


def runtime_with(folder, function, old, new):
    text = SOURCE.read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    (folder / SOURCE.name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "attr_load_source.py").read_text("utf-8") == extract_attr_load.translate(), (
        "run python -m pcc.proof.extract_attr_load > pcc/proof/attr_load_source.py and repair the proof"
    )


#: The theorems as they are to be read. Each states its claim again, so a weaker theorem fails here.
CLAIMS = '''
from pcc.proof.attr_load import begins, decided, finds_the_name, no_zero, same_answer, whole
from pcc.proof.attr_load_source import (
    Absent, Field, FieldValue, Function, Has, Kind, Lacks, Method, Own, OwnValue, SomethingElse, from_record,
)
from pcc.proof.lists import append, same
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Nat, Pi


def answers(
    ready: Bool, found: Bool, asked: Bool, member: Bool, exception: Bool, hook: Bool,
    kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool,
    nothing: Pi[Eq[asked, True], lambda _: And[Eq[member, False], And[Eq[exception, False], Eq[hook, False]]]],
    yes: Eq[decided(from_record(ready, found, asked, kind, bound, counted, own, called)), True],
) -> Eq[from_record(ready, found, asked, kind, bound, counted, own, called), whole(member, exception, hook, kind, bound, own, called)]:
    return same_answer(ready, found, asked, member, exception, hook, kind, bound, counted, own, called, nothing, yes)


def names(record: list[Nat], name: list[Nat], beyond: list[Nat], a: Eq[no_zero(record), True], b: Eq[no_zero(name), True]) -> Eq[
    begins(append(record, [0]), append(append(name, [0]), beyond)), same(record, name)
]:
    return finds_the_name(record, name, beyond, a, b)


def python_order(kind: Kind, own: Own) -> And[
    And[Eq[whole(False, False, False, Field(), True, own, False), FieldValue()], Eq[whole(True, False, False, kind, True, own, False), SomethingElse()]],
    And[Eq[whole(False, False, False, Method(), True, Has(), True), OwnValue()], Eq[whole(False, False, False, Method(), True, Lacks(), True), Function()]],
]:
    return Both(Both(Refl(), Refl()), Both(Refl(), Refl()))


def it_answers() -> And[
    Eq[from_record(True, True, True, Field(), True, True, Lacks(), False), FieldValue()],
    And[Eq[from_record(True, True, True, Method(), False, True, Lacks(), True), Function()], Eq[from_record(True, True, True, Absent(), False, True, Has(), False), OwnValue()]],
]:
    return Both(Refl(), Both(Refl(), Refl()))
'''


def test_the_theorems_say_that_both_lookups_agree():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize("function, old, new", [
    ("_attr_res_slot", "slot * _ATTR_RES_ENTRY_SIZE", "slot * 64"),
    ("_attr_load_alone", " or (load_i32(entry, 76) & 1) == 0", ""),
    ("_attr_load_alone", "if found != 0 or kind", "if kind"),
    ("_attr_load_alone", "pcc_gc_counts_alone() == 0 or ", ""),
    ("_attr_res_find_any", "    if load_i32(entry, 8) != _class_attr_cache_epoch():\n        return null()\n", ""),
    ("_attr_res_find_any", "if length - offset < 8:", "if length - offset < 9:"),
])
def test_another_lookup_is_refused(tmp_path, function, old, new):
    with pytest.raises(extract_attr_load.Unsupported, match=function):
        extract_attr_load.translate(runtime_with(tmp_path, function, old, new))


@pytest.mark.parametrize("function, old, new, fact", [
    ("_attr_res_store", "    store_i32(entry, 76, 0)\n", "", "new_records_are_not_asked"),
    ("_attr_res_store", "1099511628211", "1", "new_records_are_not_asked"),
    ("_attr_res_store", "    store_i32(entry, 12, kind)",
     "    store_i32(entry, 12, kind)\n    cell = entry\n    store_i32(cell, 76, 1)", "new_records_are_not_asked"),
    ("_attr_res_store", "    store_i32(entry, 12, kind)",
     "    pcc_thread_safepoint()\n    store_i32(entry, 12, kind)", "new_records_are_not_asked"),
    ("_instance_getattr_uncached", "    probe_epoch: int",
     "    cell = _attr_res_find_any(cls, name)\n    store_i32(cell, 76, 1)\n    probe_epoch: int", "asked_is_noted_last"),
    ("py_instance_getattr", "    if not _ptr_is_instance(inst):",
     "    return null()\n    if not _ptr_is_instance(inst):", "asked_is_noted_last"),
    ("py_instance_getattr", "    if _instance_exc_member(cls, name) != 0:\n        return py_exc_state_attr(inst, name)\n", "", "asked_is_noted_last"),
    ("_instance_getattr_uncached", "    probe_epoch: int", "    entry = _attr_res_find_any(cls, name)\n    store_i32(entry, 76, 1)\n    probe_epoch: int", "asked_is_noted_last"),
    # A lookup that ran code which changed the class would speak for the class as it is now.
    ("_instance_getattr_uncached", "_attr_res_note_asked(cls, name, probe_epoch)", "_attr_res_note_asked(cls, name, _class_attr_cache_epoch())", "asked_is_noted_last"),
    ("_attr_res_note_asked", " and load_i32(entry, 8) == epoch", "", "asked_is_noted_last"),
    ("pcc_class_attr_res_note_store", "| 2)", "| 3)", "asked_is_noted_last"),
    ("_instance_getattr_default_body", "            return _instance_dict_attr(inst, cls, name)\n", "            return null()\n", "full_lookup_as_modelled"),
])
def test_a_runtime_that_breaks_the_rules_is_not_modelled(tmp_path, function, old, new, fact):
    text = extract_attr_load.translate(runtime_with(tmp_path, function, old, new))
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
    with pytest.raises(extract_attr_load.Unsupported, match="record layout"):
        extract_attr_load.translate(tmp_path)


def test_a_wrong_model_has_no_proof():
    text = (PROOF / "attr_load.py").read_text("utf-8")
    right = "return FieldValue() if bound else SomethingElse()"
    assert text.count(right) == 1
    with pytest.raises(CheckError):
        Session()._check_source("<wrong>", "wrong", text.replace(right, "return SomethingElse()"))
