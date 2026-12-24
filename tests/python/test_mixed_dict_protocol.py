"""Exact dict's methods remain candidates after a subclass returns NotImplemented."""
from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.owned_regression_support import (
    assert_owned_program, assert_reference_program, explicit_owned_runtime,
)
from tests.python.runtime_body_model import load_functions


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_class_special.py"


@pytest.mark.parametrize("namespace_available", (True, False))
def test_exact_dict_resolution_owns_type_before_namespace_lookup(namespace_available):
    receiver, canonical, namespace = object(), object(), object()
    slots, tokens = {0: receiver}, {}
    events = []

    def type_for_tag(tag):
        assert tag == abi.PY_TYPE_DICT
        events.append("class")
        return canonical

    def adopt(owner_slots, owner_tokens, index):
        assert owner_slots is slots and owner_tokens is tokens
        assert slots[index * abi.C_POINTER_SIZE] is canonical
        events.append("adopt")
        return 0

    def native_namespace(index):
        assert index == 2 and events == ["class", "adopt"]
        assert slots[abi.C_POINTER_SIZE] is canonical
        events.append("namespace")
        return namespace if namespace_available else None

    ns = dict(load_ptr=lambda block, offset: block.get(offset),
              store_ptr=lambda block, offset, value: block.__setitem__(offset, value),
              null=lambda: None, cstr=lambda value: value, ptr_is_null=lambda value: value is None,
              is_tagged_int=lambda value: False, _ptr_is_class=lambda value: False,
              _special_native_instance=lambda value: False,
              load_i32=lambda value, offset: abi.PY_TYPE_DICT,
              py_builtin_type_for_tag=type_for_tag, _special_adopt=adopt,
              _builtin_namespace=native_namespace, _special_error=lambda message: -1)
    load_functions(SOURCE, {"_special_resolve_type"}, ns, local_helpers=False)
    assert ns["_special_resolve_type"](slots, tokens, 0, 1) == (0 if namespace_available else -1)
    assert events == ["class", "adopt", "namespace"]


def test_exact_dict_canonical_namespace_is_selected_at_its_mro_position():
    canonical, descriptor = object(), object()
    mro, record = {0: canonical}, {}

    def load_i32(value, offset):
        assert value is canonical
        if offset == abi.PYCLASSOBJECT_N_MRO_OFFSET:
            return 1
        return 0

    def load_ptr(value, offset):
        if value is canonical:
            return mro if offset == abi.PYCLASSOBJECT_MRO_OFFSET else None
        return value.get(offset)

    def native_slot(index, name, length):
        assert (index, name, length) == (2, "__eq__", 6)
        return descriptor

    ns = dict(load_i32=load_i32, load_i64=lambda value, offset: value.get(offset, 0),
              load_ptr=load_ptr, ptr_add=lambda block, offset: (block, offset),
              store_ptr=lambda block, offset, value: block.__setitem__(offset, value),
              store_i64=lambda block, offset, value: block.__setitem__(offset, value),
              pcc_gc_load_ptr=lambda owner, source: source[0][source[1]],
              pcc_gc_resolve_root_slot_unlocked=lambda source, flag: None,
              _class_dict_base=lambda cls: None, strlen=len, null=lambda: None,
              ptr_is_null=lambda value: value is None, ptr_eq=lambda a, b: a is b,
              global_load_ptr=lambda name: canonical if name == "pcc_type_cls_dict" else None,
              _namespace_slot_locked=native_slot, _strs_eq=lambda a, b: a == b)
    load_functions(SOURCE, {"_special_lookup_locked"}, ns, local_helpers=False)
    assert ns["_special_lookup_locked"](canonical, "__eq__", record) is descriptor
    assert record[0] == 1


PROGRAM = r"""from collections import Counter

class Decline(dict):
    def __eq__(self, other): return NotImplemented
    def __ne__(self, other): return NotImplemented
    def __or__(self, other): return NotImplemented
    def __ror__(self, other): return NotImplemented

class Override(dict):
    def __eq__(self, other): return "eq"
    def __ne__(self, other): return "ne"
    def __or__(self, other): return "or"
    def __ror__(self, other): return "ror"

class Foreign:
    def __eq__(self, other): return "foreign-eq"
    def __ror__(self, other): return "foreign-ror"

def compare(a, b):
    print(a == b, a != b, b == a, b != a)

def union(a, b):
    try:
        value = a | b
        print(type(value).__name__, repr(value))
    except TypeError:
        print("TypeError")

c = Counter(a=1)
plain = {"a": 1}
compare(c, plain)
compare(c, {"a": 2})
union(c, {"b": 2})
union({"b": 2}, c)
print(c.__eq__(plain) is NotImplemented, c.__or__(plain) is NotImplemented)
compare(Counter(a=1, missing=0), Counter(a=1))
union(Counter(a=1), Counter(a=2, b=3))

d = Decline(a=1)
compare(d, plain)
union(d, {"b": 2})
union({"b": 2}, d)
compare(d, Decline(a=1))
union(d, Decline(a=1))
print(d.__eq__(plain) is NotImplemented, d.__or__(plain) is NotImplemented)
o = Override(a=1)
compare(o, plain)
union(o, plain)
union(plain, o)
print(plain == Foreign(), plain | Foreign())
print({1, 2} | {2, 3} == {1, 2, 3})
"""
EXPECTED = """True False True False
False True False True
dict {'a': 1, 'b': 2}
dict {'b': 2, 'a': 1}
True True
True False True False
Counter Counter({'b': 3, 'a': 2})
True False True False
dict {'a': 1, 'b': 2}
dict {'b': 2, 'a': 1}
False True False True
TypeError
True True
eq ne eq ne
str 'or'
str 'ror'
foreign-eq foreign-ror
True
"""


def test_mixed_dict_protocol_reference(tmp_path):
    assert_reference_program(PROGRAM, EXPECTED, tmp_path)


@pytest.mark.integration
def test_mixed_dict_protocol_native(python_program_compiler, request,
                                    explicit_owned_runtime, tmp_path, capfd):
    mode = request.node.callspec.params["python_program_compiler"]
    assert_owned_program(PROGRAM, EXPECTED, tmp_path, python_program_compiler,
                         mode, explicit_owned_runtime, capfd, provenance_probe='2')
