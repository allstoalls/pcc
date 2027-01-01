"""Read the lookup of an attribute from the record of its class.

``python -m pcc.proof.extract_attr_load`` checks ``_attr_load_at`` and the
parts of ``py_class.py`` that it relies on against the texts below, and prints
``pcc/proof/attr_load_source.py``. A test repeats this.

This translator is trusted. ``LOAD`` has the statements of the new lookup and
``MODEL`` what they mean; any other text is refused.
"""
from __future__ import annotations

import ast
import os
import re
import sys

RUNTIME = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "runtime", "py")
SOURCE = "py_class.py"
READER = "py_obj_ops_dispatch.py"
CONSTANTS = "py_abi_constants.py"


class Unsupported(Exception):
    pass


LOAD = '''
if pcc_gc_counts_alone() == 0 or ptr_is_null(inst) != 0 or ptr_is_null(name) != 0:
    return null()
if ptr_is_null(fallback) == 0 and ptr_is_null(_value_key(inst)) == 0:
    return _value_miss_alone(_value_key(inst), name, fallback)
if is_tagged_int(inst) != 0:
    return null()
tag: int = load_i32(inst, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag == PY_TYPE_CLASS:
    return _class_read_alone(inst, name, fallback, site)
if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
    return null()
cls = load_ptr(inst, PYINSTANCEOBJECT_CLS_OFFSET)
entry = _attr_res_at(cls, name, site, 1)
if ptr_is_null(entry) != 0:
    return null()
kind: int = load_i32(entry, 12)
if kind == _ATTR_RES_FIELD:
    field = load_ptr(inst, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(entry, 16) * C_POINTER_SIZE)
    if is_tagged_int(field) != 0 or (ptr_is_null(field) == 0 and pcc_gc_retain_alone(field) != 0):
        return field
    if ptr_is_null(field) == 0 or load_i32(entry, 36) & 4 == 0 or ptr_is_null(fallback) != 0 or (_nothing_own(inst, name, entry) == 0):
        return null()
    py_incref(fallback)
    return fallback
if kind != _ATTR_RES_ABSENT and kind != _ATTR_RES_MODULE_ABSENT and (kind != _ATTR_RES_CLASS_ATTR) and (kind != _ATTR_RES_METHOD):
    return null()
own = _instance_dict_of(inst, cls)
if ptr_is_null(own) == 0:
    value_slot = stack_alloc(C_POINTER_SIZE)
    found: int = pcc_dict_name_value_alone(own, name, load_i32(entry, 32), load_i64(entry, 24), value_slot)
    if found > 0:
        if ptr_is_null(site) == 0:
            _own_place_note(own, name, site)
        return load_ptr(value_slot, 0)
    if found != 0:
        return null()
if kind == _ATTR_RES_ABSENT:
    if load_i32(entry, 36) & 4 == 0 or ptr_is_null(fallback) != 0:
        return null()
    py_incref(fallback)
    return fallback
value = load_ptr(entry, 16)
if kind == _ATTR_RES_CLASS_ATTR:
    if is_tagged_int(value) != 0 or (load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) <= PY_TYPE_SET and pcc_gc_retain_alone(value) != 0):
        return value
    return null()
if kind != _ATTR_RES_METHOD:
    return null()
if ptr_is_null(out_self) != 0:
    bound = pcc_bind_function(value, inst, name)
    if ptr_is_null(bound) != 0:
        py_clear_exception()
    return bound
if pcc_gc_retain_alone(value) == 0:
    return null()
store_ptr(out_self, 0, inst)
return value
'''
#: What a place of a program notes of a name in the instance's own dict (attr_site.py). It leaves what the record says.
OWN_NOTE = '''
word: int = load_i32(site, 36)
if word & 56 == 56:
    return
key = pcc_cached_name_key(name)
place: int = -1 if ptr_is_null(key) != 0 else pcc_dict_place_of_name(own, key)
if place < 0 or place >= 33554431:
    store_i32(site, 36, word & 7 | 56)
    return
store_ptr(site, _SITE_OWN_KEY, key)
store_i32(site, 36, word & 7 | (word & 56) + 8 | place + 1 << 6)
'''
WITHOUT_SITE = "return _attr_load_at(inst, name, out_self, fallback, null())"
#: A value of a type that no program changes, with a default. Its type has an address of its own.
VALUE_KEY = '''
tag: int = PY_TYPE_INT if is_tagged_int(value) != 0 else load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)
return ptr_add(global_addr("pcc_attr_value_keys"), tag * 16) if tag >= PY_TYPE_NONE and tag <= PY_TYPE_STR else null()
'''
VALUE_KEYS = "define_global_i64_array('pcc_attr_value_keys', 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)"
VALUE_TYPES = ("NONE", "BOOL", "INT", "FLOAT", "STR")
VALUE_MISS = '''
entry = _attr_res_at(key, name, null(), 4)
if ptr_is_null(entry) != 0:
    return null()
py_incref(fallback)
return fallback
'''
#: The same for a class object, whose record has another address for its key.
CLASS_LOAD = '''
entry = _attr_res_at(ptr_add(cls, _CLASS_OBJECT_KEY), name, site, 1 if ptr_is_null(fallback) != 0 else 0)
if ptr_is_null(entry) != 0:
    return null()
asked: int = load_i32(entry, 36)
if load_i32(entry, 12) == _ATTR_RES_ABSENT:
    if asked & 4 == 0 or ptr_is_null(fallback) != 0:
        return null()
    py_incref(fallback)
    return fallback
value = load_ptr(entry, 16)
if asked & 1 == 0 or (is_tagged_int(value) == 0 and pcc_gc_retain_alone(value) == 0):
    return null()
return value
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
    bound_value = pcc_bind_function(class_value, inst, name)
    py_decref(class_value)
    return bound_value
'''
#: What a class has that is no method: its descriptor's answer, or itself when it is none.
CLASS_VALUE = '''
bound_value = _descriptor_call_get(class_value, inst, cls)
if ptr_is_null(bound_value) == 0:
    py_decref(class_value)
    return bound_value
if py_err_occurred() != 0:
    py_decref(class_value)
    return _descriptor_read_failed(inst, cls, name, slots, owned, generic)
return class_value
'''
MODULE_ABSENT = '''
module_value = _instance_dict_attr(inst, cls, name)
if ptr_is_null(module_value) == 0 or py_err_occurred() != 0:
    return module_value
return _module_getattr(inst, name)
'''
KINDS = ("FIELD", "METHOD", "ABSENT", "DATA_DESCRIPTOR", "CLASS_ATTR", "MODULE_ABSENT", "CLASS_READ")
ABSENT = "return _instance_dict_attr(inst, cls, name)"
NOTE = '''
if pcc_gc_counts_alone() == 0:
    return
entry = _attr_res_find_any(cls, name)
if ptr_is_null(entry) == 0 and load_i32(entry, 8) == epoch:
    store_i32(entry, 36, load_i32(entry, 36) | 1)
'''
#: What the two functions of a miss and of a class read note, each its own bit.
NOTE_MISSING = '''
if pcc_gc_counts_alone() == 0 or ptr_is_null(o) != 0:
    return
key = _value_key(o)
if ptr_is_null(key) == 0:
    _attr_res_store(key, name, _ATTR_RES_ABSENT, 0, _class_attr_cache_epoch())
    missed = _attr_res_find_any(key, name)
    if ptr_is_null(missed) == 0:
        store_i32(missed, 36, 4)
    return
if is_tagged_int(o) != 0:
    return
tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag == PY_TYPE_CLASS:
    entry = _attr_res_find_any(ptr_add(o, _CLASS_OBJECT_KEY), name)
elif tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
    entry = _attr_res_find_any(load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET), name)
else:
    return
if ptr_is_null(entry) == 0 and (load_i32(entry, 12) == _ATTR_RES_ABSENT or _nothing_behind_field(entry, name) != 0):
    store_i32(entry, 36, load_i32(entry, 36) | 4)
'''
#: Whether the instance's own dict has nothing of the name. A record has the length and the hash of the name where a place has them.
NOTHING_OWN = '''
own = _instance_dict_of(o, load_ptr(site, 0))
if ptr_is_null(own) != 0:
    return 1
return pcc_dict_lacks_name(own, name, load_i32(site, 32), load_i64(site, 24))
'''
#: What an empty field asks after itself and the instance's dict has to be nothing for the class: the questions of the whole lookup.
BEHIND_FIELD = '''
cls = load_ptr(entry, 0)
if (load_i32(entry, 12) != _ATTR_RES_FIELD or (load_i8(name, 0) == 95 and load_i8(name, 1) == 95)
        or (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & (PY_FLAG_CLASS_DICT_SUBCLASS | _EXCEPTION_SUBCLASS_CLASS_FLAG)) != 0
        or _class_is_module(cls) != 0 or ptr_is_null(_class_lookup_in_mro(cls, cstr("__getattr__"))) == 0
        or ptr_is_null(_class_lookup_in_mro(cls, name)) == 0):
    return 0
value = _class_attr_lookup_in_mro(cls, name)
if ptr_is_null(value) == 0:
    py_decref(value)
    return 0
return 1 if py_err_occurred() == 0 else 0
'''
#: Where the whole lookup asks each of them, after the field and the dict. dict's own members answer only below PY_FLAG_CLASS_DICT_SUBCLASS.
BEHIND_ASKED = {
    "_class_attr_lookup_in_mro", "_class_lookup_in_mro", "py_dict_namespace_member", "py_dict_subclass_getattr", "_builtin_mro_member", "_object_namespace_get", "py_weakref_first",
    "_module_getattr", "_lookup_field_index", "_instance_dynamic_dict", "_instance_materialize_dict", "_cstr_is_dunder_dict",
}
NOTE_CLASS = '''
if pcc_gc_counts_alone() == 0:
    return
entry = _attr_res_find_any(ptr_add(cls, _CLASS_OBJECT_KEY), name)
if ptr_is_null(entry) == 0:
    store_i32(entry, 36, load_i32(entry, 36) | 1)
'''
#: The mark for stores, which is another bit: lone_store.py.
NOTE_STORE = "store_i32(entry, 36, load_i32(entry, 36) | 2)"
#: ``py_class_getattr`` up to the metaclass's ``__getattr__``. Only it writes a record of a class read.
CLASS_GETATTR = '''
if not _ptr_is_class(cls) or ptr_is_null(name) != 0:
    return null()
epoch: int = _class_attr_cache_epoch()
held = stack_alloc(8)
store_i64(held, 0, 0)
found = _class_getattr_found(cls, name, held)
if ptr_is_null(found) == 0:
    if load_i64(held, 0) != 0:
        _attr_res_store(ptr_add(cls, _CLASS_OBJECT_KEY), name, _ATTR_RES_CLASS_READ, ptr_to_int(found), epoch)
    return found
metaclass = _metaclass(cls)
if ptr_is_null(metaclass) != 0:
    if py_err_occurred() == 0:
        _attr_res_store(ptr_add(cls, _CLASS_OBJECT_KEY), name, _ATTR_RES_ABSENT, 0, epoch)
    return null()
'''
#: Where ``_class_getattr_found`` says that a value is the one which a class of the MRO holds.
KEPT = '''
kept: int = 0
if _strs_eq(name, cstr('__new__')) != 0:
    value = _class_new_lookup(cls)
else:
    kept = 1
    if load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_IMMORTAL != 0:
        part: int = _builtin_text_part(name)
        if part != 0:
            value = _builtin_class_text(cls, part)
            if ptr_is_null(value) == 0 or py_err_occurred() != 0:
                return value
            if part == 1:
                value = global_load_ptr('py_None')
                py_incref(value)
                return value
    value = _class_attr_lookup_in_mro(cls, name)
'''
HELD = '''
if ptr_is_null(value) == 0:
    bound = _classmethod_bind(value, cls)
    if ptr_eq(bound, value) == 0:
        py_decref(value)
        return bound
    descriptor_value = _descriptor_call_get(value, global_load_ptr('py_None'), cls)
    if ptr_is_null(descriptor_value) == 0 or py_err_occurred() != 0:
        py_decref(value)
        return descriptor_value
    store_i64(held, 0, kept)
    return bound
if ptr_is_null(method) == 0:
    if _cstr_is_dunder_name(name) == 0 and _cstr_is_dunder_mro(name) == 0:
        if not _ptr_can_have_header(method):
            return null()
        py_incref(method)
        store_i64(held, 0, 1)
    return method
if py_err_occurred() == 0:
    builtin_member = _builtin_mro_member(cls, name, 1)
    if ptr_is_null(builtin_member) == 0:
        if _member_tag(builtin_member) == PY_TYPE_FUNC:
            store_i64(held, 0, 1)
        return _object_member_value(builtin_member, null(), cls, name)
'''
#: A function that the namespace of a builtin type holds is the value of the read itself. That namespace never changes.
MEMBER_VALUE = '''
if ptr_is_null(member) != 0 or is_tagged_int(member) != 0:
    return member
tag: int = load_i32(member, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag == PY_TYPE_FUNC:
    if ptr_is_null(receiver) != 0:
        return member
    bound = py_instance_bind_method(member, receiver, name)
    py_decref(member)
    return bound
'''
#: The whole read, in ``py_obj_ops_dispatch.py``: of an instance, of a class object, and a miss.
OF_INSTANCE = '''
if ptr_is_null(o) != 0:
    return _raise_attribute_error(o, name)
if ptr_is_null(name) != 0:
    return _raise_attribute_error(o, name)
if _cstr_is_dunder_class(name) != 0 and _answers_dunder_class(o) == 0:
    return py_type_builtin(o)
if is_tagged_int(o) != 0:
    result = py_number_getattr(o, name, PY_TYPE_INT)
    if ptr_is_null(result) == 0 or py_err_occurred() != 0:
        return result
    return _getattr_missing(o, name, fallback)
tag: int = load_i32(o, 8)
if atomic_load_i32(global_addr('pcc_diagnostics_runtime_log_fast_state'), 0, 'relaxed') != 0:
    pcc_diagnostics_runtime_log_event_code(7, 5, tag, 0, o)
if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
    result = py_instance_getattr(o, name)
    if ptr_is_null(result) == 0:
        return result
    if py_err_occurred() != 0:
        return result
    return _getattr_missing(o, name, fallback)
'''
OF_CLASS = '''
if tag == PY_TYPE_CLASS:
    unbound = _builtin_type_unbound_method(o, name)
    if ptr_is_null(unbound) == 0 or py_err_occurred() != 0:
        return unbound
    result = py_class_getattr(o, name)
    if ptr_is_null(result) == 0:
        pcc_class_attr_res_note_class_read(o, name)
        return result
    if py_err_occurred() != 0:
        return result
    return _getattr_missing(o, name, fallback)
'''
MISSING = '''
if py_err_occurred() == 0:
    special = _builtin_type_special(o, name)
    if ptr_is_null(special) == 0 or py_err_occurred() != 0:
        return special
if ptr_is_null(fallback) != 0:
    return _raise_attribute_error(o, name)
if py_err_occurred() != 0:
    return null()
pcc_class_attr_res_note_missing(o, name)
py_incref(fallback)
return fallback
'''
READS = {
    "py_obj_getattr": "return pcc_obj_getattr_by_record(o, name, null())",
    "pcc_obj_getattr_by_record": '''
result = pcc_class_attr_load_at(o, name, null(), null(), site)
if ptr_is_null(result) == 0:
    return result
result = _py_obj_getattr_impl(o, name, null())
if ptr_is_null(result) != 0:
    _attribute_error_context(o, name)
return result
''',
    "py_obj_getattr_with_default": '''
result = pcc_class_attr_load_alone(o, name, null(), fallback)
if ptr_is_null(result) == 0:
    return result
return _py_obj_getattr_impl(o, name, fallback)
''',
}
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
length: int = load_i32(entry, 32)
offset: int = 0
while offset <= length:
    if ptr_to_int(name) + offset & 4095 > 4088:
        if _strs_eq(ptr_add(entry, 40), name) == 0:
            return null()
        return entry
    ours: i64 = i64(load_i64(entry, 40 + offset))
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
memset(ptr_add(entry, 40), 0, _ATTR_RES_NAME_MAX + 1)
name_hash: int = -3750763034362895579
i: int = 0
while i < length:
    store_i8(entry, 40 + i, load_i8(name, i))
    name_hash = (name_hash ^ (load_i8(name, i) & 255)) * 1099511628211
    i = i + 1
if name_hash == -1:
    name_hash = -2
store_i64(entry, 24, name_hash)
store_i32(entry, 32, length)
store_i32(entry, 36, 0)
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


def behind_field(functions):
    """The whole lookup asks nothing after a record but what ``_nothing_behind_field`` knows of."""
    body = functions["_instance_getattr_default_body"].body
    first = next(index for index, line in enumerate(body) if ast.unparse(line) == "outcome_epoch: int = _class_attr_cache_epoch()")
    asked = {ast.unparse(node.func) for line in body[first:] for node in ast.walk(line) if isinstance(node, ast.Call)}
    return {name for name in asked if re.search("lookup_in_mro|getattr$|member$|namespace_get|weakref|field_index|_dict$", name)} == BEHIND_ASKED


def callers(functions, name):
    return {here for here, function in functions.items() for node in ast.walk(function) if isinstance(node, ast.Call) and ast.unparse(node.func) == name}


def writes(functions, offset):
    """The functions that store the word at ``offset`` of a record."""
    return {
        name for name, function in functions.items() for node in ast.walk(function)
        if isinstance(node, ast.Call) and ast.unparse(node.func) == "store_i32"
        and len(node.args) >= 2 and ast.unparse(node.args[1]) == str(offset)
    }


def record_branches(functions):
    """The two kinds of records beside a method and a field that the whole lookup answers from in the same way."""
    record = branch(functions["_instance_getattr_default_body"].body, "ptr_is_null(entry) == 0")
    method = branch(record, "kind == _ATTR_RES_METHOD or kind == _ATTR_RES_CLASS_ATTR")
    held = lines(branch(method, "ptr_is_null(class_value) == 0"))
    return held[1:] == texts(CLASS_VALUE) and lines(branch(record, "kind == _ATTR_RES_MODULE_ABSENT")) == texts(MODULE_ABSENT)


def class_reads(functions, readers, numbers):
    """A record of a class read has its own key and is what ``py_class_getattr`` finds; the marks come after the whole read."""
    found = lines(functions["_class_getattr_found"].body)
    whole = lines(readers["_py_obj_getattr_impl"].body)
    return (
        lines(functions["py_class_getattr"].body)[:8] == texts(CLASS_GETATTR)
        and [line for line in found if "held" in line] == texts(HELD) and [line for line in found if "kept" in line and "held" not in line] == texts(KEPT)
        and lines(functions["_object_member_value"].body)[:3] == texts(MEMBER_VALUE)
        and callers(functions, "_class_getattr_found") == {"py_class_getattr"}
        and {name for name, function in functions.items() if "_CLASS_OBJECT_KEY" in ast.unparse(function)}
        == {"py_class_getattr", "_class_read_alone", "pcc_class_attr_res_note_missing", "pcc_class_attr_res_note_class_read"}
        # An address inside the class object, where no other object begins.
        and 0 < numbers["_CLASS_OBJECT_KEY"] < numbers["PYCLASSOBJECT_SIZE"] and len({numbers[f"_ATTR_RES_{kind}"] for kind in KINDS}) == len(KINDS)
        and whole[:7] == texts(OF_INSTANCE) and whole.count(texts(OF_CLASS)[0]) == 1
        and not any(ast.unparse(node) == "PY_TYPE_CLASS" for line in whole[:whole.index(texts(OF_CLASS)[0])] for node in ast.walk(ast.parse(line)))
        and lines(readers["_getattr_missing"].body) == texts(MISSING)
        and all(lines(readers[name].body) == texts(READS[name]) for name in READS)
        and callers(readers, "pcc_class_attr_res_note_missing") == {"_getattr_missing"}
        and callers(readers, "pcc_class_attr_res_note_class_read") == {"_py_obj_getattr_impl"}
    )


def value_misses(module, functions, numbers):
    """The key of such a value is that of its type and of nothing else, and the mark is in its record only after a miss."""
    text = [ast.unparse(item) for item in module]
    return (
        text.count(VALUE_KEYS) == 1
        and [numbers[f"PY_TYPE_{name}"] for name in VALUE_TYPES] == list(range(len(VALUE_TYPES)))
        and {name for name, function in functions.items() if "pcc_attr_value_keys" in ast.unparse(function)} == {"_value_key"}
        and callers(functions, "_value_key") == {"_attr_load_at", "pcc_class_attr_res_note_missing"}
        and callers(functions, "_value_miss_alone") == {"_attr_load_at"}
    )


def module_of(root, name):
    with open(os.path.join(root, name), encoding="utf-8") as handle:
        return ast.parse(handle.read(), name).body


def functions_in(body):
    return {item.name: item for item in body if isinstance(item, ast.FunctionDef)}


def numbers_in(*bodies):
    return {
        item.targets[0].id: item.value.value for body in bodies for item in body
        if isinstance(item, ast.Assign) and isinstance(item.targets[0], ast.Name) and isinstance(item.value, ast.Constant)
        and isinstance(item.value.value, int)
    }


def translate(root=RUNTIME):
    module, reader = module_of(root, SOURCE), module_of(root, READER)
    functions, readers = functions_in(module), functions_in(reader)
    numbers = numbers_in(module_of(root, CONSTANTS), module)
    for name, wanted in (
        ("_attr_load_at", LOAD), ("_own_place_note", OWN_NOTE), ("pcc_class_attr_load_alone", WITHOUT_SITE), ("_class_read_alone", CLASS_LOAD),
        ("_nothing_own", NOTHING_OWN), ("_value_key", VALUE_KEY), ("_value_miss_alone", VALUE_MISS), ("_attr_res_find_any", FIND), ("_attr_res_slot", SLOT),
    ):
        if lines(functions[name].body) != texts(wanted):
            raise Unsupported(name)
    if (numbers["_ATTR_RES_ENTRY_SIZE"], numbers["_ATTR_RES_NAME_MAX"]) != (80, 39):
        raise Unsupported("attribute record layout")
    facts = {
        "asked": lines(functions["_attr_res_note_asked"].body) == texts(NOTE)
        and writes(functions, 36) == {
            "_attr_res_note_asked", "_attr_res_store", "pcc_class_attr_res_note_store", "pcc_class_attr_res_note_missing", "pcc_class_attr_res_note_class_read",
            "_own_place_note",
        }
        and lines(functions["pcc_class_attr_res_note_missing"].body) == texts(NOTE_MISSING)
        and lines(functions["_nothing_behind_field"].body) == texts(BEHIND_FIELD)
        and callers(functions, "_nothing_behind_field") == {"pcc_class_attr_res_note_missing"} and behind_field(functions)
        and lines(functions["pcc_class_attr_res_note_class_read"].body) == texts(NOTE_CLASS)
        and [ast.unparse(node) for node in ast.walk(functions["pcc_class_attr_res_note_store"])
             if isinstance(node, ast.Expr) and "store_" in ast.unparse(node) and not isinstance(node.value, ast.Constant)] == [NOTE_STORE]
        and lines(functions["_instance_getattr_uncached"].body) == texts(UNCACHED)
        and callers(functions, "_instance_getattr_uncached") == {"py_instance_getattr", "py_instance_getattr_for_call"}
        and callers(functions, "_attr_res_note_asked") == {"py_instance_getattr", "py_instance_getattr_for_call", "_instance_getattr_uncached"}
        and getter(functions["py_instance_getattr"], "_instance_getattr_default(inst, cls, name)", "null()")
        and getter(functions["py_instance_getattr_for_call"], "_instance_getattr_default_body(inst, cls, name, null(), null(), out_self)", "out_self"),
        "full": full_lookup(functions) and record_branches(functions),
        "fresh": lines(functions["_attr_res_store"].body) == texts(STORE),
        "epoch": True,  # FIND compares it
        "classes": class_reads(functions, readers, numbers),
        "values": value_misses(module, functions, numbers),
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
class ModuleAbsent(Kind):
    """The class of a module has no such name; the module's own ``__getattr__`` can still answer."""


@dataclass(frozen=True)
class ClassValue(Kind):
    """The class has a value that is no function and no data descriptor. ``plain``: its type is one that has no ``__get__``."""

    plain: Bool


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
    """It has no such name."""


@dataclass(frozen=True)
class NoDict(Own):
    pass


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
class Bound(Answer):
    """A new method: the function of the class and the instance, put together by ``pcc_bind_function``."""


@dataclass(frozen=True)
class ValueOfClass(Answer):
    """What the class holds, as it is."""


@dataclass(frozen=True)
class Default(Answer):
    """The third argument of the getattr."""


@dataclass(frozen=True)
class SomethingElse(Answer):
    pass


def of_field(bound: Bool, counted: Bool, own: Own, missing: Bool, default: Bool) -> Answer:
    if bound:
        return FieldValue() if counted else Undecided()
    match own:
        case NoDict():
            return Default() if missing and default else Undecided()
        case Lacks():
            return Default() if missing and default else Undecided()
        case _:
            return Undecided()


def of_own(own: Own, last: Answer) -> Answer:
    match own:
        case Has():
            return OwnValue()
        case Lacks():
            return last
        case NoDict():
            return last
        case Unsure():
            return Undecided()


def of_kind(kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, missing: Bool, default: Bool) -> Answer:
    match kind:
        case Field():
            return of_field(bound, counted, own, missing, default)
        case Method():
            return of_own(own, (Function() if called else Bound()) if counted else Undecided())
        case Absent():
            return of_own(own, Default() if missing and default else Undecided())
        case ModuleAbsent():
            return of_own(own, Undecided())
        case ClassValue(plain):
            return of_own(own, ValueOfClass() if plain and counted else Undecided())
        case OtherKind():
            return Undecided()


def from_record(
    ready: Bool, found: Bool, asked: Bool, kind: Kind, bound: Bool, counted: Bool, own: Own, called: Bool, missing: Bool, default: Bool,
) -> Answer:
    """``_attr_load_at``. ``ready``: one thread and an instance. ``called``: ``out_self`` is there. ``counted``: the value
    could be counted, or there was memory for a new method. ``missing``: a getattr with a default gave it before.
    ``default``: this one has a default."""
    return of_kind(kind, bound, counted, own, called, missing, default) if ready and found and asked else Undecided()


def from_class_record(ready: Bool, found: Bool, absent: Bool, asked: Bool, missing: Bool, counted: Bool, default: Bool) -> Answer:
    """``_class_read_alone``, for a class object."""
    if ready and found:
        if absent:
            return Default() if missing and default else Undecided()
        return ValueOfClass() if asked and counted else Undecided()
    return Undecided()


def from_value_record(ready: Bool, missing: Bool, default: Bool) -> Answer:
    """``_attr_load_at`` for None, a bool, an int, a float or a str. ``missing``: its type has a record of the name, which says so."""
    return Default() if ready and default and missing else Undecided()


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


def class_reads_as_modelled() -> Bool:
    """A record of a class read is what the whole read of ``class_whole`` in ``attr_load.py`` found."""
    return {classes}


def value_misses_as_modelled() -> Bool:
    """The record of the type of such a value is written where a getattr with a default gives it, and nowhere else."""
    return {values}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
