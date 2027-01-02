"""The sections of the stop protocol, translated from the runtime's source.

Written by ``python -m pcc.proof.extract_world``. Do not edit: change
``freestanding_thread_kernel_pthread.py`` and write it again.

``barred`` says that the thread holds the scheduler's lock or may not park.

These helpers are read as one step:

    def _suspend_permitted(lock) -> int:
        if load_i64(global_addr('pcc_tls_thread_state_py'), 0) & 281474993487871 != 0 or _in_blocking_region() != 0:
            pthread_mutex_unlock(lock)
            pcc_platform_abort()
            return 0
        return 1

    def _in_blocking_region() -> int:
        record = global_load_ptr('pcc_tls_thread_record_py')
        if ptr_is_null(record) or load_i64(record, 16) != 2:
            return 0
        return 1

    def _state_parked() -> int:
        if load_i64(global_addr('pcc_tls_thread_state_py'), 0) & 1125899906842624 != 0:
            return 1
        return 0

    def _state_set_parked(parked: int) -> None:
        slot = global_addr('pcc_tls_thread_state_py')
        state: int = load_i64(slot, 0)
        if parked != 0:
            store_i64(slot, 0, state | 1125899906842624)
        elif state & 1125899906842624 != 0:
            store_i64(slot, 0, state - 1125899906842624)

    def _thread_record_mark(state: int, frame) -> None:
        record = global_load_ptr('pcc_tls_thread_record_py')
        if ptr_is_null(record):
            return
        if state != 0 and atomic_load_i32(global_addr('pcc_thread_conservative_roots_enabled'), 0, 'acquire') != 0:
            _thread_snapshot_roots(record)
        store_i64(record, 16, state)
        store_ptr(record, 24, frame)

    def pcc_thread_is_running() -> int:
        state: int = load_i64(global_addr('pcc_tls_thread_state_py'), 0)
        if state & 562949953421312 == 0:
            return 0
        record = global_load_ptr('pcc_tls_thread_record_py')
        if ptr_is_null(record) != 0:
            return 0
        return 1 if load_i64(record, 16) == 0 else 0

    def _tls_i64(slot) -> int:
        return ptr_to_int(load_ptr(slot, 0))

    def _tls_store_i64(slot, value: int) -> None:
        store_ptr(slot, 0, int_to_ptr(value))

    def _world_i64(slot) -> int:
        return load_i64(slot, 0)

    def _world_store_i64(slot, value: int) -> None:
        store_i64(slot, 0, value)

The sections are translated without these statements:

    waiting_for_admission = 0

    if waiting_for_admission == 0:
        _world_store_i64(global_addr('pcc_registration_waiter_count_py'), _world_i64(global_addr('pcc_registration_waiter_count_py')) + 1)
        waiting_for_admission = 1

    if waiting_for_admission != 0:
        _world_store_i64(global_addr('pcc_registration_waiter_count_py'), _world_i64(global_addr('pcc_registration_waiter_count_py')) - 1)

    state_slot = global_addr('pcc_tls_thread_state_py')

    store_i64(state_slot, 0, load_i64(state_slot, 0) | 562949953421312)

    pcc_allocator_thread_cache_enter()

    pcc_cond_broadcast(global_load_ptr('pcc_world_cond_py'))

    pcc_cond_broadcast(cond)

    if trace_epoch != epoch:
        if ptr_is_null(trace_records):
            trace_records = stack_alloc(128)
        if trace_count < 8:
            store_i64(trace_records, trace_count * 16, epoch)
            store_i64(trace_records, trace_count * 16 + 8, 0)
        trace_count = trace_count + 1
        trace_epoch = epoch

    _notify_stop_owner_ready()

    if trace_count <= 8:
        offset: int = (trace_count - 1) * 16 + 8
        store_i64(trace_records, offset, load_i64(trace_records, offset) + 1)

    if atomic_load_i32(global_addr('pcc_thread_conservative_roots_enabled'), 0, 'acquire') != 0:
        _thread_snapshot_roots(global_load_ptr('pcc_tls_thread_record_py'))

    ready = global_load_ptr('pcc_world_ready_cond_py')

    global_store_ptr('pcc_world_active_ready_cond_py', ready)

    global_store_ptr('pcc_world_active_ready_cond_py', null())

    unregistered: int = load_i64(state_slot, 0)

    if unregistered & 562949953421312 != 0:
        store_i64(state_slot, 0, unregistered - 562949953421312)

    _thread_record_unlink()

    ready = global_load_ptr('pcc_world_active_ready_cond_py')

    if not ptr_is_null(ready):
        _signal_stop_owner_when_ready(ready)

    _thread_records_keep_own()

    _world_store_i64(global_addr('pcc_registration_waiter_count_py'), 0)

    _world_store_i64(global_addr('pcc_one_runs_waiters_py'), 0)

    _one_runs_waiter(1)

    _one_runs_waiter(-1)

    _one_runs_begin()

    _one_runs_end()

    _one_runs_ask()

    while ... or _one_runs_other() != 0: a thread waits also while another one runs alone
"""
from __future__ import annotations

from pcc.proof.prelude import Both, monus
from pcc.proof.runtime import Bool
from pcc.proof.world_words import Below, Fails, Leaves, Own, Private, Refused, Shared, Turn, Waits, Words, onward, then


def register(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(o.name, lambda thread_id: (Waits(w, o) if ((thread_id == 0) and (not (w.stop == 0))) else (then(w.next, lambda thread_id: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, (thread_id + 1)), lambda w: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, (w.live + 1), w.next), lambda w: then(Own(thread_id, o.bit, o.slept, o.mark), lambda o: then(Own(o.name, o.bit, o.slept, 0), lambda o: Leaves(w, o, thread_id)))))) if (thread_id == 0) else Leaves(w, o, thread_id))))


def poll(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(o.name, lambda self_id: ((Fails() if barred or o.mark == 2 else then(w.epoch, lambda epoch: onward(then(Own(o.name, 1, o.slept, o.mark), lambda o: then(Own(o.name, o.bit, epoch, o.mark), lambda o: then(Own(o.name, o.bit, o.slept, 1), lambda o: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, (w.parked + 1), w.exited, w.live, w.next), lambda w: Both(w, o))))) if ((o.bit == 0) or (not (o.slept == epoch))) else Both(w, o), lambda w: lambda o: Waits(w, o)))) if ((not (w.stop == 0)) and (not (w.owner == self_id))) else onward(then(Own(o.name, 0, o.slept, o.mark), lambda o: then(Own(o.name, o.bit, 0, o.mark), lambda o: then(Own(o.name, o.bit, o.slept, 0), lambda o: Both(w, o)))) if (w.stop == 0) else Both(w, o), lambda w: lambda o: Leaves(w, o, 0))))


def ask(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(o.name, lambda self_id: ((Fails() if barred or o.mark == 2 else then(w.epoch, lambda epoch: onward(then(Own(o.name, 1, o.slept, o.mark), lambda o: then(Own(o.name, o.bit, epoch, o.mark), lambda o: then(Own(o.name, o.bit, o.slept, 1), lambda o: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, (w.parked + 1), w.exited, w.live, w.next), lambda w: Both(w, o))))) if ((o.bit == 0) or (not (o.slept == epoch))) else Both(w, o), lambda w: lambda o: Waits(w, o)))) if ((not (w.stop == 0)) and (not (w.owner == self_id))) else onward(then(Own(o.name, 0, o.slept, o.mark), lambda o: then(Own(o.name, o.bit, 0, o.mark), lambda o: then(Own(o.name, o.bit, o.slept, 0), lambda o: Both(w, o)))) if ((w.stop == 0) and (not (o.bit == 0))) else Both(w, o), lambda w: lambda o: (then(Words(w.stop, w.requested, w.owner, (w.depth + 1), w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(w.epoch, lambda epoch: then(w.depth, lambda depth: Leaves(w, o, 0)))) if (not (w.stop == 0)) else then(Words(1, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, 1, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, self_id, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, w.owner, 1, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then((w.epoch + 1), lambda epoch: then(1 if (epoch <= 0) else epoch, lambda epoch: then(Words(w.stop, w.requested, w.owner, w.depth, epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, 0, w.exited, w.live, w.next), lambda w: (Below() if ((1 < w.live) and w.live < 1) else ((Fails() if barred or o.mark == 2 else Waits(w, o)) if ((1 < w.live) and ((w.parked + w.exited) < monus(w.live, 1))) else then(Words(w.stop, 0, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(w.live, lambda live: Leaves(w, o, 0)))))))))))))))))


def await_others(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(o.name, lambda self_id: (Below() if ((1 < w.live) and w.live < 1) else ((Fails() if barred or o.mark == 2 else Waits(w, o)) if ((1 < w.live) and ((w.parked + w.exited) < monus(w.live, 1))) else then(Words(w.stop, 0, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(w.live, lambda live: Leaves(w, o, 0))))))


def let_go(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(o.name, lambda self_id: then(w.epoch, lambda epoch: (Refused(w, o) if ((w.stop == 0) or (not (w.owner == self_id))) else then(w.depth, lambda depth: ((Below() if depth < 1 else then(Words(w.stop, w.requested, w.owner, monus(depth, 1), w.epoch, w.parked, w.exited, w.live, w.next), lambda w: Leaves(w, o, 0))) if (1 < depth) else then(Words(w.stop, 0, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(0, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, 0, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, w.owner, 0, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, 0, w.exited, w.live, w.next), lambda w: Leaves(w, o, 0)))))))))))


def go_out(barred: Bool, w: Shared, o: Private) -> Turn:
    return (Leaves(w, o, 0) if (o.mark == 2) else then(Own(o.name, o.bit, o.slept, 2), lambda o: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, (w.exited + 1), w.live, w.next), lambda w: Leaves(w, o, 1))))


def come_in(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(o.name, lambda self_id: (Waits(w, o) if ((not (w.stop == 0)) and (not (w.owner == self_id))) else then(Own(o.name, o.bit, o.slept, 0), lambda o: (Below() if w.exited < 1 else then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, monus(w.exited, 1), w.live, w.next), lambda w: Leaves(w, o, 0))))))


def leave_for_good(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(o.name, lambda self_id: (Fails() if (barred or (o.name == 0 or not (o.mark == 0)) or ((not (self_id == 0)) and (not (w.stop == 0)) and (w.owner == self_id))) else ((then(Own(o.name, 0, o.slept, o.mark), lambda o: then(w.parked, lambda parked: ((Below() if parked < 1 else then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, monus(parked, 1), w.exited, w.live, w.next), lambda w: then(Own(o.name, o.bit, 0, o.mark), lambda o: then(Own(0, o.bit, o.slept, o.mark), lambda o: then(w.live, lambda live: ((Below() if live < 1 else then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, monus(live, 1), w.next), lambda w: Leaves(w, o, 0))) if (0 < live) else Leaves(w, o, 0))))))) if (0 < parked) else then(Own(o.name, o.bit, 0, o.mark), lambda o: then(Own(0, o.bit, o.slept, o.mark), lambda o: then(w.live, lambda live: ((Below() if live < 1 else then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, monus(live, 1), w.next), lambda w: Leaves(w, o, 0))) if (0 < live) else Leaves(w, o, 0)))))))) if (not (o.bit == 0)) else then(Own(0, o.bit, o.slept, o.mark), lambda o: then(w.live, lambda live: ((Below() if live < 1 else then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, monus(live, 1), w.next), lambda w: Leaves(w, o, 0))) if (0 < live) else Leaves(w, o, 0))))) if (not (self_id == 0)) else Leaves(w, o, 0))))


def go_alone(barred: Bool, w: Shared, o: Private) -> Turn:
    return then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, 1, w.next), lambda w: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, w.parked, 0, w.live, w.next), lambda w: then(Words(w.stop, w.requested, w.owner, w.depth, w.epoch, 0, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, 0, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, w.requested, w.owner, 0, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(w.stop, 0, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: then(Words(0, w.requested, w.owner, w.depth, w.epoch, w.parked, w.exited, w.live, w.next), lambda w: Leaves(w, o, 0))))))))
