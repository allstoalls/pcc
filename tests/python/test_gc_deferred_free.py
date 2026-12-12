"""Execute production deferred-free and collection-owner bodies over raw cells.

These deterministic ordering/interleaving controls complement the real owned
runtime fixtures in test_gc_deferred_free_native.py. They do not prove native
threading, allocator performance or complete collector correctness.
Specification: docs/project-intent.md (five-GC lifetime equality).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from tests.python.runtime_body_model import (
    declare_module_globals,
    gc_state_initial_values,
    load_functions,
)

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime/py"
SOURCE = RUNTIME / "freestanding_gc_deferred_free.py"
PREFIX = "pcc_gc_deferred_free_"
CANDIDATE, DEALLOCATING, MALLOC = 1024, 524288, 262144
TERMINAL = CANDIDATE | DEALLOCATING | MALLOC


GC_STATE = gc_state_initial_values()


def _load(path, namespace, names=None):
    """A whole module also declares its globals through the model's own
    ``define_*`` providers; externs are supplied by the raw-memory boundary."""
    if names is None:
        declare_module_globals(path, namespace)
    load_functions(path, names, namespace)


class Runtime:
    def __init__(self, backend=1):
        self.backend = backend
        self.memory, self.globals, self.tls, self.tls_defaults = {}, {}, {}, {}
        # A thread's unpublished tracked-count changes (freestanding_gc_tracking).
        self.tls_defaults["pcc_tls_tracked_delta"] = 0
        self.thread, self.next_address = 1, 4096
        self.world, self.graph, self.no_park = 1, 0, 0
        self.managed, self.nodes, self.freed, self.noted = set(), {}, set(), []
        self.events, self.atomics, self.retirement_failures = [], [], set()
        self.live_usable, self.reuse_on_free = 0, False
        self.free_hook = None
        self.ns = {
            "i64": int,
            "define_thread_local_i32": self.define_tls,
            "define_thread_local_ptr_null": self.define_tls,
            "define_global_i64": self.define_global,
            "define_global_ptr_null": self.define_global,
            "global_addr": self.global_address,
            "global_load_ptr": lambda name: self.read(self.global_address(name), 0),
            "global_store_ptr": lambda name, value: self.write(self.global_address(name), 0, value),
            "load_i32": self.read, "load_i64": self.read, "load_ptr": self.read,
            "store_i32": self.write, "store_i64": self.write, "store_ptr": self.write,
            "atomic_load_i64": lambda p, off, order: self.read(p, off),
            "atomic_load_i32": lambda p, off, order: self.read(p, off),
            "atomic_store_i64": lambda p, off, value, order: self.write(p, off, value),
            "atomic_rmw_i64": self.rmw, "atomic_cas_i64": self.cas,
            "null": lambda: 0, "ptr_is_null": lambda p: int(p == 0),
            "is_tagged_int": lambda p: 0, "ptr_eq": lambda a, b: int(a == b),
            "free": self.free, "malloc_usable_size": lambda p: self.read(p, -16),
            "pcc_platform_abort": self.abort,
            "pcc_thread_owns_stopped_world": lambda: int(self.world > 0),
            "pcc_thread_no_park_depth": lambda: self.no_park,
            "pcc_py_gc_minor_graph_lock_depth": lambda: self.graph,
            "pcc_capi_is_cext_type_tag": lambda tag: int(tag == 10001),
            "pcc_py_gc_minor_graph_lock": self.lock,
            "pcc_py_gc_minor_graph_unlock": self.unlock,
            "pcc_current_thread_id": lambda: self.thread,
        }
        for name, value in {
            "pcc_gc_backend_selected": backend,
            "pcc_gc_backend4_no_refcounts": int(backend != 0),
            "pcc_gc_config_initialized": 1,
        }.items():
            self.define_global(name, value)
        self.define_tls("pcc_gc_last_noted_free")
        _load(SOURCE, self.ns)

    def lock(self):
        assert self.graph == 0
        self.graph = 1

    def unlock(self):
        assert self.graph == 1
        self.graph = 0

    def alloc(self, usable=64, flags=TERMINAL, tag=3):
        obj = self.next_address
        self.next_address += max(128, usable + 64)
        self.memory[obj] = {0: 0, 8: tag, 12: flags, -48: 17, -40: 18,
                            -32: -1, -24: usable - 3, -16: usable, -8: 16}
        self.live_usable += usable
        self.managed.add(obj)
        return obj

    def define_global(self, name, value=0):
        if name not in self.globals:
            address = self.next_address
            self.next_address += 64
            self.globals[name] = address
            self.memory[address] = {0: value}

    def define_tls(self, name, value=0):
        self.tls_defaults[name] = value

    def global_address(self, name):
        if name in self.tls_defaults:
            key = self.thread, name
            if key not in self.tls:
                address = self.next_address
                self.next_address += 64
                self.tls[key] = address
                self.memory[address] = {0: self.tls_defaults[name]}
            return self.tls[key]
        if name not in self.globals and name in GC_STATE:
            # A GC state global the model did not define starts at its
            # declared value; any other unknown name still fails closed.
            self.define_global(name, GC_STATE[name])
        return self.globals[name]

    def scalar(self, name):
        return self.read(self.global_address(name), 0)

    def read(self, p, offset):
        assert p not in self.freed, "read after physical free"
        return self.memory[p][offset]

    def write(self, p, offset, value):
        assert p not in self.freed, "write after physical free"
        self.memory[p][offset] = value

    def rmw(self, operation, p, off, value, order):
        self.atomics.append((operation, p, value, order))
        old = self.read(p, off)
        self.write(p, off, old + value if operation == "add" else old - value)
        return old

    def cas(self, p, off, expected, desired, success, failure):
        self.atomics.append(("cas", p, desired, success))
        old = self.read(p, off)
        if old == expected:
            self.write(p, off, desired)
        return old

    def free(self, obj):
        assert obj not in self.freed, "double physical free"
        self.events.append(("free", obj, self.world, self.thread))
        self.live_usable -= self.read(obj, -16)
        if self.free_hook is not None:
            self.free_hook(obj)
        self.freed.add(obj)
        if self.reuse_on_free:
            # Any post-free read would observe a different allocator lifetime.
            self.memory[obj] = {0: -999, 8: -998, -16: -997}

    def abort(self):
        raise RuntimeError("production abort")

    def call(self, function, *args):
        return self.ns[PREFIX + function](*args)

    def counter(self, metric):
        return self.call("counter", metric)

    def install_free_boundary(self):
        def lock():
            self.graph += 1

        def unlock():
            self.graph -= 1

        def note(obj):
            self.events.append(("retire-index", obj))
            self.noted.append(obj)
            self.nodes.pop(obj, None)
            self.ns["global_store_ptr"]("pcc_gc_last_noted_free", obj)

        def unregister(obj):
            self.events.append(("retire-provenance", obj))
            if obj in self.retirement_failures:
                return -1
            self.managed.remove(obj)
            return 0

        def retire_granule(obj):
            return -1 if unregister(obj) < 0 else 1

        self.ns.update({
            "_gc0_terminal_free_has_no_metadata": lambda obj: 0,
            "pcc_gc_pointer_is_managed": lambda obj: int(obj in self.managed),
            "_object_graph_lock": lock, "_object_graph_unlock": unlock,
            "_gc3_forwarded_target_may_die": lambda obj: 1,
            "pcc_gc_object_index_find": lambda obj: self.nodes.get(obj, 0),
            "pcc_gc_note_object_freeing": note,
            "pcc_gc_pointer_unregister": unregister,
            "pcc_gc_granule_is_object_start": lambda obj: 1,
            "pcc_gc_granule_object_retire": retire_granule,
            "_minor_block_containing": lambda obj: 0,
        })
        _load(RUNTIME / "py_gc_backend.py", self.ns, {
            "pcc_gc_free_object_memory", "_gc_pointer_unregister_unowned_locked",
        })
        return self.ns["pcc_gc_free_object_memory"]


def test_owned_allocator_usable_query_requires_exact_raw_signature():
    from pcc.frontends.python.pipeline_freestanding import freestanding_gc_cross_object_runtime_imports
    declaration = 'query = extern("malloc_usable_size", (c_ptr,), c_int64)'
    assert freestanding_gc_cross_object_runtime_imports(declaration) == {"malloc_usable_size"}
    assert not freestanding_gc_cross_object_runtime_imports(declaration.replace("(c_ptr,)", "(c_int64,)"))
    assert not freestanding_gc_cross_object_runtime_imports(declaration.replace("c_int64)", "c_ptr)"))



def test_counter_reports_its_thread_local_pending_totals_and_rejects_unknown_metrics():
    rt = Runtime(0)
    rt.write(rt.global_address("pcc_gc_deferred_free_pending_count"), 0, 7)
    rt.write(rt.global_address("pcc_gc_deferred_free_pending_bytes"), 0, 100)
    counter = rt.ns["pcc_gc_deferred_free_counter"]
    assert [counter(i) for i in (0, 1, 99)] == [7, 100, -1]
