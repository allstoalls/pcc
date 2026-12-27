"""Read the lookup of an attribute from the record of its class.

``python -m pcc.proof.extract_attr_load`` checks ``_attr_load_alone`` and the
parts of ``py_class.py`` that it relies on against the texts below, and prints
``pcc/proof/attr_load_source.py``. A test repeats this.

This translator is trusted. ``LOAD`` has the statements of the new lookup and
``MODEL`` what they mean; any other text is refused.
"""
from __future__ import annotations

import ast
import os
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "py_class.py"


class Unsupported(Exception):
    pass


LOAD = '''
if pcc_gc_counts_alone() == 0 or ptr_is_null(inst) != 0 or is_tagged_int(inst) != 0 or ptr_is_null(name) != 0:
    return null()
tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
    return null()
cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
entry = _attr_res_find_any(cls, name)
if ptr_is_null(entry) != 0 or (load_i32(entry, 76) & 1) == 0:
    return null()
kind: int = load_i32(entry, 12)
if kind == _ATTR_RES_FIELD:
    field = load_ptr(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(entry, 16) * C_POINTER_SIZE)
    if is_tagged_int(field) != 0 or (ptr_is_null(field) == 0 and pcc_gc_retain_alone(field) != 0):
        return field
    return null()
if kind != _ATTR_RES_ABSENT and (kind != _ATTR_RES_METHOD or ptr_is_null(out_self) != 0):
    return null()
found: int = 0
own = _instance_dict_of(inst, cls)
if ptr_is_null(own) == 0:
    value_slot = stack_alloc(C_POINTER_SIZE)
    found = pcc_dict_name_value_alone(own, name, load_i32(entry, 72), load_i64(entry, 64), value_slot)
    if found > 0:
        return load_ptr(value_slot, 0)
if found != 0 or kind != _ATTR_RES_METHOD:
    return null()
function = load_ptr(entry, 16)
if pcc_gc_retain_alone(function) == 0:
    return null()
store_ptr(out_self, 0, inst)
return function
'''
#: Both getters have to ask for the same class and name they later publish.
GETTER = '''
if not _ptr_is_instance(inst):
    return null()
if ptr_is_null(name) != 0:
    return null()
cls = pcc_gc_load_ptr(inst, ptr_add(inst, PYINSTANCEOBJECT_CLS_OFFSET))
if ptr_is_null(cls) != 0:
    return null()
member: int = _builtin_member_code(cls, name)
if member != 0:
    return _builtin_member(inst, cls, member)
if _instance_exc_member(cls, name) != 0:
    return py_exc_state_attr(inst, name)
if _no_getattribute_known(cls) != 0:
    epoch: int = _class_attr_cache_epoch()
    value = {body}
    _attr_res_note_asked(cls, name, epoch)
    return value
return _instance_getattr_uncached(inst, cls, name, {out})
'''
#: The start of each branch of ``_instance_getattr_default_body`` for a record that was found.
FIELD = '''
field_hit_out = stack_alloc(C_POINTER_SIZE)
if _instance_field_load(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(entry, 16) * C_POINTER_SIZE, field_hit_out) != 0:
    return null()
field_hit = load_ptr(field_hit_out, 0)
if ptr_is_null(field_hit) == 0:
    return field_hit
'''
METHOD = '''
own_status: int = 0
own_dict = _instance_dict_of(inst, cls)
if ptr_is_null(own_dict) == 0:
    own_slot = stack_alloc(C_POINTER_SIZE)
    store_ptr(own_slot, 0, null())
    own_status = pcc_dict_get_name_bytes(own_dict, name, strlen(name), own_slot)
    if own_status == 1:
        return load_ptr(own_slot, 0)
class_value = null()
if own_status == 0:
    class_value = _attr_res_hold(entry)
'''
BOUND = '''
if kind == _ATTR_RES_METHOD:
    if ptr_is_null(out_self) == 0:
        store_ptr(out_self, 0, inst)
        return class_value
    bound_value = py_instance_bind_method(class_value, inst, name)
    py_decref(class_value)
    return bound_value
'''
ABSENT = "return _instance_dict_attr(inst, cls, name)"
NOTE = '''
if pcc_gc_counts_alone() == 0:
    return
entry = _attr_res_find_any(cls, name)
if ptr_is_null(entry) == 0 and load_i32(entry, 8) == epoch:
    store_i32(entry, 76, load_i32(entry, 76) | 1)
'''
#: The mark for stores, which is another bit: lone_store.py.
NOTE_STORE = "store_i32(entry, 76, load_i32(entry, 76) | 2)"
#: Both getters have asked the other two questions when they come here, and nothing runs in between.
UNCACHED = '''
getattribute_name = cstr('__getattribute__')
probe_epoch: int = _class_attr_cache_epoch()
getattribute_method = _class_lookup_in_mro(cls, getattribute_name)
if ptr_is_null(getattribute_method) != 0:
    _no_getattribute_store(cls, probe_epoch)
if ptr_is_null(getattribute_method) == 0:
    return _instance_lookup_rooted(inst, -1, name, 2)
value = _instance_getattr_default_body(inst, cls, name, null(), null(), out_self)
_attr_res_note_asked(cls, name, probe_epoch)
return value
'''
FIND = '''
table = global_load_ptr('py_attr_resolution_table')
if ptr_is_null(table) != 0:
    return null()
entry = _attr_res_slot(table, cls, name)
if ptr_eq(load_ptr(entry, 0), cls) == 0:
    return null()
if load_i32(entry, 12) == 0:
    return null()
if load_i32(entry, 8) != _class_attr_cache_epoch():
    return null()
length: int = load_i32(entry, 72)
offset: int = 0
while offset <= length:
    if ptr_to_int(name) + offset & 4095 > 4088:
        if _strs_eq(ptr_add(entry, 24), name) == 0:
            return null()
        return entry
    ours: i64 = i64(load_i64(entry, 24 + offset))
    theirs: i64 = i64(load_i64(name, offset))
    if length - offset < 8:
        wanted: i64 = i64(logical_shift_right_i64(-1, (7 - (length - offset)) * 8))
        if (ours ^ theirs) & wanted != 0:
            return null()
        return entry
    if ours != theirs:
        return null()
    offset = offset + 8
return null()
'''
#: Check the entire publication in execution order, including the name copy
#: and hash. A list of selected writes cannot rule out aliases or callbacks.
SLOT = '''
slot: int = ((ptr_to_int(cls) >> 4) ^ ptr_to_int(name)) & (_ATTR_RES_ENTRIES - 1)
return ptr_add(table, slot * _ATTR_RES_ENTRY_SIZE)
'''
STORE = '''
length: int = strlen(name)
if length > _ATTR_RES_NAME_MAX:
    return
table = global_load_ptr("py_attr_resolution_table")
if ptr_is_null(table) != 0:
    table = malloc(_ATTR_RES_ENTRIES * _ATTR_RES_ENTRY_SIZE)
    if ptr_is_null(table) != 0:
        return
    memset(table, 0, _ATTR_RES_ENTRIES * _ATTR_RES_ENTRY_SIZE)
    global_store_ptr("py_attr_resolution_table", table)
entry = _attr_res_slot(table, cls, name)
store_i32(entry, 12, 0)
store_ptr(entry, 0, cls)
store_i32(entry, 8, epoch)
store_i64(entry, 16, payload)
memset(ptr_add(entry, 24), 0, _ATTR_RES_NAME_MAX + 1)
name_hash: int = -3750763034362895579
i: int = 0
while i < length:
    store_i8(entry, 24 + i, load_i8(name, i))
    name_hash = (name_hash ^ (load_i8(name, i) & 255)) * 1099511628211
    i = i + 1
if name_hash == -1:
    name_hash = -2
store_i64(entry, 64, name_hash)
store_i32(entry, 72, length)
store_i32(entry, 76, 0)
store_i32(entry, 12, kind)
'''


def texts(source):
    return [ast.unparse(line) for line in ast.parse(source).body]


def lines(body):
    skip = isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant)
    return [ast.unparse(line) for line in body[skip:]]


def branch(body, test):
    for line in body:
        if isinstance(line, ast.If) and ast.unparse(line.test) == test:
            return line.body
    raise Unsupported(test)


def getter(function, body, out):
    return lines(function.body) == texts(GETTER.format(body=body, out=out))


def full_lookup(functions):
    body = functions["_instance_getattr_default_body"].body
    record = branch(body, "ptr_is_null(entry) == 0")
    field = lines(branch(record, "kind == _ATTR_RES_FIELD"))
    method = branch(record, "kind == _ATTR_RES_METHOD or kind == _ATTR_RES_CLASS_ATTR")
    held = lines(branch(method, "ptr_is_null(class_value) == 0"))
    return (
        ast.unparse(record[0]) == "kind: int = load_i32(entry, 12)"
        and field[:len(texts(FIELD))] == texts(FIELD)
        and lines(method)[:len(texts(METHOD))] == texts(METHOD)
        and held[:1] == texts(BOUND)
        and lines(branch(record, "kind == _ATTR_RES_ABSENT")) == [ABSENT]
    )


def callers(functions, name):
    return {here for here, function in functions.items() for node in ast.walk(function) if isinstance(node, ast.Call) and ast.unparse(node.func) == name}


def writes(functions, offset):
    """The functions that store the word at ``offset`` of a record."""
    return {
        name for name, function in functions.items() for node in ast.walk(function)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "store_i32"
        and len(node.args) >= 2 and ast.unparse(node.args[1]) == str(offset)
    }


def translate(root=RUNTIME):
    with open(os.path.join(root, SOURCE), encoding="utf-8") as handle:
        module = ast.parse(handle.read(), SOURCE)
    functions = {item.name: item for item in module.body if isinstance(item, ast.FunctionDef)}
    for name, wanted in (("_attr_load_alone", LOAD), ("_attr_res_find_any", FIND)):
        if lines(functions[name].body) != texts(wanted):
            raise Unsupported(name)
    layout = [ast.unparse(node) for node in module.body
              if isinstance(node, ast.Assign) and any(ast.unparse(target) in (
                  "_ATTR_RES_ENTRY_SIZE", "_ATTR_RES_NAME_MAX") for target in node.targets)]
    if layout != ["_ATTR_RES_ENTRY_SIZE = 80", "_ATTR_RES_NAME_MAX = 39"]:
        raise Unsupported("attribute record layout")
    if lines(functions["_attr_res_slot"].body) != texts(SLOT):
        raise Unsupported("_attr_res_slot")
    facts = {
        "asked": lines(functions["_attr_res_note_asked"].body) == texts(NOTE)
        and writes(functions, 76) == {"_attr_res_note_asked", "_attr_res_store", "pcc_class_attr_res_note_store"}
        and [ast.unparse(node) for node in ast.walk(functions["pcc_class_attr_res_note_store"])
             if isinstance(node, ast.Expr) and "store_" in ast.unparse(node) and not isinstance(node.value, ast.Constant)] == [NOTE_STORE]
        and lines(functions["_instance_getattr_uncached"].body) == texts(UNCACHED)
        and callers(functions, "_instance_getattr_uncached") == {"py_instance_getattr", "py_instance_getattr_for_call"}
        and callers(functions, "_attr_res_note_asked") == {"py_instance_getattr", "py_instance_getattr_for_call", "_instance_getattr_uncached"}
        and getter(functions["py_instance_getattr"], "_instance_getattr_default(inst, cls, name)", "null()")
        and getter(functions["py_instance_getattr_for_call"], "_instance_getattr_default_body(inst, cls, name, null(), null(), out_self)", "out_self"),
        "full": full_lookup(functions),
        "fresh": lines(functions["_attr_res_store"].body) == texts(STORE),
        "epoch": True,  # FIND compares it
    }
    return MODEL.format(**facts)


MODEL = '''"""The lookup of an attribute from the record of its class, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_attr_load``. Do not edit: change the
runtime and write it again.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.runtime import Bool, Data


class Kind(Data):
    """What the record says of the name."""


@dataclass(frozen=True)
class Field(Kind):
    pass


@dataclass(frozen=True)
class Method(Kind):
    pass


@dataclass(frozen=True)
class Absent(Kind):
    pass


@dataclass(frozen=True)
class OtherKind(Kind):
    pass


class Own(Data):
    """What the instance's own dict says of the name."""


@dataclass(frozen=True)
class Has(Own):
    pass


@dataclass(frozen=True)
class Lacks(Own):
    """It has no such name, or there is no dict."""


@dataclass(frozen=True)
class Unsure(Own):
    """The keys would have to be compared by code of the program."""


class Answer(Data):
    pass


@dataclass(frozen=True)
class Undecided(Answer):
    """NULL, and nothing has happened."""


@dataclass(frozen=True)
class FieldValue(Answer):
    pass


@dataclass(frozen=True)
class OwnValue(Answer):
    pass


@dataclass(frozen=True)
class Function(Answer):
    """The function of the class, and the instance goes to ``out_self``."""


@dataclass(frozen=True)
class SomethingElse(Answer):
    pass


def of_field(bound: Bool, counted: Bool) -> Answer:
    return FieldValue() if bound and counted else Undecided()


def of_own(own: Own, last: Answer) -> Answer:
    match own:
        case Has():
            return OwnValue()
        case Lacks():
            return last
        case Unsure():
            return Undecided()


def of_kind(kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool) -> Answer:
    match kind:
        case Field():
            return of_field(bound, counted)
        case Method():
            return of_own(own, Function() if counted else Undecided()) if called else Undecided()
        case Absent():
            return of_own(own, Undecided())
        case OtherKind():
            return Undecided()


def from_record(ready: Bool, found: Bool, asked: Bool, kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool) -> Answer:
    """``_attr_load_alone``. ``ready``: one thread and an instance. ``called``: ``out_self`` is there."""
    return of_kind(kind, bound, counted, own, called) if ready and found and asked else Undecided()


def asked_is_noted_last() -> Bool:
    """A record says ``asked`` only after a lookup that asked the three questions and got nothing."""
    return {asked}


def new_records_are_not_asked() -> Bool:
    return {fresh}


def old_records_are_not_found() -> Bool:
    """A record is found only at the epoch at which it was written."""
    return {epoch}


def full_lookup_as_modelled() -> Bool:
    """The branches of the whole lookup are those of ``full`` in ``attr_load.py``."""
    return {full}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
