"""Native JSON semantics authored in pcc-Python.

The production pcc-Python archive owns these symbols through this module
(ported from the removed ``src/py_json.c``, keeping its public ABI).
"""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import PY_TYPE_BOOL, PY_TYPE_DICT, PY_TYPE_FLOAT, PY_TYPE_INT, PY_TYPE_LIST, PY_TYPE_STR, PY_TYPE_TUPLE

from pcc.extern import c_abi_export, c_double, c_int32, c_int64, c_ptr, c_void, extern
from pcc.unsafe import (
    cstr,
    free,
    global_load_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    malloc,
    memcpy,
    memset,
    null,
    ptr_add,
    ptr_eq,
    ptr_is_null,
    realloc,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
)


py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_list_new = extern("py_list_new", (c_int64,), c_ptr)
py_list_append = extern("py_list_append", (c_ptr, c_ptr), c_void)
py_list_len = extern("py_list_len", (c_ptr,), c_int64)
py_list_get = extern("py_list_get", (c_ptr, c_int64), c_ptr)
py_dict_new = extern("py_dict_new", (), c_ptr)
py_dict_set = extern("py_dict_set", (c_ptr, c_ptr, c_ptr), c_void)
py_dict_entries_used = extern("py_dict_entries_used", (c_ptr,), c_int64)
py_dict_entry_key_at = extern("py_dict_entry_key_at", (c_ptr, c_int64), c_ptr)
py_dict_entry_value_at = extern("py_dict_entry_value_at", (c_ptr, c_int64), c_ptr)
py_int_from_cstr = extern("py_int_from_cstr", (c_ptr, c_int64), c_ptr)
py_float_from_f64 = extern("py_float_from_f64", (c_double,), c_ptr)
py_float_to_f64 = extern("py_float_to_f64", (c_ptr,), c_double)
py_obj_repr = extern("py_obj_repr", (c_ptr,), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
pcc_gc_retain = extern("pcc_gc_retain", (c_ptr,), c_ptr)
strtod_c = extern("strtod", (c_ptr, c_ptr), c_double)


def _byte_at(data, i: int) -> int:
    return load_i8(data, i) & 255


def _type_of(obj) -> int:
    if is_tagged_int(obj) != 0:
        return PY_TYPE_INT
    return load_i32(obj, 8)


def _is_ws(c: int) -> int:
    if c == 32 or c == 9 or c == 10 or c == 13:
        return 1
    return 0


def _skip_ws(data, n: int, pos) -> None:
    i: int = load_i64(pos, 0)
    while i < n and _is_ws(_byte_at(data, i)) != 0:
        i = i + 1
    store_i64(pos, 0, i)


def _buf_init(buf) -> None:
    # Raw output buffer: data pointer, used byte count, allocated capacity.
    # Keep layout offsets as literals: pcc-Python library modules have no
    # module initializer that could materialize ordinary global constants.
    store_ptr(buf, 0, null())
    store_i64(buf, 8, 0)
    store_i64(buf, 16, 0)


def _buf_dispose(buf) -> None:
    data = load_ptr(buf, 0)
    if ptr_is_null(data) == 0:
        free(data)
    store_ptr(buf, 0, null())


def _buf_reserve(buf, extra: int) -> int:
    length: int = load_i64(buf, 8)
    want: int = length + extra + 1
    cap: int = load_i64(buf, 16)
    if want <= cap:
        return 0
    if cap <= 0:
        cap = 64
    while cap < want:
        next_cap: int = cap * 2
        if next_cap <= cap:
            return -1
        cap = next_cap
    data = realloc(load_ptr(buf, 0), cap)
    if ptr_is_null(data) != 0:
        return -1
    store_ptr(buf, 0, data)
    store_i64(buf, 16, cap)
    return 0


def _buf_append_bytes(buf, data, n: int) -> int:
    if n < 0:
        return -1
    if _buf_reserve(buf, n) != 0:
        return -1
    out = load_ptr(buf, 0)
    length: int = load_i64(buf, 8)
    if n > 0:
        memcpy(ptr_add(out, length), data, n)
    length = length + n
    store_i64(buf, 8, length)
    store_i8(out, length, 0)
    return 0


def _buf_append_char(buf, c: int) -> int:
    if _buf_reserve(buf, 1) != 0:
        return -1
    out = load_ptr(buf, 0)
    length: int = load_i64(buf, 8)
    store_i8(out, length, c)
    length = length + 1
    store_i64(buf, 8, length)
    store_i8(out, length, 0)
    return 0


def _buf_append_literal(buf, data, n: int) -> int:
    return _buf_append_bytes(buf, data, n)


def _hex_digit(c: int) -> int:
    if c >= 48 and c <= 57:
        return c - 48
    if c >= 97 and c <= 102:
        return c - 97 + 10
    if c >= 65 and c <= 70:
        return c - 65 + 10
    return -1


def _parse_hex4(data, n: int, pos) -> int:
    i: int = load_i64(pos, 0)
    if i + 4 > n:
        return -1
    value: int = 0
    j: int = 0
    while j < 4:
        digit: int = _hex_digit(_byte_at(data, i + j))
        if digit < 0:
            return -1
        value = (value << 4) | digit
        j = j + 1
    store_i64(pos, 0, i + 4)
    return value


def _append_utf8(buf, codepoint: int) -> int:
    if codepoint <= 127:
        return _buf_append_char(buf, codepoint)
    if codepoint <= 2047:
        if _buf_append_char(buf, 192 | (codepoint >> 6)) != 0:
            return -1
        return _buf_append_char(buf, 128 | (codepoint & 63))
    if codepoint <= 65535:
        if codepoint >= 55296 and codepoint <= 57343:
            return -1
        if _buf_append_char(buf, 224 | (codepoint >> 12)) != 0:
            return -1
        if _buf_append_char(buf, 128 | ((codepoint >> 6) & 63)) != 0:
            return -1
        return _buf_append_char(buf, 128 | (codepoint & 63))
    if codepoint <= 1114111:
        if _buf_append_char(buf, 240 | (codepoint >> 18)) != 0:
            return -1
        if _buf_append_char(buf, 128 | ((codepoint >> 12) & 63)) != 0:
            return -1
        if _buf_append_char(buf, 128 | ((codepoint >> 6) & 63)) != 0:
            return -1
        return _buf_append_char(buf, 128 | (codepoint & 63))
    return -1


def _parse_string(data, n: int, pos):
    i: int = load_i64(pos, 0)
    if i >= n or _byte_at(data, i) != 34:
        return null()
    store_i64(pos, 0, i + 1)
    buf = stack_alloc(24)
    _buf_init(buf)
    failed: int = 0
    done: int = 0
    while done == 0 and failed == 0:
        i = load_i64(pos, 0)
        if i >= n:
            failed = 1
        else:
            c: int = _byte_at(data, i)
            if c == 34:
                store_i64(pos, 0, i + 1)
                done = 1
            elif c == 92:
                i = i + 1
                if i >= n:
                    failed = 1
                else:
                    esc: int = _byte_at(data, i)
                    store_i64(pos, 0, i + 1)
                    if esc == 34 or esc == 92 or esc == 47:
                        failed = _buf_append_char(buf, esc) != 0
                    elif esc == 98:
                        failed = _buf_append_char(buf, 8) != 0
                    elif esc == 102:
                        failed = _buf_append_char(buf, 12) != 0
                    elif esc == 110:
                        failed = _buf_append_char(buf, 10) != 0
                    elif esc == 114:
                        failed = _buf_append_char(buf, 13) != 0
                    elif esc == 116:
                        failed = _buf_append_char(buf, 9) != 0
                    elif esc == 117:
                        codepoint: int = _parse_hex4(data, n, pos)
                        if codepoint < 0:
                            failed = 1
                        elif codepoint >= 55296 and codepoint <= 56319:
                            i = load_i64(pos, 0)
                            if i + 6 > n:
                                failed = 1
                            elif _byte_at(data, i) != 92 or _byte_at(data, i + 1) != 117:
                                failed = 1
                            else:
                                store_i64(pos, 0, i + 2)
                                low: int = _parse_hex4(data, n, pos)
                                if low < 56320 or low > 57343:
                                    failed = 1
                                else:
                                    codepoint = 65536 + ((codepoint - 55296) << 10) + (low - 56320)
                        elif codepoint >= 56320 and codepoint <= 57343:
                            failed = 1
                        if failed == 0 and _append_utf8(buf, codepoint) != 0:
                            failed = 1
                    else:
                        failed = 1
            elif c < 32:
                failed = 1
            else:
                if _buf_append_char(buf, c) != 0:
                    failed = 1
                else:
                    store_i64(pos, 0, i + 1)
    if failed != 0:
        _buf_dispose(buf)
        return null()
    out_data = load_ptr(buf, 0)
    if ptr_is_null(out_data) != 0:
        out_data = cstr("")
    result = py_str_new(out_data, load_i64(buf, 8))
    _buf_dispose(buf)
    return result


def _copy_token(data, start: int, end: int):
    length: int = end - start
    token = malloc(length + 1)
    if ptr_is_null(token) != 0:
        return null()
    if length > 0:
        memcpy(token, ptr_add(data, start), length)
    store_i8(token, length, 0)
    return token


def _parse_number(data, n: int, pos):
    start: int = load_i64(pos, 0)
    i: int = start
    if i < n and _byte_at(data, i) == 45:
        i = i + 1
    if i >= n or _byte_at(data, i) < 48 or _byte_at(data, i) > 57:
        return null()
    while i < n and _byte_at(data, i) >= 48 and _byte_at(data, i) <= 57:
        i = i + 1
    is_float: int = 0
    if i < n and _byte_at(data, i) == 46:
        is_float = 1
        i = i + 1
        if i >= n or _byte_at(data, i) < 48 or _byte_at(data, i) > 57:
            return null()
        while i < n and _byte_at(data, i) >= 48 and _byte_at(data, i) <= 57:
            i = i + 1
    if i < n and (_byte_at(data, i) == 101 or _byte_at(data, i) == 69):
        is_float = 1
        i = i + 1
        if i < n and (_byte_at(data, i) == 43 or _byte_at(data, i) == 45):
            i = i + 1
        if i >= n or _byte_at(data, i) < 48 or _byte_at(data, i) > 57:
            return null()
        while i < n and _byte_at(data, i) >= 48 and _byte_at(data, i) <= 57:
            i = i + 1
    token = _copy_token(data, start, i)
    if ptr_is_null(token) != 0:
        return null()
    store_i64(pos, 0, i)
    if is_float != 0:
        value: float = strtod_c(token, null())
        free(token)
        return py_float_from_f64(value)
    result = py_int_from_cstr(token, 10)
    free(token)
    return result


def _literal_matches(data, n: int, pos: int, literal, length: int) -> int:
    if pos + length > n:
        return 0
    i: int = 0
    while i < length:
        if _byte_at(data, pos + i) != _byte_at(literal, i):
            return 0
        i = i + 1
    return 1


def _parse_array(data, n: int, pos):
    i: int = load_i64(pos, 0)
    if i >= n or _byte_at(data, i) != 91:
        return null()
    store_i64(pos, 0, i + 1)
    out = py_list_new(4)
    if ptr_is_null(out) != 0:
        return null()
    done: int = 0
    while done == 0:
        _skip_ws(data, n, pos)
        i = load_i64(pos, 0)
        if i < n and _byte_at(data, i) == 93:
            store_i64(pos, 0, i + 1)
            done = 1
        else:
            value = _parse_value(data, n, pos)
            if ptr_is_null(value) != 0:
                py_decref(out)
                return null()
            py_list_append(out, value)
            py_decref(value)
            _skip_ws(data, n, pos)
            i = load_i64(pos, 0)
            if i < n and _byte_at(data, i) == 44:
                store_i64(pos, 0, i + 1)
            elif i < n and _byte_at(data, i) == 93:
                store_i64(pos, 0, i + 1)
                done = 1
            else:
                py_decref(out)
                return null()
    return out


def _parse_object(data, n: int, pos):
    i: int = load_i64(pos, 0)
    if i >= n or _byte_at(data, i) != 123:
        return null()
    store_i64(pos, 0, i + 1)
    out = py_dict_new()
    if ptr_is_null(out) != 0:
        return null()
    done: int = 0
    while done == 0:
        _skip_ws(data, n, pos)
        i = load_i64(pos, 0)
        if i < n and _byte_at(data, i) == 125:
            store_i64(pos, 0, i + 1)
            done = 1
        else:
            key = _parse_string(data, n, pos)
            if ptr_is_null(key) != 0:
                py_decref(out)
                return null()
            _skip_ws(data, n, pos)
            i = load_i64(pos, 0)
            if i >= n or _byte_at(data, i) != 58:
                py_decref(key)
                py_decref(out)
                return null()
            store_i64(pos, 0, i + 1)
            _skip_ws(data, n, pos)
            value = _parse_value(data, n, pos)
            if ptr_is_null(value) != 0:
                py_decref(key)
                py_decref(out)
                return null()
            py_dict_set(out, key, value)
            py_decref(key)
            py_decref(value)
            _skip_ws(data, n, pos)
            i = load_i64(pos, 0)
            if i < n and _byte_at(data, i) == 44:
                store_i64(pos, 0, i + 1)
            elif i < n and _byte_at(data, i) == 125:
                store_i64(pos, 0, i + 1)
                done = 1
            else:
                py_decref(out)
                return null()
    return out


def _parse_value(data, n: int, pos):
    _skip_ws(data, n, pos)
    i: int = load_i64(pos, 0)
    if i >= n:
        return null()
    c: int = _byte_at(data, i)
    if c == 34:
        return _parse_string(data, n, pos)
    if c == 123:
        return _parse_object(data, n, pos)
    if c == 91:
        return _parse_array(data, n, pos)
    if c == 116 and _literal_matches(data, n, i, cstr("true"), 4) != 0:
        store_i64(pos, 0, i + 4)
        return pcc_gc_retain(global_load_ptr("py_True"))
    if c == 102 and _literal_matches(data, n, i, cstr("false"), 5) != 0:
        store_i64(pos, 0, i + 5)
        return pcc_gc_retain(global_load_ptr("py_False"))
    if c == 110 and _literal_matches(data, n, i, cstr("null"), 4) != 0:
        store_i64(pos, 0, i + 4)
        return pcc_gc_retain(global_load_ptr("py_None"))
    if c == 78 and _literal_matches(data, n, i, cstr("NaN"), 3) != 0:
        store_i64(pos, 0, i + 3)
        return py_float_from_f64(strtod_c(cstr("nan"), null()))
    if c == 73 and _literal_matches(data, n, i, cstr("Infinity"), 8) != 0:
        store_i64(pos, 0, i + 8)
        return py_float_from_f64(strtod_c(cstr("inf"), null()))
    if c == 45 and _literal_matches(data, n, i, cstr("-Infinity"), 9) != 0:
        store_i64(pos, 0, i + 9)
        inf: float = strtod_c(cstr("inf"), null())
        return py_float_from_f64(0.0 - inf)
    return _parse_number(data, n, pos)


@c_abi_export("py_json_loads")
def py_json_loads(text):
    # Every failure below has to leave a pending exception.  Returning NULL
    # without one made a malformed document vanish: `json.loads('{"k":')`
    # answered `<null>` in compiled code where CPython raises, and a caller
    # that checked for an exception instead saw "compiled native function
    # returned NULL without exc".  `JSONDecodeError` subclasses `ValueError`,
    # so `except ValueError` catches this; a handler naming
    # `json.JSONDecodeError` specifically does not, because this helper cannot
    # reach the provider's class.  Recorded, not silently accepted.
    if ptr_is_null(text) != 0:
        py_raise_owned(
            py_exc_new(2, cstr("json.loads requires a string document"))
        )
        return null()
    if _type_of(text) != PY_TYPE_STR:
        py_raise_owned(
            py_exc_new(2, cstr("json.loads requires a string document"))
        )
        return null()
    data = py_str_utf8(text)
    n: int = py_str_byte_len(text)
    pos = stack_alloc(8)
    store_i64(pos, 0, 0)
    result = _parse_value(data, n, pos)
    if ptr_is_null(result) != 0:
        py_raise_owned(
            py_exc_new(2, cstr("json.loads could not decode the document"))
        )
        return null()
    _skip_ws(data, n, pos)
    # Preserve the established native helper contract: trailing non-whitespace
    # is tolerated after the first complete JSON value.
    return result


# Private, bounded, strict-subset AST sidecar parser. The public raw JSON
# entry and compiled Python provider retain their established contracts.
py_dict_new_presized = extern("py_dict_new_presized", (c_int64,), c_ptr)
py_dict_set_slots = extern("py_dict_set_slots", (c_ptr, c_ptr, c_ptr), c_int64)
py_list_append_from_slots = extern("py_list_append_from_slots", (c_ptr, c_ptr, c_int64), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
pcc_str_ascii_char = extern("pcc_str_ascii_char", (c_int64,), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
py_tls_exc_swap_slot = extern("py_tls_exc_swap_slot", (c_ptr,), c_void)
py_clear_exception = extern("py_clear_exception", (), c_void)
pcc_gc_register_continuation_root_node = extern(
    "pcc_gc_register_continuation_root_node", (c_ptr, c_ptr), c_ptr)
pcc_gc_unregister_continuation_root_node = extern(
    "pcc_gc_unregister_continuation_root_node", (c_ptr,), c_void)
pcc_gc_store_root_take = extern("pcc_gc_store_root_take", (c_ptr, c_ptr), c_void)


def _owned_ast_json_oom() -> None:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("owned AST JSON allocation failed")))


def _owned_ast_json_checked(obj):
    if ptr_is_null(obj) != 0:
        _owned_ast_json_oom()
    return obj


def _owned_ast_json_string(data, n: int, pos, key: int):
    # Validate the complete token before allocating. Escapes are uncommon
    # in owned sidecars; reuse the existing decoder for a proven valid token.
    start: int = load_i64(pos, 0)
    if start >= n or _byte_at(data, start) != 34:
        return null()
    i: int = start + 1
    escaped: int = 0
    while i < n:
        c: int = _byte_at(data, i)
        if c == 34:
            if escaped != 0:
                store_i64(pos, 0, start)
                return _owned_ast_json_checked(_parse_string(data, n, pos))
            length: int = i - start - 1
            store_i64(pos, 0, i + 1)
            if key != 0 and length == 1:
                cached = pcc_str_ascii_char(_byte_at(data, start + 1))
                if ptr_is_null(cached) == 0:
                    # The existing ASCII image has immortal object headers;
                    # its owned-return contract matches py_str_char_at_byte.
                    return cached
                if py_err_occurred() != 0:
                    return null()
            return _owned_ast_json_checked(py_str_new(ptr_add(data, start + 1), length))
        if c < 32 or c >= 128:
            return null()
        if c == 92:
            escaped = 1
            i = i + 1
            if i >= n:
                return null()
            esc: int = _byte_at(data, i)
            if esc == 117:
                store_i64(pos, 0, i + 1)
                point: int = _parse_hex4(data, n, pos)
                if point < 0:
                    return null()
                i = load_i64(pos, 0)
                if point >= 55296 and point <= 56319:
                    if i + 6 > n or _byte_at(data, i) != 92 or _byte_at(data, i + 1) != 117:
                        return null()
                    store_i64(pos, 0, i + 2)
                    low: int = _parse_hex4(data, n, pos)
                    if low < 56320 or low > 57343:
                        return null()
                    i = load_i64(pos, 0)
                elif point >= 56320 and point <= 57343:
                    return null()
                continue
            if esc != 34 and esc != 92 and esc != 47 and esc != 98 and esc != 102 and esc != 110 and esc != 114 and esc != 116:
                return null()
        i = i + 1
    return null()


def _owned_ast_json_integer(data, n: int, pos):
    i: int = load_i64(pos, 0)
    negative: int = 0
    if i < n and _byte_at(data, i) == 45:
        negative = 1
        i = i + 1
    if i >= n or _byte_at(data, i) < 48 or _byte_at(data, i) > 57:
        return null()
    first: int = i
    value: int = 0
    while i < n:
        c: int = _byte_at(data, i)
        if c < 48 or c > 57:
            break
        if i != first and _byte_at(data, first) == 48:
            return null()
        digit: int = c - 48
        # Conservative signed tagged range. Other numbers go through the
        # original provider, including floats, nonfinite and large integers.
        if value > (1152921504606846975 - digit) // 10:
            return null()
        value = value * 10 + digit
        i = i + 1
    if i < n:
        c = _byte_at(data, i)
        if c == 46 or c == 69 or c == 101:
            return null()
    store_i64(pos, 0, i)
    if negative != 0:
        value = 0 - value
    return _owned_ast_json_checked(py_int_from_i64(value))


def _owned_ast_json_container(data, n: int, pos, roots, depth: int, kind: int):
    # Three authoritative registered owning slots per recursion level.
    # Any failed descendant leaves its owned cells to the top-level cleanup.
    owner = ptr_add(roots, depth * 24)
    key_slot = ptr_add(owner, 8)
    value_slot = ptr_add(owner, 16)
    if kind == 123:
        out = py_dict_new_presized(0)
        closing: int = 125
    else:
        out = py_list_new(0)
        closing = 93
    if ptr_is_null(out) != 0:
        _owned_ast_json_oom()
        return null()
    pcc_gc_store_root_take(owner, out)
    if py_err_occurred() != 0:
        return null()
    i: int = load_i64(pos, 0) + 1
    store_i64(pos, 0, i)
    _skip_ws(data, n, pos)
    i = load_i64(pos, 0)
    if i < n and _byte_at(data, i) == closing:
        store_i64(pos, 0, i + 1)
    else:
        while True:
            _skip_ws(data, n, pos)
            if kind == 123:
                key = _owned_ast_json_string(data, n, pos, 1)
                if ptr_is_null(key) != 0:
                    return null()
                pcc_gc_store_root_take(key_slot, key)
                if py_err_occurred() != 0:
                    return null()
                _skip_ws(data, n, pos)
                i = load_i64(pos, 0)
                if i >= n or _byte_at(data, i) != 58:
                    return null()
                store_i64(pos, 0, i + 1)
            value = _owned_ast_json_value(data, n, pos, roots, depth + 1)
            if ptr_is_null(value) != 0:
                return null()
            pcc_gc_store_root_take(value_slot, value)
            if py_err_occurred() != 0:
                return null()
            if kind == 123:
                if py_dict_set_slots(owner, key_slot, value_slot) != 0 or py_err_occurred() != 0:
                    if py_err_occurred() == 0:
                        py_raise_owned(py_exc_new(7, cstr("owned AST JSON dictionary insertion failed")))
                    return null()
                pcc_gc_store_root_take(key_slot, null())
            else:
                length: int = py_list_len(load_ptr(owner, 0))
                py_list_append_from_slots(owner, value_slot, 0)
                if py_err_occurred() != 0:
                    return null()
                if py_list_len(load_ptr(owner, 0)) != length + 1:
                    _owned_ast_json_oom()
                    return null()
            pcc_gc_store_root_take(value_slot, null())
            if py_err_occurred() != 0:
                return null()
            _skip_ws(data, n, pos)
            i = load_i64(pos, 0)
            if i >= n:
                return null()
            c: int = _byte_at(data, i)
            if c == closing:
                store_i64(pos, 0, i + 1)
                break
            if c != 44:
                return null()
            store_i64(pos, 0, i + 1)
    result = pcc_gc_retain(load_ptr(owner, 0))
    if ptr_is_null(result) != 0:
        _owned_ast_json_oom()
        return null()
    pcc_gc_store_root_take(owner, null())
    return result


def _owned_ast_json_value(data, n: int, pos, roots, depth: int):
    # Keep recursive native stack usage bounded; deeper valid documents
    # retain the original provider path rather than being rejected.
    if depth >= 64:
        return null()
    _skip_ws(data, n, pos)
    i: int = load_i64(pos, 0)
    if i >= n:
        return null()
    c: int = _byte_at(data, i)
    if c == 34:
        return _owned_ast_json_string(data, n, pos, 0)
    if c == 123 or c == 91:
        return _owned_ast_json_container(data, n, pos, roots, depth, c)
    if c == 116 and _literal_matches(data, n, i, cstr("true"), 4) != 0:
        store_i64(pos, 0, i + 4)
        return pcc_gc_retain(global_load_ptr("py_True"))
    if c == 102 and _literal_matches(data, n, i, cstr("false"), 5) != 0:
        store_i64(pos, 0, i + 5)
        return pcc_gc_retain(global_load_ptr("py_False"))
    if c == 110 and _literal_matches(data, n, i, cstr("null"), 4) != 0:
        store_i64(pos, 0, i + 4)
        return pcc_gc_retain(global_load_ptr("py_None"))
    return _owned_ast_json_integer(data, n, pos)


@c_abi_export("pcc_json_try_loads_owned_ast")
def pcc_json_try_loads_owned_ast(text):
    # Borrow exact string; return NEW dict, NEW None (unsupported), or NULL
    # with a pending native exception. Never suppress operational failures.
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(text) != 0 or _type_of(text) != PY_TYPE_STR:
        return pcc_gc_retain(global_load_ptr("py_None"))
    data = py_str_utf8(text)
    n: int = py_str_byte_len(text)
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(data) != 0 or n < 0:
        _owned_ast_json_oom()
        return null()
    pos = stack_alloc(8)
    store_i64(pos, 0, 0)
    _skip_ws(data, n, pos)
    i: int = load_i64(pos, 0)
    if i >= n or _byte_at(data, i) != 123:
        return pcc_gc_retain(global_load_ptr("py_None"))
    # Two additional registered cells shelter the result and the original
    # TLS exception during cleanup, as in the dictionary slot protocol.
    roots = stack_alloc(1552)
    result_slot = ptr_add(roots, 1536)
    exc_slot = ptr_add(roots, 1544)
    frame_map = stack_alloc(16)
    memset(roots, 0, 1552)
    memset(frame_map, 0, 16)
    store_i32(frame_map, 0, 194)
    node = pcc_gc_register_continuation_root_node(frame_map, roots)
    if ptr_is_null(node) != 0:
        _owned_ast_json_oom()
        return null()
    result = _owned_ast_json_value(data, n, pos, roots, 0)
    if ptr_is_null(result) == 0:
        pcc_gc_store_root_take(result_slot, result)
    _skip_ws(data, n, pos)
    accepted: int = 0
    if ptr_is_null(result) == 0 and load_i64(pos, 0) == n and py_err_occurred() == 0:
        accepted = 1
    # Move the operation's original exception to an owning root before
    # retirement can invoke collectors or callbacks that touch TLS.
    py_tls_exc_swap_slot(exc_slot)
    index: int = 191
    while index >= 0:
        slot = ptr_add(roots, index * 8)
        if ptr_is_null(load_ptr(slot, 0)) == 0:
            pcc_gc_store_root_take(slot, null())
        index = index - 1
    # If cleanup alone failed, shelter that exception too. Do not silently
    # fall back in the presence of an actual operation/cleanup failure.
    if ptr_is_null(load_ptr(exc_slot, 0)) != 0 and py_err_occurred() != 0:
        py_tls_exc_swap_slot(exc_slot)
    result = null()
    if accepted != 0 and ptr_is_null(load_ptr(exc_slot, 0)) != 0:
        result = pcc_gc_retain(load_ptr(result_slot, 0))
    pcc_gc_store_root_take(result_slot, null())
    if ptr_is_null(load_ptr(exc_slot, 0)) == 0:
        py_clear_exception()
        py_tls_exc_swap_slot(exc_slot)
    pcc_gc_unregister_continuation_root_node(node)
    if py_err_occurred() != 0:
        if ptr_is_null(result) == 0:
            py_decref(result)
        return null()
    if ptr_is_null(result) == 0:
        return result
    if accepted != 0:
        _owned_ast_json_oom()
        return null()
    return pcc_gc_retain(global_load_ptr("py_None"))


def _append_u00_escape(buf, c: int) -> int:
    digits = cstr("0123456789abcdef")
    if _buf_append_literal(buf, cstr("\\u00"), 4) != 0:
        return -1
    if _buf_append_char(buf, _byte_at(digits, (c >> 4) & 15)) != 0:
        return -1
    return _buf_append_char(buf, _byte_at(digits, c & 15))


def _append_quoted_str(buf, obj) -> int:
    if ptr_is_null(obj) != 0 or _type_of(obj) != PY_TYPE_STR:
        return -1
    if _buf_append_char(buf, 34) != 0:
        return -1
    data = py_str_utf8(obj)
    n: int = py_str_byte_len(obj)
    i: int = 0
    while i < n:
        c: int = _byte_at(data, i)
        if c == 34 or c == 92:
            if _buf_append_char(buf, 92) != 0 or _buf_append_char(buf, c) != 0:
                return -1
        elif c == 10:
            if _buf_append_literal(buf, cstr("\\n"), 2) != 0:
                return -1
        elif c == 13:
            if _buf_append_literal(buf, cstr("\\r"), 2) != 0:
                return -1
        elif c == 9:
            if _buf_append_literal(buf, cstr("\\t"), 2) != 0:
                return -1
        elif c == 8:
            if _buf_append_literal(buf, cstr("\\b"), 2) != 0:
                return -1
        elif c == 12:
            if _buf_append_literal(buf, cstr("\\f"), 2) != 0:
                return -1
        elif c < 32:
            if _append_u00_escape(buf, c) != 0:
                return -1
        else:
            if _buf_append_char(buf, c) != 0:
                return -1
        i = i + 1
    return _buf_append_char(buf, 34)


def _append_repr(buf, obj) -> int:
    text = py_obj_repr(obj)
    if ptr_is_null(text) != 0:
        return -1
    result: int = _buf_append_bytes(buf, py_str_utf8(text), py_str_byte_len(text))
    py_decref(text)
    return result


def _key_cmp(a, b) -> int:
    ad = cstr("")
    bd = cstr("")
    alen: int = 0
    blen: int = 0
    if ptr_is_null(a) == 0 and _type_of(a) == PY_TYPE_STR:
        ad = py_str_utf8(a)
        alen = py_str_byte_len(a)
    if ptr_is_null(b) == 0 and _type_of(b) == PY_TYPE_STR:
        bd = py_str_utf8(b)
        blen = py_str_byte_len(b)
    n: int = alen
    if blen < n:
        n = blen
    i: int = 0
    while i < n:
        ca: int = _byte_at(ad, i)
        cb: int = _byte_at(bd, i)
        if ca < cb:
            return -1
        if ca > cb:
            return 1
        i = i + 1
    if alen < blen:
        return -1
    if alen > blen:
        return 1
    return 0


def _sort_live_dict_indices(obj, order, entries_used: int) -> int:
    count: int = 0
    i: int = 0
    while i < entries_used:
        key = py_dict_entry_key_at(obj, i)
        if ptr_is_null(key) == 0:
            store_i64(order, count * 8, i)
            count = count + 1
            py_decref(key)
        i = i + 1
    i = 1
    while i < count:
        current: int = load_i64(order, i * 8)
        current_key = py_dict_entry_key_at(obj, current)
        j: int = i - 1
        moving: int = 1
        while j >= 0 and moving != 0:
            prior: int = load_i64(order, j * 8)
            prior_key = py_dict_entry_key_at(obj, prior)
            cmp: int = _key_cmp(prior_key, current_key)
            py_decref(prior_key)
            if cmp > 0:
                store_i64(order, (j + 1) * 8, prior)
                j = j - 1
            else:
                moving = 0
        store_i64(order, (j + 1) * 8, current)
        py_decref(current_key)
        i = i + 1
    return count


def _dump_dict_entry(buf, obj, entry_index: int, sort_keys: int) -> int:
    key = py_dict_entry_key_at(obj, entry_index)
    if ptr_is_null(key) != 0:
        return 1
    value = py_dict_entry_value_at(obj, entry_index)
    result: int = _append_quoted_str(buf, key)
    if result == 0:
        result = _buf_append_literal(buf, cstr(": "), 2)
    if result == 0:
        result = _dump_value(buf, value, sort_keys)
    py_decref(key)
    if ptr_is_null(value) == 0:
        py_decref(value)
    return result


def _dump_value(buf, obj, sort_keys: int) -> int:
    if ptr_is_null(obj) != 0 or ptr_eq(obj, global_load_ptr("py_None")) != 0:
        return _buf_append_literal(buf, cstr("null"), 4)
    tag: int = _type_of(obj)
    if tag == PY_TYPE_INT:
        return _append_repr(buf, obj)
    if tag == PY_TYPE_FLOAT:
        value: float = py_float_to_f64(obj)
        if value != value:
            return _buf_append_literal(buf, cstr("NaN"), 3)
        inf: float = strtod_c(cstr("inf"), null())
        if value == inf:
            return _buf_append_literal(buf, cstr("Infinity"), 8)
        if value == 0.0 - inf:
            return _buf_append_literal(buf, cstr("-Infinity"), 9)
        return _append_repr(buf, obj)
    if tag == PY_TYPE_BOOL:
        if ptr_eq(obj, global_load_ptr("py_True")) != 0:
            return _buf_append_literal(buf, cstr("true"), 4)
        return _buf_append_literal(buf, cstr("false"), 5)
    if tag == PY_TYPE_STR:
        return _append_quoted_str(buf, obj)
    if tag == PY_TYPE_LIST:
        if _buf_append_char(buf, 91) != 0:
            return -1
        length: int = py_list_len(obj)
        i: int = 0
        while i < length:
            if i > 0 and _buf_append_literal(buf, cstr(", "), 2) != 0:
                return -1
            item = py_list_get(obj, i)
            result: int = _dump_value(buf, item, sort_keys)
            if ptr_is_null(item) == 0:
                py_decref(item)
            if result != 0:
                return -1
            i = i + 1
        return _buf_append_char(buf, 93)
    if tag == PY_TYPE_DICT:
        if _buf_append_char(buf, 123) != 0:
            return -1
        entries_used: int = py_dict_entries_used(obj)
        first: int = 1
        if sort_keys != 0 and entries_used > 0:
            order = malloc(entries_used * 8)
            if ptr_is_null(order) != 0:
                return -1
            count: int = _sort_live_dict_indices(obj, order, entries_used)
            i: int = 0
            while i < count:
                if i > 0 and _buf_append_literal(buf, cstr(", "), 2) != 0:
                    free(order)
                    return -1
                if _dump_dict_entry(buf, obj, load_i64(order, i * 8), sort_keys) != 0:
                    free(order)
                    return -1
                i = i + 1
            free(order)
        else:
            i: int = 0
            while i < entries_used:
                key = py_dict_entry_key_at(obj, i)
                if ptr_is_null(key) == 0:
                    py_decref(key)
                    if first == 0 and _buf_append_literal(buf, cstr(", "), 2) != 0:
                        return -1
                    first = 0
                    if _dump_dict_entry(buf, obj, i, sort_keys) != 0:
                        return -1
                i = i + 1
        return _buf_append_char(buf, 125)
    return _buf_append_literal(buf, cstr("null"), 4)


@c_abi_export("py_json_dumps_ex")
def py_json_dumps_ex(obj, sort_keys: int):
    buf = stack_alloc(24)
    _buf_init(buf)
    if _dump_value(buf, obj, sort_keys) != 0:
        _buf_dispose(buf)
        return null()
    data = load_ptr(buf, 0)
    if ptr_is_null(data) != 0:
        data = cstr("")
    result = py_str_new(data, load_i64(buf, 8))
    _buf_dispose(buf)
    return result


@c_abi_export("py_json_dumps")
def py_json_dumps(obj):
    return py_json_dumps_ex(obj, 0)

# Private compact canonical V2 lexical tape. Semantic eligibility belongs
# to the frontend; these helpers do not alter the public JSON API.
py_bytes_new = extern("py_bytes_new", (c_ptr, c_int64), c_ptr)


def _owned_ast_tape_reserve(buf, want: int) -> int:
    if want < 32 or want > 33554432:
        return -1
    cap: int = load_i64(buf, 16)
    if cap >= want:
        return 0
    if cap == 0:
        cap = 4096
    while cap < want:
        cap = cap * 2
    raw = realloc(load_ptr(buf, 0), cap)
    if ptr_is_null(raw) != 0:
        _owned_ast_json_oom()
        return -1
    store_ptr(buf, 0, raw)
    store_i64(buf, 16, cap)
    return 0


def _owned_ast_tape_add(buf, kind: int, start: int, end: int) -> int:
    used: int = load_i64(buf, 8)
    if start < 0 or start > 536870911 or used > 33554424:
        return -1
    if _owned_ast_tape_reserve(buf, used + 8) != 0:
        return -1
    raw = load_ptr(buf, 0)
    # Supported native targets are little endian; 3 kind bits and 29 offset
    # bits are encoded in word0, primitive byte end or subtree end in word1.
    store_i32(raw, used, (kind << 29) | start)
    store_i32(raw, used + 4, end)
    store_i64(buf, 8, used + 8)
    return (used - 32) // 8


def _owned_ast_tape_finish(buf, index: int) -> None:
    store_i32(load_ptr(buf, 0), 32 + index * 8 + 4, (load_i64(buf, 8) - 32) // 8)


def _owned_ast_tape_exact(data, n: int, pos, token, size: int) -> int:
    _skip_ws(data, n, pos)
    i: int = load_i64(pos, 0)
    if _literal_matches(data, n, i, token, size) == 0:
        return -1
    store_i64(pos, 0, i + size)
    return 0


def _owned_ast_tape_string_end(data, n: int, pos) -> int:
    i: int = load_i64(pos, 0)
    if i >= n or _byte_at(data, i) != 34:
        return -1
    i = i + 1
    while i < n:
        c: int = _byte_at(data, i)
        i = i + 1
        if c == 34:
            store_i64(pos, 0, i)
            return 0
        if c < 32 or c >= 128:
            return -1
        if c == 92:
            if i >= n:
                return -1
            esc: int = _byte_at(data, i)
            i = i + 1
            if esc == 117:
                store_i64(pos, 0, i)
                point: int = _parse_hex4(data, n, pos)
                if point < 0:
                    return -1
                i = load_i64(pos, 0)
                if point >= 55296 and point <= 56319:
                    if i + 6 > n or _byte_at(data, i) != 92 or _byte_at(data, i + 1) != 117:
                        return -1
                    store_i64(pos, 0, i + 2)
                    low: int = _parse_hex4(data, n, pos)
                    if low < 56320 or low > 57343:
                        return -1
                    i = load_i64(pos, 0)
                elif point >= 56320 and point <= 57343:
                    return -1
            elif esc != 34 and esc != 92 and esc != 47 and esc != 98 and esc != 102 and esc != 110 and esc != 114 and esc != 116:
                return -1
    return -1


def _owned_ast_tape_integer_value(data, n: int, pos) -> int:
    # Tape leaves use the existing full signed tagged-int range. The
    # sentinel is outside that range and safely representable in i64.
    invalid: int = -4611686018427387905
    i: int = load_i64(pos, 0)
    negative: int = 0
    if i < n and _byte_at(data, i) == 45:
        negative = 1
        i = i + 1
    if i >= n or _byte_at(data, i) < 48 or _byte_at(data, i) > 57:
        return invalid
    first: int = i
    limit: int = 4611686018427387903
    if negative != 0:
        limit = 4611686018427387904
    value: int = 0
    while i < n:
        c: int = _byte_at(data, i)
        if c < 48 or c > 57:
            break
        if first != i and _byte_at(data, first) == 48:
            return invalid
        digit: int = c - 48
        if value > (limit - digit) // 10:
            return invalid
        value = value * 10 + digit
        i = i + 1
    if i < n:
        c = _byte_at(data, i)
        if c == 46 or c == 69 or c == 101:
            return invalid
    store_i64(pos, 0, i)
    if negative != 0:
        return 0 - value
    return value


def _owned_ast_tape_sequence(data, n: int, pos, buf, depth: int, kind: int, start: int) -> int:
    if depth >= 64 or _owned_ast_tape_exact(data, n, pos, cstr("["), 1) != 0:
        return -1
    index: int = _owned_ast_tape_add(buf, kind, start, 0)
    if index < 0:
        return -1
    _skip_ws(data, n, pos)
    i: int = load_i64(pos, 0)
    if i < n and _byte_at(data, i) == 93:
        store_i64(pos, 0, i + 1)
        _owned_ast_tape_finish(buf, index)
        return index
    while True:
        if _owned_ast_tape_value(data, n, pos, buf, depth + 1) < 0:
            return -1
        _skip_ws(data, n, pos)
        i = load_i64(pos, 0)
        if i >= n:
            return -1
        c: int = _byte_at(data, i)
        if c == 93:
            store_i64(pos, 0, i + 1)
            _owned_ast_tape_finish(buf, index)
            return index
        if c != 44:
            return -1
        store_i64(pos, 0, i + 1)


def _owned_ast_tape_value(data, n: int, pos, buf, depth: int) -> int:
    if depth >= 64:
        return -1
    _skip_ws(data, n, pos)
    start: int = load_i64(pos, 0)
    if start >= n:
        return -1
    c: int = _byte_at(data, start)
    if c == 34:
        if _owned_ast_tape_string_end(data, n, pos) != 0:
            return -1
        return _owned_ast_tape_add(buf, 3, start, load_i64(pos, 0))
    if c == 91:
        return _owned_ast_tape_sequence(data, n, pos, buf, depth, 0, start)
    if c == 123:
        store_i64(pos, 0, start + 1)
        _skip_ws(data, n, pos)
        i: int = load_i64(pos, 0)
        kind: int = -1
        if _literal_matches(data, n, i, cstr("\"n\""), 3) != 0:
            kind = 1
        elif _literal_matches(data, n, i, cstr("\"s\""), 3) != 0:
            kind = 2
        if kind < 0:
            return -1
        store_i64(pos, 0, i + 3)
        if _owned_ast_tape_exact(data, n, pos, cstr(":"), 1) != 0:
            return -1
        # A tagged wrapper is one tape container, just like a plain array.
        # Both call value(d) -> sequence(d) -> child value(d+1); the
        # closing brace is checked only after sequence has returned. Count
        # the actual recursive frames, not the extra JSON punctuation.
        # The unchanged depth>=64 limit therefore preserves the existing
        # maximum plain-array call chain and matches frontend preflight.
        index: int = _owned_ast_tape_sequence(data, n, pos, buf, depth, kind, start)
        if index < 0 or _owned_ast_tape_exact(data, n, pos, cstr("}"), 1) != 0:
            return -1
        return index
    if c == 116 and _literal_matches(data, n, start, cstr("true"), 4) != 0:
        store_i64(pos, 0, start + 4)
        return _owned_ast_tape_add(buf, 5, start, start + 4)
    if c == 102 and _literal_matches(data, n, start, cstr("false"), 5) != 0:
        store_i64(pos, 0, start + 5)
        return _owned_ast_tape_add(buf, 5, start, start + 5)
    if c == 110 and _literal_matches(data, n, start, cstr("null"), 4) != 0:
        store_i64(pos, 0, start + 4)
        return _owned_ast_tape_add(buf, 5, start, start + 4)
    if _owned_ast_tape_integer_value(data, n, pos) < -4611686018427387904:
        return -1
    return _owned_ast_tape_add(buf, 4, start, load_i64(pos, 0))


def _owned_ast_tape_envelope(data, n: int, pos, buf) -> int:
    if _owned_ast_tape_exact(data, n, pos, cstr("{"), 1) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr("\"schema\""), 8) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr(":"), 1) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr("\"pcc.frontends.python.py_ast.v3\""), 32) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr(","), 1) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr("\"files\""), 7) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr(":"), 1) != 0:
        return -1
    _skip_ws(data, n, pos)
    files: int = _owned_ast_tape_sequence(data, n, pos, buf, 1, 0, load_i64(pos, 0))
    if files < 0 or _owned_ast_tape_exact(data, n, pos, cstr(","), 1) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr("\"module\""), 8) != 0:
        return -1
    if _owned_ast_tape_exact(data, n, pos, cstr(":"), 1) != 0:
        return -1
    module: int = _owned_ast_tape_value(data, n, pos, buf, 1)
    if module < 0 or _owned_ast_tape_exact(data, n, pos, cstr("}"), 1) != 0:
        return -1
    _skip_ws(data, n, pos)
    if load_i64(pos, 0) != n:
        return -1
    raw = load_ptr(buf, 0)
    store_i32(raw, 0, 844383056)
    store_i32(raw, 4, 1)
    store_i32(raw, 8, n)
    store_i32(raw, 12, (load_i64(buf, 8) - 32) // 8)
    store_i32(raw, 16, files)
    store_i32(raw, 20, module)
    store_i32(raw, 24, 0)
    store_i32(raw, 28, 0)
    return 0


@c_abi_export("pcc_json_scan_owned_ast_v2")
def pcc_json_scan_owned_ast_v2(text):
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(text) != 0 or _type_of(text) != PY_TYPE_STR:
        return pcc_gc_retain(global_load_ptr("py_None"))
    data = py_str_utf8(text)
    n: int = py_str_byte_len(text)
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(data) != 0 or n < 0:
        _owned_ast_json_oom()
        return null()
    if n > 16777216:
        return pcc_gc_retain(global_load_ptr("py_None"))
    pos = stack_alloc(8)
    store_i64(pos, 0, 0)
    buf = stack_alloc(24)
    _buf_init(buf)
    status: int = _owned_ast_tape_reserve(buf, 32)
    result = null()
    if status == 0:
        store_i64(buf, 8, 32)
        status = _owned_ast_tape_envelope(data, n, pos, buf)
        if status == 0 and py_err_occurred() == 0:
            result = _owned_ast_json_checked(py_bytes_new(load_ptr(buf, 0), load_i64(buf, 8)))
    _buf_dispose(buf)
    if py_err_occurred() != 0:
        if ptr_is_null(result) == 0:
            py_decref(result)
        return null()
    if ptr_is_null(result) == 0:
        return result
    return pcc_gc_retain(global_load_ptr("py_None"))


@c_abi_export("pcc_json_owned_ast_v2_token_value")
def pcc_json_owned_ast_v2_token_value(text, start: int, end: int, kind: int):
    # Diagnostic token reader. The source and immutable tape are rooted by
    # the caller; reject unsupported/corrupt spans before constructing a leaf.
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(text) != 0 or _type_of(text) != PY_TYPE_STR:
        return pcc_gc_retain(global_load_ptr("py_None"))
    data = py_str_utf8(text)
    n: int = py_str_byte_len(text)
    if py_err_occurred() != 0:
        return null()
    if ptr_is_null(data) != 0 or n < 0:
        _owned_ast_json_oom()
        return null()
    if start < 0 or end <= start or end > n:
        return pcc_gc_retain(global_load_ptr("py_None"))
    pos = stack_alloc(8)
    store_i64(pos, 0, start)
    if kind == 3:
        if _owned_ast_tape_string_end(data, end, pos) != 0 or load_i64(pos, 0) != end:
            return pcc_gc_retain(global_load_ptr("py_None"))
        store_i64(pos, 0, start)
        return _owned_ast_json_string(data, end, pos, 0)
    if kind == 4:
        value: int = _owned_ast_tape_integer_value(data, end, pos)
        if value < -4611686018427387904 or load_i64(pos, 0) != end:
            return pcc_gc_retain(global_load_ptr("py_None"))
        return _owned_ast_json_checked(py_int_from_i64(value))
    if kind == 5:
        if end - start == 4 and _literal_matches(data, end, start, cstr("true"), 4) != 0:
            return pcc_gc_retain(global_load_ptr("py_True"))
        if end - start == 5 and _literal_matches(data, end, start, cstr("false"), 5) != 0:
            return pcc_gc_retain(global_load_ptr("py_False"))
    return pcc_gc_retain(global_load_ptr("py_None"))

# Default-options provider writer. The original provider remains the authority
# for any unsupported node or key. Flush only before a generic subtree; join
# all fragments at the end so a later error has the original precedence.
py_dict_items = extern("py_dict_items", (c_ptr,), c_ptr)
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_obj_private_for_begin = extern("py_obj_private_for_begin", (c_ptr, c_ptr), c_ptr)
py_obj_private_for_next = extern("py_obj_private_for_next", (c_ptr, c_ptr), c_ptr)
py_obj_sorted_slots = extern("py_obj_sorted_slots", (c_ptr, c_ptr, c_ptr, c_int64, c_ptr), c_int64)
py_obj_call_slots_sync = extern("py_obj_call_slots_sync", (c_ptr, c_ptr, c_ptr, c_ptr), c_int64)
py_obj_truthy_rooted = extern("py_obj_truthy_rooted", (c_ptr,), c_int64)
py_str_join = extern("py_str_join", (c_ptr, c_ptr), c_ptr)
py_recursion_enter = extern("py_recursion_enter", (c_ptr, c_ptr), c_int64)
py_recursion_leave = extern("py_recursion_leave", (c_ptr, c_int64), c_void)


def _default_json_error() -> int:
    if py_err_occurred() == 0:
        py_raise_owned(py_exc_new(19, cstr("JSON writer operation failed")))
    return -1


def _default_json_take(slot, value) -> int:
    if ptr_is_null(value) != 0:
        return _default_json_error()
    pcc_gc_store_root_take(slot, value)
    if py_err_occurred() != 0:
        return -1
    return 0


def _default_json_clear(first, count: int, exc):
    # Preserve the original error across destruction of temporary owners.
    py_tls_exc_swap_slot(exc)
    i: int = count - 1
    while i >= 0:
        slot = ptr_add(first, i * 8)
        if ptr_is_null(load_ptr(slot, 0)) == 0:
            pcc_gc_store_root_take(slot, null())
        i = i - 1
    if ptr_is_null(load_ptr(exc, 0)) == 0:
        py_clear_exception()
        py_tls_exc_swap_slot(exc)


def _default_json_utf8_scalar(data, n: int, i: int, out) -> int:
    # Conservative subset of the provider's byte iterator plus ord decoder.
    # Well-formed UTF-8 and surrogate codepoints have the same scalar value;
    # anything else stays on the original provider before emitting this node.
    if i < 0 or i >= n:
        return 0
    b0: int = _byte_at(data, i)
    if b0 < 128:
        store_i64(out, 0, b0)
        return 1
    if b0 >= 194 and b0 <= 223:
        if i + 1 >= n:
            return 0
        b1: int = _byte_at(data, i + 1)
        if (b1 & 192) != 128:
            return 0
        store_i64(out, 0, ((b0 & 31) << 6) | (b1 & 63))
        return 2
    if b0 >= 224 and b0 <= 239:
        if i + 2 >= n:
            return 0
        b1 = _byte_at(data, i + 1)
        b2: int = _byte_at(data, i + 2)
        if (b1 & 192) != 128 or (b2 & 192) != 128:
            return 0
        point: int = ((b0 & 15) << 12) | ((b1 & 63) << 6) | (b2 & 63)
        if point < 2048:
            return 0
        store_i64(out, 0, point)
        return 3
    if b0 >= 240 and b0 <= 244:
        if i + 3 >= n:
            return 0
        b1 = _byte_at(data, i + 1)
        b2 = _byte_at(data, i + 2)
        b3: int = _byte_at(data, i + 3)
        if (b1 & 192) != 128 or (b2 & 192) != 128 or (b3 & 192) != 128:
            return 0
        point = ((b0 & 7) << 18) | ((b1 & 63) << 12) | ((b2 & 63) << 6) | (b3 & 63)
        if point < 65536 or point > 1114111:
            return 0
        store_i64(out, 0, point)
        return 4
    return 0


def _default_json_string_kind(obj) -> int:
    if ptr_is_null(obj) != 0 or _type_of(obj) != PY_TYPE_STR:
        return 0
    n: int = py_str_byte_len(obj)
    data = py_str_utf8(obj)
    if py_err_occurred() != 0:
        return -1
    if n < 0 or ptr_is_null(data) != 0:
        return _default_json_error()
    if n > 65536:
        return 0
    # 1: whole printable ASCII; 2: validated exact string needing escapes.
    kind: int = 1
    scalar = stack_alloc(8)
    i: int = 0
    while i < n:
        c: int = _byte_at(data, i)
        if c < 128:
            if c < 32 or c > 126 or c == 34 or c == 92:
                kind = 2
            i = i + 1
        else:
            width: int = _default_json_utf8_scalar(data, n, i, scalar)
            if width == 0:
                return 0
            kind = 2
            i = i + width
    return kind


def _default_json_u16(buf, point: int) -> int:
    digits = cstr("0123456789abcdef")
    text = stack_alloc(6)
    store_i8(text, 0, 92)
    store_i8(text, 1, 117)
    store_i8(text, 2, _byte_at(digits, (point >> 12) & 15))
    store_i8(text, 3, _byte_at(digits, (point >> 8) & 15))
    store_i8(text, 4, _byte_at(digits, (point >> 4) & 15))
    store_i8(text, 5, _byte_at(digits, point & 15))
    return _buf_append_bytes(buf, text, 6)


def _default_json_quote(buf, obj, kind: int) -> int:
    if _buf_append_char(buf, 34) != 0:
        return _default_json_error()
    data = py_str_utf8(obj)
    n: int = py_str_byte_len(obj)
    if kind == 1:
        if _buf_append_bytes(buf, data, n) != 0:
            return _default_json_error()
    else:
        scalar = stack_alloc(8)
        i: int = 0
        run: int = 0
        while i < n:
            c: int = _byte_at(data, i)
            if c >= 32 and c <= 126 and c != 34 and c != 92:
                i = i + 1
                continue
            if i > run and _buf_append_bytes(buf, ptr_add(data, run), i - run) != 0:
                return _default_json_error()
            width: int = 1
            if c == 34 or c == 92:
                if _buf_append_char(buf, 92) != 0 or _buf_append_char(buf, c) != 0:
                    return _default_json_error()
            elif c == 8:
                if _buf_append_literal(buf, cstr("\\b"), 2) != 0:
                    return _default_json_error()
            elif c == 12:
                if _buf_append_literal(buf, cstr("\\f"), 2) != 0:
                    return _default_json_error()
            elif c == 10:
                if _buf_append_literal(buf, cstr("\\n"), 2) != 0:
                    return _default_json_error()
            elif c == 13:
                if _buf_append_literal(buf, cstr("\\r"), 2) != 0:
                    return _default_json_error()
            elif c == 9:
                if _buf_append_literal(buf, cstr("\\t"), 2) != 0:
                    return _default_json_error()
            else:
                point: int = c
                if c >= 128:
                    width = _default_json_utf8_scalar(data, n, i, scalar)
                    if width == 0:
                        return _default_json_error()
                    point = load_i64(scalar, 0)
                if point > 65535:
                    point = point - 65536
                    if _default_json_u16(buf, 55296 + (point >> 10)) != 0:
                        return _default_json_error()
                    if _default_json_u16(buf, 56320 + (point & 1023)) != 0:
                        return _default_json_error()
                elif _default_json_u16(buf, point) != 0:
                    return _default_json_error()
            i = i + width
            run = i
        if i > run and _buf_append_bytes(buf, ptr_add(data, run), i - run) != 0:
            return _default_json_error()
    if _buf_append_char(buf, 34) != 0:
        return _default_json_error()
    return 0

def _default_json_flush(buf, ctx) -> int:
    fragments = ptr_add(ctx, 32)
    scratch = ptr_add(ctx, 72)
    if ptr_is_null(load_ptr(fragments, 0)) != 0:
        if _default_json_take(fragments, py_list_new(0)) != 0:
            return -1
    length: int = load_i64(buf, 8)
    if length == 0:
        return 0
    if _default_json_take(scratch, py_str_new(load_ptr(buf, 0), length)) != 0:
        return -1
    py_list_append(load_ptr(fragments, 0), load_ptr(scratch, 0))
    _default_json_clear(scratch, 1, ptr_add(ctx, 48))
    if py_err_occurred() != 0:
        return -1
    store_i64(buf, 8, 0)
    return 0


def _default_json_arg_tuple(ctx, count: int) -> int:
    return _default_json_take(ptr_add(ctx, 56), py_tuple_new(count))


def _default_json_arg(ctx, index: int, value):
    if py_err_occurred() == 0:
        py_tuple_set_item(load_ptr(ctx, 56), index, value)


def _default_json_call(ctx, callable_offset: int) -> int:
    args = ptr_add(ctx, 56)
    result = ptr_add(ctx, 64)
    status: int = -1
    if py_err_occurred() == 0:
        status = py_obj_call_slots_sync(ptr_add(ctx, callable_offset), args, null(), result)
    _default_json_clear(args, 1, ptr_add(ctx, 48))
    if status != 0 or py_err_occurred() != 0:
        return _default_json_error()
    return 0


def _default_json_context_literals(ctx) -> int:
    # These values are lazily created only for the original provider callback.
    if ptr_is_null(load_ptr(ctx, 80)) != 0:
        if _default_json_take(ptr_add(ctx, 80), py_str_new(cstr(""), 0)) != 0:
            return -1
        if _default_json_take(ptr_add(ctx, 88), py_str_new(cstr(", "), 2)) != 0:
            return -1
        if _default_json_take(ptr_add(ctx, 96), py_str_new(cstr(": "), 2)) != 0:
            return -1
    return 0


def _default_json_fallback_value(buf, ctx, source, depth: int, sort_keys: int) -> int:
    if _default_json_flush(buf, ctx) != 0 or _default_json_context_literals(ctx) != 0:
        return -1
    if _default_json_take(ptr_add(ctx, 104), py_int_from_i64(depth)) != 0:
        return -1
    if _default_json_arg_tuple(ctx, 10) != 0:
        return -1
    _default_json_arg(ctx, 0, load_ptr(source, 0))
    _default_json_arg(ctx, 1, load_ptr(ctx, 32))
    _default_json_arg(ctx, 2, load_ptr(ctx, 80))
    _default_json_arg(ctx, 3, load_ptr(ctx, 104))
    sort_obj = global_load_ptr("py_False")
    if sort_keys != 0:
        sort_obj = global_load_ptr("py_True")
    _default_json_arg(ctx, 4, sort_obj)
    _default_json_arg(ctx, 5, load_ptr(ctx, 88))
    _default_json_arg(ctx, 6, load_ptr(ctx, 96))
    _default_json_arg(ctx, 7, global_load_ptr("py_False"))
    _default_json_arg(ctx, 8, global_load_ptr("py_True"))
    _default_json_arg(ctx, 9, global_load_ptr("py_True"))
    status: int = _default_json_call(ctx, 8)
    _default_json_clear(ptr_add(ctx, 64), 1, ptr_add(ctx, 48))
    _default_json_clear(ptr_add(ctx, 104), 1, ptr_add(ctx, 48))
    if status != 0 or py_err_occurred() != 0:
        return -1
    return 0


def _default_json_fallback_str(buf, ctx, source) -> int:
    if _default_json_flush(buf, ctx) != 0 or _default_json_arg_tuple(ctx, 3) != 0:
        return -1
    _default_json_arg(ctx, 0, load_ptr(source, 0))
    _default_json_arg(ctx, 1, load_ptr(ctx, 32))
    _default_json_arg(ctx, 2, global_load_ptr("py_True"))
    status: int = _default_json_call(ctx, 24)
    _default_json_clear(ptr_add(ctx, 64), 1, ptr_add(ctx, 48))
    if status != 0 or py_err_occurred() != 0:
        return -1
    return 0


def _default_json_key(buf, ctx, key) -> int:
    obj = load_ptr(key, 0)
    if _type_of(obj) == PY_TYPE_STR:
        # Mirror the original _key_text and _encode_str activation boundaries.
        entered: int = py_recursion_enter(null(), null())
        if entered == 0:
            return -1
        py_recursion_leave(null(), entered)
        kind: int = _default_json_string_kind(obj)
        if kind < 0:
            return -1
        if kind == 0:
            return _default_json_fallback_str(buf, ctx, key)
        entered = py_recursion_enter(null(), null())
        if entered == 0:
            return -1
        status: int = _default_json_quote(buf, load_ptr(key, 0), kind)
        py_recursion_leave(null(), entered)
        return status
    # Nonexact keys go through both original callbacks, after the same sort.
    if _default_json_flush(buf, ctx) != 0 or _default_json_arg_tuple(ctx, 2) != 0:
        return -1
    _default_json_arg(ctx, 0, load_ptr(key, 0))
    _default_json_arg(ctx, 1, global_load_ptr("py_True"))
    if _default_json_call(ctx, 16) != 0:
        return -1
    text = ptr_add(ctx, 112)
    if _default_json_take(text, pcc_gc_retain(load_ptr(ctx, 64))) != 0:
        return -1
    _default_json_clear(ptr_add(ctx, 64), 1, ptr_add(ctx, 48))
    status = _default_json_fallback_str(buf, ctx, text)
    _default_json_clear(text, 1, ptr_add(ctx, 48))
    if status != 0 or py_err_occurred() != 0:
        return -1
    return 0


def _default_json_container(buf, roots, ctx, owner, depth: int, sort_keys: int, tag: int) -> int:
    snapshot = ptr_add(owner, 8)
    iterator = ptr_add(owner, 16)
    item = ptr_add(owner, 24)
    key = ptr_add(owner, 32)
    value = ptr_add(owner, 40)
    truth: int = py_obj_truthy_rooted(owner)
    if py_err_occurred() != 0:
        return -1
    if truth == 0:
        if tag == PY_TYPE_DICT:
            if _buf_append_literal(buf, cstr("{}"), 2) != 0:
                return _default_json_error()
        else:
            if _buf_append_literal(buf, cstr("[]"), 2) != 0:
                return _default_json_error()
        return 0
    if tag == PY_TYPE_DICT:
        if _buf_append_char(buf, 123) != 0:
            return _default_json_error()
        if _default_json_take(snapshot, py_dict_items(load_ptr(owner, 0))) != 0:
            return -1
        pairs = snapshot
        if sort_keys != 0:
            # The same snapshot is sorted exactly once, including any custom
            # comparator callbacks and their existing exception order.
            if py_obj_sorted_slots(snapshot, null(), null(), 0, iterator) != 0:
                return _default_json_error()
            if ptr_is_null(load_ptr(iterator, 0)) != 0 or py_err_occurred() != 0:
                return _default_json_error()
            pairs = iterator
        count: int = py_list_len(load_ptr(pairs, 0))
        if count < 0:
            return _default_json_error()
        j: int = 0
        while j < count:
            if j > 0 and _buf_append_literal(buf, cstr(", "), 2) != 0:
                return _default_json_error()
            if _default_json_take(item, py_list_get(load_ptr(pairs, 0), j)) != 0:
                return -1
            if _default_json_take(key, py_tuple_get(load_ptr(item, 0), 0)) != 0:
                return -1
            if _default_json_take(value, py_tuple_get(load_ptr(item, 0), 1)) != 0:
                return -1
            if _default_json_key(buf, ctx, key) != 0:
                return -1
            if _buf_append_literal(buf, cstr(": "), 2) != 0:
                return _default_json_error()
            if _default_json_value(buf, roots, ctx, value, depth + 1, sort_keys) != 0:
                return -1
            j = j + 1
        if _buf_append_char(buf, 125) != 0:
            return _default_json_error()
        return 0
    if _buf_append_char(buf, 91) != 0:
        return _default_json_error()
    cursor = stack_alloc(8)
    if _default_json_take(iterator, py_obj_private_for_begin(load_ptr(owner, 0), cursor)) != 0:
        return -1
    j = 0
    while True:
        next_item = py_obj_private_for_next(iterator, cursor)
        if ptr_is_null(next_item) != 0:
            if py_err_occurred() != 0:
                return -1
            break
        if _default_json_take(value, next_item) != 0:
            return -1
        if j > 0 and _buf_append_literal(buf, cstr(", "), 2) != 0:
            return _default_json_error()
        if _default_json_value(buf, roots, ctx, value, depth + 1, sort_keys) != 0:
            return -1
        j = j + 1
    if _buf_append_char(buf, 93) != 0:
        return _default_json_error()
    return 0


def _default_json_supported(obj) -> int:
    if ptr_is_null(obj) != 0:
        return 0
    if ptr_eq(obj, global_load_ptr("py_None")) != 0 or ptr_eq(obj, global_load_ptr("py_True")) != 0 or ptr_eq(obj, global_load_ptr("py_False")) != 0:
        return 1
    tag: int = _type_of(obj)
    if tag == PY_TYPE_STR:
        return _default_json_string_kind(obj)
    if tag == PY_TYPE_INT:
        return 1 if is_tagged_int(obj) != 0 else 0
    if tag == PY_TYPE_FLOAT:
        return 1
    if tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
        return 1
    return 0


def _default_json_value(buf, roots, ctx, source, depth: int, sort_keys: int) -> int:
    if py_err_occurred() != 0:
        return -1
    if depth >= 16:
        # Original provider resumes here, never repeats a consumed parent.
        return _default_json_fallback_value(buf, ctx, source, depth, sort_keys)
    obj = load_ptr(source, 0)
    supported: int = _default_json_supported(obj)
    if supported < 0:
        return -1
    if supported == 0:
        return _default_json_fallback_value(buf, ctx, source, depth, sort_keys)
    tag: int = _type_of(obj)
    if tag == PY_TYPE_DICT or tag == PY_TYPE_LIST or tag == PY_TYPE_TUPLE:
        j: int = 0
        while j < depth:
            if ptr_eq(obj, load_ptr(roots, j * 48)) != 0:
                return _default_json_fallback_value(buf, ctx, source, depth, sort_keys)
            j = j + 1
    entered: int = py_recursion_enter(null(), null())  # _encode
    if entered == 0:
        return -1
    owner = ptr_add(roots, depth * 48)
    status: int = _default_json_take(owner, pcc_gc_retain(load_ptr(source, 0)))
    if status == 0:
        status = _default_json_value_body(buf, roots, ctx, owner, depth, sort_keys, supported)
    _default_json_clear(owner, 6, ptr_add(ctx, 48))
    py_recursion_leave(null(), entered)
    if status != 0 or py_err_occurred() != 0:
        return -1
    return 0


def _default_json_value_body(buf, roots, ctx, owner, depth: int, sort_keys: int, supported: int) -> int:
    obj = load_ptr(owner, 0)
    if ptr_eq(obj, global_load_ptr("py_None")) != 0:
        return 0 if _buf_append_literal(buf, cstr("null"), 4) == 0 else _default_json_error()
    if ptr_eq(obj, global_load_ptr("py_True")) != 0:
        return 0 if _buf_append_literal(buf, cstr("true"), 4) == 0 else _default_json_error()
    if ptr_eq(obj, global_load_ptr("py_False")) != 0:
        return 0 if _buf_append_literal(buf, cstr("false"), 5) == 0 else _default_json_error()
    tag: int = _type_of(obj)
    if tag == PY_TYPE_STR:
        entered: int = py_recursion_enter(null(), null())  # _encode_str
        if entered == 0:
            return -1
        status: int = _default_json_quote(buf, obj, supported)
        py_recursion_leave(null(), entered)
        return status
    if tag == PY_TYPE_INT:
        tmp = ptr_add(owner, 40)
        if _default_json_take(tmp, py_obj_repr(obj)) != 0:
            return -1
        obj = load_ptr(tmp, 0)
        if _buf_append_bytes(buf, py_str_utf8(obj), py_str_byte_len(obj)) != 0:
            return _default_json_error()
        return 0
    if tag == PY_TYPE_FLOAT:
        entered = py_recursion_enter(null(), null())  # _float_text
        if entered == 0:
            return -1
        value: float = py_float_to_f64(obj)
        status = 0
        if value != value:
            status = _buf_append_literal(buf, cstr("NaN"), 3)
        else:
            inf: float = strtod_c(cstr("inf"), null())
            if value == inf:
                status = _buf_append_literal(buf, cstr("Infinity"), 8)
            elif value == 0.0 - inf:
                status = _buf_append_literal(buf, cstr("-Infinity"), 9)
            else:
                tmp = ptr_add(owner, 40)
                status = _default_json_take(tmp, py_obj_repr(obj))
                if status == 0:
                    text = load_ptr(tmp, 0)
                    status = _buf_append_bytes(buf, py_str_utf8(text), py_str_byte_len(text))
        py_recursion_leave(null(), entered)
        if status != 0 or py_err_occurred() != 0:
            return _default_json_error()
        return 0
    entered = py_recursion_enter(null(), null())  # _encode_array or _encode_object
    if entered == 0:
        return -1
    status = _default_json_container(buf, roots, ctx, owner, depth, sort_keys, tag)
    # Container locals retire before its logical activation leaves.
    _default_json_clear(ptr_add(owner, 8), 5, ptr_add(ctx, 48))
    py_recursion_leave(null(), entered)
    return status


@c_abi_export("pcc_json_try_dumps_default")
def pcc_json_try_dumps_default(obj, sort_keys: int, encode, key_text, encode_str):
    # NEW None only means root not admitted, before any traversal or callback.
    # NEW str means the whole original operation completed; NULL is an error.
    if py_err_occurred() != 0:
        return null()
    supported: int = _default_json_supported(obj)
    if supported < 0:
        return null()
    if supported == 0 or (sort_keys != 0 and sort_keys != 1):
        return pcc_gc_retain(global_load_ptr("py_None"))
    buf = stack_alloc(24)
    _buf_init(buf)
    # 16 x six cells and 15 context cells (including result/exception and
    # lazily allocated callback argument/fragment ownership).
    roots = stack_alloc(888)
    memset(roots, 0, 888)
    frame_map = stack_alloc(16)
    memset(frame_map, 0, 16)
    store_i32(frame_map, 0, 111)
    node = pcc_gc_register_continuation_root_node(frame_map, roots)
    if ptr_is_null(node) != 0:
        _default_json_error()
        return null()
    ctx = ptr_add(roots, 768)
    result_slot = ptr_add(ctx, 40)
    exc = ptr_add(ctx, 48)
    status: int = _default_json_take(ctx, pcc_gc_retain(obj))
    if status == 0:
        status = _default_json_take(ptr_add(ctx, 8), pcc_gc_retain(encode))
    if status == 0:
        status = _default_json_take(ptr_add(ctx, 16), pcc_gc_retain(key_text))
    if status == 0:
        status = _default_json_take(ptr_add(ctx, 24), pcc_gc_retain(encode_str))
    if status == 0:
        status = _default_json_value(buf, roots, ctx, ctx, 0, sort_keys)
    if status == 0 and py_err_occurred() == 0:
        if ptr_is_null(load_ptr(ctx, 32)) != 0:
            status = _default_json_take(result_slot, py_str_new(load_ptr(buf, 0), load_i64(buf, 8)))
        else:
            status = _default_json_flush(buf, ctx)
            if status == 0:
                status = _default_json_context_literals(ctx)
            if status == 0:
                status = _default_json_take(result_slot, py_str_join(load_ptr(ctx, 80), load_ptr(ctx, 32)))
    if status != 0 and py_err_occurred() == 0:
        _default_json_error()
    # All active value frames have retired. The context cleanup preserves the
    # operation exception separately from the successful result.
    py_tls_exc_swap_slot(exc)
    i: int = 14
    while i >= 0:
        slot = ptr_add(ctx, i * 8)
        if ptr_eq(slot, result_slot) == 0 and ptr_eq(slot, exc) == 0:
            if ptr_is_null(load_ptr(slot, 0)) == 0:
                pcc_gc_store_root_take(slot, null())
        i = i - 1
    _buf_dispose(buf)
    if ptr_is_null(load_ptr(exc, 0)) != 0 and py_err_occurred() != 0:
        py_tls_exc_swap_slot(exc)
    result = null()
    if status == 0 and ptr_is_null(load_ptr(exc, 0)) != 0:
        result = pcc_gc_retain(load_ptr(result_slot, 0))
    pcc_gc_store_root_take(result_slot, null())
    if ptr_is_null(load_ptr(exc, 0)) == 0:
        py_clear_exception()
        py_tls_exc_swap_slot(exc)
    pcc_gc_unregister_continuation_root_node(node)
    if py_err_occurred() != 0:
        if ptr_is_null(result) == 0:
            py_decref(result)
        return null()
    if ptr_is_null(result) != 0:
        _default_json_error()
    return result
