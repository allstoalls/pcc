"""Read what a store into a slot that owns its object does in a process with one thread, on the short way and on the long ones.

``python -m pcc.proof.extract_lone_store`` reads ``pcc_gc_store_alone`` and the
two functions of ``py_obj.py`` that ask it first, with the ways that they go
otherwise, and the two of ``py_class.py`` that find a field, with what the
ordinary store asks. It prints ``pcc/proof/lone_store_source.py``. A test
repeats this. ``ways.py`` goes through the functions; the tables below belong
to what is trusted.

Known here: the process has one thread, the collector is GC0 with plain
settings, the log is off and the slot is not NULL.
"""
from __future__ import annotations

import ast
import sys

from pcc.proof.ways import RUNTIME, Unsupported, Ways, ended_with, events, functions_of, statements, without, written

FILES = ("py_obj.py", "py_class.py", "py_obj_ops_dispatch.py")
SHORT_ROOT = """
if pcc_gc_counts_alone() != 0 and (ptr_eq(load_ptr(slot, 0), value) != 0 or pcc_gc_store_alone(slot, value) != 0):
    return
"""
SHORT_FIELD = """
if pcc_gc_counts_alone() != 0 and pcc_gc_store_alone(slot, value) != 0:
    return
"""
ORDINARY = (
    "{0} >= PY_TYPE_NONE and {0} < PY_TYPE_CONTINUATION or {0} == PY_TYPE_CPY_HANDLE or "
    "({0} >= PY_TYPE_USER and {0} < PY_TYPE_CEXT_TAG_BASE)"
)
FLAGS = "load_i32({}, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL"


def value_asks(tag):
    """What a way asks of the new value."""
    return {
        "is_tagged_int(value) == 0": "header", "ptr_is_null(value) == 0": "header", ORDINARY.format(tag): "ordinary", FLAGS.format("value"): "lasting",
    }


def old_asks(old, tag):
    return {ORDINARY.format(tag): "old_ordinary", FLAGS.format(old): "old_lasting"}


LET_GO = "_let_go_alone"


def let_go(old):
    """What ``_let_go_alone`` asks of an object with this name, does with it and reads.
    ``_end_alone`` is ``_py_decref_checked_tail`` for the only thread: ``lone_death.py``."""
    return {
        **{f"{LET_GO}: {question}": answer for question, answer in old_asks(old, "tag").items()}, f"{LET_GO}: left > 1": "others",
        f"{LET_GO}: is_tagged_int({old}) != 0": "(not old_header)", f"{LET_GO}: ptr_is_null({old}) != 0": "(not old_header)",
    }, {
        f"store_i64({old}, PYOBJECTHEADER_REFCOUNT_OFFSET, left - 1)": "Down()", f"_end_alone({old})": "Release()",
    }, (f"{LET_GO}: tag: int = load_i32({old}, PYOBJECTHEADER_TYPE_TAG_OFFSET)", f"left: int = load_i64({old}, PYOBJECTHEADER_REFCOUNT_OFFSET)")


def short(functions, name):
    """A function whose first statement is the short way, up to it."""
    asks, happens, reads = let_go("old")
    return Ways(functions, {
        "ptr_is_null(slot)": False, "pcc_gc_counts_alone()": True, **value_asks("tag"), "count < 0": "dead", **asks,
        **({"ptr_eq(load_ptr(slot, 0), value)": "same"} if name == "pcc_gc_store_root" else {}),
    }, {
        "store_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)": "Up()", "store_ptr(slot, 0, value)": "Store()", **happens,
    }, quiet=(
        "tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)", "count: int = load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET)", "old = load_ptr(slot, 0)", *reads,
    ), into=("pcc_gc_store_alone", LET_GO), stops={
        {"pcc_gc_store_root": "_pcc_gc_store_root_counted(slot, value)", "pcc_gc_store_field_ptr": "if _fields_lock_themselves() != 0 and _gc0_owner_fast_path() != 0:"}[name]:
            ("declined", None),
    })


def cleared(functions):
    """``pcc_gc_clear_root`` in a process with one thread. What it calls in others is the store itself."""
    if ast.unparse(functions["pcc_gc_clear_root"].body[-1]) != "_pcc_gc_store_root_counted(slot, null())":
        raise Unsupported("pcc_gc_clear_root: does not end with the ordinary store")
    asks, happens, reads = let_go("old")
    return Ways(functions, {"ptr_is_null(slot)": False, "pcc_gc_counts_alone()": True, **asks}, {"store_ptr(slot, 0, null())": "Store()", **happens},
                quiet=("old = load_ptr(slot, 0)", *reads), into=(LET_GO,))


def cleared_if_owned(functions):
    """``pcc_gc_clear_owned_root``, which clears the root only where the name owns its value."""
    asks, happens, reads = let_go("old")
    return Ways(functions, {
        "owned != 0": "owned", **{f"pcc_gc_clear_root: {question}": answer for question, answer in {
            "ptr_is_null(slot)": False, "pcc_gc_counts_alone()": True}.items()}, **asks,
    }, {"store_ptr(slot, 0, null())": "Store()", **happens}, quiet=("old = load_ptr(slot, 0)", *reads), into=("pcc_gc_clear_root", LET_GO))


#: The short ways of ``py_decref`` and ``py_incref``.
SHORT_DROP = """
if pcc_gc_counts_alone() != 0:
    _let_go_alone(o)
    return
"""
SHORT_COUNT = """
if pcc_gc_retain_alone(o) != 0:
    return
"""


def drops(functions):
    """``py_decref`` in a process with one thread, and as if it had no short way."""
    down = "observed: i64 = i64(atomic_cas_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1, 'release', 'relaxed'))"
    asks, happens, reads = let_go("o")
    alone = Ways(functions, {"pcc_gc_counts_alone()": True, **asks}, happens, quiet=reads, into=(LET_GO,))
    long = Ways({**functions, "py_decref": without(functions["py_decref"], SHORT_DROP)}, {
        **OPEN, **old_asks("o", "atomic_tag"), "is_tagged_int(o) != 0": "(not old_header)", "ptr_is_null(o) != 0": "(not old_header)", "count > 1": "others", "observed == count": True,
    }, {down: "Down()", "_py_decref_checked_tail(o)": "Release()"}, quiet=(
        "atomic_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)", "count: i64 = i64(atomic_load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, 'relaxed'))",
    ))
    return alone, long


def counts(functions):
    """``py_incref`` up to what follows its short way in a process with one thread, and as if it had none."""
    into = "pcc_gc_retain_alone"
    alone = Ways(functions, {
        "ptr_is_null(o) != 0": "(not header)", "is_tagged_int(o) != 0": "(not header)", "pcc_gc_counts_alone()": True, "count < 0": "dead",
        **{f"{into}: {question}": answer for question, answer in {ORDINARY.format("tag"): "ordinary", FLAGS.format("o"): "lasting"}.items()},
    }, {"store_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, count + 1)": "Up()"}, quiet=(
        "tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)", "count: int = load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET)",
    ), into=(into,), stops={"if load_i32(global_addr('pcc_gc_refcount_atomic'), 0) != 0 and load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0:": ("declined", None)})
    long = Ways({**functions, "py_incref": without(functions["py_incref"], SHORT_COUNT)}, {
        **OPEN, ORDINARY.format("atomic_tag"): "ordinary", FLAGS.format("o"): "lasting", "is_tagged_int(o) != 0": "(not header)", "ptr_is_null(o) != 0": "(not header)",
        "atomic_load_i64(o, PYOBJECTHEADER_REFCOUNT_OFFSET, 'relaxed') >= 0": "(not dead)",
    }, {"atomic_rmw_i64('add', o, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, 'relaxed')": "Up()", "_py_incref_checked_tail(o)": "Retain()"}, quiet=(
        "atomic_tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)",
    ))
    return alone, long


#: What stands in ``pcc_counts_alone`` says this too.
OPEN = {"load_i32(global_addr('pcc_gc_refcount_atomic'), 0) != 0": True, "load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0) == 0": True}


def whole(functions, name, statement, old, counted):
    """The function as if it had no short way."""
    long = {**functions, name: without(functions[name], statement), "py_decref": without(functions["py_decref"], SHORT_DROP)}
    down = f"observed: i64 = i64(atomic_cas_i64({old}, PYOBJECTHEADER_REFCOUNT_OFFSET, count, count - 1, 'release', 'relaxed'))"
    asks = {
        "ptr_is_null(slot)": False, "_gc0_owner_fast_path()": True, **value_asks("new_tag"), **old_asks(old, "old_tag"), **old_asks(old, "atomic_tag"),
        **OPEN,
        f"is_tagged_int({old}) != 0": "(not old_header)", f"ptr_is_null({old}) != 0": "(not old_header)",
        "atomic_load_i64(value, PYOBJECTHEADER_REFCOUNT_OFFSET, 'relaxed') >= 0": "(not dead)",
        f"is_tagged_int({old}) == 0": "old_header", f"ptr_is_null({old}) == 0": "old_header", "count > 1": "others", "observed == count": True,
    }
    quiet = [
        "new_tag: int = load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)", f"{old} = load_ptr(slot, 0)",
        *(f"{tag}: int = load_i32({old}, PYOBJECTHEADER_TYPE_TAG_OFFSET)" for tag in ("old_tag", "atomic_tag")), f"count: i64 = i64(atomic_load_i64({old}, PYOBJECTHEADER_REFCOUNT_OFFSET, 'relaxed'))",
    ]
    if name == "pcc_gc_store_root":
        asks[f"ptr_eq({old}, value)"] = "same"
    else:
        asks["_fields_lock_themselves()"] = True
        quiet += ["pcc_container_lock(owner)", "pcc_container_unlock(owner)"]
    return Ways(long, asks, {
        "atomic_rmw_i64('add', value, PYOBJECTHEADER_REFCOUNT_OFFSET, 1, 'relaxed')": "Up()", "py_incref(value)": "Retain()",
        "store_ptr(slot, 0, value)": "Store()", down: "Down()", f"_py_decref_checked_tail({old})": "Release()",
    }, quiet=quiet, into=("py_decref",), follows=(counted, "dropped"))

PLACE = "PYINSTANCEOBJECT_FIELDS_OFFSET + {} * C_POINTER_SIZE"
#: Whether the class has another address there for a name than the method that
#: asks. The short way needs no more: another field has another address.
UNLIKE = "ptr_is_null(name) == 0 and ptr_eq(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE), name) == 0"
#: Whether the slot has another field than the one that was named.
ELSEWHERE = (
    "ptr_is_null(name) == 0 and ptr_eq(load_ptr(load_ptr(cls, PYCLASSOBJECT_FIELD_NAMES_OFFSET), idx * C_POINTER_SIZE), name) == 0 and "
    "(_other_field(cls, idx, name) != 0)"
)
#: The type of an object that is asked for a field.
KIND = {"tag != PY_TYPE_INSTANCE": "(not plain)", "tag < PY_TYPE_USER_CLASS_START": "(not of_a_class)"}
FOREIGN = {"tag >= PY_TYPE_CEXT_TAG_BASE": "foreign"}


def ordinary_instance(name):
    """What the ordinary way asks to know an instance. An address that is no
    immediate is that of an object, as each count of a reference takes it."""
    return {
        **KIND, f"_ptr_can_have_header({name})": "header", "ptr_is_null(cls)": False, "_ptr_is_class_of_validated_instance(cls)": True,
    }, (
        f"o = {name}", f"tag: int = load_i32({name}, PYOBJECTHEADER_TYPE_TAG_OFFSET)",
        f"cls = pcc_gc_load_ptr({name}, ptr_add({name}, PYINSTANCEOBJECT_CLS_OFFSET))",
    )


def by_number(functions):
    """``_field_store_alone`` and ``_field_assign``, which the entry with a name asks one after the other. The one without asks that."""
    for entry, ways in {
        "py_instance_assign_field": ["return py_instance_assign_field_named(inst, idx, value, null())"],
        "py_instance_assign_field_named": ["if _field_store_alone(inst, idx, value, name) != 0:\n    return 0", "return _field_assign(inst, idx, value, name)"],
    }.items():
        if [ast.unparse(line) for line in statements(functions[entry])] != ways:
            raise Unsupported(f"{entry} does more than to ask the two ways")
    name, put = "_field_assign", f"ptr_add(inst, {PLACE.format('idx')})"
    both = {
        "idx < 0": "negative", "idx >= load_i32(cls, PYCLASSOBJECT_N_FIELDS_OFFSET)": "(not declared)", "seen != 0": "hooks",
        "(load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET) | seen >> 8) & 5": "asked",
    }
    seen = "seen: int = load_i32(global_addr('pcc_class_store_hooks'), 0)"
    asks, reads = ordinary_instance("inst")
    alone = Ways(functions, {
        **both, UNLIKE: "unlike", **KIND, **FOREIGN, "pcc_gc_counts_alone()": True, "ptr_is_null(inst)": "(not header)", "is_tagged_int(inst)": "(not header)",
        "ptr_is_null(_instance_fields_dict(inst, cls)) == 0": "moved", f"pcc_gc_store_alone({put}, value)": (True, "Put()"),
    }, {}, quiet=(reads[1], seen, "cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)"), into=("_field_store_alone",), stops={
        "return _field_assign(inst, idx, value, name)": ("declined", None),
    })
    long = Ways(functions, {
        **both, ELSEWHERE: "(unlike and elsewhere)", **asks, "ptr_is_null(fields_dict) == 0": "moved",
    }, {f"pcc_gc_store_field_ptr(inst, {put}, value)": "Put()"}, quiet=(*reads, seen, "fields_dict = _instance_fields_dict(inst, cls)"), into=("_ptr_is_instance",), stops={
        "hooked: int = _assign_field_past_slot(inst, cls, idx, value)": "Other()",
        "return _instance_moved_field_store(inst, fields_dict, cls, idx, value)": "Other()",
        "return _assign_elsewhere(inst, value, name)": "Other()",
    })
    return alone, long


#: What the store by name calls for a class that may have a hook.
HOOK = "_run_store_hook(o, cls, name, v, _SPECIAL_SETATTR if 0 == 0 else _SPECIAL_DELATTR)"


#: What ``py_obj_setattr`` calls with no site, and a compiled program with its own: attr_site.py.
STORE_BY_RECORD = "pcc_obj_setattr_by_record"


def by_name(functions):
    """``py_obj_setattr`` for no site up to what follows its short way, and as if it had none,
    for a name and an object that the short way takes."""
    name, put = STORE_BY_RECORD, f"ptr_add(o, {PLACE.format('load_i64(entry, 16)')})"
    cls = "cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))"
    entry = "entry = _attr_res_find_any(cls, name)"
    asks, reads = ordinary_instance("o")
    alone = Ways(functions, {
        **KIND, **FOREIGN, "pcc_gc_counts_alone()": True, "ptr_is_null(o)": "(not header)", "is_tagged_int(o)": "(not header)", "ptr_is_null(name)": False,
        "ptr_is_null(entry)": "(not (found and noted))", "load_i32(entry, 12) != _ATTR_RES_FIELD": "(not field)",
        "ptr_is_null(_instance_fields_dict(o, cls)) == 0": "moved", f"pcc_gc_store_alone({put}, v)": (True, "Put()"),
    }, {}, quiet=(reads[1], "cls = load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET)", "entry = _attr_res_at(cls, name, site, 2)"), into=("pcc_class_attr_store_alone",), stops={
        f"{STORE_BY_RECORD}: if ptr_is_null(o) != 0:": ("declined", None),
    })
    long = Ways({**functions, name: without(functions[name], "if pcc_class_attr_store_alone(o, name, v, site) != 0:\n    return 0")}, {
        **asks, "ptr_is_null(o)": "(not header)", "is_tagged_int(o)": "(not header)", "ptr_is_null(name)": False,
        # The type of an instance is none of these.
        "tag == PY_TYPE_EXC": False, "pcc_capi_is_cext_type_tag(tag)": "foreign", "tag == PY_TYPE_NONE": False,
        "load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS": False, "tag == PY_TYPE_INSTANCE": "plain", "tag >= PY_TYPE_USER_CLASS_START": "of_a_class",
        "_class_may_hook_stores(cls)": "hook", f"{HOOK} <= 0": "hooked", "stored <= 0": "stream", "refused <= 0": "builtin", "_instance_exc_member(cls, name)": "exception",
        "ptr_is_null(entry) == 0": "found", "load_i32(entry, 12) == _ATTR_RES_FIELD": "field",
        "load_i32(entry, 12) == _ATTR_RES_DATA_DESCRIPTOR": "described",
        "ptr_is_null(fields_dict) == 0": "moved",
    }, {
        f"pcc_gc_store_field_ptr(o, {put}, v)": "Put()",
        "pcc_class_attr_res_note_store(load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET), name)": "Note()",
    }, quiet=(
        "tag: int = load_i32(o, 8)", "pcc_diagnostics_runtime_log_event_code(7, 6, tag, 0, o)", *reads, "cls = null()", entry,
        "stored: int = _sys_stream_store(o, name, v)",
        "refused: int = _builtin_instance_setattr_error(o, pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET)), name)",
        "fields_dict = _instance_fields_dict(o, cls)",
    ), into=("_is_instance_tag", "py_obj_run_store_hook", "_instance_store", "py_instance_setattr", "_ptr_is_instance"), stops={
        text: "Other()" for text in (
            "return _raise_attribute_status(o, name)", "return py_exc_state_setattr(o, name, v)", "known = _attr_res_hold(entry)",
            "return _instance_moved_field_store(o, fields_dict, cls, load_i64(entry, 16), v)", "if _cstr_is_dunder_dict(name) != 0:",
            "rc: int = pcc_capi_cext_object_setattr(o, name, v)", "if tag == PY_TYPE_CLASS:",
        )
    })
    return alone, long


def note(functions):
    """``pcc_class_attr_res_note_store``, which marks the record of a name."""
    return Ways(functions, {
        "pcc_gc_counts_alone()": True, "ptr_is_null(entry)": "(not found)", "load_i32(entry, 12) != _ATTR_RES_FIELD": "(not field)",
        "load_i32(entry, 12) != _ATTR_RES_DATA_DESCRIPTOR": "(not described)",
        "_class_may_hook_stores(cls)": "hook", "_instance_exc_member(cls, name)": "exception",
    }, {"store_i32(entry, 36, load_i32(entry, 36) | 2)": "Mark()"}, quiet=("entry = _attr_res_find_any(cls, name)",))


SLOT_QUESTIONS = ("same", "header", "ordinary", "lasting", "dead", "old_header", "old_ordinary", "old_lasting", "others")
NUMBER_QUESTIONS = ("header", "plain", "of_a_class", "foreign", "negative", "declared", "unlike", "elsewhere", "hooks", "asked", "moved")
NAME_QUESTIONS = (
    "header", "plain", "of_a_class", "foreign", "found", "noted", "field", "described", "hook", "hooked", "stream", "builtin", "exception", "moved",
)


def translate(root=RUNTIME):
    objects, classes, operations = (functions_of(root, name) for name in FILES)
    named = {
        **{name: classes[name] for name in ("py_obj_run_store_hook", "py_instance_setattr", "_ptr_is_instance", "pcc_class_attr_store_alone")},
        **{name: operations[name] for name in (STORE_BY_RECORD, "_instance_store", "_is_instance_tag")},
    }
    text, used = HEADER, []

    def add(ways, function, results, title, about, questions):
        nonlocal text
        text += written(title, about, ways.write(function, results), questions)
        used.append(ways)

    for title, function, statement, old, counted in (
        ("store_root", "pcc_gc_store_root", SHORT_ROOT, "fast_old", "counted"), ("store_field", "pcc_gc_store_field_ptr", SHORT_FIELD, "displaced", "retained"),
    ):
        add(short(objects, function), function, {"None": "True", "'declined'": "False"}, f"{title}_alone", f"``{function}`` up to where the long way begins.", SLOT_QUESTIONS)
        if title == "store_root":
            add(cleared(objects), "pcc_gc_clear_root", {"None": "True"}, "clear_root", "``pcc_gc_clear_root``.", SLOT_QUESTIONS)
            add(cleared_if_owned(objects), "pcc_gc_clear_owned_root", {"None": "True"}, "clear_owned_root", "``pcc_gc_clear_owned_root``.", ("owned", *SLOT_QUESTIONS))
            objects = {**objects, function: ended_with(objects[function], objects["_pcc_gc_store_root_counted"])}
        add(whole(objects, function, statement, old, counted), function, {"None": "True"}, title, f"``{function}`` from there.", SLOT_QUESTIONS)
    for title, function, (alone, long) in (("drop", "py_decref", drops(objects)), ("count", "py_incref", counts(objects))):
        add(alone, function, {"None": "True", "'declined'": "False"}, f"{title}_alone", f"``{function}`` on its short way.", SLOT_QUESTIONS)
        add(long, function, {"None": "True"}, title, f"``{function}`` as if it had none.", SLOT_QUESTIONS)
    for title, first, function, (alone, long), questions in (
        ("assign", "py_instance_assign_field_named", "_field_assign", by_number(classes), NUMBER_QUESTIONS),
        ("set_named", STORE_BY_RECORD, STORE_BY_RECORD, by_name(named), NAME_QUESTIONS),
    ):
        add(alone, first, {"0": "True", "'declined'": "False"}, f"{title}_alone", f"``{first}`` up to where the ordinary way begins.", questions)
        ends = {"0": "True", "None": "False", HOOK: "False", "stored": "False", "refused": "False", "_instance_store_status(o, name)": "False"}
        add(long, function, ends, title, f"``{function}`` from there.", questions)
    add(note(classes), "pcc_class_attr_res_note_store", {"None": "True"}, "note", "``pcc_class_attr_res_note_store``.", NAME_QUESTIONS)
    for ways in used:
        ways.nothing_left()
    return text


HEADER = '''"""What a store into a slot that owns its object does in a process with one thread, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_lone_store``. Do not edit: change the
runtime and write it again. The process has one thread and GC0 with plain
settings, the log is off and the slot is not NULL. A function answers whether
the store was made there, with the list of what was done. The questions of a
slot:

``same``: it has the value already; ``header``: the value is neither NULL nor an
immediate; ``ordinary``: its type is one that is counted here; ``lasting``: it is
immortal; ``dead``: its count is negative; ``owned``: the caller says that
the slot owns what it had; ``old_header``, ``old_ordinary`` and
``old_lasting``: the same of what the slot had; ``others``: that has more than
one reference.

Those of a field: ``header``: the owner is neither NULL nor an immediate;
``plain``, ``of_a_class``, ``foreign``: its type is that of an instance, one of the
types of classes, one of a C extension; ``negative`` and ``declared``: the number
of the field is below 0, is one of the class; ``unlike``: the class has another
address there than the method that names a field; ``elsewhere``: it has another
field there, which only such an address can be; ``hooks``: some class has a hook or
a descriptor; ``asked``: this one may; ``moved``: a dict has the fields.

Those of a name: ``found``: the record of the class and the name counts;
``field``: it says that the name is a field; ``described``: that the class has a
data descriptor there; ``noted``: it has the mark of ``note``; ``hook``: the
class may have ``__setattr__``; ``hooked``: that decided;
``stream``: ``sys`` has a stream of that name; ``builtin``: the owner is a slice, a
range or another builtin object; ``exception``: a member of an exception.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.lists import append
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data
''' + events((
    ("Up", "The count of the value is one more."), ("Store", "The slot has the value."), ("Down", "The count of the old one is one less."),
    ("Retain", "``py_incref`` looks at the value."), ("Release", "``py_decref`` lets go of the old one, after its questions for a count that stays above zero."),
    ("Put", "The value goes to the slot of the field, as ``pcc_gc_store_field_ptr`` puts it there."),
    ("Note", "``note`` looks at the record."), ("Mark", "The record says that a store of the name goes to the field."), ("Other", "Something else decides."),
))


if __name__ == "__main__":
    sys.stdout.write(translate())
