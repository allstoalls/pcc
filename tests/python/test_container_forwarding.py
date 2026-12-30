"""Run the selected list and set methods against the checked call traces."""

import pytest

from pcc.proof import container_calls as proof
from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import RUNTIME, load_functions


class Dispatch:
    def __init__(self, storage, args, kwargs=None, fail=0):
        self.storage = storage
        self.args = args
        self.none = object()
        self.slots = {0: object(), 8: args, 16: kwargs}
        self.calls = []
        self.frames = []
        self.fail = fail
        self.failed = False
        self.fallback = object()
        self.ns = load_functions(RUNTIME / "py_class_members.py", {
            "_container_delegate", "_container_init", "_container_update", "_container_mutation",
            "_container_init_root", "_container_clear",
            "_member_call_keywords", "_member_call_given", "_object_call_arg",
        }, {
            "C_POINTER_SIZE": 8, "null": lambda: None, "ptr_is_null": lambda x: x is None,
            "ptr_eq": lambda x, y: x is y, "cstr": str, "_strs_eq": lambda x, y: x == y,
            "stack_alloc": lambda size: {}, "ptr_add": lambda data, at: (data, at),
            "global_load_ptr": lambda key: self.none, "global_addr": str,
            "load_ptr": lambda data, at: data[at], "store_ptr": lambda data, at, x: data.__setitem__(at, x),
            "py_tuple_get": lambda args, at: args[at], "py_tuple_len": len, "py_dict_len": len,
            "py_set_is_frozen": lambda obj: type(obj) is frozenset,
            "_member_tag": lambda obj: abi.PY_TYPE_LIST if type(obj) is list else abi.PY_TYPE_SET,
            "py_incref": lambda x: None, "py_decref": lambda x: None,
            "py_err_occurred": lambda: self.failed, "py_set_call_method_slots": self.update,
            "py_list_append": lambda obj, x: self.observe(obj, 1, x),
            "py_list_extend": lambda obj, x: self.observe(obj, 2, x),
            "py_set_add": lambda obj, x: self.observe(obj, 3, x),
            "py_set_update": lambda obj, x: self.observe(obj, 4, x),
            "py_list_clear": lambda obj: self.observe(obj, 5),
            "py_set_clear": lambda obj: self.observe(obj, 6),
            "pcc_gc_frame_enter": lambda name, slots: self.frames.append(slots),
            "pcc_gc_frame_leave": self.leave, "pcc_gc_take_slot": lambda slots: slots.pop(0),
            "py_obj_getattr": self.lookup, "py_obj_call": lambda method, args, kw: self.fallback,
        }, local_helpers=False)

    def lookup(self, obj, name):
        assert obj is self.storage
        self.calls.append(("lookup", name))
        return self.fallback

    def observe(self, obj, operation, *args):
        assert obj is self.storage
        assert not self.failed
        self.calls.append((operation, list(map(id, args))))
        self.failed = operation == self.fail

    def leave(self, slots):
        assert self.frames.pop() is slots

    def update(self, receiver, operation, args, kwargs, output):
        assert operation == 3
        assert self.frames[0] is receiver and self.frames[1] is output
        assert output[0] is None and kwargs[0][kwargs[1]] is None
        assert args[0][args[1]] is self.args
        self.observe(receiver[0], 4, *self.args)
        if self.failed:
            return -1
        output[0] = self.none
        return 0

    def delegate(self, name):
        result = self.ns["_container_delegate"](self.storage, name, self.slots)
        assert not self.frames
        return result


@pytest.mark.parametrize("storage, name, is_set, bulk", [
    (list, "append", False, False), (list, "extend", False, True),
    (set, "add", True, False), (set, "update", True, True),
])
def test_selected_call(storage, name, is_set, bulk):
    item = object()
    for args in ((item,), (), (item, item)):
        model = Dispatch(storage(), args)
        if name != "update" and len(args) != 1:
            assert model.delegate(name) is model.fallback
            assert model.calls == [("lookup", name)]
        else:
            assert model.delegate(name) is model.none
            assert model.calls == proof.bound(is_set, bulk, list(map(id, args)))
        keywords = Dispatch(storage(), args, {"key": item})
        assert keywords.delegate(name) is keywords.fallback
        assert keywords.calls == [("lookup", name)]


def test_self_extension_uses_the_same_storage_on_both_sides():
    receiver = object()
    storage = [5, 7]
    model = Dispatch(storage, (receiver,))
    model.slots[0] = receiver
    assert model.delegate("extend") is model.none
    assert model.calls == [(2, [id(storage)])]
    assert proof.extend_source(True, storage, [99]) == [5, 7, 5, 7]

    other = object()
    model = Dispatch(storage, (other,))
    model.slots[0] = receiver
    assert model.delegate("extend") is model.none
    assert model.calls == [(2, [id(other)])]
    assert proof.extend_source(False, storage, [99]) == [5, 7, 99]


@pytest.mark.parametrize("name", ("add", "update"))
def test_frozen_receiver_never_reaches_mutator(name):
    model = Dispatch(frozenset(), (object(),))
    assert model.delegate(name) is model.fallback
    assert model.calls == [("lookup", name)]


@pytest.mark.parametrize("storage, tag", [(list, abi.PY_TYPE_LIST), (set, abi.PY_TYPE_SET)])
@pytest.mark.parametrize("failure", ["clear", "populate", "success"])
def test_only_a_successful_clear_reaches_the_original_source(storage, tag, failure):
    source = object()
    plan = proof.initialized(storage is set, id(source))
    fail = {"clear": plan[0][0], "populate": plan[1][0], "success": 0}[failure]
    model = Dispatch(storage(), (source,), {}, fail)
    result = model.ns["_container_init"](model.storage, tag, storage.__name__, model.slots)
    assert result is (model.none if failure == "success" else None)
    assert model.calls == (plan[:1] if failure == "clear" else plan)
    assert not model.frames

    # A selected initializer has the same clear and fill events from a root.
    direct = Dispatch(storage(), (source,), {}, fail)
    inherited = object()
    direct.ns.update(_builtin_namespace_get=lambda index, name: inherited,
                     _container_storage=lambda obj, kind, create: direct.storage)
    fill = direct.ns["_container_init_root"]
    index = 4 if storage is set else 3
    assert fill(index, [object()], [object()], [source]) == 1
    assert not direct.calls
    assert fill(index, [inherited], [object()], [source]) == (0 if failure == "success" else -1)
    assert direct.calls == model.calls


def test_constructor_guard_declines_ambiguous_or_replaced_entries():
    class Bag(list):
        pass

    class Tags(set):
        pass

    class Frozen(frozenset):
        pass

    class Derived(Bag):
        pass

    class Meta(type):
        pass

    class Custom(set, metaclass=Meta):
        pass

    class Amount(float):
        pass

    class Count(int):
        pass

    class DerivedCount(Count):
        pass

    class CustomCount(int, metaclass=Meta):
        pass

    methods, attrs, released = set(), {}, []
    roots = {"pcc_type_cls_int": int, "pcc_type_cls_float": float,
             "pcc_type_cls_list": list, "pcc_type_cls_set": set,
             "pcc_type_cls_frozenset": frozenset, "py_object_root_cache": object}

    def lookup(mapping, name, length, word):
        assert len(name) == length
        if name not in mapping:
            return 0
        if mapping[name] is None:
            return -1  # A miss that would require custom equality.
        word[0] = mapping[name]
        return 1

    ns = load_functions(RUNTIME / "py_class_members.py", [
        "_container_constructor_base", "_direct_builtin_parent", "_inherits_container_method",
        "_container_namespace_index", "_number_constructor",
    ], {
        "pcc_gc_counts_alone": lambda: True,
        "_member_tag": lambda src: abi.PY_TYPE_LIST if type(src) is list else -1,
        "_metaclass": type, "py_builtin_type_class_tag": lambda meta: abi.PY_TYPE_CLASS if meta is type else -2,
        "load_i32": lambda cls, offset: len(cls.__mro__),
        "load_ptr": lambda cls, offset: cls[offset] if type(cls) is dict else cls.__mro__,
        "ptr_add": lambda objs, offset: objs[offset // abi.C_POINTER_SIZE:],
        "pcc_gc_load_ptr": lambda cls, items: items[0],
        "ptr_eq": lambda left, right: left is right,
        "global_load_ptr": roots.get, "ptr_is_null": lambda item: item is None,
        "cstr": str, "strlen": len, "null": lambda: None,
        "_class_method_alias_index": lambda cls, name: 0 if name in methods else -1,
        "py_class_attrs_dict": lambda cls, create: attrs,
        "stack_alloc": lambda size: {}, "store_ptr": lambda ptr, offset, obj: ptr.__setitem__(offset, obj),
        "pcc_dict_get_name_bytes": lookup, "py_decref": released.append,
    }, local_helpers=False)
    guard = ns["_container_constructor_base"]
    assert guard(Bag, []) == 3 and guard(Tags, []) == 4
    assert guard(Bag, ()) == 0 and guard(Bag, Bag()) == 0
    for cls in (Frozen, Derived, Custom, list, set):
        assert guard(cls, []) == 0
    for name in ("__new__", "__init__"):
        methods.add(name)
        assert guard(Bag, []) == 0
        methods.clear()
        attrs[name] = None
        assert guard(Tags, []) == 0
        attrs[name] = object()
        assert guard(Tags, []) == 0
        assert released.pop() is attrs.pop(name)
    number = ns["_number_constructor"]
    method = object()
    def tag(obj):
        if isinstance(obj, staticmethod):
            return abi.PY_TYPE_STATICMETHOD
        return abi.PY_TYPE_FUNC if obj is method else -1

    def add(obj, offset):
        if isinstance(obj, staticmethod):
            assert offset == abi.PYSTATICMETHODOBJECT_FUNC_OFFSET
            return [obj.__func__]
        return obj[offset // abi.C_POINTER_SIZE:]

    ns.update(_own_method=lambda cls, name: method if name == "__new__" else None,
              _member_tag=tag, ptr_add=add)
    for cls in (Count, Amount):
        assert number(cls) is method
    for cls in (Bag, DerivedCount, CustomCount, int, float):
        assert number(cls) is None
    attrs["__new__"] = None
    assert number(Count) is None
    for replacement in (object(), staticmethod(object())):
        attrs["__new__"] = replacement
        assert number(Count) is None and released.pop() is replacement
    for entry in (method, staticmethod(method)):
        attrs["__new__"] = entry
        assert number(Count) is method and released.pop() is entry
    attrs.clear()
    ns["pcc_gc_counts_alone"] = lambda: False
    assert number(Count) is None
    ns["_member_tag"] = lambda obj: abi.PY_TYPE_LIST
    assert guard(Bag, []) == 0
