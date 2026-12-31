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
            "_container_clear",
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

    # A new instance has an empty value: its construction only fills it.
    if failure == "clear":
        return
    direct = Dispatch(storage(), (source,), {}, fail)
    fill = load_functions(RUNTIME / "py_class_builtin_types.py", {"_container_subclass_fill"},
                          direct.ns, local_helpers=False)["_container_subclass_fill"]
    assert fill(tag, direct.storage, [source], None, 0, None) == (0 if failure == "success" else -1)
    assert direct.calls == plan[1:]


class Bag(list):
    pass


class Tags(set):
    pass


class Pair(tuple):
    pass


class Table(dict):
    pass


class Mixin:
    pass


class Derived(Mixin, Bag):
    pass


class Before(Mixin, Pair):
    pass


class After(Pair, Mixin):
    pass


class BagAfter(Bag, Mixin):
    pass


class Meta(type):
    pass


def constructor_guard():
    """The guards over host classes, whose own methods are in ``methods`` and
    later assignments in ``attrs``, both by class."""
    methods, attrs, released = {}, {}, []
    roots = {"pcc_type_cls_int": int, "pcc_type_cls_float": float, "py_object_root_cache": object}
    tags = {list: abi.PY_TYPE_LIST, tuple: abi.PY_TYPE_TUPLE, dict: abi.PY_TYPE_DICT, set: abi.PY_TYPE_SET,
            int: abi.PY_TYPE_INT, float: abi.PY_TYPE_FLOAT, str: abi.PY_TYPE_STR, frozenset: -9,
            type: abi.PY_TYPE_CLASS, object: -9}

    def lookup(mapping, name, length, word):
        assert len(name) == length
        if name not in mapping:
            return 0
        if mapping[name] is None:
            return -1  # A miss that would require custom equality.
        word[0] = mapping[name]
        return 1

    provided = {
        "pcc_gc_counts_alone": lambda: True,
        "_metaclass": type, "py_builtin_type_class_tag": lambda cls: tags.get(cls, -2),
        "load_i32": lambda cls, offset: 0 if offset == abi.PYOBJECTHEADER_FLAGS_OFFSET else len(cls.__mro__),
        "load_ptr": lambda cls, offset: cls[offset] if type(cls) is dict else cls.__mro__,
        "ptr_add": lambda objs, offset: objs[offset // abi.C_POINTER_SIZE:],
        "pcc_gc_load_ptr": lambda cls, items: items[0],
        "ptr_eq": lambda left, right: left is right,
        "global_load_ptr": roots.get, "ptr_is_null": lambda item: item is None,
        "cstr": str, "strlen": len, "null": lambda: None,
        "_class_method_alias_index": lambda cls, name: 0 if name in methods.get(cls, ()) else -1,
        "py_class_attrs_dict": lambda cls, create: attrs.get(cls),
        "stack_alloc": lambda size: {}, "store_ptr": lambda ptr, offset, obj: ptr.__setitem__(offset, obj),
        "store_i32": lambda ptr, offset, value: ptr.__setitem__(offset, value),
        "pcc_dict_get_name_bytes": lookup, "py_decref": released.append,
    }
    ns = load_functions(RUNTIME / "py_class_members.py", [
        "_direct_builtin_parent", "_inherits_container_method", "_class_has_method_entry", "_number_constructor",
    ], provided, local_helpers=False)
    ns = load_functions(RUNTIME / "py_class_special.py", [
        "_container_class_constructor", "_program_initializes",
    ], ns, local_helpers=False)
    return ns, methods, attrs, released


def container_choice(ns, cls):
    made = {}
    kind = ns["_container_class_constructor"](cls, made)
    assert (0 in made) == (kind in (1, 3))
    return (kind, made.get(0, 0))


def test_constructor_guard_takes_the_first_method_of_the_class():
    ns, methods, attrs, released = constructor_guard()
    allocates = 256
    kinds = {Bag: abi.PY_TYPE_LIST, Derived: abi.PY_TYPE_LIST, BagAfter: abi.PY_TYPE_LIST, Tags: abi.PY_TYPE_SET,
             Table: abi.PY_TYPE_DICT, Pair: abi.PY_TYPE_TUPLE, Before: abi.PY_TYPE_TUPLE, After: abi.PY_TYPE_TUPLE}
    for cls, tag in kinds.items():
        assert container_choice(ns, cls) == (1, tag)
        assert ns["_program_initializes"](cls, tag) == 0
    for other in (type("Number", (int,), {}), type("Text", (str,), {}), type("Frozen", (frozenset,), {}),
                  type("Plain", (), {}), object):
        assert container_choice(ns, other) == (0, 0)
    for cls, tag in kinds.items():
        for owner in cls.__mro__[:-1]:
            if owner in (list, tuple, dict, set):
                continue
            # Only the methods before the container count, and tuple alone
            # leaves __init__ to the classes after it.
            before = cls.__mro__.index(owner) < next(
                index for index, base in enumerate(cls.__mro__) if base in (list, tuple, dict, set))
            for name in ("__new__", "__init__"):
                counts = before or (name == "__init__" and tag == abi.PY_TYPE_TUPLE)
                expected = (1, tag)
                if counts and name == "__new__":
                    expected = (3, tag | allocates)
                elif counts:
                    expected = (0, 0) if tag == abi.PY_TYPE_TUPLE else (2, 0)
                methods[owner] = {name}
                assert container_choice(ns, cls) == expected
                assert ns["_program_initializes"](cls, tag) == int(counts and name == "__init__")
                methods[owner] = {"__new__", "__init__"}
                initializes = 512 if before or tag == abi.PY_TYPE_TUPLE else 0
                if before:
                    assert container_choice(ns, cls) == (3, tag | allocates | initializes)
                methods.clear()
                for value in (None, object()):
                    # None stands for a dictionary that only an __eq__ could read.
                    attrs[owner] = {name: value}
                    assert container_choice(ns, cls) == expected
                    assert ns["_program_initializes"](cls, tag) == int(counts and name == "__init__")
                    attrs.clear()
                assert value in released or not counts
                released.clear()


def test_number_constructor_guard_declines_ambiguous_or_replaced_entries():
    class Amount(float):
        pass

    class Count(int):
        pass

    class DerivedCount(Count):
        pass

    class CustomCount(int, metaclass=Meta):
        pass

    ns, methods, by_class, released = constructor_guard()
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
    attrs = by_class[Count] = {"__new__": None}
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
