"""Execute the production death note and its callers on deterministic shims.

Raw memory, thread-local words and deallocation are models, so these are host
contract tests; the native archive tests cover the real runtime.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from pcc.runtime.py.py_abi_constants import PY_TYPE_INT, PY_TYPE_VALUEBOX
from py_class_sources import joined_source_path

RUNTIME = Path(__file__).resolve().parents[2] / "pcc/runtime/py"


def _load(filename, names, namespace):
    path = joined_source_path(RUNTIME / filename)
    nodes = [node for node in ast.parse(path.read_text(encoding="utf-8")).body
             if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in nodes} == set(names)
    for node in nodes:
        node.decorator_list = []
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)


class NoteRuntime:
    def __init__(self, metadata_free=0, tracked=0):
        self.memory = {}
        self.next_address = 1000
        self.tls = {"pcc_gc_last_noted_free": -123}
        self.globals = {
            "pcc_gc_config_initialized": {0: 1},
            "pcc_diagnostics_runtime_log_fast_state": {0: 0},
        }
        self.notes = []
        self.reused = set()
        self.locks = 0
        self.events = []
        self.live_bytes = 64
        self.obj = self.allocate({0: 0, 8: PY_TYPE_INT, 12: 0})
        self.node = self.allocate({0: self.obj, 8: 64, 32: 0, 80: 0})
        self.index = {self.obj: self.node}
        self.tls["pcc_gc_last_alloc"] = self.obj
        self.ns = {
            "null": lambda: 0,
            "ptr_is_null": lambda p: int(p == 0), "ptr_eq": lambda a, b: int(a == b),
            "global_load_ptr": lambda name: self.tls.get(name, 0),
            "global_store_ptr": self.store_thread_word,
            "global_addr": lambda name: self.globals[name],
            "load_ptr": self.load, "load_i64": self.load, "load_i32": self.load,
            "store_ptr": self.store, "store_i64": self.store, "store_i32": self.store,
            "_object_graph_lock": lambda: self.lock(1),
            "_object_graph_unlock": lambda: self.lock(-1),
            "pcc_gc_object_index_find": lambda obj: self.event("find", obj) or self.index.get(obj, 0),
            "pcc_gc_object_index_remove": lambda obj: self.event("remove", obj) or self.index.pop(obj),
            "pcc_gc_granule_is_object_start": lambda obj: 1,
            "_gc_tracks_objects": lambda: tracked,
            "_gc0_terminal_free_has_no_metadata": lambda obj: metadata_free,
            "_object_node_freeing": lambda node: self.load(node, 32),
            "_set_object_node_freeing": lambda node, value: self.store(node, 32, value),
            "_object_node_size": lambda node: self.load(node, 8),
            "_live_bytes_subtract": self.debit,
            "_unlink_object_node": lambda node: self.event("unlink", node),
            "_object_node_release": self.release,
        }
        _load("py_gc_backend.py", ["pcc_gc_note_object_freeing"], self.ns)

    def allocate(self, fields):
        address = self.next_address
        self.next_address += 128
        self.memory[address] = fields
        return address

    def load(self, p, offset):
        assert not isinstance(p, int) or p not in self.reused, "stale address read"
        return (p if isinstance(p, dict) else self.memory[p])[offset]

    def store(self, p, offset, value):
        assert p not in self.reused, "stale address write"
        self.memory[p][offset] = value

    def store_thread_word(self, name, value):
        self.tls[name] = value
        if name == "pcc_gc_last_noted_free":
            self.notes.append(value)

    def lock(self, delta):
        self.locks += delta
        assert self.locks in (0, 1)
        self.events.append(("lock" if delta == 1 else "unlock", self.locks))

    def event(self, kind, value):
        assert self.locks == 1
        self.events.append((kind, value))

    def debit(self, size):
        self.event("debit", size)
        self.live_bytes -= size

    def release(self, node):
        self.event("release", node)
        assert node not in self.index.values()
        self.reused.add(node)  # A later read through the node must fail.

    def note(self, obj):
        self.ns["pcc_gc_note_object_freeing"](obj)
        assert self.locks == 0

    def kinds(self):
        return [kind for kind, _ in self.events]


def test_an_object_without_a_node_is_noted_in_one_transaction():
    runtime = NoteRuntime()
    runtime.note(runtime.obj)
    assert runtime.kinds() == ["lock", "find", "unlock"]
    assert runtime.index == {runtime.obj: runtime.node} and runtime.live_bytes == 64
    assert runtime.notes == [runtime.obj]


@pytest.mark.parametrize("already_freeing", [0, 1])
def test_a_tracked_object_leaves_the_index_and_its_size_counts_once(already_freeing):
    runtime = NoteRuntime(tracked=1)
    runtime.memory[runtime.node][32] = already_freeing
    runtime.note(runtime.obj)
    assert runtime.kinds().count("lock") == runtime.kinds().count("unlock") == 1
    assert runtime.index == {} and runtime.reused == {runtime.node}
    assert runtime.live_bytes == (64 if already_freeing else 0)
    assert runtime.notes == [runtime.obj]


def test_a_leased_object_is_not_noted():
    runtime = NoteRuntime(tracked=1)
    runtime.memory[runtime.node][80] = 1
    runtime.note(runtime.obj)
    assert runtime.index == {runtime.obj: runtime.node} and runtime.notes == []


@pytest.mark.parametrize("metadata_free", [0, 1])
def test_nothing_is_noted_without_an_object_or_metadata(metadata_free):
    runtime = NoteRuntime(metadata_free=metadata_free)
    runtime.note(runtime.obj if metadata_free else 0)
    assert runtime.notes == [] and runtime.events == []


@pytest.mark.parametrize("caller", ["decref", "instance"])
def test_a_terminal_caller_notes_the_death_once_before_the_storage_goes(caller):
    runtime = NoteRuntime()
    obj = runtime.obj

    def deallocate(value):
        # The address is on its terminal path when the storage is reclaimed.
        # Model immediate reuse and reject later accesses.
        assert runtime.notes == [obj] and value == obj
        runtime.reused.add(value)

    def unexpected_probe(value):
        pytest.fail("terminal callers must not probe an address after reclaim")

    runtime.ns.update({
        "PYOBJECTHEADER_REFCOUNT_OFFSET": 0, "PYOBJECTHEADER_FLAGS_OFFSET": 12,
        "PY_TYPE_GEN": 15, "PY_TYPE_INSTANCE": 20, "PY_TYPE_USER_CLASS_START": 100,
        "PY_TYPE_INT": PY_TYPE_INT, "PY_TYPE_VALUEBOX": PY_TYPE_VALUEBOX,
        "PY_TYPE_STR": 4, "PY_TYPE_FLOAT": 3, "PY_TYPE_BYTES": 5, "PY_TYPE_COMPLEX": 6,
        "PY_FLAG_GC_TRACKED": 2, "PY_FLAG_STR_INTERNED": 2097152, "PY_FLAG_STR_OFFSETS": 8388608,
        # Any thread may run beside this one, and both one-step frees decline.
        "pcc_gc_counts_alone": lambda: 0,
        "pcc_gc_free_terminal_leaf": lambda o: 0,
        "pcc_gc_free_dead_instance": lambda o: 0,
        "pcc_refcount_forget": lambda o: None,
        "py_gc_untrack": lambda o: None,
        "py_weakref_invalidate": lambda o: None,
        "py_user_del_dispatch": lambda o: None,
        "_dealloc_ptr_is_instance": lambda o: False,
        "pcc_gc_pointer_is_managed": unexpected_probe,
        "pcc_dealloc_with_trash": lambda o, tag: deallocate(o),
        "pcc_gc_free_object_memory": deallocate,
    })
    if caller == "decref":
        _load("py_obj.py", ["_py_decref_finish", "_py_decref_finish_values", "_finish_dead"], runtime.ns)
        runtime.ns["_py_decref_finish"]({0: obj, 8: PY_TYPE_INT, 32: 0, 40: 1, 48: 0})
    else:
        _load("py_class.py", ["py_instance_dealloc"], runtime.ns)
        runtime.ns["py_instance_dealloc"](obj)
    assert runtime.notes == [obj] and runtime.reused == {obj}
