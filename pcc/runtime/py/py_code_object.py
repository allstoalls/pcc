"""Code objects, and the attributes of a function that come from its definition.

The compiler describes each definition in one static block of words
(code_descriptors.py), the ``CODE_*`` offsets here. The frame records, the
functions, the generators and the coroutines of a definition point at it. Its
code object is made at the first read of ``__code__``, ``gi_code``,
``f_code``... and kept in the block, so every reader sees the same one.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE, PY_FLAG_FUNC_ASYNC, PY_FLAG_FUNC_AUTO_PARK, PY_FLAG_FUNC_CONTINUATION_FACTORY,
    PY_FLAG_FUNC_TRANSPARENT_CALL, PY_FLAG_FUNC_YIELDS, PY_FLAG_IMMORTAL, PY_TYPE_CEXT_TAG_BASE,
    PY_TYPE_DICT, PY_TYPE_FUNC, PY_TYPE_INSTANCE, PY_TYPE_LIST, PY_TYPE_TUPLE, PY_TYPE_USER_CLASS_START,
    PY_TYPE_COROUTINE, PY_TYPE_GEN, PYGENOBJECT_CODE_OFFSET,
    PYINSTANCEOBJECT_CLS_OFFSET, PYOBJECTHEADER_FLAGS_OFFSET, PYOBJECTHEADER_TYPE_TAG_OFFSET,
)

from pcc.extern import c_abi_export, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    atomic_cas_i64, atomic_load_i64, atomic_rmw_i32, atomic_store_i64, cstr, global_addr, global_load_ptr,
    int_to_ptr, is_tagged_int, load_i32, load_i64, load_i8, load_ptr, malloc, memcpy, null, ptr_add, ptr_is_null,
    ptr_to_int, stack_alloc, store_i64, store_ptr, strlen,
)

pcc_gc_load_ptr = extern("pcc_gc_load_ptr", (c_ptr, c_ptr), c_ptr)
pcc_gc_store_ptr = extern("pcc_gc_store_ptr", (c_ptr, c_ptr, c_ptr), c_void)
pcc_is_cell = extern("pcc_is_cell", (c_ptr,), c_int64)
py_builtin_member_begin = extern(
    "py_builtin_member_begin", (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64), c_int64)
py_builtin_member_captures = extern("py_builtin_member_captures", (), c_ptr)
py_builtin_member_end = extern("py_builtin_member_end", (c_ptr,), c_void)
py_builtin_member_receiver_error = extern(
    "py_builtin_member_receiver_error", (c_int64, c_ptr, c_ptr, c_ptr), c_void)
py_cell_contents = extern("py_cell_contents", (c_ptr,), c_ptr)
py_cell_new = extern("py_cell_new", (c_ptr,), c_ptr)
py_cell_of = extern("py_cell_of", (c_ptr,), c_ptr)
py_cell_variable = extern("py_cell_variable", (c_ptr,), c_ptr)
py_class_new_builtin = extern(
    "py_class_new_builtin", (c_ptr, c_ptr, c_int32, c_ptr, c_int32), c_ptr)
py_class_setattr_raw = extern("py_class_setattr_raw", (c_ptr, c_ptr, c_ptr), c_int64)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_dict_get = extern("py_dict_get", (c_ptr, c_ptr), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_func_new_bound = extern("py_func_new_bound", (c_ptr, c_ptr, c_ptr, c_ptr), c_ptr)
py_func_new_named = extern("py_func_new_named", (c_ptr, c_ptr, c_ptr), c_ptr)
py_identity_hex = extern("py_identity_hex", (c_ptr,), c_ptr)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_instance_get_field = extern("py_instance_get_field", (c_ptr, c_int32), c_ptr)
py_instance_new = extern("py_instance_new", (c_ptr,), c_ptr)
py_instance_set_field = extern("py_instance_set_field", (c_ptr, c_int32, c_ptr), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
py_int_value_i64 = extern("py_int_value_i64", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_module_attrs_dict = extern("py_module_attrs_dict", (c_ptr, c_int64), c_ptr)
py_obj_getattr = extern("py_obj_getattr", (c_ptr, c_ptr), c_ptr)
py_obj_setattr = extern("py_obj_setattr", (c_ptr, c_ptr, c_ptr), c_int64)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_concat = extern("py_str_concat", (c_ptr, c_ptr), c_ptr)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)

# The compiler's words: C strings and integers.
CODE_MODULE = 0  # the module whose namespace its names are in
CODE_NAME = 8
CODE_QUALNAME = 16
CODE_FILENAME = 24
CODE_FIRSTLINENO = 32
CODE_IS_MODULE = 40  # 1, or 2 for source that exec() runs
CODE_PUBLIC_MODULE = 48  # __module__
CODE_FLAGS = 56
CODE_COUNTS = 64  # arguments + positional-only << 16 + keyword-only << 32
CODE_VARNAMES = 72  # separated by spaces; those in cells after a newline
# {number of names + number of captures << 32, (name, index of the capture * 2
# + whether it is the variable's cell)...} or NULL
CODE_CAPTURED = 80
CODE_DOC = 88  # a static str or NULL
# The runtime's: the code object, and the entry, roles and vector descriptor
# of the functions made from it.
CODE_OBJECT = 96
CODE_ENTRY = 104
CODE_ROLES = 112
CODE_VECTOR = 120

_FUNC_DEFINITION = 40
_FUNC_VECTOR = 48
_FUNC_ENTRY = 56
_FUNC_CAPTURES = 64
_FUNC_MEMBERS = 88  # a dict, see _func_member_dict in py_obj_ops_dispatch
_CODE_SIZE = 128
_COROUTINE_NAME = 16
_COROUTINE_CODE = 64

_VARIADIC = 4
_VARIADIC_KEYWORDS = 8


def _joined(head, tail):
    """``head + tail``, taking over both; NULL if either is."""
    result = null()
    if ptr_is_null(head) == 0 and ptr_is_null(tail) == 0:
        result = py_str_concat(head, tail)
    if ptr_is_null(head) == 0:
        py_decref(head)
    if ptr_is_null(tail) == 0:
        py_decref(tail)
    return result


def _text(value):
    return py_str_new(value, strlen(value))


def _decimal(value: int):
    number = py_int_from_i64(value)
    text = py_obj_str(number)
    py_decref(number)
    return text


def _put(target, name, value) -> int:
    """Set an attribute, taking over ``value``."""
    if ptr_is_null(value) != 0:
        return -1
    status: int = py_obj_setattr(target, name, value)
    py_decref(value)
    return status


def _tag(value) -> int:
    if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
        return -1
    return load_i32(value, PYOBJECTHEADER_TYPE_TAG_OFFSET)


def _word_ends(byte: int) -> int:
    return 1 if byte == 0 or byte == 10 or byte == 32 else 0


def _words(text):
    """NEW tuple of the words of a C string's first line."""
    count: int = 0
    at: int = 0
    if _word_ends(load_i8(text, 0)) == 0:
        count = 1
    while _word_ends(load_i8(text, at)) == 0 or load_i8(text, at) == 32:
        if load_i8(text, at) == 32:
            count = count + 1
        at = at + 1
    words = py_tuple_new(count)
    index: int = 0
    start: int = 0
    at = 0
    while ptr_is_null(words) == 0 and index < count:
        while _word_ends(load_i8(text, at)) == 0:
            at = at + 1
        word = py_str_new(ptr_add(text, start), at - start)
        if ptr_is_null(word) != 0:
            py_decref(words)
            return null()
        py_tuple_set_item(words, index, word)
        py_decref(word)
        index = index + 1
        at = at + 1
        start = at
    return words


def _second_line(text):
    """The rest of a C string after its first newline, or an empty one."""
    at: int = 0
    while load_i8(text, at) != 0:
        at = at + 1
        if load_i8(text, at - 1) == 10:
            break
    return ptr_add(text, at)


def _captured_count(descriptor) -> int:
    table = load_ptr(descriptor, CODE_CAPTURED)
    if ptr_is_null(table) != 0:
        return 0
    return load_i64(table, 0) & 0xFFFFFFFF


def _captured_names(descriptor):
    """NEW co_freevars."""
    count: int = _captured_count(descriptor)
    names = py_tuple_new(count)
    index: int = 0
    while ptr_is_null(names) == 0 and index < count:
        name = _text(load_ptr(load_ptr(descriptor, CODE_CAPTURED), 8 + index * 16))
        if ptr_is_null(name) != 0:
            py_decref(names)
            return null()
        py_tuple_set_item(names, index, name)
        py_decref(name)
        index = index + 1
    return names


def _is_code(value) -> int:
    tag: int = _tag(value)
    if tag != PY_TYPE_INSTANCE and (tag < PY_TYPE_USER_CLASS_START or tag >= PY_TYPE_CEXT_TAG_BASE):
        return 0
    cls = global_load_ptr("py_func_code_class_cache")
    if ptr_is_null(cls) != 0:
        return 0
    return 1 if ptr_to_int(pcc_gc_load_ptr(value, ptr_add(value, PYINSTANCEOBJECT_CLS_OFFSET))) == ptr_to_int(cls) else 0


def _repr_part(text, code, name):
    value = py_obj_getattr(code, name)
    if ptr_is_null(value) != 0:
        py_decref(text)
        return null()
    text = _joined(text, py_obj_str(value))
    py_decref(value)
    return text


def _repr_entry(captures: c_ptr, args: c_ptr) -> c_ptr:
    slots = stack_alloc(3 * C_POINTER_SIZE)
    text = null()
    if py_builtin_member_begin(args, slots, cstr("code"), cstr("__repr__"), 0, 0) == 0:
        code = load_ptr(slots, 0)
        if _is_code(code) == 0:
            py_builtin_member_receiver_error(0, cstr("code"), cstr("__repr__"), code)
        else:
            text = _repr_part(_text(cstr("<code object ")), code, cstr("co_name"))
            text = _joined(_joined(text, _text(cstr(" at "))), py_identity_hex(code))
            text = _joined(text, _text(cstr(", file \"")))
            if ptr_is_null(text) == 0:
                text = _repr_part(text, code, cstr("co_filename"))
            text = _joined(text, _text(cstr("\", line ")))
            if ptr_is_null(text) == 0:
                text = _repr_part(text, code, cstr("co_firstlineno"))
            text = _joined(text, _text(cstr(">")))
    py_builtin_member_end(slots)
    return text


@c_abi_export("py_code_class")
def py_code_class():
    """types.CodeType, borrowed: immortal and made once."""
    slot = global_addr("py_func_code_class_cache")
    address: int = atomic_load_i64(slot, 0, "acquire")
    if address != 0:
        return int_to_ptr(address)
    # The field is the address of the descriptor. A code object that a program
    # makes (CodeType(...)) has none.
    fields = stack_alloc(C_POINTER_SIZE)
    store_ptr(fields, 0, cstr("_definition"))
    made = py_class_new_builtin(cstr("code"), null(), 0, fields, 1)
    captures = py_builtin_member_captures()
    if ptr_is_null(made) != 0 or ptr_is_null(captures) != 0:
        return null()
    shown = py_func_new_bound(_repr_entry, captures, cstr("__repr__"), null())
    py_decref(captures)
    if ptr_is_null(shown) != 0 or py_class_setattr_raw(made, cstr("__repr__"), shown) != 0:
        return null()
    py_decref(shown)
    # A builtin class is immortal, so one that loses the race needs no release.
    address = atomic_cas_i64(slot, 0, 0, ptr_to_int(made), "acq_rel", "acquire")
    if address == 0:
        return made
    return int_to_ptr(address)


def _code_new(descriptor):
    cls = py_code_class()
    if ptr_is_null(cls) != 0:
        return null()
    code = py_instance_new(cls)
    address = py_int_from_i64(ptr_to_int(descriptor))
    if ptr_is_null(code) != 0 or ptr_is_null(address) != 0:
        return null()
    py_instance_set_field(code, 0, address)
    py_decref(address)
    counts: int = load_i64(descriptor, CODE_COUNTS)
    status: int = _put(code, cstr("co_argcount"), py_int_from_i64(counts & 0xFFFF))
    status = status | _put(code, cstr("co_posonlyargcount"), py_int_from_i64((counts >> 16) & 0xFFFF))
    status = status | _put(code, cstr("co_kwonlyargcount"), py_int_from_i64(counts >> 32))
    status = status | _put(code, cstr("co_flags"), py_int_from_i64(load_i64(descriptor, CODE_FLAGS)))
    names = load_ptr(descriptor, CODE_VARNAMES)
    if ptr_is_null(names) != 0:
        names = cstr("")
    variables = _words(names)
    if ptr_is_null(variables) == 0:
        status = status | _put(code, cstr("co_nlocals"), py_int_from_i64(py_tuple_len(variables)))
    status = status | _put(code, cstr("co_varnames"), variables)
    status = status | _put(code, cstr("co_cellvars"), _words(_second_line(names)))
    status = status | _put(code, cstr("co_name"), _text(load_ptr(descriptor, CODE_NAME)))
    status = status | _put(code, cstr("co_filename"), _text(load_ptr(descriptor, CODE_FILENAME)))
    status = status | _put(code, cstr("co_firstlineno"), py_int_from_i64(load_i64(descriptor, CODE_FIRSTLINENO)))
    status = status | _put(code, cstr("co_qualname"), _text(load_ptr(descriptor, CODE_QUALNAME)))
    status = status | _put(code, cstr("co_freevars"), _captured_names(descriptor))
    if status != 0:
        py_decref(code)
        return null()
    return code


@c_abi_export("py_code_of")
def py_code_of(descriptor):
    """NEW reference to the code object of a definition."""
    slot = ptr_add(descriptor, CODE_OBJECT)
    address: int = atomic_load_i64(slot, 0, "acquire")
    if address == 0:
        made = _code_new(descriptor)
        if ptr_is_null(made) != 0:
            return null()
        address = atomic_cas_i64(slot, 0, 0, ptr_to_int(made), "acq_rel", "acquire")
        if address != 0:
            py_decref(made)
        else:
            # The descriptor keeps it for good.
            atomic_rmw_i32("or", made, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed")
            address = ptr_to_int(made)
    code = int_to_ptr(address)
    py_incref(code)
    return code


@c_abi_export("py_func_definition")
def py_func_definition(func):
    """The descriptor of a compiled function's definition, or NULL."""
    if _tag(func) != PY_TYPE_FUNC or ptr_is_null(load_ptr(func, 16)) == 0:
        return null()
    return load_ptr(func, _FUNC_DEFINITION)


@c_abi_export("py_func_definition_code")
def py_func_definition_code(func):
    """NEW ``func.__code__``, or NULL without an exception for a function
    that no definition made."""
    descriptor = py_func_definition(func)
    if ptr_is_null(descriptor) != 0:
        return null()
    roles: int = load_i32(func, PYOBJECTHEADER_FLAGS_OFFSET) & (
        PY_FLAG_FUNC_TRANSPARENT_CALL | PY_FLAG_FUNC_AUTO_PARK | PY_FLAG_FUNC_CONTINUATION_FACTORY
        | PY_FLAG_FUNC_ASYNC | PY_FLAG_FUNC_YIELDS)
    # Every function of the definition has the same three.
    store_i64(descriptor, CODE_ROLES, roles)
    store_ptr(descriptor, CODE_VECTOR, load_ptr(func, _FUNC_VECTOR))
    store_ptr(descriptor, CODE_ENTRY, load_ptr(func, _FUNC_ENTRY))
    return py_code_of(descriptor)


@c_abi_export("py_func_set_code")
def py_func_set_code(func, code) -> int:
    """``func.__code__ = code`` for a copy of the function's own code object
    with other flags or names, which the functions of the definition then
    share. Its compiled callers cannot run another body. -1 with an
    exception."""
    if _is_code(code) == 0:
        _type_error(cstr("__code__ must be set to a code object"))
        return -1
    descriptor = py_func_definition(func)
    address = py_instance_get_field(code, 0)
    same: int = 0
    if ptr_is_null(address) == 0:
        if ptr_is_null(descriptor) == 0 and py_int_value_i64(address) == ptr_to_int(descriptor):
            same = 1
        py_decref(address)
    if same == 0:
        py_raise_owned(py_exc_new(11, cstr("a compiled function cannot take the code of another one")))
        return -1
    flags = py_obj_getattr(code, cstr("co_flags"))
    if ptr_is_null(flags) != 0:
        return -1
    store_i64(descriptor, CODE_FLAGS, py_int_value_i64(flags))
    py_decref(flags)
    py_incref(code)
    atomic_rmw_i32("or", code, PYOBJECTHEADER_FLAGS_OFFSET, PY_FLAG_IMMORTAL, "relaxed")
    atomic_store_i64(ptr_add(descriptor, CODE_OBJECT), 0, ptr_to_int(code), "release")
    return 0


def _is_source_function(descriptor) -> int:
    """Whether it is a wrapper of _pcc_eval, which runs source text."""
    module = load_ptr(descriptor, CODE_PUBLIC_MODULE)
    if ptr_is_null(module) != 0 or strcmp(module, cstr("_pcc_eval")) != 0:
        return 0
    return 1 if strcmp(load_ptr(descriptor, CODE_NAME), cstr("function")) == 0 else 0


def _source_member(descriptor, captures, name):
    """NEW attribute ``name`` of what the evaluator keeps of a function of
    source text: the one variable of its wrapper."""
    held = py_tuple_get(captures, 0)
    first: int = load_i64(load_ptr(descriptor, CODE_CAPTURED), 16)
    record = py_tuple_get(held, first >> 1)
    py_decref(held)
    if _tag(record) == PY_TYPE_LIST:
        variable = record
        record = py_list_get(variable, 0)
        py_decref(variable)
    member = py_obj_getattr(record, name)
    py_decref(record)
    return member


@c_abi_export("py_func_globals")
def py_func_globals(func):
    """NEW ``func.__globals__``: its module's namespace, or the one that
    source text runs in. NULL without an exception for a function that no
    definition made."""
    descriptor = py_func_definition(func)
    if ptr_is_null(descriptor) != 0:
        return null()
    if _is_source_function(descriptor) != 0:
        captures = pcc_gc_load_ptr(func, ptr_add(func, _FUNC_CAPTURES))
        if _tag(captures) == PY_TYPE_TUPLE and py_tuple_len(captures) == 2:
            return _source_member(descriptor, captures, cstr("global_names"))
    namespace = py_module_attrs_dict(load_ptr(descriptor, CODE_MODULE), 1)
    if ptr_is_null(namespace) == 0:
        py_incref(namespace)
    return namespace


@c_abi_export("py_func_closure")
def py_func_closure(func):
    """NEW ``func.__closure__``: None or a tuple of cells in the order of
    co_freevars. A variable that nothing assigns after the function was made
    is held as its value; its cell is this tuple's own. NULL without an
    exception for a function that no definition made."""
    descriptor = py_func_definition(func)
    if ptr_is_null(descriptor) != 0:
        return null()
    count: int = _captured_count(descriptor)
    captures = pcc_gc_load_ptr(func, ptr_add(func, _FUNC_CAPTURES))
    if count == 0 or _tag(captures) != PY_TYPE_TUPLE or py_tuple_len(captures) != 2:
        none = global_load_ptr("py_None")
        py_incref(none)
        return none
    if _is_source_function(descriptor) != 0:
        return _source_member(descriptor, captures, cstr("closure"))
    held = py_tuple_get(captures, 0)
    cells = py_tuple_new(count)
    index: int = 0
    while ptr_is_null(cells) == 0 and index < count:
        place: int = load_i64(load_ptr(descriptor, CODE_CAPTURED), 16 + index * 16)
        value = py_tuple_get(held, place >> 1)
        if (place & 1) != 0 and _tag(value) == PY_TYPE_LIST:
            cell = py_cell_of(value)
        else:
            cell = py_cell_new(value)
        if ptr_is_null(value) == 0:
            py_decref(value)
        if ptr_is_null(cell) != 0:
            py_decref(cells)
            cells = null()
        else:
            py_tuple_set_item(cells, index, cell)
            py_decref(cell)
        index = index + 1
    py_decref(held)
    return cells


def _type_error(message):
    py_raise_owned(py_exc_new(3, message))
    return null()


def _closure_captures(descriptor, closure):
    """NEW captures tuple of a function whose ``__closure__`` is ``closure``."""
    count: int = _captured_count(descriptor)
    given: int = 0
    if _tag(closure) == PY_TYPE_TUPLE:
        given = py_tuple_len(closure)
    elif count != 0:
        return _type_error(cstr("arg 5 (closure) must be tuple"))
    if given != count:
        text = _joined(_text(load_ptr(descriptor, CODE_NAME)), _text(cstr(" requires closure of length ")))
        text = _joined(text, _decimal(count))
        text = _joined(_joined(text, _text(cstr(", not "))), _decimal(given))
        if ptr_is_null(text) == 0:
            py_raise_owned(py_exc_new(2, py_str_utf8(text)))
            py_decref(text)
        return null()
    if count == 0:
        return py_tuple_new(0)
    table = load_ptr(descriptor, CODE_CAPTURED)
    total: int = load_i64(table, 0) >> 32
    if total != count:
        return _type_error(cstr("the compiled code has variables that no closure shows"))
    held = py_tuple_new(total)
    index: int = 0
    while ptr_is_null(held) == 0 and index < count:
        cell = py_tuple_get(closure, index)
        if pcc_is_cell(cell) == 0:
            py_decref(cell)
            py_decref(held)
            return _type_error(cstr("arg 5 (closure) expected cell"))
        place: int = load_i64(table, 16 + index * 16)
        value = py_cell_variable(cell) if (place & 1) != 0 else py_cell_contents(cell)
        py_decref(cell)
        py_tuple_set_item(held, place >> 1, value)
        if ptr_is_null(value) == 0:
            py_decref(value)
        index = index + 1
    return held


def _signature_put(signature, index: int, name, kind, value) -> None:
    """Parameter ``index`` of a signature; ``value`` is its default or NULL."""
    parts: int = 1
    while parts < 5:
        part = py_tuple_get(signature, parts)
        if parts == 1:
            py_tuple_set_item(part, index, name)
        elif parts == 2:
            py_tuple_set_item(part, index, kind)
        elif parts == 3:
            flag = global_load_ptr("py_False")
            if ptr_is_null(value) == 0:
                flag = global_load_ptr("py_True")
            py_tuple_set_item(part, index, flag)
        elif ptr_is_null(value) == 0:
            py_tuple_set_item(part, index, value)
        else:
            py_tuple_set_item(part, index, global_load_ptr("py_None"))
        py_decref(part)
        parts = parts + 1


def _signature_new(descriptor, defaults, keyword_defaults):
    """NEW signature of the definition (py_func._signature_valid) with other
    defaults: a tuple for the last positional parameters and a dict."""
    counts: int = load_i64(descriptor, CODE_COUNTS)
    flags: int = load_i64(descriptor, CODE_FLAGS)
    positional: int = counts & 0xFFFF
    only_positional: int = (counts >> 16) & 0xFFFF
    keywords: int = counts >> 32
    rest: int = 1 if (flags & _VARIADIC) != 0 else 0
    total: int = positional + keywords + rest + (1 if (flags & _VARIADIC_KEYWORDS) != 0 else 0)
    # co_varnames has the keyword-only parameters before *args.
    names = _words(load_ptr(descriptor, CODE_VARNAMES))
    signature = py_tuple_new(5)
    magic = py_str_new(cstr("__pcc_func_signature_v1__"), 25)
    if ptr_is_null(names) != 0 or ptr_is_null(signature) != 0 or ptr_is_null(magic) != 0:
        return null()
    py_tuple_set_item(signature, 0, magic)
    py_decref(magic)
    index: int = 1
    while index < 5:
        part = py_tuple_new(total)
        if ptr_is_null(part) != 0:
            return null()
        py_tuple_set_item(signature, index, part)
        py_decref(part)
        index = index + 1
    given: int = 0
    if _tag(defaults) == PY_TYPE_TUPLE:
        given = py_tuple_len(defaults)
    index = 0
    while index < total:
        source: int = index
        kind: int = 0
        value = null()
        if index < positional:
            if index < only_positional:
                kind = 1
            if index - (positional - given) >= 0:
                value = py_tuple_get(defaults, index - (positional - given))
        elif index == positional and rest != 0:
            kind = 3
            source = positional + keywords
        elif index < positional + rest + keywords:
            kind = 2
            source = index - rest
        else:
            kind = 4
        name = py_tuple_get(names, source)
        if kind == 2 and _tag(keyword_defaults) == PY_TYPE_DICT:
            value = py_dict_get(keyword_defaults, name)
        shown = py_int_from_i64(kind)
        _signature_put(signature, index, name, shown, value)
        py_decref(name)
        py_decref(shown)
        if ptr_is_null(value) == 0:
            py_decref(value)
        index = index + 1
    py_decref(names)
    if py_err_occurred() != 0:
        py_decref(signature)
        return null()
    return signature


@c_abi_export("py_func_from_code")
def py_func_from_code(code, defaults, closure, keyword_defaults):
    """NEW function that runs the compiled body of ``code``, as
    ``FunctionType(code, globals, None, defaults, closure, keyword_defaults)``
    makes; None stands for an argument that is absent."""
    address = null()
    if _is_code(code) != 0:
        address = py_instance_get_field(code, 0)
    if ptr_is_null(address) != 0:
        return _type_error(cstr("the code object has no compiled body"))
    descriptor = int_to_ptr(py_int_value_i64(address))
    py_decref(address)
    entry = load_ptr(descriptor, CODE_ENTRY)
    if ptr_is_null(entry) != 0:
        return _type_error(cstr("the code object has no compiled body"))
    held = _closure_captures(descriptor, closure)
    if ptr_is_null(held) != 0:
        return null()
    signature = _signature_new(descriptor, defaults, keyword_defaults)
    captures = py_tuple_new(2)
    if ptr_is_null(signature) != 0 or ptr_is_null(captures) != 0:
        return null()
    py_tuple_set_item(captures, 0, held)
    py_tuple_set_item(captures, 1, signature)
    py_decref(held)
    py_decref(signature)
    made = py_func_new_named(entry, captures, load_ptr(descriptor, CODE_NAME))
    py_decref(captures)
    if ptr_is_null(made) != 0:
        return null()
    store_ptr(made, _FUNC_DEFINITION, descriptor)
    store_ptr(made, _FUNC_VECTOR, load_ptr(descriptor, CODE_VECTOR))
    atomic_rmw_i32("or", made, PYOBJECTHEADER_FLAGS_OFFSET, load_i64(descriptor, CODE_ROLES), "relaxed")
    status: int = _put(made, cstr("__module__"), _text(load_ptr(descriptor, CODE_PUBLIC_MODULE)))
    status = status | _put(made, cstr("__qualname__"), _text(load_ptr(descriptor, CODE_QUALNAME)))
    doc = load_ptr(descriptor, CODE_DOC)
    if ptr_is_null(doc) == 0:
        status = status | py_obj_setattr(made, cstr("__doc__"), doc)
    if status != 0:
        py_decref(made)
        return null()
    return made


# Functions and generators of source that exec() runs (_pcc_eval) are closures
# and generators of the evaluator. They show the source's code and names.


@c_abi_export("py_source_function_code")
def py_source_function_code(func, code) -> int:
    """Make ``code`` the ``__code__`` of ``func``."""
    members = pcc_gc_load_ptr(func, ptr_add(func, _FUNC_MEMBERS))
    if ptr_is_null(members) != 0:
        members = py_dict_new()
        if ptr_is_null(members) != 0:
            return -1
        pcc_gc_store_ptr(func, ptr_add(func, _FUNC_MEMBERS), members)
        py_decref(members)
    key = py_str_new(cstr("__code__"), 8)
    if ptr_is_null(key) != 0:
        return -1
    py_dict_set(members, key, code)
    py_decref(key)
    return -1 if py_err_occurred() != 0 else 0


def _execution_code_slot(execution):
    """Where a generator or coroutine has its descriptor, or NULL."""
    tag: int = _tag(execution)
    if tag == PY_TYPE_GEN:
        return ptr_add(execution, PYGENOBJECT_CODE_OFFSET)
    if tag == PY_TYPE_COROUTINE:
        return ptr_add(execution, _COROUTINE_CODE)
    return null()


@c_abi_export("py_source_definition_new")
def py_source_definition_new(execution, texts, flags: int, line: int, counts: int) -> int:
    """The address of a descriptor like that of ``execution``, a generator or
    coroutine, with other texts: (name, qualified name, file name, variables
    separated by spaces). It is never freed: the evaluator keeps one for each
    set of texts. 0 if there is none."""
    slot = _execution_code_slot(execution)
    if ptr_is_null(slot) != 0 or ptr_is_null(load_ptr(slot, 0)) != 0 or _tag(texts) != PY_TYPE_TUPLE:
        return 0
    size: int = _CODE_SIZE
    index: int = 0
    while index < 4:
        text = py_tuple_get(texts, index)
        size = size + strlen(py_str_utf8(text)) + 1
        py_decref(text)
        index = index + 1
    descriptor = malloc(size)
    if ptr_is_null(descriptor) != 0:
        return 0
    memcpy(descriptor, load_ptr(slot, 0), _CODE_SIZE)
    store_i64(descriptor, CODE_FLAGS, flags)
    store_i64(descriptor, CODE_FIRSTLINENO, line)
    store_i64(descriptor, CODE_IS_MODULE, 2)
    store_i64(descriptor, CODE_COUNTS, counts)
    store_ptr(descriptor, CODE_CAPTURED, null())
    store_ptr(descriptor, CODE_OBJECT, null())
    at: int = _CODE_SIZE
    index = 0
    while index < 4:
        text = py_tuple_get(texts, index)
        characters = py_str_utf8(text)
        length: int = strlen(characters) + 1
        memcpy(ptr_add(descriptor, at), characters, length)
        py_decref(text)
        place: int = CODE_NAME + index * C_POINTER_SIZE if index < 3 else CODE_VARNAMES
        store_ptr(descriptor, place, ptr_add(descriptor, at))
        at = at + length
        index = index + 1
    return ptr_to_int(descriptor)


@c_abi_export("py_source_definition_use")
def py_source_definition_use(execution, address: int) -> None:
    """Describe a generator or coroutine by that descriptor."""
    slot = _execution_code_slot(execution)
    if address == 0 or ptr_is_null(slot) != 0:
        return
    descriptor = int_to_ptr(address)
    store_ptr(slot, 0, descriptor)
    if _tag(execution) == PY_TYPE_COROUTINE:
        store_ptr(execution, _COROUTINE_NAME, load_ptr(descriptor, CODE_QUALNAME))
