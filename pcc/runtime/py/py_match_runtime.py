"""The parts of ``match`` that need more than a comparison.

The parser turns a match statement into a chain of ``if`` (py_parse.py,
_parse_match). The conditions of a sequence, a mapping and a class pattern
call the functions here:
https://docs.python.org/3/reference/compound_stmts.html#patterns.

CPython marks the classes whose instances are sequences or mappings for a
pattern with a type flag. Here the class word that also tells what may hook an
attribute store (py_class.py) holds the mark. collections.abc.Sequence and
Mapping carry it, and what is registered with them gets it.
"""

__pcc_runtime_port__ = True

from pcc.extern import extern, c_abi_export, c_ptr, c_int64, c_void
from pcc.runtime.py.py_abi_constants import (
    PYCLASSOBJECT_MRO_OFFSET,
    PYCLASSOBJECT_N_MRO_OFFSET,
    PYCLASSOBJECT_STORE_HOOKS_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PYOBJECTHEADER_TYPE_TAG_OFFSET,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_TYPE_BOOL,
    PY_TYPE_BYTEARRAY,
    PY_TYPE_BYTES,
    PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_CLASS,
    PY_TYPE_DICT,
    PY_TYPE_FLOAT,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_LIST,
    PY_TYPE_MEMORYVIEW,
    PY_TYPE_SET,
    PY_TYPE_STR,
    PY_TYPE_TUPLE,
    PY_TYPE_USER_CLASS_START,
)
from pcc.unsafe import (
    atomic_load_i32,
    atomic_rmw_i32,
    cstr,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_ptr,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
)

C_POINTER_SIZE = 8

pcc_capi_is_type_object_value = extern("pcc_capi_is_type_object_value", (c_ptr,), c_int64)
pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
py_builtin_len = extern("py_builtin_len", (c_ptr,), c_int64)
py_builtin_type_class_tag = extern("py_builtin_type_class_tag", (c_ptr,), c_int64)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_del = extern("py_dict_del", (c_ptr, c_ptr), c_int64)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_update_mapping = extern("py_dict_update_mapping", (c_ptr, c_ptr), c_int64)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
py_obj_eq = extern("py_obj_eq", (c_ptr, c_ptr), c_int64)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_getattr_maybe = extern("py_obj_getattr_maybe", (c_ptr, c_ptr), c_ptr)
py_obj_getitem_i64 = extern("py_obj_getitem_i64", (c_ptr, c_int64), c_ptr)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_range_is = extern("py_range_is", (c_ptr,), c_int64)
py_runtime_error_if_unset = extern("py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_eq = extern("py_str_eq", (c_ptr, c_ptr), c_int64)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
strlen = extern("strlen", (c_ptr,), c_int64)

_EXC_VALUE_ERROR = 2
_EXC_TYPE_ERROR = 3
_EXC_ATTRIBUTE_ERROR = 6

# What an object is for a pattern. The marks are these numbers times 16.
_SEQUENCE = 1
_MAPPING = 2
_ITSELF = 4
_KIND_SHIFT = 4


@c_abi_export("py_class_mark_pattern_kind")
def py_class_mark_pattern_kind(cls, kind: int) -> None:
    """Instances of ``cls`` are sequences (1) or mappings (2) from now on, or
    a positional class pattern stands for the instance itself (4)."""
    if kind == _SEQUENCE or kind == _MAPPING or kind == _ITSELF:
        atomic_rmw_i32("or", cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, kind << _KIND_SHIFT, "relaxed")


def _marked_kind(cls) -> int:
    marks: int = atomic_load_i32(cls, PYCLASSOBJECT_STORE_HOOKS_OFFSET, "relaxed") >> _KIND_SHIFT
    if (marks & _SEQUENCE) != 0:
        return _SEQUENCE
    return marks & _MAPPING


@c_abi_export("py_class_pattern_kind")
def py_class_pattern_kind(cls) -> int:
    """1 when instances of ``cls`` are sequences for a pattern, 2 for
    mappings, else 0: the first class of the MRO that is either decides."""
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        if ptr_is_null(owner) == 0:
            kind: int = _marked_kind(owner)
            if kind != 0:
                return kind
            tag: int = py_builtin_type_class_tag(owner)
            if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
                return _SEQUENCE
            if tag == PY_TYPE_DICT:
                return _MAPPING
        index = index + 1
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        return _MAPPING
    return 0


def _kind_of(o) -> int:
    if is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, PYOBJECTHEADER_TYPE_TAG_OFFSET)
    if tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE or tag == PY_TYPE_MEMORYVIEW:
        return _SEQUENCE
    if tag == PY_TYPE_DICT:
        return _MAPPING
    if tag == PY_TYPE_INSTANCE or (tag >= PY_TYPE_USER_CLASS_START and tag < PY_TYPE_CEXT_TAG_BASE):
        if py_range_is(o) != 0:
            return _SEQUENCE
        cls = pcc_gc_load_ptr(o, ptr_add(o, PYINSTANCEOBJECT_CLS_OFFSET))
        if ptr_is_null(cls) == 0:
            return py_class_pattern_kind(cls)
        return 0
    return py_range_is(o)


def _no_match():
    """A NEW reference to None."""
    none = global_load_ptr("py_None")
    py_incref(none)
    return none


# ---- messages ------------------------------------------------------------------


def _say(message, part):
    """``message + part``, which take over the operands; NULL on failure."""
    if ptr_is_null(message) != 0:
        if ptr_is_null(part) == 0:
            py_decref(part)
        return null()
    if ptr_is_null(part) != 0:
        py_decref(message)
        return null()
    joined = py_str_concat(message, part)
    py_decref(message)
    py_decref(part)
    return joined


def _text(literal):
    return py_str_new(literal, strlen(literal))


def _number(value: int):
    boxed = py_int_from_i64(value)
    shown = py_obj_str(boxed)
    py_decref(boxed)
    return shown


def _class_name(cls):
    return py_obj_getattr(cls, cstr("__name__"))


def _raise_message(kind: int, message) -> None:
    if ptr_is_null(message) != 0:
        return
    error = py_exc_new_with_value(kind, message)
    py_decref(message)
    py_raise_owned(error)


# ---- sequences and mappings ----------------------------------------------------


@c_abi_export("py_match_sequence")
def py_match_sequence(subject, count: int, or_longer: int) -> int:
    """Whether ``subject`` is a sequence with ``count`` items, or at least that
    many: 1 or 0, -1 with an exception."""
    if _kind_of(subject) != _SEQUENCE:
        return 0
    if count == 0 and or_longer != 0:
        return 1
    length: int = py_builtin_len(subject)
    if length < 0:
        return -1
    if length == count:
        return 1
    return 1 if or_longer != 0 and length > count else 0


@c_abi_export("py_match_mapping")
def py_match_mapping(subject, count: int) -> int:
    """Whether ``subject`` is a mapping with at least ``count`` items: 1 or 0,
    -1 with an exception."""
    if _kind_of(subject) != _MAPPING:
        return 0
    if count == 0:
        return 1
    length: int = py_builtin_len(subject)
    if length < 0:
        return -1
    return 1 if length >= count else 0


@c_abi_export("py_match_unpack")
def py_match_unpack(subject, before: int, after: int):
    """The first ``before`` items of a sequence, a list of those a star
    takes, and the last ``after`` ones: a NEW tuple, or NULL."""
    length: int = py_builtin_len(subject)
    if length < 0:
        return null()
    taken: int = length - before - after
    if taken < 0:
        # The sequence shrank after its length was checked. Reading an item
        # that is gone raises its IndexError.
        taken = 0
    parts = py_tuple_new(before + 1 + after)
    if ptr_is_null(parts) != 0:
        return null()
    middle = py_list_new(taken)
    if ptr_is_null(middle) != 0:
        py_decref(parts)
        return null()
    py_tuple_set_item(parts, before, middle)
    index: int = 0
    count: int = before + taken + after
    while index < count:
        item = py_obj_getitem_i64(subject, index)
        if ptr_is_null(item) != 0:
            py_runtime_error_if_unset(cstr("match"), cstr("an item is missing"))
            py_decref(middle)
            py_decref(parts)
            return null()
        if index < before:
            py_tuple_set_item(parts, index, item)
        elif index < before + taken:
            py_list_append(middle, item)
        else:
            py_tuple_set_item(parts, index - taken + 1, item)
        py_decref(item)
        index = index + 1
    py_decref(middle)
    return parts


def _check_distinct(keys, count: int) -> int:
    """0, or -1 with the error for a key that stands twice in the pattern."""
    index: int = 1
    while index < count:
        key = py_tuple_get(keys, index)
        other: int = 0
        same: int = 0
        while other < index and same == 0:
            earlier = py_tuple_get(keys, other)
            same = py_obj_eq(key, earlier)
            py_decref(earlier)
            other = other + 1
        if same > 0 and py_err_occurred() == 0:
            message = _say(_text(cstr("mapping pattern checks duplicate key (")), py_obj_repr(key))
            _raise_message(_EXC_VALUE_ERROR, _say(message, _text(cstr(")"))))
        py_decref(key)
        if py_err_occurred() != 0:
            return -1
        index = index + 1
    return 0


def _get(subject, get, key, missing):
    """``subject.get(key, missing)``: a NEW reference, or NULL when the key
    is missing or with an exception. ``get`` is NULL for a dict."""
    if ptr_is_null(get) != 0:
        return py_dict_get(subject, key)
    args = py_tuple_new(2)
    if ptr_is_null(args) != 0:
        return null()
    py_tuple_set_item(args, 0, key)
    py_tuple_set_item(args, 1, missing)
    value = py_obj_call(get, args, null())
    py_decref(args)
    if ptr_is_null(value) != 0:
        py_runtime_error_if_unset(cstr("match"), cstr("get() failed without an exception"))
        return null()
    if ptr_eq(value, missing) != 0:
        py_decref(value)
        return null()
    return value


def _get_all(subject, keys, count: int, get, missing):
    values = py_tuple_new(count)
    index: int = 0
    while index < count and ptr_is_null(values) == 0:
        key = py_tuple_get(keys, index)
        value = _get(subject, get, key, missing)
        py_decref(key)
        if ptr_is_null(value) != 0:
            py_decref(values)
            return null() if py_err_occurred() != 0 else _no_match()
        py_tuple_set_item(values, index, value)
        py_decref(value)
        index = index + 1
    return values


@c_abi_export("py_match_keys")
def py_match_keys(subject, keys):
    """A NEW tuple of the mapping's values for ``keys``, None when one is
    missing, or NULL with an exception."""
    count: int = py_tuple_len(keys)
    if _check_distinct(keys, count) != 0:
        return null()
    if load_i32(subject, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_DICT:
        return _get_all(subject, keys, count, null(), null())
    get = py_obj_getattr(subject, cstr("get"))
    if ptr_is_null(get) != 0:
        return null()
    missing = py_list_new(0)
    result = null()
    if ptr_is_null(missing) == 0:
        result = _get_all(subject, keys, count, get, missing)
        py_decref(missing)
    py_decref(get)
    return result


@c_abi_export("py_match_rest")
def py_match_rest(subject, keys):
    """A NEW dict of the mapping's items without ``keys``, or NULL."""
    rest = py_dict_new()
    if ptr_is_null(rest) != 0:
        return null()
    if py_dict_update_mapping(rest, subject) != 0 or py_err_occurred() != 0:
        py_decref(rest)
        return null()
    count: int = py_tuple_len(keys)
    index: int = 0
    while index < count:
        key = py_tuple_get(keys, index)
        py_dict_del(rest, key)
        py_decref(key)
        if py_err_occurred() != 0:
            py_decref(rest)
            return null()
        index = index + 1
    return rest


# ---- classes -------------------------------------------------------------------


@c_abi_export("py_match_type")
def py_match_type(cls) -> int:
    """1 when ``cls`` is a class, else -1 with CPython's TypeError."""
    if is_tagged_int(cls) == 0:
        if load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) == PY_TYPE_CLASS:
            return 1
        if pcc_capi_is_type_object_value(cls) != 0:
            return 1
    py_raise_owned(py_exc_new(_EXC_TYPE_ERROR, cstr("class pattern must refer to a class")))
    return -1


def _matches_itself(cls) -> int:
    """Whether one positional pattern stands for the subject itself: the
    builtin types that CPython gives this meaning, and their subclasses."""
    if load_i32(cls, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_CLASS:
        return 0
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        return 1
    count: int = load_i32(cls, PYCLASSOBJECT_N_MRO_OFFSET)
    mro = load_ptr(cls, PYCLASSOBJECT_MRO_OFFSET)
    index: int = 0
    while index < count:
        owner = pcc_gc_load_ptr(cls, ptr_add(mro, index * C_POINTER_SIZE))
        marks: int = atomic_load_i32(owner, PYCLASSOBJECT_STORE_HOOKS_OFFSET, "relaxed") >> _KIND_SHIFT
        if (marks & _ITSELF) != 0:
            return 1
        tag: int = py_builtin_type_class_tag(owner)
        # -6 is frozenset.
        if (tag == PY_TYPE_BOOL or tag == PY_TYPE_INT or tag == PY_TYPE_FLOAT or tag == PY_TYPE_STR
                or tag == PY_TYPE_LIST or tag == PY_TYPE_DICT or tag == PY_TYPE_TUPLE
                or tag == PY_TYPE_SET or tag == -6 or tag == PY_TYPE_BYTES
                or tag == PY_TYPE_BYTEARRAY):
            return 1
        index = index + 1
    return 0


def _optional_attribute(o, name):
    """``getattr(o, name)``: a NEW reference; NULL without an exception when
    there is none, or with the exception that reading it raised."""
    found = py_obj_getattr_maybe(o, name)
    if ptr_is_null(found) != 0 and py_err_occurred() != 0:
        if py_exc_matches(py_current_exception(), py_exc_builtin_class(_EXC_ATTRIBUTE_ERROR)) != 0:
            py_clear_exception()
    return found


def _positional_names(cls, wanted: int):
    """``cls.__match_args__``, a NEW tuple of at least ``wanted`` items; or
    ``cls``, a NEW reference, when the positional pattern is for the subject
    itself; or NULL with an exception."""
    names = _optional_attribute(cls, cstr("__match_args__"))
    if ptr_is_null(names) != 0:
        if py_err_occurred() != 0:
            return null()
        itself: int = _matches_itself(cls)
        if wanted > itself:
            _raise_too_many(cls, itself, wanted)
            return null()
        py_incref(cls)
        return cls
    if is_tagged_int(names) != 0 or load_i32(names, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_TUPLE:
        message = _say(_class_name(cls), _text(cstr(".__match_args__ must be a tuple (got ")))
        message = _say(message, py_obj_type_name(names))
        _raise_message(_EXC_TYPE_ERROR, _say(message, _text(cstr(")"))))
        py_decref(names)
        return null()
    allowed: int = py_tuple_len(names)
    if wanted > allowed:
        _raise_too_many(cls, allowed, wanted)
        py_decref(names)
        return null()
    return names


def _raise_too_many(cls, allowed: int, wanted: int) -> None:
    message = _say(_class_name(cls), _text(cstr("() accepts ")))
    message = _say(message, _number(allowed))
    message = _say(message, _text(cstr(" positional sub-pattern")))
    if allowed != 1:
        message = _say(message, _text(cstr("s")))
    message = _say(message, _text(cstr(" (")))
    message = _say(message, _number(wanted))
    _raise_message(_EXC_TYPE_ERROR, _say(message, _text(cstr(" given)"))))


def _is_repeated(cls, names, count: int, name) -> int:
    """-1 with an exception when ``name`` is one of the first ``count``
    ``names``, else 0."""
    index: int = 0
    while index < count:
        earlier = py_tuple_get(names, index)
        same: int = py_str_eq(earlier, name)
        py_decref(earlier)
        if same != 0:
            message = _say(_class_name(cls), _text(cstr("() got multiple sub-patterns for attribute ")))
            _raise_message(_EXC_TYPE_ERROR, _say(message, py_obj_repr(name)))
            return -1
        index = index + 1
    return 0


def _read_attributes(subject, cls, names, positional: int, wanted, values, seen) -> int:
    """Fill ``values`` with the attributes; 1, 0 when one is missing, or -1
    with an exception. ``seen`` takes the names read so far."""
    count: int = 0
    index: int = 1 if ptr_eq(names, cls) != 0 else 0
    total: int = py_tuple_len(values)
    while index < total:
        name = null()
        if index < positional:
            name = py_tuple_get(names, index)
            if is_tagged_int(name) != 0 or load_i32(name, PYOBJECTHEADER_TYPE_TAG_OFFSET) != PY_TYPE_STR:
                message = _say(
                    _text(cstr("__match_args__ elements must be strings (got ")), py_obj_type_name(name))
                _raise_message(_EXC_TYPE_ERROR, _say(message, _text(cstr(")"))))
                py_decref(name)
                return -1
        else:
            name = py_tuple_get(wanted, index - positional + 1)
        if _is_repeated(cls, seen, count, name) != 0:
            py_decref(name)
            return -1
        py_tuple_set_item(seen, count, name)
        count = count + 1
        value = _optional_attribute(subject, py_str_utf8(name))
        py_decref(name)
        if ptr_is_null(value) != 0:
            return -1 if py_err_occurred() != 0 else 0
        py_tuple_set_item(values, index, value)
        py_decref(value)
        index = index + 1
    return 1


@c_abi_export("py_match_class")
def py_match_class(subject, cls, wanted):
    """The values for the parts of a class pattern whose class ``subject`` is
    an instance of. ``wanted`` holds the number of positional patterns, then
    the names of the keyword ones. A NEW tuple, None when an attribute is
    missing, or NULL with an exception."""
    boxed = py_tuple_get(wanted, 0)
    positional: int = py_int_to_i64(boxed, null())
    py_decref(boxed)
    names = null()
    if positional > 0:
        names = _positional_names(cls, positional)
        if ptr_is_null(names) != 0:
            return null()
    total: int = positional + py_tuple_len(wanted) - 1
    values = py_tuple_new(total)
    seen = py_tuple_new(total)
    found: int = -1
    if ptr_is_null(values) == 0 and ptr_is_null(seen) == 0:
        if ptr_eq(names, cls) != 0:
            py_tuple_set_item(values, 0, subject)
        found = _read_attributes(subject, cls, names, positional, wanted, values, seen)
    if ptr_is_null(names) == 0:
        py_decref(names)
    if ptr_is_null(seen) == 0:
        py_decref(seen)
    if found > 0:
        return values
    if ptr_is_null(values) == 0:
        py_decref(values)
    return null() if found < 0 else _no_match()
