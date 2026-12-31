"""Owned environment-variable helpers (getenv / putenv / unsetenv).

Getenv and the environ mapping require string keys. The putenv and unsetenv
helpers coerce non-string operands through py_obj_str(); ``posix`` checks its
arguments before it calls them. Path helpers live in py_os_path.py.
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_INT, PY_TYPE_STR, PYSTROBJECT_BYTE_LEN_OFFSET

from pcc.extern import extern, c_abi_export, c_ptr, c_int64, c_void
from pcc.unsafe import (
    cstr,
    free,
    global_load_ptr,
    is_tagged_int,
    load_i32,
    load_i64,
    load_i8,
    null,
    ptr_add,
    ptr_is_null,
    stack_alloc,
    store_i8,
    strlen,
)

getenv = extern("pcc_platform_getenv", (c_ptr,), c_ptr)
setenv = extern("pcc_platform_setenv", (c_ptr, c_ptr, c_int64), c_int64)
unsetenv = extern("pcc_platform_unsetenv", (c_ptr,), c_int64)
env_snapshot_count = extern(
    "pcc_platform_env_snapshot_count", (), c_int64
)
env_snapshot_entry = extern(
    "pcc_platform_env_snapshot_entry", (c_int64,), c_ptr
)
# sys.executable was found through the PATH that the program started with.
settle_executable = extern("py_sys_executable_resolve", (), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)

py_decref = extern("py_decref", (c_ptr,), c_void)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_text_name = extern("py_text_name", (c_ptr,), c_ptr)
py_obj_str = extern("py_obj_str", (c_ptr,), c_ptr)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_exc_new_with_value = extern("py_exc_new_with_value", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_os_raise_errno = extern("py_os_raise_errno", (c_int64,), c_void)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)


# PY_TYPE_STR (=4) is inlined at every use site because pcc-Python
# initializes module-level integers in the auto-generated main(),
# which the Makefile strips for library .o builds.


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT  # PY_TYPE_INT
    return load_i32(obj, 8)


def _coerce_to_str(o):
    # Returns (item, owned) — item is the PyStrObject to read, owned
    # is the temporary we must decref after, or NULL.
    if ptr_is_null(o):
        return null(), null()
    if _type_of(o) == PY_TYPE_STR:  # PY_TYPE_STR
        return o, null()
    new_s = py_obj_str(o)
    return new_s, new_s


@c_abi_export("py_os_getenv")
def py_os_getenv(key, default_value):
    # The caller owns/leases key and default for this call. Every successful
    # result transfers one independent owner, including an aliased default.
    # Like os.environ.get, os.getenv requires a str key and only suppresses
    # missing-key errors; it must not invoke an arbitrary key's __str__.
    if _names_variable(key) == 0:
        return null()
    name = py_str_utf8(key)
    if ptr_is_null(name):
        return null()
    raw = getenv(name)
    if ptr_is_null(raw):
        py_incref(default_value)
        return default_value
    n: int = strlen(raw)
    return py_str_new(raw, n)


@c_abi_export("py_os_environ_snapshot")
def py_os_environ_snapshot():
    """``dict(os.environ)`` -- a real dict of the current environment.

    ``os.environ`` is a compiler-recognised special form with no object
    behind it, so iteration, ``keys``/``items`` and ``dict(...)`` had no
    lowering at all and fell through to CPython.  The native pipeline
    therefore stubbed out every enclosing function,
    including ``run_runtime_make`` -- which is why pcc1 could not rebuild
    its own runtime archive.

    Entries are copied out one at a time so no lock is held across the
    allocations this makes.
    """
    result = py_dict_new()
    if ptr_is_null(result) != 0:
        return null()
    count: int = env_snapshot_count()
    index: int = 0
    while index < count:
        entry = env_snapshot_entry(index)
        index = index + 1
        if ptr_is_null(entry) != 0:
            continue
        # Split at the first '='; an entry without one is not a variable.
        offset: int = 0
        while load_i8(entry, offset) != 0 and load_i8(entry, offset) != 61:
            offset = offset + 1
        if load_i8(entry, offset) != 61:
            free(entry)
            continue
        key = py_str_new(entry, offset)
        value_start = ptr_add(entry, offset + 1)
        value = py_str_new(value_start, strlen(value_start))
        free(entry)
        if ptr_is_null(key) == 0 and ptr_is_null(value) == 0:
            py_dict_set(result, key, value)
        py_decref(key)
        py_decref(value)
    return result


@c_abi_export("py_os_environ_contains")
def py_os_environ_contains(key) -> int:
    if _names_variable(key) == 0:
        return -1
    name = py_str_utf8(key)
    if ptr_is_null(name):
        return -1
    if ptr_is_null(getenv(name)) != 0:
        return 0
    return 1


def _is_search_path(name) -> int:
    return (load_i8(name, 0) == 80 and load_i8(name, 1) == 65 and load_i8(name, 2) == 84
            and load_i8(name, 3) == 72 and load_i8(name, 4) == 0)


def _set_variable(name, value) -> None:
    if _is_search_path(name):
        settle_executable()
    setenv(name, value, 1)


@c_abi_export("py_os_putenv")
def py_os_putenv(key, value):
    k_item, k_owned = _coerce_to_str(key)
    v_item, v_owned = _coerce_to_str(value)
    if ptr_is_null(k_item):
        if not ptr_is_null(k_owned):
            py_decref(k_owned)
        if not ptr_is_null(v_owned):
            py_decref(v_owned)
        return global_load_ptr("py_None")
    if ptr_is_null(v_item):
        if not ptr_is_null(k_owned):
            py_decref(k_owned)
        if not ptr_is_null(v_owned):
            py_decref(v_owned)
        return global_load_ptr("py_None")
    k_raw = py_str_utf8(k_item)
    v_raw = py_str_utf8(v_item)
    if not ptr_is_null(k_raw):
        if not ptr_is_null(v_raw):
            _set_variable(k_raw, v_raw)
    if not ptr_is_null(k_owned):
        py_decref(k_owned)
    if not ptr_is_null(v_owned):
        py_decref(v_owned)
    return global_load_ptr("py_None")


def _names_variable(value) -> int:
    """Whether a key or a value is a str, or keeps the text of one; the
    TypeError otherwise."""
    if not ptr_is_null(value) and _type_of(py_text_name(value)) == PY_TYPE_STR:
        return 1
    message = stack_alloc(256)
    prefix = cstr("str expected, not ")
    length: int = 0
    while load_i8(prefix, length) != 0:
        store_i8(message, length, load_i8(prefix, length))
        length = length + 1
    name = py_obj_type_name(value)
    if not ptr_is_null(name):
        text = py_str_utf8(name)
        index: int = 0
        while index < 200 and load_i8(text, index) != 0:
            store_i8(message, length, load_i8(text, index))
            length = length + 1
            index = index + 1
        py_decref(name)
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))  # PY_EXC_TYPEERROR
    return 0


def _storable(key, value) -> int:
    """Whether setenv can store the two texts; the exception otherwise."""
    key = py_text_name(key)
    value = py_text_name(value)
    raw = py_str_utf8(key)
    length: int = load_i64(key, PYSTROBJECT_BYTE_LEN_OFFSET)
    text = py_str_utf8(value)
    size: int = load_i64(value, PYSTROBJECT_BYTE_LEN_OFFSET)
    if ptr_is_null(raw) or ptr_is_null(text):
        return 0
    if strlen(raw) != length or strlen(text) != size:
        py_raise_owned(py_exc_new(2, cstr("embedded null byte")))  # PY_EXC_VALUEERROR
        return 0
    index: int = 0
    while index < length:
        if load_i8(raw, index) == 61:
            py_raise_owned(py_exc_new(2, cstr("illegal environment variable name")))
            return 0
        index = index + 1
    if length == 0:
        py_os_raise_errno(22)  # EINVAL
        return 0
    return 1


@c_abi_export("py_os_environ_getitem")
def py_os_environ_getitem(key):
    # os.environ[key]: CPython mapping semantics — the key must be a
    # str (TypeError otherwise, like CPython's encodekey()) and a
    # missing variable raises KeyError carrying the key. py_os_getenv uses
    # the supplied default only for a missing key, retaining that owner.
    if _names_variable(key) == 0:
        return null()
    name = py_str_utf8(key)
    if ptr_is_null(name) != 0:
        py_raise_owned(py_exc_new_with_value(4, key))  # PY_EXC_KEYERROR
        return null()
    raw = getenv(name)
    if ptr_is_null(raw) != 0:
        py_raise_owned(py_exc_new_with_value(4, key))  # PY_EXC_KEYERROR
        return null()
    n: int = strlen(raw)
    return py_str_new(raw, n)


@c_abi_export("py_os_environ_setitem")
def py_os_environ_setitem(key, value):
    # os.environ[key] = value: CPython mapping semantics — both key
    # and value must be str (TypeError otherwise); the store is
    # visible to the process environment (setenv), matching CPython's
    # putenv-backed __setitem__.
    if _names_variable(key) == 0:
        return null()
    if _names_variable(value) == 0:
        return null()
    if _storable(key, value) == 0:
        return null()
    _set_variable(py_str_utf8(key), py_str_utf8(value))
    return global_load_ptr("py_None")


@c_abi_export("py_os_unsetenv")
def py_os_unsetenv(key):
    item, owned = _coerce_to_str(key)
    if ptr_is_null(item):
        if not ptr_is_null(owned):
            py_decref(owned)
        return global_load_ptr("py_None")
    raw = py_str_utf8(item)
    if not ptr_is_null(raw):
        if _is_search_path(raw):
            settle_executable()
        unsetenv(raw)
    if not ptr_is_null(owned):
        py_decref(owned)
    return global_load_ptr("py_None")
