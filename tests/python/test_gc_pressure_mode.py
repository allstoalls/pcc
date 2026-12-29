"""Build-selected pressure preserves Python gc control and collection guards."""

import ast
import copy
import hashlib
from pathlib import Path

import pytest

from pcc.frontends.python import owned_runtime_build as owned
from pcc.frontends.python import runtime_gc_pressure as transform
from pcc.tools import runtime_archive_provenance as provenance


ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / 'pcc/runtime/py'


def bodies(text, names, namespace):
    nodes = [n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name in names]
    assert {n.name for n in nodes} == set(names)
    for node in nodes:
        node.decorator_list = []
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<production pressure bodies>', 'exec'), namespace)


class Pressure:
    def __init__(self, every=3):
        self.cells = {
            'pcc_gc_config_initialized': 1, 'pcc_gc_backend_frozen': 1,
            'py_gc_enabled': 1, 'py_gc_threshold0': 2000,
        }
        self.safe = 1
        self.sweep = 0
        self.calls = 0
        self.complete = True
        self.during = None
        self.ns = dict(
            i64=int, _PRESSURE_EVERY=every, _PRESSURE_LIMIT=(1 << 63) - 1,
            global_addr=lambda name: name,
            load_i32=lambda name, offset: self.cells.get(name, 0),
            load_i64=lambda name, offset: self.cells.get(name, 0),
            store_i32=lambda name, offset, value: self.cells.__setitem__(name, value),
            atomic_load_i32=lambda name, offset, order: self.cells.get(name, 0),
            atomic_load_i64=lambda name, offset, order: self.cells.get(name, 0),
            atomic_store_i32=lambda name, offset, value, order: self.cells.__setitem__(name, value),
            atomic_store_i64=lambda name, offset, value, order: self.cells.__setitem__(name, value),
            atomic_cas_i32=self.cas, atomic_rmw_i64=self.rmw,
            unsigned_rem_i64=lambda value, divisor: value % divisor,
            pcc_thread_gc_pressure_safe=lambda: self.safe,
            pcc_gc_collect=self.collect,
            pcc_platform_abort=lambda: pytest.fail('unexpected abort'),
        )
        text = (RUNTIME / 'freestanding_gc_pressure.py').read_text()
        names = {n.name for n in ast.parse(text).body if isinstance(n, ast.FunctionDef)}
        bodies(text, names, self.ns)

    def cas(self, name, offset, expected, replacement, success, failure):
        old = self.cells.get(name, 0)
        if old == expected:
            self.cells[name] = replacement
        return old

    def rmw(self, operation, name, offset, value, order):
        old = self.cells.get(name, 0)
        self.cells[name] = old + value if operation == 'add' else old - value
        return old

    def collect(self, reason):
        self.calls += 1
        if self.during:
            self.during(self)
        if self.complete:
            self.ns['pcc_gc_pressure_collection_completed']()
        return 0  # a valid empty collection also returns zero

    def publish(self, number):
        for _ in range(number):
            self.ns['pcc_gc_pressure_note_publication']()

    def counter(self, key):
        return self.ns['pcc_gc_pressure_counter'](key)

    def poll(self):
        return self.ns['pcc_gc_pressure_poll']()


def test_every_n_publications_request_but_never_collect_inside_publication():
    p = Pressure(3)
    p.publish(8)
    assert (p.counter(0), p.counter(1), p.calls) == (8, 2, 0)
    assert p.poll() == 1
    assert (p.calls, p.counter(2), p.counter(3), p.counter(5)) == (1, 1, 2, 0)
    assert p.poll() == 0 and p.calls == 1


@pytest.mark.parametrize('field,value', [
    ('pcc_gc_config_initialized', 0), ('pcc_gc_backend_frozen', 0),
    ('py_gc_enabled', 0), ('py_gc_threshold0', 0),
    ('py_gc_collecting', 1),
])
def test_policy_and_collection_guards_defer_without_consuming_requests(field, value):
    p = Pressure(1)
    p.publish(1)
    old = p.cells.get(field, 0)
    p.cells[field] = value
    assert p.poll() == 0 and p.calls == 0
    assert (p.counter(1), p.counter(3), p.counter(4), p.counter(5)) == (1, 0, 1, 1)
    p.cells[field] = old
    assert p.poll() == 1 and p.counter(5) == 0


def test_no_park_or_world_owner_defers_and_next_legal_gate_services():
    p = Pressure(1)
    p.publish(1)
    p.safe = 0
    assert p.poll() == 0 and p.counter(5) == 1
    p.safe = 1
    assert p.poll() == 1 and p.counter(5) == 0


def test_another_pressure_owner_cannot_be_reset_or_collected_recursively():
    p = Pressure(1)
    p.publish(1)
    p.cells['pcc_gc_pressure_active'] = 1
    assert p.poll() == 0 and p.calls == 0
    assert p.cells['pcc_gc_pressure_active'] == 1
    assert p.counter(5) == 1 and p.counter(4) == 1


def test_callback_allocations_remain_pending_and_reentrant_poll_is_deferred():
    p = Pressure(1)
    p.publish(1)

    def callback(model):
        model.publish(2)
        assert model.poll() == 0
        assert model.calls == 1

    p.during = callback
    assert p.poll() == 1
    assert (p.counter(1), p.counter(2), p.counter(3), p.counter(4), p.counter(5)) == (3, 1, 1, 1, 2)
    p.during = None
    assert p.poll() == 1 and p.counter(5) == 0


def test_rejected_or_failed_collect_does_not_discard_the_request():
    p = Pressure(1)
    p.publish(1)
    p.complete = False
    assert p.poll() == 0
    assert (p.counter(2), p.counter(3), p.counter(5), p.counter(6)) == (0, 0, 1, 1)
    assert p.cells['pcc_gc_pressure_active'] == p.cells['pcc_gc_pressure_owner'] == 0
    p.complete = True
    assert p.poll() == 1


def test_static_image_scope_is_not_counted_as_heap_publication():
    p = Pressure(1)
    p.ns['pcc_gc_pressure_image_enter']()
    p.ns['pcc_gc_pressure_image_enter']()
    p.publish(9)
    p.ns['pcc_gc_pressure_image_leave']()
    p.publish(1)
    p.ns['pcc_gc_pressure_image_leave']()
    assert p.counter(0) == p.counter(1) == 0
    p.publish(1)
    assert p.counter(0) == p.counter(1) == 1


def test_managed_index_counts_new_publications_not_reregistration_or_scratch():
    p = Pressure(1)
    live = set()
    globals_ = {'pcc_gc_backend_frozen': 1}
    headers = {}
    freeze_events = []

    def load_frozen(name, offset, order):
        assert (name, offset, order) == ('pcc_gc_backend_frozen', 0, 'acquire')
        freeze_events.append('read')
        return globals_[name]

    def fix_backend():
        assert globals_['pcc_gc_backend_frozen'] == 0
        freeze_events.append('freeze')
        globals_['pcc_gc_backend_frozen'] = 1

    def load_flags(value, offset):
        assert offset == 12
        freeze_events.append('flags')
        return headers.get(value, 0)

    def insert(value):
        if value in live:
            return 0
        live.add(value)
        return 1

    ns = dict(
        ptr_is_null=lambda value: value == 0, is_tagged_int=lambda value: value & 1,
        global_addr=lambda name: name, load_i32=load_flags,
        atomic_load_i32=load_frozen, pcc_gc_fix_backend=fix_backend,
        pcc_gc_granule_object_publish=lambda value: 0,
        _object_graph_lock=lambda: None, _object_graph_unlock=lambda: None,
        pcc_gc_managed_pointer_index_insert=insert,
        pcc_gc_reclaim_retired_index_tables_if_alone=lambda: None,
        pcc_gc_pressure_note_publication=p.ns['pcc_gc_pressure_note_publication'],
        pcc_gc_pressure_image_enter=p.ns['pcc_gc_pressure_image_enter'],
        pcc_gc_pressure_image_leave=p.ns['pcc_gc_pressure_image_leave'],
        _static_literal_record=lambda value: None,
    )
    def allocation_lock(site):
        assert site == 2
        ns['_object_graph_lock']()

    ns['pcc_py_gc_minor_graph_lock_for'] = allocation_lock
    text = transform.instrument_source((RUNTIME / 'py_gc_backend.py').read_text(), 'py_gc_backend', 1)
    bodies(text, {'pcc_gc_pointer_register', 'pcc_gc_pointer_register_static_literal'}, ns)
    register = ns['pcc_gc_pointer_register']
    assert register(4096) == 1 and p.counter(0) == 1
    assert register(4096) == 0 and p.counter(0) == 1
    live.remove(4096)
    assert register(4096) == 1 and p.counter(0) == 2
    assert register(0) == register(7) == -1 and p.counter(0) == 2
    assert ns['pcc_gc_pointer_register_static_literal'](8192) == 1
    assert p.counter(0) == 2
    ns['pcc_gc_managed_pointer_index_insert'] = lambda value: -1
    assert register(12288) == -1 and p.counter(0) == 2
    # Already frozen registration never reads an object header or re-freezes.
    assert freeze_events == ['read'] * 5
    ns['pcc_gc_managed_pointer_index_insert'] = insert
    globals_['pcc_gc_backend_frozen'] = 0
    freeze_events.clear()
    # Static images publish without fixing collector selection.
    assert ns['pcc_gc_pointer_register_static_literal'](16384) == 1
    assert p.counter(0) == 2 and globals_['pcc_gc_backend_frozen'] == 0
    assert freeze_events == ['read', 'flags']
    headers[20480] = 262144  # PY_FLAG_GC_MALLOC_ALLOC: raw managed object.
    freeze_events.clear()
    assert register(20480) == 1 and p.counter(0) == 3
    assert freeze_events == ['read', 'flags', 'freeze']
    assert globals_['pcc_gc_backend_frozen'] == 1
    assert register(20480) == 0 and p.counter(0) == 3
    assert freeze_events[-1] == 'read' and freeze_events.count('freeze') == 1


@pytest.mark.parametrize('publisher', [
    'pcc_gc_granule_object_publish', 'pcc_allocator_object_publish_fresh',
])
@pytest.mark.parametrize('prefix', [32, 48])
@pytest.mark.parametrize('state,expected_count,status', [(7, 1, 1), (8, 0, 1), (9, 0, -1)])
def test_object_granule_counts_only_successful_reserved_to_live(
    publisher, state, expected_count, status, prefix,
):
    p = Pressure(1)
    current = [state]
    events = []

    def compare(slot, offset, expected, replacement, success, failure):
        assert (slot, offset, expected, replacement, success, failure) == (
            4096, (-8 if prefix==32 else -48), 7, 8, 'release', 'relaxed',
        )
        events.append('cas')
        old = current[0]
        if old == expected:
            current[0] = replacement
        return old

    def note():
        # Publication merely requests work: no collection runs inside the CAS
        # or before the ordinary cache seed and allocation publication finish.
        assert current[0] == 8
        events.append('publication')
        p.ns['pcc_gc_pressure_note_publication']()

    def cache(slot, offset, value, order):
        assert (slot, value, order) == (('pcc_allocator_exact_object_cache' if prefix==32 else 'pcc_allocator_legacy_exact_object_cache'), 4096, 'relaxed')
        events.append('cache')

    def origin(slot, offset):
        if (slot, offset) == (8192, 120):
            return prefix
        assert (slot, offset) == (4096, -32)
        return -3 if prefix==32 else -1

    ns = dict(i64=int, GC_STATE_RESERVED=7, GC_STATE_LIVE=8, GRANULE_STATE_OFFSET=-48,
              GRANULE_MAPPING_SIZE_OFFSET=-32, COMPACT_OBJECT_MARKER=-3,
              COMPACT_STATE_OFFSET=-8, SPAN_PREFIX_OFFSET=120,
              OBJECT_PREFIX_COMPACT=32, load_i64=origin,
              _granule_exact_object_span=lambda value:8192,
              ptr_is_null=lambda value: value == 0, null=lambda: 0,
              ptr_diff=lambda left, right: left - right, global_addr=lambda name: name,
              logical_shift_right_i64=lambda value, bits: value >> bits,
              atomic_cas_i64=compare, atomic_store_i64=cache,
              pcc_gc_pressure_note_publication=note)
    text = transform.instrument_source((RUNTIME / 'freestanding_allocator.py').read_text(), 'freestanding_allocator', 1)
    bodies(text, {publisher}, ns)
    assert ns[publisher](4096) == status
    expected_events = ['cas'] + ['publication'] * expected_count
    if status == 1:
        expected_events.append('cache')
    assert events == expected_events
    assert p.counter(0) == p.counter(1) == expected_count
    assert p.calls == 0
    if status == 1:
        assert ns[publisher](4096) == 1
        assert events == expected_events + ['cas', 'cache']
        assert p.counter(0) == p.counter(1) == expected_count
        assert p.calls == 0


@pytest.mark.parametrize('mapping_size', [-2, 0, 4096])
def test_fresh_publication_leaves_non_cell_fallback_uncounted(mapping_size):
    p = Pressure(1)

    def origin(slot, offset):
        assert (slot, offset) == (4096, -32)
        return mapping_size

    def unexpected(*args):
        pytest.fail('a non-cell publication must return before the lifecycle CAS or cache seed')

    ns = dict(i64=int, GRANULE_MAPPING_SIZE_OFFSET=-32, GRANULE_STATE_OFFSET=-48,
              COMPACT_OBJECT_MARKER=-3, COMPACT_STATE_OFFSET=-8, load_i64=origin,
              atomic_cas_i64=unexpected, atomic_store_i64=unexpected,
              pcc_gc_pressure_note_publication=p.ns['pcc_gc_pressure_note_publication'])
    text = transform.instrument_source(
        (RUNTIME / 'freestanding_allocator.py').read_text(), 'freestanding_allocator', 1,
    )
    bodies(text, {'pcc_allocator_object_publish_fresh'}, ns)
    assert ns['pcc_allocator_object_publish_fresh'](4096) == 0
    assert p.counter(0) == p.counter(1) == p.calls == 0


@pytest.mark.parametrize('materialized,tracked,oom,already,borrowed,subset,expected', [
    (0, 0, False, False, False, False, 1),   # completed empty heap, still owns its view
    (1, 1, False, False, False, False, 1),   # all live: completed, but collected zero
    (-1, 0, False, False, False, False, 0),  # materialization failed
    (1, 1, True, False, False, False, 0),    # candidate-vector allocation failed
    (1, 1, False, True, False, False, 0),    # recursive collect refused
    (1, 1, False, False, True, False, 1),    # full collect borrows an existing view
    (1, 1, False, False, False, True, 0),  # candidate subset cannot satisfy a full collection
    (1, 1, True, False, True, False, 0),     # scratch OOM cannot release borrowed view
])
def test_gc0_completion_hook_distinguishes_empty_success_from_failure(
    materialized, tracked, oom, already, borrowed, subset, expected,
):
    p = Pressure()
    outer_depth = int(already or borrowed)
    p.cells.update(pcc_gc_pressure_owner=1, py_gc_collecting=int(already),
                   py_gc_tracked_count=tracked, pcc_gc_backend_selected=0,
                   pcc_gc_tracking_flag_mode=1,
                   pcc_gc_tracking_materialized=outer_depth)
    # One reachable node, so this is a completion/timing/owner test, not a
    # replacement for real finalizer/deallocation geometry regressions.
    words = {3000: 6000, 3008: 1, 3016: 1, 3032: 0, 6000: 1, 6012: 2}
    state = {'world': outer_depth, 'table': outer_depth, 'clock': 100}
    events = []
    windows = []
    releases = []
    allocations = []

    def event(name):
        events.append(name)
        state['clock'] += 7

    def assert_owned():
        assert state['world'] == outer_depth + 1
        assert state['table'] == outer_depth + 1

    def load(base, offset):
        return p.cells.get(base, 0) if isinstance(base, str) else words.get(base + offset, 0)

    def load_count(base, offset, order):
        if base in ('py_gc_collecting', 'pcc_gc_tracking_flag_mode', 'pcc_gc_tracking_materialized'):
            assert (offset, order) == (0, 'acquire')
            return load(base, offset)
        assert (base, offset, order) == ('py_gc_tracked_count', 0, 'acquire')
        assert_owned()
        return load(base, offset)

    def store(base, offset, value):
        if isinstance(base, str):
            p.cells[base] = value
        else:
            words[base + offset] = value

    def stop():
        assert state['world'] == outer_depth
        state['world'] += 1
        event('stop')
        return 0

    def resume():
        assert state['world'] == outer_depth + 1 and state['table'] == outer_depth
        state['world'] -= 1
        event('resume')

    def lock():
        assert state['world'] == outer_depth + 1 and state['table'] == outer_depth
        state['table'] += 1
        event('lock')

    def unlock():
        assert_owned()
        assert p.cells['py_gc_collecting'] == 0
        state['table'] -= 1
        event('unlock')

    def reclaim():
        assert state['world'] == outer_depth + 1 and state['table'] == outer_depth
        event('reclaim')

    def materialize():
        assert not subset
        assert_owned()
        assert p.cells['py_gc_collecting'] == 1
        event('materialize')
        if materialized >= 0:
            p.cells['pcc_gc_tracking_materialized'] = 1
        return materialized

    def dematerialize(acquired):
        assert_owned()
        assert p.cells['py_gc_collecting'] == 0
        releases.append(acquired)
        assert acquired == int(materialized >= 0 and not borrowed and not subset)
        if acquired:
            p.cells['pcc_gc_tracking_materialized'] = 0
        event('dematerialize')

    def allocate(size):
        assert_owned()
        if not allocations:
            assert size == max(tracked, materialized) * 8
            event('allocate')
            if oom:
                return 0
            allocations.append(5000)
            return 5000
        # The current collector holds a separate survivor vector even when
        # the completed verdict contains no unreachable objects.
        assert allocations == [5000] and size == 8 and not oom
        allocations.append(7000)
        event('allocate_survivors')
        return 7000

    def free(value):
        # Current raw metadata retirement occurs only after world/table
        # ownership has been restored, and in its original drain order.
        assert state['world'] == state['table'] == outer_depth
        assert p.cells['py_gc_collecting'] == 0
        assert allocations and value == allocations.pop(0)
        assert not oom
        event('free')

    def mark():
        assert_owned()
        assert p.cells['py_gc_collecting'] == 1
        event('mark')

    def weak_candidates(cell, vector, count):
        assert_owned()
        assert (cell, vector, count) == (8000, 5000, 0)
        assert words[8000] == words[8008] == 0
        event('weak')
        return 0

    def weak_clear():
        assert_owned()
        event('weak_clear')
        return 0

    def prepare_subset(pairs, count):
        assert_owned()
        assert (pairs, count) == (9000, 1)
        p.cells['pcc_gc_backend0_subset_active'] = 1
        event('prepare_subset')
        return tracked

    def subset_node(index):
        assert_owned()
        assert subset and index == 0
        return 3000

    def finish():
        assert_owned()
        if subset:
            assert p.cells['pcc_gc_backend0_subset_active'] == 1
            p.cells['pcc_gc_backend0_subset_active'] = 0
        event('finish')

    def complete():
        assert_owned()
        assert p.cells['py_gc_collecting'] == 1
        event('complete')
        p.ns['pcc_gc_pressure_collection_completed']()

    def monotonic():
        assert state['world'] == outer_depth + 1
        return state['clock']

    def record(start, end):
        assert state['world'] == outer_depth + 1 and state['table'] == outer_depth
        assert end > start
        windows.append((start, end))
        event('record')

    stack_slots = []
    def stack_alloc(size):
        if size == 8:
            return 8016
        assert size == 16
        stack_slots.append(size)
        return 8024 if len(stack_slots) == 1 else 8000

    ns = dict(
        i64=int, global_addr=lambda name: name,
        global_load_ptr=lambda name: 3000 if name == 'py_gc_head' and tracked > 0 else p.cells.get(name, 0),
        global_store_ptr=lambda name, value: p.cells.__setitem__(name, value),
        ptr_eq=lambda a,b: int(a==b),
        load_i32=load, load_i64=load, load_ptr=load,
        atomic_load_i32=load_count,
        atomic_store_i32=lambda base, offset, value, order: store(base, offset, value),
        store_i32=store, store_i64=store, store_ptr=store,
        ptr_is_null=lambda value: value == 0,
        null=lambda: 0, stack_alloc=stack_alloc,
        _SUBSET_REACHABLE=1, _prepare_subset=prepare_subset, _subset_node=subset_node,
        pcc_stop_the_world=stop, pcc_resume_world=resume,
        pcc_thread_owns_stopped_world=lambda: int(state['world'] > 0),
        pcc_thread_safepoint=lambda: pytest.fail('unexpected contention'),
        pcc_platform_monotonic_us=monotonic,
        pcc_gc_record_collection_stw_pause=record,
        pcc_gc_reclaim_retired_index_tables=reclaim,
        pcc_gc_default_table_lock=lock, pcc_gc_default_table_unlock=unlock,
        pcc_gc_tracked_materialize=materialize,
        pcc_gc_tracked_dematerialize=dematerialize,
        pcc_gc_tracked_count_flush=lambda: None,
        _finish_subset=finish, _recompute_reachability=mark,
        # No extension object and no exported memoryview in an empty verdict.
        pcc_gc_backend0_cext_edge_mode=lambda mode: 0,
        _filter_exported_views=lambda nodes, count: count,
        _prepare_memoryview_exports=lambda nodes, count: assert_owned(),
        py_weakref_queue_gc0_batch=weak_candidates,
        # The late clear always closes the early pass's weak window; it
        # visits only the late list, empty here.
        py_weakref_clear_gc0_candidates=weak_clear,
        _maybe_finalize_unreachable=lambda *args: pytest.fail('no user finalizers in this verdict'),
        malloc=allocate, free=free, pcc_platform_abort=lambda: pytest.fail('unexpected abort'),
        pcc_gc_pressure_collection_completed=complete,
    )
    text = transform.instrument_source((RUNTIME / 'freestanding_gc_backend0_collector.py').read_text(),
                                       'freestanding_gc_backend0_collector', 3)
    bodies(text, {'_collect', '_append_dropped_holds', '_open_deferred_drops', '_close_deferred_drops', '_drain_deferred_drops'}, ns)
    pairs, candidate_count = (9000, 1) if subset else (0, 0)
    assert ns['_collect'](pairs, candidate_count) == 0
    assert p.counter(2) == expected
    assert p.cells['py_gc_tracked_count'] == tracked
    assert p.cells['py_gc_collecting'] == int(already)
    assert p.cells['pcc_gc_tracking_materialized'] == outer_depth
    assert state['world'] == state['table'] == outer_depth
    if already:
        assert events == releases == windows == []
        return
    assert len(windows) == len(releases) == 1
    assert events[:4] == ['stop', 'reclaim', 'lock', 'prepare_subset' if subset else 'materialize']
    assert events.count('complete') == expected
    tail = ['finish', 'dematerialize', 'unlock', 'record', 'resume']
    if materialized < 0 or tracked == 0:
        assert 'allocate' not in events and 'mark' not in events
        assert events[4:] == (['complete'] if expected else []) + tail
    elif oom:
        assert 'allocate' in events and 'mark' not in events and 'complete' not in events
        assert events[4:] == ['allocate'] + tail
    else:
        assert events[4:] == (['allocate', 'mark', 'weak', 'weak_clear', 'allocate_survivors']
                              + (['complete'] if expected else []) + tail + ['free', 'free'])
    assert allocations == []


@pytest.mark.parametrize('copies', [0, 2])
def test_gc0_pressure_transform_rejects_changed_or_duplicate_verdict_tail(copies):
    original = (RUNTIME / 'freestanding_gc_backend0_collector.py').read_text()
    tail = ('    survivor_count = _append_dropped_holds(callback_holds, count, survivors, survivor_count)\n'
            '\n    _finish_subset()')
    assert original.count(tail) == 1
    changed = original.replace(tail, (tail + '\n') * copies)
    with pytest.raises(ValueError, match='GC pressure source shape changed: _collect'):
        transform.instrument_source(changed, 'freestanding_gc_backend0_collector', 3)


@pytest.mark.parametrize('bit', [1, 1 << 24, 1 << 48, 1 << 53])
def test_kernel_safe_predicate_rejects_existing_lock_and_no_park_bits(bit):
    text = transform.instrument_source((RUNTIME / 'freestanding_thread_kernel_pthread.py').read_text(),
                                       'freestanding_thread_kernel_pthread', 3)
    state = [1 << 49]
    world = [0]
    ns = dict(global_addr=lambda name: name, load_i64=lambda name, offset: state[0],
              pcc_thread_owns_stopped_world=lambda: world[0])
    bodies(text, {'pcc_thread_gc_pressure_safe'}, ns)
    safe = ns['pcc_thread_gc_pressure_safe']
    assert safe() == 1
    state[0] |= bit
    assert safe() == 0
    state[0] = 0
    assert safe() == 0
    state[0] = 1 << 49
    world[0] = 1
    assert safe() == 0


@pytest.mark.parametrize('completed', [0, 1])
def test_pressure_gate_preserves_automatic_work_and_external_resource_poll(
    completed,
):
    # A successful stress collection must still allow the ordinary gate to
    # progress GC4 page retirement and poll external resource completions.
    calls = []
    ns = dict(
        pcc_gc_note_safepoint=lambda: calls.append('note'),
        pcc_thread_safepoint_gate=lambda: calls.append('gate'),
        pcc_gc_pressure_poll=lambda: (calls.append('pressure'), completed)[1],
        _gc_maybe_auto_collect=lambda: calls.append('ordinary'),
        pcc_gc_external_resource_poll=lambda: calls.append('external'),
    )
    text = transform.instrument_source(
        (RUNTIME / 'py_obj.py').read_text(), 'py_obj', 3,
    )
    bodies(text, {'pcc_gc_safepoint'}, ns)
    ns['pcc_gc_safepoint']()
    assert calls == [
        'note', 'gate', 'pressure', 'ordinary',
        'external',
    ]


@pytest.mark.parametrize('module', transform.INSTRUMENTED_MODULES)
def test_default_source_is_exact_and_pressure_source_parses(module):
    original = (RUNTIME / (module + '.py')).read_text()
    assert transform.instrument_source(original, module, 0) == original
    pressure = transform.instrument_source(original, module, 3)
    assert pressure != original
    ast.parse(pressure)


def test_build_selection_keeps_default_members_and_adds_separate_pressure_configuration(monkeypatch):
    monkeypatch.delenv(transform.ENV, raising=False)
    ordinary = owned.runtime_build_config()
    assert 'gc_stress_every' not in ordinary
    runtime = str(ROOT / 'pcc/runtime')
    normal_members = owned.runtime_modules(runtime, 'arm64-apple-darwin')
    assert transform.MODULE not in normal_members
    monkeypatch.setenv(transform.ENV, '3')
    pressure = owned.runtime_build_config()
    assert pressure == {**ordinary, 'gc_stress_every': 3}
    assert owned.runtime_modules(runtime, 'arm64-apple-darwin', gc_stress_every=3) == normal_members + [transform.MODULE]
    provenance._validate_runtime_build_config(pressure)


@pytest.mark.parametrize('value', ['-1', 'abc', '2147483648'])
def test_invalid_pressure_setting_fails_explicitly(monkeypatch, value):
    monkeypatch.setenv(transform.ENV, value)
    with pytest.raises(ValueError, match='PCC_RUNTIME_GC_STRESS_EVERY'):
        owned.runtime_build_config()


def test_pressure_receipt_binds_effective_source_and_rejects_missing_or_changed_transform(tmp_path, monkeypatch):
    monkeypatch.setattr(provenance, 'codegen_checksum', lambda: 'a' * 64)
    runtime = tmp_path / 'runtime'
    source = runtime / 'py/freestanding_gc_pressure.py'
    source.parent.mkdir(parents=True)
    source.write_text((RUNTIME / 'freestanding_gc_pressure.py').read_text())
    effective = transform.instrument_source(source.read_text(), source.stem, 3)
    obj = tmp_path / 'freestanding_gc_pressure.o'
    # An integrity model: this test does not claim to execute these bytes.
    payload = b'object-identity-fixture'
    obj.write_bytes(payload)
    ir = tmp_path / 'pressure.ll'
    ir.write_text('source-identity-fixture')
    record = provenance.write_pcc_python_receipt(
        object_path=obj, ir_path=ir, source_path=source, runtime_root=runtime,
        target_triple='arm64-apple-darwin', object_bytes=payload,
        runtime_build_config={'threads': True, 'refcount': 'atomic', 'gc_stress_every': 3},
        source_transform={'kind': transform.KIND, 'interval': 3,
                          'effective_source_sha256': hashlib.sha256(effective.encode()).hexdigest()},
    )
    check = lambda value: provenance._validate_member_record(
        value, member=obj.name, member_bytes=payload, runtime_root=runtime)
    assert check(record) == 'arm64-apple-darwin'
    changed = copy.deepcopy(record)
    changed['source_transform']['effective_source_sha256'] = '0' * 64
    with pytest.raises(provenance.ProvenanceError, match='source transformation'):
        check(changed)
    changed = copy.deepcopy(record)
    del changed['source_transform']
    with pytest.raises(provenance.ProvenanceError, match='source transformation'):
        check(changed)
    changed = copy.deepcopy(record)
    changed['runtime_build_config']['gc_stress_every'] = 7
    with pytest.raises(provenance.ProvenanceError, match='source transformation'):
        check(changed)
    changed = copy.deepcopy(record)
    del changed['runtime_build_config']['gc_stress_every']
    with pytest.raises(provenance.ProvenanceError, match='unexpected runtime source transformation'):
        check(changed)


@pytest.mark.integration
def test_transformed_runtime_read_barrier_has_no_recursive_implicit_root_loads(
    tmp_path, monkeypatch,
):
    from pcc.frontends.python.pipeline_targets import host_target_triple

    # Compile the actual pressure-transformed py_obj body through its builder,
    # not a nearby ordinary library or a mocked frontend. This caught a native
    # stack overflow before the first collection: a temporary source path lost
    # the runtime ABI and inserted the read barrier into its own implementation.
    monkeypatch.setenv(transform.ENV, '3')
    config = owned.runtime_build_config()
    payload = owned._build_runtime_module(
        str(ROOT / 'pcc/runtime'), 'py_obj', host_target_triple(), str(tmp_path),
        owned.runtime_ir_passes(str(ROOT / 'pcc/runtime')), config,
    )
    assert payload
    text = (tmp_path / 'py_obj.ll').read_text()
    definitions = text.split('\ndefine ')
    for name in ('pcc_gc_load_ptr', 'pcc_gc_load_borrowed_ptr'):
        bodies = [part.split('\n}', 1)[0] for part in definitions
                  if '@' + name + '(' in part.split('\n', 1)[0]]
        assert len(bodies) == 1, name
        calls = [line for line in bodies[0].splitlines() if 'call ' in line]
        assert not any('@' + name + '(' in line for line in calls), (name, calls)
        assert not any('@pcc_gc_frame_enter' in line for line in calls), (name, calls)
