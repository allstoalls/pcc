"""One thread takes a field and asks for a method's code as the ordinary way does: the runtime against the proof."""

from __future__ import annotations

from pathlib import Path

import pytest

from pcc.proof import extract_lone_field, lone_field_source
from pcc.proof.session import CheckError, Session
from pcc.proof.ways import RUNTIME, Unsupported

PROOF = Path(lone_field_source.__file__).parent
CLASSES, CREATED = extract_lone_field.FILES
TYPES, SPECIAL = "py_class_builtin_types.py", "py_class_special.py"


def runtime_with(folder, name, function, old, new):
    text = (Path(RUNTIME) / name).read_text("utf-8")
    start = text.index(f"def {function}(")
    end = text.index("\n\n\n", start)
    body = text[start:end]
    assert body.count(old) == 1, body.count(old)
    for other in {CLASSES, CREATED, TYPES, SPECIAL} - {name}:
        (folder / other).symlink_to(Path(RUNTIME) / other)
    (folder / name).write_text(text[:start] + body.replace(old, new) + text[end:], "utf-8")
    return str(folder)


def checked_with(source):
    session = Session()
    session._check_source("<lone_field_source>", "pcc.proof.lone_field_source", source)
    session._check_source(str(PROOF / "lone_field.py"), "pcc.proof.lone_field", (PROOF / "lone_field.py").read_text("utf-8"))


def test_the_translation_is_that_of_the_source():
    assert (PROOF / "lone_field_source.py").read_text("utf-8") == extract_lone_field.translate(), (
        "run python -m pcc.proof.extract_lone_field > pcc/proof/lone_field_source.py and repair the proof"
    )


#: The theorems as they are to be read, so a weaker one fails here.
CLAIMS = '''
from pcc.proof.lone_field import entry_as_before, field_as_before, made_once, only_the_named, right, the_same
from pcc.proof.lone_field_source import Ask, Other, Up, entry, entry_alone, field, field_alone, types_are_made
from pcc.proof.prelude import And, Both, Eq, Refl
from pcc.proof.runtime import Bool


def a_field(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, unlike: Bool, elsewhere: Bool, some_hook: Bool,
    hooked: Bool, small: Bool, some: Bool, counted: Bool,
) -> right(
    field_alone(address, plain, below, beyond, negative, outside, unlike, some_hook, hooked, small, some, counted),
    field(address, plain, below, negative, outside, unlike, elsewhere, some_hook, hooked, small, some, counted),
):
    return field_as_before(address, plain, below, beyond, negative, outside, unlike, elsewhere, some_hook, hooked, small, some, counted)


def another_field(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, negative: Bool, outside: Bool, some_hook: Bool, hooked: Bool, small: Bool, some: Bool,
    counted: Bool,
) -> And[
    Eq[field_alone(address, plain, below, beyond, negative, outside, True, some_hook, hooked, small, some, counted), Both(False, [Ask()])],
    Eq[field(address, plain, below, negative, outside, True, True, some_hook, hooked, small, some, counted), Both(False, [Other()])],
]:
    return only_the_named(address, plain, below, beyond, negative, outside, some_hook, hooked, small, some, counted)


def a_method(
    address: Bool, plain: Bool, below: Bool, beyond: Bool, recorded: Bool, same_code: Bool, free: Bool, dict: Bool, has: Bool, lacks: Bool,
) -> the_same(entry_alone(address, plain, below, beyond, recorded, same_code, free, dict, has, lacks), entry(True, recorded, same_code, free, dict, has, lacks)):
    return entry_as_before(address, plain, below, beyond, recorded, same_code, free, dict, has, lacks)


def a_type() -> Eq[types_are_made(), True]:
    return made_once()


def they_answer() -> And[
    Eq[field_alone(True, True, False, False, False, False, False, False, False, False, True, True), Both(True, [Up()])],
    Eq[entry_alone(True, True, False, False, True, True, True, False, False, True), Both(True, [])],
]:
    return Both(Refl(), Refl())
'''


def test_the_theorems_say_that_both_ways_do_the_same():
    Session()._check_source("<claims>", "claims", CLAIMS)


@pytest.mark.parametrize(("name", "function", "old", "new"), [
    # A value without a reference of its own.
    (CLASSES, "py_instance_get_field_named", " and pcc_gc_retain_alone(int_to_ptr(word)) != 0", ""),
    (CLASSES, "py_instance_get_field_named", "    if idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET) or (", "    if ("),
    # A method that another class borrows would take what that class has there.
    (CLASSES, "py_instance_get_field_named", "FIELD_NAMES_OFFSET), place)) != ptr_to_int(name)", "FIELD_NAMES_OFFSET), place)) == ptr_to_int(name)"),
    (CLASSES, "py_instance_get_field_named", "            ptr_to_int(name) != 0\n            and", "            ptr_to_int(name) == 0\n            and"),
    (CLASSES, "_field_read", " and _other_field(cls, idx, name) != 0:\n        return _field_elsewhere(inst, name)", " and idx < 0:\n        return _field_elsewhere(inst, name)"),
    (CLASSES, "py_instance_get_field_named", "        return int_to_ptr(word)\n    return _field_read(inst, idx, name)", "        return int_to_ptr(word)\n    return _field_read(inst, idx, null())"),
    (CLASSES, "py_instance_get_field", "py_instance_get_field_named(inst, idx, null())", "py_instance_get_field_named(inst, 0, null())"),
    # A descriptor of a class that the program changed answers for the name.
    (CLASSES, "py_instance_get_field_named", " and (_class_store_flags(cls) & _FIELD_MAY_BE_DESCRIPTOR) != 0:\n        return _field_read", " and idx < 0:\n        return _field_read"),
    # A count that another thread can also write.
    (CLASSES, "py_instance_get_field_named", "pcc_gc_retain_alone(int_to_ptr(word)) != 0", "pcc_gc_retain(int_to_ptr(word)) != 0"),
    # The instance's own function of the name comes first.
    (CLASSES, "pcc_class_has_native_entry_alone", "return 1 if found == 0 else 0", "return 1"),
    (CLASSES, "pcc_class_has_native_entry_alone", "    if found > 0:\n        py_decref(load_ptr(value_slot, 0))\n", ""),
    (CLASSES, "pcc_class_has_native_entry_alone", " or ptr_is_null(load_ptr(func, 80)) == 0", ""),
    # A type that is not whole yet, and the type of another tag.
    (TYPES, "_number_type_fill", "    root = _number_type_root(tag)\n", "    root = _number_type_root(tag)\n    pcc_gc_store_root(root, load_ptr(slots, 0))\n"),
    (TYPES, "py_number_type_new", "_special_made(_number_type_root(tag))", "_special_made(_bytes_type_root(tag))"),
    (CREATED, "_special_made", "        py_incref(made)\n", "        pass\n"),
])
def test_another_way_does_not_check(tmp_path, name, function, old, new):
    folder = runtime_with(tmp_path, name, function, old, new)
    with pytest.raises((CheckError, Unsupported)):
        checked_with(extract_lone_field.translate(folder))
