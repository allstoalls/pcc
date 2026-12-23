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
py_tuple_get = extern("py_tuple_get", (c_ptr, c_int64), c_ptr)
py_tuple_len = extern("py_tuple_len", (c_ptr,), c_int64)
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
py_err_occurred = extern("py_err_occurred", (), c_int64)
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
    i = i + 1
    run: int = i
    while i < n and _byte_at(data, i) != 34 and _byte_at(data, i) != 92 and _byte_at(data, i) >= 32:
        i = i + 1
    if i < n and _byte_at(data, i) == 34:
        # No escape: the text is the string.
        store_i64(pos, 0, i + 1)
        return py_str_new(ptr_add(data, run), i - run)
    buf = stack_alloc(24)
    _buf_init(buf)
    failed: int = 0
    done: int = 0
    while failed == 0 and done == 0:
        if i >= n or _byte_at(data, i) < 32:
            failed = 1
        elif _byte_at(data, i) != 34 and _byte_at(data, i) != 92:
            i = i + 1
        else:
            if i > run and _buf_append_bytes(buf, ptr_add(data, run), i - run) != 0:
                failed = 1
            elif _byte_at(data, i) == 34:
                i = i + 1
                done = 1
            else:
                store_i64(pos, 0, i + 1)
                failed = _parse_escape(data, n, pos, buf)
                i = load_i64(pos, 0)
                run = i
    if failed != 0:
        _buf_dispose(buf)
        return null()
    store_i64(pos, 0, i)
    out_data = load_ptr(buf, 0)
    if ptr_is_null(out_data) != 0:
        out_data = cstr("")
    result = py_str_new(out_data, load_i64(buf, 8))
    _buf_dispose(buf)
    return result


def _parse_escape(data, n: int, pos, buf) -> int:
    """Append the character the escape after a backslash names; 1 if invalid.

    A lone surrogate is valid JSON text but goes to the general decoder.
    """
    i: int = load_i64(pos, 0)
    if i >= n:
        return 1
    esc: int = _byte_at(data, i)
    store_i64(pos, 0, i + 1)
    c: int = 0
    if esc == 34 or esc == 92 or esc == 47:
        c = esc
    elif esc == 98:
        c = 8
    elif esc == 102:
        c = 12
    elif esc == 110:
        c = 10
    elif esc == 114:
        c = 13
    elif esc == 116:
        c = 9
    if c != 0:
        return 0 if _buf_append_char(buf, c) == 0 else 1
    if esc != 117:
        return 1
    point: int = _parse_hex4(data, n, pos)
    if point < 0:
        return 1
    if point >= 55296 and point <= 57343:
        i = load_i64(pos, 0)
        if point > 56319 or i + 6 > n:
            return 1
        if _byte_at(data, i) != 92 or _byte_at(data, i + 1) != 117:
            return 1
        store_i64(pos, 0, i + 2)
        low: int = _parse_hex4(data, n, pos)
        if low < 56320 or low > 57343:
            return 1
        point = 65536 + ((point - 55296) << 10) + (low - 56320)
    return 0 if _append_utf8(buf, point) == 0 else 1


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
    digits: int = i
    while i < n and _byte_at(data, i) >= 48 and _byte_at(data, i) <= 57:
        i = i + 1
    if _byte_at(data, digits) == 48 and i > digits + 1:
        return null()
    if i > digits + 4000:
        # int() has a limit on the digits it converts.
        return null()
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


def _parse_container(data, n: int, pos, depth: int, closing: int):
    """The list or dict whose opening bracket was just read."""
    if closing == 125:
        out = py_dict_new()
    else:
        out = py_list_new(4)
    if ptr_is_null(out) != 0:
        return null()
    _skip_ws(data, n, pos)
    i: int = load_i64(pos, 0)
    if i < n and _byte_at(data, i) == closing:
        store_i64(pos, 0, i + 1)
        return out
    while True:
        key = null()
        if closing == 125:
            _skip_ws(data, n, pos)
            key = _parse_string(data, n, pos)
            if ptr_is_null(key) != 0:
                break
            _skip_ws(data, n, pos)
            i = load_i64(pos, 0)
            if i >= n or _byte_at(data, i) != 58:
                py_decref(key)
                break
            store_i64(pos, 0, i + 1)
        value = _parse_value(data, n, pos, depth + 1)
        if ptr_is_null(value) != 0:
            if closing == 125:
                py_decref(key)
            break
        if closing == 125:
            py_dict_set(out, key, value)
            py_decref(key)
        else:
            py_list_append(out, value)
        py_decref(value)
        _skip_ws(data, n, pos)
        i = load_i64(pos, 0)
        if i >= n:
            break
        c: int = _byte_at(data, i)
        store_i64(pos, 0, i + 1)
        if c == closing:
            return out
        if c != 44:
            break
    py_decref(out)
    return null()


def _parse_value(data, n: int, pos, depth: int):
    if depth >= 64:
        # Bounded native stack; the general decoder has Python's own limit.
        return null()
    _skip_ws(data, n, pos)
    i: int = load_i64(pos, 0)
    if i >= n:
        return null()
    c: int = _byte_at(data, i)
    if c == 34:
        return _parse_string(data, n, pos)
    if c == 123 or c == 91:
        store_i64(pos, 0, i + 1)
        return _parse_container(data, n, pos, depth, c + 2)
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


@c_abi_export("pcc_json_try_loads")
def pcc_json_try_loads(text):
    """The value of a valid JSON document, or None to use the general decoder.

    None stands for everything else: an invalid document, whose error the
    decoder in pcc/stdlib/json reports, and the rare valid ones left to it
    (a lone surrogate, deep nesting, a huge integer, ``null`` itself).
    """
    if ptr_is_null(text) == 0 and _type_of(text) == PY_TYPE_STR:
        data = py_str_utf8(text)
        n: int = py_str_byte_len(text)
        pos = stack_alloc(8)
        store_i64(pos, 0, 0)
        result = _parse_value(data, n, pos, 0)
        if ptr_is_null(result) == 0:
            _skip_ws(data, n, pos)
            if load_i64(pos, 0) == n and py_err_occurred() == 0:
                return result
            py_decref(result)
        if py_err_occurred() != 0:
            return null()
    return pcc_gc_retain(global_load_ptr("py_None"))


# Private, bounded, strict-subset AST sidecar parser.
py_dict_new_presized = extern("py_dict_new_presized", (c_int64,), c_ptr)
py_dict_set_slots = extern("py_dict_set_slots", (c_ptr, c_ptr, c_ptr), c_int64)
py_list_append_from_slots = extern("py_list_append_from_slots", (c_ptr, c_ptr, c_int64), c_void)
py_int_from_i64 = extern("py_int_from_i64", (c_int64,), c_ptr)
pcc_str_ascii_char = extern("pcc_str_ascii_char", (c_int64,), c_ptr)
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


# The writer returns 0 when it wrote the value and 1 to decline: the value,
# a key or the text is not one it writes exactly as CPython does, or memory
# ran out. No Python code runs before it declines, so pcc/stdlib/json starts
# over with its general encoder.
_DUMPS_SORT_KEYS = 1
_DUMPS_ENSURE_ASCII = 2
_DUMPS_ALLOW_NAN = 4
_DUMPS_MAX_DEPTH = 64
# The writer's fixed arguments, followed by the containers being written.
_DUMPS_ITEM_SEPARATOR = 0
_DUMPS_KEY_SEPARATOR = 8
_DUMPS_FLAGS = 16
_DUMPS_PARENTS = 24


def _utf8_scalar(data, n: int, i: int, out) -> int:
    """Decode one code point, a surrogate included; its width, 0 if invalid."""
    b0: int = _byte_at(data, i)
    width: int = 0
    point: int = 0
    if b0 >= 194 and b0 <= 223:
        width = 2
        point = b0 & 31
    elif b0 >= 224 and b0 <= 239:
        width = 3
        point = b0 & 15
    elif b0 >= 240 and b0 <= 244:
        width = 4
        point = b0 & 7
    if width == 0 or i + width > n:
        return 0
    j: int = 1
    while j < width:
        c: int = _byte_at(data, i + j)
        if (c & 192) != 128:
            return 0
        point = (point << 6) | (c & 63)
        j = j + 1
    store_i64(out, 0, point)
    return width


def _write_u16_escape(buf, point: int) -> int:
    digits = cstr("0123456789abcdef")
    text = stack_alloc(8)
    store_i8(text, 0, 92)
    store_i8(text, 1, 117)
    store_i8(text, 2, _byte_at(digits, (point >> 12) & 15))
    store_i8(text, 3, _byte_at(digits, (point >> 8) & 15))
    store_i8(text, 4, _byte_at(digits, (point >> 4) & 15))
    store_i8(text, 5, _byte_at(digits, point & 15))
    return _buf_append_bytes(buf, text, 6)


def _write_string(buf, obj, ensure_ascii: int) -> int:
    data = py_str_utf8(obj)
    n: int = py_str_byte_len(obj)
    if ptr_is_null(data) != 0 or _buf_append_char(buf, 34) != 0:
        return 1
    scalar = stack_alloc(8)
    i: int = 0
    run: int = 0
    while i < n:
        c: int = _byte_at(data, i)
        if c >= 32 and c != 34 and c != 92 and (c < 127 or ensure_ascii == 0):
            i = i + 1
            continue
        if i > run and _buf_append_bytes(buf, ptr_add(data, run), i - run) != 0:
            return 1
        width: int = 1
        failed: int = 0
        short: int = 0
        if c == 34 or c == 92:
            short = c
        elif c == 8:
            short = 98
        elif c == 9:
            short = 116
        elif c == 10:
            short = 110
        elif c == 12:
            short = 102
        elif c == 13:
            short = 114
        if short != 0:
            failed = _buf_append_char(buf, 92)
            if failed == 0:
                failed = _buf_append_char(buf, short)
        elif c < 128:
            failed = _write_u16_escape(buf, c)
        else:
            width = _utf8_scalar(data, n, i, scalar)
            if width == 0:
                return 1
            point: int = load_i64(scalar, 0)
            if point > 65535:
                point = point - 65536
                failed = _write_u16_escape(buf, 55296 + (point >> 10))
                point = 56320 + (point & 1023)
            if failed == 0:
                failed = _write_u16_escape(buf, point)
        if failed != 0:
            return 1
        i = i + width
        run = i
    if i > run and _buf_append_bytes(buf, ptr_add(data, run), i - run) != 0:
        return 1
    return 0 if _buf_append_char(buf, 34) == 0 else 1


def _write_str_object(buf, text) -> int:
    """Append a new string's text and release it."""
    if ptr_is_null(text) != 0:
        return 1
    result: int = _buf_append_bytes(buf, py_str_utf8(text), py_str_byte_len(text))
    py_decref(text)
    return 0 if result == 0 else 1


def _write_scalar(buf, obj, flags: int) -> int:
    """None, a bool, an int or a float."""
    if ptr_eq(obj, global_load_ptr("py_None")) != 0:
        return 0 if _buf_append_literal(buf, cstr("null"), 4) == 0 else 1
    if ptr_eq(obj, global_load_ptr("py_True")) != 0:
        return 0 if _buf_append_literal(buf, cstr("true"), 4) == 0 else 1
    if ptr_eq(obj, global_load_ptr("py_False")) != 0:
        return 0 if _buf_append_literal(buf, cstr("false"), 5) == 0 else 1
    if is_tagged_int(obj) != 0:
        return _write_str_object(buf, py_obj_repr(obj))
    if _type_of(obj) != PY_TYPE_FLOAT:
        return 1
    value: float = py_float_to_f64(obj)
    inf: float = strtod_c(cstr("inf"), null())
    if value == value and value != inf and value != 0.0 - inf:
        return _write_str_object(buf, py_obj_repr(obj))
    if (flags & _DUMPS_ALLOW_NAN) == 0:
        return 1
    result: int = 0
    if value != value:
        result = _buf_append_literal(buf, cstr("NaN"), 3)
    elif value == inf:
        result = _buf_append_literal(buf, cstr("Infinity"), 8)
    else:
        result = _buf_append_literal(buf, cstr("-Infinity"), 9)
    return 0 if result == 0 else 1


def _key_order(obj, left: int, right: int) -> int:
    """Compare two string keys by code point, which UTF-8 bytes preserve."""
    a = py_dict_entry_key_at(obj, left)
    b = py_dict_entry_key_at(obj, right)
    ad = py_str_utf8(a)
    bd = py_str_utf8(b)
    alen: int = py_str_byte_len(a)
    blen: int = py_str_byte_len(b)
    result: int = alen - blen
    i: int = 0
    while i < alen and i < blen:
        if _byte_at(ad, i) != _byte_at(bd, i):
            result = _byte_at(ad, i) - _byte_at(bd, i)
            break
        i = i + 1
    py_decref(a)
    py_decref(b)
    return result


def _sort_entries(obj, order, count: int) -> int:
    """Merge sort the entry indexes in ``order`` by key; 1 without memory."""
    spare = malloc(count * 8 + 8)
    if ptr_is_null(spare) != 0:
        return 1
    source = order
    target = spare
    width: int = 1
    while width < count:
        start: int = 0
        while start < count:
            middle: int = start + width
            if middle > count:
                middle = count
            end: int = middle + width
            if end > count:
                end = count
            i: int = start
            j: int = middle
            k: int = start
            while k < end:
                left: int = 0
                if j >= end:
                    left = 1
                elif i < middle:
                    if _key_order(obj, load_i64(source, i * 8), load_i64(source, j * 8)) <= 0:
                        left = 1
                if left != 0:
                    store_i64(target, k * 8, load_i64(source, i * 8))
                    i = i + 1
                else:
                    store_i64(target, k * 8, load_i64(source, j * 8))
                    j = j + 1
                k = k + 1
            start = end
        swap = source
        source = target
        target = swap
        width = width * 2
    if ptr_eq(source, order) == 0:
        memcpy(order, source, count * 8)
    free(spare)
    return 0


def _write_key(buf, key, flags: int) -> int:
    if is_tagged_int(key) == 0 and _type_of(key) == PY_TYPE_STR:
        return _write_string(buf, key, flags & _DUMPS_ENSURE_ASCII)
    if (flags & _DUMPS_SORT_KEYS) != 0 or _buf_append_char(buf, 34) != 0:
        return 1
    if _write_scalar(buf, key, flags) != 0:
        return 1
    return 0 if _buf_append_char(buf, 34) == 0 else 1


def _write_separator(buf, style, offset: int) -> int:
    text = load_ptr(style, offset)
    return _buf_append_bytes(buf, py_str_utf8(text), py_str_byte_len(text))


def _write_dict(buf, obj, style, depth: int) -> int:
    flags: int = load_i64(style, _DUMPS_FLAGS)
    used: int = py_dict_entries_used(obj)
    order = malloc(used * 8 + 8)
    if ptr_is_null(order) != 0:
        return 1
    count: int = 0
    result: int = 0
    i: int = 0
    while i < used:
        key = py_dict_entry_key_at(obj, i)
        if ptr_is_null(key) == 0:
            if (flags & _DUMPS_SORT_KEYS) != 0 and (is_tagged_int(key) != 0 or _type_of(key) != PY_TYPE_STR):
                result = 1
            py_decref(key)
            store_i64(order, count * 8, i)
            count = count + 1
        i = i + 1
    if result == 0 and (flags & _DUMPS_SORT_KEYS) != 0:
        result = _sort_entries(obj, order, count)
    if result == 0:
        result = _buf_append_char(buf, 123)
    i = 0
    while result == 0 and i < count:
        entry: int = load_i64(order, i * 8)
        if i > 0:
            result = _write_separator(buf, style, _DUMPS_ITEM_SEPARATOR)
        if result == 0:
            key = py_dict_entry_key_at(obj, entry)
            result = 1
            if ptr_is_null(key) == 0:
                result = _write_key(buf, key, flags)
                py_decref(key)
        if result == 0:
            result = _write_separator(buf, style, _DUMPS_KEY_SEPARATOR)
        if result == 0:
            value = py_dict_entry_value_at(obj, entry)
            result = 1
            if ptr_is_null(value) == 0:
                result = _write_value(buf, value, style, depth)
                py_decref(value)
        i = i + 1
    free(order)
    if result == 0:
        result = _buf_append_char(buf, 125)
    return 0 if result == 0 else 1


def _write_value(buf, obj, style, depth: int) -> int:
    if ptr_is_null(obj) != 0:
        return 1
    if is_tagged_int(obj) != 0:
        return _write_scalar(buf, obj, 0)
    tag: int = _type_of(obj)
    if tag == PY_TYPE_STR:
        return _write_string(buf, obj, load_i64(style, _DUMPS_FLAGS) & _DUMPS_ENSURE_ASCII)
    if tag != PY_TYPE_LIST and tag != PY_TYPE_TUPLE and tag != PY_TYPE_DICT:
        return _write_scalar(buf, obj, load_i64(style, _DUMPS_FLAGS))
    if depth >= _DUMPS_MAX_DEPTH:
        return 1
    i: int = 0
    while i < depth:
        if ptr_eq(load_ptr(style, _DUMPS_PARENTS + i * 8), obj) != 0:
            return 1
        i = i + 1
    store_ptr(style, _DUMPS_PARENTS + depth * 8, obj)
    if tag == PY_TYPE_DICT:
        return _write_dict(buf, obj, style, depth + 1)
    result: int = _buf_append_char(buf, 91)
    i = 0
    while result == 0:
        # The length is read again each time: another thread may change a list.
        length: int = 0
        if tag == PY_TYPE_LIST:
            length = py_list_len(obj)
        else:
            length = py_tuple_len(obj)
        if i >= length:
            break
        if i > 0:
            result = _write_separator(buf, style, _DUMPS_ITEM_SEPARATOR)
        if result == 0:
            if tag == PY_TYPE_LIST:
                item = py_list_get(obj, i)
            else:
                item = py_tuple_get(obj, i)
            result = 1
            if ptr_is_null(item) == 0:
                result = _write_value(buf, item, style, depth + 1)
                py_decref(item)
        i = i + 1
    if result == 0:
        result = _buf_append_char(buf, 93)
    return 0 if result == 0 else 1


@c_abi_export("pcc_json_try_dumps")
def pcc_json_try_dumps(obj, item_separator, key_separator, flags: int):
    """json.dumps without an indent for exact builtin values, or None.

    ``flags`` is _DUMPS_SORT_KEYS, _DUMPS_ENSURE_ASCII and _DUMPS_ALLOW_NAN.
    None means the general encoder has to do it, errors included.
    """
    result = null()
    if (ptr_is_null(item_separator) == 0 and _type_of(item_separator) == PY_TYPE_STR
            and ptr_is_null(key_separator) == 0 and _type_of(key_separator) == PY_TYPE_STR):
        buf = stack_alloc(24)
        _buf_init(buf)
        style = stack_alloc(536)
        store_ptr(style, _DUMPS_ITEM_SEPARATOR, item_separator)
        store_ptr(style, _DUMPS_KEY_SEPARATOR, key_separator)
        store_i64(style, _DUMPS_FLAGS, flags)
        if _write_value(buf, obj, style, 0) == 0:
            result = py_str_new(load_ptr(buf, 0), load_i64(buf, 8))
        _buf_dispose(buf)
    if py_err_occurred() != 0:
        if ptr_is_null(result) == 0:
            py_decref(result)
        return null()
    if ptr_is_null(result) != 0:
        return pcc_gc_retain(global_load_ptr("py_None"))
    return result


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
    if _owned_ast_tape_exact(data, n, pos, cstr("\"pcc.frontends.python.py_ast.v4\""), 32) != 0:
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
