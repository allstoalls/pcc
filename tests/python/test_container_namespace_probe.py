"""The immutable list, set and frozenset namespaces answer their advertised names."""

from pathlib import Path

import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_class_members.py"


@pytest.mark.parametrize("index", (3, 4, 12))
def test_published_namespace_contains_exactly_the_advertised_names(index):
    def add(namespace, captures, tag, name):
        namespace.add(name)
        return 0

    def add_object(namespace, name, value, flags):
        namespace.add(name)
        return 0

    env = dict(_container_member_add=add, _object_namespace_add=add_object,
               global_load_ptr=lambda name: None, py_incref=lambda obj: None,
               cstr=str, _DESCRIPTOR_NAMESPACE=14, _FROZENSET_CLASS_TAG=-6,
               PY_TYPE_LIST=abi.PY_TYPE_LIST, PY_TYPE_SET=abi.PY_TYPE_SET)
    load_functions(SOURCE, {"_builtin_namespace_names", "_container_namespace_fill",
                            "_frozenset_namespace_fill"}, env, local_helpers=False)
    actual = set()
    assert env["_container_namespace_fill"](actual, index, None) == 0
    # _builtin_namespace_build adds the one classmethod of all of them.
    assert "__class_getitem__" not in actual
    assert actual | {"__class_getitem__"} == set(env["_builtin_namespace_names"](index).split())


@pytest.mark.parametrize("status", (1, 0, -1, None))
def test_exact_bytes_probe_owns_hits_and_preserves_the_full_fallback(status):
    namespace, member = object(), object()
    calls = []

    def probe(source, text, length, result):
        assert (source, text, length, result) == (namespace, "union", 5, {0: None})
        calls.append("probe")
        if status == 1:
            result[0] = member
        return status

    def check(names, text):
        calls.append("names")
        return text in names.split()

    def get(source, key):
        assert (source, key) == (namespace, "union")
        calls.append("get")
        return member

    env = dict(_builtin_namespace_slot=lambda index: index,
               pcc_gc_load_ptr=lambda owner, slot: namespace if status is not None else None,
               stack_alloc=lambda size: {}, C_POINTER_SIZE=abi.C_POINTER_SIZE,
               null=lambda: None, ptr_is_null=lambda p: p is None, strlen=len,
               store_ptr=lambda d, offset, value: d.__setitem__(offset, value),
               load_ptr=lambda d, offset: d[offset], pcc_dict_get_name_bytes=probe,
               _names_contain=check, _builtin_namespace_names=lambda index: " union ",
               _DESCRIPTOR_NAMESPACE=14, _builtin_namespace=lambda index: namespace,
               pcc_cached_name_key=str, py_dict_get=get)
    load_functions(SOURCE, {"_builtin_namespace_get"}, env, local_helpers=False)
    assert env["_builtin_namespace_get"](4, "union") is (None if status == 0 else member)
    assert calls == {None: ["names", "get"], 1: ["probe"], 0: ["probe"],
                     -1: ["probe", "names", "get"]}[status]
