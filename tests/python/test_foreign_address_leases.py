"""Execute production lease bodies against deterministic lock/object metadata."""
from __future__ import annotations
from pathlib import Path
import pytest

from pcc.runtime.py import py_abi_constants as abi
from tests.python.runtime_body_model import load_functions

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "pcc/runtime/py"


def _functions(path, names, namespace):
    load_functions(path, names, namespace)


class Model:
    def __init__(self, backend=0, *, initialized=True):
        self.memory = {
            ("pcc_gc_backend_selected", 0): backend,
            ("pcc_gc_config_initialized", 0): int(initialized),
            # These models run the checked lease path, which the refcount
            # provenance probe keeps on every collector. Without it a lease
            # on GC0-2 is a no-op token (see the production cases below):
            # the collector cannot change once an object exists, and GC0-2
            # never move one.
            ("pcc_gc_refcount_provenance_probe", 0): 1,
        }
        self.nodes = {}
        self.proven = set()
        self.depth = 0
        self.on_lock = None
        self.on_unlock = None
        self.on_compare_exchange = None
        self.events = []
        self.ns = dict(i64=int, PYOBJECTHEADER_FLAGS_OFFSET=12, PY_FLAG_GC_PINNED=64,
            MODE_LEASE_SHARD_COUNT=32, MODE_LEASE_SHARD_STRIDE=128,
            ptr_to_int=lambda value:value,
            ptr_is_null=lambda p: int(p == 0), is_tagged_int=lambda p: int(isinstance(p, int) and p & 1),
            null=lambda: 0, ptr_eq=lambda a,b: int(a == b), global_addr=lambda p:p,
            load_i32=self.load, load_i64=self.load, load_ptr=self.load,
            atomic_load_i64=lambda base,offset,order:self.load(base,offset),
            atomic_load_i32=lambda base,offset,order:self.load(base,offset),
            atomic_store_i64=lambda base,offset,value,order:self.store(base,offset,value),
            atomic_cas_i64=self.compare_exchange,
            store_i32=self.store, store_i64=self.store, store_ptr=self.store,
            global_load_ptr=lambda p:self.load(p,0), global_store_ptr=lambda p,v:self.store(p,0,v),
            pcc_gc_config_ensure=self.ensure_config,
            pcc_gc_resolve_root_slot_unlocked=self.resolve,
            pcc_gc_object_index_find=lambda p:self.nodes.get(p,0),
            pcc_gc_forwarding_index_find=lambda p:0,
            pcc_gc_granule_is_object_start=lambda p:1 if p in self.proven else -1,
            pcc_gc_managed_pointer_index_contains=lambda p:0,
            pcc_gc_managed_pointer_index_seen=lambda p:0,
            pcc_gc_static_literal_contains=lambda p:0,
            pcc_py_gc_minor_graph_lock=self.lock, pcc_py_gc_minor_graph_unlock=self.unlock)
        self.ns.update({name: value for name, value in vars(abi).items()
                        if name.startswith("PY_TYPE_")})
        _functions(RUNTIME / "freestanding_gc_root_operations.py", {
            "pcc_gc_foreign_lease_acquire", "pcc_gc_borrowed_lease_acquire",
            "_foreign_lease_acquire", "pcc_gc_foreign_lease_release",
            "pcc_gc_object_is_address_pinned",
            "_mode_lease_shard_index", "_mode_lease_reserve_shard",
            "_mode_lease_release_shard",
            "pcc_gc_foreign_lease_count_quiescent"}, self.ns)

    def load(self, base, offset=0):
        return self.memory.get((base,offset),0)

    def store(self, base, offset, value):
        self.memory[base,offset] = value

    def ensure_config(self):
        self.store("pcc_gc_config_initialized", 0, 1)
        return self.load("pcc_gc_backend_selected", 0)

    def compare_exchange(self, base, offset, expected, desired, success, failure):
        if self.on_compare_exchange:
            hook, self.on_compare_exchange = self.on_compare_exchange, None
            hook(base, offset, expected, desired)
        observed = self.load(base, offset)
        if observed == expected:
            self.store(base, offset, desired)
        self.events.append(("cas", base, expected, desired, observed))
        return observed

    def resolve(self, slot, offset):
        assert self.depth > 0
        self.events.append(("reload",slot))
        return self.load(slot,offset)

    def lock(self):
        if self.depth == 0 and self.on_lock:
            hook,self.on_lock = self.on_lock,None
            hook()
        self.depth += 1
        self.events.append(("lock",self.depth))

    def unlock(self):
        self.depth -= 1
        assert self.depth >= 0
        self.events.append(("unlock",self.depth))
        if self.depth == 0 and self.on_unlock:
            hook,self.on_unlock = self.on_unlock,None
            hook()

    def object(self, obj=1000, *, node=True, flags=0, tag=4, proven=True):
        self.store(obj,12,flags); self.store(obj,8,tag)
        if node:
            self.nodes[obj] = obj+10000
            self.store(obj+10000,80,0)
        if proven:
            self.proven.add(obj)
        slot = obj+20000
        self.store(slot,0,obj)
        return slot

    def acquire(self, slot):
        return self.ns["pcc_gc_foreign_lease_acquire"](slot)

    def release(self, slot, token):
        return self.ns["pcc_gc_foreign_lease_release"](slot,token)

    def count(self, obj=1000):
        return self.load(self.nodes[obj],80)

    def active(self):
        # Model interleavings are paused here: this includes every physical
        # counter, but does not promise a concurrent linearizable snapshot.
        return self.ns["pcc_gc_foreign_lease_count_quiescent"]()

    def pinned(self, obj=1000):
        return self.ns["pcc_gc_object_is_address_pinned"](obj)


@pytest.mark.parametrize("order", [(0,1),(1,0)])
def test_overlapping_leases_survive_legacy_callback_unpin(order):
    m=Model(); slot=m.object()
    tokens=[m.acquire(slot),m.acquire(slot)]
    assert tokens == [1,1] and m.count() == 2 and m.active() == 2
    m.store(1000,12,64)  # callback container pins its alias
    m.store(1000,12,0)   # callback container unpins it, then collects
    assert m.pinned() == 1
    assert m.release(slot,tokens[order[0]]) == 0
    assert m.count() == 1 and m.pinned() == 1
    assert m.release(slot,tokens[order[1]]) == 0
    assert m.count() == 0 and m.active() == 0 and m.pinned() == 0


def test_acquire_reloads_after_contended_lock_relocation():
    m=Model(); slot=m.object(); m.object(2000)
    m.on_lock=lambda:m.store(slot,0,2000)
    assert m.acquire(slot) == 1
    assert m.count(1000) == 0 and m.count(2000) == 1
    assert m.release(slot,1) == 0


@pytest.mark.parametrize("backend",(0,))
def test_valid_no_node_nonmoving_owner_has_mode_guard(backend):
    m=Model(backend); slot=m.object(node=False,flags=262144)
    assert m.acquire(slot) == 2
    assert m.active() == 1
    assert m.release(slot,2) == 0 and m.active() == 0


@pytest.mark.parametrize("backend",(0,))
@pytest.mark.parametrize("tag",[abi.PY_TYPE_FILE,abi.PY_TYPE_CLASS])
def test_no_node_heap_immortal_nonleaf_has_mode_guard(backend,tag):
    # The malloc'd standard streams and object class root: immortal, outside
    # the object graph. GC3/4 rejected them, so passing sys.stdout as an
    # argument raised "slot-call owned-result lease failed".
    m=Model(backend); slot=m.object(node=False,flags=1|262144,tag=tag)
    assert m.acquire(slot) == 2
    assert m.active() == 1
    assert m.release(slot,2) == 0 and m.active() == 0


# Only the relocating collector has a moving state; a dying object fails
# closed on GC3 as well.
@pytest.mark.parametrize("backend", (0,))
def test_noop_token_never_decrements_a_later_node(backend):
    m=Model(backend); slot=m.object(node=False,flags=1,proven=False)
    assert m.acquire(slot) == 0
    m.object(flags=0); assert m.acquire(slot) == 1
    assert m.release(slot,0) == 0 and m.count() == 1 and m.active() == 1
    assert m.release(slot,1) == 0


@pytest.mark.parametrize("counter",["node","active"])
def test_overflow_is_atomic_and_nonwrapping(counter):
    m=Model(); slot=m.object()
    if counter == "node": m.store(m.nodes[1000],80,2**63-1)
    else: m.store("pcc_gc_foreign_lease_active",0,2**63-1)
    before=dict(m.memory)
    assert m.acquire(slot) == -2
    assert m.memory == before


def test_underflow_and_bad_tokens_do_not_mutate_or_touch_pending_exception():
    m=Model(); slot=m.object(); m.ns["pending_exception"]=object()
    error=m.ns["pending_exception"]; before=dict(m.memory)
    assert m.release(slot,1) == -3
    assert m.release(slot,-1) == -1
    assert m.memory == before and m.ns["pending_exception"] is error


def test_legacy_pin_is_independent_of_count():
    m=Model(); slot=m.object(flags=64)
    assert m.acquire(slot) == 1
    assert m.release(slot,1) == 0
    assert m.pinned() == 1 and m.load(1000,12) == 64


def test_tracked_immortal_requires_count_and_forwarded_shell_resolves_first():
    m=Model(0); slot=m.object(flags=1)
    assert m.acquire(slot) == 1
    assert m.release(slot,1) == 0
    m.object(2000,flags=0)
    m.ns["pcc_gc_resolve_root_slot_unlocked"]=lambda s,o:2000
    assert m.acquire(slot) == 1
    assert m.count(1000) == 0 and m.count(2000) == 1


# This owned-IR callee performs raw address checks that Python string equality
# cannot prove (a stale from-space buffer may still compare equal).


def test_underflow_cannot_consume_another_owners_active_guard():
    m=Model(); first=m.object(); second=m.object(2000)
    assert m.acquire(second) == 1
    before=dict(m.memory)
    assert m.release(first,1) == -3
    assert m.memory == before
    assert m.release(second,1) == 0


def test_no_node_guard_release_never_decrements_a_newly_registered_node():
    m=Model(0); slot=m.object(node=False)
    assert m.acquire(slot) == 2
    m.nodes[1000]=11000; m.store(11000,80,5)
    assert m.release(slot,2) == 0
    assert m.count() == 5 and m.active() == 0


def test_direct_free_and_note_freeing_leave_lease_metadata_untouched():
    m=Model(0); slot=m.object(); m.acquire(slot)
    m.ns.update(_init_config=lambda:4,pcc_gc_pointer_is_managed=lambda p:1,
        _object_graph_lock=m.lock,_object_graph_unlock=m.unlock,
        stack_alloc=lambda n:90000,_free_alone=lambda p:0)
    m.store("pcc_gc_config_initialized",0,1)
    _functions(RUNTIME / "py_gc_backend.py", {
        "pcc_gc_free_object_memory", "pcc_gc_note_object_freeing",
        "_gc0_terminal_free_has_no_metadata",
    }, m.ns)
    m.ns["pcc_gc_note_object_freeing"](1000)
    m.ns["pcc_gc_free_object_memory"](1000)
    assert m.count() == 1 and m.nodes[1000] == 11000
    assert m.load(11000,32) == 0 and m.load(1000,12) == 0


def _atomic_mode_model():
    model = Model(0)
    model.store('pcc_gc_refcount_atomic', 0, 1)
    return model


def test_indexed_lease_count_preserves_a_concurrent_mode_only_lease():
    model = Model(3)
    indexed = model.object()
    leaf = model.object(obj=2000, node=False, flags=262144)

    def enter(base, offset, expected, desired):
        assert (expected, desired) == (0, 1)
        assert model.acquire(leaf) == 2

    model.on_compare_exchange = enter
    assert model.acquire(indexed) == 1
    assert model.active() == 2 and model.count() == 1
    assert model.release(leaf, 2) == 0 and model.active() == 1
    assert model.release(indexed, 1) == 0 and model.active() == 0


def test_atomic_mode_reservation_retries_overflow_without_wrapping():
    model = _atomic_mode_model()
    slot = model.object(node=False, flags=262144)
    model.store('pcc_gc_mode_lease_shards',
                model.ns['_mode_lease_shard_index'](1000) * 128, 2**63 - 2)

    def fill(base, offset, expected, desired):
        model.store(base, offset, 2**63 - 1)

    model.on_compare_exchange = fill
    assert model.acquire(slot) == -2 and model.active() == 2**63 - 1


def test_atomic_nonmoving_path_preserves_unknown_pointer_rejection():
    model = _atomic_mode_model()
    slot = model.object(node=False, flags=262144, proven=False)
    assert model.acquire(slot) == -1 and model.active() == 0


@pytest.mark.parametrize('flags', (1, 524288))
def test_atomic_nonmoving_path_preserves_special_header_validation(flags):
    model = _atomic_mode_model()
    slot = model.object(node=False, flags=flags, proven=False)
    expected = 0 if flags == 1 else -1
    assert model.acquire(slot) == expected and model.active() == 0


def test_uncertain_non_granule_lease_checks_current_index_under_graph_lock():
    model = _atomic_mode_model()
    slot = model.object(node=False, flags=262144, proven=False)

    def contains(value):
        assert model.depth > 0
        return int(value == 1000)

    model.ns['pcc_gc_managed_pointer_index_contains'] = contains
    assert model.acquire(slot) == 2 and model.active() == 1
    assert any(event[0] == 'lock' for event in model.events)
    assert model.release(slot, 2) == 0 and model.active() == 0


@pytest.mark.parametrize("backend", (0,))
def test_a_production_lease_on_a_non_moving_collector_is_a_no_op(backend):
    # The collector is fixed once configured and
    # GC0-3 never move one: the lease takes no mode reservation, graph lock,
    # provenance lookup or count.
    m = Model(backend)
    m.store("pcc_gc_refcount_provenance_probe", 0, 0)
    m.store("pcc_gc_refcount_atomic", 0, int(backend == 0))
    slot = m.object(node=backend != 0, flags=262144)
    before = dict(m.memory)
    assert m.acquire(slot) == 0 and m.events == [] and m.memory == before
    assert m.release(slot, 0) == 0 and m.events == [] and m.active() == 0


@pytest.mark.parametrize("backend", (0,))
@pytest.mark.parametrize("checked", ("probe", "uninitialized"))
def test_checked_runs_validate_the_lease(backend, checked):
    m = Model(backend, initialized=checked != "uninitialized")
    m.store("pcc_gc_refcount_provenance_probe", 0, int(checked == "probe"))
    slot = m.object(node=backend != 0, flags=262144)
    token = m.acquire(slot)
    assert token == (2 if backend == 0 else 1) and m.active() == 1
    assert m.release(slot, token) == 0 and m.active() == 0
