"""The scheduler's timers: a pairing heap linked through the timer nodes.

These tests execute the production functions on dictionaries that stand for
raw nodes. test_vthread_timer_heap_scheduler checks the emitted route.
"""

import ast
from pathlib import Path
import random

import pytest

SOURCE = Path(__file__).resolve().parents[2] / "pcc/runtime/py/py_virtual_thread_runtime.py"
NAMES = {"_timer_meld", "_timer_take_children", "_timer_heap_add", "_timer_heap_remove",
         "_timer_set_head", "_timer_link", "_timer_unlink", "_timer_cancel", "_scheduler_wait_deadline_locked", "py_virtual_thread_poll_timers"}
HEAD = "pcc_vthread_timer_head_py"
COUNT = "pcc_vthread_timer_count_py"
DEADLINE = "pcc_vthread_timer_deadline_py"
NEXT, CHILD, PREVIOUS = 16, 32, 40


class Timers:
    def __init__(self):
        self.slots = {HEAD: None, COUNT: 0, "pcc_vthread_timer_sequence_py": 0,
                      "pcc_vthread_io_deadline_head_py": None}
        self.reads = 0
        self.locks = 0
        self.now = 0
        self.woken = []
        self.reservations_left = -1
        body = ast.parse(SOURCE.read_text()).body
        layout = {node.targets[0].id: ast.literal_eval(node.value) for node in body
                  if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
                  and node.targets[0].id.startswith(("TIMER_", "READY_NODE_NO_DEADLINE"))}
        self.layout = layout
        self.slots[DEADLINE] = layout["READY_NODE_NO_DEADLINE"]
        assert (layout["TIMER_NEXT_OFFSET"], layout["TIMER_CHILD_OFFSET"],
                layout["TIMER_PREVIOUS_OFFSET"]) == (NEXT, CHILD, PREVIOUS)
        self.functions = {
            **layout,
            "load_ptr": self.load, "load_i64": self.load, "load_i32": self.load,
            "store_ptr": self.store, "store_i64": self.store,
            "null": lambda: None, "ptr_is_null": lambda value: int(value is None),
            "ptr_eq": lambda left, right: int(left is right), "is_tagged_int": lambda value: 0,
            "global_addr": lambda name: name, "global_load_ptr": lambda name: self.slots[name],
            "global_store_ptr": self.slots.__setitem__,
            "_counter": lambda name: self.slots[name], "_counter_set": self.slots.__setitem__,
            "_counter_add": lambda name, value: self.slots.__setitem__(name, self.slots[name] + value),
            "_timer_release": lambda node: node.update({"released": True}),
            "_effect": lambda *event: None,
            "atomic_load_i64": lambda cell, offset, order: cell[offset],
            "PY_TYPE_VIRTUAL_THREAD": 113,
            "pcc_gc_load_ptr": lambda owner, node: node[0],
            "_scheduler_lock": self.lock, "_scheduler_unlock": lambda: None,
            "_now_ms": lambda: self.now,
            "_ready_reserve": self.reserve,
            "_ready_commit": lambda thread, node: self.woken.append(thread["name"]),
        }
        nodes = [node for node in body if isinstance(node, ast.FunctionDef) and node.name in NAMES]
        assert {node.name for node in nodes} == NAMES
        for node in nodes:
            node.decorator_list = []
        exec(compile(ast.Module(nodes, type_ignores=[]), str(SOURCE), "exec"), self.functions)

    def load(self, cell, offset):
        self.reads += 1
        return self.slots[cell] if isinstance(cell, str) else cell[offset]

    def store(self, cell, offset, value):
        if isinstance(cell, str):
            self.slots[cell] = value
        else:
            cell[offset] = value

    def lock(self):
        self.locks += 1
        return 0

    def reserve(self, thread):
        if self.reservations_left == 0:
            return None
        self.reservations_left -= 1
        return "ready node"

    def add(self, name, deadline):
        thread = {"name": name, 8: 113, 32: 3, 120: 1}
        node = {0: thread, 8: deadline, NEXT: None, CHILD: None, PREVIOUS: None, 48: 0}
        thread[56] = node
        self.functions["_timer_link"](node)
        return thread

    def check(self, expected):
        """Every link agrees, no child is earlier than its parent."""
        seen, pending = [], [(self.slots[HEAD], None, None)]
        while pending:
            node, parent, left = pending.pop()
            if node is None:
                continue
            seen.append(node)
            if parent is not None:
                assert node[PREVIOUS] is (parent if left is None else left)
                assert (parent[8], parent[48]) < (node[8], node[48])
                pending.append((node[NEXT], parent, node))
            else:
                assert node[NEXT] is None
            pending.append((node[CHILD], node, None))
        assert sorted(node[0]["name"] for node in seen) == sorted(expected)
        assert self.slots[COUNT] == len(seen)
        head = self.slots[HEAD]
        assert self.slots[DEADLINE] == (self.layout["READY_NODE_NO_DEADLINE"] if head is None else head[8])


@pytest.mark.parametrize("seed", range(12))
def test_random_adds_cancels_and_polls_agree_with_a_sorted_list(seed):
    choose, timers, live = random.Random(seed), Timers(), []
    threads, serial = {}, 0
    for _ in range(400):
        action = choose.random()
        if action < 0.55 or not live:
            deadline = timers.now + choose.choice((1, 5, 5, 5, 40, 300, choose.randrange(1, 400)))
            threads[serial] = timers.add(serial, deadline)
            live.append((deadline, serial))
            serial += 1
        elif action < 0.8:
            entry = choose.choice(live)
            live.remove(entry)
            thread = threads.pop(entry[1])
            node = thread[56]
            assert timers.functions["_timer_cancel"](thread) == 1
            assert node["released"] and thread[56] is None and thread[120] == 0
            assert timers.functions["_timer_cancel"](thread) == 0
        else:
            timers.now += choose.randrange(0, 60)
            due = sorted(entry for entry in live if entry[0] <= timers.now)
            timers.woken.clear()
            assert timers.functions["py_virtual_thread_poll_timers"]() == len(due)
            # Earliest first, and insertion order among equal deadlines.
            assert timers.woken == [name for _, name in due]
            live = [entry for entry in live if entry[0] > timers.now]
        timers.check([name for _, name in live])
        expected = min(live)[0] if live else -1
        assert timers.functions["_scheduler_wait_deadline_locked"](timers.now, -1) == expected


def test_adding_a_timer_does_not_visit_the_pending_ones():
    timers = Timers()
    costs = []
    for name in range(3000):
        before = timers.reads
        # The usual case, equal delays, and timers that are due earlier.
        timers.add(name, 100000 + name if name % 3 else 100000 - name)
        costs.append(timers.reads - before)
    assert max(costs) < 20


@pytest.mark.parametrize("order", ["ascending", "descending", "random"])
def test_expiring_every_timer_takes_a_logarithmic_number_of_steps_each(order):
    count, timers = 4096, Timers()
    deadlines = list(range(count))
    if order == "descending":
        deadlines.reverse()
    elif order == "random":
        random.Random(7).shuffle(deadlines)
    for name, deadline in enumerate(deadlines):
        timers.add(name, deadline)
    timers.reads, timers.now = 0, count
    assert timers.functions["py_virtual_thread_poll_timers"]() == count
    assert [deadlines[name] for name in timers.woken] == sorted(deadlines)
    # 12 levels; a walk over the pending timers would take 2,000 steps each.
    assert timers.reads / count < 200
    timers.check([])


def test_a_poll_with_nothing_due_takes_no_scheduler_lock():
    timers = Timers()
    poll = timers.functions["py_virtual_thread_poll_timers"]
    timers.functions["_now_ms"] = lambda: pytest.fail("no timer needs the clock")
    assert poll() == 0
    timers.functions["_now_ms"] = lambda: timers.now
    timers.add("later", 10)
    timers.now = 9
    assert poll() == 0 and timers.locks == 0
    timers.now = 10
    assert poll() == 1 and timers.locks == 1
    assert timers.woken == ["later"]


def test_a_failed_reservation_keeps_the_timer_for_the_next_poll():
    timers = Timers()
    for name in range(3):
        timers.add(name, 5)
    timers.now, timers.reservations_left = 5, 1
    assert timers.functions["py_virtual_thread_poll_timers"]() == -1
    assert timers.woken == [0]
    timers.check([1, 2])
    timers.reservations_left = -1
    assert timers.functions["py_virtual_thread_poll_timers"]() == 2
    assert timers.woken == [0, 1, 2]
