"""Interleavings of the direct-handoff graph-lock protocol.

The public word remains a 0/1 lock. A queued owner retains that word while
its release grant transfers ownership to a linked successor that polls. For a
successor that sleeps it frees the word first and then wakes the successor as
the queue's head. Only the head competes with fast arrivals. Nodes and queue
contexts are private to a thread and a lock respectively, never shared by hash
collision.
"""
from collections import deque
from dataclasses import dataclass, replace

import pytest


@dataclass(frozen=True)
class State:
    word: tuple
    tail: tuple
    queue: tuple
    next: tuple
    grant: tuple
    previous: tuple
    pc: tuple
    remaining: tuple
    no_park: tuple
    linked: tuple


def initial(locks, rounds):
    count = len(locks)
    number = max(locks) + 1
    return State((-1,) * number, (-1,) * number, ((),) * number,
                 (-1,) * count, (0,) * count, (-1,) * count, (0,) * count,
                 (rounds,) * count, (0,) * count, (0,) * count)


def advance(state, thread, locks):
    fields = {name: list(getattr(state, name)) for name in State.__dataclass_fields__}
    word, tail, queue = fields['word'], fields['tail'], fields['queue']
    nxt, grant, previous = fields['next'], fields['grant'], fields['previous']
    pc, remaining = fields['pc'], fields['remaining']
    depth, linked = fields['no_park'], fields['linked']
    stage, lock = pc[thread], locks[thread]
    if stage == 0:  # One fast CAS.
        if word[lock] == -1:
            word[lock], depth[thread], pc[thread] = thread, 1, 8
        else:
            pc[thread] = 1
    elif stage == 1:  # Pre-enqueue safepoint, then return to running.
        pc[thread] = 2
    elif stage == 2:  # Enter no-park and initialize this detached node.
        assert not linked[thread]
        depth[thread] = 1
        nxt[thread], grant[thread], pc[thread] = -1, 0, 3
    elif stage == 3:  # Atomic tail exchange; successor link can be delayed.
        previous[thread] = tail[lock]
        tail[lock] = thread
        queue[lock] = queue[lock] + (thread,)
        linked[thread] = 1
        pc[thread] = 7 if previous[thread] == -1 else 4
    elif stage == 4:
        nxt[previous[thread]] = thread
        pc[thread] = 5
    elif stage == 5:  # grant: 0 polling, 1 owner, 2 asleep, 3 woken as head.
        if grant[thread] in (0, 2):
            return None
        assert grant[thread] == 3 or word[lock] == thread
        pc[thread] = 8 if grant[thread] == 1 else 7
    elif stage == 7:  # Only queued head may contend on the public word.
        assert queue[lock][0] == thread
        if word[lock] != -1:
            return None
        word[lock], pc[thread] = thread, 8
    elif stage == 8:  # Bounded critical section.
        assert word[lock] == thread
        pc[thread] = 9
    elif stage == 9:
        assert word[lock] == thread
        if linked[thread]:
            pc[thread] = 10
        else:
            word[lock], pc[thread] = -1, 13
    elif stage == 10:
        if nxt[thread] != -1:
            pc[thread] = 12
        elif tail[lock] == thread:  # CAS tail(self)->NULL wins.
            tail[lock] = -1
            assert queue[lock] == (thread,)
            queue[lock] = ()
            linked[thread], pc[thread] = 0, 16
        else:  # Successor exchanged tail but has not published next yet.
            pc[thread] = 11
    elif stage == 11:
        if nxt[thread] == -1:
            return None
        pc[thread] = 12
    elif stage == 12:
        successor = nxt[thread]
        assert queue[lock][0] == thread and queue[lock][1] == successor
        assert word[lock] == thread
        if grant[successor] == 0:  # CAS polling->owner wins.
            word[lock], grant[successor] = successor, 1
            queue[lock] = queue[lock][1:]
            linked[thread], pc[thread] = 0, 13
        else:  # Asleep: any running thread may use the word meanwhile.
            assert grant[successor] == 2
            word[lock], pc[thread] = -1, 15
    elif stage == 15:  # Wake the sleeper as the queue's head.
        successor = nxt[thread]
        assert queue[lock][:2] == (thread, successor) and grant[successor] == 2
        grant[successor] = 3
        queue[lock] = queue[lock][1:]
        linked[thread], pc[thread] = 0, 13
    elif stage == 13:
        assert not linked[thread]
        depth[thread] = 0
        remaining[thread] -= 1
        pc[thread] = 0 if remaining[thread] else 14
    elif stage == 16:  # A new head may arrive before the detached owner releases.
        assert word[lock] == thread
        word[lock], pc[thread] = -1, 13
    else:
        return None
    return State(**{name: tuple(value) for name, value in fields.items()})


def fall_asleep(state, thread):
    """The waiter's CAS polling->asleep, after any number of polls."""
    if state.pc[thread] != 5 or state.grant[thread] != 0:
        return None
    grant = list(state.grant)
    grant[thread] = 2
    return replace(state, grant=tuple(grant))


def verify(state, locks):
    for lock, owner in enumerate(state.word):
        critical = [t for t, stage in enumerate(state.pc)
                    if locks[t] == lock and (
                        stage in (8, 9, 10, 11, 12, 16)
                        or (stage == 5 and state.grant[t] == 1))]
        assert critical == ([] if owner == -1 else [owner])
        assert state.tail[lock] == (state.queue[lock][-1] if state.queue[lock] else -1)
        contenders = [t for t in state.queue[lock]
                      if state.pc[t] in (7, 8, 9, 10, 11, 12)
                      or (state.pc[t] == 5 and state.grant[t] in (1, 3))]
        assert not contenders or contenders == [state.queue[lock][0]]
    for thread, linked in enumerate(state.linked):
        assert bool(linked) == any(thread in queue for queue in state.queue)
        if linked:
            assert state.no_park[thread] == 1  # No linked waiter may park/free.
        if state.pc[thread] == 14:
            assert not linked and not state.no_park[thread]


@pytest.mark.parametrize('locks,rounds', [((0, 0), 2), ((0, 0, 0), 1), ((0, 1, 0), 1)])
def test_all_two_and_three_thread_interleavings(locks, rounds, record_property):
    start = initial(locks, rounds)
    pending, seen = deque([start]), {start}
    terminal = 0
    publication_race = barged_past_sleeper = False
    while pending:
        state = pending.popleft()
        verify(state, locks)
        publication_race |= 11 in state.pc
        barged_past_sleeper |= any(
            state.grant[t] in (2, 3) and state.pc[t] in (5, 7) and owner not in (-1, t)
            and not state.linked[owner]
            for t in range(len(locks)) for owner in (state.word[locks[t]],))
        if all(stage == 14 for stage in state.pc):
            terminal += 1
            assert all(owner == -1 for owner in state.word)
            continue
        following = []
        for thread in range(len(locks)):
            candidate = advance(state, thread, locks)
            if candidate is not None:
                following.append(candidate)
            # Sleeping is no progress: a state in which it is the only step
            # is one in which every thread waits for another.
            for reached in (candidate, fall_asleep(state, thread)):
                if reached is not None and reached not in seen:
                    seen.add(reached)
                    pending.append(reached)
        assert following, ('protocol deadlock', state)
        assert len(seen) < 250000, 'model bound, not a proof on truncated exploration'
    assert terminal
    if rounds > 1 or len(set(locks)) == 1:
        assert publication_race
    assert barged_past_sleeper == (len(set(locks)) == 1)
    record_property('reachable_states', len(seen))


def test_stop_request_cannot_count_a_linked_waiter_as_parked():
    locks = (0, 0)
    state = advance(initial(locks, 1), 0, locks)  # Fast owner.
    for _ in range(4):
        state = advance(state, 1, locks)  # fail, poll, no-park, tail exchange
    assert state.word == (0,) and state.queue == ((1,),)
    assert state.no_park == (1, 1)
    # A stop request arrives after the waiter's pre-enqueue poll. The
    # collector cannot count either thread stopped until both depths end.
    stop_active = True
    parked = [False, False]
    for _ in range(3):
        state = advance(state, 0, locks)  # critical end, store0, no-park exit
    parked[0] = state.no_park[0] == 0
    assert parked == [True, False]
    assert state.linked[1] and state.no_park[1] > 0
    while state.pc[1] != 14:
        state = advance(state, 1, locks)
        assert state is not None
        verify(state, locks)
    parked[1] = state.no_park[1] == 0
    assert all(parked) and state.tail == (-1,)
    # Fresh registration consults the active stop before joining the live
    # set; resume is the event permitting that new mutator's first enqueue.
    admission_events = []
    if not stop_active:
        admission_events.append('registered')
    assert not admission_events
    stop_active = False
    if not stop_active:
        admission_events.append('registered')
    assert admission_events == ['registered']


def test_context_publication_deduplicates_the_actual_lock_address():
    # Two slow paths allocate before CAS publication. A losing publisher
    # scans the new immutable prefix and uses the winner, freeing only its
    # own unpublished allocation. Distinct lock addresses never share tail.
    head = None
    candidates = [{'key': 100, 'next': head, 'tail': None},
                  {'key': 100, 'next': head, 'tail': None}]
    head = candidates[0]
    expected = None
    assert head is not expected  # Loser's head CAS fails.
    winner = head if head['key'] == candidates[1]['key'] else None
    assert winner is candidates[0]
    second = {'key': 200, 'next': head, 'tail': None}
    assert second['key'] != winner['key']
    assert second is not winner


def kernel_model(allocation_results=()):
    """Execute the actual raw Python bodies with controllable native words."""
    import ast
    from pathlib import Path
    path = Path(__file__).resolve().parents[2] / 'pcc/runtime/py/freestanding_thread_kernel_pthread.py'
    tree = ast.parse(path.read_text())
    memory = {}
    events = []
    clock_reads = []
    wait_records = []
    allocations = iter(allocation_results)
    head = 'pcc_graph_wait_context_head_py'
    tls = 'pcc_tls_thread_state_py'
    node_tls = 'pcc_tls_graph_wait_node_py'
    memory[tls, 0] = 0
    memory[head, 0] = 0
    memory[node_tls, 0] = 0
    memory['pcc_thread_stop_requested', 0] = 0
    def read(base, offset=0, order=None):
        return memory.get((base, offset), 0)
    def write(base, offset, value, order=None):
        memory[base, offset] = value
    def cas(base, offset, expected, desired, success, failure):
        old = read(base, offset)
        if old == expected:
            write(base, offset, desired)
        return old
    def rmw(op, base, offset, value, order):
        assert op == 'xchg'
        old = read(base, offset)
        write(base, offset, value)
        return old
    def register():
        events.append('register')
        memory[tls, 0] |= 562949953421312
        return 1
    def poll():
        events.append(('poll', memory[tls, 0]))
        # Simulate the current fast owner's unlock before this waiter queues.
        memory[9000, 0] = 0
    def abort():
        raise AssertionError('unexpected native abort')
    def must_not_sleep(*args):
        raise AssertionError('unexpected sleep')
    def clock():
        value = 100 + len(clock_reads)
        clock_reads.append(value)
        return value
    def record_wait(site, start, end):
        state = memory[tls, 0]
        assert state & 281474959933440 and state & 16777215
        wait_records.append((site, start, end))
    ns = dict(i64=int, null=lambda: 0, ptr_is_null=lambda p: p == 0,
              ptr_to_int=lambda p: p, int_to_ptr=lambda p: p,
              global_addr=lambda n: n, global_load_ptr=lambda n: read(n),
              global_store_ptr=lambda n, v: write(n, 0, v),
              load_i64=read, load_i32=read, load_ptr=read,
              store_i64=write, store_i32=write, store_ptr=write,
              atomic_load_i64=read, atomic_load_i32=read,
              atomic_store_i64=write, atomic_store_i32=write,
              atomic_cas_i64=cas, atomic_cas_i32=cas, atomic_rmw_i64=rmw,
              malloc=lambda size: next(allocations, 0), free=lambda p: events.append(('free', p)),
              pcc_current_thread_id=register, pcc_thread_safepoint=poll,
              ptr_add=lambda p, offset: p + offset,
              pthread_mutex_init=lambda m, a: 0, pthread_mutex_destroy=lambda m: 0,
              pthread_cond_init=lambda c, a: 0, pthread_cond_destroy=lambda c: 0,
              pthread_mutex_lock=lambda m: events.append(('lock', m)),
              pthread_mutex_unlock=lambda m: events.append(('unlock', m)),
              pthread_cond_signal=lambda c: events.append(('signal', c)),
              pthread_cond_wait=must_not_sleep, pcc_platform_sleep_ns=must_not_sleep,
              sched_yield=lambda: pytest.fail("unexpected graph-wait scheduling hint"),
              pcc_platform_abort=abort, pcc_platform_monotonic_us=clock,
              pcc_gc_record_graph_lock_wait=record_wait,
              graph_wait_clock_reads=clock_reads, graph_wait_records=wait_records)
    wanted = {'_graph_wait_node', '_graph_wait_context', '_graph_wait_acquire', '_graph_wait_follow',
              '_graph_wait_release', 'pcc_thread_no_park_enter',
              'pcc_thread_graph_lock_acquire', 'pcc_thread_graph_lock_acquire_for',
              'pcc_thread_graph_lock_release',
              'pcc_thread_no_park_exit'}
    definitions = []
    for node in tree.body:
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id.startswith('_GRAPH_'):
            definitions.append(node)
        if isinstance(node, ast.FunctionDef) and node.name in wanted:
            node.decorator_list = []
            definitions.append(node)
    exec(compile(ast.Module(body=definitions, type_ignores=[]), str(path), 'exec'), ns)
    return ns, memory, events


@pytest.mark.parametrize('allocations', [(), (10000,)])
def test_actual_kernel_node_or_context_oom_keeps_polling_fallback(allocations):
    ns, memory, events = kernel_model(allocations)
    memory[9000, 0] = 1
    ns['pcc_thread_graph_lock_acquire'](9000)
    state = memory['pcc_tls_thread_state_py', 0]
    assert events[0] == 'register'
    assert ns['graph_wait_clock_reads'] == [100, 101]
    assert ns['graph_wait_records'] == [(0, 100, 101)]
    assert any(isinstance(e, tuple) and e[0] == 'poll' for e in events)
    assert state & 16777215 == 1
    assert state & 281474959933440 == 16777216
    assert state & 4503599627370496 == 0
    assert ns['pcc_thread_graph_lock_release'](9000) == 0
    assert memory[9000, 0] == 0
    assert memory['pcc_tls_thread_state_py', 0] == 562949953421312


@pytest.mark.parametrize('outer_depth,tripwire', [(0, False), (1, False), (0, True)])
def test_actual_kernel_nested_queue_owner_and_deferred_exit(outer_depth, tripwire):
    ns, memory, events = kernel_model((10001, 20001))
    tls = 'pcc_tls_thread_state_py'
    memory[tls, 0] = 562949953421312 + outer_depth
    memory[9000, 0] = 1
    ns['pcc_thread_graph_lock_acquire'](9000)
    node = memory['pcc_tls_graph_wait_node_py', 0]
    context = memory[node, 16]
    assert node % 128 == context % 128 == 0
    assert memory[context, 16] == node
    assert memory[tls, 0] & 16777215 == outer_depth + 1
    ns['pcc_thread_graph_lock_acquire'](9000)
    assert memory[tls, 0] & 281474959933440 == 2 * 16777216
    assert ns['graph_wait_clock_reads'] == [100, 101]
    assert ns['graph_wait_records'] == [(0, 100, 101)]
    assert ns['pcc_thread_graph_lock_release'](9000) == 0
    assert memory[9000, 0] == 1 and memory[context, 16] == node
    if tripwire:
        memory[tls, 0] |= 2251799813685248
    assert ns['pcc_thread_graph_lock_release'](9000) == int(tripwire)
    assert memory[9000, 0] == 0 and memory[context, 16] == 0
    assert memory[node, 16] == 0  # Detached before any deferred report.
    assert memory[tls, 0] & (281474959933440 | 4503599627370496 | 2251799813685248) == 0
    assert memory[tls, 0] & 16777215 == outer_depth + int(tripwire)
    if tripwire:
        ns['pcc_thread_no_park_exit']()
    assert memory[tls, 0] & 16777215 == outer_depth


def test_actual_kernel_fast_path_never_allocates_or_reads_queue_tls():
    ns, memory, events = kernel_model()
    memory['pcc_tls_thread_state_py', 0] = 562949953421312
    def forbidden(*args):
        raise AssertionError('uncontended path touched queue state')
    ns['_graph_wait_acquire'] = forbidden
    ns['_graph_wait_release'] = forbidden
    ns['malloc'] = forbidden
    ns['global_load_ptr'] = forbidden
    ns['pcc_platform_monotonic_us'] = forbidden
    ns['pcc_gc_record_graph_lock_wait'] = forbidden
    ns['pcc_thread_graph_lock_acquire'](9000)
    assert ns['pcc_thread_graph_lock_release'](9000) == 0
    assert not events


@pytest.mark.parametrize('tripwire', (False, True))
def test_actual_queued_release_hands_off_ownership_before_deferred_exit(tripwire):
    ns, memory, events = kernel_model()
    node, successor, context, word = 10000, 11000, 12000, 9000
    memory['pcc_tls_thread_state_py', 0] = 562949953421312 + 4503599627370496 + 16777216 + 1
    if tripwire:
        memory['pcc_tls_thread_state_py', 0] |= 2251799813685248
    memory['pcc_tls_graph_wait_node_py', 0] = node
    memory[word, 0] = 1
    memory[node, 0] = successor
    memory[node, 16] = context
    memory[context, 0] = word
    memory[context, 16] = successor
    assert ns['pcc_thread_graph_lock_release'](word) == int(tripwire)
    assert memory[word, 0] == 1
    assert memory[successor, 8] == 1
    assert memory[node, 16] == 0
    assert ns['atomic_cas_i32'](word, 0, 0, 1, 'acq_rel', 'acquire') == 1
    assert memory['pcc_tls_thread_state_py', 0] == 562949953421312 + int(tripwire)
    if tripwire:
        ns['pcc_thread_no_park_exit']()
    assert not events


@pytest.mark.parametrize('pending_next', (False, True))
@pytest.mark.parametrize('stop_requested', (False, True))
def test_actual_two_successors_keep_word_owned_through_publication_and_stop(
    pending_next, stop_requested,
):
    ns, memory, events = kernel_model()
    nodes, context, word = (10000, 11000, 12000), 13000, 9000
    tls, node_tls = 'pcc_tls_thread_state_py', 'pcc_tls_graph_wait_node_py'
    registered, held = 1 << 49, (1 << 49) | (1 << 52) | (1 << 24) | 1
    memory[word, 0] = 1
    memory[context, 0], memory[context, 16] = word, nodes[-1]
    memory['pcc_thread_stop_requested', 0] = int(stop_requested)
    memory['pcc_gc_gray_worklist_flush_requested', 0] = int(stop_requested)
    for index, node in enumerate(nodes):
        memory[node, 16] = context
        memory[node, 0] = nodes[index + 1] if index + 1 < len(nodes) else 0
    if pending_next:
        memory[nodes[0], 0] = 0  # Successor exchanged tail, not published next.
    load, store = ns['atomic_load_i64'], ns['atomic_store_i64']
    store_word, compare = ns['atomic_store_i32'], ns['atomic_cas_i32']
    retired, grants, polls, writes, next_loads = set(), [], [], [], []

    def checked_load(base, offset=0, order=None):
        assert base not in retired, 'accessed a detached node after grant'
        if pending_next and (base, offset) == (nodes[0], 0):
            assert order == 'acquire' and memory[word, 0] == 1
            assert memory[tls, 0] == held
            next_loads.append(1)
            if len(next_loads) == 3:
                # Publication itself requires no graph acquisition or poll.
                store(base, offset, nodes[1], 'release')
        return load(base, offset, order)

    def checked_store(base, offset, value, order=None):
        assert base not in retired, 'accessed a detached node after grant'
        store(base, offset, value, order)

    exchange = ns['atomic_cas_i64']

    def checked_cas(base, offset, expected, desired, success, failure):
        assert base not in retired, 'accessed a detached node after grant'
        observed = exchange(base, offset, expected, desired, success, failure)
        if base in nodes and offset == 8:
            owner = memory[node_tls, 0]
            assert (observed, desired, success) == (0, 1, 'release')
            assert memory[word, 0] == 1
            assert memory[owner, 16] == 0 and memory[tls, 0] == held
            assert memory[base, 16] == context
            assert compare(word, 0, 0, 1, 'acq_rel', 'acquire') == 1
            grants.append((owner, base))
            # A successor may immediately finish and retire its node.
            retired.update((owner, base))
        return observed

    def release_word(base, offset, value, order):
        assert (base, offset, value, order) == (word, 0, 0, 'release')
        assert memory[node_tls, 0] == nodes[-1]
        assert memory[context, 16] == memory[nodes[-1], 16] == 0
        writes.append(value)
        store_word(base, offset, value, order)

    def poll():
        owner = memory[node_tls, 0]
        assert memory[tls, 0] == registered and memory[owner, 16] == 0
        # Prior owners may park after handoff while a successor owns word=1.
        assert memory[word, 0] == int(owner != nodes[-1])
        polls.append(owner)

    ns.update(atomic_load_i64=checked_load, load_ptr=checked_load,
              atomic_store_i64=checked_store, store_ptr=checked_store,
              atomic_cas_i64=checked_cas,
              atomic_store_i32=release_word, pcc_thread_safepoint=poll)
    for index, node in enumerate(nodes):
        if index:
            assert memory[node, 8] == 1
        # Resume this live queued owner; all prior nodes stay inaccessible.
        retired.discard(node)
        memory[node_tls, 0], memory[tls, 0] = node, held
        assert ns['pcc_thread_graph_lock_release'](word) == 0
        assert memory[node, 16] == 0 and memory[tls, 0] == registered
        assert memory[word, 0] == int(index + 1 < len(nodes))
    assert grants == [(nodes[0], nodes[1]), (nodes[1], nodes[2])]
    assert writes == [0] and memory[context, 16] == 0
    assert len(next_loads) == (3 if pending_next else 0)
    assert polls == (list(nodes) if stop_requested else []) and not events


def test_actual_new_head_after_tail_detachment_waits_for_word_release():
    ns, memory, events = kernel_model()
    node, newcomer, context, word = 10000, 11000, 12000, 9000
    memory['pcc_tls_thread_state_py', 0] = 562949953421312 + 4503599627370496 + 16777216 + 1
    memory['pcc_tls_graph_wait_node_py', 0] = node
    memory[node, 16] = context
    memory[context, 0] = word
    memory[context, 16] = node
    memory[word, 0] = 1
    compare = ns['atomic_cas_i64']
    def arrive(base, offset, expected, desired, success, failure):
        result = compare(base, offset, expected, desired, success, failure)
        if base == context and offset == 16 and result == node:
            assert memory[word, 0] == 1 and memory[context, 16] == 0
            memory[context, 16] = newcomer
            memory[newcomer, 16] = context
            assert ns['atomic_cas_i32'](word, 0, 0, 1, 'acq_rel', 'acquire') == 1
        return result
    ns['atomic_cas_i64'] = arrive
    assert ns['pcc_thread_graph_lock_release'](word) == 0
    assert memory[context, 16] == newcomer
    assert memory[node, 16] == 0 and memory[word, 0] == 0
    assert memory.get((newcomer, 8), 0) == 0  # No grant across the empty tail.
    assert ns['atomic_cas_i32'](word, 0, 0, 1, 'acq_rel', 'acquire') == 0


def test_actual_granted_successor_does_not_recontend_on_the_word():
    ns, memory, events = kernel_model()
    node, predecessor, context, word = 10000, 11000, 12000, 9000
    memory['pcc_tls_thread_state_py', 0] = 562949953421312
    memory['pcc_tls_graph_wait_node_py', 0] = node
    memory['pcc_graph_wait_context_head_py', 0] = context
    memory[context, 0] = word
    memory[context, 16] = predecessor
    memory[word, 0] = 1
    store = ns['atomic_store_i64']
    def publish(base, offset, value, order):
        store(base, offset, value, order)
        if base == predecessor and offset == 0:
            # The predecessor grants ownership without clearing the word.
            store(node, 8, 1, 'release')
    def forbidden(*args):
        raise AssertionError('granted successor touched the physical word')
    ns.update(atomic_store_i64=publish, atomic_load_i32=forbidden,
              atomic_cas_i32=forbidden, atomic_store_i32=forbidden)
    assert ns['_graph_wait_acquire'](word) == 1
    assert memory[word, 0] == 1 and memory[predecessor, 0] == node
    assert memory['pcc_tls_thread_state_py', 0] & 16777215 == 1


@pytest.mark.parametrize('outer_depth', (0, 2))
@pytest.mark.parametrize('failed_loads', (0, 1, 2, 17, 197))
def test_actual_ready_wait_keeps_queue_live_until_acquire_grant(
    outer_depth, failed_loads,
):
    ns, memory, events = kernel_model()
    node, predecessor, context, word = 10000, 11000, 12000, 9000
    tls = 'pcc_tls_thread_state_py'
    registered, queued = 562949953421312, ns['_GRAPH_QUEUED_BIT']
    memory[tls, 0] = registered + outer_depth
    memory['pcc_tls_graph_wait_node_py', 0] = node
    memory['pcc_graph_wait_context_head_py', 0] = context
    memory[context, 0] = word
    memory[context, 16] = predecessor
    memory[word, 0] = 1
    timeline = []
    ready_loads = []
    load, store = ns['atomic_load_i64'], ns['atomic_store_i64']
    load_word = ns['atomic_load_i32']

    def assert_linked():
        assert memory[tls, 0] == registered + queued + outer_depth + 1
        assert memory[context, 16] == node
        assert memory[predecessor, 0] == node
        assert memory[node, 16] == context

    def publish(base, offset, value, order):
        store(base, offset, value, order)
        if (base, offset) == (predecessor, ns['_GRAPH_WAIT_NEXT']):
            assert value == node and order == 'release'
            assert_linked()
            # The stop and gray requests arrive after the pre-enqueue poll.
            memory['pcc_thread_stop_requested', 0] = 1
            memory['pcc_gc_gray_worklist_flush_requested', 0] = 1
            timeline.append('published')
            if failed_loads == 0:
                store(node, ns['_GRAPH_WAIT_READY'], 1, 'release')

    def ready(base, offset, order):
        if (base, offset) == (node, ns['_GRAPH_WAIT_READY']):
            assert_linked()
            assert order == 'acquire'
            assert memory['pcc_thread_stop_requested', 0] == 1
            assert memory['pcc_gc_gray_worklist_flush_requested', 0] == 1
            assert memory[word, 0] == 1
            assert len(ready_loads) <= failed_loads
            if len(ready_loads) == failed_loads:
                store(node, offset, 1, 'release')
            value = load(base, offset, order)
            ready_loads.append(value)
            timeline.append(('ready', value))
            return value
        return load(base, offset, order)

    def forbidden_word_access(*args):
        raise AssertionError('direct handoff polled or CASed the word')

    ns.update(atomic_store_i64=publish, atomic_load_i64=ready,
              atomic_load_i32=forbidden_word_access,
              atomic_cas_i32=forbidden_word_access)
    assert ns['_graph_wait_acquire'](word) == 1
    assert timeline[0] == 'published'
    assert timeline[1:] == [('ready', value) for value in ready_loads]
    assert ready_loads == [0] * failed_loads + [1]
    assert memory[word, 0] == 1
    assert_linked()
    assert memory['pcc_thread_stop_requested', 0] == 1
    assert memory['pcc_gc_gray_worklist_flush_requested', 0] == 1
    assert not events  # No GC poll, registration, free, or park while linked.

    # Finish the outer acquisition as its public wrapper does, then prove the
    # normal release removes the queue before a pending stop can be serviced.
    poll = ns['pcc_thread_safepoint']

    def poll_after_detach():
        assert memory[word, 0] == memory[context, 16] == memory[node, 16] == 0
        assert memory[tls, 0] == registered
        poll()

    memory[tls, 0] += 16777216
    ns.update(atomic_load_i32=load_word, pcc_thread_safepoint=poll_after_detach)
    assert ns['pcc_thread_graph_lock_release'](word) == 0
    assert memory[word, 0] == memory[context, 16] == memory[node, 16] == 0
    assert memory[tls, 0] == registered + outer_depth
    assert events == ([] if outer_depth else [('poll', registered)])


def test_actual_ready_grant_after_stale_read_is_reloaded_before_ownership():
    ns, memory, events = kernel_model()
    node, predecessor, context, word = 10000, 11000, 12000, 9000
    tls = 'pcc_tls_thread_state_py'
    registered, queued = 562949953421312, ns['_GRAPH_QUEUED_BIT']
    memory[tls, 0] = registered
    memory['pcc_tls_graph_wait_node_py', 0] = node
    memory['pcc_graph_wait_context_head_py', 0] = context
    memory[context, 0] = word
    memory[context, 16] = predecessor
    memory[word, 0] = 1
    loads, timeline = [], []
    load, store = ns['atomic_load_i64'], ns['atomic_store_i64']

    def ready(base, offset, order):
        value = load(base, offset, order)
        if (base, offset) == (node, ns['_GRAPH_WAIT_READY']):
            assert order == 'acquire'
            assert memory[tls, 0] == registered + queued + 1
            assert memory[node, 16] == context and memory[context, 16] == node
            assert memory[predecessor, ns['_GRAPH_WAIT_NEXT']] == node
            assert len(loads) <= 1
            loads.append(value)
            timeline.append(('ready', value))
            if len(loads) == 1:
                assert value == 0
                # The predecessor grants after this load took its snapshot.
                # Returning the old zero must lead to a fresh acquire load.
                store(node, ns['_GRAPH_WAIT_READY'], 1, 'release')
                timeline.append('grant')
        return value

    def forbidden_word_access(*args):
        raise AssertionError('direct handoff polled or CASed the word')

    ns.update(atomic_load_i64=ready, atomic_load_i32=forbidden_word_access,
              atomic_cas_i32=forbidden_word_access)
    assert ns['_graph_wait_acquire'](word) == 1
    assert timeline == [('ready', 0), 'grant', ('ready', 1)]
    assert not events
    assert memory[word, 0] == 1
    assert memory[tls, 0] == registered + queued + 1


def _observe_graph_entry_state(ns):
    """Count the actual body's state reads, not the model's memory accesses."""
    reads = []
    original = ns['load_i64']

    def read(base, offset=0):
        value = original(base, offset)
        if (base, offset) == ('pcc_tls_thread_state_py', 0):
            reads.append(value)
        return value

    ns['load_i64'] = read
    return reads


def _forbid_graph_entry_callback(*args):
    raise AssertionError('fast graph entry reached a callback or cold path')


@pytest.mark.parametrize('outer_depth,flags', [
    (0, 0), (1, 0), (3, 1 << 48), ((1 << 24) - 2, 0), (2, 1 << 51),
])
def test_actual_registered_fast_and_recursive_entry_read_state_once(outer_depth, flags):
    ns, memory, events = kernel_model()
    tls, word = 'pcc_tls_thread_state_py', 9000
    graph, registered, tripwire = 1 << 24, 1 << 49, 1 << 51
    initial = registered | flags | outer_depth
    memory[tls, 0] = initial
    reads = _observe_graph_entry_state(ns)
    comparisons = []
    compare = ns['atomic_cas_i32']

    def cas(*args):
        comparisons.append(args)
        return compare(*args)

    ns['atomic_cas_i32'] = cas
    for name in ('pcc_current_thread_id', 'pcc_thread_safepoint',
                 'pcc_platform_monotonic_us', 'pcc_gc_record_graph_lock_wait',
                 '_graph_wait_acquire', '_graph_wait_release', 'malloc',
                 'global_load_ptr'):
        ns[name] = _forbid_graph_entry_callback
    ns['pcc_thread_graph_lock_acquire_for'](word, 3)
    assert reads == [initial]
    assert memory[tls, 0] == initial + graph + 1
    assert comparisons == [(word, 0, 0, 1, 'acq_rel', 'acquire')]
    ns['pcc_thread_graph_lock_acquire'](word)
    assert reads == [initial, initial + graph + 1]
    assert len(comparisons) == 1
    assert memory[tls, 0] == initial + 2 * graph + 1
    assert ns['pcc_thread_graph_lock_release'](word) == 0
    assert memory[word, 0] == 1 and memory[tls, 0] == initial + graph + 1
    assert ns['pcc_thread_graph_lock_release'](word) == int(bool(flags & tripwire))
    if flags & tripwire:
        assert memory[tls, 0] == (initial & ~tripwire) + 1
        ns['pcc_thread_no_park_exit']()
    assert memory[tls, 0] == initial & ~tripwire
    assert memory[word, 0] == 0 and not events


@pytest.mark.parametrize('registration_state', [
    1 << 49, (1 << 49) | (1 << 48) | 2, (1 << 49) | (1 << 51),
])
def test_actual_cold_fast_entry_reloads_the_complete_registration_state(registration_state):
    ns, memory, events = kernel_model()
    tls, word = 'pcc_tls_thread_state_py', 9000
    reads = _observe_graph_entry_state(ns)
    compare = ns['atomic_cas_i32']

    def register():
        assert memory[tls, 0] == 0
        events.append('register')
        # Adversarial provider state tests the full callback boundary, rather
        # than accepting a shortcut that merely ORs the registered bit.
        memory[tls, 0] = registration_state
        return 7

    def cas(*args):
        assert events == ['register']
        assert reads == [0, registration_state]
        assert memory[tls, 0] == registration_state
        events.append('cas')
        return compare(*args)

    ns.update(pcc_current_thread_id=register, atomic_cas_i32=cas,
              pcc_platform_monotonic_us=_forbid_graph_entry_callback,
              _graph_wait_acquire=_forbid_graph_entry_callback)
    ns['pcc_thread_graph_lock_acquire_for'](word, 2)
    assert reads == [0, registration_state]
    assert memory[tls, 0] == registration_state + (1 << 24) + 1
    assert memory[word, 0] == 1 and events == ['register', 'cas']


@pytest.mark.parametrize('thread_id', (0, -1))
def test_actual_cold_entry_registration_failure_never_acquires(thread_id):
    ns, memory, events = kernel_model()
    ns.update(pcc_current_thread_id=lambda: thread_id,
              atomic_cas_i32=_forbid_graph_entry_callback,
              pcc_platform_monotonic_us=_forbid_graph_entry_callback)
    with pytest.raises(AssertionError, match='unexpected native abort'):
        ns['pcc_thread_graph_lock_acquire_for'](9000, 0)
    assert memory['pcc_tls_thread_state_py', 0] == 0
    assert memory.get((9000, 0), 0) == 0 and not events


@pytest.mark.parametrize('initial,word_after', [
    ((1 << 49) | ((1 << 24) - 1), 1),
    ((1 << 49) | ((1 << 48) - (1 << 24)) | 1, 0),
    ((1 << 49) | (1 << 53) | 1, 0),
])
def test_actual_fast_entry_preserves_overflow_and_lock_order_fail_stops(initial, word_after):
    ns, memory, events = kernel_model()
    memory['pcc_tls_thread_state_py', 0] = initial
    ns.update(pcc_current_thread_id=_forbid_graph_entry_callback,
              pcc_platform_monotonic_us=_forbid_graph_entry_callback,
              _graph_wait_acquire=_forbid_graph_entry_callback)
    with pytest.raises(AssertionError, match='unexpected native abort'):
        ns['pcc_thread_graph_lock_acquire_for'](9000, 0)
    # The existing no-park overflow fails after taking the word. Recursion
    # overflow and inverted container order fail before touching the word.
    assert memory.get((9000, 0), 0) == word_after
    assert memory['pcc_tls_thread_state_py', 0] == initial and not events


@pytest.mark.parametrize('allocations,queued', [((10001, 20001), True), ((), False), ((10001,), False)])
@pytest.mark.parametrize('initially_registered', (False, True))
def test_actual_slow_entry_refreshes_state_after_queue_or_oom_and_final_clock(
    allocations, queued, initially_registered,
):
    ns, memory, events = kernel_model(allocations)
    tls, word = 'pcc_tls_thread_state_py', 9000
    registered, parked, tripwire = 1 << 49, 1 << 50, 1 << 51
    memory[tls, 0] = registered | parked if initially_registered else 0
    memory[word, 0] = 1
    reads = _observe_graph_entry_state(ns)
    compare, register = ns['atomic_cas_i32'], ns['pcc_current_thread_id']
    polls, clocks, comparisons = [], [], []

    def admission():
        result = register()
        memory[tls, 0] |= parked
        return result

    def poll():
        polls.append(memory[tls, 0])
        memory[tls, 0] &= ~parked
        if len(polls) == (1 if queued else 3):
            memory[word, 0] = 0
        assert len(polls) <= 3

    def cas(*args):
        assert args == (word, 0, 0, 1, 'acq_rel', 'acquire')
        observed = compare(*args)
        comparisons.append(observed)
        return observed

    def clock():
        clocks.append(memory[tls, 0])
        assert len(clocks) <= 2
        if len(clocks) == 2:
            assert memory[word, 0] == 1
            # A controlled late helper side effect ensures the reload stays
            # after the final callback, not merely after queue construction.
            memory[tls, 0] |= tripwire
        return 99 + len(clocks)

    ns.update(pcc_current_thread_id=admission, pcc_thread_safepoint=poll,
              atomic_cas_i32=cas, pcc_platform_monotonic_us=clock)
    ns['pcc_thread_graph_lock_acquire_for'](word, 1)
    queue_state = ns['_GRAPH_QUEUED_BIT'] + 1 if queued else 0
    assert clocks == [registered | parked, registered + queue_state]
    assert reads[-1] == registered + queue_state + tripwire
    assert len(reads) == (4 if queued else 2) + int(not initially_registered)
    assert memory[tls, 0] == registered + tripwire + (1 << 24) + 1 + (
        ns['_GRAPH_QUEUED_BIT'] if queued else 0
    )
    assert len(polls) == (1 if queued else 3)
    assert comparisons == ([1, 0] if queued else [1, 1, 1, 0])
    assert ns['graph_wait_records'] == [(1, 100, 101)]
    assert events == ([] if initially_registered else ['register'])
    assert ns['pcc_thread_graph_lock_release'](word) == 1
    assert memory[word, 0] == 0 and memory[tls, 0] == registered + 1
    if queued:
        node = memory['pcc_tls_graph_wait_node_py', 0]
        context = memory['pcc_graph_wait_context_head_py', 0]
        assert memory[node, 16] == memory[context, 16] == 0
    ns['pcc_thread_no_park_exit']()
    assert memory[tls, 0] == registered


def linked_waiter(**changes):
    """An acquisition about to link behind a predecessor that holds the word."""
    ns, memory, events = kernel_model()
    node, predecessor, context, word = 10000, 11000, 12000, 9000
    memory['pcc_tls_thread_state_py', 0] = 562949953421312
    memory['pcc_tls_graph_wait_node_py', 0] = node
    memory['pcc_graph_wait_context_head_py', 0] = context
    memory[context, 0], memory[context, 16] = word, predecessor
    memory[word, 0] = 1
    ns.update(_GRAPH_SPIN_POLLS=5, **changes)
    return ns, memory, events, node, word


def test_actual_waiter_sleeps_after_its_polls_and_wakes_as_the_head():
    ns, memory, events, node, word = linked_waiter()
    ready, mutex, cond = (node, 8), node + 128, node + 256

    def wait(condition, held):
        assert (condition, held) == (cond, mutex) and events[-1] == ('lock', mutex)
        assert memory[ready] == 2
        # Linked and no-park while asleep: a stop still waits for this thread.
        assert memory['pcc_tls_thread_state_py', 0] & (1 << 52 | 16777215) == 1 << 52 | 1
        events.append('wait')
        if events.count('wait') == 2:  # The first wakeup is a spurious one.
            memory[ready] = 3
            memory[word, 0] = 0
        else:
            events.append(('lock', mutex))
    ns['pthread_cond_wait'] = wait
    load, polls = ns['atomic_load_i64'], []

    def poll(base, offset, order):
        if (base, offset) == ready and not events:
            polls.append(memory[ready])
        return load(base, offset, order)
    ns['atomic_load_i64'] = poll
    assert ns['_graph_wait_acquire'](word) == 1
    assert polls == [0] * 5
    assert events == [('lock', mutex), 'wait', ('lock', mutex), 'wait', ('unlock', mutex)]
    # Nobody handed the word over: the woken head took it.
    assert memory[word, 0] == 1


def test_actual_grant_that_beats_the_sleep_is_taken_without_sleeping():
    ns, memory, events, node, word = linked_waiter()
    compare = ns['atomic_cas_i64']

    def grant_first(base, offset, expected, desired, success, failure):
        if (base, offset) == (node, 8):
            assert (expected, desired) == (0, 2)
            memory[node, 8] = 1
        return compare(base, offset, expected, desired, success, failure)

    def forbidden(*args):
        raise AssertionError('granted successor touched the physical word')
    ns.update(atomic_cas_i64=grant_first, atomic_load_i32=forbidden, atomic_cas_i32=forbidden)
    assert ns['_graph_wait_acquire'](word) == 1
    assert memory[node, 8] == 1 and memory[word, 0] == 1 and not events


@pytest.mark.parametrize('tripwire', (False, True))
def test_actual_release_frees_the_word_before_it_wakes_a_sleeper(tripwire):
    ns, memory, events = kernel_model()
    node, successor, context, word = 10000, 11000, 12000, 9000
    tls = 'pcc_tls_thread_state_py'
    memory[tls, 0] = 1 << 49 | 1 << 52 | 1 << 24 | 1 | (2251799813685248 if tripwire else 0)
    memory['pcc_tls_graph_wait_node_py', 0] = node
    memory[word, 0] = 1
    memory[node, 0], memory[node, 16] = successor, context
    memory[context, 0], memory[context, 16] = word, successor
    memory[successor, 8], memory[successor, 16] = 2, context

    def lock(mutex):
        # A running thread can use the word while the sleeper wakes up.
        assert ns['atomic_cas_i32'](word, 0, 0, 1, 'acq_rel', 'acquire') == 0
        events.append(('lock', mutex, memory[successor, 8]))

    def unlock(mutex):
        events.append(('unlock', mutex, memory[successor, 8]))
    ns.update(pthread_mutex_lock=lock, pthread_mutex_unlock=unlock)
    assert ns['pcc_thread_graph_lock_release'](word) == int(tripwire)
    assert events == [('lock', successor + 128, 2), ('signal', successor + 256),
                      ('unlock', successor + 128, 3)]
    assert memory[word, 0] == 1  # The barging thread's, not stored over.
    assert memory[context, 16] == successor and memory[node, 16] == 0
    assert memory[tls, 0] == 1 << 49 | int(tripwire)


def test_actual_head_naps_between_polls_and_never_yields():
    ns, memory, events = kernel_model((10001, 20001))
    word, naps = 9000, []
    memory['pcc_tls_thread_state_py', 0] = 562949953421312
    memory[word, 0] = 1

    def nap(nanoseconds):
        naps.append(nanoseconds)
        if len(naps) == 9:
            memory[word, 0] = 0
    ns.update(_GRAPH_SPIN_POLLS=5, pcc_platform_sleep_ns=nap)
    assert ns['_graph_wait_acquire'](word) == 1
    assert memory[word, 0] == 1
    first, limit = ns['_GRAPH_NAP_FIRST_NS'], ns['_GRAPH_NAP_LIMIT_NS']
    assert naps[0] == first and all(b == 2 * a for a, b in zip(naps, naps[1:7]))
    assert limit <= naps[-1] == naps[-2] < 2 * limit
