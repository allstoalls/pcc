"""Production root-copy body ordering, not a native fixed-frame proof.

HandoffModel supplies deterministic graph/lease/store-plan doubles; the shared
loader supplies the real public, locked and nonmoving-publisher bodies. Allocation events are host calls, not native stack reservations. The
whole-module optimized-IR regression in test_root_copy_lease_destination.py
separately checks frame separation. Neither test is a native stale-stack or
concurrent stop-the-world witness, and neither replaces that acceptance gate.
"""

import pytest

from test_foreign_address_leases import RUNTIME
from test_runtime_entry_handoff import HandoffModel
from tests.python.runtime_body_model import load_functions


ENTRIES = ("owned", "borrowed", "local-owned", "local-borrowed")
LOCKED_HELPERS = (
    "_gc_root_copy_lease_locked",
    "_gc_root_copy_borrowed_lease_locked",
    "_gc_root_copy_local_locked",
)


class ScratchLifetimeModel(HandoffModel):
    def __init__(self, backend=3):
        self.allocations = []
        self.initialized = set()
        self.helper_stack = []
        self.no_park_depth = 0
        super().__init__(backend)
        self.ns.update(
            _gc_backend_fast=self.backend,
            pcc_thread_no_park_enter=self.no_park_enter,
            pcc_thread_no_park_exit=self.no_park_exit,
            pcc_gc_note_store=self.note_store,
            # The root publisher counts its store inline.
            pcc_gc_metric_shard=lambda: 256,
            atomic_rmw_i64=self.count_store,
        )
        # Explicit names always load the production body, even if the base
        # model already loaded it transitively. No copied AST/body executor.
        load_functions(RUNTIME / "py_obj.py", {
            "pcc_gc_root_copy_lease", "pcc_gc_root_copy_borrowed_lease",
            "pcc_gc_root_copy_local", "pcc_gc_root_copy_owned_prepare_locked",
            *LOCKED_HELPERS,
        }, self.ns)
        for name in LOCKED_HELPERS:
            body = self.ns[name]

            def observed(*args, _name=name, _body=body):
                assert self.depth == 1
                self.events.append(("helper_entry", _name, self.depth))
                self.helper_stack.append(_name)
                try:
                    return _body(*args)
                finally:
                    self.helper_stack.pop()

            self.ns[name] = observed

    def backend(self):
        backend = self.load("pcc_gc_backend_selected")
        self.events.append(("backend", backend, self.depth))
        return backend

    def allocate(self, size):
        # This proves only dynamic source order. The optimized-IR test is
        # required because a branch-local alloca also occupies a fixed frame.
        assert self.depth == 1 and self.helper_stack
        address = super().allocate(size)
        self.allocations.append((address, size, self.helper_stack[-1]))
        self.events.append(("allocate", address, size, self.depth))
        return address

    def plan_init(self, plan, backend):
        assert self.depth == 1
        assert any(address == plan for address, _, _ in self.allocations)
        self.initialized.add(plan)
        self.events.append(("plan_init", plan, backend, self.depth))
        return super().plan_init(plan, backend)

    def plan_commit(self, plan, destination, value):
        assert plan in self.initialized
        self.events.append(("plan_commit", plan, destination, value))
        return super().plan_commit(plan, destination, value)

    def lock(self):
        if self.depth == 0:
            self.events.append(("graph_wait",))
        return super().lock()

    def unlock(self):
        if self.depth == 1:
            assert self.initialized == {address for address, _, _ in self.allocations}
        return super().unlock()

    def no_park_enter(self):
        self.no_park_depth += 1
        self.events.append(("no_park_enter", self.no_park_depth))

    def no_park_exit(self):
        self.no_park_depth -= 1
        assert self.no_park_depth >= 0
        self.events.append(("no_park_exit", self.no_park_depth))

    def note_store(self):
        assert self.no_park_depth == 2
        self.events.append(("note_store", self.no_park_depth))

    def count_store(self, op, base, offset, value, order):
        assert (op, base, offset, value, order) == (
            "add", "pcc_gc_metric_shards", 256 + 16, 1, "relaxed")
        self.events.append(("note_store", self.no_park_depth))

    def invoke(self, entry, destination, source):
        if entry == "owned":
            return self.copy(destination, source)
        if entry == "borrowed":
            return self.copy_borrowed(destination, source)
        return self.ns["pcc_gc_root_copy_local"](
            destination, source, int(entry == "local-borrowed"),
        )

    def assert_plan_lifetime(self, entry):
        expected = [128, 128] if entry == "borrowed" else [128]
        assert [size for _, size, _ in self.allocations] == expected
        wait = self.events.index(("graph_wait",))
        lock = self.events.index(("lock", 1))
        unlock = self.events.index(("unlock", 0))
        entries = [index for index, event in enumerate(self.events)
                   if event[0] == "helper_entry"]
        assert len(entries) == 1 and wait < lock < entries[0] < unlock
        for index, event in enumerate(self.events):
            if event[0] in ("allocate", "plan_init"):
                assert entries[0] < index < unlock
            elif event[0] == "finish":
                assert index > unlock
        assert self.depth == 0


@pytest.mark.parametrize("source_borrowed", (-1, 2))
def test_invalid_local_borrowed_flag_never_enters_a_plan_frame(source_borrowed):
    model = ScratchLifetimeModel()
    source, destination = model.object(), model.empty()
    assert model.ns["pcc_gc_root_copy_local"](destination, source, source_borrowed) == -1
    assert not model.events and not model.allocations


@pytest.mark.parametrize("entry", ENTRIES)
@pytest.mark.parametrize("value", (0, 7))
@pytest.mark.parametrize("nonempty", (False, True))
def test_gc0_immediate_fast_paths_never_enter_a_plan_frame(entry, value, nonempty):
    model = ScratchLifetimeModel(0)
    model.store("pcc_gc_refcount_fast", 0, 1)
    source, destination = model.empty(90008), model.empty()
    model.store(source, 0, value)
    model.store(destination, 0, 9 if nonempty else 0)
    pending = model.pending_exception
    assert model.invoke(entry, destination, source) == (-4 if nonempty else 0)
    assert not model.events and not model.allocations
    assert model.load(source) == value
    assert model.load(destination) == (9 if nonempty else value)
    assert model.pending_exception is pending
