"""Guarded release identity reuse, with actual resolver and published lookup.

Contract: docs/project-intent.md, shared GC roots and ordinary object lifetime.
The deterministic memory/lock model is not native concurrency qualification.
"""
from __future__ import annotations

import ast

import pytest

from tests.python.test_foreign_address_leases import Model, RUNTIME, _functions


CENTRAL = "pcc_gc_foreign_lease_active"
PUBLISHED = "pcc_py_gc_object_published"
FORWARDED = 2048
DYING = 524288
MASK64 = (1 << 64) - 1

# Exact release preimage at 376331386213e548e63a2d2298cd31d27cfea3fb.
# Keep this private oracle independent of the production guard under test.
_REFERENCE_RELEASE = r'''
def pcc_gc_foreign_lease_release(slot, acquired: i64) -> i64:
    # A no-op token must never decrement a counted node registered later.
    if acquired == 0:
        return 0
    if ptr_is_null(slot) != 0 or (acquired != 1 and acquired != 2):
        return -1
    # A mode-only token has no object-index entry. Its owning slot preserves
    # the leased object's stable address; root moves and cross-thread release
    # keep those pointer bits. No header or current-thread state is inspected.
    if acquired == 2:
        value = load_ptr(slot, 0)
        if ptr_is_null(value) != 0 or is_tagged_int(value) != 0:
            return -1
        return _mode_lease_release_shard(_mode_lease_shard_index(value))
    pcc_py_gc_minor_graph_lock()
    status: i64 = -3
    active: i64 = atomic_load_i64(global_addr("pcc_gc_foreign_lease_active"), 0, "acquire")
    if active > 0:
        obj = pcc_gc_resolve_root_slot_unlocked(slot, 0)
        node = pcc_gc_object_index_find(obj)
        if ptr_is_null(node) == 0 and load_i64(node, 32) == 0:
            count: i64 = load_i64(node, 80)
            if count > 0:
                counter = global_addr("pcc_gc_foreign_lease_active")
                while active > 0:
                    observed: i64 = atomic_cas_i64(
                        counter, 0, active, active - 1, "acq_rel", "acquire"
                    )
                    if observed == active:
                        store_i64(node, 80, count - 1)
                        status = 0
                        break
                    active = observed
    pcc_py_gc_minor_graph_unlock()
    return status
'''


class ReleaseModel(Model):
    """Model primitives only; resolver, known predicate and lookup are real."""

    def __init__(self, backend=4, *, reference=False, initialized=True,
                 probe=0, logging=0):
        self.audit = []
        self.unreadable_headers = set()
        self.forwarding = {}
        self.on_incref = None
        self.on_decref = None
        super().__init__(backend, initialized=initialized)
        self.store("pcc_gc_refcount_provenance_probe", 0, probe)
        self.store("pcc_diagnostics_runtime_log_fast_state", 0, logging)
        self.pending = object()
        self.ns.update(
            pending_exception=self.pending,
            ptr_diff=lambda left, right: left - right,
            int_to_ptr=lambda value: value,
            logical_shift_right_i64=lambda value, shift: (value & MASK64) >> shift,
            wrapping_mul_i64=lambda left, right: ((left * right + (1 << 63)) & MASK64) - (1 << 63),
            atomic_load_i64=self.atomic_load,
            atomic_fence=lambda order: self.audit.append(("fence", order)),
            pcc_platform_abort=lambda: (_ for _ in ()).throw(RuntimeError("abort")),
            atomic_rmw_i32=self.atomic_and,
            pcc_gc_forwarding_index_find=self.find_forwarding,
            py_incref=lambda value: self.refcount("incref", value),
            py_decref=lambda value: self.refcount("decref", value),
        )
        _functions(RUNTIME / "freestanding_gc_index_table.py", {
            "pcc_gc_index_py_hash_ptr", "pcc_gc_index_py_find_slot",
            "pcc_gc_index_py_find_published", "pcc_gc_object_index_find",
            "pcc_gc_object_index_find_unpublished",
        }, self.ns)
        self.raw_find = self.ns["pcc_gc_object_index_find"]
        self.ns["pcc_gc_object_index_find"] = self.find
        _functions(RUNTIME / "freestanding_gc_root_operations.py", {
            "pcc_gc_object_is_known_no_lock", "_resolve_root_slot_mode",
            "pcc_gc_resolve_root_slot_unlocked",
        }, self.ns)
        self.raw_resolve = self.ns["pcc_gc_resolve_root_slot_unlocked"]
        self.ns["pcc_gc_resolve_root_slot_unlocked"] = self.resolve_real
        if reference:
            tree = ast.parse(_REFERENCE_RELEASE)
            tree.body[0].name = "_original_release"
            exec(compile(tree, "<original foreign lease release>", "exec"), self.ns)
            self.ns["pcc_gc_foreign_lease_release"] = self.ns["_original_release"]
        self.publish()

    def load(self, base, offset=0):
        assert not (offset == 12 and base in self.unreadable_headers), (
            "dereferenced unknown/retired object header", base)
        self.audit.append(("read", base, offset, self.depth))
        return super().load(base, offset)

    def store(self, base, offset, value):
        self.audit.append(("write", base, offset, value))
        super().store(base, offset, value)

    def atomic_load(self, base, offset, order):
        self.audit.append(("atomic_load", base, offset, order))
        return self.load(base, offset)

    def atomic_and(self, operation, base, offset, value, order):
        # Stale forwarding repair changes only its bit in the current word.
        # Keep the existing guarded accesses; this does not model CPU ordering.
        assert operation == "and" and order == "relaxed"
        old = self.load(base, offset)
        self.store(base, offset, (old & value) & 0xffffffff)
        return old

    def compare_exchange(self, base, offset, expected, desired, success, failure):
        self.audit.append(("cas_order", base, expected, desired, success, failure))
        return super().compare_exchange(base, offset, expected, desired, success, failure)

    def find(self, value):
        self.audit.append(("find", value, self.depth))
        return self.raw_find(value)

    def find_forwarding(self, value):
        self.audit.append(("forward", value, self.depth))
        return self.forwarding.get(value, 0)

    def resolve_real(self, slot, offset):
        assert self.depth > 0
        self.audit.append(("resolve", slot, offset, self.depth))
        return self.raw_resolve(slot, offset)

    def refcount(self, kind, value):
        assert self.depth > 0
        self.audit.append((kind, value))
        hook = self.on_incref if kind == "incref" else self.on_decref
        if hook is not None:
            hook(value)

    def publish(self):
        # Build a tiny valid exact table, retaining old nodes in model memory.
        slots, record, capacity = 80000, 81000, 16
        for index in range(capacity):
            self.store(slots, index * 16, 0)
            self.store(slots, index * 16 + 8, 0)
        for value, node in self.nodes.items():
            index = self.ns["pcc_gc_index_py_hash_ptr"](value) & (capacity - 1)
            while self.load(slots, index * 16):
                index = (index + 1) & (capacity - 1)
            self.store(slots, index * 16, value)
            self.store(slots, index * 16 + 8, node)
        self.store(record, 0, slots)
        self.store(record, 8, capacity)
        # These synchronous model updates represent completed serialized
        # writers. Keep the authoritative table even if the optional record
        # is subsequently suppressed to model publication-record OOM.
        self.store("pcc_py_gc_object_slots", 0, slots)
        self.store("pcc_py_gc_object_cap", 0, capacity)
        sequence = "pcc_gc_object_index_generation"
        self.store(sequence, 0, self.load(sequence) + 2)
        self.store(PUBLISHED, 0, record)

    def object(self, obj=1000, **kwargs):
        slot = super().object(obj, **kwargs)
        self.publish()
        return slot

    def edge(self, source, target):
        record = 60000 + source
        self.forwarding[source] = record
        self.store(record, 8, target)
        self.store("pcc_gc_forwarding_population", 0, len(self.forwarding))


def _effects(model):
    return [event for event in model.audit if event[0] in
            {"write", "incref", "decref", "cas_order"}]


def _paired_release(setup, *, backend=4, initialized=True, probe=0, logging=0):
    results = []
    for reference in (True, False):
        model = ReleaseModel(backend, reference=reference, initialized=initialized,
                             probe=probe, logging=logging)
        slot, token = setup(model)
        model.audit.clear()
        model.events.clear()
        status = model.release(slot, token)
        assert model.ns["pending_exception"] is model.pending
        assert model.depth == 0
        results.append((model, status))
    (original, old_status), (current, status) = results
    assert status == old_status
    assert current.memory == original.memory
    assert current.nodes == original.nodes
    assert current.forwarding == original.forwarding
    assert current.events == original.events
    assert _effects(current) == _effects(original)
    return original, current, status


def _calls(model, kind):
    return [event for event in model.audit if event[0] == kind]


@pytest.mark.parametrize("backend", (0,))
def test_a_nonmoving_collector_leases_no_address(backend):
    # Collectors 0-3 never move an object: acquire answers the no-op token
    # before it reads the slot, and releasing that token changes nothing.
    model = ReleaseModel(backend)
    slot = model.object()
    model.audit.clear()
    assert model.acquire(slot) == 0
    assert not _calls(model, "find") and not _calls(model, "resolve")
    assert not any(event[1] in {21000, 1000, 11000} for event in _calls(model, "read"))
    assert model.release(slot, 0) == 0
    assert model.count() == 0 and model.active() == 0
    assert not _calls(model, "write")


@pytest.mark.parametrize("kind", ("null", "tagged", "unknown", "missing_node", "unindexed_publication_oom", "freeing", "zero_node"))
def test_failed_identity_guard_does_not_read_unknown_header_or_consume_guard(kind):
    def setup(model):
        slot = model.object()
        model.store(11000, 80, 1)
        model.store(CENTRAL, 0, 1)
        if kind in {"null", "tagged", "unknown"}:
            value = {"null": 0, "tagged": 7, "unknown": 4000}[kind]
            model.store(slot, 0, value)
            model.unreadable_headers.add(value)
        elif kind == "missing_node":
            del model.nodes[1000]
            model.publish()
            model.unreadable_headers.add(1000)
        elif kind == "unindexed_publication_oom":
            # Stale node storage is not authoritative membership. Even
            # without a publication record, the exact table must miss it.
            del model.nodes[1000]
            model.publish()
            model.store(PUBLISHED, 0, 0)
            model.unreadable_headers.add(1000)
        elif kind == "freeing":
            model.store(11000, 32, 1)
            model.unreadable_headers.add(1000)
        else:
            # A published key with a null node value is a miss, not identity.
            model.nodes[1000] = 0
            model.publish()
            model.unreadable_headers.add(1000)
        return slot, 1
    _, current, status = _paired_release(setup)
    assert status == -3 and current.active() == 1
    assert current.load(11000, 80) == 1 and not _calls(current, "cas_order")
    assert len(_calls(current, "resolve")) == 1
    before_resolve = current.audit[:next(i for i, event in enumerate(current.audit)
                                        if event[0] == "resolve")]
    assert [event for event in before_resolve
            if event[0] == "read" and event[1] == 21000] == [("read", 21000, 0, 1)]
    assert not any(event[0] == "read" and event[2] == 12 for event in before_resolve)


@pytest.mark.parametrize("central", (0, -1, -7))
def test_inactive_central_never_loads_slot_or_node(central):
    def setup(model):
        slot = model.object()
        model.store(11000, 80, 1)
        model.store(CENTRAL, 0, central)
        return slot, 1
    _, current, status = _paired_release(setup)
    assert status == -3 and not _calls(current, "find") and not _calls(current, "resolve")
    assert not any(event[1] in {21000, 1000, 11000} for event in _calls(current, "read"))
    assert not _calls(current, "write")


@pytest.mark.parametrize("token,slot_value,expected", (
    (0, 0, 0), (0, 21000, 0), (1, 0, -1), (2, 0, -1),
    (-1, 21000, -1), (3, 21000, -1), (2, 21000, -3),
))
def test_token_dispatch_keeps_noop_null_and_invalid_paths(token, slot_value, expected):
    def setup(model):
        model.object()
        model.store(11000, 80, 2)
        model.store(CENTRAL, 0, 2)
        return slot_value, token
    _, current, status = _paired_release(setup)
    assert status == expected
    assert not _calls(current, "find") and not _calls(current, "resolve")
    assert not any(event[0] == "lock" for event in current.events)
    assert current.count() == 2 and current.load(CENTRAL) == 2


@pytest.mark.parametrize("value", (0, 7, 4000))
def test_mode_token_uses_only_address_shard_and_never_header(value):
    def setup(model):
        slot = model.object()
        model.store(slot, 0, value)
        model.unreadable_headers.add(value)
        return slot, 2
    _, current, status = _paired_release(setup)
    assert status == (-1 if value in {0, 7} else -3)
    assert not _calls(current, "find") and not _calls(current, "resolve")


def test_release_guard_ast_preserves_common_tail_and_short_circuit_dominance():
    source = (RUNTIME / "freestanding_gc_root_operations.py").read_text()
    actual = next(node for node in ast.parse(source).body
                  if isinstance(node, ast.FunctionDef)
                  and node.name == "pcc_gc_foreign_lease_release")
    reference = ast.parse(_REFERENCE_RELEASE).body[0]
    active = next(node for node in actual.body if isinstance(node, ast.If)
                  and ast.unparse(node.test) == "active > 0")
    old_active = next(node for node in reference.body if isinstance(node, ast.If)
                      and ast.unparse(node.test) == "active > 0")
    assert ast.unparse(active.body[0]) == "node = pcc_gc_object_index_find(load_ptr(slot, 0))"
    guard = active.body[1]
    expected = ast.parse('''if (ptr_is_null(node) != 0
        or load_i64(node, 32) != 0
        or (load_i32(load_ptr(slot, 0), PYOBJECTHEADER_FLAGS_OFFSET) & (2048 | 524288)) != 0):
    obj = pcc_gc_resolve_root_slot_unlocked(slot, 0)
    node = pcc_gc_object_index_find(obj)
''').body[0]
    assert ast.dump(guard) == ast.dump(expected)
    # Removing exactly the guarded replacement must reconstruct the entire
    # preimage, including token paths, graph entry, CAS loop and unlock poll.
    active.body = old_active.body[:2] + active.body[2:]
    actual.decorator_list = []
    assert ast.dump(actual) == ast.dump(reference)


@pytest.mark.parametrize("backend", (0,))
def test_mode_token_keeps_shard_balance_after_node_registration(backend):
    def setup(model):
        slot = model.object(node=False, flags=262144)
        assert model.acquire(slot) == 2
        model.nodes[1000] = 11000
        model.store(11000, 80, 5)
        model.publish()
        return slot, 2
    _, current, status = _paired_release(setup, backend=backend, probe=1)
    assert status == 0 and current.active() == 0 and current.count() == 5
    assert not _calls(current, "find") and not _calls(current, "resolve")
    assert not any(event[0] == "lock" for event in current.events)


@pytest.mark.parametrize("backend", (0,))
def test_configured_nonmoving_acquire_remains_noop(backend):
    def setup(model):
        slot = model.object()
        assert model.acquire(slot) == 0
        model.store(11000, 80, 5)
        model.store(CENTRAL, 0, 5)
        return slot, 0
    _, current, status = _paired_release(setup, backend=backend)
    assert status == 0 and current.count() == 5 and current.active() == 5
    assert not _calls(current, "find") and not _calls(current, "resolve")
    assert not _calls(current, "write")


def test_duplicate_list_metadata_keeps_exact_published_node_authoritative():
    def setup(model):
        slot = model.object()
        model.store(11000, 80, 3)
        # A duplicate object-list record does not change the existing exact
        # index semantics: only the indexed node is inspected/decremented.
        model.nodes[1000] = 42000
        model.store(42000, 80, 1)
        model.store(11000, 0, 42000)
        model.store(CENTRAL, 0, 1)
        model.publish()
        return slot, 1
    _, current, status = _paired_release(setup)
    assert status == 0 and current.load(11000, 80) == 3
    assert current.load(42000, 80) == 0 and current.active() == 0
