"""Read how a process with one thread takes a field of an instance and asks for the code of its method.

``python -m pcc.proof.extract_lone_field`` reads ``_field_alone`` and
``pcc_class_has_native_entry_alone`` of ``py_class.py`` with the two functions
that ask them first, and prints ``pcc/proof/lone_field_source.py``. It checks
also that the four makers of a builtin type give the type that their lock
guards. A test repeats this. ``ways.py`` goes through the functions; the tables
below belong to what is trusted.

Known here: the process has one thread, the collector has no read barrier, an
object that is no NULL and no immediate has a header, and an instance has a class.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, events, functions_of, statements, without, written

FILES = ("py_class.py", "py_class_create.py")
CLASS = "cls = load_ptr({0}, PYINSTANCEOBJECT_CLS_OFFSET)"
CLASS_READ = "cls = pcc_gc_load_ptr({0}, ptr_add({0}, PYINSTANCEOBJECT_CLS_OFFSET))"
TAG = "tag: int = load_i32({0}, PYOBJECTHEADER_TYPE_TAG_OFFSET)"
SORT = {"tag != PY_TYPE_INSTANCE": "(not plain)", "tag < PY_TYPE_USER_CLASS_START": "below"}
BEYOND = {"tag >= PY_TYPE_CEXT_TAG_BASE": "beyond"}
#: Whether the class has another address there for a name than the method that
#: asks. The short way needs no more: another field has another address.
UNLIKE = (
    "ptr_to_int(name) != 0 and ptr_to_int(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), place)) != ptr_to_int(name)"
)
#: Whether the slot has another field than the one that was named.
ELSEWHERE = (
    "ptr_is_null(name) == 0 and ptr_eq(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE), name) == 0 and "
    "(_other_field(cls, idx, name) != 0)"
)
#: Where a field is, and whether a descriptor may answer for it.
PLACE = {
    "idx < 0": "negative", "idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)": "outside",
    "load_i32(global_addr('pcc_class_store_hooks'), 0) & 1028": "some_hook", "_class_store_flags(cls) & _FIELD_MAY_BE_DESCRIPTOR": "hooked",
}
#: ``py_obj_method_has_native_entry``, which this is for no site: attr_site.py.
ENTRY_BY_RECORD = "pcc_obj_method_has_native_entry_by_record"
FIRST = {
    "py_instance_get_field_named": "alone = _field_alone(inst, idx, name)\nif ptr_is_null(alone) == 0:\n    return alone",
    ENTRY_BY_RECORD: "alone: int = pcc_class_has_native_entry_alone(obj, name, entry, site)\nif alone >= 0:\n    return alone",
}
#: What the read of a field does when the short way has no answer, and what the one without a name does.
READ, REST = "_field_read", {
    "py_instance_get_field": "return py_instance_get_field_named(inst, idx, null())",
    "py_instance_get_field_named": "return _field_read(inst, idx, name)",
}
ENTRY = "ptr_eq(load_ptr(func, 56), entry)"
BOUND = "ptr_is_null(load_ptr(func, 80))"


def without_first(function):
    for node in ast.parse(FIRST[function.name]).body:
        function = without(function, ast.unparse(node))
    return function


def field(functions):
    short = Ways(functions, {
        "pcc_gc_counts_alone()": True, "ptr_is_null(inst)": "(not address)", "is_tagged_int(inst)": "(not address)", **SORT, **BEYOND, **PLACE, UNLIKE: "unlike",
        "is_tagged_int(field)": "small", "ptr_is_null(field)": "(not some)", "pcc_gc_retain_alone(field)": ("counted", "Up()"),
    }, {}, quiet=(
        TAG.format("inst"), CLASS.format("inst"), "place: int = idx * C_POINTER_SIZE", "field = load_ptr(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + place)",
    ))
    for name, rest in REST.items():
        function = without_first(functions[name]) if name in FIRST else functions[name]
        if [ast.unparse(line) for line in statements(function)] != [rest]:
            raise Unsupported(f"{name} does more than to ask the two ways")
    long = Ways(functions, {
        "ptr_is_null(inst)": "(not address)", "is_tagged_int(inst)": "(not address)",
        "pcc_gc_granule_is_object_start(inst) != 1": False, **SORT, "ptr_is_null(cls)": False,
        "load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASS": False, **PLACE, ELSEWHERE: "(unlike and elsewhere)",
        "word & 1": "small", "word": "some", "pcc_gc_retain_alone(int_to_ptr(word))": ("counted", "Up()"),
    }, {}, quiet=(
        TAG.format("inst"), CLASS.format("inst"),
        "word: int = atomic_load_i64(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + idx * C_POINTER_SIZE, 'relaxed')",
    ), stops={
        "return _field_elsewhere(inst, name)": (0, "Other()"), "return _instance_missing_field_lookup(inst, idx)": (0, "Other()"),
        "field_out = stack_alloc(C_POINTER_SIZE)": (0, "Other()"),
    })
    return short, long


def native_entry(functions):
    found = "ptr_is_null(record)"
    short = Ways(functions, {
        "pcc_gc_counts_alone()": True, "ptr_is_null(obj)": "(not address)", "is_tagged_int(obj)": "(not address)", **SORT, **BEYOND,
        # The place that asks has the record of the class, or the table has it.
        found: "(not recorded)", "load_i32(record, 12) != _ATTR_RES_METHOD": "(not recorded)",
        ENTRY: "same_code", BOUND: "free", "ptr_is_null(own)": "(not dict)",
        "found > 0": ("has", "Up()"), "found == 0": "lacks",
    }, {"py_decref(load_ptr(value_slot, 0))": "Down()"}, quiet=(
        TAG.format("obj"), CLASS.format("obj"), "record = _attr_res_at(cls, name, site, 0)", "func = load_ptr(record, 16)",
        "own = _instance_dict_of(obj, cls)", "value_slot = stack_alloc(C_POINTER_SIZE)",
        "found: int = pcc_dict_name_value_alone(own, name, load_i32(record, 32), load_i64(record, 24), value_slot)",
    ), stops={"return -1": (0, "Ask()")})
    name = ENTRY_BY_RECORD
    long = Ways({name: without_first(functions[name])}, {
        # The tests of _ptr_is_instance, which takes the types of C extensions too.
        "_ptr_is_instance(obj)": "instance", found: "(not recorded)", ENTRY: "same_code", BOUND: "free",
        # A slot and what is in it: _instance_dict_of asks for both at once.
        "ptr_is_null(dyn_slot)": False, "ptr_is_null(own_dict)": "(not dict)", "status == 1": ("has", "Up()"), "status": "(not lacks)",
    }, {"py_decref(load_ptr(shadow, 0))": "Down()"}, quiet=(
        CLASS_READ.format("obj"), "record = _attr_res_find(cls, name, _ATTR_RES_METHOD)", "func = load_ptr(record, 16)",
        "dyn_slot = _dynamic_attr_slot(obj)", "own_dict = pcc_gc_load_ptr(obj, dyn_slot)", "shadow = stack_alloc(C_POINTER_SIZE)",
        "store_ptr(shadow, 0, null())", "status: int = pcc_dict_get_name_bytes(own_dict, name, strlen(name), shadow)",
    ))
    return short, long


#: Each maker of a builtin type, its file, the function that its lock guards and the place that this looks at first.
MAKERS = {
    "py_number_type_new": ("py_class_builtin_types.py", "_number_type_fill", "_number_type_root(tag)"),
    "py_bytes_type_new": ("py_class_builtin_types.py", "_bytes_type_fill", "_bytes_type_root(tag)"),
    "py_str_type_new": ("py_class_builtin_types.py", "_str_type_fill", "global_addr('pcc_type_cls_str')"),
    "py_tuple_type_new": ("py_class_special.py", "_tuple_type_fill", "global_addr('pcc_type_cls_tuple')"),
}
MADE = """
if pcc_gc_counts_alone() == 0:
    return null()
made = load_ptr(root, 0)
if ptr_is_null(made) == 0:
    py_incref(made)
return made
"""


def types_are_made(root):
    """The way without the lock gives the type that the one under the lock gives a copy of."""
    if "\n".join(map(ast.unparse, statements(functions_of(root, FILES[1])["_special_made"]))) != MADE.strip("\n"):
        return False
    for maker, (name, fill, place) in MAKERS.items():
        functions = functions_of(root, name)
        begins = [ast.unparse(line) for line in statements(functions[maker])[:2]]
        guarded = [ast.unparse(line) for line in statements(functions[fill])]
        if guarded[0] == f"root = {place}":
            guarded, there = guarded[1:], "root"
        else:
            there = place
        cell = "load_ptr(root, 0)" if there == "root" else f"global_load_ptr({place[len('global_addr('):-1]})"
        first = ast.parse(guarded[0]).body[0]
        if (begins != [f"made = _special_made({place})", "if ptr_is_null(made) == 0:\n    return made"] or not isinstance(first, ast.If)
                or ast.unparse(first.test) != f"ptr_is_null({cell}) == 0" or f", {there}, 0)" not in ast.unparse(first.body[0])
                or not ast.unparse(first.body[0]).startswith("return _special_copy(slots, tokens, ")):
            return False
        # The place gets the type at the end, and nothing else.
        puts = [line for line in guarded if line.startswith(f"pcc_gc_store_root({there}, ")]
        if len(puts) != 1 or guarded.index(puts[0]) != len(guarded) - 2:
            return False
    return True


def translate(root=RUNTIME):
    classes = functions_of(root, FILES[0])
    here = {**classes, ENTRY_BY_RECORD: functions_of(root, FILES[1])[ENTRY_BY_RECORD]}
    text, no = HEADER, {"0": "False", "null()": "False"}
    for (short, long), (name, first, yes), (title, function, about, answer) in (
        (field(here), ("field_alone", "_field_alone", "field"), ("field", READ, "The read of a field", "int_to_ptr(word)")),
        (native_entry(here), ("entry_alone", "pcc_class_has_native_entry_alone", "1"),
         ("entry", ENTRY_BY_RECORD, "The question for the code of a method", "1")),
    ):
        text += written(name, f"``{first}``.", short.write(first, {**no, yes: "True"}), QUESTIONS)
        text += written(title, f"{about}: ``{function}`` from there.", long.write(function, {**no, answer: "True"}), QUESTIONS)
        short.nothing_left()
        long.nothing_left()
    return text + MADE_FACT.format(types_are_made(root))


QUESTIONS = (
    "address", "plain", "below", "beyond", "instance", "negative", "outside", "unlike", "elsewhere", "some_hook", "hooked", "small", "some",
    "counted", "recorded", "same_code", "free", "dict", "has", "lacks",
)
MADE_FACT = '''

def types_are_made() -> Bool:
    """Each maker of a builtin type gives, without its lock, the type at the place that its lock guards."""
    return {}
'''
HEADER = '''"""How a process with one thread takes a field and asks for the code of a method, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_field``. Do not edit: change the
runtime and write it again. The process has one thread and the collector no read
barrier. A function answers yes or no, with the list of what it did. The questions:

``address``: the object is neither NULL nor an immediate; ``plain``: its type is
the one of instances; ``below`` and ``beyond``: its tag is below those of the
program's classes, above them; ``instance``: _ptr_is_instance takes it;
``negative`` and ``outside``: the place is before the fields, after them;
``unlike``: the class has another address there than the method that names a
field; ``elsewhere``: it has another field there, which only such an address can be;
``some_hook`` and ``hooked``: a field of some class, of this one, may have a
descriptor; ``small``: the value is an immediate; ``some``: it is not NULL;
``counted``: it has one more reference. ``recorded``: a method of this name is
recorded; ``same_code``: its code is the one that the caller expects; ``free``: it is
not bound; ``dict``: the instance has a dict; ``has`` and ``lacks``: that has the name,
has it not for certain.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
''' + events((
    ("Up", "The value has one reference more."), ("Down", "It has one less."), ("Ask", "The ordinary way has to decide."), ("Other", "Something else decides."),
))


if __name__ == "__main__":
    sys.stdout.write(translate())
