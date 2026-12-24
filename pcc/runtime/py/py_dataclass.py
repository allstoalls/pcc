"""dataclasses.replace() and the generated repr and docstring of compiled
dataclasses.

A compiled dataclass publishes two texts. ``__pcc_dataclass_fields__`` lists
its fields, inherited ones too, as ``name:flags`` (pipeline_exports.py's
dataclass_field_flags) separated by commas. ``__pcc_dataclass_types__`` has a
line ``name<TAB>annotation`` for each field its own body declares, and a
line ``__init__<TAB>parameters`` when it defines the constructor itself
(dataclass_bodies.py).
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    PY_TYPE_INSTANCE, PY_TYPE_USER_CLASS_START, PYCLASSOBJECT_MRO_OFFSET, PYCLASSOBJECT_N_MRO_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr, global_load_ptr, is_tagged_int, load_i8, load_i32, load_ptr, null, ptr_add, ptr_eq, ptr_is_null, stack_alloc, strlen,
)

pcc_class_own_member = extern("pcc_class_own_member", (c_ptr, c_ptr), c_int64)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_class_attrs_dict = extern("py_class_attrs_dict", (c_ptr, c_int64), c_ptr)
py_class_getattr = extern("py_class_getattr", (c_ptr, c_ptr), c_ptr)
py_compiled_module_import_by_name = extern("py_compiled_module_import_by_name", (c_ptr,), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_update = extern("py_dict_update", (c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_repr_enter = extern("py_repr_enter", (c_ptr, c_ptr), c_int64)
py_repr_leave = extern("py_repr_leave", (c_ptr,), c_void)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)

_TYPE_ERROR = 3  # PY_EXC_TYPEERROR


def _text(text):
    return py_str_new(text, strlen(text))


def _joined(head, tail):
    """``head + tail``, taking over both; NULL if either is."""
    if ptr_is_null(head) != 0 or ptr_is_null(tail) != 0:
        if ptr_is_null(head) == 0:
            py_decref(head)
        if ptr_is_null(tail) == 0:
            py_decref(tail)
        return null()
    result = py_str_concat(head, tail)
    py_decref(head)
    py_decref(tail)
    return result


def _raise_type_error(message) -> None:
    """Raise TypeError(message), taking over ``message``."""
    if ptr_is_null(message) == 0:
        py_raise_owned(py_exc_new_with_value(_TYPE_ERROR, message))
        py_decref(message)


def _name_end(spec, start: int) -> int:
    end: int = start
    while load_i8(spec, end) != 0 and load_i8(spec, end) != 58 and load_i8(spec, end) != 44:  # : ,
        end = end + 1
    return end


def _item_end(spec, start: int) -> int:
    end: int = start
    while load_i8(spec, end) != 0 and load_i8(spec, end) != 44:
        end = end + 1
    return end


def _has_flag(spec, start: int, end: int, flag: int) -> int:
    index: int = start
    while index < end:
        if load_i8(spec, index) == flag:
            return 1
        index = index + 1
    return 0


def _own_text(cls, name):
    """NEW text attribute of ``cls`` itself, not of a base, or NULL."""
    attrs = py_class_attrs_dict(cls, 0)
    if ptr_is_null(attrs) != 0:
        return null()
    key = _text(name)
    if ptr_is_null(key) != 0:
        return null()
    value = py_dict_get(attrs, key)
    py_decref(key)
    return value


def _fill_from_instance(obj, spec, kwargs) -> int:
    """Add the constructor arguments that ``kwargs`` lacks: 0, or -1."""
    start: int = 0
    while load_i8(spec, start) != 0:
        name_end: int = _name_end(spec, start)
        end: int = _item_end(spec, start)
        # A ClassVar (x) is no field.
        if _has_flag(spec, name_end, end, 120) == 0:
            name = py_str_new(ptr_add(spec, start), name_end - start)
            if ptr_is_null(name) != 0:
                return -1
            given = py_dict_get(kwargs, name)
            supplied: int = 1 if ptr_is_null(given) == 0 else 0
            if supplied != 0:
                py_decref(given)
            if _has_flag(spec, name_end, end, 105) != 0:  # i
                if supplied != 0:
                    message = _joined(_joined(_text(cstr("field ")), name), _text(cstr(
                        " is declared with init=False, it cannot be specified with replace()")))
                    _raise_type_error(message)
                    return -1
            elif supplied == 0:
                # An InitVar (v) without a default (d) has no value to copy.
                if (_has_flag(spec, name_end, end, 118) != 0
                        and _has_flag(spec, name_end, end, 100) == 0):
                    shown = py_obj_repr(name)
                    py_decref(name)
                    message = _joined(_joined(_text(cstr("InitVar ")), shown), _text(cstr(
                        " must be specified with replace()")))
                    _raise_type_error(message)
                    return -1
                value = py_obj_getattr(obj, py_str_utf8(name))
                if ptr_is_null(value) != 0:
                    py_decref(name)
                    return -1
                py_dict_set(kwargs, name, value)
                py_decref(value)
            py_decref(name)
        start = end
        if load_i8(spec, start) == 44:
            start = start + 1
    return -1 if py_err_occurred() != 0 else 0


def _replace(obj, kwargs):
    """``dataclasses.replace(obj, **kwargs)``, completing ``kwargs`` in place."""
    fields = null()
    if is_tagged_int(obj) == 0:
        tag: int = load_i32(obj, PYOBJECTHEADER_TYPE_TAG_OFFSET)
        if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
            fields = _published_fields(obj)
    if ptr_is_null(fields) != 0:
        if py_err_occurred() == 0:
            _raise_type_error(_text(cstr("replace() should be called on dataclass instances")))
        return null()
    status: int = _fill_from_instance(obj, py_str_utf8(fields), kwargs)
    py_decref(fields)
    if status != 0:
        return null()
    cls = py_obj_getattr(obj, cstr("__class__"))
    args = py_tuple_new(0)
    result = null()
    if ptr_is_null(cls) == 0 and ptr_is_null(args) == 0:
        result = py_obj_call(cls, args, kwargs)
    if ptr_is_null(cls) == 0:
        py_decref(cls)
    if ptr_is_null(args) == 0:
        py_decref(args)
    return result


def _published_fields(obj):
    """NEW field list of an instance's class or its nearest base, or NULL."""
    cls = pcc_gc_load_ptr(obj, ptr_add(obj, PYINSTANCEOBJECT_CLS_OFFSET))
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        base = pcc_gc_load_ptr(cls, ptr_add(mro, index * 8))
        found = _own_text(base, cstr("__pcc_dataclass_fields__")) if ptr_is_null(base) == 0 else null()
        if ptr_is_null(found) == 0:
            return found
        index = index + 1
    return null()


@c_abi_export("py_dataclass_replace")
def py_dataclass_replace(obj, count: int, names, values):
    kwargs = py_dict_new()
    if ptr_is_null(kwargs) != 0:
        return null()
    index: int = 0
    while index < count:
        name = _text(load_ptr(names, index * 8))
        if ptr_is_null(name) != 0:
            py_decref(kwargs)
            return null()
        py_dict_set(kwargs, name, load_ptr(values, index * 8))
        py_decref(name)
        index = index + 1
    result = _replace(obj, kwargs)
    py_decref(kwargs)
    return result


@c_abi_export("py_dataclass_replace_from_dict")
def py_dataclass_replace_from_dict(obj, overrides):
    kwargs = py_dict_new()
    if ptr_is_null(kwargs) != 0:
        return null()
    py_dict_update(kwargs, overrides)
    result = null()
    if py_err_occurred() == 0:
        result = _replace(obj, kwargs)
    py_decref(kwargs)
    return result


def _with_module(owner, text, length: int):
    """NEW annotation text with ``owner``'s module before each of its classes."""
    result = _text(cstr(""))
    start: int = 0
    index: int = 0
    while index < length:
        if load_i8(text, index) == 1:
            result = _joined(result, py_str_new(ptr_add(text, start), index - start))
            result = _joined(result, py_class_getattr(owner, cstr("__module__")))
            result = _joined(result, _text(cstr(".")))
            start = index + 1
        index = index + 1
    return _joined(result, py_str_new(ptr_add(text, start), length - start))


def _annotation(cls, name, name_length: int):
    """NEW text of the field's annotation in the class that declares it, or
    NULL if the compiler could not write it."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * 8))
        types = _own_text(owner, cstr("__pcc_dataclass_types__")) if ptr_is_null(owner) == 0 else null()
        if ptr_is_null(types) == 0:
            text = py_str_utf8(types)
            start: int = 1 if load_i8(text, 0) == 33 else 0  # !
            while load_i8(text, start) != 0:
                end: int = start
                while load_i8(text, end) != 0 and load_i8(text, end) != 10:
                    end = end + 1
                same: int = 1 if start + name_length < end and load_i8(text, start + name_length) == 9 else 0
                step: int = 0
                while same != 0 and step < name_length:
                    if load_i8(text, start + step) != load_i8(name, step):
                        same = 0
                    step = step + 1
                if same != 0:
                    begin: int = start + name_length + 1
                    shown = null()
                    if load_i8(text, begin) != 63 or end != begin + 1:  # ?
                        shown = _with_module(owner, ptr_add(text, begin), end - begin)
                    py_decref(types)
                    return shown
                start = end + 1 if load_i8(text, end) != 0 else end
            py_decref(types)
        index = index + 1
    return null()


def _parameter(cls, spec, start: int, name_end: int, end: int):
    """NEW ``name: annotation = default`` of one constructor argument."""
    result = _joined(py_str_new(ptr_add(spec, start), name_end - start), _text(cstr(": ")))
    result = _joined(result, _annotation(cls, ptr_add(spec, start), name_end - start))
    if ptr_is_null(result) != 0:
        return null()
    if _has_flag(spec, name_end, end, 102) != 0:  # f
        return _joined(result, _text(cstr(" = <factory>")))
    if _has_flag(spec, name_end, end, 100) != 0:  # d
        name = py_str_new(ptr_add(spec, start), name_end - start)
        value = py_class_getattr(cls, py_str_utf8(name)) if ptr_is_null(name) == 0 else null()
        shown = py_obj_repr(value) if ptr_is_null(value) == 0 else null()
        if ptr_is_null(name) == 0:
            py_decref(name)
        if ptr_is_null(value) == 0:
            py_decref(value)
        result = _joined(_joined(result, _text(cstr(" = "))), shown)
    return result


@c_abi_export("py_dataclass_repr")
def py_dataclass_repr(obj, names):
    """NEW ``C(a=1, b=2)`` of the fields that ``names`` lists with commas;
    ``...`` for an object inside its own repr (reprlib.recursive_repr)."""
    record = stack_alloc(16)
    if py_repr_enter(record, obj) == 0:
        return py_str_new(cstr("..."), 3)
    result = null()
    cls = py_obj_getattr(obj, cstr("__class__"))
    if ptr_is_null(cls) == 0:
        result = py_obj_getattr(cls, cstr("__qualname__"))
        py_decref(cls)
    result = _joined(result, _text(cstr("(")))
    text = py_str_utf8(names)
    start: int = 0
    while load_i8(text, start) != 0 and ptr_is_null(result) == 0:
        end: int = start
        while load_i8(text, end) != 0 and load_i8(text, end) != 44:
            end = end + 1
        if start != 0:
            result = _joined(result, _text(cstr(", ")))
        name = py_str_new(ptr_add(text, start), end - start)
        value = null()
        if ptr_is_null(name) == 0:
            value = py_obj_getattr(obj, py_str_utf8(name))
        shown = null()
        if ptr_is_null(value) == 0:
            shown = py_obj_repr(value)
            py_decref(value)
        result = _joined(_joined(_joined(result, name), _text(cstr("="))), shown)
        start = end
        if load_i8(text, end) != 0:
            start = end + 1
    result = _joined(result, _text(cstr(")")))
    py_repr_leave(record)
    return result


@c_abi_export("py_dataclass_doc")
def py_dataclass_doc(cls):
    """NEW docstring that ``cls`` generates, or NULL when it is no dataclass,
    or its signature has a part that the compiler cannot write."""
    types = _own_text(cls, cstr("__pcc_dataclass_types__"))
    if ptr_is_null(types) != 0:
        return null()
    generated: int = 1 if load_i8(py_str_utf8(types), 0) != 33 else 0
    py_decref(types)
    fields = _own_text(cls, cstr("__pcc_dataclass_fields__"))
    if ptr_is_null(fields) != 0:
        return null()
    if generated == 0:
        py_decref(fields)
        shown = _annotation(cls, cstr("__init__"), 8)
        if ptr_is_null(shown) != 0:
            return null()
        own = _joined(py_class_getattr(cls, cstr("__name__")), _text(cstr("(")))
        return _joined(_joined(own, shown), _text(cstr(")")))
    spec = py_str_utf8(fields)
    result = _joined(py_class_getattr(cls, cstr("__name__")), _text(cstr("(")))
    written: int = 0
    keyword: int = 0
    while keyword < 2:
        starred: int = 0
        start: int = 0
        while load_i8(spec, start) != 0 and ptr_is_null(result) == 0:
            name_end: int = _name_end(spec, start)
            end: int = _item_end(spec, start)
            if (_has_flag(spec, name_end, end, 120) == 0 and _has_flag(spec, name_end, end, 105) == 0
                    and _has_flag(spec, name_end, end, 107) == keyword):  # x i k
                if written != 0:
                    result = _joined(result, _text(cstr(", ")))
                if keyword != 0 and starred == 0:
                    result = _joined(result, _text(cstr("*, ")))
                    starred = 1
                result = _joined(result, _parameter(cls, spec, start, name_end, end))
                written = 1
            start = end + 1 if load_i8(spec, end) != 0 else end
        keyword = keyword + 1
    py_decref(fields)
    return _joined(result, _text(cstr(")")))


@c_abi_export("pcc_dataclass_fields")
def pcc_dataclass_fields(cls, stored, name, reader):
    """NEW ``cls.__dataclass_fields__``, or ``cls.__dataclass_params__``, as
    ``name``. The dataclasses module makes a compiled dataclass's objects from
    its text when they are first read, with its function ``reader``, and keeps
    them in the class. ``stored`` (NEW, or NULL) is what the class namespaces
    hold: it answers for another class, for one whose objects are made, and
    when the program does not have the module."""
    n_mro: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    spec = null()
    while index < n_mro and ptr_is_null(spec) != 0:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * 8))
        if ptr_is_null(stored) == 0 and pcc_class_own_member(owner, name) != 0:
            return stored
        spec = _own_text(owner, cstr("__pcc_dataclass_fields__"))
        index = index + 1
    if ptr_is_null(spec) != 0:
        return stored
    py_decref(spec)
    module = py_compiled_module_import_by_name(cstr("dataclasses"))
    if ptr_is_null(module) != 0:
        return stored
    function = py_obj_getattr(module, reader)
    py_decref(module)
    found = null()
    arguments = py_tuple_new(1)
    if ptr_is_null(function) == 0 and ptr_is_null(arguments) == 0:
        py_tuple_set_item(arguments, 0, cls)
        found = py_obj_call(function, arguments, null())
    if ptr_is_null(function) == 0:
        py_decref(function)
    if ptr_is_null(arguments) == 0:
        py_decref(arguments)
    if ptr_is_null(found) == 0 and ptr_eq(found, global_load_ptr("py_None")) != 0:
        py_decref(found)
        return stored
    if ptr_is_null(stored) == 0:
        py_decref(stored)
    return found
