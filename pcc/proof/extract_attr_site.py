"""Read how a place of a compiled program keeps the record of an attribute.

``python -m pcc.proof.extract_attr_site`` checks the functions of ``py_class.py``
that take a place, the entries that a program calls and the compiler's calls of
them against the texts below, and prints ``pcc/proof/attr_site_source.py``. A
test repeats this.

This translator is trusted. ``TEXTS`` has the statements and ``MODEL`` what they
mean; any other text is refused.
"""
from __future__ import annotations

import ast
import os
import sys

from pcc.proof.extract_attr_load import CONSTANTS, READER, RUNTIME, SOURCE, callers, functions_in, lines, module_of, numbers_in, texts
from pcc.proof.ways import Unsupported, Ways, functions_of, written

MAKER = "py_class_create.py"
DICTS = "py_dict.py"
PACKAGE = os.path.dirname(os.path.dirname(RUNTIME))
COMPILER = os.path.join("ir", "ir.py")
NAMES = os.path.join("frontends", "python", "codegen", "runtime_abi.py")
#: The entries for ``value.name``, with the function that each calls when the place does not answer.
ENTRIES = {
    "py_obj_getattr": (READER, "o, name"), "py_obj_load_method": (MAKER, "obj, name, out_self"),
    "py_obj_setattr": (READER, "o, name, v"), "py_obj_method_has_native_entry": (MAKER, "obj, name, entry"),
}

TEXTS = {
    "_attr_res_at": '''
if ptr_is_null(site) == 0 and ptr_eq(load_ptr(site, 0), cls) != 0 and load_i32(site, 8) == _class_attr_cache_epoch():
    return site
entry = _attr_res_find_any(cls, name)
if ptr_is_null(entry) != 0 or load_i32(entry, 36) & asked != asked:
    return null()
if ptr_is_null(site) == 0:
    offset: int = 0
    while offset < _ATTR_RES_HEAD_SIZE:
        store_i64(site, offset, load_i64(entry, offset))
        offset = offset + 8
return entry
''',
    "_site_knows": '''
if pcc_gc_counts_alone() == 0 or ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
    return 0
tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
    return 0
if ptr_eq(load_ptr(site, 0), load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET)) == 0:
    return 0
return 1 if load_i32(site, 8) == _class_attr_cache_epoch() else 0
''',
    "_own_value_at_place": '''
own = _instance_dict_of(o, load_ptr(site, 0))
if ptr_is_null(own) != 0 or load_i32(own, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_DICT:
    return null()
return pcc_dict_value_at_place(own, load_ptr(site, _SITE_OWN_KEY), (load_i32(site, 36) >> 6) - 1)
''',
    "py_obj_getattr_at": '''
if _site_knows(o, site) != 0:
    kind: int = load_i32(site, 12)
    if kind == _ATTR_RES_FIELD:
        field = load_ptr(o, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(site, 16) * C_POINTER_SIZE)
        if is_tagged_int(field) != 0 or (ptr_is_null(field) == 0 and pcc_gc_retain_alone(field) != 0):
            return field
    elif kind == _ATTR_RES_DATA_DESCRIPTOR:
        return _property_read_at(o, name, site)
    elif load_i32(site, 36) >= 64:
        value = _own_value_at_place(o, site)
        if ptr_is_null(value) == 0:
            return value
    elif kind == _ATTR_RES_METHOD:
        if _nothing_own(o, name, site) != 0:
            return pcc_bind_function(load_ptr(site, 16), o, name)
    elif kind == _ATTR_RES_CLASS_ATTR:
        receiver = stack_alloc(C_POINTER_SIZE)
        function = pcc_class_wrapped_method_alone(o, name, site, receiver)
        if ptr_is_null(function) == 0:
            if ptr_is_null(load_ptr(receiver, 0)) == 0:
                return _classmethod_bind(load_ptr(site, 16), load_ptr(receiver, 0))
            py_incref(function)
            return function
return pcc_obj_getattr_by_record(o, name, site)
''',
    "_nothing_own": '''
own = _instance_dict_of(o, load_ptr(site, 0))
if ptr_is_null(own) != 0:
    return 1
return pcc_dict_lacks_name(own, name, load_i32(site, 32), load_i64(site, 24))
''',
    "py_obj_load_method_at": '''
if _site_knows(o, site) != 0:
    if load_i32(site, 12) == _ATTR_RES_METHOD and _nothing_own(o, name, site) != 0:
        method = load_ptr(site, 16)
        if pcc_gc_retain_alone(method) != 0:
            {method_write}
            return method
    elif load_i32(site, 36) >= 64:
        value = _own_value_at_place(o, site)
        if ptr_is_null(value) == 0:
            {own_write}
            return value
    elif load_i32(site, 12) == _ATTR_RES_CLASS_ATTR:
        receiver = stack_alloc(C_POINTER_SIZE)
        function = pcc_class_wrapped_method_alone(o, name, site, receiver)
        if ptr_is_null(function) == 0:
            {wrapped_write}
            if ptr_is_null(load_ptr(receiver, 0)) == 0:
                return _classmethod_bind(load_ptr(site, 16), load_ptr(receiver, 0))
            py_incref(function)
            return function
return pcc_obj_load_method_by_record(o, name, out_self, site)
''',
    "_wrapped_function_at": '''
value = load_ptr(site, 16)
if is_tagged_int(value) != 0 or load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET) != wrapper:
    return null()
function = load_ptr(value, offset)
if ptr_is_null(function) != 0 or is_tagged_int(function) != 0 or load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
    return null()
return function
''',
    "pcc_class_wrapped_method_alone": '''
if _site_knows(o, site) == 0 or load_i32(site, 12) != _ATTR_RES_CLASS_ATTR or _nothing_own(o, name, site) == 0:
    return null()
function = _wrapped_function_at(site, PY_TYPE_CLASSMETHOD, PYCLASSMETHODOBJECT_FUNC_OFFSET)
if ptr_is_null(function) == 0:
    store_ptr(receiver_out, 0, load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET))
    return function
store_ptr(receiver_out, 0, null())
return _wrapped_function_at(site, PY_TYPE_STATICMETHOD, PYSTATICMETHODOBJECT_FUNC_OFFSET)
''',
    "_property_function_at": '''
descriptor = load_ptr(site, 16)
if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_PROPERTY:
    return null()
function = load_ptr(descriptor, offset)
if ptr_is_null(function) != 0 or is_tagged_int(function) != 0 or load_i32(function, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_FUNC:
    return null()
return function
''',
    "_property_read_at": '''
getter = _property_function_at(site, PYPROPERTYOBJECT_FGET_OFFSET)
if ptr_is_null(getter) == 0:
    handled = stack_alloc(8)
    py_incref(o)
    result = pcc_func_call_one(getter, o, handled)
    if ptr_is_null(result) != 0 and load_i64(handled, 0) != 0:
        result = _descriptor_read_failed(o, load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET), name, null(), null())
        if ptr_is_null(result) != 0:
            pcc_attribute_error_context(o, name)
    py_decref(o)
    if load_i64(handled, 0) != 0:
        return result
return pcc_obj_getattr_by_record(o, name, site)
''',
    "_property_store_at": '''
setter = _property_function_at(site, PYPROPERTYOBJECT_FSET_OFFSET)
if ptr_is_null(setter) == 0:
    handled = stack_alloc(8)
    py_incref(o)
    py_incref(value)
    result = pcc_func_call_two(setter, o, value, handled)
    py_decref(value)
    py_decref(o)
    if load_i64(handled, 0) != 0:
        if ptr_is_null(result) != 0:
            return -1
        py_decref(result)
        return 0
return pcc_obj_setattr_by_record(o, name, value, site)
''',
    "_descriptor_call_get": '''
if _is_extension_value(descriptor):
    return _extension_descriptor_get(descriptor, obj, owner)
if ptr_is_null(descriptor) == 0:
    if is_tagged_int(descriptor) == 0:
        if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASSMETHOD:
            return _classmethod_bind(descriptor, owner)
        if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_STATICMETHOD:
            func = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYSTATICMETHODOBJECT_FUNC_OFFSET))
            py_incref(func)
            return func
        if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_PROPERTY:
            fget = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FGET_OFFSET))
            if ptr_eq(obj, global_load_ptr('py_None')) != 0:
                py_incref(descriptor)
                return descriptor
            if ptr_is_null(fget) != 0:
                _property_raise_missing(descriptor, obj, cstr(' object has no getter'))
                return null()
            return _descriptor_function_call(fget, 1, obj, null(), null(), cstr('property __get__'))
method = _descriptor_method(descriptor, cstr('__get__'), _SPECIAL_GET)
if ptr_is_null(method) != 0:
    return pcc_slot_descriptor_access(descriptor, obj, null(), 0)
return _descriptor_function_call(method, 3, descriptor, obj, owner, cstr('descriptor __get__'))
''',
    "_descriptor_call_set": '''
if _is_extension_value(descriptor):
    return pcc_capi_value_descr_set(descriptor, obj, value)
if ptr_is_null(descriptor) == 0:
    if is_tagged_int(descriptor) == 0:
        if load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_PROPERTY:
            fset = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYPROPERTYOBJECT_FSET_OFFSET))
            if ptr_is_null(fset) != 0:
                _property_raise_missing(descriptor, obj, cstr(' object has no setter'))
                return -1
            out = _descriptor_function_call(fset, 2, obj, value, null(), cstr('property __set__'))
            if ptr_is_null(out) != 0:
                return -1
            py_decref(out)
            return 0
method = _descriptor_method(descriptor, cstr('__set__'), _SPECIAL_SET)
if ptr_is_null(method) != 0:
    return _slot_descriptor_store(descriptor, obj, value, cstr('__set__'))
out = _descriptor_function_call(method, 3, descriptor, obj, value, cstr('descriptor __set__'))
if ptr_is_null(out) != 0:
    return -1
py_decref(out)
return 0
''',
    "_classmethod_bind": '''
if ptr_is_null(descriptor) != 0 or ptr_is_null(cls) != 0:
    return null()
if is_tagged_int(descriptor) != 0 or load_i32(descriptor, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASSMETHOD:
    return descriptor
func = pcc_gc_load_ptr(descriptor, ptr_add(descriptor, PYCLASSMETHODOBJECT_FUNC_OFFSET))
if ptr_is_null(func) != 0:
    return null()
name = null()
if _ptr_can_have_header(func) and load_i32(func, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_FUNC:
    name = load_ptr(func, 72)
return py_instance_bind_method(func, cls, name)
''',
}
#: Of the compiler: a call to an entry with a constant name gets bytes that no other call has.
ITS_OWN_BYTES = '''
index = module._call_sites
module._call_sites = index + 1
place = index % _CALL_SITES_PER_GLOBAL
storage = ArrayType(IntType(64), _CALL_SITES_PER_GLOBAL * CALL_SITE_BYTES // 8)
if place == 0:
    block = GlobalVariable(module, storage, '.pysites.' + str(index // _CALL_SITES_PER_GLOBAL))
    block.linkage = 'internal'
    block.initializer = Constant(storage, None)
    module._call_site_block = block
return module._call_site_block.gep([Constant(IntType(32), 0), Constant(IntType(32), place * CALL_SITE_BYTES // 8)])
'''
TWIN = "[name + '_at' for name in _SITE_KEEPERS]"
KNOWN = {
    "pcc_gc_counts_alone()": True, "ptr_is_null(o)": "(not address)", "is_tagged_int(o)": "(not address)", "tag != PY_TYPE_INSTANCE": "(not plain)",
    "tag < PY_TYPE_USER_CLASS_START": "below", "tag >= PY_TYPE_CEXT_TAG_BASE": "beyond",
    "ptr_eq(load_ptr(site, 0), load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET))": "same_class", "load_i32(site, 8) == _class_attr_cache_epoch()": "same_epoch",
}
#: Whether the instance has nothing of its own for the name: no dict, or for a method no such key in it.
NO_DICT = {"ptr_is_null(_instance_dict_of(o, load_ptr(site, 0)))": "bare", "load_i32(site, 12) != _ATTR_RES_FIELD": "(not field)"}
NOTHING_OWN = {"_nothing_own(o, name, site)": "bare"}
#: Of py_dict.py: 1 only where the probe found a free place for the name, and so no key that is equal.
LACKS_NAME = '''
if not _ptr_is_dict(d):
    return 0
insert_slot = stack_alloc(8)
if _dict_probe_fast0(d, text, 3, h, insert_slot, length) != -1:
    return 0
return 1 if load_i64(insert_slot, 0) >= 0 else 0
'''
TAG = "tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)"
QUESTIONS = ("address", "plain", "below", "beyond", "same_class", "same_epoch", "field", "method", "same_code", "free", "bare")


def calls(tree, name):
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call) and ast.unparse(node.func) == name]


def one_name_and_one_use(package):
    """Each call has its own bytes, and an entry is called in this way only with a constant name."""
    compiler, names = module_of(package, COMPILER), module_of(package, NAMES)
    functions = functions_in(compiler)
    given = {name: calls(function, "new_call_site") for name, function in functions.items() if calls(function, "new_call_site")}
    asked = [ast.unparse(node.test) for name in given for node in ast.walk(functions[name]) if isinstance(node, ast.If) and calls(node, "new_call_site")]
    keepers = next(item.value for item in names if isinstance(item, ast.Assign) and ast.unparse(item.targets[0]) == "_SITE_KEEPERS")
    return (
        lines(functions["new_call_site"].body) == texts(ITS_OWN_BYTES)
        and lines(functions["_is_constant_operand"].body) == ["return not value._ref.startswith('%')"]
        and set(given) == {"_irbuilder_call_from_args_list", "_irbuilder_call_direct_exact_fixed"} and all(len(found) == 1 for found in given.values())
        and sum("_is_constant_operand(" in text for text in asked) == 2
        and ast.literal_eval(keepers) == ("py_obj_getattr", "py_obj_load_method", "py_obj_setattr", "py_obj_method_has_native_entry")
        and "for name in _SITE_KEEPERS:\n        funcs[name].site_twin = funcs[name + '_at']" in "\n".join(ast.unparse(item) for item in names)
        and numbers_in(compiler)["CALL_SITE_BYTES"] == numbers_in(module_of(RUNTIME, SOURCE))["_SITE_OWN_KEY"] + 8
    )


def head_is_read(functions, numbers):
    """What a lookup reads of a record is in the bytes that a place has, and the name is not."""
    size, here = numbers["_ATTR_RES_HEAD_SIZE"], ("_attr_load_at", "_class_read_alone", "pcc_class_has_native_entry_alone", "pcc_class_attr_store_alone")
    offsets = {
        node.args[1].value for name in here for node in ast.walk(functions[name])
        if isinstance(node, ast.Call) and ast.unparse(node.func) in ("load_i32", "load_i64", "load_ptr") and ast.unparse(node.args[0]) in ("entry", "record")
    }
    return size == 40 == numbers["_SITE_OWN_KEY"] and max(offsets) < size and f"ptr_add(entry, {size})" in ast.unparse(functions["_attr_res_store"])


def nobody_else(root, functions):
    """Only _attr_res_at writes a record into a place, and _own_place_note, where a dict had the name, what attr_load.py has the text of. Each entry for no place is the same function, and no function asks at the place of another."""
    for name, (home, takes) in ENTRIES.items():
        if lines(functions_of(root, home)[name].body) != [f"return pcc_{name[3:]}_by_record({takes}, null())"]:
            return False
    stores = {
        name for name, function in functions.items() for node in ast.walk(function)
        if isinstance(node, ast.Call) and node.args and ast.unparse(node.args[0]) == "site" and ast.unparse(node.func).startswith(("store_", "atomic_", "mem"))
    }
    return stores == {"_attr_res_at", "_own_place_note"} and callers(functions, "_own_place_note") == {"_attr_load_at"}


def _receiver_writes(body):
    """Read the three successful returns, including an omitted receiver store."""
    effects = (("store_ptr(out_self, 0, o)", "True"),
               ("store_ptr(out_self, 0, null())", "False"), ("", "previous"))
    template = TEXTS["py_obj_load_method_at"]
    actual = lines(body)
    for method_write, bound in effects:
        for own_write, own in effects:
            for wrapped_write, wrapped in effects:
                if actual == texts(template.format(method_write=method_write, own_write=own_write, wrapped_write=wrapped_write)):
                    return bound, own, wrapped
    raise Unsupported("py_obj_load_method_at")


def translate(root=RUNTIME, package=PACKAGE):
    module = module_of(root, SOURCE)
    functions, numbers = functions_in(module), numbers_in(module_of(root, CONSTANTS), module)
    for name, wanted in TEXTS.items():
        if name == "py_obj_load_method_at":
            bound_receiver, own_receiver, wrapped_receiver = _receiver_writes(functions[name].body)
        elif lines(functions[name].body) != texts(wanted):
            raise Unsupported(name)
    if lines(functions_in(module_of(root, DICTS))["pcc_dict_lacks_name"].body) != texts(LACKS_NAME):
        raise Unsupported("pcc_dict_lacks_name")
    entry = Ways(functions, {
        **KNOWN, **NOTHING_OWN, "load_i32(site, 12) == _ATTR_RES_METHOD": "method", "ptr_eq(load_ptr(method, 56), entry)": "same_code", "ptr_is_null(load_ptr(method, 80))": "free",
    }, {}, quiet=(TAG, "method = load_ptr(site, 16)"), into=("_site_knows",), stops={
        "return pcc_obj_method_has_native_entry_by_record(o, name, entry, site)": ("declined", None),
    })
    store = Ways(functions, {
        **KNOWN, **NO_DICT, "pcc_gc_store_alone(ptr_add(o, PYINSTANCEOBJECT_FIELDS_OFFSET + load_i64(site, 16) * C_POINTER_SIZE), value)": (True, "Put()"),
    }, {}, quiet=(TAG,), into=("_site_knows",), stops={
        "return pcc_obj_setattr_by_record(o, name, value, site)": ("declined", None), "return _property_store_at(o, name, value, site)": ("declined", None),
    })
    text = MODEL.format(
        own=one_name_and_one_use(package), head=head_is_read(functions, numbers), only=nobody_else(root, functions),
        bound_receiver=bound_receiver, own_receiver=own_receiver, wrapped_receiver=wrapped_receiver,
    )
    text += written("entry_at", "``py_obj_method_has_native_entry_at``, up to where the record decides.", entry.write(
        "py_obj_method_has_native_entry_at", {"1": "True", "'declined'": "False"}), QUESTIONS)
    text += written("store_at", "``py_obj_setattr_at``, up to where the record decides.", store.write(
        "py_obj_setattr_at", {"0": "True", "'declined'": "False"}), QUESTIONS).replace("list[Event]", "list[Stored]")
    entry.nothing_left()
    store.nothing_left()
    return text


MODEL = '''"""How a place of a compiled program keeps the record of an attribute, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_attr_site``. Do not edit: change the
runtime and write it again. ``known``: the process has one thread, the object is
an instance and the place has the record of its class and of this epoch, which
is what ``address`` to ``same_epoch`` say for the other two entries; ``bare``: the
instance has no dict, or, for a method, a lookup in it finds nothing of that name. The questions of an entry are those of ``lone_field_source.py``.
"""
from __future__ import annotations

from dataclasses import dataclass

from pcc.proof.attr_load_source import Answer, Bound, ClassValue, Field, FieldValue, Function, Kind, Method, OtherKind, OwnValue, Undecided
from pcc.proof.lone_field_source import Event
from pcc.proof.lone_store_source import Event as Stored, Put
from pcc.proof.prelude import And, Both
from pcc.proof.runtime import Bool, Data


def kept(same_class: Bool, same_epoch: Bool) -> Bool:
    """``_attr_res_at`` and ``_site_knows``: whether the bytes of the place answer."""
    return same_class and same_epoch


def field_at(known: Bool, kind: Kind, bound: Bool, counted: Bool) -> Answer:
    """``py_obj_getattr_at``, up to where the record decides."""
    if known:
        match kind:
            case Field():
                return FieldValue() if bound and counted else Undecided()
            case _:
                return Undecided()
    return Undecided()


def asks_own(kind: Kind) -> Bool:
    """``_attr_load_at``: whether a record of this kind lets the instance's own dict answer. A place notes an entry only there."""
    match kind:
        case Field():
            return False
        case OtherKind():
            return False
        case _:
            return True


def own_at(known: Bool, noted: Bool, there: Bool) -> Answer:
    """``py_obj_getattr_at`` and ``py_obj_load_method_at`` with ``_own_value_at_place``, where neither a field nor a method
    answers. ``there``: the noted entry of the instance's dict has the name, and its value could be counted."""
    return (OwnValue() if there else Undecided()) if known and noted else Undecided()


def receiver_after_hit(previous: Bool, class_method: Bool, wrapped: Bool) -> Bool:
    """Whether out_self is set after each successful return in py_obj_load_method_at. ``wrapped``: by a classmethod or a
    staticmethod, whose callable has its first argument already or takes none."""
    return {wrapped_receiver} if wrapped else ({bound_receiver} if class_method else {own_receiver})


class Wrapper(Data):
    """What the class has for the name."""


@dataclass(frozen=True)
class OfClass(Wrapper):
    """A classmethod."""


@dataclass(frozen=True)
class OfNobody(Wrapper):
    """A staticmethod."""


@dataclass(frozen=True)
class OfGetter(Wrapper):
    """A property."""


@dataclass(frozen=True)
class AnotherValue(Wrapper):
    pass


class Callee(Data):
    """Which function is called, and what comes before the arguments."""


@dataclass(frozen=True)
class WithClass(Callee):
    """The one in the wrapper, with the class of the instance."""


@dataclass(frozen=True)
class Unbound(Callee):
    """The one in the wrapper, with nothing."""


@dataclass(frozen=True)
class WithInstance(Callee):
    """The getter or the setter of the property, with the instance and for a store the value."""


@dataclass(frozen=True)
class ByLookup(Callee):
    """What the lookup from the record says; nothing has happened."""


def wrapped_at(known: Bool, kind: Kind, bare: Bool, wrapper: Wrapper, function: Bool) -> Callee:
    """``pcc_class_wrapped_method_alone``, for a method that is called or only read. ``function``: the wrapper has a
    function of the program."""
    if known and bare:
        match kind:
            case ClassValue(_):
                match wrapper:
                    case OfClass():
                        return WithClass() if function else ByLookup()
                    case OfNobody():
                        return Unbound() if function else ByLookup()
                    case _:
                        return ByLookup()
            case _:
                return ByLookup()
    return ByLookup()


def property_at(known: Bool, described: Bool, wrapper: Wrapper, function: Bool, takes: Bool) -> Callee:
    """``py_obj_getattr_at`` and ``py_obj_setattr_at`` with ``_property_read_at`` and ``_property_store_at``. ``described``:
    the record has a data descriptor; ``takes``: the function was called with these values and no others."""
    if known and described:
        match wrapper:
            case OfGetter():
                return WithInstance() if function and takes else ByLookup()
            case _:
                return ByLookup()
    return ByLookup()


def descriptor_calls(wrapper: Wrapper, there: Bool) -> Callee:
    """``_descriptor_call_get`` and ``_descriptor_call_set``, which the lookup asks for what the class has. ``there``: the
    wrapper has something to call."""
    match wrapper:
        case OfClass():
            return WithClass() if there else ByLookup()
        case OfNobody():
            return Unbound() if there else ByLookup()
        case OfGetter():
            return WithInstance() if there else ByLookup()
        case AnotherValue():
            return ByLookup()


def method_at(known: Bool, kind: Kind, bare: Bool, counted: Bool) -> Answer:
    """``py_obj_load_method_at``, up to where the record decides."""
    if known:
        match kind:
            case Method():
                return Function() if bare and counted else Undecided()
            case _:
                return Undecided()
    return Undecided()


def bound_at(known: Bool, kind: Kind, bare: Bool, made: Bool) -> Answer:
    """``py_obj_getattr_at`` for a method. ``made``: there was memory for it; without, the exception is that of the lookup."""
    if known:
        match kind:
            case Method():
                return Bound() if bare and made else Undecided()
            case _:
                return Undecided()
    return Undecided()


def a_call_has_its_own_bytes() -> Bool:
    """The compiler gives each call other bytes, and only one with a constant name."""
    return {own}


def the_head_has_what_a_lookup_reads() -> Bool:
    return {head}


def nobody_else_writes() -> Bool:
    """The bytes of a place are written only with the head of a record that the table has for this class and name, and with
    the entry in which the dict of an instance of that class had the name."""
    return {only}
'''


if __name__ == "__main__":
    sys.stdout.write(translate())
