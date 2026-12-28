"""Immutable base allocation after dynamic __new__ selection (Data Model 3.3.1)."""

import struct

import pytest

from pcc.runtime.py.py_abi_constants import (
    C_POINTER_SIZE,
    PYTUPLEOBJECT_ITEMS_OFFSET,
    PY_TYPE_BYTES,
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


def test_payload_base_queries_use_actual_mro_identities():
    roots = {"pcc_type_cls_int": int, "pcc_type_cls_float": float, "pcc_type_cls_bytes": bytes}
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
    for base, tag in [(int, PY_TYPE_INT), (float, PY_TYPE_FLOAT), (bytes, 0)]:
        class Derived(base):
            pass

        class Child(Derived):
            pass

        assert number(Child) == tag
        assert binary(Child) == (base is bytes)
    # Unpublished builtin roots are NULL, never a positive match.
    roots.update({name: None for name in roots})
    assert number(int) == number(float) == binary(bytes) == 0
