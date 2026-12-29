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
