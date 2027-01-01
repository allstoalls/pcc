"""A place of a program that names an attribute answers from its own record as from the table: the runtime and the compiler against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import attr_site_source, extract_attr_site
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(attr_site_source.__file__).parent
FILES = (extract_attr_site.SOURCE, extract_attr_site.CONSTANTS, extract_attr_site.READER, extract_attr_site.MAKER, extract_attr_site.DICTS)
CLASSES = extract_attr_site.SOURCE


def changed(text, function, old, new):
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    return text[:start] + body.replace(old, new) + text[end:]


def runtime_with(folder, name, function, old, new):
    for other in set(FILES) - {name}:
        (folder / other).symlink_to(Path(RUNTIME) / other)
    (folder / name).write_text(changed((Path(RUNTIME) / name).read_text("utf-8"), function, old, new), "utf-8")
    return str(folder)


def compiler_with(folder, name, function, old, new):
    for other in (extract_attr_site.COMPILER, extract_attr_site.NAMES):
        (folder / other).parent.mkdir(parents=True, exist_ok=True)
        text = (Path(extract_attr_site.PACKAGE) / other).read_text("utf-8")
        (folder / other).write_text(changed(text, function, old, new) if other == name else text, "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<attr_site_source>", "pcc.proof.attr_site_source", source)
    session._check_source(str(PROOF / "attr_site.py"), "pcc.proof.attr_site", (PROOF / "attr_site.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "attr_site_source.py").read_text("utf-8") == extract_attr_site.translate(), (
        "run python -m pcc.proof.extract_attr_site > pcc/proof/attr_site_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.attr_load import decided
from pcc.proof.attr_load_source import Absent, Bound, ClassValue, Field, FieldValue, Function, Has, Kind, Lacks, Method, Own, OwnValue, from_record
from pcc.proof.attr_site import (
    At, Call, Change, Found, Kept, Move, Nothing, Record, Zeroes, answer, as_modelled, bound_answers, calls, epoch_of, field_answers, method_answers, of_found, of_table,
    own_answers, property_answers, receiver_follows_callable, run, site_answers, wrapped_answers, wrapped_has_no_receiver,
)
from pcc.proof.attr_site_source import (
    OfClass, OfGetter, OfNobody, Unbound, WithClass, WithInstance, Wrapper,
    a_call_has_its_own_bytes, asks_own, bound_at, descriptor_calls, field_at, method_at, nobody_else_writes, own_at,
    property_at, receiver_after_hit, the_head_has_what_a_lookup_reads, wrapped_at,
)
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool, Fn, Nat


def a_record_of_now(
    said: Fn[Nat, Fn[Nat, Fn[Nat, Bool]]], epoch: Nat, moves: list[Move], true: Eq[of_table(said, At(epoch, Zeroes()), moves), True],
    cls: Nat, found: Found, now: Eq[of_found(said, cls, epoch_of(run(At(epoch, Zeroes()), moves)), found), True],
) -> Eq[of_found(said, cls, epoch_of(run(At(epoch, Zeroes()), moves)), answer(run(At(epoch, Zeroes()), moves), cls, found)), True]:
    return site_answers(said, epoch, moves, true, cls, found, now)


def a_field(known: Bool, kind: Kind, bound: Bool, counted: Bool, own: Own, yes: Eq[decided(field_at(known, kind, bound, counted)), True]) -> Eq[
    field_at(known, kind, bound, counted), from_record(True, True, True, kind, bound, counted, own, False, False, False)
]:
    return field_answers(known, kind, bound, counted, own, yes)


def a_method(known: Bool, kind: Kind, bound: Bool, bare: Bool, counted: Bool, yes: Eq[decided(method_at(known, kind, bare, counted)), True]) -> Eq[
    method_at(known, kind, bare, counted), from_record(True, True, True, kind, bound, counted, Lacks(), True, False, False)
]:
    return method_answers(known, kind, bound, bare, counted, yes)


def a_method_that_is_read(
    known: Bool, kind: Kind, bound: Bool, bare: Bool, made: Bool, yes: Eq[decided(bound_at(known, kind, bare, made)), True],
) -> Eq[bound_at(known, kind, bare, made), from_record(True, True, True, kind, bound, made, Lacks(), False, False, False)]:
    return bound_answers(known, kind, bound, bare, made, yes)


def a_name_of_the_dict(
    known: Bool, kind: Kind, noted: Bool, there: Bool, bound: Bool, counted: Bool, called: Bool, missing: Bool,
    asks: Eq[asks_own(kind) if noted else True, True], yes: Eq[decided(own_at(known, noted, there)), True],
) -> Eq[own_at(known, noted, there), from_record(True, True, True, kind, bound, counted, Has(), called, missing, False)]:
    return own_answers(known, kind, noted, there, bound, counted, called, missing, asks, yes)


def the_current_call(previous: Bool, bound: Bool) -> And[
    Eq[receiver_after_hit(previous, bound, False), bound], Eq[receiver_after_hit(previous, bound, True), False]
]:
    return Both(receiver_follows_callable(previous, bound), wrapped_has_no_receiver(previous, bound))


def a_wrapped_method(
    known: Bool, kind: Kind, bare: Bool, wrapper: Wrapper, function: Bool, yes: Eq[calls(wrapped_at(known, kind, bare, wrapper, function)), True],
) -> And[Eq[wrapped_at(known, kind, bare, wrapper, function), descriptor_calls(wrapper, True)], And[Eq[known, True], Eq[bare, True]]]:
    return wrapped_answers(known, kind, bare, wrapper, function, yes)


def a_property(
    known: Bool, described: Bool, wrapper: Wrapper, function: Bool, takes: Bool,
    yes: Eq[calls(property_at(known, described, wrapper, function, takes)), True],
) -> And[Eq[property_at(known, described, wrapper, function, takes), descriptor_calls(wrapper, True)], And[Eq[known, True], Eq[described, True]]]:
    return property_answers(known, described, wrapper, function, takes, yes)


def they_are_called() -> And[
    And[Eq[wrapped_at(True, ClassValue(False), True, OfClass(), True), WithClass()], Eq[wrapped_at(True, ClassValue(False), True, OfNobody(), True), Unbound()]],
    Eq[property_at(True, True, OfGetter(), True, True), WithInstance()],
]:
    return Both(Both(Refl(), Refl()), Refl())


def the_runtime() -> And[Eq[a_call_has_its_own_bytes(), True], And[Eq[the_head_has_what_a_lookup_reads(), True], Eq[nobody_else_writes(), True]]]:
    return as_modelled()


def they_answer() -> And[
    And[
        And[
            Eq[field_at(True, Field(), True, True), FieldValue()],
            And[Eq[method_at(True, Method(), True, True), Function()], Eq[bound_at(True, Method(), True, True), Bound()]],
        ],
        And[Eq[own_at(True, True, True), OwnValue()], Eq[asks_own(Absent()), True]],
    ],
    And[
        # The place keeps the record of the last class that the table had one for, until a class changes.
        Eq[answer(run(At(1, Zeroes()), [Call(5, Record(7)), Call(6, Nothing())]), 5, Nothing()), Record(7)],
        And[
            Eq[answer(run(At(1, Zeroes()), [Call(5, Record(7)), Call(6, Record(8))]), 5, Nothing()), Nothing()],
            Eq[answer(run(At(1, Zeroes()), [Call(5, Record(7)), Change(2)]), 5, Nothing()), Nothing()],
        ],
    ],
]:
    return Both(Both(Both(Refl(), Both(Refl(), Refl())), Both(Refl(), Refl())), Both(Refl(), Both(Refl(), Refl())))
'''


def test_the_theorems_say_that_a_place_has_a_record_of_now():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize("store", [
    "store_ptr(out_self, 0, null())\n                return value", "store_ptr(out_self, 0, null())\n                if ptr_is_null(load_ptr(receiver", "store_ptr(out_self, 0, o)",
])
@pytest.mark.parametrize("wrong", ["", "other"])
def test_checker_rejects_incorrect_receiver_on_a_cache_hit(tmp_path, store, wrong):
    write, line, rest = store.partition("\n")
    other = "o" if write.endswith("null())") else "null()"
    change = (f"store_ptr(out_self, 0, {other})" if wrong else "") + line + rest
    root = runtime_with(tmp_path, CLASSES, "py_obj_load_method_at", store, change)
    source = extract_attr_site.translate(root)
    with pytest.raises(CheckError):
        checked_with(source)


@pytest.mark.parametrize(("function", "old", "new"), [
    # The record of another class, and one that a change of a class has ended.
    ("_attr_res_at", " and ptr_eq(load_ptr(site, 0), cls) != 0", ""),
    ("_attr_res_at", " and load_i32(site, 8) == _class_attr_cache_epoch()", ""),
    # A record that does not say yet that nothing comes before it.
    ("_attr_res_at", " or (load_i32(entry, 36) & asked) != asked", ""),
    ("_site_knows", "    if ptr_eq(load_ptr(site, 0), load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET)) == 0:\n        return 0\n", ""),
    ("_site_knows", "return 1 if load_i32(site, 8) == _class_attr_cache_epoch() else 0", "return 1"),
    # A word at the same offset of an object that is no instance.
    ("_site_knows", "tag >= PY_TYPE_CEXT_TAG_BASE", "tag < 0"),
    # The record of a method where a field is read, and a value without a reference of its own.
    ("py_obj_getattr_at", "kind == _ATTR_RES_FIELD", "kind != _ATTR_RES_METHOD"),
    ("py_obj_getattr_at", "pcc_gc_retain_alone(field) != 0", "tag != 0"),
    # A read method of an instance that has the name itself, of the class, and of a wrapped function without its class.
    ("py_obj_getattr_at", "            if _nothing_own(o, name, site) != 0:\n                return pcc_bind", "            if ptr_is_null(o) == 0:\n                return pcc_bind"),
    ("py_obj_getattr_at", "pcc_bind_function(load_ptr(site, 16), o, name)", "pcc_bind_function(load_ptr(site, 16), load_ptr(site, 0), name)"),
    ("py_obj_getattr_at", "                if ptr_is_null(load_ptr(receiver, 0)) == 0:\n                    return _classmethod_bind(load_ptr(site, 16), load_ptr(receiver, 0))\n", ""),
    # The instance's own function of the name comes first.
    ("py_obj_load_method_at", "_nothing_own(o, name, site) != 0", "ptr_is_null(o) == 0"),
    ("py_obj_method_has_native_entry_at", "\n                and _nothing_own(o, name, site) != 0", ""),
    # A dict that has the name, and another name's hash.
    ("_nothing_own", "    return pcc_dict_lacks_name(own, name, load_i32(site, 32), load_i64(site, 24))", "    return 1"),
    ("_nothing_own", "load_i64(site, 24)", "load_i64(site, 16)"),
    ("py_obj_method_has_native_entry_at", " and ptr_is_null(load_ptr(method, 80)) != 0", ""),
    # An entry that no place noted, one with a key that another str can have the address of,
    # one of another dict, and an object with a dict that is no dict.
    ("py_obj_getattr_at", "elif load_i32(site, 36) >= 64:", "elif load_i32(site, 36) >= 8:"),
    ("_own_value_at_place", "load_ptr(site, _SITE_OWN_KEY)", "load_ptr(site, 24)"),
    ("_own_value_at_place", "_instance_dict_of(o, load_ptr(site, 0))", "load_ptr(o, 24)"),
    ("_own_value_at_place", " or load_i32(own, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT", ""),
    ("py_obj_load_method_at", "elif load_i32(site, 36) >= 64:", "elif load_i32(site, 36) >= 8:"),
    ("_attr_res_note_asked", "    if pcc_gc_counts_alone() == 0:\n        return\n", "    _own_place_note(cls, name, cls)\n"),
    # A dict has the fields of the instance.
    ("py_obj_setattr_at", "ptr_is_null(_instance_dict_of(o, load_ptr(site, 0))) != 0\n                and ", ""),
    # What the record of a data descriptor has is no number of a field.
    ("py_obj_setattr_at", "load_i32(site, 12) != _ATTR_RES_FIELD", "load_i32(site, 12) == _ATTR_RES_METHOD"),
    # The value that a class has under the name is not always a property, and a getter need not be a function.
    ("_property_function_at", "    if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_PROPERTY:\n        return null()\n", ""),
    ("_property_function_at", "\n            or load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC", ""),
    ("py_obj_getattr_at", "kind == _ATTR_RES_DATA_DESCRIPTOR", "kind == _ATTR_RES_ABSENT"),
    # A classmethod of a class whose instance has the name, one that is none, and one that gets the instance.
    ("pcc_class_wrapped_method_alone", " or _nothing_own(o, name, site) == 0", ""),
    ("pcc_class_wrapped_method_alone", "load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET)", "o"),
    ("_wrapped_function_at", " or load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) != wrapper", ""),
])
def test_another_runtime_does_not_check(tmp_path, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_attr_site.translate(runtime_with(tmp_path, CLASSES, function, old, new)))


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # Two calls with the same bytes, a name that is not always the same, and bytes for another entry.
    (extract_attr_site.COMPILER, "new_call_site", "module._call_sites = index + 1", "module._call_sites = index"),
    (extract_attr_site.COMPILER, "_irbuilder_call_from_args_list", " and _is_constant_operand(args_list[1])", ""),
])
def test_another_compiler_does_not_check(tmp_path, name, function, old, new):
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_attr_site.translate(package=compiler_with(tmp_path, name, function, old, new)))


@pytest.mark.parametrize(("old", "new"), [
    ("if _dict_probe_fast0(d, text, 3, h, insert_slot, length) != -1:", "if _dict_probe_fast0(d, text, 3, h, insert_slot, length) >= 0:"),
    ("return 1 if load_i64(insert_slot, 0) >= 0 else 0", "return 1"),
    ("    if not _ptr_is_dict(d):\n        return 0\n", ""),
])
def test_a_lookup_that_cannot_tell_does_not_say_that_the_name_is_missing(tmp_path, old, new):
    with pytest.raises(Unsupported):
        extract_attr_site.translate(runtime_with(tmp_path, extract_attr_site.DICTS, "pcc_dict_lacks_name", old, new))
