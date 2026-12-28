"""pcc-Python runtime ported from the removed C file py_dunder.c."""

__pcc_runtime_port__ = True

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYINSTANCEOBJECT_CLS_OFFSET,
    PYOBJECTHEADER_FLAGS_OFFSET,
    PY_FLAG_CLASS_DICT_SUBCLASS,
    PY_TYPE_BOOL,
    PY_TYPE_CLASS,
    PY_TYPE_FUNC,
    PY_TYPE_GEN,
    PY_TYPE_INSTANCE,
    PY_TYPE_INT,
    PY_TYPE_STATICMETHOD,
    PY_TYPE_STR,
    PY_TYPE_USER_CLASS_START,
    PY_TYPE_WEAKREF,
)

from pcc.extern import extern, c_abi_export, c_int32, c_int64, c_ptr, c_void
from pcc.unsafe import (
    atomic_rmw_i32,
    atomic_rmw_i64,
    call_void_ptr1,
    cstr,
    free,
    global_addr,
    global_load_ptr,
    is_tagged_int,
    load_i8,
    load_i32,
    load_i64,
    load_ptr,
    logical_shift_left_i64,
    logical_shift_right_i64,
    malloc,
    null,
    ptr_eq,
    ptr_is_null,
    ptr_to_int,
    stack_alloc,
    store_i8,
    store_i32,
    store_i64,
    store_ptr,
    untag_int,
)


py_bigint_from_any = extern("py_bigint_from_any", (c_ptr,), c_ptr)
py_bigint_to_cstr = extern("py_bigint_to_cstr", (c_ptr,), c_ptr)
py_bigint_to_base_cstr = extern("py_bigint_to_base_cstr", (c_ptr, c_int32, c_int32), c_ptr)
py_obj_special_state = extern("py_obj_special_state", (c_ptr, c_ptr), c_int64)
py_user_special_dispatch = extern(
    "py_user_special_dispatch",
    (c_ptr, c_ptr, c_ptr, c_ptr, c_int64, c_int64, c_ptr, c_ptr), c_ptr,
)
py_class_lookup = extern("py_class_lookup", (c_ptr, c_ptr), c_ptr)
pcc_class_attr_lookup_in_mro = extern("pcc_class_attr_lookup_in_mro", (c_ptr, c_ptr), c_ptr)
pcc_class_dict_base = extern("pcc_class_dict_base", (c_ptr,), c_ptr)
py_instance_text_function = extern("py_instance_text_function", (c_ptr, c_int64, c_ptr), c_ptr)
py_instance_special_function = extern("py_instance_special_function", (c_ptr, c_int64, c_ptr), c_ptr)
pcc_class_lacks_special = extern("pcc_class_lacks_special", (c_ptr, c_int64), c_int64)
# The numbers of the names in py_class_special's table.
_SPECIAL_EQ = 0
_SPECIAL_DEL = 16
_SPECIAL_HASH = 17
py_obj_special_present = extern("py_obj_special_present", (c_ptr, c_ptr), c_int64)
py_exc_matches = extern("py_exc_matches", (c_ptr, c_ptr), c_int64)
py_exc_builtin_class = extern("py_exc_builtin_class", (c_int64,), c_ptr)
py_raise_named_error = extern("py_raise_named_error", (c_int64, c_ptr, c_ptr, c_ptr), c_ptr)
py_raise_type_named_error = extern("py_raise_type_named_error", (c_ptr, c_ptr, c_ptr), c_ptr)
py_err_occurred = extern("py_err_occurred", (), c_int64)
pcc_capi_is_cext_type_tag = extern("pcc_capi_is_cext_type_tag", (c_int64,), c_int64)
PyCallable_Check = extern("PyCallable_Check", (c_ptr,), c_int32)
py_bool_from_bit = extern("py_bool_from_bit", (c_int32,), c_ptr)
py_clear_exception = extern("py_clear_exception", (), c_void)
py_current_exception = extern("py_current_exception", (), c_ptr)
py_err_report_unraisable = extern("py_err_report_unraisable", (c_ptr, c_ptr), c_void)
py_exc_new = extern("py_exc_new", (c_int64, c_ptr), c_ptr)
py_runtime_error_if_unset = extern(
    "py_runtime_error_if_unset", (c_ptr, c_ptr), c_ptr
)
py_int_to_i64 = extern("py_int_to_i64", (c_ptr, c_ptr), c_int64)
py_incref = extern("py_incref", (c_ptr,), c_void)
py_raise = extern("py_raise", (c_ptr,), c_void)
# py_raise increfs; a caller that created the exception must release it.
py_raise_owned = extern("py_raise_owned", (c_ptr,), c_void)
py_str_new = extern("py_str_new", (c_ptr, c_int64), c_ptr)
py_decref = extern("py_decref", (c_ptr,), c_void)
py_obj_index = extern("py_obj_index", (c_ptr,), c_ptr)
py_obj_format = extern("py_obj_format", (c_ptr, c_ptr), c_ptr)
py_obj_type_name = extern("py_obj_type_name", (c_ptr,), c_ptr)
py_obj_hash = extern("py_obj_hash", (c_ptr,), c_int64)
py_str_payload = extern("py_str_payload", (c_ptr,), c_ptr)
py_str_utf8 = extern("py_str_utf8", (c_ptr,), c_ptr)
py_str_byte_len = extern("py_str_byte_len", (c_ptr,), c_int64)
py_tuple_new = extern("py_tuple_new", (c_int64,), c_ptr)
py_tuple_set_item = extern("py_tuple_set_item", (c_ptr, c_int64, c_ptr), c_void)
py_func_call = extern("py_func_call", (c_ptr, c_ptr), c_ptr)
py_obj_call = extern("py_obj_call", (c_ptr, c_ptr, c_ptr), c_ptr)
pcc_gc_pointer_is_managed = extern("pcc_gc_pointer_is_managed", (c_ptr,), c_int64)
py_gen_finalize = extern("py_gen_finalize", (c_ptr,), c_void)
py_gen_finalize_pending = extern("py_gen_finalize_pending", (c_ptr,), c_int64)
pcc_gc_alloc = extern("pcc_gc_alloc", (c_int64, c_int32, c_int32), c_ptr)
strlen = extern("strlen", (c_ptr,), c_int64)
strcmp = extern("strcmp", (c_ptr, c_ptr), c_int32)
pcc_diagnostics_runtime_log_event_code = extern("pcc_diagnostics_runtime_log_event_code", (c_int32, c_int32, c_int64, c_int64, c_ptr), c_void)
py_tls_exc_set = extern("py_tls_exc_set", (c_ptr,), c_void)
pcc_refcount_incref = extern("pcc_refcount_incref", (c_ptr,), c_int64)
pcc_refcount_decref = extern("pcc_refcount_decref", (c_ptr,), c_int64)
pcc_py_gc_minor_graph_lock = extern("pcc_py_gc_minor_graph_lock", (), c_void)
pcc_py_gc_minor_graph_unlock = extern("pcc_py_gc_minor_graph_unlock", (), c_void)

# One temporary owner keeps self alive if the finalizer drops every ordinary
# reference, across the whole callback and its cleanup. The one collector
# needs no address lease beside it. No frame retirement transfers this owner.


def _finalizer_owner_enter(slot: c_ptr) -> None:
    pcc_py_gc_minor_graph_lock()
    value = load_ptr(slot, 0)
    pcc_refcount_incref(value)
    flags: int = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)
    # Match py_gen_finalize_from_dealloc: a real temporary owner revives the
    # terminal object for its callback.
    store_i32(value, PYOBJECTHEADER_FLAGS_OFFSET, flags & ~524288)
    pcc_py_gc_minor_graph_unlock()


def _finalizer_owner_leave(slot: c_ptr, was_deallocating: int) -> None:
    pcc_py_gc_minor_graph_lock()
    value = load_ptr(slot, 0)
    # Avoid recursive deallocation. Zero resumes the enclosing deallocator;
    # a positive count belongs to a real resurrection owner.
    remaining: int = pcc_refcount_decref(value)
    if was_deallocating != 0 and remaining == 0:
        flags: int = load_i32(value, PYOBJECTHEADER_FLAGS_OFFSET)
        store_i32(value, PYOBJECTHEADER_FLAGS_OFFSET, flags | 524288)
    store_ptr(slot, 0, null())
    pcc_py_gc_minor_graph_unlock()


def _type_of(obj) -> int:
    if is_tagged_int(obj):
        return PY_TYPE_INT
    return load_i32(obj, 8)


def _load_instance_cls(o):
    return load_ptr(o, PYINSTANCEOBJECT_CLS_OFFSET)


def _dunder_require_result(result, helper_name, message):
    if ptr_is_null(result):
        py_runtime_error_if_unset(helper_name, message)
    return result


def _call_user_unary_method_void(func, self_obj, managed: int) -> None:
    # Dispatch a code address without ever treating instructions as a header.
    if managed == 0:
        call_void_ptr1(func, self_obj)
        return
    args = py_tuple_new(1)
    if ptr_is_null(args):
        _dunder_require_result(null(), cstr("py_tuple_new"),
                               cstr("user dunder argument tuple allocation failed"))
        return
    py_tuple_set_item(args, 0, self_obj)
    if load_i32(func, 8) == PY_TYPE_FUNC:
        result = py_func_call(func, args)
    else:
        result = py_obj_call(func, args, null())
    _dunder_require_result(result, cstr("user dunder call"),
                           cstr("user dunder callback returned NULL without an exception"))
    py_decref(args)
    if ptr_is_null(result) == 0:
        py_decref(result)


def _tagged_int_to_str_obj(o):
    v: int = untag_int(o)
    mag: int = v
    neg: int = 0
    if v < 0:
        neg = 1
        mag = 0 - v

    digits: int = 1
    if mag < 10:
        digits = 1
    elif mag < 100:
        digits = 2
    elif mag < 1000:
        digits = 3
    else:
        tmp: int = mag
        while tmp >= 10:
            tmp = tmp // 10
            digits = digits + 1

    byte_len: int = digits + neg
    out = pcc_gc_alloc(40 + byte_len + 1, PY_TYPE_STR, 0)
    if ptr_is_null(out):
        return null()
    store_i64(out, 0, 1)             # refcount
    store_i32(out, 8, PY_TYPE_STR)             # PY_TYPE_STR
    store_i64(out, 16, byte_len)     # byte_len
    store_i64(out, 24, -1)           # cp_len
    store_i64(out, 32, -1)           # hash
    store_i8(out, 40 + byte_len, 0)  # NUL terminator

    pos: int = byte_len
    while True:
        pos = pos - 1
        rest: int = mag // 10
        store_i8(out, 40 + pos, 48 + (mag - rest * 10))
        mag = rest
        if mag == 0:
            break
    if neg != 0:
        pos = pos - 1
        store_i8(out, 40 + pos, 45)
    return out


@c_abi_export("py_int_to_str_obj")
def py_int_to_str_obj(o):
    if ptr_is_null(o):
        return null()
    if is_tagged_int(o):
        return _tagged_int_to_str_obj(o)
    if _type_of(o) != PY_TYPE_INT:
        return null()
    b = py_bigint_from_any(o)
    if ptr_is_null(b):
        return null()
    raw = py_bigint_to_cstr(b)
    free(b)
    if ptr_is_null(raw):
        return null()
    out = py_str_new(raw, strlen(raw))
    free(raw)
    return out


def _int_format_spec(o, width: int, zero_pad: int, grouping: int, code: int):
    # f"{o:[0][width][grouping]<code>}" through py_obj_format, the one
    # CPython-compatible implementation: bignums print in the requested base
    # and zero padding is grouped ("0,001,234").  The i64-only bodies these
    # entry points used to have printed a bignum's hex format in DECIMAL.
    spec = stack_alloc(40)
    position: int = 0
    if zero_pad != 0:
        store_i8(spec, position, 48)
        position = position + 1
    if width > 0:
        digits = stack_alloc(24)
        count: int = 0
        value: int = width
        while value > 0:
            store_i8(digits, count, 48 + value % 10)
            value = value // 10
            count = count + 1
        while count > 0:
            count = count - 1
            store_i8(spec, position, load_i8(digits, count))
            position = position + 1
    if grouping != 0:
        store_i8(spec, position, grouping)
        position = position + 1
    store_i8(spec, position, code)
    position = position + 1
    spec_obj = py_str_new(spec, position)
    if ptr_is_null(spec_obj):
        return null()
    result = py_obj_format(o, spec_obj)
    py_decref(spec_obj)
    return result


@c_abi_export("py_int_format_hex")
def py_int_format_hex(o, width: int, zero_pad: int):
    return _int_format_spec(o, width, zero_pad, 0, 120)


@c_abi_export("py_int_format_decimal")
def py_int_format_decimal(o, width: int, zero_pad: int, comma: int):
    # ``comma`` is the grouping byte: 0, ',' (44) or '_' (95).
    return _int_format_spec(o, width, zero_pad, comma, 100)


def _raise_not_integer(o):
    # CPython: "'float' object cannot be interpreted as an integer".
    message = stack_alloc(160)
    length: int = 0
    store_i8(message, length, 39)
    length = length + 1
    name = py_obj_type_name(o)
    if not ptr_is_null(name):
        text = py_str_utf8(name)
        count: int = py_str_byte_len(name)
        if count > 100:
            count = 100
        index: int = 0
        while index < count:
            store_i8(message, length, load_i8(text, index))
            length = length + 1
            index = index + 1
        py_decref(name)
    suffix = cstr("' object cannot be interpreted as an integer")
    index2: int = 0
    while load_i8(suffix, index2) != 0:
        store_i8(message, length, load_i8(suffix, index2))
        length = length + 1
        index2 = index2 + 1
    store_i8(message, length, 0)
    py_raise_owned(py_exc_new(3, message))
    return null()


def _int_based_repr(o, base: int, prefix_ch: int):
    # bin()/hex()/oct() shared body.
    # Negatives use half = -(v+1) (always fits i64, even min_i64) then a +1
    # carry on the digit string, so min_i64 is handled without overflow.
    overflow = malloc(4)
    if ptr_is_null(overflow):
        return null()
    store_i32(overflow, 0, 0)
    v: int = py_int_to_i64(o, overflow)
    overflowed: int = load_i32(overflow, 0)
    free(overflow)
    if overflowed != 0:
        if ptr_is_null(o) or _type_of(o) != PY_TYPE_INT:
            # Not an int (py_int_to_i64 flags every non-number): hex(1.5) is
            # a TypeError.  The bignum converter below would read a float's
            # payload as bigint limbs.
            return _raise_not_integer(o)
        # Bignum exceeding i64: full base-N conversion (was: wrongly returned
        # the DECIMAL value; it must raise instead).
        cbuf = py_bigint_to_base_cstr(o, base, prefix_ch)
        if ptr_is_null(cbuf):
            return null()
        slen: int = strlen(cbuf)
        out2 = py_str_new(cbuf, slen)
        free(cbuf)
        return out2
    neg: int = 0
    half: int = v
    add_one: int = 0
    if v < 0:
        neg = 1
        half = 0 - (v + 1)
        add_one = 1
    rev = malloc(72)   # digit VALUES (not chars), so the carry is easy
    if ptr_is_null(rev):
        return null()
    nd: int = 0
    done: int = 0
    while done == 0:
        d: int = half % base
        store_i8(rev, nd, d)
        nd = nd + 1
        half = half // base
        if half == 0:
            done = 1
        if nd >= 72:
            done = 1
    if add_one != 0:
        carry: int = 1
        ci: int = 0
        while ci < nd and carry != 0:
            dv: int = (load_i8(rev, ci) & 0xFF) + 1
            if dv >= base:
                store_i8(rev, ci, 0)
            else:
                store_i8(rev, ci, dv)
                carry = 0
            ci = ci + 1
        if carry != 0 and nd < 72:
            store_i8(rev, nd, 1)
            nd = nd + 1
    buf = malloc(96)
    if ptr_is_null(buf):
        free(rev)
        return null()
    pos: int = 0
    if neg != 0:
        store_i8(buf, pos, 45)   # '-'
        pos = pos + 1
    store_i8(buf, pos, 48)       # '0'
    pos = pos + 1
    store_i8(buf, pos, prefix_ch)
    pos = pos + 1
    i: int = nd - 1
    while i >= 0:
        dv2: int = load_i8(rev, i) & 0xFF
        ch: int = 48 + dv2       # '0' + d
        if dv2 >= 10:
            ch = 97 + dv2 - 10   # 'a' + (d - 10)
        store_i8(buf, pos, ch)
        pos = pos + 1
        i = i - 1
    out = py_str_new(buf, pos)
    free(buf)
    free(rev)
    return out


def _builtin_base_repr(o, base: int, prefix_ch: int):
    """bin()/hex()/oct() as CPython's PyNumber_ToBase: any other argument
    first goes through the __index__ protocol (its TypeErrors included)."""
    if ptr_is_null(o) == 0 and (is_tagged_int(o) != 0 or _type_of(o) == PY_TYPE_INT
                                or _type_of(o) == PY_TYPE_BOOL):
        return _int_based_repr(o, base, prefix_ch)
    index = py_obj_index(o)
    if ptr_is_null(index) != 0:
        return null()
    result = _int_based_repr(index, base, prefix_ch)
    py_decref(index)
    return result


@c_abi_export("py_builtin_bin")
def py_builtin_bin(o):
    return _builtin_base_repr(o, 2, 98)    # 'b'


@c_abi_export("py_builtin_hex")
def py_builtin_hex(o):
    return _builtin_base_repr(o, 16, 120)  # 'x'


@c_abi_export("py_builtin_oct")
def py_builtin_oct(o):
    return _builtin_base_repr(o, 8, 111)   # 'o'


@c_abi_export("py_builtin_callable")
def py_builtin_callable(o):
    # callable(x): mirror py_obj_call's dispatch classification. Functions
    # (tag 9), classes (tag 10) and weakrefs (tag 21) are callable; an
    # instance is callable iff its class defines __call__. Tagged ints, None
    # and any other type tag are not callable.
    if ptr_is_null(o):
        return py_bool_from_bit(0)
    if is_tagged_int(o):
        return py_bool_from_bit(0)
    tag: int = load_i32(o, 8)
    if pcc_capi_is_cext_type_tag(tag) != 0:
        # An extension object has a PyTypeObject, not a Python instance's cls.
        return py_bool_from_bit(PyCallable_Check(o))
    if tag == PY_TYPE_FUNC or tag == PY_TYPE_CLASS or tag == PY_TYPE_WEAKREF or tag == PY_TYPE_STATICMETHOD:
        return py_bool_from_bit(1)
    if tag == PY_TYPE_INSTANCE or tag >= PY_TYPE_USER_CLASS_START:
        cls = _load_instance_cls(o)
        method = py_class_lookup(cls, cstr("__call__"))
        if ptr_is_null(method):
            return py_bool_from_bit(0)
        return py_bool_from_bit(1)
    # A type object of an extension carries no tag of its own.
    return py_bool_from_bit(PyCallable_Check(o))


def _user_text_dispatch(o, which: int, name):
    # A native instance whose class's method is a plain function is called
    # through its vector entry; anything else takes the named protocol.
    handled = stack_alloc(8)
    direct = py_instance_text_function(o, which, handled)
    if load_i64(handled, 0) != 0:
        return direct
    return py_user_special_dispatch(o, name, null(), null(), 0, 6, null(), null())


@c_abi_export("py_user_str_dispatch")
def py_user_str_dispatch(o):
    return _user_text_dispatch(o, 1, cstr("__str__"))


@c_abi_export("py_user_repr_dispatch")
def py_user_repr_dispatch(o):
    return _user_text_dispatch(o, 2, cstr("__repr__"))


@c_abi_export("py_obj_id")
def py_obj_id(o) -> int:
    """``id(o)``: the address, stable for the object's lifetime.

    The forwarding collectors (GC3/GC4) move objects, so an address is not an
    identity there; they report the stable object id instead (as
    ``object.__hash__`` does), scaled by 16 so it never equals a tagged int's
    odd value.
    """
    if ptr_is_null(o) or is_tagged_int(o):
        return ptr_to_int(o)
    return ptr_to_int(o)


def _identity_hash(o) -> int:
    # object.__hash__: the address with its low bits, which are mostly zero,
    # at the top.
    address: int = ptr_to_int(o)
    h: int = logical_shift_right_i64(address, 4) | logical_shift_left_i64(address, 60)
    if h == -1:
        return -2
    return h


@c_abi_export("py_obj_identity_hash")
def py_obj_identity_hash(o) -> int:
    """``object.__hash__(o)``: the identity hash a plain instance hashes to."""
    return _identity_hash(o)


def _raise_unhashable(o) -> None:
    # CPython: "unhashable type: 'EqOnly'".
    message = stack_alloc(160)
    prefix = cstr("unhashable type: '")
    length: int = 0
    while load_i8(prefix, length) != 0:
        store_i8(message, length, load_i8(prefix, length))
        length = length + 1
    name = py_obj_type_name(o)
    if not ptr_is_null(name):
        text = py_str_utf8(name)
        count: int = py_str_byte_len(name)
        if count > 100:
            count = 100
        index: int = 0
        while index < count:
            store_i8(message, length, load_i8(text, index))
            length = length + 1
            index = index + 1
        py_decref(name)
    store_i8(message, length, 39)
    store_i8(message, length + 1, 0)
    py_raise_owned(py_exc_new(3, message))


def _class_is_unhashable(cls) -> int:
    """Whether the class's ``__hash__`` is None, or comes from dict, whose
    members a method lookup leaves to dict itself."""
    if ptr_is_null(pcc_class_dict_base(cls)) != 0 and pcc_class_lacks_special(cls, _SPECIAL_HASH) != 0:
        return 0
    method = py_class_lookup(cls, cstr("__hash__"))
    if ptr_eq(method, global_addr("py_none_storage")) != 0:
        return 1
    if ptr_is_null(method) == 0 or ptr_is_null(pcc_class_dict_base(cls)) != 0:
        return 0
    assigned = pcc_class_attr_lookup_in_mro(cls, cstr("__hash__"))
    if ptr_is_null(assigned) != 0:
        return 1
    py_decref(assigned)
    return 0


@c_abi_export("py_user_hash_dispatch")
def py_user_hash_dispatch(o, handled) -> int:
    plain: int = 0  # an instance whose class leaves __hash__ to object
    if ptr_is_null(o) == 0 and is_tagged_int(o) == 0:
        hash_tag: int = load_i32(o, 8)
        if hash_tag == PY_TYPE_CLASS and py_obj_special_state(o, cstr("__hash__")) == 2:
            if ptr_is_null(handled) == 0:
                store_i64(handled, 0, 1)
            _raise_unhashable(o)
            return -1
        if ((hash_tag == PY_TYPE_INSTANCE or hash_tag >= PY_TYPE_USER_CLASS_START)
                and pcc_capi_is_cext_type_tag(hash_tag) == 0):
            hash_cls = _load_instance_cls(o)
            # A class defining __eq__ without __hash__ stores __hash__ = None:
            # unhashable, rather than a call of None. Identity only; the
            # borrowed attribute is never dereferenced.
            if ptr_is_null(hash_cls) == 0 and _class_is_unhashable(hash_cls) != 0:
                if ptr_is_null(handled) == 0:
                    store_i64(handled, 0, 1)
                _raise_unhashable(o)
                return -1
            if ptr_is_null(hash_cls) == 0:
                plain = pcc_class_lacks_special(hash_cls, _SPECIAL_HASH)
    if plain == 0:
        selected = stack_alloc(8)
        scalar = stack_alloc(8)
        py_user_special_dispatch(o, cstr("__hash__"), null(), null(), 0, 4, scalar, selected)
        if ptr_is_null(handled) == 0:
            store_i64(handled, 0, load_i64(selected, 0))
        if load_i64(selected, 0) != 0:
            return load_i64(scalar, 0)
    elif ptr_is_null(handled) == 0:
        store_i64(handled, 0, 0)
    if ptr_is_null(o) != 0 or is_tagged_int(o) != 0:
        return 0
    tag: int = load_i32(o, 8)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 0
    cls = _load_instance_cls(o)
    if ptr_is_null(cls) != 0:
        return 0
    if (load_i32(cls, PYOBJECTHEADER_FLAGS_OFFSET) & PY_FLAG_CLASS_DICT_SUBCLASS) != 0:
        # dict sets __hash__ to None for the classes below it.
        if ptr_is_null(handled) == 0:
            store_i64(handled, 0, 1)
        _raise_unhashable(o)
        return -1
    # Legacy identity fallback only observes presence; it never classifies or
    # invokes a borrowed mutable descriptor. Tuple inherits a real __hash__.
    if (pcc_class_lacks_special(cls, _SPECIAL_EQ) == 0
            and ptr_is_null(py_class_lookup(cls, cstr("__eq__"))) == 0):
        return 0
    if ptr_is_null(handled) == 0:
        store_i64(handled, 0, 1)
    # A str subclass inherits str.__hash__, which has no method entry: hash
    # the payload py_obj_eq compares, or it misses equal str dict keys.
    payload = py_str_payload(o)
    if ptr_is_null(payload) == 0:
        return py_obj_hash(payload)
    return _identity_hash(o)


@c_abi_export("py_user_iter_dispatch")
def py_user_iter_dispatch(o):
    return py_user_special_dispatch(o, cstr("__iter__"), null(), null(), 0, 0, null(), null())


@c_abi_export("py_user_next_dispatch")
def py_user_next_dispatch(o):
    # A loop asks once per item: a plain function answers through its vector
    # entry, and anything else through the named protocol.
    handled = stack_alloc(8)
    item = py_instance_special_function(o, 10, handled)
    if load_i64(handled, 0) != 0:
        return item
    return py_user_special_dispatch(o, cstr("__next__"), null(), null(), 0, 0, null(), null())


def _call_async_method(receiver, method, prefix, suffix):
    """Bind once on the type, distinguishing an absent method from an error."""
    handled = stack_alloc(8)
    store_i64(handled, 0, 0)
    result = py_user_special_dispatch(receiver, method, null(), null(), 0, 10, null(), handled)
    if load_i64(handled, 0) == 0 and py_err_occurred() == 0:
        py_raise_type_named_error(prefix, receiver, suffix)
    elif load_i64(handled, 0) == 3 and py_exc_matches(py_current_exception(), py_exc_builtin_class(6)) != 0:
        # A descriptor that could not bind reports the missing slot. An
        # AttributeError raised by the bound method itself must escape as-is.
        py_clear_exception()
        detail = cstr(" does not have __aiter__ method")
        if strcmp(method, cstr("__anext__")) == 0:
            detail = cstr(" does not have __anext__ method")
        py_raise_named_error(6, cstr("object "), receiver, detail)
    return result


@c_abi_export("py_async_has_next")
def py_async_has_next(iterator) -> int:
    """Test for a next slot without invoking an __anext__ descriptor."""
    return py_obj_special_present(iterator, cstr("__anext__"))


@c_abi_export("py_builtin_aiter_call")
def py_builtin_aiter_call(iterable):
    """NEW result. _pcc_async.aiter validates it and formats qualified names."""
    return _call_async_method(iterable, cstr("__aiter__"), cstr("'"), cstr("' object is not an async iterable"))


@c_abi_export("py_builtin_anext")
def py_builtin_anext(iterator):
    """NEW awaitable, including for anext(iterator, default)."""
    return _call_async_method(iterator, cstr("__anext__"), cstr("'"), cstr("' object is not an async iterator"))


@c_abi_export("py_obj_async_iter")
def py_obj_async_iter(o):
    """NEW iterator for async for, or NULL with the original exception."""
    iterator = _call_async_method(
        o, cstr("__aiter__"), cstr("'async for' requires an object with __aiter__ method, got "), cstr(""))
    if ptr_is_null(iterator) == 0 and py_async_has_next(iterator) == 0:
        py_raise_type_named_error(
            cstr("'async for' received an object from __aiter__ that does not implement __anext__: "),
            iterator, cstr(""))
        py_decref(iterator)
        return null()
    return iterator


@c_abi_export("py_obj_async_next")
def py_obj_async_next(iterator):
    """NEW awaitable for async for, or NULL with the original exception."""
    return _call_async_method(
        iterator, cstr("__anext__"), cstr("'async for' requires an iterator with __anext__ method, got "), cstr(""))


@c_abi_export("py_user_del_pending")
def py_user_del_pending(o) -> int:
    """1 when py_user_del_dispatch(o) would run user code, else 0.

    The same guards, without calling anything: a collector asks this in a
    stopped world, and resumes the world only for objects whose finalizer
    (``__del__`` or a suspended generator's close) can take a lock a parked
    thread holds.
    """
    if ptr_is_null(o):
        return 0
    if is_tagged_int(o):
        return 0
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_GEN:
        return py_gen_finalize_pending(o)
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return 0
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return 0
    if load_i32(global_addr("pcc_class_del_defined_count"), 0) == 0:
        return 0
    if (load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET) & 4) != 0:
        return 0
    cls = _load_instance_cls(o)
    if ptr_is_null(cls):
        return 0
    if ptr_is_null(py_class_lookup(cls, cstr("__del__"))):
        return 0
    return 1


@c_abi_export("py_user_del_dispatch")
def py_user_del_dispatch(o) -> None:
    if ptr_is_null(o):
        return
    if is_tagged_int(o):
        return
    tag: int = load_i32(o, 8)
    if tag == PY_TYPE_GEN:
        # The generator finalizer counts only work that passes its guards.
        py_gen_finalize(o)
        return
    if tag != PY_TYPE_INSTANCE and tag < PY_TYPE_USER_CLASS_START:
        return
    if pcc_capi_is_cext_type_tag(tag) != 0:
        return
    # No class in this process ever defined ``__del__``: the MRO lookup below
    # (string hash + per-class dict probes) cannot find one.  This was the
    # largest single cost of freeing a plain instance.
    if load_i32(global_addr("pcc_class_del_defined_count"), 0) == 0:
        return
    flags: int = load_i32(o, PYOBJECTHEADER_FLAGS_OFFSET)
    if (flags & 4) != 0:
        pcc_diagnostics_runtime_log_event_code(5, 4, tag, 1, o)
        return
    cls = _load_instance_cls(o)
    if ptr_is_null(cls):
        return
    if pcc_class_lacks_special(cls, _SPECIAL_DEL) != 0:
        return
    func = py_class_lookup(cls, cstr("__del__"))
    if ptr_is_null(func):
        return
    store_i32(o, PYOBJECTHEADER_FLAGS_OFFSET, flags | 4)
    finalizer_owner = stack_alloc(C_POINTER_SIZE)
    store_ptr(finalizer_owner, 0, o)
    _finalizer_owner_enter(finalizer_owner)
    saved_exc = py_current_exception()
    if ptr_is_null(saved_exc) == 0:
        # TLS stops owning this exception during the user finalizer; this
        # reference keeps it alive until TLS owns it again. The one collector
        # never moves it (item 2 (d)).
        py_incref(saved_exc)
        py_tls_exc_set(null())
    pcc_diagnostics_runtime_log_event_code(5, 2, tag, 0, o)
    atomic_rmw_i64("add", global_addr("pcc_gc_user_finalizer_runs"), 0, 1, "relaxed")
    # Keep a Python finalizer alive even if it removes itself. Native
    # callbacks are code addresses and have neither a header nor a count.
    managed: int = pcc_gc_pointer_is_managed(func)
    shown = null()
    if managed != 0:
        shown = func
        py_incref(shown)
    _call_user_unary_method_void(func, o, managed)
    pcc_diagnostics_runtime_log_event_code(5, 3, tag, 0, o)
    py_err_report_unraisable(cstr("Exception ignored while calling deallocator"), shown)
    if ptr_is_null(shown) == 0:
        py_decref(shown)
    if ptr_is_null(saved_exc) == 0:
        py_tls_exc_set(saved_exc)
        py_decref(saved_exc)
    _finalizer_owner_leave(finalizer_owner, flags & 524288)
