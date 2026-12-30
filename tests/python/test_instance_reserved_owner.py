"""Execute instance-owner production bodies in a bounded memory/RC model.

This covers physical storage, teardown and payload copies. Forwarding
is injected only for the reserved payload while instance/class addresses stay
stable; it does not qualify the legacy raw-entry ABI or native moving GC.
Container mode (GC0 without the probe) copies under both instances' own
locks, the lock their field writers hold, and releases after them.
"""
from __future__ import annotations

import ast
from collections import Counter
from functools import lru_cache
from pathlib import Path

import pytest
from py_class_sources import joined_source_path


RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"


@lru_cache(maxsize=1)
def _constants():
    values = {}
    for node in ast.parse((RUNTIME / "py_abi_constants.py").read_text()).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                values[node.targets[0].id] = ast.literal_eval(node.value)
            except (TypeError, ValueError):
                pass
    return values


# A class whose instances have no public __dict__ (__slots__ without it).
SLOTS_ONLY = _constants()["PY_FLAG_CLASS_SLOTS_ONLY"]


@lru_cache(maxsize=1)
def _production_code():
    path = joined_source_path(RUNTIME / "py_class.py")
    names = {
        "_instance_reserved_owner_slot", "_dynamic_attr_slot", "_instance_dict_of",
        "_instance_fields_dict", "_instance_storage_slot_count",
        "_instance_builtin_payload_slot", "py_instance_copy_builtin_payload",
        "py_bytearray_payload",
        "py_instance_new", "py_instance_dealloc", "_class_seal_layout",
    }
    flags = {"_ABSTRACT_CLASS_FLAG", "_DICT_INSTANCE_FIELDS_FLAG", "_CLASS_LAYOUT_SEALED"}
    body, constants = [], []
    for node in ast.parse(path.read_text(), filename=str(path)).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node.decorator_list = []
            body.append(node)
        elif isinstance(node, ast.Assign) and ast.unparse(node.targets[0]) in flags:
            constants.append(node)
    assert {node.name for node in body} == names and len(constants) == len(flags)
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    module = ast.Module(body=[future] + constants + body, type_ignores=[])
    return compile(ast.fix_missing_locations(module), str(path), "exec")


class _Block:
    def __init__(self, size, kind):
        self.size, self.kind = size, kind
        self.data, self.alive = {}, True


class _Memory:
    def __init__(self, backend=4):
        self.abi, self.backend = _constants(), backend
        self.depth, self.on_lock, self.on_user_del = 0, None, None
        self.forward, self.finalizers = {}, {}
        self.retains, self.releases = Counter(), Counter()
        self.allocations, self.freed, self.tracked = [], [], []
        self.store_calls, self.resolved_slots = [], []
        # Whether the one-step free takes a dead instance.
        self.one_step = False
        self.container_mode, self.container_depth = 0, 0
        self.graph_locks, self.pair_locks = 0, []
        self.single_locks = []
        ns = dict(self.abi)
        ns.update({
            # No class of the model derives from an exception.
            "_class_has_exception_base": lambda cls: 0,
            "null": lambda: None, "ptr_is_null": lambda p: int(p is None),
            "ptr_add": self.add, "load_ptr": self.read_ptr,
            "load_i32": lambda p, o: self.read(p, o, 4, 0),
            "atomic_load_i32": lambda p, o, order: self.read(p, o, 4, 0),
            "atomic_rmw_i32": self.atomic_or,
            "load_i64": lambda p, o: self.read(p, o, 8, 0),
            "store_ptr": self.write, "store_i64": self.write,
            "store_i32": lambda p, o, v: self.write(p, o, v, 4),
            "memset": self.memset,
            "_ptr_is_instance": lambda p: self.is_kind(p, "instance"),
            "_is_c_object": lambda _p: 0,
            "_dealloc_ptr_is_instance": lambda p: self.is_kind(p, "instance"),
            "_ptr_is_class": lambda p: self.is_kind(p, "class"),
            "_ptr_can_have_header": lambda p: p is not None,
            "pcc_gc_load_ptr": lambda _owner, slot: self.read_ptr(slot, 0),
            "pcc_gc_resolve_root_slot_unlocked": self.resolve_slot,
            "pcc_gc_store_ptr": self.store_owner,
            "pcc_gc_store_field_ptr": self.store_field,
            "pcc_py_gc_minor_graph_lock": self.lock,
            "pcc_py_gc_minor_graph_unlock": self.unlock,
            "py_incref": self.retain, "py_decref": self.release,
            "pcc_gc_alloc": self.allocate,
            "py_gc_track": lambda p: self.tracked.append(self.location(p)[0]),
            "py_gc_untrack": lambda _p: None,
            "py_weakref_invalidate": lambda _p: None,
            "py_user_del_dispatch": self.user_del,
            "pcc_gc_note_object_freeing": lambda _p: None,
            "pcc_gc_free_object_memory": self.free,
            "pcc_gc_free_dead_instance": self.free_at_once,
            "is_tagged_int": lambda p: int(isinstance(p, int) and p & 1),
            "pcc_gc_pointer_is_managed": lambda p: int(self.location(p)[0].alive),
            "pcc_gc_object_index_find": lambda p: p,
            "_gc_backend_selected_fast": lambda: self.backend,
            "_lookup_field_index": lambda _cls, _name: -1,
            "_class_has_exception_base": lambda _cls: 0,
            "_fields_lock_themselves": lambda: self.container_mode,
            "stack_alloc": lambda size: {"size": size},
            "pcc_container_lock_pair": self.lock_pair,
            "pcc_container_unlock_pair": self.unlock_pair,
            "pcc_gc_retain_plan_prepare_locked": self.retain_prepare,
            "pcc_gc_retain_plan_finish": self.retain_finish,
            "pcc_gc_store_ptr_plan_init": self.store_plan_init,
            "pcc_gc_store_ptr_plan_commit_locked": self.store_plan_commit,
            "pcc_gc_store_ptr_plan_finish": self.store_plan_finish,
        })
        exec(_production_code(), ns)
        self.ns = ns

    @staticmethod
    def location(pointer, offset=0):
        if isinstance(pointer, tuple):
            return pointer[0], pointer[1] + offset
        return pointer, offset

    def add(self, pointer, offset):
        return self.location(pointer, offset)

    def read(self, pointer, offset, width=8, default=None):
        block, offset = self.location(pointer, offset)
        assert block.alive, "read through stale owner"
        assert 0 <= offset and offset + width <= block.size, "read outside allocated storage"
        return block.data.get(offset, default)

    def read_ptr(self, pointer, offset=0):
        return self.read(pointer, offset)

    def write(self, pointer, offset, value, width=8):
        block, offset = self.location(pointer, offset)
        assert block.alive, "write through stale owner"
        assert 0 <= offset and offset + width <= block.size, "write outside allocated storage"
        block.data[offset] = value

    def memset(self, pointer, byte, size):
        block, offset = self.location(pointer)
        assert byte == 0 and 0 <= offset and offset + size <= block.size
        for relative in range(0, size, self.abi["C_POINTER_SIZE"]):
            self.write(block, offset + relative, None)

    def is_kind(self, pointer, kind):
        return pointer is not None and self.location(pointer)[0].kind == kind

    def payload(self):
        value = _Block(32, "payload")
        value.data[0] = 1
        return value

    def class_object(self, n_fields, flags):
        cls = _Block(self.abi["PYCLASSOBJECT_SIZE"], "class")
        cls.data.update({0: 1, self.abi["PYCLASSOBJECT_N_FIELDS_OFFSET"]: n_fields,
                         self.abi["PYOBJECTHEADER_FLAGS_OFFSET"]: flags,
                         self.abi["PYCLASSOBJECT_TYPE_TAG_ALLOC_OFFSET"]: self.abi["PY_TYPE_INSTANCE"]})
        return cls

    def allocate(self, size, tag, flags):
        inst = _Block(size, "instance")
        inst.data.update({0: 1, self.abi["PYOBJECTHEADER_TYPE_TAG_OFFSET"]: tag,
                          self.abi["PYOBJECTHEADER_FLAGS_OFFSET"]: flags})
        self.allocations.append(inst)
        return inst

    def instance(self, n_fields=2, flags=SLOTS_ONLY):
        cls = self.class_object(n_fields, flags)
        inst = self.ns["py_instance_new"](cls)
        return inst, cls

    def reserved(self, inst, n_fields):
        return self.add(inst, self.abi["PYINSTANCEOBJECT_FIELDS_OFFSET"] + max(n_fields, 0) * self.abi["C_POINTER_SIZE"])

    def populate(self, inst, n_fields):
        fields = []
        for index in range(max(n_fields, 0)):
            value = self.payload()
            self.write(inst, self.abi["PYINSTANCEOBJECT_FIELDS_OFFSET"] + index * self.abi["C_POINTER_SIZE"], value)
            fields.append(value)
        owner = self.payload()
        self.write(self.reserved(inst, n_fields), 0, owner)
        return fields, owner

    def retain(self, value):
        if value is not None:
            assert value.alive, "retained stale reserved payload"
            value.data[0] += 1
            self.retains[value] += 1

    def release(self, value):
        if value is not None:
            assert value.alive and value.data[0] > 0, "released stale or unowned payload"
            value.data[0] -= 1
            self.releases[value] += 1
            if value.data[0] == 0 and value in self.finalizers:
                self.finalizers[value]()

    def lock(self):
        assert self.container_depth == 0, "a container lock holder takes no graph lock"
        self.graph_locks += 1
        if self.depth == 0 and self.on_lock is not None:
            hook, self.on_lock = self.on_lock, None
            hook()
        self.depth += 1

    def unlock(self):
        self.depth -= 1
        assert self.depth >= 0

    def lock_pair(self, first, second):
        assert self.container_mode and self.container_depth == 0
        self.container_depth += 1
        self.pair_locks.append((self.location(first)[0], self.location(second)[0]))

    def unlock_pair(self, first, second):
        assert self.pair_locks[-1] == (self.location(first)[0], self.location(second)[0])
        self.container_depth -= 1

    def retain_prepare(self, plan, value):
        assert plan["size"] == 56 and self.container_depth > 0
        self.retain(value)
        return value

    def retain_finish(self, plan):
        assert plan["size"] == 56 and self.container_depth == 0

    def store_plan_init(self, plan, owner, backend):
        assert plan["size"] == 128 and backend == 0
        plan.update(owner=self.location(owner)[0], old=None, committed=False)

    def store_plan_commit(self, plan, owner, slot, value):
        assert self.container_depth > 0, "a field swap holds its owner's lock"
        assert plan["owner"] is self.location(owner)[0] is self.location(slot)[0]
        self.retain(value)
        plan.update(old=self.read_ptr(slot), committed=True)
        self.write(slot, 0, value)
        return 1

    def store_plan_finish(self, plan):
        assert self.container_depth == 0, "a displaced value is released after the lock"
        if plan["committed"]:
            self.release(plan["old"])

    def resolve_slot(self, slot, offset):
        assert self.depth > 0, "owning resolution must be protected"
        location = self.location(slot, offset)
        value = self.read_ptr(location)
        if value in self.forward:
            value = self.forward[value]
            self.write(location, 0, value)
        self.resolved_slots.append(location)
        return value

    def atomic_or(self, operation, obj, offset, value, order):
        assert operation == "or" and order == "release"
        before = self.read(obj, offset, 4, 0)
        self.write(obj, offset, before | value, 4)
        return before

    def store_field(self, owner, slot, value):
        # Model one completed field transaction. Real stripe exclusion is
        # checked by the native payload-publication witness.
        self.store_calls.append((self.location(owner)[0], self.location(slot), value))
        if self.container_mode:
            assert self.container_depth == 0
            self.container_depth += 1
            self.single_locks.append(self.location(owner)[0])
        else:
            self.lock()
        old = self.read_ptr(slot)
        self.retain(value)
        self.write(slot, 0, value)
        if self.container_mode:
            self.container_depth -= 1
        else:
            self.unlock()
        assert self.container_depth == 0 and self.depth == 0
        self.release(old)

    def store_owner(self, owner, slot, value):
        self.store_calls.append((self.location(owner)[0], self.location(slot), value))
        old = self.read_ptr(slot)
        old = self.forward.get(old, old)
        if old is value:
            return
        self.retain(value)
        self.write(slot, 0, value)
        assert self.depth == 0, "terminal decref/finalizer remains outside caller graph lock"
        self.release(old)

    def user_del(self, inst):
        if self.on_user_del is not None:
            self.on_user_del(inst)

    def free_at_once(self, inst):
        if self.one_step:
            self.free(inst)
        return int(self.one_step)

    def free(self, inst):
        block, _ = self.location(inst)
        assert block.alive, "double instance free"
        block.alive = False
        self.freed.append(block)


@pytest.mark.parametrize("n_fields", [-1, 0, 2])
@pytest.mark.parametrize("flags", [0, SLOTS_ONLY])
def test_reserved_storage_is_independent_of_public_dict_visibility(n_fields, flags):
    model = _Memory()
    inst, cls = model.instance(n_fields, flags)
    _fields, owner = model.populate(inst, n_fields)
    slot = model.ns["_instance_reserved_owner_slot"](inst, cls)
    assert slot == model.reserved(inst, n_fields)
    assert model.read_ptr(slot) is owner
    visible = model.ns["_dynamic_attr_slot"](inst)
    assert visible == (None if flags & SLOTS_ONLY else slot)
    public_dict = model.ns["_instance_dict_of"](inst, cls)
    assert public_dict is (None if flags & SLOTS_ONLY else owner)


@pytest.mark.parametrize("n_fields", [-1, 0, 2])
@pytest.mark.parametrize("flags", [0, SLOTS_ONLY])
def test_instance_allocation_reserves_slot_even_for_malformed_count(n_fields, flags):
    model = _Memory()
    inst, cls = model.instance(n_fields, flags)
    block, _ = model.location(inst)
    assert block.size == model.abi["PYINSTANCEOBJECT_SIZE"] + (max(n_fields, 0) + 1) * model.abi["C_POINTER_SIZE"]
    assert model.read_ptr(model.reserved(inst, n_fields)) is None
    assert model.read_ptr(inst, model.abi["PYINSTANCEOBJECT_CLS_OFFSET"]) is cls


@pytest.mark.parametrize("n_fields", [-1, 0, 2])
@pytest.mark.parametrize("flags", [0, SLOTS_ONLY])
def test_deallocation_clears_reserved_owner_before_reentrant_finalizer(n_fields, flags):
    model = _Memory()
    inst, _cls = model.instance(n_fields, flags)
    fields, owner = model.populate(inst, n_fields)
    slot = model.reserved(inst, n_fields)
    observed = []

    def finalize():
        observed.append(model.read_ptr(slot))
        # A reentrant cleanup reads the already-cleared physical slot and
        # cannot consume the same owner a second time.
        model.store_owner(inst, slot, None)

    model.finalizers[owner] = finalize
    model.write(inst, 0, 0)
    model.ns["py_instance_dealloc"](inst)
    assert observed == [None]
    assert owner.data[0] == 0 and model.releases[owner] == 1
    assert all(value.data[0] == 0 and model.releases[value] == 1 for value in fields)
    assert (model.location(inst)[0], slot, None) in model.store_calls
    assert model.freed == [model.location(inst)[0]]


@pytest.mark.parametrize("one_step", [False, True])
def test_deallocation_frees_once_and_touches_only_what_the_instance_owns(one_step):
    """An instance that never had a dict stores nothing into its slot, a
    small int field is no reference, and the free is one of the two kinds."""
    model = _Memory(0)
    model.one_step = one_step
    inst, cls = model.instance(2, 0)
    model.write(inst, model.abi["PYINSTANCEOBJECT_FIELDS_OFFSET"], 7)
    model.write(inst, 0, 0)
    model.ns["py_instance_dealloc"](inst)
    assert model.store_calls == []
    assert list(model.releases) == [cls]
    assert model.freed == [model.location(inst)[0]]


@pytest.mark.parametrize("backend", [0, 3, 4])
@pytest.mark.parametrize("flags", [0, SLOTS_ONLY])
def test_resurrection_preserves_static_and_reserved_owners(backend, flags):
    model = _Memory(backend)
    inst, _cls = model.instance(2, flags)
    fields, owner = model.populate(inst, 2)
    model.write(inst, 0, 0)
    model.write(inst, model.abi["PYOBJECTHEADER_FLAGS_OFFSET"], 524288, 4)
    model.on_user_del = lambda value: model.write(value, 0, 1)
    model.ns["py_instance_dealloc"](inst)
    assert not model.releases and not model.freed and not model.store_calls
    assert model.read_ptr(model.reserved(inst, 2)) is owner
    assert all(value.data[0] == 1 for value in fields + [owner])
    for index, value in enumerate(fields):
        assert model.read_ptr(inst, model.abi["PYINSTANCEOBJECT_FIELDS_OFFSET"] + index * model.abi["C_POINTER_SIZE"]) is value
    assert model.read(inst, model.abi["PYOBJECTHEADER_FLAGS_OFFSET"], 4, 0) & 524288 == 0


def test_container_mode_copies_builtin_payload_under_both_instances_locks():
    model = _Memory(0)
    model.container_mode = 1
    cls = model.class_object(2, 0)
    pointer = model.abi["C_POINTER_SIZE"]
    # Two declared fields, the reserved owner, then the builtin payload.
    cls.data[model.abi["PYCLASSOBJECT_INSTANCE_SIZE_OFFSET"]] = model.abi["PYINSTANCEOBJECT_FIELDS_OFFSET"] + 4 * pointer
    source = model.ns["py_instance_new"](cls)
    destination = model.ns["py_instance_new"](cls)
    payload_offset = model.abi["PYINSTANCEOBJECT_FIELDS_OFFSET"] + 3 * pointer
    payload = model.payload()
    model.write(payload, model.abi["PYOBJECTHEADER_TYPE_TAG_OFFSET"], model.abi["PY_TYPE_BYTES"], 4)
    assert model.ns["py_bytearray_payload"](source) is None
    model.write(source, payload_offset, payload)
    assert model.ns["py_bytearray_payload"](source) is None
    model.retains.clear()
    model.graph_locks = 0
    model.ns["py_instance_copy_builtin_payload"](source, destination)
    assert model.container_depth == 0 and model.graph_locks == 0
    assert model.pair_locks == [(model.location(source)[0], model.location(destination)[0])]
    assert model.read_ptr(source, payload_offset) is payload
    assert model.read_ptr(destination, payload_offset) is payload
    assert payload.data[0] == 2 and model.retains == Counter({payload: 1})
    assert not model.releases


@pytest.mark.parametrize("container_mode",(0,1))
def test_mutable_builtin_payload_is_copied_not_shared_by_actual_dispatch(container_mode):
    model = _Memory(0)
    model.container_mode = container_mode
    cls = model.class_object(0, 0)
    pointer = model.abi["C_POINTER_SIZE"]
    base = model.abi["PYINSTANCEOBJECT_FIELDS_OFFSET"]
    cls.data[model.abi["PYCLASSOBJECT_INSTANCE_SIZE_OFFSET"]] = base + 2 * pointer
    source = model.ns["py_instance_new"](cls)
    destination = model.ns["py_instance_new"](cls)
    storage, copied = model.payload(), model.payload()
    offset = model.abi["PYOBJECTHEADER_TYPE_TAG_OFFSET"]
    for value in (storage, copied):
        model.write(value, offset, model.abi["PY_TYPE_BYTEARRAY"], 4)
    model.write(source, base + pointer, storage)
    assert model.ns["py_bytearray_payload"](source) is storage
    calls = []

    def duplicate(value):
        calls.append(value)
        return copied

    model.ns["py_bytearray_from_obj"] = duplicate
    model.retains.clear()
    model.graph_locks = 0
    model.ns["py_instance_copy_builtin_payload"](source, destination)
    assert model.container_depth == 0 and model.depth == 0
    assert model.single_locks == ([model.location(destination)[0]] if container_mode else [])
    assert model.graph_locks == (0 if container_mode else 1)
    assert calls == [storage]
    assert model.read_ptr(source, base + pointer) is storage
    assert model.read_ptr(destination, base + pointer) is copied
    assert storage.data[0] == copied.data[0] == 1
    assert model.retains == Counter({copied: 1})
    assert model.releases == Counter({copied: 1})
