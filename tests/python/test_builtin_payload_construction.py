"""Immutable base allocation after dynamic __new__ selection (Data Model 3.3.1)."""

import struct

import pytest

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYCOMPLEXOBJECT_IMAG_OFFSET,
    PYCOMPLEXOBJECT_REAL_OFFSET,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PY_FLAG_IMMORTAL,
    PY_TYPE_BYTES,
    PY_TYPE_COMPLEX,
    PY_TYPE_DICT,
    PY_TYPE_FLOAT,
    PY_TYPE_INT,
    PY_TYPE_MEMORYVIEW,
)
from tests.python.runtime_body_model import RUNTIME, load_functions


@pytest.mark.parametrize("base, tag, source", [
    (int, PY_TYPE_INT, 23),
    (int, PY_TYPE_INT, 2**170 + 1),
    (float, PY_TYPE_FLOAT, -0.0),
    (bytes, PY_TYPE_BYTES, b"ab\x00cd"),
])
def test_exact_constructor_keeps_input_and_skips_conversion(base, tag, source):
    """Execute the allocator's value step and count retains and fallbacks."""
    tags = {int: PY_TYPE_INT, float: PY_TYPE_FLOAT, bytes: PY_TYPE_BYTES, dict: PY_TYPE_DICT}
    retained, fallback = [], []
    missing = object()

    def load(owner, slot):
        assert type(owner) is tuple and slot == PYTUPLEOBJECT_ITEMS_OFFSET
        return owner[0]

    def convert(kind, args, kw):
        fallback.append((kind, args, kw))
        return missing

    runtime = load_functions(RUNTIME / "py_class_builtin_types.py", ["_number_new_value"], {
        "py_tuple_len": len,
        "py_dict_len": len,
        "_member_tag": lambda obj: tags.get(type(obj), -1),
        "global_load_ptr": {"py_None": None}.__getitem__,
        "ptr_eq": lambda left, right: left is right,
        "ptr_add": lambda obj, offset: offset,
        "pcc_gc_load_ptr": load,
        "py_incref": retained.append,
        "py_builtin_type_construct": convert,
        "py_float_to_f64": float,
        "py_float_from_f64": lambda x: struct.unpack("d", struct.pack("d", x))[0],
    })
    value = runtime["_number_new_value"]
    assert value(tag, (source,), {}, 1) is source
    held = value(tag, (source,), None, 0)
    if base is float:
        assert held is not source and held.hex() == source.hex()
        assert len(retained) == 1
    else:
        assert held is source
        assert len(retained) == 2
    assert all(item is source for item in retained)
    assert not fallback

    class Child(base):
        pass

    for args, keywords in [((), {}), ((source, 2), {}), ((source,), {"x": 1}),
                           ((Child(source),), {}), ((True,), {})]:
        assert value(tag, args, keywords, 0) is missing
        assert fallback[-1] == (tag, args, keywords)
    assert value(PY_TYPE_MEMORYVIEW, (source,), {}, 1) is missing
    assert len(fallback) == 6


def test_borrowed_allocator_guard_and_ownership():
    class Integer(int):
        pass

    class Real(float):
        pass

    entries = {"pcc_int_new_entry": object(), "pcc_float_new_entry": object()}
    tags = {int: PY_TYPE_INT, float: PY_TYPE_FLOAT}
    events = []
    deferred = failed = False

    def allocate(cls, payload):
        assert frame[0] is payload
        events.append("allocate")
        return None if failed else (cls, payload)

    def drop(slot, value):
        assert slot is frame and slot[0] is not None and value is None
        events.append("drop")
        slot[0] = value

    frame = {}
    runtime = load_functions(RUNTIME / "py_class_builtin_types.py", [
        "_number_new_roots", "_immutable_new_input",
    ], {
        "function_addr": entries.__getitem__,
        "load_ptr": lambda ptr, offset: ptr[offset],
        "ptr_eq": lambda left, right: left is right,
        "_ptr_is_class": lambda obj: isinstance(obj, type),
        "load_i32": lambda obj, offset: PY_FLAG_IMMORTAL if obj in (int, bool, float) else 0,
        "_member_tag": lambda obj: tags.get(type(obj), -1),
        "py_class_number_base": lambda cls: tags.get(cls.__base__, 0),
        "py_obj_call_context_is_deferred": lambda: deferred,
        "stack_alloc": lambda size: frame,
        "store_ptr": lambda ptr, offset, value: ptr.__setitem__(offset, value),
        "null": lambda: None, "ptr_is_null": lambda obj: obj is None,
        "global_addr": lambda name: name,
        "pcc_gc_frame_enter": lambda layout, ptr: events.append("enter"),
        "py_incref": lambda obj: events.append("retain"),
        "py_float_to_f64": float,
        "py_float_from_f64": lambda x: struct.unpack("d", struct.pack("d", x))[0],
        "_instance_with_payload": allocate,
        "pcc_gc_publish_owned_root": lambda slot: events.append("publish") or 0,
        "pcc_gc_store_root": drop,
        "pcc_gc_frame_leave": lambda ptr: events.append("leave"),
        "cstr": str, "_special_error": lambda message: -1,
    }, local_helpers=False)

    def attempt(entry, cls, value):
        events.clear()
        out = {0: None}
        slots = {0: {0: cls}, C_POINTER_SIZE: {0: value}}
        method = {runtime["_TUPLE_METHOD_ENTRY_OFFSET"]: entry}
        status = runtime["_number_new_roots"](method, slots, out)
        assert slots[0][0] is cls and slots[C_POINTER_SIZE][0] is value
        return status, out[0]

    integer, real = entries.values()
    for args in [(object(), Integer, 1), (integer, 7, 1), (integer, int, 1),
                 (integer, Real, 1), (integer, Integer, True), (integer, Integer, Integer(1)),
                 (real, Real, 1), (real, Real, Real(1.0))]:
        assert attempt(*args) == (1, None) and not events
    deferred = True
    assert attempt(integer, Integer, 1) == (1, None) and not events
    deferred = False
    whole, signed = 2**170 + 17, -0.0
    status, (cls, payload) = attempt(integer, Integer, whole)
    assert status == 0 and cls is Integer and payload is whole
    assert events == ["enter", "retain", "allocate", "publish", "drop", "leave"]
    status, (cls, payload) = attempt(real, Real, signed)
    assert status == 0 and cls is Real and payload is not signed and payload.hex() == signed.hex()
    assert events == ["enter", "allocate", "publish", "drop", "leave"]
    failed = True
    assert attempt(integer, Integer, whole) == (-1, None)
    assert events == ["enter", "retain", "allocate", "drop", "leave"]


def test_payload_base_queries_use_actual_mro_identities():
    roots = {
        "pcc_type_cls_int": int, "pcc_type_cls_float": float,
        "pcc_type_cls_complex": complex, "pcc_type_cls_bytes": bytes,
    }
    names = ["py_class_number_base", "py_class_is_bytes_subclass"]
    runtime = load_functions(RUNTIME / "py_class.py", names, {
        "_ptr_is_class": lambda cls: isinstance(cls, type),
        "load_i32": lambda cls, offset: len(cls.__mro__),
        "load_ptr": lambda cls, offset: cls.__mro__,
        "ptr_add": lambda ptr, offset: ptr[offset // C_POINTER_SIZE],
        "pcc_gc_load_ptr": lambda owner, item: item,
        "global_load_ptr": roots.__getitem__,
        "ptr_is_null": lambda ptr: ptr is None,
        "ptr_eq": lambda left, right: left is right,
    }, local_helpers=False)
    number, binary = (runtime[name] for name in names)
    assert number(bool) == PY_TYPE_INT
    assert number(type("int", (), {})) == binary(type("bytes", (), {})) == 0
    for base, tag in [(int, PY_TYPE_INT), (float, PY_TYPE_FLOAT), (complex, PY_TYPE_COMPLEX), (bytes, 0)]:
        class Derived(base):
            pass

        class Child(Derived):
            pass

        assert number(Child) == tag
        assert binary(Child) == (base is bytes)
    # Unpublished builtin roots are NULL, never a positive match.
    roots.update({name: None for name in roots})
    assert number(int) == number(float) == number(complex) == binary(bytes) == 0


def test_numeric_conversion_identity_matches_cpython():
    """Check repeated identity at both ends of the small and tagged ranges."""
    class Integer(int):
        pass

    class Real(float):
        pass

    class Imaginary(complex):
        pass

    def component(value, offset):
        assert offset in (PYCOMPLEXOBJECT_REAL_OFFSET, PYCOMPLEXOBJECT_IMAG_OFFSET)
        return value.real if offset == PYCOMPLEXOBJECT_REAL_OFFSET else value.imag

    def unbox(value, overflow):
        if not -(1 << 63) <= value < 1 << 63:
            overflow[0] = 1
            return 0
        overflow[0] = 0
        return value

    def load(obj, offset):
        if type(obj) is list:
            return obj[offset]
        return PY_TYPE_INT

    def copy_int(value):
        return int(str(value))

    runtime = load_functions(RUNTIME / "py_number_members.py", [
        "_unary", "_number_result", "_exact_int", "_to_float",
    ], {
        "load_ptr": lambda args, offset: args[offset // 8],
        "ptr_add": lambda ptr, offset: offset,
        "ptr_eq": lambda left, right: left is right,
        "py_incref": lambda obj: None,
        "is_tagged_int": lambda value: -(1 << 62) <= value < 1 << 62,
        "stack_alloc": lambda size: [None] * size,
        "load_i32": load,
        "load_f64": component,
        "py_complex_new": complex,
        "py_int_to_i64": unbox,
        "py_int_from_i64": int,
        "py_int_new_heap": copy_int,
        "py_bigint_from_any": copy_int,
        "py_bigint_to_pyobject": int,
        "py_float_to_f64": float,
        "py_float_from_f64": lambda x: struct.unpack("d", struct.pack("d", x))[0],
    }, local_helpers=False)
    unary = runtime["_unary"]
    integer = 48  # _NUMBER_INT falls through to _unary's integer case.
    for value in (-6, -5, 0, 1024, 1025, -(1 << 62), (1 << 62) - 1, 1 << 62,
                  -(1 << 63), (1 << 63) - 1, 1 << 63, 2**171 + 3, -(2**171 + 3)):
        child = Integer(value)
        assert unary(integer, PY_TYPE_INT, value, (value,)) is value
        left = unary(integer, PY_TYPE_INT, value, (child,))
        right = unary(integer, PY_TYPE_INT, value, (child,))
        assert type(left) is int and left == value
        assert (left is right) == (int.__int__(child) is int.__int__(child))
        assert (left is value) == (int.__int__(child) is value)
    for op in (runtime["_NUMBER_POS"], runtime["_NUMBER_COMPLEX"]):
        value = complex(-0.0, 4.0)
        args = (Imaginary(value),)
        assert unary(op, PY_TYPE_COMPLEX, value, (value,)) is value
        result = unary(op, PY_TYPE_COMPLEX, value, args)
        assert type(result) is complex and result == value and result.real.hex() == "-0x0.0p+0"
        assert result is not value and result is not unary(op, PY_TYPE_COMPLEX, value, args)
    real = runtime["_NUMBER_FLOAT"]
    for value in (-0.0, float("inf"), float("nan")):
        args = (Real(value),)
        assert unary(real, PY_TYPE_FLOAT, value, (value,)) is value
        result = unary(real, PY_TYPE_FLOAT, value, args)
        assert result.hex() == value.hex() and result is not value
        assert result is not unary(real, PY_TYPE_FLOAT, value, args)


def test_bytes_conversion_identity_and_failed_tuple_cleanup():
    class Binary(bytes):
        pass

    released = []
    runtime = load_functions(RUNTIME / "py_bytes_members.py", ["_special_member"], {
        "_arg": lambda items, index: items[index],
        "ptr_eq": lambda left, right: left is right,
        "ptr_is_null": lambda item: item is None,
        "py_bytes_len": len,
        "py_bytes_data_ptr": lambda item: item,
        "py_bytes_new": lambda data, length: memoryview(data)[:length].tobytes(),
        "py_incref": lambda item: None,
        "py_decref": released.append,
        "py_tuple_new": lambda size: None,
    }, local_helpers=False)
    convert = runtime["_special_member"]
    operation = runtime["_BYTES_MEMBER_BYTES"]
    for value in (b"", b"x", b"xy", b"x\x00y"):
        child = Binary(value)
        assert convert(operation, value, (value,)) is value
        first = convert(operation, value, (child,))
        second = convert(operation, value, (child,))
        assert type(first) is bytes and first == value
        assert (first is value) == (bytes.__bytes__(child) is value)
        assert (first is second) == (bytes.__bytes__(child) is bytes.__bytes__(child))
        assert convert(runtime["_BYTES_MEMBER_GETNEWARGS"], value, (child,)) is None
        assert released.pop() == value
    assert not released
