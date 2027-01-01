"""Actual tracking functions must preserve concurrent non-TRACKED updates.

The table lock owns list/index membership, not atomic lifetime flags. These are bounded host interleavings, not native
collector or object-lifetime qualification.
"""

from __future__ import annotations

import pytest

from tests.python.test_gc_mark_color_atomic import (
    DYING, FINALIZED, PINNED, TRACKING, TRACKED, HeaderMemory, _i32, _layout_constants, _load,
)


pytestmark = pytest.mark.xdist_group("gc_tracking_atomic")
UPDATES = ("finalized", "pin", "unpin", "dying", "high_bit")


class TrackingState:
    """Header interleavings with one selected shard and stubbed lock admission.

    Production list/pool transitions and atomic counter operations execute.
    Selecting a shard and acquiring it are explicit model boundaries; native
    shard/collector concurrency belongs to the separate runtime C matrix.
    """

    def __init__(self, initial, update, *, inserted=1, owner=False, present=True,
                 allocation=True, flag_mode=0, young_log=None):
        self.memory = HeaderMemory(initial)
        self.namespace = self.memory.namespace()
        self.layout = _layout_constants()
        self.namespace.update(self.layout)
        self.namespace["c_ptr"] = object
        self.update = update
        self.owner = owner
        self.inserted = inserted
        self.present = present
        self.allocation = allocation
        self.shard_index = 3
        self.node = {
            self.layout["_NODE_OBJECT"]: self.memory.obj,
            self.layout["_NODE_GC_REFS"]: 0,
            self.layout["_NODE_REACHABLE"]: 0,
            self.layout["_NODE_SHARD"]: self.shard_index,
            self.layout["_NODE_PREV"]: None,
            self.layout["_NODE_NEXT"]: None,
        }
        head = self.node if initial & TRACKED else None
        self.shard = {
            self.layout["_SHARD_LOCK"]: 0,
            self.layout["_SHARD_HEAD"]: None if owner else head,
            self.layout["_SHARD_POOL"]: None,
            self.layout["_SHARD_POOL_COUNT"]: 0,
        }
        self.other_shards = {}
        self.globals = {
            "pcc_gc_table_lock_owner_token": {0: 99 if owner else 0},
            "pcc_gc_tracked_node_pool_count": {0: 0},
            "py_gc_head": head if owner else None,
            "py_gc_tracked_count": {0: 1 if initial & TRACKED else 0},
            # This thread's unpublished changes of that count.
            "pcc_tls_tracked_delta": {0: 0},
            # Other threads run. tests/proof/test_lone_tracking.py has the only one.
            "pcc_counts_alone": {0: 0},
            # Generational collection is off in this model (young bit 0).
            "pcc_gc_tracking_young_bit": {0: 0},
            "pcc_gc_tracking_young_view": {0: 0},
            "pcc_gc_full_view_active": {0: 0},
            "py_gc_threshold0": {0: 0},
            "pcc_gc_deferred_node_free_head": None,
            "pcc_gc_tracking_flag_mode": {0: flag_mode},
            "pcc_gc_tracking_materialized": {0: 0},
            # The immutable empty-tuple image object, skipped by address.
            "pcc_empty_tuple_storage": {8: 0, 12: 0},
            # Set once this thread was admitted; NULL asks for its ID.
            "pcc_tls_young_log_chunk": young_log,
        }
        self.events = []
        self.admissions = 0
        self.expected_nontracked = initial & ~TRACKED
        self.namespace.update({
            "ptr_is_null": lambda obj: int(obj is None),
            "ptr_eq": lambda left, right: int(left is right),
            "is_tagged_int": lambda obj: 0,
            "null": lambda: None,
            "pcc_threads_enabled": lambda: 1,
            "pcc_current_thread_id": self.admit,
            "atomic_load_i64": self.load_owner,
            "atomic_load_i32": self.load32,
            "atomic_cas_i32": self.cas32,
            "atomic_rmw_i32": self.rmw32,
            "pcc_current_native_thread_token": lambda: 99,
            "ptr_diff": lambda ptr, base: ptr,
            "_tracked_shard_address": self.shard_address,
            "_tracked_shard_index": self.select_shard,
            "_tracked_shard_lock": self.lock_shard,
            "_tracked_shard_unlock": self.unlock_shard,
            "global_addr": lambda name: self.globals[name],
            "global_load_ptr": lambda name: self.globals[name],
            "global_store_ptr": lambda name, value: self.globals.__setitem__(name, value),
            "load_i32": lambda obj, offset: obj[offset],
            "load_ptr": lambda obj, offset: obj[offset],
            "store_i32": lambda obj, offset, value: obj.__setitem__(offset, _i32(value)),
            "store_i64": lambda obj, offset, value: obj.__setitem__(offset, value),
            "store_ptr": lambda obj, offset, value: obj.__setitem__(offset, value),
            "malloc": self.allocate,
            "free": lambda node: self.events.append("free"),
            "py_gc_index_insert": self.insert,
            "py_gc_index_remove": self.remove,
        })
        for name in ("_tracked_table_owned_by_current", "_flag_only_tracking", "_track_flags_if_mortal",
                     "_track_shared", "_untrack_shared", "_tracked_growth", "_tracked_count_note", "_tracked_node_pool_take",
                     "_tracked_node_recycle", "pcc_gc_default_unlink_tracked_node",
                     "py_gc_track", "py_gc_untrack"):
            _load(TRACKING, name, self.namespace)

    def admit(self):
        self.admissions += 1
        return 99

    def head(self):
        return (self.globals["py_gc_head"] if self.owner
                else self.shard[self.layout["_SHARD_HEAD"]])

    def pool(self):
        # Free nodes stay in their shard's pool, also under the table owner.
        return self.shard[self.layout["_SHARD_POOL"]]

    def shard_address(self, index):
        if index != self.shard_index:
            # Only the table owner, which holds every shard lock, looks at
            # other shards' pools for a free node; here they are empty.
            assert self.owner
            return self.other_shards.setdefault(index, {
                self.layout["_SHARD_POOL"]: None,
                self.layout["_SHARD_POOL_COUNT"]: 0,
            })
        return self.shard

    def select_shard(self, obj):
        assert obj is self.memory.obj
        return self.shard_index

    def lock_shard(self, index):
        assert index == self.shard_index
        self.events.append("lock")

    def unlock_shard(self, index):
        assert index == self.shard_index
        self.events.append("unlock")

    def load_owner(self, slot, offset, order):
        assert slot is self.globals["pcc_gc_table_lock_owner_token"]
        assert (offset, order) == (0, "acquire")
        return slot[0]

    def counter(self, slot, offset):
        assert offset == 0
        assert any(slot is self.globals[name] for name in (
            "pcc_gc_tracked_node_pool_count", "py_gc_tracked_count",
            "pcc_gc_tracking_flag_mode", "pcc_gc_tracking_materialized",
            "pcc_gc_full_view_active", "pcc_gc_tracking_young_bit",
            "py_gc_threshold0",
        ))
        return slot[offset]

    def load32(self, obj, offset, order):
        if obj is self.memory.obj:
            return self.memory.load(obj, offset, order)
        assert order == "acquire"
        if obj is self.node:
            # Another thread's collection may set phase bits of a linked node.
            assert offset == self.layout["_NODE_REACHABLE"]
            return obj[offset]
        return self.counter(obj, offset)

    def cas32(self, obj, offset, expected, desired, order, fail_order):
        if obj is self.memory.obj:
            return self.memory.cas(obj, offset, expected, desired, order, fail_order)
        assert (order, fail_order) == ("acq_rel", "acquire")
        old = self.counter(obj, offset)
        if old == _i32(expected):
            obj[offset] = _i32(desired)
        return old

    def rmw32(self, operation, obj, offset, value, order):
        if obj is self.memory.obj:
            return self.memory.rmw(operation, obj, offset, value, order)
        assert order == "acq_rel" and operation in ("add", "sub")
        old = self.counter(obj, offset)
        obj[offset] = _i32(old + value if operation == "add" else old - value)
        return old

    def allocate(self, size):
        assert size == 40
        self.events.append("allocate")
        return self.node if self.allocation else None

    def interfere(self):
        # Both index callbacks occur after the header snapshot but before
        # membership publication. A lifetime flag writer need not take this lock.
        assert self.owner or self.events[0] == "lock"
        obj = self.memory.obj
        if self.update == "finalized":
            self.memory.update(("or", FINALIZED))
        elif self.update == "pin":
            self.memory.update(("or", PINNED))
        elif self.update == "unpin":
            self.memory.update(("and", ~PINNED))
        elif self.update == "dying":
            self.memory.update(("or", DYING))
        elif self.update == "high_bit":
            self.memory.update(("or", 0x80000000))
        else:
            raise AssertionError(self.update)
        self.expected_nontracked = obj[12] & ~TRACKED
        self.events.append("interference")

    def insert(self, obj, node):
        assert obj is self.memory.obj and node is self.node
        self.events.append("insert")
        self.interfere()
        return self.inserted

    def remove(self, obj):
        assert obj is self.memory.obj
        self.events.append("remove")
        self.interfere()
        return self.node if self.present else None

    def check_locks(self):
        assert self.events.count("lock") == (0 if self.owner else 1)
        assert self.events.count("unlock") == (0 if self.owner else 1)
        if not self.owner:
            assert self.events[0] == "lock" and self.events[-1] == "unlock"


@pytest.mark.parametrize("allocation", [True, False])
@pytest.mark.parametrize("owner", [True, False])
def test_empty_pool_avoids_shard_reads_only_for_the_table_owner(owner, allocation):
    state = TrackingState(0, "pin", owner=owner, allocation=allocation)
    seen = []

    def shard(index):
        seen.append(index)
        return state.shard_address(index)

    state.namespace["_tracked_shard_address"] = shard
    taken = state.namespace["_tracked_node_pool_take"](state.shard_index, int(owner))
    assert taken is (state.node if allocation else None)
    assert state.events == ["allocate"]
    assert seen == ([] if owner else [state.shard_index])
    assert state.globals["pcc_gc_tracked_node_pool_count"][0] == 0


def test_merged_pool_finds_the_last_donor_before_allocating_again():
    state = TrackingState(0, "pin", owner=True)
    donor = (state.shard_index - 1) % state.layout["_SHARD_COUNT"]
    state.node[state.layout["_NODE_SHARD"]] = donor
    state.namespace["_tracked_node_recycle"](state.node)
    take = state.namespace["_tracked_node_pool_take"]
    assert state.globals["pcc_gc_tracked_node_pool_count"][0] == 1
    assert take(state.shard_index, 1) is state.node
    assert not state.events
    assert state.globals["pcc_gc_tracked_node_pool_count"][0] == 0
    assert state.shard_address(donor)[state.layout["_SHARD_POOL"]] is None
    state.allocation = False
    state.namespace["_tracked_shard_address"] = lambda index: pytest.fail("empty shard read")
    assert take(state.shard_index, 1) is None
    assert state.events == ["allocate"]


@pytest.mark.parametrize("update", UPDATES)
@pytest.mark.parametrize("inserted", [1, 0])
@pytest.mark.parametrize("owner", [False, True])
def test_track_only_sets_membership_bit(update, inserted, owner):
    initial = 0 if update == "pin" else PINNED
    state = TrackingState(initial, update, inserted=inserted, owner=owner)
    state.namespace["py_gc_track"](state.memory.obj)
    assert state.memory.obj[12] == _i32(state.expected_nontracked | TRACKED)
    assert state.memory.writes[-1] == "or"
    assert _tracked_count(state) == (1 if inserted > 0 else 0)
    if inserted > 0:
        assert state.head() is state.node
        assert state.node[0] is state.memory.obj
    else:
        assert state.pool() is state.node
        assert state.globals["pcc_gc_tracked_node_pool_count"][0] == 1
    state.check_locks()




def _tracked_count(state) -> int:
    """The exact tracked count: the published word plus this thread's
    pending flag-mode changes (pcc_gc_tracked_count_flush adds them)."""
    return (state.globals["py_gc_tracked_count"][0]
            + state.globals["pcc_tls_tracked_delta"][0])

@pytest.mark.parametrize("update", UPDATES)
def test_flag_mode_track_is_one_header_bit_counted_once(update):
    # GC0 tracking keeps no nodes between collections: no lock, pool, index
    # or list operation, and a second track neither re-counts nor re-flags.
    initial = 0 if update == "pin" else PINNED
    state = TrackingState(initial, update, flag_mode=1)
    state.namespace["py_gc_track"](state.memory.obj)
    assert state.memory.obj[12] == _i32(state.expected_nontracked | TRACKED)
    assert _tracked_count(state) == 1
    state.namespace["py_gc_track"](state.memory.obj)
    assert _tracked_count(state) == 1
    assert state.events == []
    assert state.head() is None and state.pool() is None


def test_a_thread_with_a_young_log_does_not_ask_for_its_id_again():
    """Its log says it was admitted; only a newcomer has to be."""
    for young_log, expected in (("chunk", 0), (None, 1)):
        state = TrackingState(0, "finalized", flag_mode=1, young_log=young_log)
        state.namespace["py_gc_track"](state.memory.obj)
        assert state.admissions == expected
        state.namespace["py_gc_untrack"](state.memory.obj)
        assert state.admissions == 2 * expected
        assert _tracked_count(state) == 0


@pytest.mark.parametrize("update", UPDATES)
def test_flag_mode_untrack_clears_the_bit_counted_once(update):
    initial = (0 if update == "pin" else PINNED) | TRACKED
    state = TrackingState(initial, update, flag_mode=1)
    state.namespace["py_gc_untrack"](state.memory.obj)
    assert state.memory.obj[12] == _i32(state.expected_nontracked)
    assert _tracked_count(state) == 0
    state.namespace["py_gc_untrack"](state.memory.obj)
    assert _tracked_count(state) == 0
    assert state.events == []


@pytest.mark.parametrize("update", UPDATES)
@pytest.mark.parametrize("present", [False, True])
@pytest.mark.parametrize("owner", [False, True])
def test_untrack_only_clears_membership_bit(update, present, owner):
    initial = (0 if update == "pin" else PINNED) | TRACKED
    state = TrackingState(initial, update,
                          present=present, owner=owner)
    state.namespace["py_gc_untrack"](state.memory.obj)
    assert state.memory.obj[12] == _i32(state.expected_nontracked)
    assert state.memory.writes[-1] == "and"
    assert _tracked_count(state) == (0 if present else 1)
    if present:
        assert state.head() is None
        if owner:
            assert state.globals["pcc_gc_deferred_node_free_head"] is state.node
            assert state.globals["pcc_gc_tracked_node_pool_count"][0] == 0
        else:
            assert state.pool() is state.node
            assert state.globals["pcc_gc_tracked_node_pool_count"][0] == 1
    state.check_locks()


@pytest.mark.parametrize("name,initial", [
    ("py_gc_track", FINALIZED | TRACKED),
    ("py_gc_untrack", FINALIZED),
])
def test_tracking_early_returns_do_not_mutate_header(name, initial):
    state = TrackingState(initial, "finalized")
    state.namespace[name](state.memory.obj)
    assert state.memory.obj[12] == initial
    assert not state.memory.writes
    assert state.events == ["lock", "unlock"]


@pytest.mark.parametrize("allocation", [False, True])
def test_failed_tracking_does_not_publish_membership(allocation):
    state = TrackingState(FINALIZED | PINNED, "finalized", inserted=-1, allocation=allocation)
    state.namespace["py_gc_track"](state.memory.obj)
    assert state.memory.obj[12] == _i32(state.expected_nontracked)
    assert "or" not in state.memory.writes and "and" not in state.memory.writes
    assert _tracked_count(state) == 0
    assert state.head() is None
    state.check_locks()


@pytest.mark.parametrize("flag_mode", [0, 1])
def test_immortal_registration_is_rejected_without_credit(flag_mode):
    state = TrackingState(1 | FINALIZED, "pin", flag_mode=flag_mode)
    state.namespace["py_gc_track"](state.memory.obj)
    assert state.memory.obj[12] == (1 | FINALIZED)
    assert _tracked_count(state) == 0 and state.head() is None
    assert not state.memory.writes
    if flag_mode:
        assert state.events == []
    else:
        state.check_locks()


def test_flag_mode_tracks_only_after_successful_conditional_cas():
    state = TrackingState(FINALIZED, "pin", flag_mode=1)
    # Simulate the independent immortalizer winning between the flag load
    # and compare exchange. No new count or log credit belongs to this call.
    state.memory.interference = [("or", 1)]
    state.namespace["py_gc_track"](state.memory.obj)
    assert state.memory.obj[12] == (1 | FINALIZED)
    assert _tracked_count(state) == 0 and not state.memory.writes
    assert len(state.memory.cas_calls) == 1


def test_flag_mode_retry_preserves_unrelated_concurrent_bits():
    state = TrackingState(FINALIZED, "pin", flag_mode=1)
    state.memory.interference = [("or", PINNED)]
    state.namespace["py_gc_track"](state.memory.obj)
    assert state.memory.obj[12] == (FINALIZED | PINNED | TRACKED)
    assert _tracked_count(state) == 1 and state.memory.writes == ["cas"]
    assert len(state.memory.cas_calls) == 2
