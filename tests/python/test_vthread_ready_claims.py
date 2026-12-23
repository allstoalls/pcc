"""Execute the runtime's ready-entry ownership transitions at publication edges.

The scheduler mutex still serializes the production queues. These deterministic
interleavings check the CAS protocol needed before splitting that mutex: a
consumer may run as soon as the node becomes visible, and another publisher
must not overwrite its claim. Native carrier/GC tests cover the emitted route.
"""

from __future__ import annotations

import ast
import threading
from pathlib import Path

import pytest


SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_virtual_thread_runtime.py"
VTHREAD_TYPE = 113
STATE = 32
RUN_MARK = 40


class Cell:
    def __init__(self, fields=None):
        self.fields = dict(fields or {})
        self.references = 0
        self.alive = True


class Model:
    def __init__(self):
        self.head = Cell()
        self.tail = Cell()
        self.io_head = Cell()
        self.io_tail = Cell()
        self.count = Cell({0: 0})
        self.released = []
        self.events = []
        self.visible = None
        self.allocation_fails = False
        self.registration_fails = False
        self.freed = []
        self.on_lock = None
        self.namespace = {
            "atomic_cas_i64": self.cas,
            "atomic_load_i64": lambda cell, offset, order: self.load(cell, offset),
            "atomic_store_i64": self.atomic_store,
            "atomic_fence": self.fence,
            "load_i64": self.load,
            "load_i32": self.load,
            "load_ptr": self.load,
            "store_ptr": self.store,
            "store_i64": self.store,
            "null": lambda: None,
            "ptr_is_null": lambda value: value is None,
            "ptr_eq": lambda left, right: left is right,
            "is_tagged_int": lambda value: False,
            "global_addr": self.global_slot,
            "_counter_add": self.add,
            "_ready_alloc": lambda: None if self.allocation_fails else Cell(),
            "pcc_gc_scheduler_root_register_handle": self.register,
            "pcc_gc_store_root": lambda slot, value: self.store(slot, 0, value),
            "pcc_gc_load_ptr": lambda owner, slot: self.load(slot, 0),
            "pcc_gc_take_slot": self.take_slot,
            "_ready_release": self.release,
            "_join_release": self.release,
            "free": self.freed.append,
            "py_incref": lambda value: self.retain(value, 1),
            "py_decref": lambda value: self.retain(value, -1),
            "_push_ready_node": self.push,
            "_queue_push": self.push_into,
            "_io_ready_push": lambda node: self.push_into(self.io_head, self.io_tail, node),
            "_scheduler_signal": lambda: self.events.append(("signal",)),
            "_scheduler_lock": self.lock,
            "_scheduler_unlock": lambda: self.events.append(("unlock",)),
            "_effect": lambda *event: self.events.append(event),
            "PY_TYPE_VIRTUAL_THREAD": VTHREAD_TYPE,
        }
        names = {"_enqueue", "_make_ready", "_publish_ready_node", "_ready_commit", "_ready_reserve", "_dequeue_from", "_step_finished",
                 "_ready_node_take", "_join_wake_all", "_pooled_node_root", "_pooled_node_dispose"}
        nodes = [node for node in ast.parse(SOURCE.read_text()).body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
        assert {node.name for node in nodes} == names
        exec(compile(ast.Module(nodes, type_ignores=[]), str(SOURCE), "exec"), self.namespace)

    @staticmethod
    def thread(state=1, mark=0):
        return Cell({8: VTHREAD_TYPE, STATE: state, RUN_MARK: mark})

    @staticmethod
    def node(thread):
        return Cell({0: thread, 8: None})

    @staticmethod
    def load(cell, offset):
        assert cell.alive, "read after the published task was freed"
        return cell.fields.get(offset)

    @staticmethod
    def store(cell, offset, value):
        assert cell.alive, "write after the published task was freed"
        cell.fields[offset] = value

    def global_slot(self, name):
        if name == "pcc_vthread_io_ready_head_py":
            return self.io_head
        if name == "pcc_vthread_io_ready_tail_py":
            return self.io_tail
        assert name == "pcc_vthread_ready_count_py"
        return self.count

    def cas(self, cell, offset, expected, replacement, success, failure):
        assert (success, failure) == ("acq_rel", "acquire")
        previous = self.load(cell, offset)
        if previous == expected:
            self.store(cell, offset, replacement)
        return previous

    def atomic_store(self, cell, offset, value, order):
        assert order == "release"
        self.store(cell, offset, value)

    @staticmethod
    def fence(order):
        assert order == "seq_cst"

    def add(self, cell, delta):
        value = self.load(cell, 0) + delta
        assert value >= 0, "visible node was not counted before its consumer"
        self.store(cell, 0, value)
        return value

    def register(self, node):
        return None if self.registration_fails else node

    def take_slot(self, node):
        # This model counts references after transfer out of a scheduler
        # root. A registered slot itself is not part of that count.
        value = self.load(node, 0)
        self.store(node, 0, None)
        if value is not None:
            self.retain(value, 1)
        return value

    def release(self, node):
        assert node not in self.released, "scheduler root retired twice"
        self.released.append(node)

    @staticmethod
    def retain(value, delta):
        value.references += delta
        assert value.references >= 0

    def push(self, node):
        self.push_into(self.head, self.tail, node)

    def push_into(self, head_slot, tail_slot, node):
        tail = self.load(tail_slot, 0)
        if tail is None:
            self.store(head_slot, 0, node)
        else:
            self.store(tail, 8, node)
        self.store(node, 8, None)
        self.store(tail_slot, 0, node)
        if self.visible:
            callback, self.visible = self.visible, None
            callback()

    def lock(self):
        self.events.append(("lock",))
        if self.on_lock:
            callback, self.on_lock = self.on_lock, None
            callback()
        return 0

    def publish(self, thread, node=None):
        self.namespace["_publish_ready_node"](thread, node or self.node(thread))

    def pop(self):
        return self.namespace["_dequeue_from"](self.head, self.tail)

    def finish(self, thread):
        return self.namespace["_step_finished"](thread)


@pytest.mark.parametrize("entrypoint", ["_enqueue", "_publish_ready_node"])
def test_publisher_cannot_overwrite_an_immediate_consumers_running_claim(entrypoint):
    model = Model()
    thread = model.thread()
    observed = []

    def consume():
        assert thread.fields[RUN_MARK] == 1
        assert model.count.fields[0] == 1
        observed.append(model.pop())

    model.visible = consume
    if entrypoint == "_enqueue":
        assert model.namespace[entrypoint](thread) == 0
    else:
        model.publish(thread)
    assert observed == [thread]
    assert thread.fields[STATE] == 2
    assert thread.fields[RUN_MARK] == 2
    assert model.count.fields[0] == 0
    assert thread.references == 1
    assert len(model.released) == 1


def test_io_ready_publication_keeps_root_and_count_before_immediate_consumer():
    model = Model()
    thread = model.thread(state=3)
    node = model.node(thread)
    observed = []

    def consume():
        assert model.count.fields[0] == 1
        observed.append(model.namespace["_dequeue_from"](model.io_head, model.io_tail))

    model.visible = consume
    model.namespace["_ready_commit"](thread, node, 1)
    assert observed == [thread]
    assert thread.fields[STATE] == thread.fields[RUN_MARK] == 2
    assert model.count.fields[0] == 0
    assert thread.references == 1
    assert model.released == [node]
    assert model.pop() is None


def test_io_wakeup_of_running_owner_defers_to_existing_step_barrier():
    model = Model()
    thread = model.thread(state=3, mark=2)
    node = model.node(thread)
    model.namespace["_ready_commit"](thread, node, 1)
    assert thread.fields[STATE] == 1 and thread.fields[RUN_MARK] == 2
    assert model.count.fields[0] == 0
    assert model.io_head.fields.get(0) is None
    assert model.released == [node]
    model.finish(thread)
    assert model.pop() is thread
    assert model.pop() is None
    assert model.count.fields[0] == 0


def test_duplicate_publisher_retires_only_its_unpublished_root():
    model = Model()
    thread = model.thread()
    first, duplicate = model.node(thread), model.node(thread)
    model.visible = lambda: model.publish(thread, duplicate)
    model.publish(thread, first)
    assert model.released == [duplicate]
    assert model.count.fields[0] == 1
    assert model.pop() is thread
    assert model.pop() is None
    assert model.released == [duplicate, first]
    assert model.count.fields[0] == 0


@pytest.mark.parametrize("mark", [1, 2])
def test_publishing_a_queued_or_running_thread_does_not_replace_its_claim(mark):
    model = Model()
    thread = model.thread(mark=mark)
    node = model.node(thread)
    model.publish(thread, node)
    assert thread.fields[RUN_MARK] == mark
    assert model.count.fields[0] == 0
    assert model.released == [node]
    assert model.pop() is None
    assert ("signal",) not in model.events


@pytest.mark.parametrize("state, mark", [(1, 0), (1, 2), (2, 2), (3, 1), (4, 1)])
def test_stale_entry_does_not_resume_or_erase_another_carriers_claim(state, mark):
    model = Model()
    thread = model.thread(state=state, mark=mark)
    node = model.node(thread)
    model.count.fields[0] = 1
    model.push(node)
    assert model.pop() is None
    assert thread.fields[STATE] == state
    assert thread.fields[RUN_MARK] == (0 if mark == 1 else mark)
    assert thread.references == 0
    assert model.count.fields[0] == 0
    assert model.released == [node]


def test_step_exit_publishes_the_wakeup_left_on_its_running_thread():
    model = Model()
    thread = model.thread(state=1, mark=2)
    assert model.finish(thread) == 0
    assert model.events.index((1, 0, 1, -1)) < model.events.index(("lock",))
    assert model.events.index(("lock",)) < model.events.index((3, 0, 0, 1))
    assert thread.fields[RUN_MARK] == 1
    assert model.count.fields[0] == 1
    assert model.pop() is thread
    assert thread.fields[STATE] == 2


@pytest.mark.parametrize("failure", ["allocation_fails", "registration_fails"])
def test_yield_reservation_failure_does_not_publish(failure):
    model = Model()
    thread = model.thread(state=1, mark=2)
    setattr(model, failure, True)
    assert model.finish(thread) == -1
    assert thread.fields[RUN_MARK] == model.count.fields[0] == 0
    assert model.pop() is None
    assert len(model.released) == (failure == "registration_fails")


@pytest.mark.parametrize("race", ["finished", "lock_failure", "parked"])
def test_yield_retires_unpublished_reservation_once(race):
    model = Model()
    thread = model.thread(state=1, mark=2)
    if race == "lock_failure":
        model.namespace["_scheduler_lock"] = lambda: -1
    elif race == "finished":
        model.on_lock = lambda: thread.fields.update({STATE: 4, RUN_MARK: 0})
    else:
        model.on_lock = lambda: thread.fields.update({STATE: 3})
    assert model.finish(thread) == (-1 if race == "lock_failure" else 0)
    assert len(model.released) == 1
    assert model.count.fields[0] == 0
    assert model.pop() is None


def test_parked_step_exit_needs_no_scheduler_lock():
    model = Model()
    thread = model.thread(state=3, mark=2)
    assert model.finish(thread) == 0
    assert thread.fields[RUN_MARK] == 0
    assert model.events == []


class Interleaving:
    """Runs two actors in every order of their shared memory operations.

    Each operation waits for its turn; ``choices`` says who goes next while
    both can. An actor that asks for the held scheduler lock cannot go on
    until the other one releases it.
    """

    def __init__(self, choices):
        self.choices = list(choices)
        self.taken = []
        self.condition = threading.Condition()
        self.waiting = {}
        self.live = {0, 1}
        self.turn = None
        self.holder = None
        self.failure = None
        self.local = threading.local()

    def _next(self):
        """With the condition held: once every live actor waits, pick one."""
        if self.turn is not None or set(self.waiting) != self.live:
            return
        ready = [actor for actor in sorted(self.live)
                 if self.waiting[actor] != "lock" or self.holder is None]
        if not ready:
            return
        choice = 0
        if len(ready) == 2:
            position = len(self.taken)
            choice = self.choices[position] if position < len(self.choices) else 0
            self.taken.append(choice)
        self.turn = ready[choice]
        self.condition.notify_all()

    def step(self, kind="memory"):
        actor = self.local.actor
        with self.condition:
            self.waiting[actor] = kind
            self._next()
            if not self.condition.wait_for(lambda: self.turn == actor, 10):
                raise AssertionError("the actors deadlocked")
            self.turn = None
            del self.waiting[actor]
            if kind == "lock":
                self.holder = actor

    def unlock(self):
        self.step()
        self.holder = None

    def run(self, *bodies):
        def body(actor):
            self.local.actor = actor
            try:
                bodies[actor]()
            except BaseException as error:
                self.failure = self.failure or error
            with self.condition:
                self.live.discard(actor)
                self._next()

        threads = [threading.Thread(target=body, args=(actor,)) for actor in (0, 1)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        if self.failure is not None:
            raise self.failure


@pytest.mark.parametrize("waker", ["_ready_commit", "_make_ready"])
def test_a_wakeup_during_a_parked_step_exit_queues_once_in_every_order(waker):
    # The exit clears the mark and then reads the state without the scheduler
    # lock; the waker, which holds it, stores READY and then reads the mark.
    choices, orders = [], 0
    while choices is not None:
        model, run = Model(), Interleaving(choices)
        thread = model.thread(state=3, mark=2)
        for name in ("atomic_cas_i64", "atomic_load_i64", "atomic_store_i64"):
            def operation(*arguments, plain=model.namespace[name]):
                run.step()
                return plain(*arguments)
            model.namespace[name] = operation
        model.namespace["_scheduler_lock"] = lambda: run.step("lock") or 0
        model.namespace["_scheduler_unlock"] = run.unlock

        def wake():
            assert model.namespace["_scheduler_lock"]() == 0
            if waker == "_ready_commit":
                model.namespace[waker](thread, model.namespace["_ready_reserve"](thread))
            else:
                assert model.namespace[waker](thread) == 0
            model.namespace["_scheduler_unlock"]()

        run.run(lambda: model.finish(thread), wake)
        orders += 1
        assert (thread.fields[STATE], thread.fields[RUN_MARK]) == (1, 1), run.taken
        assert model.count.fields[0] == 1, run.taken
        run.step = lambda kind="memory": None
        assert model.pop() is thread and model.pop() is None, run.taken
        choices = run.taken
        while choices and choices[-1] == 1:
            choices.pop()
        choices = choices[:-1] + [1] if choices else None
    assert orders > 20


def _sleep(model, current):
    ns = model.namespace
    ns.update(_checked=lambda task: task, global_load_ptr=lambda name: current,
              _io_cancel=lambda task: model.events.append(("io",)),
              _timer_cancel=lambda task: model.events.append(("timer",)))
    nodes = [n for n in ast.parse(SOURCE.read_text()).body if isinstance(n, ast.FunctionDef)
             and n.name in ("py_virtual_thread_sleep", "_make_ready")]
    for node in nodes:
        node.decorator_list = []
    exec(compile(ast.Module(nodes, type_ignores=[]), str(SOURCE), "exec"), ns)
    return ns["py_virtual_thread_sleep"]


@pytest.mark.parametrize("delay", [0, -1])
def test_current_yield_keeps_running_claim_until_step_exit(delay):
    model = Model()
    thread = model.thread(state=2, mark=2)
    thread.fields.update({120: 0, 128: 1})
    assert _sleep(model, thread)(thread, delay) == 0
    assert model.events == [(6, 0, 0, 1)]
    assert (thread.fields[STATE], thread.fields[RUN_MARK], thread.fields[128]) == (1, 2, 1)
    assert model.pop() is None
    assert model.finish(thread) == 0
    assert model.pop() is thread
    assert model.pop() is None


@pytest.mark.parametrize("field", ["foreign", 56, 64, 104, 120, "lost"])
def test_current_yield_keeps_coordinated_wait_and_race_handling(field):
    model = Model()
    thread = model.thread(state=2, mark=2)
    thread.fields[120] = 0
    if field in (56, 64, 104, 120):
        thread.fields[field] = 4 if field == 120 else object()
    sleep = _sleep(model, None if field == "foreign" else thread)
    if field == "lost":
        def race(task, offset, *args):
            assert offset == STATE
            task.fields[STATE] = 4
            return 4
        model.namespace["atomic_cas_i64"] = race
    assert sleep(thread, 0) == (-1 if field in (104, 120, "lost") else 0)
    assert model.events[0] == ("lock",)
    assert model.events[-1] == ("unlock",)
    assert model.pop() is None
    if field in (56, 64):
        assert ("io",) in model.events and ("timer",) in model.events


@pytest.mark.parametrize("mark", [0, 1, 2])
def test_cancel_keeps_a_channel_result_whose_task_is_not_queued_yet(mark):
    # Mark 0 is the moment between a parked step exit that saw the wakeup and
    # its queueing: the request must not replace the result already committed.
    model = Model()
    thread = model.thread(state=1, mark=mark)
    thread.fields.update({120: 0, 128: 0, 176: 0})
    model.namespace["_checked"] = lambda task: task
    nodes = [node for node in ast.parse(SOURCE.read_text()).body
             if isinstance(node, ast.FunctionDef) and node.name == "py_virtual_thread_cancel"]
    nodes[0].decorator_list = []
    exec(compile(ast.Module(nodes, type_ignores=[]), str(SOURCE), "exec"), model.namespace)
    assert model.namespace["py_virtual_thread_cancel"](thread) == 1
    assert thread.fields[128] == 2
    assert model.events == [("lock",), ("unlock",)]


def test_step_exit_does_not_clear_an_already_published_node():
    model = Model()
    thread = model.thread()
    model.publish(thread)
    assert model.finish(thread) == 0
    assert thread.fields[RUN_MARK] == 1
    assert model.count.fields[0] == 1
    assert model.pop() is thread


def test_completed_step_needs_no_scheduler_lock():
    model = Model()
    assert model.finish(model.thread(state=4, mark=0)) == 0
    assert model.events == []


def test_local_stale_claim_consumes_a_wakeup_before_retiring_its_mark():
    model = Model()
    thread = model.thread(state=3, mark=1)
    original, wakeup = model.node(thread), model.node(thread)
    model.count.fields[0] = 1

    def wake():
        # The waker publishes READY while this consumer owns mark 2, so its
        # spare root is retired. The consumer must recheck after locking.
        thread.fields[STATE] = 1
        model.publish(thread, wakeup)

    model.on_lock = wake
    assert model.namespace["_ready_node_take"](original, 0) is thread
    assert thread.fields[STATE] == 2
    assert thread.fields[RUN_MARK] == 2
    assert model.count.fields[0] == 0
    assert model.released == [original, wakeup]
    assert model.events.count(("lock",)) == model.events.count(("unlock",)) == 1


def test_successful_local_claim_does_not_take_the_scheduler_mutex():
    model = Model()
    thread = model.thread(state=1, mark=1)
    model.count.fields[0] = 1
    assert model.namespace["_ready_node_take"](model.node(thread), 0) is thread
    assert ("lock",) not in model.events


@pytest.mark.parametrize("state", [1, 4])
def test_detached_ready_root_transfers_once_before_node_reuse(state):
    model = Model()
    thread = model.thread(state=state, mark=1)
    node = model.node(thread)
    model.count.fields[0] = 1
    model.namespace["py_incref"] = lambda value: pytest.fail("redundant retain")

    def release(empty):
        assert empty is node and empty.fields[0] is None
        assert thread.references == 1
        model.release(empty)

    model.namespace["_ready_release"] = release
    actual = model.namespace["_ready_node_take"](node, 0)
    assert actual is (thread if state == 1 else None)
    assert thread.references == (1 if state == 1 else 0)
    assert model.released == [node]


def test_join_waker_does_not_read_a_task_after_transferring_its_last_root():
    model = Model()
    waiter = model.thread(state=3, mark=0)
    node = model.node(waiter)
    waiter.fields.update({104: node, 120: 4})
    target = Cell({88: node, 96: node})

    def finish_waiter():
        assert model.pop() is waiter
        waiter.references = 0
        waiter.alive = False

    model.visible = finish_waiter
    assert model.namespace["_join_wake_all"](target) == 0
    assert target.fields == {88: None, 96: None}
    assert (6, 1, 0, 1) in model.events


@pytest.mark.parametrize("failure", ["allocation_fails", "registration_fails"])
def test_failed_reservation_does_not_claim_a_queue_entry(failure):
    model = Model()
    setattr(model, failure, True)
    thread = model.thread()
    assert model.namespace["_enqueue"](thread) == -1
    assert thread.fields[RUN_MARK] == 0
    assert model.count.fields[0] == 0
    assert model.pop() is None
    assert len(model.freed) == (failure == "registration_fails")


@pytest.mark.integration
def test_native_join_wakeup_records_the_published_ready_state(
    tmp_path, pcc_runtime_archive,
):
    import os
    import subprocess

    from pcc.frontends.python.pipeline import compile_python

    source = tmp_path / "join_wakeup_event.py"
    source.write_text('''import pcc.virtual_thread as vt
from pcc.extern import c_int64, extern

reset = extern("py_virtual_thread_effect_reset", (), c_int64)
count = extern("py_virtual_thread_effect_count", (), c_int64)
kind = extern("py_virtual_thread_effect_kind_at", (c_int64,), c_int64)
detail = extern("py_virtual_thread_effect_detail_at", (c_int64,), c_int64)
state = extern("py_virtual_thread_effect_state_at", (c_int64,), c_int64)

def child():
    return 41

def parent():
    thread = vt.spawn(child)
    vt.join(thread)
    return vt.result(thread) + 1

def main():
    reset()
    thread = vt.spawn(parent)
    vt.run(1, 64)
    wakes = 0
    for index in range(count()):
        if kind(index) == 6 and detail(index) == 1:
            if state(index) != 1:
                raise RuntimeError("join wakeup did not record READY")
            wakes += 1
    print(vt.result(thread), wakes)

main()
''', encoding="utf-8")
    binary = tmp_path / "join_wakeup_event"
    compile_python(str(source), str(binary), backend="self", ir_scaffold_mode="on",
                   runtime_archive=str(pcc_runtime_archive))
    for collector in (0,):
        result = subprocess.run([str(binary)], capture_output=True, text=True, timeout=30,
                                env=dict(os.environ, PCC_GC_BACKEND=str(collector),
                                         PATH="/nonexistent"))
        assert (result.returncode, result.stdout, result.stderr) == (0, "42 1\n", ""), (
            collector, result.stdout, result.stderr,
        )
